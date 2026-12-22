import os, sys, json, shutil, asyncio, threading, functools, http.server
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 空港の地図から Flightradar24 を開くリンク（12/22 本人「フライトレーダー24とかにアクセスできるように」）
#   1. 地図の下に「羽田を Flightradar24 で見る」（/airport/hnd）。空港を変えると行き先も変わる
#   2. 地図の機体を押すと、その機体のページ（/data/aircraft/登録記号）へのリンクが足される。登録記号のない機体では出さない
#   3. 30秒ごとの読み直しのあとも残り、空港を変えると消える。見方が滑走路でないときは出ない
#   4. 機体の1日にもリンク。外へのリンクは新しい画面で開き、参照元を送らない。390 幅ではみ出さない・エラーなし
#   偽のサーバーを使う。Flightradar24 には接続しない。leaflet は SORAMEMO_LEAFLET（npm の leaflet/dist）があればそこから、なければ CDN
HERE = os.path.dirname(os.path.abspath(__file__)); WEB = os.path.abspath(os.path.join(HERE, '..', '..', 'web'))
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'fr24'); LEAF = os.environ.get('SORAMEMO_LEAFLET')
SHOTS = os.environ.get('SORAMEMO_SHOTS_DIR')
CHROME = '/usr/bin/google-chrome' if os.path.exists('/usr/bin/google-chrome') and os.environ.get('SORAMEMO_CHROME') == '1' else None
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (f'  {detail}' if detail != '' and not ok else ''))
    if not ok: fails.append(name)
shutil.rmtree(WORK, ignore_errors=True); shutil.copytree(WEB, WORK)
open(os.path.join(WORK, 'config.js'), 'w').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK)); PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
now = datetime.now(timezone.utc)
def pl(i, cs, lat, lon, ph, reg): return {'id': i, 'callsign': cs, 'lat': lat, 'lon': lon, 'alt_ft': 3000, 'kt': 180, 'hdg': 337, 'fpm': -700 if ph == 'arr' else 1500, 'phase': ph, 'dist_km': 6, 'type': 'B788', 'reg': reg, 'trail': []}
PLANES = [pl('a1', 'ANA639', 35.50, 139.86, 'arr', 'JA801A'), pl('a2', 'JAL487', 35.60, 139.74, 'dep', None)]
INIT = ("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.notice','1'); localStorage.setItem('soramemo.tpTaught','1');"
        "localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.view.ops','runway');")
LINKS = "[...document.querySelectorAll('#opsFr24 a')].map(a => ({ h: a.href, t: a.textContent.trim(), tg: a.target, rel: a.rel, w: a.getBoundingClientRect().right, hh: a.getBoundingClientRect().height }))"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME); c = await b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2 if SHOTS else 1, timezone_id='Asia/Tokyo', bypass_csp=True)
        await c.add_init_script(INIT)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
        if LEAF: await c.route('https://cdn.jsdelivr.net/npm/leaflet@**', lambda r: r.fulfill(path=os.path.join(LEAF, r.request.url.split('/dist/')[1]), headers={'Access-Control-Allow-Origin': '*'}))
        async def fn(r):
            name = r.request.url.split('?')[0].rsplit('/', 1)[-1]
            body = {'iata': 'HND', 'at': now.isoformat(), 'source': 'adsb.lol', 'planes': PLANES} if name == 'airport-traffic' else ({} if '/functions/' in r.request.url else [])
            await r.fulfill(body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
        await c.route('https://fake.supabase.co/functions/v1/**', fn); await c.route('https://fake.supabase.co/rest/**', fn)
        out = []
        async def fr(r): out.append(r.request.url); await r.fulfill(body='ok', content_type='text/html')
        await c.route('https://www.flightradar24.com/**', fr)
        pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_function('document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(500)
        await pg.evaluate("document.querySelector('nav [data-v=\"ops\"], button[data-v=\"ops\"]').click()")
        await pg.wait_for_selector('#opsMap .tplane', state='attached', timeout=20000); await pg.wait_for_timeout(700)
        ap = await pg.evaluate('OPS_AP'); r = await pg.evaluate(LINKS)
        check('1 空港のリンクが1つ', ap == 'HND' and len(r) == 1 and r[0]['h'] == 'https://www.flightradar24.com/airport/hnd' and r[0]['t'] == '羽田を Flightradar24 で見る', r)
        check('4 新しい画面・参照元なし・押せる高さ', r and r[0]['tg'] == '_blank' and 'noreferrer' in r[0]['rel'] and 'noopener' in r[0]['rel'] and r[0]['hh'] >= 44, r)
        await pg.evaluate("TRAFFIC_MK.find(x => x.p.id === 'a1').mk.getElement().click()"); r = await pg.evaluate(LINKS)
        check('2 押した機体のリンク', len(r) == 2 and r[1]['h'] == 'https://www.flightradar24.com/data/aircraft/ja801a' and 'JA801A' in r[1]['t'] and '639' in r[1]['t'], r)
        check('4 390 幅ではみ出さない', all(x['w'] <= 390 for x in r) and await pg.evaluate('document.documentElement.scrollWidth <= 390'), r)
        await pg.evaluate('loadTraffic()'); await pg.wait_for_timeout(500)
        check('3 読み直しのあとも残る', len(await pg.evaluate(LINKS)) == 2)
        if SHOTS:
            await pg.evaluate("document.getElementById('opsFr24').scrollIntoView({ block:'end' }); window.scrollBy(0, 110)"); await pg.wait_for_timeout(500); await pg.screenshot(path=os.path.join(SHOTS, 'map-link.png'))
        async with c.expect_page() as np: await pg.click('#opsFr24 a >> nth=1')
        await (await np.value).close()
        check('2 押すと Flightradar24 が別の画面で開く', out == ['https://www.flightradar24.com/data/aircraft/ja801a'], out)
        await pg.evaluate("TRAFFIC_MK.find(x => x.p.id === 'a2').mk.getElement().click()"); r = await pg.evaluate(LINKS)
        check('2 登録記号のない機体は、機体のリンクを出さず理由を書く', len(r) == 1 and '登録記号が分からない' in await pg.inner_text('#opsFr24'), r)
        await pg.evaluate("TRAFFIC_MK.find(x => x.p.id === 'a1').mk.getElement().click(); OPS_AP = 'ITM'; renderOps()"); r = await pg.evaluate(LINKS)
        check('3 空港を変えると行き先が変わり、機体は消える', len(r) == 1 and r[0]['h'].endswith('/airport/itm'), r)
        await pg.evaluate("OPS_AP = 'HND'; renderOps(); VIEW.ops = 'board'; applyOpsView()")
        check('3 案内板では出さない', not await pg.is_visible('#opsFr24'))
        r = await pg.evaluate("(() => { const d = document.createElement('div'); d.innerHTML = planeHTML('JA801A', [], null); return [...d.querySelectorAll('[data-fr24]')].map(a => a.href); })()")
        check('4 機体の1日にもリンク', r == ['https://www.flightradar24.com/data/aircraft/ja801a'], r)
        if SHOTS:
            await pg.evaluate("VIEW.ops = 'runway'; openPlane('JA801A')"); await pg.wait_for_timeout(1200)
            await pg.evaluate("document.querySelector('[data-fr24=\"day\"]').scrollIntoView({ block:'center' })"); await pg.wait_for_timeout(300); await pg.screenshot(path=os.path.join(SHOTS, 'plane-day.png'))
        check('4 エラーなし', not errs, errs)
        # 5. 一覧（はじめての設定・iPhone と同じ）：開いてすぐの画面の上に空港のリンク。地図のカードから開いた地図のページでは、地図のすぐ下
        for w, h in ((390, 844), (440, 956)):
            c2 = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2 if SHOTS else 1, timezone_id='Asia/Tokyo', bypass_csp=True, reduced_motion='reduce')
            await c2.add_init_script(INIT.replace("localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.view.ops','runway');", ''))
            await c2.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
            if LEAF: await c2.route('https://cdn.jsdelivr.net/npm/leaflet@**', lambda r: r.fulfill(path=os.path.join(LEAF, r.request.url.split('/dist/')[1]), headers={'Access-Control-Allow-Origin': '*'}))
            await c2.route('https://fake.supabase.co/functions/v1/**', fn); await c2.route('https://fake.supabase.co/rest/**', fn)
            q = await c2.new_page(); e2 = []; q.on('pageerror', lambda e: e2.append(str(e)))
            await q.goto(f'http://127.0.0.1:{PORT}/index.html'); await q.wait_for_function('document.readyState === "complete" && typeof render === "function"'); await q.wait_for_timeout(500)
            await q.evaluate("document.querySelector('nav [data-v=\"ops\"], button[data-v=\"ops\"]').click()"); await q.wait_for_timeout(1500)
            TOP = "s => { const a = document.querySelector(s); if(!a) return null; const r = a.getBoundingClientRect(), t = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return { h:a.href, top:r.top, bottom:r.bottom, right:r.right, hit:!!t && a.contains(t) }; }"
            r = await q.evaluate(TOP, '#opsHubList [data-fr24="hub"]')
            check(f'5 {w}：一覧を開いてすぐの画面に見えて、押せる', r and r['h'] == 'https://www.flightradar24.com/airport/hnd' and r['hit'] and r['bottom'] < h / 2 and r['right'] <= w, r)
            if SHOTS: await q.screenshot(path=os.path.join(SHOTS, f'hub-{w}.png'))
            await q.click('#opsHubList [data-ohub="map"]'); await q.wait_for_timeout(1500)
            r = await q.evaluate("(() => { const a = document.querySelector('#opsFr24 a').getBoundingClientRect(), m = document.getElementById('opsMap').getBoundingClientRect(); return { gap:a.top - m.bottom, h:a.height, top:a.top }; })()")
            check(f'5 {w}：地図のページでは地図のすぐ下', 0 <= r['gap'] <= 24 and r['h'] >= 44, r)
            if SHOTS: await q.screenshot(path=os.path.join(SHOTS, f'mappage-{w}.png'))
            check(f'5 {w}：エラーなし', not e2, e2); await c2.close()
        # 6. iPhone のアプリの中（偽の Capacitor）：このリンクだけはアプリの中のブラウザに渡さず、iOS に任せる（Flightradar24 のアプリが開くように）。ほかの外のリンクは今までどおり
        c3 = await b.new_context(viewport={'width': 390, 'height': 844}, timezone_id='Asia/Tokyo', bypass_csp=True, reduced_motion='reduce')
        await c3.add_init_script(INIT.replace("localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.view.ops','runway');", '')
            + "window.__cap = []; const P = { Browser: { open: async o => { __cap.push(o.url); } } }; window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: n => P[n], Plugins: P };")
        await c3.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
        await c3.route('https://fake.supabase.co/**', fn)
        q = await c3.new_page(); await q.goto(f'http://127.0.0.1:{PORT}/index.html'); await q.wait_for_function('document.readyState === "complete" && typeof render === "function"'); await q.wait_for_timeout(500)
        r = await q.evaluate("""(() => { const hit = (html) => { const d = document.createElement('div'); d.innerHTML = html; document.body.append(d); const a = d.firstElementChild; let stopped = null;
            const f = e => { stopped = e.defaultPrevented; e.preventDefault(); }; window.addEventListener('click', f, { once:true }); a.click(); d.remove(); return { stopped, n: __cap.length }; };
            return { nat: NATIVE, link: CAP_ON.link, ap: hit(fr24A('airport/hnd', 'x', 'hub')), pl: hit(fr24A('data/aircraft/ja801a', 'x', 'plane')), other: hit(ADSB_A) }; })()""")
        check('6 アプリの中：空港も機体も、アプリの中のブラウザを使わず iOS に任せる', r['nat'] and r['link'] and r['ap'] == {'stopped': False, 'n': 0} and r['pl'] == {'stopped': False, 'n': 0}, r)
        check('6 アプリの中：ほかの外のリンクは今までどおり', r['other'] == {'stopped': True, 'n': 1}, r)
        await c3.close(); await b.close()
asyncio.run(main()); srv.shutdown()
print('NG:', fails) if fails else print('すべてOK'); sys.exit(1 if fails else 0)
