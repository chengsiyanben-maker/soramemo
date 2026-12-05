import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 紺の時刻表の機材の列で、長い機材名（「781/32G」など）が切れない（12/5 デザイン担当の指摘・390／440 幅）
#   「/」のあとで折り返して2行までに収まる・列からはみ出さない・短い機材名（A359）は1行のまま・行の高さは54px 前後のまま
#   写真は 390・440 の出発と到着を docs/pm/shots-store-ready へ（SORAMEMO_SHOTS=1 のとき）
import asyncio, json
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
now = datetime.now(timezone.utc)
iso = lambda m: (now + timedelta(minutes=m)).isoformat()
SHOTS = os.path.abspath(os.path.join(HERE, '..', '..', 'docs', 'pm', 'shots-store-ready')) if os.environ.get('SORAMEMO_SHOTS') == '1' else WORK
os.makedirs(SHOTS, exist_ok=True)
STATE = {'nh65_late': False}
def board(kind):
    dep = [
        {'flight': 'JL313', 'other': 'FUK', 'sched': iso(-17), 'actual': iso(-15), 'aircraft': 'A359', 'intl': False, 't': iso(-15), 'gate': '7'},
        {'flight': 'NH247', 'other': 'FUK', 'sched': iso(-12), 'actual': iso(-4), 'aircraft': '781/32G', 'intl': False, 't': iso(-4), 'gate': '59'},
        {'flight': 'JL519', 'other': 'CTS', 'sched': iso(8), 'est': iso(23), 'aircraft': 'A359', 'intl': False, 't': iso(23), 'gate': '15'},
        {'flight': 'BC513', 'other': 'UKB', 'sched': iso(13), 'predicted': iso(14), 'aircraft': 'B738', 'intl': False, 't': iso(14)},
        {'flight': 'JL461', 'other': 'MYJ', 'sched': iso(18), 'aircraft': 'B738', 'intl': False, 't': iso(18), 'gate': '8', 'boarding': True},
        {'flight': 'NH65', 'other': 'CTS', 'sched': iso(23), 'aircraft': '788/789/78G', 'intl': False, 't': iso(23), 'gate': '62', **({'est': iso(43)} if STATE['nh65_late'] else {})},
        {'flight': 'NH1793', 'other': 'ISG', 'sched': iso(43), 'aircraft': 'B738', 'intl': False, 't': iso(43), 'gate': '56', 'via': 'OKA'},
        {'flight': 'NH106', 'other': 'LAX', 'sched': iso(55), 'aircraft': 'B77W', 'intl': True, 't': iso(55), 'gate': '110'},
        {'flight': 'HD23', 'other': 'CTS', 'sched': iso(70), 'aircraft': 'B787-10', 'intl': False, 't': iso(70)},
    ]
    if kind == 'intl': dep = [f for f in dep if f['intl']]
    if kind == 'dom': dep = [f for f in dep if not f['intl']]
    bad = [{'dir': 'dep', 'flight': 'NH469', 'other': 'OKA', 'sched': iso(28), 'cancelled': True, 'intl': False, 'aircraft': 'B763'},
           {'dir': 'dep', 'flight': 'JL999', 'other': 'KIX', 'sched': iso(-300), 'cancelled': True, 'intl': False},          # 幅の外（5時間前）は出さない
           {'dir': 'arr', 'flight': 'JL432', 'other': 'MYJ', 'sched': iso(20), 'cancelled': True, 'intl': False},           # 到着の欠航は出発の時刻表に出さない
           {'dir': 'dep', 'flight': 'JL519', 'other': 'CTS', 'sched': iso(8), 'est': iso(23), 'late': 15, 'cancelled': False, 'intl': False}]
    return {'iata': 'HND', 'now': iso(0), 'hours': [{'h': h, 'flights': 0, 'late': 0, 'cancel': 0, 'ref': 0} for h in range(24)], 'bad': bad,
            'next_arr': [{'flight': 'JL120', 'other': 'ITM', 'sched': iso(30), 'intl': False, 't': iso(30), 'aircraft': '781/32G'}, {'flight': 'NH21', 'other': 'ITM', 'sched': iso(40), 'intl': False, 't': iso(40), 'aircraft': 'A359'}], 'next_dep': dep, 'dep_today': 186}
res = []
def check(name, ok, extra=''):
    res.append((name, bool(ok))); print(('OK  ' if ok else 'NG  ') + name + (f'  {extra}' if extra and not ok else ''))
EQ = """[...document.querySelectorAll('#opsBoard .bdtt .tt')].map(li => { const e = li.querySelector('.c-eq'), r = e.getBoundingClientRect(), lh = parseFloat(getComputedStyle(e).lineHeight) || 14.4;
  const parts = [...e.querySelectorAll('.eqp')].map(x => { const q = x.getBoundingClientRect(); return { l: q.left, r: q.right }; });
  return { f: li.dataset.tt, text: e.textContent, lines: Math.round(e.scrollHeight / lh), over: e.scrollWidth - e.clientWidth, inside: parts.every(q => q.l >= r.left - 0.5 && q.r <= r.right + 0.5), h: li.getBoundingClientRect().height }; })"""
async def setup(p, w, h, reduce=False, hub=False, palette=None, night=False):
    b = await p.chromium.launch(); c = await b.new_context(viewport={'width': w, 'height': h}, timezone_id='Asia/Tokyo', reduced_motion='reduce' if reduce else 'no-preference', device_scale_factor=2 if os.environ.get('SORAMEMO_SHOTS') == '1' else 1)
    init = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1'); localStorage.setItem('soramemo.board.dir','dep');"
    if not hub: init += "localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.layout', JSON.stringify({tabs:['home','book','log','ops','stats'], off:{home:[],book:[],log:[],ops:[],stats:['sgsum']}})); localStorage.setItem('soramemo.view.ops','board');"
    await c.add_init_script(init)
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    async def rpc(r):
        name = r.request.url.rsplit('/', 1)[-1]; body = json.loads(r.request.post_data or '{}')
        data = board(body.get('p_kind', 'all')) if name == 'airport_board' else []
        await r.fulfill(status=200, body=json.dumps(data), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/rest/v1/rpc/**', rpc)
    await c.route('https://fake.supabase.co/functions/v1/**', lambda r: r.fulfill(status=200, body='{}', content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + os.path.join(WORK, 'index_server_test.html')); await pg.wait_for_load_state('load'); await pg.wait_for_timeout(600)
    if palette: await pg.evaluate(f"document.documentElement.setAttribute('data-palette', '{palette}')")
    if night: await pg.evaluate("document.documentElement.setAttribute('data-night', 'on')")
    await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(500)
    return b, pg, errs
async def open_dep(pg):
    await pg.evaluate("goTab('home'); goTab('ops')"); await pg.wait_for_selector('#opsBoard .bdtt', timeout=8000); await pg.wait_for_timeout(200)
    if await pg.locator('#opsBoard .bdtt.dep').count() == 0:
        await pg.click('#opsBoard [data-board-dir="dep"]'); await pg.wait_for_timeout(300)
    await pg.wait_for_selector('#opsBoard .bdtt.dep .tt', timeout=8000); await pg.wait_for_timeout(200)
async def main():
    async with async_playwright() as p:
        for w in (390, 440):
            b, pg, errs = await setup(p, w, 900)
            await open_dep(pg)
            rows = {r['f']: r for r in await pg.evaluate(EQ)}
            n = rows.get('NH247', {}); check(f'{w} 出発：781/32G は全部の字が出る', n.get('text') == '781/32G', str(n))
            check(f'{w} 出発：781/32G は列からはみ出さない（2行まで）', n.get('over', 9) <= 0 and n.get('inside') and 1 <= n.get('lines', 9) <= 2, str(n))
            m = rows.get('NH65', {}); check(f'{w} 出発：788/789/78G も列の中（3行まで）', m.get('over', 9) <= 0 and m.get('inside') and m.get('lines', 9) <= 3, str(m))
            k = rows.get('HD23', {}); check(f'{w} 出発：B787-10 も列の中', k.get('over', 9) <= 0 and k.get('inside') and k.get('text') == 'B787-10', str(k))
            a = rows.get('JL313', {}); check(f'{w} 出発：A359 は1行のまま', a.get('lines') == 1 and a.get('text') == 'A359', str(a))
            check(f'{w} 出発：長い機材名の行の高さは54px 前後のまま', n.get('h', 99) <= 60, str(n))
            if os.environ.get('SORAMEMO_SHOTS') == '1':
                await pg.locator('#opsBoard .bdtt').scroll_into_view_if_needed(); await pg.wait_for_timeout(200)
                await pg.locator('#opsBoard .bdtt').screenshot(path=os.path.join(SHOTS, f'eq-dep-{w}.png'))
            await pg.click('#opsBoard [data-board-dir="arr"]'); await pg.wait_for_timeout(400)
            rows = {r['f']: r for r in await pg.evaluate(EQ)}
            j = rows.get('JL120', {}); check(f'{w} 到着：781/32G は列の中', j.get('text') == '781/32G' and j.get('over', 9) <= 0 and j.get('inside'), str(j))
            check(f'{w} 到着：A359 は1行のまま', rows.get('NH21', {}).get('lines') == 1, str(rows.get('NH21')))
            if os.environ.get('SORAMEMO_SHOTS') == '1':
                await pg.locator('#opsBoard .bdtt').screenshot(path=os.path.join(SHOTS, f'eq-arr-{w}.png'))
            check(f'{w} エラーなし', not errs, '; '.join(errs)); await b.close()
    ok = all(x for _, x in res); print(f'{sum(x for _, x in res)}/{len(res)}'); print('全部成功' if ok else '失敗あり'); sys.exit(0 if ok else 1)
asyncio.run(main())
