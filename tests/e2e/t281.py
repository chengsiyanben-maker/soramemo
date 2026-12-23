import os, sys, json
HERE=os.path.dirname(os.path.abspath(__file__)); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# タブの並び（12/23 本人「変わらない」）：「タブを選ぶ」の一覧の番号・「いまのタブ帯」の見本・本物のタブ帯が、いつも同じ順（ホームは1番目）
#   前の撮影の構成（いまの空港がホームの左）や、その並びで保存した端末・サーバーの設定でも食い違わない。指での並べ替え・ON／OFF・完了・開き直しも確かめる
import asyncio, threading, http.server, socketserver, functools
from playwright.async_api import async_playwright
fails = []
def check(label, ok, detail=''):
    print(label, ok, detail if detail != '' else '')
    if not ok: fails.append(label)
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = socketserver.TCPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=WORK)); PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f'http://127.0.0.1:{PORT}/index_server_test.html'
ORDER = """(() => { const names = { 'ホーム':'home', '図鑑':'book', 'フライト':'log', '修行':'sg', 'いまの空港':'ops', '成績':'stats' };
  const list = [...document.querySelectorAll('#dTabs .tprow:not(.off)')].map(r => [+r.querySelector('.tpn').textContent, r.dataset.tp || 'home']);
  return { num:list.map(x => x[0]).join(), list:list.map(x => x[1]).join(),
    mini:[...document.querySelectorAll('#dTabs .tpbar .tpmini b span')].map(s => names[s.textContent.trim()]).join(),
    bar:[...document.querySelectorAll('nav.tabs button')].filter(b => !b.hidden).sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left).map(b => b.dataset.v).join() }; })()"""
BAR = "[...document.querySelectorAll('nav.tabs button')].filter(b => !b.hidden).map(b => b.dataset.v).join()"
async def same(pg, label, want):
    o = await pg.evaluate(ORDER); n = len(want.split(','))
    check(label, o['list'] == o['mini'] == o['bar'] == want and o['num'] == ','.join(str(i + 1) for i in range(n)), o)
async def ctx(b, init):
    c = await b.new_context(viewport={'width':390,'height':844}, has_touch=True, is_mobile=True, timezone_id='Asia/Tokyo')
    await c.add_init_script("localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.onboarded','1');" + init)
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}))
    return c
async def page(c, errs, login=False):
    pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto(URL); await pg.wait_for_load_state('load'); await pg.wait_for_timeout(800)
    if login: await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(1200)
    await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    return pg
# 指（タッチ）で ≡ を持って動かす
async def touch_drag(c, pg, frm, to):
    s = await c.new_cdp_session(pg); h = await pg.locator(frm).bounding_box(); t = await pg.locator(to).bounding_box()
    x, y0, y1 = h['x'] + h['width'] / 2, h['y'] + h['height'] / 2, t['y'] + t['height'] / 2 + (-10 if t['y'] < h['y'] else 10)
    await s.send('Input.dispatchTouchEvent', {'type':'touchStart', 'touchPoints':[{'x':x, 'y':y0}]})
    for k in range(1, 16):
        await s.send('Input.dispatchTouchEvent', {'type':'touchMove', 'touchPoints':[{'x':x, 'y':y0 + (y1 - y0) * k / 15}]}); await pg.wait_for_timeout(20)
    await s.send('Input.dispatchTouchEvent', {'type':'touchEnd', 'touchPoints':[]}); await pg.wait_for_timeout(400)
OLD = json.dumps({'off':{}, 'order':{}, 'tabs':['ops','home','book','log','sg']})
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); errs = []
        # 1. 本人の画面と同じ：いまの空港がホームより前のまま保存されている端末
        for per in ['spot', 'all']:
            c = await ctx(b, f"if(!localStorage.getItem('t.set')){{ localStorage.setItem('t.set','1'); localStorage.setItem('soramemo.persona','{per}'); localStorage.setItem('soramemo.layout', {json.dumps(OLD)}); }}")
            pg = await page(c, errs); await pg.evaluate("openTabPicker('test')"); await pg.wait_for_timeout(300)
            await same(pg, f'[{per}] 前の並びが残っていても、一覧・見本・タブ帯が同じ順:', 'home,ops,book,log,sg')
            await pg.screenshot(path=os.path.join(WORK, f't281_{per}.png'))
            await touch_drag(c, pg, '[data-tp-h="ops"]', '.tprow[data-tp="log"]')
            await same(pg, f'[{per}] 指で動かすと3つともその場で変わる:', 'home,book,log,ops,sg')
            await touch_drag(c, pg, '[data-tp-h="ops"]', '.tprow.lock')
            await same(pg, f'[{per}] いちばん上まで動かすとホームのすぐ次:', 'home,ops,book,log,sg')
            await touch_drag(c, pg, '[data-tp-h="sg"]', '.tprow[data-tp="book"]')
            await same(pg, f'[{per}] もう1つ動かす:', 'home,ops,sg,book,log')
            await pg.click('#dTabs [data-tp-off="sg"]'); await pg.wait_for_timeout(200)
            await same(pg, f'[{per}] OFF がその場で変わる:', 'home,ops,book,log')
            await pg.click('#dTabs [data-tp-on="sg"]'); await pg.wait_for_timeout(200)
            await same(pg, f'[{per}] ON にすると行の場所に戻る:', 'home,ops,sg,book,log')
            await pg.click('#dTabs .tpdone'); await pg.wait_for_timeout(200)
            check(f'[{per}] 完了のあとも残る:', await pg.evaluate(BAR) == 'home,ops,sg,book,log')
            await pg.reload(); await pg.wait_for_timeout(1000)
            check(f'[{per}] 開き直しても残る:', await pg.evaluate(BAR) == 'home,ops,sg,book,log', await pg.evaluate(BAR))
            await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); openTabPicker('test')"); await pg.wait_for_timeout(300)
            await same(pg, f'[{per}] 開き直しても3つが同じ:', 'home,ops,sg,book,log')
            await c.close()
        # 1b. どの保存の並びから、どの1行をどこへ動かしても、3つが同じ順になる（総当たり）
        c = await ctx(b, "localStorage.setItem('soramemo.persona','spot');"); pg = await page(c, errs); await pg.evaluate("openTabPicker('test')")
        bad = await pg.evaluate("""() => { const perm = a => a.length < 2 ? [a] : a.flatMap((x, i) => perm([...a.slice(0, i), ...a.slice(i + 1)]).map(r => [x, ...r])), out = []; let n = 0;
          const real = viewPrefsPush; viewPrefsPush = () => {};
          for(const p of perm(['ops','home','book','log','sg'])) for(let i = 0; i < 4; i++) for(let j = 0; j < 4; j++){ if(i === j) continue;
            LAYOUT = { off:{}, order:{}, tabs:[...p] }; TP.order = null; applyLayout(); const o = [...tpOrder()]; o.splice(j, 0, ...o.splice(i, 1)); tpReorder(o); n++;
            const r = """ + ORDER + """, want = ['home', ...o.filter(v => p.includes(v))].join(); if(r.list !== want || r.mini !== want || r.bar !== want) out.push([p.join(), i, j, r]); }
          viewPrefsPush = real; return [n, out.length, out[0]]; }""")
        check('どの並びから動かしても3つが同じ順（1440通り）:', bad[0] == 1440 and bad[1] == 0, bad)
        # 1c. 途中で指が取り消し（pointercancel）になっても、離した所の並びになる。ホームより上へ動かしたら、動かない理由を出す
        await pg.evaluate("LAYOUT = null; TP.order = null; loSave(); loChanged('test')")
        await pg.evaluate("""() => { const h = document.querySelector('[data-tp-h="ops"]'), r = h.getBoundingClientRect(), x = r.left + 22, y = r.top + 22;
          const pe = (t, y) => h.dispatchEvent(new PointerEvent(t, { bubbles:true, cancelable:true, pointerId:77, pointerType:'touch', clientX:x, clientY:y }));
          const te = (t, y) => h.dispatchEvent(new TouchEvent(t, { bubbles:true, cancelable:true, touches:t === 'touchend' ? [] : [new Touch({ identifier:1, target:h, clientX:x, clientY:y })] }));
          pe('pointerdown', y); te('touchmove', y + 10); pe('pointercancel', y + 10); te('touchmove', y + 70); te('touchend', y + 70); }""")
        await same(pg, '途中で pointercancel になっても並べ替わる:', 'home,book,ops,log')
        await touch_drag(c, pg, '[data-tp-h="book"]', '.tprow.lock')
        check('ホームより上へ動かすと理由を出す:', 'ホームはいつも1番目' in await pg.inner_text('#dTabs .tpmsg')); await same(pg, 'そのとき並びは変わらない:', 'home,book,ops,log')
        await c.close()
        # 2. 撮影の構成のまま（自分で変えていない）
        c = await ctx(b, "localStorage.setItem('soramemo.persona','spot');"); pg = await page(c, errs); await pg.evaluate("openTabPicker('test')"); await pg.wait_for_timeout(300)
        await same(pg, '撮影の構成のままでも3つが同じ:', 'home,ops,book,log')
        check('撮影の構成は、これまでどおりいまの空港から開く:', await pg.evaluate('currentView()') == 'ops'); await c.close()
        # 3. サーバーに前の並びが残っている人（ログイン）。動かすとサーバーにも残り、もう一度読んでも戻らない
        c = await ctx(b, "window.__viewPrefs = [{user_id:'u1', prefs:{base:'spot', layout:" + OLD + "}, fmt:3}];"); pg = await page(c, errs, True)
        await pg.evaluate("openTabPicker('test')"); await pg.wait_for_timeout(300)
        await same(pg, 'サーバーの前の並びでも3つが同じ:', 'home,ops,book,log,sg')
        await touch_drag(c, pg, '[data-tp-h="ops"]', '.tprow[data-tp="book"]'); await pg.wait_for_timeout(900)
        await same(pg, 'ログイン中に動かす:', 'home,book,ops,log,sg')
        sv = await pg.evaluate("__fake.db.user_view_prefs[0].prefs.layout.tabs.join()")
        check('サーバーにも同じ並びが残る:', sv == 'home,book,ops,log,sg', sv)
        await pg.evaluate("vpApply(__fake.db.user_view_prefs[0].prefs)"); await pg.wait_for_timeout(200)
        await same(pg, 'サーバーから読み直しても戻らない:', 'home,book,ops,log,sg'); await c.close()
        await b.close(); check('画面のエラーなし:', not errs, errs)
asyncio.run(main())
print('fails', fails); sys.exit(1 if fails else 0)
