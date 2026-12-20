import os, sys, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/20 機内の GPS（本人「飛行中に iPhone の GPS で、飛行速度と高度がリアルタイムに出るようにしたい」）
#   1 電波がないとき、ホームの帯に「機内の速度・高度」。押すと開く
#   2 iPhone の速さ・高さ・向きをそのまま出す（km/h と kt、ft と m、16方位）
#   3 速さが分からない（-1）ときは前の位置との差から出す・向きも動いた向きから
#   4 閉じたら GPS を止める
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
        await c.close(); await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main())
