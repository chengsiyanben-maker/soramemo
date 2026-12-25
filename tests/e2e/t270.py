import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t270 12/22 本人「もどれない」：iPhone の上の余白（時計・電波・電池）がある状態で
#   1 1便のくわしい所の「‹ フライト」「共有」鉛筆が時計の下にあり、送ったあとも押せる
#   2 まるごとの画面は全部、戻る・閉じるが時計の下にあり、送ったあとも押して閉じられる
#   3 小さい窓とシートは、中身が長くても上の端が時計にかからない
from playwright.async_api import async_playwright
TOP = 62
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');"
SETUP = """() => { const id = i => IATA[i].id, T = s => Date.parse('2026-12-' + s + ':00+09:00');
  S = blank(); S.flights = [{id:'f3',from:id('CTS'),to:id('HND'),dep:T('20T21:31'),arr:T('20T23:33'),km:820,airline:'JL',no:'JL530',fare:null,seat:null,price:null}];
  S.checkins = [{a:id('HND'),t:T('20T23:40'),acc:20,term:null}]; goTab('log'); render(); }"""
CLOSE = "document.querySelectorAll('dialog[open]').forEach(d => d.close())"
# まるごとの画面の開き方（本物の開く関数。中身がサーバー待ちの所は、上の並びが出た所まで）
FULL = {'dGuide':"guideOpen()", 'dAfter':"$('dAfterBody').innerHTML = afListHTML(); $('dAfter').showModal()",
 'dFbView':"fbOpenView('f3')", 'dCal':"CAL.st = 'read'; calRender(); $('dCal').showModal()", 'dSpecial':"openSpecial()", 'dPlane':"openPlane('JA801A')", 'dAircraft':"openAircraft('JA14XJ',{type:'A359',air:'JAL'})", 'dThatDay':"openThatDay()", 'dTrend':"openTrend()",
 'dPins':"pinListOpen()", 'dSpotSel':"openSpSel()", 'dSpotCond':"openSpCond()", 'dData':"openData()", 'dAtc':"openAtc()", 'dAtcFeed':"openAtcFeed()",
 'dAtcTaxi':"openAtcTaxi({at:new Date().toISOString(),callsign:'JL530',items:[{k:'taxi',via:['A','B'],to:'SPOT 5'}]})", 'dAtcJoin':"openAtcJoin()", 'dSpotPush':"openSpPush()",
 'dSpotInfo':"(() => { const n = OPS_SPOTS.HND[0][0]; SP_INFO.set('HND', { at:Date.now(), rows:new Map([[n, { name:n, open_kind:'always' }]]) }); $('dSpotInfoBody').innerHTML = spInfoHTML('HND', OPS_SPOTS.HND[0][0]); $('dSpotInfo').showModal(); })()",
 'dLayout':"openLayout('home')", 'dHomeEd':"openHomeEd()", 'dSettings':"openMyPage()", 'dShugyo':"SG_PAGE = 'main'; $('dShugyo').showModal(); renderShugyo()", 'dGa':"openGa('set')", 'dP3':"p3Open('B738')",
 'dAuth':"authOpen('login')", 'dShare':"openShare(Object.assign(document.createElement('canvas'),{width:300,height:300}),'a.png')" }
TOPS = """(id) => { const d = $(id); if(!d || !d.open) return null; d.scrollTop = 0;
  const v = [...d.querySelectorAll('button,a,h2,h3,input')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4 && getComputedStyle(e).visibility !== 'hidden'; });
  const t = v.map(e => [Math.round(e.getBoundingClientRect().top), e.textContent.trim().slice(0, 14) || e.getAttribute('aria-label')]).sort((a, b) => a[0] - b[0]); return t[0] || []; }"""
BACK = """(id) => { const d = $(id), body = d.querySelector('.dlg'); if(!d.querySelector('.t270')) body.insertAdjacentHTML('beforeend', '<div class="t270" style="height:2400px"></div>'); d.scrollTop = 900;
  const v = [...d.querySelectorAll('button')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 4 && r.height > 4 && r.bottom > 0 && r.top < 180; }).filter(e => /[‹×✕]|戻|閉じる|やめ/.test(e.textContent + (e.getAttribute('aria-label') || '')) || e.matches('.mp-back,.fbback,.sg-back,[data-close]'));
  const e = v[0]; if(!e) return { sc:d.scrollTop, none:true }; const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
  return { sc:d.scrollTop, top:Math.round(r.top), h:Math.round(r.height), x, y, hit:e.contains(document.elementFromPoint(x, y)), t:e.textContent.trim().slice(0, 12) }; }"""
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_t270.html'))
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context(viewport={'width':440,'height':956}, timezone_id='Asia/Tokyo'); await c.add_init_script(LS); c.set_default_timeout(6000)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        await pg.goto('file://'+os.path.join(WORK,'index_t270.html')); await pg.wait_for_function('typeof fbOpenView === "function"'); await pg.wait_for_timeout(800)
        cdp = await c.new_cdp_session(pg); await cdp.send('Emulation.setSafeAreaInsetsOverride', {'insets':{'top':TOP,'bottom':34}})
        await pg.evaluate("OPS_AP = 'HND'"); await pg.evaluate(SETUP)
        # ---- 1 1便のくわしい所（本人の画面）
        await pg.click('#flights .fbrow[data-fbv=f3]'); await pg.wait_for_timeout(200)
        for w, h in ((440, 956), (375, 812), (320, 568)):
            await pg.set_viewport_size({'width':w,'height':h})
            r = await pg.evaluate("(() => { const d = $('dFbView'); d.scrollTop = 0; return [...d.querySelectorAll('.fvtop button')].map(e => { const r = e.getBoundingClientRect(); return [Math.round(r.top), r.left >= 0 && r.right <= innerWidth, Math.round(r.height)]; }); })()")
            check(f'1 上の3つのボタンが時計の下（{w}×{h}）', len(r) == 3 and all(x[0] >= TOP and x[1] and x[2] >= 44 for x in r), r)
        await pg.set_viewport_size({'width':440,'height':956})
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'] + '-view.png')
        await pg.evaluate("$('dFbView').scrollTop = 300"); await pg.wait_for_timeout(100)
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'] + '-view2.png')
        await pg.evaluate("$('dFbView').scrollTop = 0"); r = await pg.evaluate("(() => { const r = document.querySelector('#dFbView .fbback').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        await pg.mouse.click(*r); check('1 「‹ フライト」を押すと戻る', not await pg.evaluate("$('dFbView').open") and await pg.locator('#flights .fbrow').first.is_visible())
        # ---- 2 まるごとの画面を全部
        for d, js in FULL.items():
            await pg.evaluate(CLOSE)
            try: await pg.evaluate("js => { Promise.resolve((0, eval)(js)).catch(e => { window.__e270 = String(e); }); }", js)
            except Exception as e: print('   開けない', d, str(e)[:160])
            await pg.wait_for_timeout(350); t = await pg.evaluate(TOPS, d)
            check(f'2 {d}：いちばん上の部品が時計の下', bool(t) and t[0] >= TOP, t)
            if not t: continue
            if os.environ.get('SHOT'): await pg.screenshot(path=f"{os.environ['SHOT']}-{d}.png")
            if d in ('dAuth', 'dShare'): continue   # 上に残さない形（上まで戻せば押せる。上の高さは見た）
            r = await pg.evaluate(BACK, d); ok = not r.get('none') and r['top'] >= TOP and r['hit']
            check(f'2 {d}：送ったあとも戻る・閉じるが押せる', ok, r)
            if ok: await pg.mouse.click(r['x'], r['y']); await pg.wait_for_timeout(150); check(f'2 {d}：押すと閉じる', not await pg.evaluate("d => $(d).open", d))
        # ---- 3 小さい窓とシート
        await pg.evaluate(CLOSE)
        for w, h in ((440, 956), (375, 812)):
            await pg.set_viewport_size({'width':w,'height':h})
            r = await pg.evaluate("""(full) => [...document.querySelectorAll('dialog[id]')].filter(d => !full.includes(d.id) && !['dAp3d'].includes(d.id)).map(d => { const b = d.querySelector('.dlg') || d; const s = document.createElement('div'); s.style.cssText = 'height:2400px;flex:none'; b.append(s); d.showModal(); const y = Math.round(d.getBoundingClientRect().top); d.close(); s.remove(); return [d.id, y]; }).filter(x => x[1] < 62)""", list(FULL))
            check(f'3 長い中身でも上の端が時計の下（{w}×{h}）', r == [], r)
        await b.close()
    check('ページのエラーなし', not errs, errs[:3])
    print('失敗', fails); print('errors', errs)
    sys.exit(1 if fails else 0)
asyncio.run(main())
