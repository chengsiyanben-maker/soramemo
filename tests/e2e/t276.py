import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t276 12/23 本人「戻れない」（フライトログの見直しの画面。閉じるがいちばん下にしかなく、つまみは引いても動かなかった）
#   1 フライトログの画面：× と「‹ 一覧」がいつも上に見え、時計にかからず、押すと閉じる・もどる
#   2 上をつかんで下へ引くと閉じる。少しだけなら戻る。中身を送った途中・地図・ボタンからは閉じない
#   3 下から出るシート・小さい窓は、開いてすぐ（送らなくても）閉じる・やめるの類が押せる
#   4 どのシートも下へ引いて閉じられる。カメラの説明（審査 5.1.1(iv)）だけは × も引いて閉じるも無い
from playwright.async_api import async_playwright
TOP = 62
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
INIT = """localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');
const t0 = Date.parse('2026-12-23T16:33:00+09:00'), p = [];
for(let i = 0; i <= 85; i++){ const f = i / 85; p.push([t0 + i * 60000, +(35.55 - f * 2).toFixed(5), +(139.78 - f * 6.1).toFixed(5), Math.round(Math.sin(Math.PI * f) * 7500), Math.round(Math.sin(Math.PI * f) * 195)]); }
localStorage.setItem('soramemo.gpslog', JSON.stringify([{ id:'g1', start:t0, end:p[85][0], stop:p[85][0], label:'フライト', p }]));"""
SETUP = """() => { const id = i => IATA[i].id, T = s => Date.parse('2026-12-' + s + ':00+09:00');
  S = blank(); S.flights = [{id:'f3',from:id('CTS'),to:id('HND'),dep:T('20T21:31'),arr:T('20T23:33'),km:820,airline:'JL',no:'JL530',fare:null,seat:null,price:null}];
  S.checkins = [{a:id('HND'),t:T('20T23:40'),acc:20,term:null}]; OPS_AP = 'HND'; goTab('log'); render(); }"""
CLOSE = "document.querySelectorAll('dialog[open]').forEach(d => d.close())"
# 開き方（できるだけ本物の開く関数）
OPEN = {
 'dGps':"gpsOpen('log')", 'dFlight':"openFlight('f3')", 'dBP':"showBP('<h3>読み取った搭乗券</h3><p>あ</p>')", 'dGuide':"$('dGuide').showModal()", 'dScan':"$('dScan').showModal()",
 'dFb':"fbOpen('t')", 'dFbShare':"fbOpenShare('f3')", 'dFbYears':"fbOpenYears()", 'dTabs':"openTabPicker('t')", 'dViews':"openViewSheet('log')", 'dReset':"$('dResetBody').innerHTML = rsHTML(); $('dReset').showModal()",
 'dOpsSrc':"opsHubSrc()", 'dRotConf':"$('dRotConfBody').innerHTML = predConfHTML(); $('dRotConf').showModal()", 'dOpsAp':"renderOpsApPicker(['CTS','HND']); $('dOpsAp').showModal()",
 'dPin':"PIN_SHEET = { k:'AP:HND', mode:'edit' }; $('dPinBody').innerHTML = pinAskHTML('AP:HND'); $('dPin').showModal()",
 'dObReg':"obRegOpen({ a:IATA.HND, term:null })", 'dSgViews':"openSgViews()", 'dAirport':"openAirport(IATA.HND.id)",
 'dNear':"HOME_NEAR = { a:IATA.HND, others:[], civ:null }; openNearAll()", 'dFsug':"fsugOpenSheet(IATA.HND)",
 'dNvSheet':"$('dNvSheetBody').innerHTML = '<div class=\"sph\"><span class=\"grab\"></span></div><div class=\"t\"><h3>印を押すには、位置が要ります</h3></div><div class=\"nvbt\"><button data-nv=\"demo\">デモで試す</button><button data-nv=\"settings\">設定を開く</button></div>'; $('dNvSheet').showModal()",
}
SEE = """(id) => { const d = $(id); if(!d.open) return null; const top = Math.round(d.getBoundingClientRect().top);
  const v = [...d.querySelectorAll('button')].filter(e => { const r = e.getBoundingClientRect(); if(r.width < 24 || r.height < 24 || r.top < 0 || r.bottom > innerHeight) return false; return e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); })
    .filter(e => /^[×✕]$|戻|もどる|閉じる|やめ|完了|あとで|とばす/.test(e.textContent.trim()) || /閉じる/.test(e.getAttribute('aria-label') || ''));
  return { top, t:v.map(e => e.textContent.trim().slice(0, 8)), y:v[0] && Math.round(v[0].getBoundingClientRect().top) }; }"""
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_t276.html'))
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []; SHOT = os.environ.get('SHOT')
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get('CHROME') or None)
        c = await b.new_context(viewport={'width':440,'height':956}, timezone_id='Asia/Tokyo', has_touch=True, is_mobile=True, device_scale_factor=2 if SHOT else 1); await c.add_init_script(INIT); c.set_default_timeout(6000)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.abort())
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        await pg.goto('file://'+os.path.join(WORK,'index_t276.html')); await pg.wait_for_function('typeof gpsOpen === "function"'); await pg.wait_for_timeout(800)
        cdp = await c.new_cdp_session(pg); await cdp.send('Emulation.setSafeAreaInsetsOverride', {'insets':{'top':TOP,'bottom':34}})
        await pg.evaluate(SETUP)
        async def drag(x, y, dy, steps=8, wait=16, mid=None):   # 本物の指（touch）
            await cdp.send('Input.dispatchTouchEvent', {'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
            for i in range(1, steps + 1):
                await cdp.send('Input.dispatchTouchEvent', {'type':'touchMove','touchPoints':[{'x':x,'y':y + dy * i / steps}]}); await pg.wait_for_timeout(wait)
                if mid and i == steps // 2: await pg.evaluate(mid)
            await cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd','touchPoints':[]}); await pg.wait_for_timeout(350)
        box = lambda id: pg.evaluate("id => { const r = $(id).getBoundingClientRect(); return [r.left + r.width / 2, r.top]; }", id)
        isopen = lambda id: pg.evaluate("id => $(id).open", id)
        openlog = "gpsOpen('log'); document.querySelector('#gpsBody [data-glog=open]').click()"
        # ---- 1
        for w, h in ((440, 956), (375, 667), (320, 568)):
            await pg.set_viewport_size({'width':w,'height':h}); await pg.evaluate(CLOSE); await pg.wait_for_timeout(60); await pg.evaluate(openlog); await pg.wait_for_timeout(450)
            for sc in (0, 600):
                r = await pg.evaluate("""sc => { $('dGps').scrollTop = sc; return ['.gpsx','#gpsBack'].map(q => { const e = document.querySelector('#dGps ' + q), r = e.getBoundingClientRect(); return [Math.round(r.top), Math.round(r.width), Math.round(r.height), e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))]; }); }""", sc)
                check(f'1 × と ‹ 一覧 が時計の下で押せる（{w}×{h}・送り {sc}）', all(x[0] >= TOP and x[1] >= 44 and x[2] >= 44 and x[3] for x in r), r)
            if SHOT and w != 320: await pg.evaluate("$('dGps').scrollTop = 0"); await pg.screenshot(path=f'{SHOT}-log-{w}.png')
        await pg.set_viewport_size({'width':440,'height':956}); await pg.evaluate("$('dGps').scrollTop = 600")
        await pg.tap('#gpsBack'); r = await pg.evaluate("({ v:GPS.view, back:$('gpsBack').hidden, sc:$('dGps').scrollTop })"); check('1 「‹ 一覧」で一覧にもどる（一覧では消える）', r == {'v':'logs','back':True,'sc':0}, r)
        await pg.evaluate(openlog); await pg.evaluate("$('dGps').scrollTop = 600"); await pg.tap('#dGps .gpsx'); check('1 × で閉じる', not await isopen('dGps'))
        # ---- 2
        await pg.evaluate(openlog); await pg.wait_for_timeout(400); x, y = await box('dGps')
        await drag(x, y + 12, 40, 8, 40); check('2 少し引いただけなら元に戻る', await isopen('dGps') and await pg.evaluate("$('dGps').style.transform") == '')
        await drag(x, y + 12, 220); check('2 つまみを下へ引くと閉じる', not await isopen('dGps') and await pg.evaluate("$('dGps').style.transform") == '')
        await pg.evaluate(openlog); await pg.wait_for_timeout(400); await pg.evaluate("$('dGps').scrollTop = 300"); await drag(x, y + 12, 220); check('2 送った途中でも、つまみなら閉じる', not await isopen('dGps'))
        await pg.evaluate(openlog); await pg.wait_for_timeout(400); await pg.evaluate("$('dGps').scrollTop = 500"); await drag(x, y + 300, 220); r = await pg.evaluate("$('dGps').scrollTop"); check('2 中身を送る指では閉じない（送れる）', await isopen('dGps') and r < 500, r)
        await pg.evaluate("$('dGps').scrollTop = 0"); m = await pg.evaluate("(() => { const r = $('glogLeaf').getBoundingClientRect(); return [r.left + r.width / 2, r.top + 30]; })()"); await drag(*m, 200); check('2 地図の上から引いても閉じない', await isopen('dGps'))
        await pg.evaluate(CLOSE); await pg.wait_for_timeout(60); await pg.evaluate("gpsOpen('live')"); await pg.wait_for_timeout(400); x, y = await box('dGps'); await drag(x, y + 12, 220, mid="gpsRender()"); check('2 引いている間に描き直されても閉じる', not await isopen('dGps'))
        # ---- 3・4
        for w, h in ((440, 956), (375, 667)):
            await pg.set_viewport_size({'width':w,'height':h})
            for d, js in OPEN.items():
                await pg.evaluate(CLOSE); await pg.wait_for_timeout(60)
                try: await pg.evaluate("async js => { await (0, eval)('(async () => { ' + js + ' })()'); }", js)
                except Exception as e: print('   開けない', d, str(e)[:200])
                await pg.wait_for_timeout(420); r = await pg.evaluate(SEE, d)
                check(f'3 {d}：開いてすぐ閉じるものが見える（{w}×{h}）', bool(r) and bool(r['t']), r)
                if not r: continue
                if SHOT and w == 375: await pg.screenshot(path=f'{SHOT}-{d}.png')
                if await pg.evaluate("d => $(d).matches('.psheet,.spsheet')", d):
                    check(f'4 {d}：時計にかからない（{w}×{h}）', r['top'] >= TOP, r['top'])
                    x, y = await box(d); await drag(x, y + 14, 260); check(f'4 {d}：下へ引いて閉じる（{w}×{h}）', not await isopen(d))
        await pg.evaluate(CLOSE); await pg.wait_for_timeout(60); await pg.evaluate("$('dNvSheetBody').innerHTML = '<div class=\"sph\"><span class=\"grab\"></span></div><h3>カメラで読みます</h3><div class=\"nvbt\"><button data-nv=\"perm-next\">次へ</button></div>'; $('dNvSheet').showModal()"); await pg.wait_for_timeout(400)
        x, y = await box('dNvSheet'); await drag(x, y + 14, 260); r = await pg.evaluate("({ open:$('dNvSheet').open, x:!!document.querySelector('#dNvSheet .cxtop') })"); check('4 カメラの説明には × を付けず、引いても閉じない', r == {'open':True,'x':False}, r)
        await b.close()
    check('ページのエラーなし', not errs, errs[:3])
    print('失敗', fails); sys.exit(1 if fails else 0)
asyncio.run(main())
