import os, sys, json, shutil, asyncio, threading, functools, http.server
from playwright.async_api import async_playwright
# 機体図鑑：JAL・ANA の全機体と、特別塗装機（ほかの会社・海外も）を1冊で（12/23 本人「コンプは、特別塗装と合体したものを作って見せて」）
#   0 図鑑の上の「空港｜機体」：はじめは空港・選んだ側を覚える・実績からは来た側へ戻る・ホームの「最近の印」からは空港（12/24 本人「図鑑さ、空港と機体に分けようか」）
#   1 入口は1つ・全部の数＝通常塗装＋特別塗装・前の図鑑にあった特別塗装機が1機も消えない（海外・ほかの会社も）
#   2 乗った（JA-988A の書き方も同じ機体に）・見た（100機ずつ、全機ぶん聞く）・一覧にない機体は別に出す
#   3 塗装・会社・絞り込み・機種を開く・コンプの札・押すと機体専用の画面・特別塗装の画面からも来られる
#   4 「見た」を読めないときは、そう書く（読み直しをくり返さない）　5 幅 390・375 で横にはみ出さない（昼と夜）
#   偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'fleet-book')
SHOT = os.environ.get('T272_SHOTS', BASE)
DATA = json.load(open(os.path.join(ROOT, 'data', 'fleet_jal_ana.json'), encoding='utf-8')); REGS = [r for k in DATA['list'] for r in k['regs']]
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
def serve():
    shutil.rmtree(WORK, ignore_errors=True); shutil.copytree(WEB, WORK)
    open(os.path.join(WORK, 'config.js'), 'w').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK))
    threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv.server_address[1]
SEED = r"""(() => {
  const H = IATA.HND.id, F = IATA.FUK.id, d = n => Date.now() - n * 86400e3;
  const fl = [{ no:'NH241', airline:'NH', dep:d(3) }, { no:'NH243', airline:'NH', dep:d(4) }, { no:'JL501', airline:'JL', dep:d(5) }, { no:'JL503', airline:'JL', dep:d(6) }, { no:'JL505', airline:'JL', dep:d(7) }]
    .map((f, i) => ({ id:'t272-' + i, km:900, from:H, to:F, arr:f.dep + 6e6, ...f }));
  S.flights.push(...fl);
  const x = { NH241:{ reg:'JA873A', type:'B789' }, NH243:{ reg:'JA-988A', type:'B78X' }, JL501:{ reg:'JA301J', type:'B738' }, JL503:{ reg:'JA339J', type:'B738' }, JL505:{ reg:'JA732J', type:'B77W' } };
  for(const f of fl) FACTS.set(factKey(f), x[f.no]);
  FACTS_KEY = 'seeded';
  window.__calls = []; const rpc = sb.rpc.bind(sb);
  sb.rpc = async (n, a) => { if(n !== 'my_livery_seen') return rpc(n, a); window.__calls.push(a.p_regs.length); if(window.__seenFail) return { data:null, error:{ message:'x' } };
    return { data:['JA752A', 'JA755A', 'JA876A', 'JA819A', '9V-OJJ', 'JA01FJ'].filter(r => a.p_regs.includes(r)).map(reg => ({ reg, iata:'HND', at:new Date(Date.now() - 864e5).toISOString() })), error:null }; };
})()"""
OPEN = "goTab('book', 'main')"; SIDE = '[data-zkside="liv"]'
async def page(b, port, w=390, h=844, fail=False):
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, timezone_id='Asia/Tokyo', bypass_csp=True)
    await c.add_init_script("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1')")
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.fulfill(status=404, body=''))
    await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto(f'http://127.0.0.1:{port}/index.html'); await pg.wait_for_function('typeof render === "function"'); await pg.wait_for_timeout(500)
    await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(700)
    if fail: await pg.evaluate('window.__seenFail = true')
    await pg.evaluate(SEED); await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())"); await pg.evaluate(OPEN)
    return c, pg, errs
WIDE = "(() => { const W = document.documentElement.clientWidth; return [...document.querySelectorAll('#bookLiv *')].filter(e => !e.closest('.lvtabs') && e.getBoundingClientRect().right > W + 1).map(e => e.className + ':' + e.textContent.slice(0, 20)).slice(0, 5).concat(document.documentElement.scrollWidth > W ? ['page'] : []); })()"
async def main():
    port = serve(); check('一覧に同じ登録記号が2回ない', len(REGS) == len(set(REGS)) and len(REGS) > 400, len(REGS))
    async with async_playwright() as p:
        b = await p.chromium.launch(); c, pg, errs = await page(b, port)
        sp = await pg.evaluate("flaBook().filter(x => x.sp).map(x => x.reg)"); al = await pg.evaluate("flaBook().map(x => x.reg)"); n = len(REGS) - len([r for r in REGS if r in sp])
        check('特別塗装・アライアンス塗装は通常塗装に数えない', all(r in sp for r in ['JA819A', 'JA56AN', 'JA344J', 'JA339J', 'JA899A', 'JA861J', 'JA13HC']) and not any(r in sp for r in ['JA873A', 'JA711A', 'JA51AN']))
        check('前の図鑑の特別塗装機が1機も消えない・同じ機体が2回ない', await pg.evaluate("(() => { const h = new Set(flaBook().filter(x => x.sp).map(x => x.reg)); return Object.keys(LIVERY_NAMES).filter(r => !h.has(r)); })()") == [] and len(al) == len(set(al)) == n + len(sp), [len(al), n, len(sp)])
        ent = pg.locator('#bookHead ' + SIDE); SEEN = "[$('bookMain').hidden, $('bookLiv').hidden, $('bookHead').hidden, $('zkIdxBtn').hidden, BOOK_SEG].join()"
        check('はじめは空港の側・切り替えは2つ・「ほかの図鑑」の一覧はない', await pg.evaluate(SEEN) == 'false,true,false,false,main' and await pg.locator('[data-zkside]').count() == 2 and await pg.locator('[data-zkseg="others"]').count() == 0, await pg.evaluate(SEEN))
        await ent.click(); await pg.wait_for_timeout(1200); await pg.screenshot(path=os.path.join(SHOT, 'book-top.png'))
        kinds = [x.replace('\n', ' ') for x in await pg.locator('.flakind').all_inner_texts()]
        check('全部＝通常塗装＋特別塗装', f'10/ {len(al)}' in kinds[0] and f'6/ {n}' in kinds[1] and f'4/ {len(sp)}' in kinds[2], kinds)
        t = await pg.inner_text('#bookLiv'); check('乗った・見たの数', '乗った 4' in t and '見た 6' in t and '一覧にない機体' in t and 'JA732J' in t)
        check('100機ずつ、全機ぶん聞く', await pg.evaluate("Math.max(...__calls) <= 100 && __calls.reduce((a, x) => a + x, 0)") == len(al) + len(DATA['raw']), await pg.evaluate('__calls'))
        check('コンプの札（777-300 は2機とも見た・スクートは1機）', 'コンプ' in await pg.inner_text('[data-fla-open="ANA|B773"]') and 'コンプ' in await pg.inner_text('[data-fla-open="ほかの会社の特別塗装機|スクート"]') and await pg.locator('#bookLiv .flahd em').count() == 2)
        for k in ('ANA|B78X', 'JAL|B738'): await pg.click(f'[data-fla-open="{k}"]')
        check('JA-988A の書き方でも JA988A に乗った', '乗った' in await pg.inner_text('.flaone[data-acopen="JA-988A"]') and 'JA988A' in await pg.inner_text('.flaone[data-acopen="JA-988A"]'))
        check('同じ機種の中に、特別塗装機は名前つき・通常塗装は小さく', 'JAL Jubilee Express' in await pg.inner_text('.lvcard[data-acopen="JA339J"]') and await pg.locator('.flaone[data-acopen="JA301J"]').count() == 1)
        check('開いたあとも押した所に焦点が残る', await pg.evaluate("document.activeElement.dataset.flaOpen") == 'JAL|B738')
        await pg.evaluate("document.querySelector('[data-fla-open=\"JAL|B738\"]').scrollIntoView(); scrollBy(0, -20)"); await pg.wait_for_timeout(200); await pg.screenshot(path=os.path.join(SHOT, 'book-737.png'))
        await pg.click('[data-fla="mode:normal"]'); check('通常塗装だけ', await pg.locator('.lvcard').count() == 0 and await pg.locator('.flaone[data-acopen="JA339J"]').count() == 0)
        await pg.click('[data-fla="mode:special"]'); await pg.evaluate('scrollTo(0,0)'); await pg.wait_for_timeout(200); await pg.screenshot(path=os.path.join(SHOT, 'book-special.png'))
        check('特別塗装だけ（全部が名前つきで並ぶ）', await pg.locator('.lvcard').count() == len(sp) and await pg.locator('.flahd').count() == 0)
        await pg.click('[data-fla="g:OTHER"]'); t = await pg.inner_text('#bookLiv'); check('ほかの会社・海外の特別塗装機', 'スクート' in t and 'エミレーツ航空' in t and 'FDA' in t and await pg.locator('.lvcard.got').count() == 2)
        await pg.evaluate("document.querySelector('.flaco').scrollIntoView(); scrollBy(0, -120)"); await pg.wait_for_timeout(200); await pg.screenshot(path=os.path.join(SHOT, 'book-other.png'))
        await pg.click('[data-fla="mode:all"]'); await pg.click('[data-fla="g:ANA"]'); heads = await pg.eval_on_selector_all('#bookLiv .flaco h3', 'l => l.map(x => x.textContent)')
        check('ANA グループだけ', len(heads) == 3 and all('ANA' in h for h in heads), heads)
        await pg.click('[data-fla-open="ANAウイングス|DH8D"]'); check('位置の記録に出ない機体は「記録外」', '記録外' in await pg.inner_text('.flaone[data-acopen="JA841A"]') and 'まだ' in await pg.inner_text('.flaone[data-acopen="JA463A"]'))
        await pg.click('[data-fla="st:flown"]'); check('乗ったに絞る', await pg.locator('#bookLiv .flahd').count() == 2, await pg.locator('#bookLiv .flahd').count())
        await pg.click('.flaone[data-acopen="JA-988A"]'); await pg.wait_for_timeout(300); check('押すと機体専用の画面（機種と会社つき）', await pg.evaluate("$('dAircraft').open && [AC.reg, AC.type, AC.air].join()") == 'JA-988A,B78X,NH')
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); goTab('home'); const x = document.createElement('button'); x.dataset.spbBook = ''; $('dSpecial').append(x); $('dSpecial').showModal(); x.click()"); await pg.wait_for_timeout(400)
        check('特別塗装機の画面の「図鑑」から、特別塗装に絞って開く', await pg.evaluate("!$('dSpecial').open && currentView() === 'book' && !$('bookLiv').hidden && FLA.mode === 'special'") and await pg.locator('.lvcard').count() == len(sp))
        await pg.click('#bookHead [data-zkseg="ach"]'); a = await pg.evaluate("$('bookHead').hidden && !$('bookAch').hidden"); await pg.click('#bookAch [data-zkseg="back"]')
        check('実績を開いて、来た側（機体）へ戻る・索引は空港の側だけ', a and await pg.evaluate(SEEN) == 'true,false,false,true,liv', await pg.evaluate(SEEN))
        await pg.evaluate("document.querySelector('[data-zkside=main]').click()"); await pg.evaluate("document.querySelector('[data-zkside=liv]').click()"); await pg.reload(); await pg.wait_for_function('typeof render === "function"'); await pg.wait_for_timeout(500)
        await pg.evaluate("goTab('book')"); s1 = await pg.evaluate(SEEN + " + $('bookLiv').childElementCount"); await pg.evaluate("goTab('home'); $('recentBook').click()"); s2 = await pg.evaluate(SEEN)
        check('開き直しても選んだ側（機体）・ホームの「最近の印」からは空港', s1.startswith('true,false,false,true,liv') and int(s1.rsplit('liv', 1)[1]) > 3 and s2 == 'false,true,false,false,main', [s1, s2])
        r = []
        for v in ('region', 'map', 'chron'): r.append(await pg.evaluate("v => { VIEW.book = v; DIRTY.book = true; renderVisible(); return ['extra', 'air'].every(k => document.querySelector('#zkBody [data-zkseg=' + k + ']')); }", v))
        check('空港の側：どの見方でも、下に基地と滑空場などの図鑑', all(r), r)
        check('画面のエラーがない', not errs, errs); await c.close()
        c, pg, errs = await page(b, port, fail=True); await pg.click(SIDE); await pg.wait_for_timeout(900)
        check('「見た」を読めないとき', '「見た」の記録を読めませんでした' in await pg.inner_text('#bookLiv') and await pg.evaluate('__calls.length') == 1 and not errs, await pg.evaluate('__calls')); await c.close()
        for w, night in ((390, False), (375, True), (375, False)):
            c, pg, errs = await page(b, port, w)
            if night: await pg.evaluate("document.documentElement.dataset.palette = 'board'; document.documentElement.dataset.night = 'on'")
            await pg.click(SIDE); await pg.wait_for_timeout(400); 
            for k in ('JAL|A359', 'ANA|B78X', 'ほかの会社の特別塗装機|FDA'): await pg.click(f'[data-fla-open="{k}"]')
            bad = await pg.evaluate(WIDE); check(f'横にはみ出さない {w}{"・夜" if night else ""}', not bad and not errs, bad or '')
            if night: await pg.evaluate('scrollTo(0,0)'); await pg.screenshot(path=os.path.join(SHOT, 'book-night.png'))
            await c.close()
        await b.close()
    print('fails', fails); sys.exit(1 if fails else 0)
asyncio.run(main())
