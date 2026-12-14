import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 出発案内のような運航情報（12/14・移行225）：紺の時刻表の2行目に、搭乗口の変更と航空会社のお知らせの文を出す
#   1. 搭乗口が変わった便は「搭乗口は12番に変更」（前の搭乗口 gate_prev があって今と違うときだけ。英字の搭乗口は「番」を付けない）
#   2. お知らせの文（note）をそのまま出す。条件付き運航（引き返すことがある など）は目立つ色（.hot）、ふつうの理由は白
#   3. 出発済みの便には出さない。文も変更もない便は2行目を作らない。読み上げ（aria-label）にも入る
#   4. お知らせの一覧：条件付き運航（kind=conditional）は「条件付き」の札と「雪で引き返すことも」の理由の札
#   5. 390・440 の幅で2行目が行の外にはみ出さない・エラーなし
import asyncio, json
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
now = datetime.now(timezone.utc)
iso = lambda m: (now + timedelta(minutes=m)).isoformat()
def board(kind):
    dep = [
        {'flight': 'JL313', 'other': 'FUK', 'sched': iso(-17), 'actual': iso(-15), 'aircraft': 'A359', 'intl': False, 't': iso(-15), 'gate': '7', 'gate_prev': '5', 'note': '出発済みの文'},
        {'flight': 'JL519', 'other': 'CTS', 'sched': iso(8), 'est': iso(28), 'aircraft': 'A359', 'intl': False, 't': iso(28), 'gate': '15', 'note': '飛行機の到着遅れのため 20分遅れ'},
        {'flight': 'JL515', 'other': 'CTS', 'sched': iso(18), 'aircraft': 'B763', 'intl': False, 't': iso(18), 'gate': '12', 'gate_prev': '8', 'note': '新千歳空港 雪のため 引き返すことがあります'},
        {'flight': 'NH65', 'other': 'MYJ', 'sched': iso(23), 'aircraft': 'B738', 'intl': False, 't': iso(23), 'gate': '5A', 'gate_prev': '4'},
        {'flight': 'NH67', 'other': 'KMQ', 'sched': iso(33), 'aircraft': 'B738', 'intl': False, 't': iso(33), 'gate': '62', 'gate_prev': '62'},
        {'flight': 'JL461', 'other': 'OKA', 'sched': iso(43), 'aircraft': 'B738', 'intl': False, 't': iso(43), 'gate': '8'},
    ]
    return {'iata': 'HND', 'now': iso(0), 'hours': [{'h': h, 'flights': 0, 'late': 0, 'cancel': 0, 'ref': 0} for h in range(24)], 'bad': [],
            'next_arr': [{'flight': 'JL120', 'other': 'ITM', 'sched': iso(30), 'intl': False, 't': iso(30), 'aircraft': 'A359', 'note': '到着の文'}], 'next_dep': dep, 'dep_today': 186}
res = []
def check(name, ok, extra=''):
    res.append((name, bool(ok))); print(('OK  ' if ok else 'NG  ') + name + (f'  {extra}' if extra and not ok else ''))
ROWS = """[...document.querySelectorAll('#opsBoard .bdtt .tt')].map(li => { const n = li.querySelector('.c-nt'), r = li.getBoundingClientRect(), q = n && n.getBoundingClientRect();
  return { f: li.dataset.tt, nt: n ? n.textContent.trim() : null, chg: n && n.querySelector('b') ? n.querySelector('b').textContent : null,
    hot: !!(n && n.querySelector('.hot')), aria: li.getAttribute('aria-label'), inside: !q || (q.left >= r.left - 0.5 && q.right <= r.right + 0.5 && q.bottom <= r.bottom + 0.5),
    color: n && n.querySelector('span') ? getComputedStyle(n.querySelector('span')).color : null }; })"""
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
            rows = {r['f']: r for r in await pg.evaluate(ROWS)}
            a = rows.get('JL515', {})
            check(f'{w} 搭乗口の変更：「搭乗口は12番に変更」', a.get('chg') == '搭乗口は12番に変更', str(a))
            check(f'{w} 条件付き運航の文はそのまま・目立つ色', '雪のため 引き返すことがあります' in (a.get('nt') or '') and a.get('hot'), str(a))
            check(f'{w} 読み上げにも変更と文が入る', '搭乗口は12番に変更' in (a.get('aria') or '') and '引き返すことがあります' in (a.get('aria') or ''), str(a))
            d = rows.get('JL519', {})
            check(f'{w} ふつうの理由の文は出すが目立つ色にしない・変更なし', d.get('nt') == '飛行機の到着遅れのため 20分遅れ' and not d.get('hot') and d.get('chg') is None, str(d))
            n = rows.get('NH65', {})
            check(f'{w} 英字の搭乗口は「番」を付けない（5Aに変更）', n.get('chg') == '搭乗口は5Aに変更' and n.get('nt') == '搭乗口は5Aに変更', str(n))
            check(f'{w} 前の搭乗口が今と同じなら変更にしない・文もなければ2行目なし', rows.get('NH67', {}).get('nt') is None and rows.get('JL461', {}).get('nt') is None, str([rows.get('NH67'), rows.get('JL461')]))
            check(f'{w} 出発済みの便には出さない', rows.get('JL313', {}).get('nt') is None, str(rows.get('JL313')))
            check(f'{w} 2行目は行の外にはみ出さない', all(r['inside'] for r in rows.values()), str([r for r in rows.values() if not r['inside']]))
            if os.environ.get('SORAMEMO_SHOTS') == '1':
                await pg.locator('#opsBoard .bdtt').screenshot(path=os.path.join(WORK, f'board-notes-{w}.png'))
            await pg.click('#opsBoard [data-board-dir="arr"]'); await pg.wait_for_timeout(400)
            rows = {r['f']: r for r in await pg.evaluate(ROWS)}
            check(f'{w} 到着の便にも文を出す', rows.get('JL120', {}).get('nt') == '到着の文', str(rows.get('JL120')))
            card = await pg.evaluate("""fwCard(fwMerge([{ id: 1, kind: 'conditional', flight: 'JL515', dep: 'HND', arr: 'CTS', iata: ['HND','CTS'], at: new Date().toISOString(),
              message: 'JL515（羽田→新千歳）は、雪のため、条件付き運航です。羽田へ引き返すことがあります（航空会社の運航情報。新千歳空港 雪のため 引き返すことがあります）' }])[0])""")
            check(f'{w} お知らせ：条件付き運航は「条件付き」の札と理由の札', '>条件付き<' in card and '雪で引き返すことも' in card and '航空会社' in card, card[:400])
            check(f'{w} エラーなし', not errs, '; '.join(errs)); await b.close()
    ok = all(x for _, x in res); print(f'{sum(x for _, x in res)}/{len(res)}'); print('全部成功' if ok else '失敗あり'); sys.exit(0 if ok else 1)
asyncio.run(main())
