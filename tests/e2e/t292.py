import os, sys, asyncio, json, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t292 12/24 本人「テストとかしてくれ」の点検で見つかったもの
#   1 電波がないとき：ホームの帯が出ても、半券と数字の帯がタブ帯の下にもぐらない。戻ると元の高さ
#   2 記録を読んでいる途中・読めなかったとき、フライトで「まだフライトはありません」と言わない。電波が戻ると読み直す
#   3 フライトログ：高さの記録がない便は 0 ft と出さない。容量があふれて保存できなかったときは、そう言う
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
T0 = 1798010000000
LOGS = [{'id':'alt','start':T0,'end':T0+600000,'label':'JL1','p':[[T0+i*10000, 35.5+i*.01, 139.7, 1000, 200] for i in range(61)]},
        {'id':'noalt','start':T0,'end':T0+600000,'label':'JL2','p':[[T0+i*10000, 35.5+i*.01, 139.7, None, None] for i in range(61)]}]
INIT = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');"
FIT = "(() => { const b = s => { const e = document.querySelector(s); return e && e.offsetHeight ? Math.round(e.getBoundingClientRect().bottom) : null; }; return { nav:Math.round(document.querySelector('nav.tabs .in').getBoundingClientRect().top), pass:b('#bpass'), strip:b('#homeStrip'), net:b('#nvNetHome') }; })()"
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_t292.html'))
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        async def page(w, h, init):
            c = await b.new_context(viewport={'width':w,'height':h}, geolocation={'latitude':35.5494,'longitude':139.7798,'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.abort())
            await c.add_init_script(INIT + init); pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
            await pg.goto('file://'+os.path.join(WORK,'index_t292.html')); await pg.wait_for_function('typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(1200)
            return c, pg
        # 1
        c, pg = await page(390, 844, 'window.__startSession = true;')
        a = await pg.evaluate(FIT); await c.set_offline(True); await pg.wait_for_timeout(900); o = await pg.evaluate(FIT)
        check('1 電波なし：帯が出て、半券と数字の帯はタブ帯の上', a['net'] is None and o['net'] and o['pass'] <= o['nav'] and o['strip'] <= o['nav'], (a, o))
        await c.set_offline(False); await pg.wait_for_timeout(900); z = await pg.evaluate(FIT)
        check('1 電波が戻ると元の高さ', z == a, z)
        await c.close()
        c, pg = await page(390, 844, 'window.__startSession = true; Object.defineProperty(navigator, "onLine", { get:() => false });')
        o = await pg.evaluate(FIT); check('1 電波なしで開いたときも同じ', o['net'] and o['pass'] <= o['nav'], o); await c.close()
        # 2
        c, pg = await page(390, 844, 'window.__startSession = true; window.__netDelay = 3000;')
        await pg.evaluate("goTab('log')"); t = await pg.inner_text('#v-log')
        check('2 読んでいる途中は「読み込んでいます」', '記録を読み込んでいます' in t and 'まだフライトはありません' not in t)
        
        for _ in range(60):   # wait_for_function は CSP で止まることがある（t116 と同じ）
            if await pg.evaluate('S.flights.length > 0'): break
            await pg.wait_for_timeout(250)
        await pg.wait_for_timeout(300)
        check('2 読めたら便が出る', '記録を読み込んでいます' not in await pg.inner_text('#v-log')); await c.close()
        c, pg = await page(390, 844, 'window.__startSession = true; window.__qFail = true;')
        await pg.evaluate("goTab('log')"); t = await pg.inner_text('#v-log')
        check('2 読めなかったときは、そう言う', '読み込めませんでした' in t and '消えていません' in t and 'まだフライトはありません' not in t)
        await pg.evaluate("window.__qFail = false; dispatchEvent(new Event('online'))"); await pg.wait_for_timeout(2500)
        check('2 電波が戻ると読み直す', await pg.evaluate("S.flights.length > 0 && !document.querySelector('#v-log .fbnone')")); await c.close()
        c, pg = await page(390, 844, 'window.__startSession = true;')
        await pg.evaluate("__fake.db.flights = []; __fake.db.checkins = []; __fake.db.manual_flights = []; reload()"); await pg.wait_for_timeout(500); await pg.evaluate("goTab('log')")
        check('2 本当に0便の人には今までの文', 'まだフライトはありません' in await pg.inner_text('#v-log')); await c.close()
        # 3
        c, pg = await page(390, 844, "localStorage.setItem('soramemo.gpslog', %s);" % json.dumps(json.dumps(LOGS)))
        for i, want in (('alt', 'ft'), ('noalt', '—')):
            await pg.evaluate("gpsOpen('log')"); await pg.click(f'[data-glog=open][data-id={i}]'); await pg.evaluate('glogPlaySet(glogPath(glogCur()).t0 + 100)')
            h = await pg.inner_text('#glogNow > div:nth-child(2) b'); check(f'3 再生の高さ：{i}', want in h and (i == 'alt' or 'ft' not in h), h)
            await pg.evaluate("$('dGps').close()"); await pg.wait_for_timeout(200)
        await pg.evaluate("gpsOpen(); glogStart(); for(let i = 0; i < 20; i++) GLOG_R.p.push([Date.now() + i * 5000, 35 + i * .01, 139, 1000, 200]); Storage.prototype.setItem = function(){ throw new DOMException('q', 'QuotaExceededError'); }; glogStop();"); await pg.wait_for_timeout(300)
        check('3 保存できなかったら、そう言う', 'まだ保存できていません' in await pg.inner_text('#gpsBody'), (await pg.inner_text('#gpsBody'))[:80]); await c.close()
        await b.close()
    check('JS のエラーがない', not errs, errs[:3])
    print('errors', fails)
asyncio.run(main())
