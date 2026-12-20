import os, sys, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/20 機内の GPS（本人「飛行中に iPhone の GPS で、飛行速度と高度がリアルタイムに出るようにしたい」）
#   1 電波がないとき、ホームの帯に「機内の速度・高度」。押すと開く
#   2 iPhone の速さ・高さ・向きをそのまま出す（km/h と kt、ft と m、16方位）
#   3 速さが分からない（-1）ときは前の位置との差から出す・向きも動いた向きから
#   4 閉じたら GPS を止める
#   5〜9 フライトログ（本人「グライダーのナビゲーターのように、自分のフライトログが作れるように」）：記録の開始・止めて残す・詳しい画面（航跡・高さのグラフ・時間・距離）・記録中は閉じても GPS を止めない・フライトのタブから一覧・2回押して消す・開き直すと続きから
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
INIT = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');"
POS = "(lat, lon, o) => gpsOnPos({ timestamp:o.t, coords:Object.assign({ latitude:lat, longitude:lon, accuracy:10, altitude:null, altitudeAccuracy:null, heading:null, speed:null }, o) })"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context(viewport={'width':390,'height':844}, geolocation={'latitude':35.5494,'longitude':139.7798,'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        await c.add_init_script(INIT)
        pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load')
        await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(800)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); __fake.login()"); await pg.wait_for_timeout(1200)
        await c.set_offline(True); await pg.wait_for_timeout(600)
        r = await pg.evaluate("(() => { const b = document.querySelector('#nvNetHome [data-gps-open]'); return { shown:!$('nvNetHome').hidden, btn:!!b, h:b ? Math.round(b.getBoundingClientRect().height) : 0 }; })()")
        check('1 電波がないとき、ホームの帯に「機内の速度・高度」（高さ44）', r['shown'] and r['btn'] and r['h'] >= 44, r)
        await pg.click('#nvNetHome [data-gps-open]'); await pg.wait_for_timeout(500)
        r = await pg.evaluate("({ open:$('dGps').open, watch:GPS_W != null, txt:$('gpsBody').textContent })")
        check('1 押すと開いて GPS を読み始める', r['open'] and r['watch'] and ('GPS を探しています' in r['txt'] or 'GPS で測っています' in r['txt']), r['txt'][:60])
        await pg.evaluate(f"({POS})(35.6, 139.8, {{ t:Date.now(), speed:250, altitude:10000, altitudeAccuracy:15, heading:90 }})")
        t = await pg.evaluate("$('gpsBody').textContent")
        check('2 速さ 900 km/h・486 kt', '900km/h' in t and '486 kt' in t, t[:200])
        check('2 高さ 32,808 ft・10,000 m', '32,808ft' in t and '10,000 m' in t, t[:200])
        check('2 向き 東 90°', '東90°' in t, t[:200])
        # 3 速さが分からない：60秒で約10km 北へ
        await pg.evaluate(f"(GPS.last = null, ({POS})(35.0, 139.0, {{ t:Date.now() - 60000, speed:-1, heading:-1 }}), ({POS})(35.0 + 10 / 111.2, 139.0, {{ t:Date.now(), speed:-1, heading:-1 }}))")
        r = await pg.evaluate("({ v:Math.round(GPS.cur.v * 3.6), h:Math.round(GPS.cur.h), txt:$('gpsBody').textContent })")
        check('3 速さが分からないときは位置の差から（約600 km/h・北）', 590 <= r['v'] <= 610 and (r['h'] <= 1 or r['h'] >= 359) and '北' in r['txt'], {k:r[k] for k in ('v','h')})
        r = await pg.evaluate("$('gpsBody').textContent")
        check('2 最高の速さ（900 km/h）を覚えている', '速さ 900 km/h' in r, r[-160:])
        await pg.click('[data-gps-close]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ open:$('dGps').open, watch:GPS_W, g:GPS })")
        check('4 閉じたら GPS を止める', not r['open'] and r['watch'] is None and r['g'] is None, r)
        # 5 記録
        await pg.evaluate("goTab('log')"); await pg.wait_for_timeout(500)
        await pg.click('#v-log [data-gps-open="log"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ open:$('dGps').open, txt:$('gpsBody').textContent, watch:GPS_W })")
        check('8 フライトのタブのボタンから、ログの一覧（まだない）', r['open'] and 'まだログはありません' in r['txt'] and r['watch'] is None, r['txt'][:80])
        await pg.click('[data-glog="live"]'); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(200)
        T0 = "Date.now() + 1000"
        await pg.evaluate(f"(() => {{ const t = Date.now() + 1000; [[35.55,139.78,0,0],[35.9,140.2,3000,200],[36.5,140.6,9000,230],[37.2,140.9,10500,240],[38.1,140.9,2000,120]].forEach(([la,lo,al,v],i) => ({POS})(la, lo, {{ t:t + i * 60000, altitude:al, speed:v }})); }})()")
        r = await pg.evaluate("({ rec:!!GLOG_R, n:GLOG_R && GLOG_R.p.length, saved:!!localStorage.getItem('soramemo.gpslog.rec'), txt:$('gpsBody').textContent })")
        check('5 記録を始めると点がたまり、記録中の帯が出る（端末にも途中を残す）', r['rec'] and r['n'] >= 5 and r['saved'] and '記録中' in r['txt'], {k:r[k] for k in ('rec','n','saved')})
        await pg.click('[data-gps-close]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ open:$('dGps').open, watch:GPS_W != null, rec:!!GLOG_R })")
        check('7 記録中は閉じても GPS を止めない', not r['open'] and r['watch'] and r['rec'], r)
        await pg.click('#v-log [data-gps-open="log"]'); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="stop"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ list:JSON.parse(localStorage.getItem('soramemo.gpslog') || '[]').length, rec:localStorage.getItem('soramemo.gpslog.rec'), txt:$('gpsBody').textContent, map:!!document.querySelector('#gpsBody .glogmap polyline'), alt:!!document.querySelector('#gpsBody .glogalt polyline') })")
        check('6 止めるとログに残り、詳しい画面（航跡・高さのグラフ）', r['list'] == 1 and r['rec'] is None and r['map'] and r['alt'], {k:r[k] for k in ('list','rec','map','alt')})
        check('6 時間4分・最高 34,449 ft・最高 864 km/h', '4分' in r['txt'] and '34,449' in r['txt'] and '864' in r['txt'], r['txt'][:300])
        await pg.click('[data-glog="logs"]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("document.querySelectorAll('#gpsBody .glogls li').length")
        check('8 一覧に1件', r == 1, r)
        await pg.click('[data-glog="open"]'); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="del"]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ n:JSON.parse(localStorage.getItem('soramemo.gpslog') || '[]').length, txt:$('gpsBody').textContent })")
        check('9 1回目は「もう一度押すと消します」で消さない', r['n'] == 1 and 'もう一度押すと' in r['txt'], r['n'])
        await pg.click('[data-glog="del"]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("JSON.parse(localStorage.getItem('soramemo.gpslog') || '[]').length")
        check('9 2回目で消す', r == 0, r)
        await pg.click('[data-gps-close]')
        # 11 フライトのタブの「フライトログ」の欄（電波があっても始められる）
        await c.set_offline(False); await pg.evaluate("goTab('log')"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("(() => { const el = $('glogCard'), b = el && el.querySelector('[data-glog-quick]'); return { txt:el ? el.textContent : '', h:b ? Math.round(b.getBoundingClientRect().height) : 0, vis:!!b && b.getBoundingClientRect().width > 0 }; })()")
        check('11 フライトのタブに「フライトログ」の欄と「記録を始める」（高さ44）', 'フライトログ' in r['txt'] and r['vis'] and r['h'] >= 44, r)
        await pg.click('#glogCard [data-glog-quick]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ open:$('dGps').open, rec:!!GLOG_R, watch:GPS_W != null })")
        check('11 押すと記録が始まり、速度・高度の画面が開く', r['open'] and r['rec'] and r['watch'], r)
        # 12 記録の途中で圏外・機内モードになっても、戻っても続く
        await pg.evaluate(f"({POS})(35.6, 139.8, {{ t:Date.now() + 5000, altitude:500, speed:80 }})")
        await c.set_offline(True); await pg.evaluate("dispatchEvent(new Event('offline'))"); await pg.wait_for_timeout(300)
        await pg.evaluate(f"({POS})(35.8, 139.9, {{ t:Date.now() + 65000, altitude:3000, speed:150 }})")
        await c.set_offline(False); await pg.evaluate("dispatchEvent(new Event('online'))"); await pg.wait_for_timeout(2000)
        await pg.evaluate(f"({POS})(36.0, 140.0, {{ t:Date.now() + 125000, altitude:6000, speed:200 }})")
        r = await pg.evaluate("({ rec:!!GLOG_R, n:GLOG_R.p.length, watch:GPS_W != null })")
        check('12 途中で圏外・機内モードになっても、戻っても記録が続く', r['rec'] and r['n'] >= 3 and r['watch'], r)
        await pg.click('[data-gps-close]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("$('glogCard').textContent")
        check('11 閉じるとタブの欄が「記録中」になる', '記録中' in r, r)
        await pg.click('#glogCard [data-gps-open]'); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="stop"]'); await pg.click('[data-gps-close]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("$('glogCard').textContent")
        check('11 止めたら欄が元に戻る', '記録を始める' in r and '記録中' not in r, r)
        await c.set_offline(True)
        # 10 記録の途中でアプリが閉じた
        await pg.evaluate("localStorage.setItem('soramemo.gpslog.rec', JSON.stringify({ id:'gx', start:Date.now() - 6e5, label:'', p:[[Date.now() - 6e5, 35.5, 139.7, 100, 50]] }))")
        await pg.close(); pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))   # 開き直す（reload は電波なしだと止まることがある）
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof gpsOpen === "function"'); await pg.wait_for_timeout(1500)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); gpsOpen('test')"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ rec:!!GLOG_R, txt:$('gpsBody').textContent, watch:GPS_W != null })")
        check('10 開き直すと、途中のログを続きから記録する', r['rec'] and '続きから' in r['txt'] and r['watch'], r['txt'][:120])
        await c.close(); await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main())
