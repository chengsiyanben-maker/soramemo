import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 空港の時刻表の「続きを見る」と、JAL・ANA 以外の会社の便（いつもの時刻・推定）（12/19 本人「もっと先の便まで」「他の航空会社も」）
#   1. 案内板が12便で切れているとき、下に「続きを見る」。押すと airport_board_more の便が足され、最後まで読むと「ここまでが…」
#   2. ほかの会社の便（airport_board_usual）は、JAL・ANA の便を出している最後の定刻までだけ混ぜる。続きを読み終えたら全部
#      行は「推定」・時刻の横に「ごろ」・「いつもの時刻」の札・ゲートは「—」。実績があれば「到着済み」とその時刻
#   3. 夜遅く（3時間に便がない）は、開いたときに自動で次の便を読み、日付が変わる所に「明日 ○時台」
#   4. 読めなかったときは「読み込めませんでした。もう一度」・390 幅で列からはみ出さない・エラーなし
import asyncio, json
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
now = datetime.now(timezone.utc)
iso = lambda m: (now + timedelta(minutes=m)).isoformat()
CHROME = '/usr/bin/google-chrome' if os.path.exists('/usr/bin/google-chrome') and os.environ.get('SORAMEMO_CHROME') == '1' else None
STATE = {'night': False, 'more_fail': False, 'more_calls': 0, 'usual_calls': []}
def dep_flight(i, m):
    return {'flight': f'JL{100 + i}', 'other': 'CTS', 'sched': iso(m), 'aircraft': 'B738', 'intl': False, 't': iso(m), 'takeoff': iso(m + 15), 'gate': str(i)}
def board(kind):
    dep = [] if STATE['night'] else [dep_flight(i, 5 + i * 3) for i in range(12)]
    return {'iata': 'HND', 'now': iso(0), 'hours': [{'h': h, 'flights': 0, 'late': 0, 'cancel': 0, 'ref': 0} for h in range(24)], 'bad': [],
            'next_arr': [], 'next_dep': dep, 'dep_today': 300}
def more(body):
    STATE['more_calls'] += 1
    if STATE['more_fail']: return {'bad': 1}
    if STATE['night']:
        fl = [dep_flight(50 + i, 7 * 60 + i * 10) for i in range(5)]
        return {'iata': 'HND', 'dir': 'dep', 'flights': [{**f, 'cancelled': False} for f in fl], 'more': False}
    # 案内板の最後の便（JL111）から：同じ時刻の便（重なり）も1つ返す
    fl = [dep_flight(11, 5 + 11 * 3)] + [dep_flight(20 + i, 45 + i * 4) for i in range(20)]
    fl[5]['cancelled'] = True
    return {'iata': 'HND', 'dir': 'dep', 'flights': [{'cancelled': False, **f} for f in fl], 'more': False}
def usual(body):
    STATE['usual_calls'].append(body)
    return {'iata': 'HND', 'dir': 'dep', 'flights': [
        {'flight': 'BC501', 'other': 'FUK', 'sched': iso(20), 'actual': None, 'event': None, 'aircraft': 'B738', 'intl': False, 'usual': True, 'n': 6, 'spread': 9, 'any_dow': False},
        {'flight': 'MM302', 'other': 'KIX', 'sched': iso(-10), 'actual': iso(-3), 'event': None, 'aircraft': 'A320', 'intl': False, 'usual': True, 'n': 5, 'spread': 8, 'any_dow': True},
        {'flight': 'KE704', 'other': None, 'sched': iso(100), 'actual': None, 'event': None, 'aircraft': 'A333', 'intl': True, 'usual': True, 'n': 9, 'spread': 12, 'any_dow': True}]}
res = []
def check(name, ok, extra=''):
    res.append((name, bool(ok))); print(('OK  ' if ok else 'NG  ') + name + (f'  {extra}' if extra and not ok else ''))
ROWS = """[...document.querySelectorAll('#opsBoard .bdtt.dep .tt')].map(li => ({ f: li.dataset.tt, cls: li.className, st: li.querySelector('.c-st').textContent.trim(),
  t: li.querySelector('.sch').textContent, chg: li.querySelector('.chg').textContent, dst: li.querySelector('.c-dst').textContent, g: li.querySelector('.c-g').textContent.trim(),
  over: [...li.children].filter(c => c.scrollWidth - c.clientWidth > 1).map(c => c.className + ':' + (c.scrollWidth - c.clientWidth)).join(',') }))"""
async def setup(p):
    b = await p.chromium.launch(executable_path=CHROME) if CHROME else await p.chromium.launch()
    c = await b.new_context(viewport={'width': 390, 'height': 900}, timezone_id='Asia/Tokyo')
    await c.add_init_script("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1'); localStorage.setItem('soramemo.board.dir','dep');"
        "localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.layout', JSON.stringify({tabs:['home','book','log','ops','stats'], off:{home:[],book:[],log:[],ops:[],stats:['sgsum']}})); localStorage.setItem('soramemo.view.ops','board');")
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    async def rpc(r):
        name = r.request.url.rsplit('/', 1)[-1]; body = json.loads(r.request.post_data or '{}')
        data = board(body.get('p_kind', 'all')) if name == 'airport_board' else more(body) if name == 'airport_board_more' else usual(body) if name == 'airport_board_usual' else []
        await r.fulfill(status=200, body=json.dumps(data), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/rest/v1/rpc/**', rpc)
    await c.route('https://fake.supabase.co/functions/v1/**', lambda r: r.fulfill(status=200, body='{}', content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + os.path.join(WORK, 'index_server_test.html')); await pg.wait_for_load_state('load'); await pg.wait_for_timeout(600)
    await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(500)
    await pg.evaluate("goTab('home'); goTab('ops')"); await pg.wait_for_selector('#opsBoard .bdtt', timeout=8000); await pg.wait_for_timeout(300)
    if await pg.locator('#opsBoard .bdtt.dep').count() == 0:
        await pg.click('#opsBoard [data-board-dir="dep"]'); await pg.wait_for_timeout(300)
    await pg.wait_for_timeout(800)
    return b, pg, errs
async def main():
    async with async_playwright() as p:
        # 1・2
        b, pg, errs = await setup(p)
        rows = await pg.evaluate(ROWS); fs = [r['f'] for r in rows]
        check('案内板の12便が出る', sum(1 for f in fs if f.startswith('JL')) == 12, fs)
        check('「続きを見る」がある', await pg.locator('#opsBoard .bdtt.dep [data-tt-more]').count() == 1)
        bc = next((r for r in rows if r['f'] == 'BC501'), {})
        check('ほかの会社の便（最後の定刻より前）が混ざる・推定・ゲートは —・行き先は前の実績', bc.get('st') == '推定' and ' u' in bc.get('cls', '') and '福岡' in bc.get('dst', '') and bc.get('g') == '—', str(bc))
        lab = await pg.locator('#opsBoard .tt[data-tt="BC501"]').get_attribute('aria-label')
        check('読み上げは「いつもの時刻」から', lab.startswith('いつもの時刻 '), lab)
        check('「ごろ」が時刻の下に出る', await pg.locator('#opsBoard .tt[data-tt="BC501"] .ugo').count() == 1)
        mm = next((r for r in rows if r['f'] == 'MM302'), {})
        check('実績のあるほかの会社の便は「出発済み」とその時刻（5分以上ずれ）', mm.get('st') == '出発済み' and mm.get('chg') != '', str(mm))
        check('最後の定刻より後のほかの会社の便（KE704・100分後）はまだ出ない', 'KE704' not in fs, fs)
        check('ほかの会社の便は定刻の順に並ぶ', fs.index('BC501') > fs.index('JL104') and fs.index('BC501') < fs.index('JL106'), fs)
        check('airport_board_usual を、出発・羽田で読んでいる', any(c.get('p_dir') == 'dep' and c.get('p_iata') == 'HND' for c in STATE['usual_calls']), str(STATE['usual_calls'][:1]))
        await pg.click('#opsBoard [data-tt-more]'); await pg.wait_for_timeout(800)
        rows = await pg.evaluate(ROWS); fs = [r['f'] for r in rows]
        check('押すと続きの20便が足される（重なった1便は1回だけ）', sum(1 for f in fs if f.startswith('JL')) == 32 and fs.count('JL111') == 1, len(fs))
        check('続きの欠航は「欠航」', next((r for r in rows if r['f'] == 'JL124'), {}).get('st') == '欠航', str(fs))
        check('読み終えたら「ここまでが、いまある時刻表です」・ボタンは消える', await pg.locator('#opsBoard [data-tt-more]').count() == 0 and 'ここまでが' in await pg.locator('#opsBoard .bdtt.dep').inner_text())
        check('読み終えたら、ほかの会社の100分後の便（KE704）も出る・海外・国際線', 'KE704' in fs and '海外' in next(r for r in rows if r['f'] == 'KE704')['dst'], fs)
        # 時刻の列（c-t）は前から 3px ほど字がはみ出す作りなので、ここではほかの列を見る
        check('390 幅で列からはみ出さない（ほかの会社の行・続きの行）', not [r for r in rows if r['over'] and r['over'].replace('c-t:3', '').strip(',')], str([(r['f'], r['over']) for r in rows if r['over']][:5]))
        os.makedirs(WORK, exist_ok=True); await pg.locator('#opsBoard .bdtt').screenshot(path=os.path.join(WORK, 't255-more.png'))
        check('エラーなし（続き）', not errs, '; '.join(errs)); await b.close()
        # 3 夜遅く
        STATE['night'] = True; STATE['more_calls'] = 0
        b, pg, errs = await setup(p)
        await pg.wait_for_timeout(800)
        rows = await pg.evaluate(ROWS); fs = [r['f'] for r in rows]
        check('夜：3時間に便がないとき、自動で次の便を読む', STATE['more_calls'] >= 1 and sum(1 for f in fs if f.startswith('JL')) == 5, [STATE['more_calls'], fs])
        txt = await pg.locator('#opsBoard .bdtt.dep').inner_text()
        tomorrow = (now + timedelta(minutes=7 * 60) + timedelta(hours=9)).date() != (now + timedelta(hours=9)).date()
        check('夜：日付が変わる所に「明日 ○時台」（翌日の便のとき）', ('明日 ' in txt) == tomorrow, txt[:200])
        check('エラーなし（夜）', not errs, '; '.join(errs)); await b.close()
        # 4 読めなかった
        STATE['night'] = False; STATE['more_fail'] = True
        b, pg, errs = await setup(p)
        await pg.click('#opsBoard [data-tt-more]'); await pg.wait_for_timeout(600)
        check('読めなかったら「読み込めませんでした。もう一度」', '読み込めませんでした' in await pg.locator('#opsBoard [data-tt-more]').inner_text())
        STATE['more_fail'] = False
        await pg.click('#opsBoard [data-tt-more]'); await pg.wait_for_timeout(600)
        check('もう一度押すと読める', sum(1 for r in await pg.evaluate(ROWS) if r['f'].startswith('JL')) == 32)
        check('エラーなし（読めなかった）', not errs, '; '.join(errs)); await b.close()
    ok = all(x for _, x in res); print(f'{sum(x for _, x in res)}/{len(res)}'); print('全部成功' if ok else '失敗あり'); sys.exit(0 if ok else 1)
asyncio.run(main())
