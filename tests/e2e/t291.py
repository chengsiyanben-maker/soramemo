import os, sys, json, asyncio, importlib.util, base64
# t291 12/23 フライトログの画面に重ねて入れた3つ（#394 戻るボタン・#399 Wi‑Fi の読み取りの記録・#400 3D）が一緒に動くか
#   1 同じ画面に、× と「‹ 一覧」・3Dと地図の切り替え・Wi‑Fi の読み取りの記録が出る
#   2 3D の上を下へなぞっても閉じない（機体を回す）。つまみを引くと閉じて、3D も片づく
#   3 3D のまま「‹ 一覧」→ 開き直す・消すの確かめ（描き直し）でも、3D が出直す
#   4 本番と同じ決まり（CSP）のまま、地面の写真を読んで貼れる
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, 't290.py'), encoding='utf-8').read().rsplit('asyncio.run(main())', 1)[0]   # 道すじ・配る用の置き方は t290 と同じものを使う
exec(compile(src.replace("'glog3d'", "'glog3all'"), 't290.py', 'exec'))
TOP = 62; JPG = os.path.join(HERE, 'fixtures', 'photo.jpg')
async def main2():
    port = serve(); errs = []; csp = []; tiles = []
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo', has_touch=True, is_mobile=True)
        await c.add_init_script("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');")
        H = {'Access-Control-Allow-Origin': '*'}
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript', headers=H))
        await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/build/**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers=H))
        await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', lambda r: r.fulfill(path=MESHOPT, content_type='application/javascript', headers=H))
        async def tile(r):
            if 'seamlessphoto' in r.request.url: tiles.append(r.request.url); await r.fulfill(path=JPG, content_type='image/jpeg', headers=H)
            else: await r.fulfill(status=404, body='')
        await c.route('https://cyberjapandata.gsi.go.jp/**', tile)
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: csp.append(m.text[:300]) if 'Content Security Policy' in m.text or 'Content-Security-Policy' in m.text else None)
        await pg.goto(f'http://127.0.0.1:{port}/index.html'); await pg.wait_for_function('typeof gpsOpen === "function"', timeout=30000); await pg.wait_for_timeout(800)
        cdp = await c.new_cdp_session(pg); await cdp.send('Emulation.setSafeAreaInsetsOverride', {'insets':{'top':TOP,'bottom':34}})
        await pg.evaluate(LOG)
        await pg.evaluate("""(() => { const L = JSON.parse(localStorage.getItem('soramemo.gpslog')); L[0].wx = { intelsat:{ n:12, use:9, first:{ aboveSeaLevel:'28000.5' }, keys:['flightInfo.latitude'] }, panasonic:{ n:0, use:0, err:'net -1003' } };
          localStorage.setItem('soramemo.gpslog', JSON.stringify(L)); document.querySelectorAll('dialog[open]').forEach(d => d.close()); gpsOpen('log'); })()""")
        await pg.tap('[data-glog="open"][data-id="gk"]'); await pg.wait_for_timeout(500)
        async def drag(x, y, dy, dx=0):
            await cdp.send('Input.dispatchTouchEvent', {'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
            for i in range(1, 9):
                await cdp.send('Input.dispatchTouchEvent', {'type':'touchMove','touchPoints':[{'x':x + dx * i / 8,'y':y + dy * i / 8}]}); await pg.wait_for_timeout(16)
            await cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd','touchPoints':[]}); await pg.wait_for_timeout(400)
        async def ready():   # wait_for_function は CSP（eval の禁止）で止まるので、少しずつ見る
            for _ in range(300):
                if await pg.evaluate("!!(GLOG3 && GLOG3.pl && GLOG3.a && document.querySelector('#glog3Load').hidden)"): return True
                await pg.wait_for_timeout(100)
            print('   3D がまだ：', await pg.evaluate("document.querySelector('#glog3Load') && document.querySelector('#glog3Load').innerText")); return False
        HIT = """() => ['#dGps .gpsx','#gpsBack','[data-glog="v3"]','[data-glog="v2"]'].map(q => { const e = document.querySelector(q); if(!e) return q + ' がない'; const r = e.getBoundingClientRect();
          return r.top >= 62 && e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)) ? '' : q + ' を押せない ' + Math.round(r.top); }).filter(Boolean)"""
        r = await pg.evaluate(HIT); check('1 ×・‹ 一覧・3D・地図 のボタンが押せる', r == [], r)
        r = await pg.evaluate("(() => { const d = document.querySelector('#gpsBody details.ifwnote'); if(!d) return ''; d.open = true; const t = d.textContent; d.open = false; return t; })()")
        check('1 同じ画面に Wi‑Fi の読み取りの記録', 'aboveSeaLevel=28000.5' in r and 'net -1003' in r, r)
        await pg.tap('[data-glog="v3"]'); check('1 3D が出る', await ready()); await pg.wait_for_timeout(1500)
        r = await pg.evaluate(HIT); check('1 3D でも ×・‹ 一覧・切り替えが押せる', r == [], r)
        r = await pg.evaluate("!!document.querySelector('#gpsBody details.ifwnote')"); check('1 3D でも Wi‑Fi の読み取りの記録がある', r)
        # 4
        check('4 地面の写真を読む', len(tiles) > 0, tiles[:2]); check('4 本番と同じ決まり（CSP）に止められない', not csp, csp[:3])
        if SHOTS: await pg.screenshot(path=os.path.join(SHOTS, 't291-3d.png'))
        # 2
        cv = "(() => { const r = document.querySelector('#glog3Cv').getBoundingClientRect(); return [r.left + r.width / 2, r.top + 30]; })()"
        cam = "[GLOG3.cam.position.x - GLOG3.pl.position.x, GLOG3.cam.position.y - GLOG3.pl.position.y, GLOG3.cam.position.z - GLOG3.pl.position.z]"
        a = await pg.evaluate(cam); m = await pg.evaluate(cv); await drag(*m, 200, 60); await pg.wait_for_timeout(300); z = await pg.evaluate("$('dGps').open && GLOG3 ? " + cam + " : null")
        check('2 3D の上を下へなぞっても閉じず、機体が回る', bool(z) and sum(abs(i - j) for i, j in zip(a, z)) > 5, [a, z])
        # 3
        await pg.evaluate("$('dGps').scrollTop = 0"); await pg.tap('#gpsBack'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ v:GPS.view, g:GLOG3 === null, back:$('gpsBack').hidden })"); check('3 3D から「‹ 一覧」でもどり、3D は片づく', r == {'v':'logs','g':True,'back':True}, r)
        await pg.tap('[data-glog="open"][data-id="gk"]'); check('3 開き直しても 3D が出る', await ready())
        await pg.evaluate("document.querySelector('[data-glog=\"del\"]').click()"); check('3 「このログを消す」の確かめで描き直しても 3D が出る', await ready() and await pg.evaluate("document.querySelector('#glog3Cv').isConnected && GLOG3 && glogList().length === 1"))
        await pg.evaluate("$('dGps').scrollTop = 0"); r = await pg.evaluate("(() => { const r = $('dGps').getBoundingClientRect(); return [r.left + r.width / 2, r.top + 12]; })()"); await drag(*r, 240)
        r = await pg.evaluate("({ o:$('dGps').open, g:GLOG3 === null })"); check('2 つまみを引くと閉じて、3D も片づく', r == {'o':False,'g':True}, r)
        await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main2())
