import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# はじめの3つ・画面の一言・使い方のページ（12/23 本人「3つの説明だけ」）
#   ・ログインしていない人と、登録して30日までの人にだけ出る。3つ終わるか × で消える
#   ・ログインしていない人が便を足そうとしたら、登録のあとに、その便がそのまま残って地図に線が出る
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
import asyncio, datetime
from playwright.async_api import async_playwright
sys.path.insert(0, HERE); from keepls import reload_keep, goto_http   # 読み込み直すところは http で開く
SHOTS = os.path.join(WORK, 'shots-first3'); os.makedirs(SHOTS, exist_ok=True)
FAR = (36.5, 138.2)   # 空港の範囲の外
NEW = "window.__userCreatedAt = new Date().toISOString();"
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
async def page(b, w=390, h=844, init='', geo=FAR, fresh=False):   # fresh：はじめて開いた人（登録の画面が先に出る。12/23 #397）
    c = await b.new_context(viewport={'width':w,'height':h}, device_scale_factor=2, geolocation={'latitude':geo[0],'longitude':geo[1],'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    await c.add_init_script("localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');" + init)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(700)
    if not fresh and await pg.evaluate("$('dAuth').open && !user"): await pg.click('#dAuth [data-au=close]'); await pg.wait_for_timeout(300)   # 「登録しないで見る」
    return c, pg, errs
FIT = """(() => { const r = s => { const e = document.querySelector(s); return e && e.offsetHeight ? e.getBoundingClientRect() : null; }, nav = r('nav.tabs .in').top;
  const f = r('#first3'), p = r('#bpass'), t = r('#obTry');
  return { nav, first3:f && f.bottom, obTry:t && t.bottom, passTop:p.top, rows:[...document.querySelectorAll('#first3 .rw')].filter(e => e.offsetHeight).length, small:[...document.querySelectorAll('#first3 button:not(.ok), #obTry button')].filter(e => e.offsetHeight && e.offsetHeight < 44).length, over:document.documentElement.scrollWidth > innerWidth }; })()"""
async def main():
    day = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=9))
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # 1. 大きさごと：3つ（低い画面は次の1つ）がタブ帯に隠れない
        for w, h, n in ((390, 844, 3), (375, 812, 3), (430, 932, 3), (390, 664, 1), (375, 667, 1)):
            c, pg, errs = await page(b, w, h); f = await pg.evaluate(FIT)
            check(f'{w}×{h}：{n}行・タブ帯に隠れない・押す所 44 以上', f['rows'] == n and f['first3'] <= f['nav'] and f['obTry'] <= f['nav'] + 1 and not f['small'] and not f['over'], f)
            await pg.screenshot(path=os.path.join(SHOTS, f'home-{w}x{h}.png'))
            if (w, h) == (390, 844):
                check('0 / 3 から始まる', '0 / 3' in await pg.inner_text('#first3'))
                check('自動のテストでは一言は出ない', await pg.evaluate("goTab('book'); document.querySelectorAll('.onehint:not([hidden])').length") == 0)
            check('JS のエラーがない', not errs, errs[:3]); await c.close()
        # 2. 一言：はじめて開いたときだけ
        c, pg, errs = await page(b, init='window.F3_HINT = true;')
        for k in ('book', 'log', 'ops', 'sg'):
            await pg.click(f'nav.tabs button[data-v="{k}"]'); await pg.wait_for_timeout(500)
            check(f'一言が出る：{k}', await pg.is_visible(f'.onehint[data-hint="{k}"]') and await pg.locator('.onehint:visible').count() == 1)
            await pg.screenshot(path=os.path.join(SHOTS, f'hint-{k}.png'))
            if k == 'book': await pg.click('.onehint[data-hint="book"] [data-hint-ok]'); check('「わかった」で消える', not await pg.is_visible('.onehint[data-hint="book"]'))
        for k in ('book', 'log', 'ops', 'sg'):
            await pg.click(f'nav.tabs button[data-v="{k}"]'); await pg.wait_for_timeout(150)
            check(f'2回目は出ない：{k}', await pg.locator('.onehint:visible').count() == 0)
        # 3. 使い方のページ
        await pg.click('nav.tabs button[data-v="home"]'); await pg.wait_for_timeout(300)
        await pg.click('#obTry [data-guide-open]'); await pg.wait_for_timeout(300)
        check('ホームの「使い方」からページが開く', await pg.is_visible('#dGuide') and '困ったとき' in await pg.inner_text('#dGuide'))
        sm = await pg.evaluate("[...document.querySelectorAll('#dGuide button, #dGuide summary')].filter(e => e.offsetHeight && e.offsetHeight < 44).length + ([...document.querySelectorAll('#dGuide *')].some(e => e.getBoundingClientRect().right > innerWidth + .5) ? 100 : 0)")
        check('使い方：押す所 44 以上・はみ出しなし', sm == 0, sm)
        await pg.screenshot(path=os.path.join(SHOTS, 'guide.png'))
        await pg.click('[data-guide="ops"]'); await pg.wait_for_timeout(300)
        check('「いまの空港」へ進む', not await pg.is_visible('#dGuide') and await pg.evaluate('currentView()') == 'ops')
        for k, sel in (('fb', '#dFb'),):
            await pg.evaluate('guideOpen()'); await pg.click(f'[data-guide="{k}"]'); await pg.wait_for_timeout(300)
            check(f'使い方から開く：{k}', await pg.is_visible(sel)); await pg.evaluate(f"document.querySelector('{sel}').close()")
        await pg.evaluate("guideOpen()"); await pg.click('[data-guide="pins"]'); await pg.wait_for_timeout(300)
        check('使い方から知らせが開く', await pg.evaluate("[...document.querySelectorAll('dialog[open]')].length === 1 && !$('dGuide').open")); await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
        await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(200)
        await pg.click('[data-f3="stamp"]'); await pg.wait_for_timeout(300)
        check('3つ目を押すと「印のもらい方」が開いて見える', await pg.is_visible('#gdStamp li')); await pg.screenshot(path=os.path.join(SHOTS, 'guide-stamp.png'))
        await pg.click('#dGuide [data-guide="stamp"]'); await pg.wait_for_timeout(700)
        check('「デモで試す」でデモになり、はじめの3つは出ない', await pg.evaluate('demo') and not await pg.is_visible('#first3'))
        check('JS のエラーがない（一言・使い方）', not errs, errs[:3]); await c.close()
        # 4. 次に乗る日 → 前に乗った便（登録をはさむ）
        c, pg, errs = await page(b, init=NEW + "window.F3_HINT = true;")
        hnd, cts = [await pg.evaluate(f'IATA.{x}.id') for x in ('HND', 'CTS')]
        await pg.click('[data-f3="plan"]'); await pg.wait_for_timeout(200)
        await pg.select_option('#obFrom', str(hnd)); await pg.select_option('#obTo', str(cts)); await pg.fill('#obDay', (day + datetime.timedelta(days=20)).strftime('%Y-%m-%d')); await pg.dispatch_event('#obDay', 'change')
        await pg.click('[data-ob=save]'); await pg.wait_for_timeout(300)
        check('予定を入れると 1 / 3', '1 / 3' in await pg.inner_text('#first3') and await pg.is_disabled('[data-f3="plan"]'))
        await pg.click('[data-f3="flight"]'); await pg.wait_for_timeout(500)
        check('前に乗った便：入力の画面と一言', await pg.is_visible('#mNo') and await pg.is_visible('.onehint[data-hint="mf"]')); await pg.screenshot(path=os.path.join(SHOTS, 'flight-form.png'))
        flown = (day - datetime.timedelta(days=40)).strftime('%Y-%m-%d')
        await pg.fill('#mDate', flown); await pg.select_option('#mFrom', str(hnd)); await pg.select_option('#mTo', str(cts))
        await pg.evaluate('__fake.db.checkins.length = 0; __fake.db.flights.length = 0')
        await pg.click('#mAdd'); await pg.wait_for_timeout(300)
        check('ログインしていないと、登録の画面', await pg.evaluate("$('dAuth').open") and await pg.evaluate('__fake.db.manual_flights.length') == 0)
        await pg.evaluate('authClose()'); await pg.wait_for_timeout(200)
        check('やめたら「まだ残っていません」', 'まだ残っていません' in await pg.inner_text('#mMsg'))
        await pg.click('#mAdd'); await pg.wait_for_timeout(300)
        await pg.click('#dAuth [data-au=to-code]'); await pg.wait_for_timeout(150); await pg.fill('#auEmail', 'new@example.com'); await pg.click('[data-au="login-send"]'); await pg.wait_for_timeout(500)
        await pg.fill('#auCode', '12345678'); await pg.wait_for_timeout(200)
        if await pg.is_visible('[data-au="verify"]'): await pg.click('[data-au="verify"]')
        await pg.wait_for_timeout(900)
        if await pg.is_visible('[data-au="agree"]'): await pg.click('[data-au="agree"]'); await pg.wait_for_timeout(900)
        await pg.wait_for_timeout(600)
        rows = await pg.evaluate('__fake.db.manual_flights'); check('登録のあと、その便が1つだけ残る', len(rows) == 1 and rows[0]['from_airport'] == hnd and rows[0]['to_airport'] == cts and rows[0]['flown_on'] == flown, rows)
        check('地図に点線が出る（路線の数には入れない）', await pg.evaluate("currentView() === 'log' && VIEW.log === 'map' && !$('lsList').hidden && document.querySelectorAll('#map path[data-book]').length === 1 && fbRoutes(FB_ES).length === 0 && $('flights').innerText.includes('手で記録')")); await pg.screenshot(path=os.path.join(SHOTS, 'first-flight-map.png'))
        await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(500)
        f = await pg.evaluate(FIT); check('登録した人にも 2 / 3 で出る・タブ帯に隠れない', '2 / 3' in await pg.inner_text('#first3') and f['first3'] <= f['nav'], f); await pg.screenshot(path=os.path.join(SHOTS, 'home-login.png'))
        await pg.evaluate("S.checkins.push({a:IATA.HND.id, t:Date.now(), term:null}); render(); homeState()"); await pg.wait_for_timeout(200)
        check('3つ終わると消える', not await pg.is_visible('#first3'))
        await pg.evaluate("openMyPage()"); await pg.wait_for_timeout(200); await pg.click('#mpIdx [data-guide-open]'); await pg.wait_for_timeout(200)
        check('マイページの目次から「使い方」が開く', await pg.is_visible('#dGuide') and not await pg.is_visible('#dSettings'))
        check('JS のエラーがない（登録）', not errs, errs[:3]); await c.close()
        # 4b. 先に登録だけ済ませた人（12/23 本人「はじめにユーザー登録を済ませて」）：登録を終えたホームに 0 / 3 で出る。前に × で閉じていても出る
        for w, h, n, shut in ((390, 844, 3, 1), (390, 844, 3, 0), (375, 812, 1, 0), (390, 664, 1, 0), (375, 667, 1, 1)):
            c, pg, errs = await page(b, w, h, init=NEW + ("localStorage.setItem('soramemo.obTry', '0');" if shut else ''), fresh=not shut)
            await pg.evaluate('__fake.db.checkins.length = 0; __fake.db.flights.length = 0; __fake.db.manual_flights.length = 0; Object.assign(__fake.db.user_profiles[0], {agreed_at:null, display_name:null, terms_version:null, privacy_version:null})')
            check(f'{w}×{h}：はじめて開くと登録の画面が先に出る', await pg.is_visible('#dAuth [data-au=to-code]')) if not shut else await pg.click('#gateLogin'); await pg.wait_for_timeout(300)
            await pg.click('#dAuth [data-au=to-code]'); await pg.wait_for_timeout(150); await pg.fill('#auEmail', 'first@example.com'); await pg.click('[data-au="login-send"]'); await pg.wait_for_timeout(500)
            await pg.fill('#auCode', '12345678'); await pg.wait_for_timeout(200)
            if await pg.is_visible('[data-au="verify"]'): await pg.click('[data-au="verify"]')
            await pg.wait_for_timeout(900)
            if await pg.is_visible('[data-au="agree"]'): await pg.click('[data-au="agree"]')
            await pg.wait_for_timeout(1500); await pg.screenshot(path=os.path.join(SHOTS, f'registered-{w}x{h}.png'))
            f = await pg.evaluate(FIT); vis = await pg.is_visible('#first3')
            check(f'{w}×{h}{"（前に × で閉じた人）" if shut else ""}：登録を終えたホームに 0 / 3・タブ帯に隠れない', vis and '0 / 3' in await pg.inner_text('#first3') and f['rows'] == n and f['first3'] <= f['nav'] and not f['small'] and not f['over'], f)
            check(f'{w}×{h}：何も残していないあいだは、0 だけの帯は出ない・ようこそは1行', not await pg.is_visible('#homeStrip') and await pg.is_visible('#welcomeName') and await pg.evaluate("$('welcomeCard').offsetHeight") <= 48)
            await pg.evaluate("S.checkins.push({a:IATA.HND.id, t:Date.now(), term:null}); render(); homeState()"); await pg.wait_for_timeout(500); f = await pg.evaluate(FIT)
            check(f'{w}×{h}：1 / 3 でも帯が出て、タブ帯に隠れない', '1 / 3' in await pg.inner_text('#first3') and await pg.is_visible('#homeStrip') and f['first3'] <= f['nav'], f)
            await pg.screenshot(path=os.path.join(SHOTS, f'registered1-{w}x{h}.png'))
            check('JS のエラーがない（先に登録）', not errs, errs[:3]); await c.close()
        # 5. 前からの人には出ない・× で消える
        c, pg, errs = await page(b, init='window.F3_HINT = true; window.__startSession = true;')
        await pg.evaluate("goTab('book')"); await pg.wait_for_timeout(200)
        check('30日より前に登録した人には、一言は出ない', await pg.locator('.onehint:visible').count() == 0)
        await pg.evaluate("goTab('home')"); check('30日より前に登録した人には、はじめの3つは出ない', not await pg.is_visible('#first3')); await c.close()
        c, pg, errs = await page(b); await goto_http(pg, os.path.join(WORK,'index_server_test.html')); await pg.wait_for_timeout(900); await pg.click('#dAuth [data-au=close]'); await pg.wait_for_timeout(200); await pg.click('#obTryX'); await pg.wait_for_timeout(200)
        check('× で消えて、いつもの案内（ログイン・デモ）', not await pg.is_visible('#first3') and await pg.is_visible('#gateLogin')); await reload_keep(pg); await pg.wait_for_timeout(900)
        check('開き直しても消えたまま', not await pg.is_visible('#first3')); await c.close()
        await b.close()
    print('errors', fails); sys.exit(1 if fails else 0)
asyncio.run(main())
