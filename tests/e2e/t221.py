import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 見た目の基準表（12/3 本人 OK・design/tokens #268）
#   下のタブの名前 12px（タブの高さは前のまま 62px 前後）・5つの画面で見えている字は 12px 以上・字の大きさは7段（＋40px 以上の大きな数字）・
#   カードの内側の 1px は #DCE1E8・数字は等幅・会社コードの淡い札（JL・NH・ほかは灰。夜と紺の時刻表は暗い地）
import asyncio, json
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
now = datetime.now(timezone.utc)
iso = lambda m: (now + timedelta(minutes=m)).isoformat()
res = []
def check(name, ok, extra=''):
    res.append((name, bool(ok))); print(('OK  ' if ok else 'NG  ') + name + (f'  {extra}' if extra and not ok else ''))
FONTS = r"""(() => { const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const out = {}; const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (tw.nextNode()) { const n = tw.currentNode; if (!n.textContent.trim()) continue; const e = n.parentElement; if (!e || !vis(e) || e.closest('svg,.leaflet-container,canvas,.maplibregl-map,#map')) continue;
    const f = getComputedStyle(e).fontSize; (out[f] = out[f] || []).push(n.textContent.trim().slice(0, 12)); }
  return out; })()"""
BOARD = {'iata': 'HND', 'now': iso(0), 'hours': [{'h': h, 'flights': 0, 'late': 2 if h == 9 else 0, 'cancel': 1 if h == 9 else 0, 'ref': 0} for h in range(24)],
         'bad': [{'dir': 'arr', 'flight': 'JL904', 'other': 'OKA', 'sched': iso(-30), 'est': iso(-5), 'late': 25, 'cancelled': False, 'intl': False},
                 {'dir': 'dep', 'flight': 'NH469', 'other': 'OKA', 'sched': iso(-20), 'cancelled': True, 'intl': False},
                 {'dir': 'arr', 'flight': 'BC514', 'other': 'UKB', 'sched': iso(-40), 'est': iso(-10), 'late': 30, 'cancelled': False, 'intl': False}],
         'next_arr': [{'flight': 'JL502', 'other': 'CTS', 'sched': iso(10), 'aircraft': 'A359', 'intl': False, 't': iso(10)},
                      {'flight': 'NH52', 'other': 'CTS', 'sched': iso(20), 'aircraft': 'B772', 'intl': False, 't': iso(20)},
                      {'flight': 'BC514', 'other': 'UKB', 'sched': iso(30), 'predicted': iso(31), 'aircraft': 'B738', 'intl': False, 't': iso(31)}],
         'next_dep': []}
async def server_page(p, w, h, night=False):
    b = await p.chromium.launch(); c = await b.new_context(viewport={'width': w, 'height': h}, timezone_id='Asia/Tokyo')
    await c.add_init_script("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1'); localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.layout', JSON.stringify({tabs:['home','book','log','ops','stats'], off:{home:[],book:[],log:[],ops:[],stats:['sgsum']}})); localStorage.setItem('soramemo.view.ops','board');")
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    async def rpc(r):
        name = r.request.url.rsplit('/', 1)[-1]
        await r.fulfill(status=200, body=json.dumps(BOARD if name == 'airport_board' else []), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/rest/v1/rpc/**', rpc)
    await c.route('https://fake.supabase.co/functions/v1/**', lambda r: r.fulfill(status=200, body='{}', content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + os.path.join(WORK, 'index_server_test.html')); await pg.wait_for_load_state('load'); await pg.wait_for_timeout(600)
    if night: await pg.evaluate("document.documentElement.setAttribute('data-night', 'on')")
    await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(500)
    return b, pg, errs
async def main():
    async with async_playwright() as p:
        # 1 デモの5つの画面
        b = await p.chromium.launch(); pg = await b.new_page(viewport={'width': 390, 'height': 844}); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.add_init_script("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');")
        await pg.goto('file://' + os.path.join(WEB, 'index.html')); await pg.wait_for_timeout(1500)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close()); document.getElementById('gateDemo') && document.getElementById('gateDemo').click()"); await pg.wait_for_timeout(2500)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
        tab = await pg.evaluate("(() => { const bt = [...document.querySelectorAll('nav.tabs button')].find(e => e.offsetParent); const l = bt.querySelector('span') || bt; return { fs: getComputedStyle(l).fontSize, h: bt.getBoundingClientRect().height } })()")
        check('1 下のタブの名前は 12px・タブの高さは前のまま（62px 前後）', tab['fs'] == '12px' and 60 <= tab['h'] <= 63.5, tab)
        steps = {12, 13, 15, 17, 22, 26, 34}
        small, odd = {}, {}
        for k in ['home', 'book', 'log', 'ops', 'my']:
            await pg.evaluate("k => { document.querySelectorAll('dialog[open]').forEach(d=>d.close()); if(k === 'my') openMyPage(); else goTab(k); scrollTo(0, 0); }", k); await pg.wait_for_timeout(1200)
            fs = await pg.evaluate(FONTS)
            for f, xs in fs.items():
                v = float(f[:-2])
                if 0 < v < 12: small.setdefault(k, {})[f] = xs[:3]
                elif round(v, 1) not in steps and v < 38: odd.setdefault(k, {})[f] = xs[:3]
        check('2 5つの画面で見えている字は 12px 以上', not small, small)
        print('（参考）7段にない大きさ（インラインの指定など。次の回で片付ける）:', json.dumps(odd, ensure_ascii=False)[:600])
        st = await pg.evaluate("(() => { const r = getComputedStyle(document.documentElement); return { line: r.getPropertyValue('--t-line').trim(), well: r.getPropertyValue('--t-well').trim(), mute: r.getPropertyValue('--t-mute').trim(), num: getComputedStyle(document.body).fontVariantNumeric } })()")
        check('3 基準表の値（枠 #DCE1E8・小箱 #F1F3F6・灰 #4B5563）と数字の等幅', st['line'] == '#DCE1E8' and st['well'] == '#F1F3F6' and st['mute'] == '#4B5563' and 'tabular-nums' in st['num'], st)
        ring = await pg.evaluate("(() => { const out = []; document.querySelectorAll('body *').forEach(e => { if (!e.offsetParent || e.closest('nav')) return; const s = getComputedStyle(e).boxShadow; if (/inset/.test(s) && /rgba\\(17, 24, 39, 0\\.0[5-8]\\)/.test(s)) out.push(e.className || e.tagName); }); return out.slice(0, 8); })()")
        check('4 見えているカードの内側の 1px に前の薄い黒（7% など）が残っていない', not ring, ring)
        check('5 エラーなし（デモ）', not errs, errs); await b.close()
        # 2 会社コードの札：紺の時刻表と遅れの一覧
        b, pg, errs = await server_page(p, 390, 844)
        await pg.evaluate("goTab('home'); goTab('ops')"); await pg.wait_for_selector('#opsBoard .bdtt .tt', timeout=8000); await pg.wait_for_timeout(300)
        cc = await pg.evaluate("[...document.querySelectorAll('#opsBoard .bdtt .c-no .cc')].map(e => ({ t: e.textContent, k: e.dataset.cc, bg: getComputedStyle(e).backgroundColor, c: getComputedStyle(e).color }))")
        by = {x['t']: x for x in cc}
        check('6 時刻表の会社コードは札（JL・NH は淡い色、BC は灰。紺の地では暗い地）', by.get('JL', {}).get('bg') == 'rgb(58, 42, 45)' and by.get('NH', {}).get('bg') == 'rgb(38, 48, 63)' and by.get('BC', {}).get('k') == 'OT' and by.get('BC', {}).get('bg') == 'rgb(43, 48, 56)', cc)
        rh = await pg.evaluate("Math.max(...[...document.querySelectorAll('#opsBoard .bdtt .tt')].map(e => e.getBoundingClientRect().height))")
        check('7 時刻表の行の高さは札を付けても 58px 以内', rh <= 58, rh)
        await pg.evaluate("OPS_PAGE = 'late'; renderOpsLate()"); await pg.wait_for_timeout(800)
        lt = await pg.evaluate("[...document.querySelectorAll('#opsLate .ltfl .cc')].map(e => ({ t: e.textContent, bg: getComputedStyle(e).backgroundColor, c: getComputedStyle(e).color }))")
        check('8 遅れの一覧にも会社コードの札', bool(lt), lt)
        if lt:
            byl = {x['t']: x for x in lt}
            check('8 遅れの一覧の会社コードは淡い札（JL #F3EBEC・字 #7A3B43）', byl.get('JL', {}).get('bg') == 'rgb(243, 235, 236)' and byl.get('JL', {}).get('c') == 'rgb(122, 59, 67)', lt)
        check('9 エラーなし（時刻表）', not errs, errs); await b.close()
        b, pg, errs = await server_page(p, 375, 667, night=True)
        await pg.evaluate("goTab('home'); goTab('ops')"); await pg.wait_for_selector('#opsBoard .bdtt .tt', timeout=8000); await pg.wait_for_timeout(300)
        ov = await pg.evaluate("(() => { const b = document.querySelector('#opsBoard .bdtt').getBoundingClientRect(); return [b.left, b.right, document.documentElement.scrollWidth, innerWidth] })()")
        check('10 375・夜：時刻表がはみ出さない', ov[0] >= 0 and ov[1] <= ov[3] and ov[2] <= ov[3], ov)
        check('11 エラーなし（夜）', not errs, errs); await b.close()
    bad = [n for n, ok in res if not ok]
    print('errors', bad)
asyncio.run(main())
