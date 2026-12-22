import os, sys, asyncio, shutil, json
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t267 12/22 本人「だぶってる」：
#   1 手で足した便と、チェックインでできた同じ便を、日誌・年のまとめ・修行・パスポート・CSV で1便にする（記録は消さない）
#   2 便名が違う便・航空会社が違う便・便名のない2回目は別の便のまま。運賃・座席・金額は手入力から補う
#   3 もう日誌にある便は「＋」から足せない
#   4 iPhone で送っても、見方のタブが時計と重ならない（上に帯）。年の細い帯は時計の下に止まる
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');"
SETUP = """(more) => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); const id = i => IATA[i].id, T = s => Date.parse('2026-12-' + s + ':00+09:00');
  const F = (i, a, b, dep, arr, no) => ({id:i, from:id(a), to:id(b), dep:T(dep), arr:T(arr), km:820, airline:no ? no.slice(0,2) : null, no, fare:null, seat:null, price:null});
  const M = (i, a, b, d, no, x) => ({id:i, from:id(a), to:id(b), d:'2026-12-' + d, airline:no ? no.slice(0,2) : null, no, fare:null, seat:null, price:null, ...x});
  S = blank(); S.checkins = [{a:id('HND'),t:T('14T12:00'),acc:20,term:null}];
  S.flights = [F('f1','HND','CTS','16T15:53','16T17:26','JL521'), F('f2','HND','CTS','20T19:12','20T20:39','JL527'), F('f3','CTS','HND','20T21:31','20T23:33','JL530')];
  S.manual = [M(1,'HND','CTS','20','JL527',{fare:'JAL:Y_FLEX',seat:'12A',price:15800}), M(2,'CTS','HND','20','JL530',{})];
  if(more){ S.flights.push(F('g1','ITM','OKA','10T08:00','10T10:00',null), F('g2','FUK','HND','11T08:00','11T10:00','JL300')); 
    S.manual.push(M(3,'HND','CTS','20','JL501',{}), M(4,'ITM','OKA','10','NH765',{}), M(5,'ITM','OKA','10',null,{}), M(6,'FUK','HND','11',null,{airline:'NH'}), M(7,'FUK','HND','12','JL300',{})); }
  goTab('log'); render(); }"""
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context(viewport={'width':440,'height':956}, timezone_id='Asia/Tokyo', accept_downloads=True); await c.add_init_script(LS)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof yearCard === "function"'); await pg.wait_for_timeout(800)
        # ---- 1 本人の画面と同じ形
        await pg.evaluate(SETUP, False)
        t = await pg.inner_text('#flights')
        check('1 日誌：3行・手入力の行が出ない', await pg.locator('#flights .fbrow').count() == 3 and '手で記録' not in t, t[:60])
        check('1 数：3便', await pg.evaluate("fbSum(FB_ES).n") == 3 and await pg.evaluate("yearStats(2026).n ?? fbEntries().length") == 3)
        r = await pg.evaluate("(() => { const s = statusRows(), y = sgYear(2026), l = sgLS(); return { n:s.length, j:y.JAL.n, ls:l.v, price:y.JAL.price, fare:s.find(r => r.ref.id === 'f2').fare, pm:passStats(2026).manual, pn:passStats(2026).n }; })()")
        check('1 修行・パスポート：3便・運賃と金額は手入力から', r == {'n':3,'j':3,'ls':15,'price':15800,'fare':'JAL:Y_FLEX','pm':0,'pn':3}, r)
        check('1 記録は消えない・書き換わらない', await pg.evaluate("S.manual.length === 2 && S.flights[1].seat === null && S.flights[1].fare === null"))
        check('1 自分で直したポイントも引き継ぐ', await pg.evaluate("sgFixOf(statusRows().find(r => r.ref.id === 'f2'), {fix:{m1:{pts:999}}}).pts") == 999)
        await pg.click('#flights .fbrow[data-fbv=f2]'); t = await pg.inner_text('#dFbViewBody')
        check('1 くわしく：座席とまとめの一言', '12A' in t and '1便にまとめています' in t)
        await pg.click('#fvEdit'); check('1 直す画面に手入力の金額・運賃', await pg.input_value('#fPrice') == '15800' and await pg.input_value('#fFare') == 'JAL:Y_FLEX', await pg.input_value('#fFare'))
        await pg.evaluate("$('dFlight').close()")
        for k in ('csv', 'json'):
            await pg.evaluate("openMyPage('data')")
            async with pg.expect_download() as d: await pg.click(f'[data-export={k}]')
            x = open(await (await d.value).path(), encoding='utf-8-sig').read(); await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
            if k == 'csv': L = x.strip().splitlines(); check('1 CSV：1行＝1便', len(L) == 4 and '記録帳' not in x and '12A,15800' in L[2], L)
            else: j = json.loads(x); check('1 JSON：全部残して印', len(j['manual']) == 2 and all(m['same_as_checkin'] for m in j['manual']) and len(j['flights']) == 3)
        # ---- 2 別の便は別のまま
        await pg.evaluate(SETUP, True)
        r = await pg.evaluate("fbEntries().filter(e => e.kind === 'book').map(e => e.m.id).sort()")
        check('2 便名違い・2件目・会社違い・日違いは残る', r == [3, 5, 6, 7], r)
        check('2 便名のないフライトに便名を補う', await pg.evaluate("fbEntries().find(e => e.key === 'g1').f.no") == 'NH765')
        await pg.evaluate("S.flights[1].car = true; render()")
        check('2 車などとはまとめない', await pg.evaluate("fbEntries().some(e => e.kind === 'book' && e.m.id === 1)"))
        # ---- 3 足すとき
        await pg.evaluate("__fake.login()"); await pg.wait_for_timeout(700); await pg.evaluate(SETUP, False)
        await pg.evaluate("window.__n0 = __fake.db.manual_flights.length; setLogSeg('book')")
        async def add(no):
            await pg.evaluate("(no) => { $('mFrom').value = IATA.HND.id; $('mTo').value = IATA.CTS.id; $('mDate').value = '2026-12-16'; $('mAirline').value = 'JL'; $('mNo').value = no; }", no)
            await pg.evaluate("$('mAdd').onclick()"); return await pg.inner_text('#mMsg'), await pg.evaluate("__fake.db.manual_flights.length - __n0")
        r = await add('521'); check('3 同じ便は足さない', 'もう日誌にあります' in r[0] and r[1] == 0, r)
        r = await add(''); check('3 便名なしも足さない', 'もう日誌にあります' in r[0] and r[1] == 0, r)
        r = await add('505'); check('3 便名が違えば足せる', '追加しました' in r[0] and r[1] == 1, r)
        r = await add('0505'); check('3 手で足した便と便名まで同じなら足さない', 'もう日誌にあります' in r[0] and r[1] == 1, r)
        # ---- 4 iPhone の上の余白
        cdp = await c.new_cdp_session(pg); await cdp.send('Emulation.setSafeAreaInsetsOverride', {'insets':{'top':62,'bottom':34}})
        await pg.evaluate(SETUP, True); await pg.evaluate("setLogSeg('list'); document.querySelectorAll('dialog[open]').forEach(d => d.close()); $('flights').style.minHeight = '3000px'")
        s = await pg.evaluate("(() => { const c = getComputedStyle(document.body, '::before'); return [c.position, c.height, c.backgroundColor === getComputedStyle(document.body).backgroundColor]; })()")
        check('4 上に帯（中身の色）', s == ['fixed', '62px', True], s)
        y = await pg.evaluate("$('logViews').getBoundingClientRect().top + scrollY"); await pg.evaluate("y => scrollTo(0, y - 15)", y); await pg.wait_for_timeout(300)
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'] + '-tabs.png')
        await pg.evaluate("scrollTo(0, scrollY + 400)"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("[$('fbMini').hidden, Math.round($('fbMiniBar').getBoundingClientRect().top)]")
        check('4 年の細い帯は時計の下', r == [False, 62], r)
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'] + '-mini.png')
        await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(300)
        check('4 ホームには付けない', await pg.evaluate("getComputedStyle(document.body, '::before').content") in ('none', 'normal'))
        await b.close()
    check('ページのエラーなし', not errs, errs[:3])
    print('失敗', fails); print('errors', errs)
    sys.exit(1 if fails else 0)
asyncio.run(main())
