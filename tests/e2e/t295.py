import os, sys, asyncio, json, shutil, subprocess, base64
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True); ROOT=os.path.dirname(WEB)
# t295 12/24 本人「ロード画面を作りたい」「記録の読み込みは、飛行機のホールディングが回るように」
#   1 ログインの控えがある人：読み終わるまで「ログイン」・0・「まだない」・「はじめての空港」と言わず、ホールディングの絵を出す（ホーム・図鑑・フライト）
#   2 読めたら絵が消えて数字が出る  3 読めなかったときはそう言い、絵は止まる  4 控えのない人は今までどおり  5 動きを減らす設定では回らない
#   6 iPhone のアプリ：起動の絵を外す合図（SoraDevice.ready）を1回だけ送る
#   7 起動の静止画（Splash.png）が SceneDelegate.swift の形と同じ（ずれると、動きだすときに絵が跳ぶ。直すとき：node tools/sky_launch.mjs）
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
INIT = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');"
KEPT = "window.__startSession = true; if(!sessionStorage.getItem('k')){ sessionStorage.setItem('k','1'); localStorage.setItem('sb-fake-auth-token', JSON.stringify({ refresh_token:'r', access_token:'a', user:{ id:'u1', email:'test@example.com' } })); }"
HOME = """(() => { const s = document.getElementById('homeStrip'), vis = e => !!e && e.getClientRects().length > 0; return { mp:document.getElementById('mpLabel').textContent, gate:vis(document.getElementById('homeGate')),
  hold:vis(s.querySelector('.hold svg')), moves:s.querySelectorAll('animateMotion').length, text:s.innerText.trim(), zero:vis(document.getElementById('hsAp')), first:!!document.querySelector('#nearDist .first'), f3:vis(document.getElementById('first3')) }; })()"""
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_t295.html'))
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        async def page(init, wait_sb=True, sbjs=True, **kw):
            c = await b.new_context(viewport={'width':390,'height':844}, geolocation={'latitude':35.5494,'longitude':139.7798,'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo', **kw)
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', (lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript')) if sbjs else (lambda r: r.abort()))
            await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.abort())
            await c.add_init_script(INIT + init); pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
            await pg.goto('file://'+os.path.join(WORK,'index_t295.html')); await pg.wait_for_function('typeof render === "function"' + (' && typeof sb !== "undefined" && !!sb' if wait_sb else '')); await pg.wait_for_timeout(1200)
            return c, pg
        async def until(pg, js):
            for _ in range(60):
                if await pg.evaluate(js): return True
                await pg.wait_for_timeout(250)
            return False
        # 0 部品（supabase-js）が届く前から、ログアウトに見えない
        c = await b.new_context(viewport={'width':390,'height':844}); await c.route('https://cdn.jsdelivr.net/**', lambda r: None); await c.add_init_script(INIT + KEPT)
        pg = await c.new_page(); await pg.goto('file://'+os.path.join(WORK,'index_t295.html'), wait_until='commit'); await until(pg, 'typeof render === "function" && !!document.querySelector("#homeStrip .hold")')
        h = await pg.evaluate(HOME); check('0 部品が届く前：「ログイン」と 0 を出さない', h['mp'] == 'マイページ' and h['hold'] and not h['zero'] and not h['gate'], h); await c.close()
        # 1・2
        c, pg = await page(KEPT + ' window.__netDelay = 6000;')
        h = await pg.evaluate(HOME); check('1 ホーム：ホールディングの絵と「読み込んでいます」', h['hold'] and h['moves'] == 1 and '読み込んでいます' in h['text'] and not h['zero'] and not h['first'] and not h['f3'] and h['mp'] == 'マイページ', h)
        await pg.evaluate("goTab('book')"); t = await pg.inner_text('#v-book'); check('1 図鑑：0 と言わない', '記録を読み込んでいます' in t and 'ここに付きます' not in t and await pg.evaluate("![...document.querySelectorAll('#v-book .zk-ap .ft')].some(e => e.textContent.includes('まだ'))"))
        await pg.evaluate("goTab('log')"); t = await pg.inner_text('#v-log'); check('1 フライト：0便と言わない', '記録を読み込んでいます' in t and 'まだフライトは' not in t and not await pg.query_selector('#v-log .yrnums'))
        await until(pg, 'S.flights.length > 0'); await pg.wait_for_timeout(400)
        check('2 読めたらフライトが出る', '読み込んでいます' not in await pg.inner_text('#v-log') and bool(await pg.query_selector('#v-log .yrnums')))
        await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(300); h = await pg.evaluate(HOME); check('2 読めたらホームの数字が出る', h['zero'] and not h['hold'], h); await c.close()
        # 3
        c, pg = await page(KEPT + ' window.__qFail = true;')
        h = await pg.evaluate(HOME); check('3 読めなかった：そう言い、絵は止まる', '読み込めませんでした' in h['text'] and h['moves'] == 0 and not h['zero'], h)
        await pg.evaluate("window.__qFail = false; dispatchEvent(new Event('online'))"); await until(pg, 'S.flights.length > 0'); await pg.wait_for_timeout(400)
        h = await pg.evaluate(HOME); check('3 電波が戻ると数字が出る（読んだだけで +1 と言わない）', h['zero'] and not h['hold'] and '+' not in h['text'], h); await c.close()
        c, pg = await page(KEPT, wait_sb=False, sbjs=False)
        h = await pg.evaluate(HOME); check('3 部品が読めないとき：回りつづけない', '読み込めませんでした' in h['text'] and h['moves'] == 0, h); await c.close()
        # 4
        c, pg = await page('window.__noSession = true;')
        h = await pg.evaluate(HOME); check('4 控えのない人は「ログイン」', h['mp'] == 'ログイン' and not h['hold'], h); await c.close()
        c, pg = await page('window.__noSession = true; ' + KEPT.replace('window.__startSession = true;', ''))
        await pg.evaluate("localStorage.removeItem('sb-fake-auth-token'); user = null; reload()"); await pg.wait_for_timeout(400)
        h = await pg.evaluate(HOME); check('4 ログアウトしたら「ログイン」に戻る', h['mp'] == 'ログイン' and not h['hold'], h); await c.close()
        # 5
        c, pg = await page(KEPT + ' window.__netDelay = 6000;', reduced_motion='reduce')
        h = await pg.evaluate(HOME); check('5 動きを減らす設定では回らない', h['hold'] and h['moves'] == 0, h); await c.close()
        # 6
        for nm, init in (('控えあり', KEPT + ' window.__netDelay = 6000;'), ('控えなし', 'window.__noSession = true;')):
            c, pg = await page(init + """ window.__rdy = 0; const px = new Proxy({}, { get:(_, k) => k === 'then' ? undefined : async () => { if(k === 'ready') window.__rdy++; return {}; } });
              window.Capacitor = { isNativePlatform:() => true, getPlatform:() => 'ios', Plugins:new Proxy({}, { get:() => px }), registerPlugin:() => px };""")
            await pg.wait_for_timeout(1000); n = await pg.evaluate('[NATIVE, window.__rdy]'); check(f'6 アプリ：起動の絵を外す合図を1回（{nm}）', n == [True, 1], n); await c.close()
        # 7
        svg = subprocess.run(['node', os.path.join(ROOT, 'tools/sky_launch.mjs'), '--svg'], capture_output=True, text=True, check=True).stdout
        png = base64.b64encode(open(os.path.join(ROOT, 'ios-app/ios/App/App/Assets.xcassets/Splash.imageset/Splash.png'), 'rb').read()).decode()
        pg = await b.new_page()
        n = await pg.evaluate('''async ([svg, png]) => { const px = async src => { const i = new Image(); i.src = src; await i.decode(); const c = document.createElement('canvas'); c.width = c.height = 422; const x = c.getContext('2d'); x.drawImage(i, 0, 0, 422, 422); return x.getImageData(0, 0, 422, 422).data; };
          const a = await px('data:image/svg+xml;base64,' + btoa(svg)), b = await px('data:image/png;base64,' + png); let n = 0; for(let i = 0; i < a.length; i++) if(Math.abs(a[i] - b[i]) > 90) n++; return n; }''', [svg, png])
        check('7 起動の静止画と動く絵の形が同じ', n < 200, n); await pg.close()
        await b.close()
    check('エラーなし', not errs, errs[:3])
    print('NG:' + ', '.join(fails) if fails else 'ALL OK'); sys.exit(1 if fails else 0)
asyncio.run(main())
