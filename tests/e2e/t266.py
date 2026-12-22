import os, sys, asyncio, shutil, base64, json, datetime
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t266 12/22 本人「すべて直そう、無料でいいよ」：
#   1 書き出しに、手で足した便の便名と、全便の運賃・座席・金額が入る
#   2 iPhone アプリ：書き出しは共有の画面へ（取り消し・失敗で「書き出しました」と言わない）、画像は写真に保存、印の振動は自前の部品
#   3 「払った金額」の欄がほかの欄と同じ見た目
#   4 過去1年分のまとめ取り込みはだれでも。1年より前・もう記録がある便は入れない。書き出した CSV を貼っても二重にならない
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.native.locwhy','1');"
CAP = LS + """window.__calls = []; window.__mode = 'ok';
const dev = { shareFile: async o => { __calls.push(['shareFile', o]); if(__mode === 'fail') throw Object.assign(new Error('x'), {code:'FAILED'}); return { completed: __mode === 'ok' }; },
  saveImage: async o => { __calls.push(['saveImage', o]); if(__mode === 'denied') throw Object.assign(new Error('x'), {code:'DENIED'}); }, tap: async () => { __calls.push(['tap']); } };
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: n => n === 'SoraDevice' ? dev : ({}), Plugins: {} };"""
SETUP = """() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); const id = i => IATA[i].id, t0 = Date.parse('2026-02-01T08:00:00+09:00');
  S = blank(); S.checkins = [{a:id('HND'),t:t0,acc:20,term:null}];
  S.flights = [{id:'a1',from:id('HND'),to:id('CTS'),dep:t0,arr:t0+7.2e6,km:820,airline:'JL',no:'JL501',fare:null,seat:'12A',price:15800}];
  S.manual = [{from:id('ITM'),to:id('OKA'),d:'2026-03-03',airline:'NH',no:'NH765',fare:'ANA:E_STD',seat:null,price:0}]; render(); }"""
J = datetime.timezone(datetime.timedelta(hours=9)); today = datetime.datetime.now(J).date()
D = lambda n: (today - datetime.timedelta(days=n)).isoformat()
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        async def page(init):
            c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo', accept_downloads=True); await c.add_init_script(init)
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof yearCard === "function"'); await pg.wait_for_timeout(800)
            return pg
        # ---- ブラウザ
        pg = await page(LS); await pg.evaluate(SETUP); await pg.evaluate("openMyPage('data')")
        async with pg.expect_download() as d: await pg.click('[data-export=csv]')
        csv = open(await (await d.value).path(), encoding='utf-8-sig').read(); L = csv.splitlines()
        check('1 CSV：列', L[0] == '日付,出発,到着,航空会社,便名,距離km,種類,運賃,座席,払った金額', L[0])
        check('1 CSV：チェックインの便の座席・金額', L[1] == '2026-02-01,HND,CTS,JL,JL501,820,チェックイン,,12A,15800', L[1])
        check('1 CSV：手で足した便の便名・運賃・0円', L[2].startswith('2026-03-03,ITM,OKA,NH,NH765,') and L[2].endswith(',記録帳,エコノミー：スタンダード,,0'), L[2])
        async with pg.expect_download() as d: await pg.click('[data-export=json]')
        j = json.load(open(await (await d.value).path(), encoding='utf-8'))
        check('1 JSON', j['manual'][0]['flight_no'] == 'NH765' and j['manual'][0]['fare_name'] == 'エコノミー：スタンダード' and j['manual'][0]['price'] == 0 and j['flights'][0]['seat'] == '12A' and j['flights'][0]['price'] == 15800, j['manual'][0])
        check('1 ブラウザでは「書き出しました」', '書き出しました' in await pg.inner_text('#msg'))
        # ---- 取り込み（未ログイン → ログイン、そらメモ＋なし）
        await pg.evaluate("$('dSettings').close(); goTab('log')"); await pg.click('#flAdd'); await pg.wait_for_timeout(450)
        check('4 取り込みの欄が出て、そらメモ＋の札がない', await pg.is_visible('#importBox') and 'そらメモ' not in await pg.inner_text('#importBox summary'))
        r = await pg.evaluate("['mPrice','mNo','mDate'].map(i => { const e = $(i), c = getComputedStyle(e); return [e.offsetHeight, c.borderTopWidth, c.borderTopStyle, c.borderRadius]; })")
        check('3 金額の欄がほかの欄と同じ見た目', r[0][:4] == r[1][:4] and r[0][0] >= 44, r)
        await pg.click('#importBox summary'); await pg.fill('#impText', f'{D(30)},HND,CTS,JAL'); await pg.click('#impCheck')
        check('4 ログインしていなければ案内', 'ログインしてください' in await pg.inner_text('#impPreview'))
        await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(700)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); goTab('log'); $('lsBook').hidden || 0")
        if not await pg.is_visible('#impText'): await pg.click('#flAdd'); await pg.wait_for_timeout(450)
        y1 = today.replace(year=today.year - 1, day=min(today.day, 28)) if today.month == 2 else today.replace(year=today.year - 1)
        text = '\n'.join(['日付,出発,到着,航空会社,便名', f'{D(30)},HND,CTS,JAL,JL0501', f'{D(29)},新千歳,羽田,,NH50', f'{y1.isoformat()},ITM,OKA,ANA,765', f'{D(400)},HND,FUK', f'{D(10)},HND,HND', f'{D(9)},HND,CTS,JAL,ほげ', f'{D(0)},HND,FUK'])
        await pg.fill('#impText', text); await pg.click('#impCheck'); t = await pg.inner_text('#impPreview')
        check('4 確認：4件・3件は理由つき', '4件を取り込めます' in t and '3件は取り込みません' in t and '1年より前の便です' in t and '便名が読めません' in t and '1便ずつ足せます' in t and 'そらメモ＋' not in t, t[:90])
        await pg.locator('#importBox').scroll_into_view_if_needed(); await pg.screenshot(path=os.path.join(WORK, 't266-import.png'))
        n0 = await pg.evaluate('__fake.db.manual_flights.length')
        await pg.click('#impGo'); await pg.wait_for_timeout(600)
        rows = await pg.evaluate('__fake.db.manual_flights.map(r => [r.flown_on, r.airline, r.flight_no])')
        check('4 そらメモ＋でなくても取り込める（便名・航空会社つき）', len(rows) == n0 + 4 and [D(30), 'JL', 'JL501'] in rows and [D(29), 'NH', 'NH50'] in rows and [y1.isoformat(), 'NH', 'NH765'] in rows, rows)
        await pg.fill('#impText', text); await pg.click('#impCheck'); t = await pg.inner_text('#impPreview')
        check('4 もう一度貼っても入らない', '0件を取り込めます' in t and t.count('もう記録があります') == 4 and await pg.is_disabled('#impGo'), t[:60])
        r = await pg.evaluate("(async () => { const x = parseImport((await exportData('csv').blob.text()).replace(/^\\uFEFF/, '')); return x.map(r => r.errs.join()); })()")
        check('4 書き出した CSV を貼っても二重にならない', len(r) >= 4 and all(e in ('もう記録があります', '1年より前の便です') or '見つかりません' in e for e in r), r)
        # ---- iPhone アプリ
        nv = await page(CAP); await nv.evaluate(SETUP); await nv.evaluate("openMyPage('data')")
        await nv.evaluate("__mode = 'cancel'"); await nv.click('[data-export=csv]'); await nv.wait_for_timeout(300)
        r = await nv.evaluate("({ c:__calls.map(x => [x[0], x[1].name, x[1].data]), m:$('msg').textContent })")
        ok = len(r['c']) == 1 and r['c'][0][0] == 'shareFile' and r['c'][0][1].endswith('.csv') and 'NH765' in base64.b64decode(r['c'][0][2]).decode('utf-8-sig')
        check('2 書き出しは部品に中身ごと渡す', ok, r['c'][0][:2]); check('2 取り消したら「書き出しました」と言わない', '書き出しました' not in r['m'], r['m'])
        await nv.evaluate("__mode = 'fail'"); await nv.click('[data-export=json]'); await nv.wait_for_timeout(300); check('2 失敗を伝える', '書き出せませんでした' in await nv.evaluate("$('msg').textContent"))
        await nv.evaluate("__mode = 'ok'"); await nv.click('[data-export=json]'); await nv.wait_for_timeout(300); check('2 渡せたら伝える', '.json を書き出しました' in await nv.evaluate("$('msg').textContent"))
        await nv.evaluate("(async () => { $('dSettings').close(); await openShare(await yearCard(2026), 'soramemo-2026.png'); })()"); await nv.wait_for_timeout(300)
        await nv.evaluate("__calls.length = 0; __mode = 'denied'"); await nv.click('#shareSave'); await nv.wait_for_timeout(300); check('2 写真の許可がなければ直し方を出す', '許可してください' in await nv.inner_text('#shareHint'))
        await nv.evaluate("__calls.length = 0; __mode = 'ok'"); await nv.click('#shareSave'); await nv.wait_for_timeout(300)
        r = await nv.evaluate("({ n:__calls[0][0], d:__calls[0][1].data.slice(0, 12), h:$('shareHint').textContent })"); check('2 画像を写真に保存', r['n'] == 'saveImage' and base64.b64decode(r['d'])[1:4] == b'PNG' and '写真に保存しました' in r['h'], r)
        r = await nv.evaluate("(() => { __calls.length = 0; vibRender(); stampBuzz(); const a = __calls.length; localStorage.setItem('soramemo.stamp.vibrate', '0'); stampBuzz(); return { a, b:__calls.length, row:!$('vibRow').hidden, w:__calls[0] && __calls[0][0] }; })()")
        check('2 印の振動は部品で1回、切れば鳴らない', r == {'a':1,'b':1,'row':True,'w':'tap'}, r)
        await b.close()
    print('errors', errs + fails)
    sys.exit(1 if errs or fails else 0)
asyncio.run(main())
