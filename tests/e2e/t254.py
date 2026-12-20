import os, sys, asyncio, json
from datetime import datetime, timedelta, timezone
HERE=os.path.dirname(os.path.abspath(__file__)); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/19 オフライン（1.0.1・本人「1」）：ログインした人の記録を端末にも残し、電波がなくて読めないときはそれを出す
#   1 読めたら soramemo.cache.<id> に残る（飛んだ線 track は残さない）
#   2 ログインしたまま電波なしで開き直すと、残した記録で図鑑・フライトが出る（「読み込めませんでした」ではなく「○時○分に読んだ記録」）
#   3 つながったら読み直して、端末の記録を出すのをやめる
#   4 残した記録がないときは前のまま「読み込めませんでした」
#   5 ログアウトで消す
#   6 案2：残した記録があって読み込みが6秒より長引くときは先に残した記録を出し、読めたら差し替える
#   7 案3：読めた案内板を端末に残し、読めないときは「○時○分に読んだ時刻表」として出す
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
INIT = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');"
async def newctx(b):
    c = await b.new_context(viewport={'width':390,'height':844}, geolocation={'latitude':35.5494,'longitude':139.7798,'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://challenges.cloudflare.com/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_turnstile.js'), content_type='application/javascript'))
    await c.add_init_script(INIT); return c
async def openp(c, extra=''):
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    if extra: await pg.add_init_script(extra)
    await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(1500)
    await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    return pg, errs
async def main():
    allerr = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await newctx(b)
        pg, errs = await openp(c)
        await pg.evaluate('__fake.db.flights[0].track = [[35.5,139.7],[43,141.6]]; __fake.login()'); await pg.wait_for_timeout(1500)
        r = await pg.evaluate("(() => { const o = JSON.parse(localStorage.getItem('soramemo.cache.u1') || 'null'); return o && { f:o.s.flights.length, c:o.s.checkins.length, tr:o.s.flights.some(f => f.track), n:S.flights.length, at:o.at > 0 }; })()")
        check('1 読めたら端末に残る・飛んだ線は残さない', bool(r) and r['f'] == r['n'] and r['f'] > 0 and r['c'] > 0 and not r['tr'] and r['at'], r)
        n = r['f'] if r else 0
        allerr += errs; await pg.close()
        # 2 ログインしたまま、電波なしで開き直す
        pg, errs = await openp(c, 'window.__qFail = true; window.__startSession = true;')
        r = await pg.evaluate("({ n:S.flights.length, c:S.checkins.length, at:S_CACHE_AT, msg:$('msg').textContent, err:$('msg').classList.contains('err') })")
        check('2 電波なしで開き直しても記録が出る', r['n'] == n and r['c'] > 0 and r['at'] > 0, r)
        check('2 「読み込めませんでした」ではなく、読んだ時刻を添えて伝える', '読んだ記録を出しています' in r['msg'] and not r['err'], r['msg'])
        await pg.evaluate("goTab('book')"); await pg.wait_for_timeout(800)
        r = await pg.evaluate("document.querySelectorAll('#zkTsume button').length")
        check('2 図鑑が開ける', r > 0, r)
        # 3 つながったら読み直す
        await pg.evaluate("window.__qFail = false; __fake.db.flights.push(Object.assign({}, __fake.db.flights[0], {id:999})); dispatchEvent(new Event('online'))"); await pg.wait_for_timeout(2500)
        r = await pg.evaluate("({ at:S_CACHE_AT, n:S.flights.length })")
        check('3 つながったらサーバーから読み直す', r['at'] == 0 and r['n'] == n + 1, r)
        allerr += errs; await pg.close()
        # 6 電波が弱い（読み込みが9秒かかる）
        pg, errs = await openp(c, 'window.__netDelay = 9000; window.__startSession = true;')
        await pg.wait_for_timeout(5500)
        r = await pg.evaluate("({ at:S_CACHE_AT, n:S.flights.length })")
        check('6 6秒たつまでに、残した記録を出す', r['at'] > 0 and r['n'] == n + 1, r)
        await pg.wait_for_timeout(6000)
        r = await pg.evaluate("({ at:S_CACHE_AT, n:S.flights.length, msg:$('msg').textContent })")
        check('6 読めたらサーバーの記録に差し替える（開き直した偽のサーバーは元の便の数）', r['at'] == 0 and r['n'] == n and '読んだ記録を出しています' not in r['msg'], r)
        # 7 案内板
        now = datetime.now(timezone.utc); iso = lambda m: (now + timedelta(minutes=m)).isoformat()
        BOARD = {'iata':'HND','now':iso(0),'hours':[{'h':h,'flights':2,'late':0,'cancel':0,'ref':0} for h in range(24)],
          'next_arr':[{'flight':'JL501','other':'CTS','sched':iso(40),'t':iso(40)}], 'next_dep':[{'flight':'JL502','other':'CTS','sched':iso(20),'t':iso(20)}]}
        async def ok(rt): await rt.fulfill(status=200, body=json.dumps(BOARD), content_type='application/json', headers={'Access-Control-Allow-Origin':'*'})
        await pg.route('https://fake.supabase.co/rest/v1/rpc/airport_board', ok)
        r = await pg.evaluate("loadBoard('HND').then(d => ({ got:!!d, kept:!!(JSON.parse(localStorage.getItem('soramemo.board.kept') || '{}'))['HND.' + BOARD_KIND], k:!!d.keptAt }))")
        check('7 読めた案内板を端末に残す', r['got'] and r['kept'] and not r['k'], r)
        await pg.unroute('https://fake.supabase.co/rest/v1/rpc/airport_board')
        await pg.route('https://fake.supabase.co/rest/v1/rpc/airport_board', lambda rt: rt.abort())
        r = await pg.evaluate("(BOARD = null, BOARD_AP = null, loadBoard('HND').then(d => ({ got:!!d, k:d && d.keptAt > 0, n:d && d.next_dep.length, err:BOARD_ERR, html:d ? boardKeptHTML(d.keptAt) : '' })))")
        check('7 読めないときは残した案内板を時刻つきで出す', r['got'] and r['k'] and r['n'] == 1 and r['err'] is None and '読んだ時刻表です' in r['html'], r)
        r = await pg.evaluate("(localStorage.setItem('soramemo.board.kept', JSON.stringify({ ['HND.' + BOARD_KIND]: { at:Date.now() - 13 * 36e5, d:{ next_dep:[] } } })), BOARD = null, BOARD_AP = null, loadBoard('HND').then(d => ({ got:!!d, err:BOARD_ERR })))")
        check('7 12時間より前の案内板は出さない（前のまま「読み込めませんでした」）', not r['got'] and r['err'] == 'HND', r)
        # 5 ログアウトで消す
        await pg.evaluate("$('logout').click()"); await pg.wait_for_timeout(1200)
        r = await pg.evaluate("localStorage.getItem('soramemo.cache.u1')")
        check('5 ログアウトで端末の記録を消す', r is None, r)
        allerr += errs; await c.close()
        # 4 残した記録がない
        c = await newctx(b)
        pg, errs = await openp(c, 'window.__qFail = true; window.__startSession = true;')
        r = await pg.evaluate("({ n:S.flights.length, msg:$('msg').textContent, at:S_CACHE_AT })")
        check('4 残した記録がなければ前のまま「読み込めませんでした」', r['n'] == 0 and '読み込めませんでした' in r['msg'] and r['at'] == 0, r)
        allerr += errs; await c.close(); await b.close()
    print('errors', allerr if allerr else [])
    if fails: print('NG:', fails); sys.exit(1)
asyncio.run(main())
