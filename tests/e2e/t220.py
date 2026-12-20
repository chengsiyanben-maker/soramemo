import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 案内板の「これから出る便」も時刻表に（12/3 本人 OK・#277 出発も案A・design/board-timetable a1-dep）
#   列（定刻・変更・便名・行き先（経由）・機材・ゲート・状況）、状況（定刻・遅れ・搭乗中・出発済み・欠航・推定）、「いま」の線、
#   出発済みの変更の時刻は5分以上ちがうときだけ、頭の数（今日 出発・欠航）、状況が変わったときだけパタパタ、動きを減らす設定では動かさない。
#   写真は 390・375×667（昼・案内板の色・夜の画面）を docs/pm/shots-dep-timetable へ（SORAMEMO_SHOTS=1 のとき）
import asyncio, json
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
now = datetime.now(timezone.utc)
iso = lambda m: (now + timedelta(minutes=m)).isoformat()
SHOTS = os.path.abspath(os.path.join(HERE, '..', '..', 'docs', 'pm', 'shots-dep-timetable')) if os.environ.get('SORAMEMO_SHOTS') == '1' else WORK
os.makedirs(SHOTS, exist_ok=True)
STATE = {'nh65_late': False}
def board(kind):
    dep = [
        {'flight': 'JL313', 'other': 'FUK', 'sched': iso(-17), 'actual': iso(-15), 'aircraft': 'A359', 'intl': False, 't': iso(-15), 'gate': '7'},
        {'flight': 'NH247', 'other': 'FUK', 'sched': iso(-12), 'actual': iso(-4), 'aircraft': 'B789', 'intl': False, 't': iso(-4), 'gate': '59'},
        {'flight': 'JL519', 'other': 'CTS', 'sched': iso(8), 'est': iso(23), 'aircraft': 'A359', 'intl': False, 't': iso(23), 'gate': '15'},
        {'flight': 'BC513', 'other': 'UKB', 'sched': iso(13), 'predicted': iso(14), 'aircraft': 'B738', 'intl': False, 't': iso(14)},
        {'flight': 'JL461', 'other': 'MYJ', 'sched': iso(18), 'aircraft': 'B738', 'intl': False, 't': iso(18), 'gate': '8', 'boarding': True},
        {'flight': 'NH65', 'other': 'CTS', 'sched': iso(23), 'aircraft': 'B772', 'intl': False, 't': iso(23), 'gate': '62', **({'est': iso(43)} if STATE['nh65_late'] else {})},
        {'flight': 'NH1793', 'other': 'ISG', 'sched': iso(43), 'aircraft': 'B738', 'intl': False, 't': iso(43), 'gate': '56', 'via': 'OKA'},
        {'flight': 'NH106', 'other': 'LAX', 'sched': iso(55), 'aircraft': 'B77W', 'intl': True, 't': iso(55), 'gate': '110'},
        {'flight': 'HD23', 'other': 'CTS', 'sched': iso(70), 'aircraft': 'B763', 'intl': False, 't': iso(70)},
    ]
    if kind == 'intl': dep = [f for f in dep if f['intl']]
    if kind == 'dom': dep = [f for f in dep if not f['intl']]
    bad = [{'dir': 'dep', 'flight': 'NH469', 'other': 'OKA', 'sched': iso(28), 'cancelled': True, 'intl': False, 'aircraft': 'B763'},
           {'dir': 'dep', 'flight': 'JL999', 'other': 'KIX', 'sched': iso(-300), 'cancelled': True, 'intl': False},          # 幅の外（5時間前）は出さない
           {'dir': 'arr', 'flight': 'JL432', 'other': 'MYJ', 'sched': iso(20), 'cancelled': True, 'intl': False},           # 到着の欠航は出発の時刻表に出さない
           {'dir': 'dep', 'flight': 'JL519', 'other': 'CTS', 'sched': iso(8), 'est': iso(23), 'late': 15, 'cancelled': False, 'intl': False}]
    return {'iata': 'HND', 'now': iso(0), 'hours': [{'h': h, 'flights': 0, 'late': 0, 'cancel': 0, 'ref': 0} for h in range(24)], 'bad': bad,
            'next_arr': [{'flight': 'JL120', 'other': 'ITM', 'sched': iso(30), 'intl': False, 't': iso(30)}], 'next_dep': dep, 'dep_today': 186}
res = []
def check(name, ok, extra=''):
    res.append((name, bool(ok))); print(('OK  ' if ok else 'NG  ') + name + (f'  {extra}' if extra and not ok else ''))
ROWS = "[...document.querySelectorAll('#opsBoard .bdtt .tt')].map(li => ({ f: li.dataset.tt, cls: li.className, st: li.querySelector('[data-k=st]').textContent, chg: li.querySelector('.chg').textContent, chgY: !li.querySelector('.chg').classList.contains('ok2'), t: li.innerText, ttl: (li.querySelector('.c-dst') || {}).title || '', lab: li.getAttribute('aria-label') || '', aria: li.getAttribute('aria-label'), go: li.querySelectorAll('.fch.go').length }))"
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
        b, pg, errs = await setup(p, 390, 844)
        await open_dep(pg)
        rows = await pg.evaluate(ROWS); by = {r['f']: r for r in rows}
        head = await pg.evaluate("[...document.querySelectorAll('#opsBoard .bdtt .cols span')].map(s => s.innerText.replace(/\\n/g, ''))")
        check('1 列は 定刻・変更・便名・行き先・機材・搭乗口・状況（12/20 一便一列）', head == ['定刻', '変更', '便名', '行き先', '機材', '搭乗口', '状況'], head)
        check('2 定刻の順（欠航の NH469 は bad から足す・幅の外と到着の欠航は出さない・到着の便は混ぜない）',
              [r['f'] for r in rows] == ['JL313', 'NH247', 'JL519', 'BC513', 'JL461', 'NH65', 'NH469', 'NH1793', 'NH106', 'HD23'], [r['f'] for r in rows])
        check('3 出発済み（定刻と2分ちがいは変更の時刻を出さない・薄い字）', by['JL313']['st'] == '出発済み' and 's-gone' in by['JL313']['cls'] and by['JL313']['chg'] == '', by['JL313'])
        check('4 出発済み（8分ちがいは実際の時刻を白で）', by['NH247']['st'] == '出発済み' and by['NH247']['chg'] and not by['NH247']['chgY'], by['NH247'])
        check('5 遅れ（黄色の変更の時刻）', by['JL519']['st'] == '遅れ' and 's-late' in by['JL519']['cls'] and by['JL519']['chgY'] and by['JL519']['chg'], by['JL519'])
        check('6 推定', by['BC513']['st'] == '推定' and 's-est' in by['BC513']['cls'], by['BC513'])
        check('7 搭乗中（サーバーが boarding を返したときだけ）', by['JL461']['st'] == '搭乗中' and 's-board' in by['JL461']['cls'], by['JL461'])
        check('8 定刻（変更の時刻なし・ゲート 62）', by['NH65']['st'] == '定刻' and by['NH65']['chg'] == '' and '62' in by['NH65']['t'], by['NH65'])
        check('9 欠航の札（ゲートは —）', by['NH469']['st'] == '欠航' and 's-x' in by['NH469']['cls'] and '—' in by['NH469']['t'], by['NH469'])
        check('10 経由は行き先の横に「経由」・くわしく（那覇経由・国際線）は title と読み上げ（12/20 一便一列）', '経由' in by['NH1793']['t'] and '那覇経由' in by['NH1793']['ttl'] and '那覇経由' in by['NH1793']['lab'] and 'ロサンゼルス' in by['NH106']['t'] and '国際線' in by['NH106']['ttl'] and '国際線' in by['NH106']['lab'], (by['NH1793'], by['NH106']))
        check('11 読み上げは「○○行き」', '福岡行き' in (by['JL313']['aria'] or '') and '出発済み' in by['JL313']['aria'], by['JL313']['aria'])
        order = await pg.evaluate("[...document.querySelectorAll('#opsBoard .bdtt .ttl > li')].map(li => li.classList.contains('nowl') ? 'NOW' : li.classList.contains('hrl') ? 'H' : li.dataset.tt)")
        o2 = [x for x in order if x != 'H']
        check('12 「いま」の線は過ぎた便と次の便のあいだ（1本だけ）', o2.count('NOW') == 1 and o2.index('NOW') + 1 == o2.index('JL519') and o2.index('NOW') == o2.index('NH247') + 1, order)
        cap = (await pg.inner_text('#opsBoard .bdtt .bcap')).replace('\n', '')
        check('13 頭：「出発」・今日 出発 186便・今日の欠航 2便（出発の欠航だけ・今日の bad 全部）', cap.startswith('出発') and '今日 出発 186便' in cap and '欠航 2便' in cap, cap)
        st = await pg.evaluate("(() => { const c = s => getComputedStyle(document.querySelector(s)); return { bg: c('#opsBoard .bdtt').backgroundColor, late: c('#opsBoard .bdtt .tt[data-tt=JL519] .c-st').color, board: c('#opsBoard .bdtt .tt[data-tt=JL461] .c-st').color, dot: getComputedStyle(document.querySelector('#opsBoard .bdtt .tt[data-tt=JL461] [data-k=st]'), '::before').backgroundColor, x: c('#opsBoard .bdtt .tt[data-tt=NH469] [data-k=st]').backgroundColor } })()")
        check('14 紺の地・遅れと搭乗中は黄の字（搭乗中は黄の点）・欠航は黄の札', st['bg'] == 'rgb(14, 30, 54)' and st['late'] == 'rgb(255, 210, 63)' and st['board'] == 'rgb(255, 210, 63)' and st['dot'] == 'rgb(255, 210, 63)' and st['x'] == 'rgb(255, 210, 63)', st)
        check('15 はじめて出したときは動かさない', all(r['go'] == 0 for r in rows) and await pg.locator('#opsBoard .bdtt .flash').count() == 0)
        ov = await pg.evaluate("(() => { const b = document.querySelector('#opsBoard .bdtt').getBoundingClientRect(); const s = [...document.querySelectorAll('#opsBoard .bdtt .c-st')].every(x => x.scrollWidth <= x.clientWidth + 1); return [b.left, b.right, document.documentElement.scrollWidth, innerWidth, s] })()")
        check('16 横にはみ出さない（390）・状況の字が切れない', ov[0] >= 0 and ov[1] <= ov[3] and ov[2] <= ov[3] and ov[4], ov)
        check('17 前の横並び（.bdseq）は出発に出さない', await pg.locator('#opsBoard .bdseq:not(.foreign)').count() == 0)
        # 状況が変わった（NH65 が遅れに）→ その行だけパタパタ
        STATE['nh65_late'] = True
        await pg.evaluate("BOARD_AT = 0; renderBoard()"); await pg.wait_for_timeout(160)
        await pg.evaluate("document.querySelector('#opsBoard .bdtt .tt[data-tt=NH65]').scrollIntoView({block:'center'})")
        await pg.locator('#opsBoard .bdtt').screenshot(path=os.path.join(SHOTS, 'dep-390-flap.png'), animations='allow')
        await pg.wait_for_timeout(400)
        rows2 = await pg.evaluate(ROWS); by2 = {r['f']: r for r in rows2}
        check('18 変わった行だけパタパタ（状況と変更の時刻の字）', by2['NH65']['st'] == '遅れ' and by2['NH65']['go'] >= 4 and 'flash' in by2['NH65']['cls'] and all(r['go'] == 0 for r in rows2 if r['f'] != 'NH65'), [(r['f'], r['go']) for r in rows2])
        await pg.evaluate("BOARD_AT = 0; renderBoard()"); await pg.wait_for_timeout(400)
        check('19 変わらなければ次は動かさない', all(r['go'] == 0 for r in await pg.evaluate(ROWS)))
        STATE['nh65_late'] = False
        await pg.click('#opsBoard [data-board-kind="intl"]'); await pg.wait_for_timeout(500)
        t = await pg.inner_text('#opsBoard .bdtt')
        check('20 国際線だけ：国内線の便と国内線の欠航は出さない', 'ロサンゼルス' in t and '那覇' not in t and '福岡' not in t, t[:200])
        await pg.click('#opsBoard [data-board-kind="all"]'); await pg.wait_for_timeout(500)
        await pg.click('#opsBoard [data-board-dir="arr"]'); await pg.wait_for_timeout(300)
        check('21 到着に戻すと到着の時刻表（出発地の列）', await pg.locator('#opsBoard .bdtt.dep').count() == 0 and '出発地' in await pg.inner_text('#opsBoard .bdtt .cols'))
        check('22 エラーなし（390）', not errs, errs); await b.close()
        # 動きを減らす設定・375×667：字は変わるが動かない・はみ出さない
        b, pg, errs = await setup(p, 375, 667, reduce=True)
        await open_dep(pg)
        STATE['nh65_late'] = True
        await pg.evaluate("BOARD_AT = 0; renderBoard()"); await pg.wait_for_timeout(400)
        r = {x['f']: x for x in await pg.evaluate(ROWS)}['NH65']
        check('23 動きを減らす設定：字は変わるが動かない', r['st'] == '遅れ' and r['go'] == 0 and 'flash' not in r['cls'], r)
        ov = await pg.evaluate("(() => { const b = document.querySelector('#opsBoard .bdtt').getBoundingClientRect(); const d = [...document.querySelectorAll('#opsBoard .bdtt .c-dst b')].map(x => x.scrollHeight <= x.clientHeight + 2); const s = [...document.querySelectorAll('#opsBoard .bdtt .c-st')].every(x => x.scrollWidth <= x.clientWidth + 1); return [b.left, b.right, document.documentElement.scrollWidth, innerWidth, d.filter(Boolean).length, d.length, s] })()")
        check('24 横にはみ出さない（375）・行き先の名前と状況の字は切れない', ov[0] >= 0 and ov[1] <= ov[3] and ov[2] <= ov[3] and ov[4] == ov[5] and ov[6], ov)
        STATE['nh65_late'] = False
        check('25 エラーなし（375）', not errs, errs); await b.close()
        # 夜の画面：光る色は緑（黄を使わない）
        b, pg, errs = await setup(p, 390, 844, night=True)
        await open_dep(pg)
        st = await pg.evaluate("(() => { const c = s => getComputedStyle(document.querySelector(s)); return { bg: c('#opsBoard .bdtt').backgroundColor, board: c('#opsBoard .bdtt .tt[data-tt=JL461] .c-st').color } })()")
        check('26 夜の画面：地は #0B1626・搭乗中は緑', st['bg'] == 'rgb(11, 22, 38)' and st['board'] == 'rgb(74, 222, 128)', st)
        check('27 エラーなし（夜）', not errs, errs); await b.close()
        # 写真：一覧（ハブ）から開いた形で 390・375×667、明るい色・案内板の色・夜の画面
        for w, h in ((390, 844), (375, 667)):
            for mode in (None, 'board', 'night'):
                b, pg, errs = await setup(p, w, h, hub=True, palette='board' if mode == 'board' else None, night=mode == 'night')
                await pg.evaluate("goTab('home'); goTab('ops')"); await pg.wait_for_timeout(800)
                await pg.evaluate("document.querySelector('[data-ohub=\"board\"]').click()"); await pg.wait_for_timeout(900)
                await pg.wait_for_selector('#opsBoard .bdtt', timeout=8000)
                if await pg.locator('#opsBoard .bdtt.dep').count() == 0:
                    await pg.click('#opsBoard [data-board-dir="dep"]'); await pg.wait_for_timeout(400)
                await pg.wait_for_selector('#opsBoard .bdtt.dep .tt', timeout=8000); await pg.wait_for_timeout(400)
                await pg.evaluate("document.querySelector('#opsBoard .bdtt').scrollIntoView({block:'start'}); scrollBy(0, -70)"); await pg.wait_for_timeout(300)
                await pg.screenshot(path=os.path.join(SHOTS, f'dep-{w}{"-" + mode if mode else ""}.png'))
                if not mode:
                    await pg.locator('#opsBoard .bdtt').screenshot(path=os.path.join(SHOTS, f'dep-{w}-card.png'))
                check(f'28 写真 {w}{" " + mode if mode else ""}：エラーなし', not errs, errs); await b.close()
    bad = [n for n, ok in res if not ok]
    print('errors', bad)
asyncio.run(main())
