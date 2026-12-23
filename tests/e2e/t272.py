import os, sys, json, shutil, asyncio, threading, functools, http.server
from playwright.async_api import async_playwright
# JAL と ANA の全機体の図鑑（12/23 本人「すべての航空機を登録して、特別塗装じゃない飛行機のコンプとかみたい」）
#   1 入口：ほかの図鑑・実績 →「JAL・ANA の全機体」。数は通常塗装だけ
#   2 乗った（JA-988A の書き方も同じ機体に）・見た（100機ずつ聞く）・一覧にない機体は別に出す
#   3 特別塗装機も・グループ・絞り込み・機種を開く・コンプの札・押すと機体の1日
#   4 「見た」を読めないときは、そう書く（読み直しをくり返さない）　5 幅 390・375 で横にはみ出さない（昼と夜）
#   偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'fleet-book')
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
    return { data:['JA752A', 'JA755A', 'JA876A', 'JA819A'].filter(r => a.p_regs.includes(r)).map(reg => ({ reg, iata:'HND', at:new Date(Date.now() - 864e5).toISOString() })), error:null }; };
})()"""
OPEN = "goTab('book'); setBookSeg('others'); renderVisible()"
async def page(b, port, w=390, h=844, fail=False):
    c = await b.new_context(viewport={'width': w, 'height': h}, timezone_id='Asia/Tokyo', bypass_csp=True)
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
WIDE = "(() => { const W = document.documentElement.clientWidth; return [...document.querySelectorAll('#bookFleet *')].filter(e => !e.closest('.lvtabs') && e.getBoundingClientRect().right > W + 1).map(e => e.className + ':' + e.textContent.slice(0, 20)).slice(0, 5).concat(document.documentElement.scrollWidth > W ? ['page'] : []); })()"
async def main():
    port = serve(); check('一覧に同じ登録記号が2回ない', len(REGS) == len(set(REGS)) and len(REGS) > 400, len(REGS))
    async with async_playwright() as p:
        b = await p.chromium.launch(); c, pg, errs = await page(b, port)
        sp = await pg.evaluate("flaBook().filter(x => x.sp).map(x => x.reg)"); n = len(REGS) - len(sp)
        check('特別塗装・アライアンス塗装は通常塗装に数えない', all(r in sp for r in ['JA819A', 'JA56AN', 'JA344J', 'JA339J', 'JA899A', 'JA861J', 'JA13HC']) and not any(r in sp for r in ['JA873A', 'JA711A', 'JA51AN']), sorted(sp))
        ent = pg.locator('#bookOthers [data-zkseg="fleet"]')
        check('入口の行と数（乗った3機・見る前）', '3' in await ent.inner_text() and f'/ {n}' in await ent.inner_text(), (await ent.inner_text()).replace('\n', ' '))
        await ent.click(); await pg.wait_for_timeout(1200)
        t = await pg.inner_text('#bookFleet')
        check('通常塗装の数（乗った3＋見た3）', f'6 / {n}' in t and '乗った 3・見た 3' in t)
        check('100機ずつ、全機ぶん聞く', await pg.evaluate("__calls.length >= 5 && Math.max(...__calls) <= 100 && __calls.reduce((a, x) => a + x, 0)") == len(REGS) + len(DATA['raw']), await pg.evaluate('__calls'))
        check('コンプの札（777-300 は2機とも見た）', 'コンプ' in await pg.inner_text('[data-fla-open="ANA|B773"]') and await pg.locator('#bookFleet .flahd em').count() == 1)
        check('一覧にない機体（退役した JA732J）', '一覧にない機体' in t and 'JA732J' in t)
        for k in ('ANA|B78X', 'JAL|B738'): await pg.click(f'[data-fla-open="{k}"]')
        check('JA-988A の書き方でも JA988A に乗った', '乗った' in await pg.inner_text('.flaone[data-plane="JA-988A"]') and 'JA988A' in await pg.inner_text('.flaone[data-plane="JA-988A"]'))
        check('通常塗装だけのとき、特別塗装機のマスは出ない', await pg.locator('.flaone[data-plane="JA339J"]').count() == 0 and await pg.locator('.flaone[data-plane="JA301J"]').count() == 1)
        check('開いたあとも押した所に焦点が残る', await pg.evaluate("document.activeElement.dataset.flaOpen") == 'JAL|B738')
        await pg.screenshot(path=os.path.join(BASE, 't272_day.png'))
        await pg.click('[data-fla="mode:all"]'); t = await pg.inner_text('#bookFleet')
        check('特別塗装機も入れる', f'8 / {len(REGS)}' in t and '★' in await pg.inner_text('.flaone[data-plane="JA339J"]'), t[:90].replace('\n', ' '))
        await pg.click('[data-fla="g:ANA"]'); heads = await pg.eval_on_selector_all('#bookFleet .flaco h3', 'l => l.map(x => x.textContent)')
        check('ANA グループだけ', len(heads) == 3 and all('ANA' in h for h in heads), heads)
        await pg.click('[data-fla-open="ANAウイングス|DH8D"]'); check('位置の記録に出ない機体は「記録外」', '記録外' in await pg.inner_text('.flaone[data-plane="JA841A"]') and 'まだ' in await pg.inner_text('.flaone[data-plane="JA463A"]'))
        await pg.click('[data-fla="st:flown"]'); check('乗ったに絞る', await pg.locator('#bookFleet .flahd').count() == 2, await pg.locator('#bookFleet .flahd').count())
        await pg.click('.flaone[data-plane="JA-988A"]'); await pg.wait_for_timeout(300); check('押すと機体の1日', await pg.evaluate("$('dPlane').open || !!OPS_PL_REG"))
        check('画面のエラーがない', not errs, errs); await c.close()
        c, pg, errs = await page(b, port, fail=True); await pg.click('#bookOthers [data-zkseg="fleet"]'); await pg.wait_for_timeout(900)
        check('「見た」を読めないとき', '「見た」の記録を読めませんでした' in await pg.inner_text('#bookFleet') and await pg.evaluate('__calls.length') == 1 and not errs, await pg.evaluate('__calls')); await c.close()
        for w, night in ((390, False), (375, True), (375, False)):
            c, pg, errs = await page(b, port, w)
            if night: await pg.evaluate("document.documentElement.dataset.palette = 'board'; document.documentElement.dataset.night = 'on'")
            await pg.click('#bookOthers [data-zkseg="fleet"]'); await pg.wait_for_timeout(400); await pg.click('[data-fla="mode:all"]')
            for k in ('JAL|A359', 'ANA|B78X'): await pg.click(f'[data-fla-open="{k}"]')
            bad = await pg.evaluate(WIDE); check(f'横にはみ出さない {w}{"・夜" if night else ""}', not bad and not errs, bad or '')
            if night: await pg.evaluate('scrollTo(0,0)'); await pg.screenshot(path=os.path.join(BASE, 't272_night.png'))
            await c.close()
        await b.close()
    print('fails', fails); sys.exit(1 if fails else 0)
asyncio.run(main())
