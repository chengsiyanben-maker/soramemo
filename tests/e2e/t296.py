import os, sys, json, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# そらメモ＋の新しい2つ（12/24）：過去の年と比べる・乗った機体のその後（いちばん新しい1便は無料）
#   1 スイッチ PLUS_NEW が false だと何も出さず、サーバーにも聞かない
#   2 ON・未加入：新しい1便は見える・前の便は鍵・押すとそらメモ＋の欄。比べる画面も鍵
#   3 ON・加入：全部の便・比べる表・年の切り替え・月を押す・順位。今年は同じ月日までで比べる
#   4 ON・iPhone のアプリ：未加入の人には、案内も鍵も出さない（買えないため）
#   5 機体の図鑑：特別塗装機は無料、通常塗装はそらメモ＋（集めた数は見せる）。OFF・加入・買えないアプリでは今までどおり全部
#   偽のサーバーを使う。本物の Supabase には接続しない
from playwright.async_api import async_playwright
SHOTS = os.environ.get('SORAMEMO_SHOTS'); fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:400]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
SRC = open(os.path.join(WEB, 'index.html'), encoding='utf-8').read(); ON = 'PLUS_NEW=!0'
open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
open(os.path.join(WORK, 'plus_off.html'), 'w', encoding='utf-8').write(SRC.replace(ON, 'PLUS_NEW=!1'))
# 配る形はアプリだけで売る（PLUS_WEB・ウェブでは案内も鍵も出さない）。plus_on はウェブでも売る形、plus_noiap はアプリで売らない形
open(os.path.join(WORK, 'plus_on.html'), 'w', encoding='utf-8').write(SRC.replace('PLUS_WEB=!1', 'PLUS_WEB=!0')); open(os.path.join(WORK, 'plus_web.html'), 'w', encoding='utf-8').write(SRC); open(os.path.join(WORK, 'plus_noiap.html'), 'w', encoding='utf-8').write(SRC.replace('IAP_ON=!0', 'IAP_ON=!1'))
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');"
CAP = "window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: () => ({}), Plugins: {} };"
# 時計は 2026-12-24 21:00 JST。2025年の便は 12/24 までに2便・12/30 に1便（比べるときに数えない）
SETUP = """() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); const id = i => IATA[i].id, T = s => Date.parse(s + ':00+09:00');
  const F = (i, a, b, d, no) => ({ id:i, from:id(a), to:id(b), dep:T(d), arr:T(d) + 6e6, km:km(BY[id(a)], BY[id(b)]), airline:no.slice(0, 2), no, fare:null, seat:null, price:null });
  S = blank(); S.checkins = [{ a:id('HND'), t:T('2026-12-20T08:00'), acc:20, term:null }];
  S.flights = [F('p1','HND','CTS','2025-05-03T08:00','JL503'), F('p2','CTS','HND','2025-11-03T18:00','NH70'), F('p3','HND','FUK','2025-12-30T08:00','JL305'), F('o1','HND','ITM','2024-03-03T08:00','JL111'),
    F('a1','HND','CTS','2026-11-01T08:00','JL501'), F('a2','CTS','HND','2026-11-02T18:00','JL530'), F('a3','HND','OKA','2026-12-19T08:00','JL907'), F('a4','OKA','HND','2026-12-20T12:00','NH462')];
  FACTS = new Map([['JL501|2026-11-01|HND',{reg:'JA14XJ',type:'A359'}],['JL530|2026-11-02|CTS',{reg:'JA15XJ',type:'A359'}],['JL907|2026-12-19|HND',{reg:'JA14XJ',type:'A359'}],['NH462|2026-12-20|OKA',{reg:'JA873A',type:'B789'}]]); FACTS_KEY = 'seeded'; window.loadFacts = async () => {};
  const L = (c, a, b, t) => ({ callsign:c, dep:a, arr:b, first:new Date(T(t)).toISOString(), last:new Date(T(t) + 5e6).toISOString() }), I = (k, legs) => { const [f, d, a] = k.split('|'), x = FACTS.get(k); return { f, d, a, reg:x.reg, type:x.type, legs, days:legs ? 4 : 0, aps:legs ? 7 : 0, top:legs ? ['HND', 9] : null, next:legs ? L('ANA471','HND','OKA','2026-12-20T16:00') : null, last:legs ? L('ANA999','HND','CTS','2026-12-24T19:40') : null }; };
  window.__af = []; const rpc0 = sb.rpc; sb.rpc = async (n, a) => { if(n !== 'plane_after') return rpc0(n, a); window.__af.push(a.p.length); if(window.__afErr) return { data:null, error:{ message:'x' } };
    const free = 'NH462|2026-12-20|OKA', ks = a.p.map(x => x.f + '|' + x.d + '|' + x.a).filter(k => FACTS.has(k) && (window.__plus || k === free)); return { data:{ plus:!!window.__plus, free:{ f:'NH462', d:'2026-12-20', a:'OKA' }, items:ks.map((k, i) => I(k, k.startsWith('JL530') ? 0 : 18)) }, error:null }; };
  FB_Y = 2026; VIEW.log = 'year'; goTab('log'); render(); renderLog(); }"""
WIDE = "(() => { const W = innerWidth, root = [...document.querySelectorAll('dialog[open]')].pop() || document.querySelector('#v-log'); return document.documentElement.scrollWidth <= W && ![...root.querySelectorAll('.fbcard *,.fbtile *,.fbh *')].some(e => { if(e.closest('svg,.cmpys')) return false; const r = e.getBoundingClientRect(); const k = e.closest('.fbcard'), q = k && k.getBoundingClientRect(); return r.width && (r.right > W + 1 || r.left < -1 || q && r.right > q.right + 1); }); })()"
async def main():
    n = [SRC.count(x) for x in (ON, 'PLUS_WEB=!1', 'IAP_ON=!0')]; check('組み立てた形のスイッチ：そらメモ＋は ON・ウェブでは売らない・アプリ内課金は ON', n == [1, 1, 1], n)
    async with async_playwright() as p:
        b = await p.chromium.launch(); allerr = []
        async def page(html, init='', w=390, plus=False, night=False):
            c = await b.new_context(viewport={'width': w, 'height': 844}, device_scale_factor=2 if SHOTS else 1, timezone_id='Asia/Tokyo', bypass_csp=True); await c.add_init_script(LS + init + (f"window.__plus = {str(plus).lower()};"))
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}))
            pg = await c.new_page(); pg.on('pageerror', lambda e: allerr.append(str(e))); await pg.clock.install(time='2026-12-24T12:00:00Z')
            await pg.goto('file://' + os.path.join(WORK, html)); await pg.wait_for_function('typeof renderCmp === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(500)
            await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(700); await pg.evaluate('loadPlus()'); await pg.evaluate(SETUP); await pg.wait_for_timeout(300)
            if night: await pg.evaluate("document.documentElement.dataset.night = 'on'; document.documentElement.dataset.palette = 'board'")
            return c, pg
        async def shot(pg, n, sel=None):
            if not SHOTS: return
            os.makedirs(SHOTS, exist_ok=True)
            if sel: await pg.evaluate("s => document.querySelector(s).scrollIntoView({block:'start'})", sel); await pg.wait_for_timeout(150)
            await pg.screenshot(path=os.path.join(SHOTS, n + '.png'))
        view = lambda pg, no: pg.evaluate("no => fbOpenView(fbEntries().find(x => x.f && x.f.no === no).key)", no)
        # 1 OFF
        for plus in (False, True):
            c, pg = await page('plus_off.html', plus=plus); await view(pg, 'NH462'); await pg.wait_for_timeout(300)
            r = await pg.evaluate("({ cmp:$('yrCmp').innerHTML, af:$('fvAfter').innerHTML, n:__af.length, sec:$('mpPlus').closest('section').hidden, li:[...document.querySelectorAll('.plusnew')].every(x => x.hidden) })")
            check(f'1 OFF（{"加入" if plus else "未加入"}）：何も出さず、サーバーにも聞かない', r == {'cmp':'', 'af':'', 'n':0, 'sec':True, 'li':True}, r); await c.close()
        # 2 ON・未加入
        for w in (390, 320):
            c, pg = await page('plus_on.html', w=w); t = await pg.inner_text('#yrCmp')
            check(f'2 {w}：比べる画面は鍵だけ（数は出さない）', 'そらメモ＋を見る' in t and '2025年' not in t, t); check(f'2 {w}：はみ出さない', await pg.evaluate(WIDE)); await shot(pg, f'free-year-{w}', '#yrCmp')
            await view(pg, 'NH462'); await pg.wait_for_timeout(300); t = await pg.inner_text('#fvAfter')
            check(f'2 {w}：いちばん新しい1便は見える', '18' in t and 'NH999' in t and 'NH471' in t and '羽田（9回）' in t and '鍵' not in t and '見られます' not in t, t); check(f'2 {w}：1便のくわしい所の札がはみ出さない', await pg.evaluate(WIDE.replace("[...document.querySelectorAll('dialog[open]')].pop() || document.querySelector('#v-log')", "document.querySelector('#fvAfter')"))); await shot(pg, f'free-new-{w}', '#fvAfter')
            await view(pg, 'JL907'); await pg.wait_for_timeout(300); t = await pg.inner_text('#fvAfter'); check(f'2 {w}：前の便は鍵', 'いちばん新しい1便' in t and '飛んだ便' not in t, t); await shot(pg, f'free-old-{w}', '#fvAfter')
            await pg.click('#fvAfter [data-af-open]'); await pg.wait_for_timeout(400); t = await pg.inner_text('#dAfter')
            check(f'2 {w}：一覧は新しい順・見えるのは1便・案内は1枚', t.index('JA873A') < t.index('JA15XJ') and t.count('飛んだ便') == 1 and t.count('で見られます') == 4 and await pg.locator('#dAfter .pllock').count() == 1, t); check(f'2 {w}：一覧がはみ出さない', await pg.evaluate(WIDE)); await shot(pg, f'free-list-{w}')
            await pg.click('#dAfter [data-plus-join]'); await pg.wait_for_timeout(400)
            r = await pg.evaluate("({ set:$('dSettings').open, vis:$('mpPlus').closest('section').offsetHeight > 0, other:$('dAfter').open || $('dFbView').open, li:[...document.querySelectorAll('.plusnew')].every(x => !x.hidden) })"); check(f'2 {w}：押すとそらメモ＋の欄が見える', r == {'set':True, 'vis':True, 'other':False, 'li':True}, r); await c.close()
        # 3 ON・加入
        for w, night in ((390, False), (320, False), (390, True)):
            tag = f'3 {w}{"夜" if night else ""}：'; c, pg = await page('plus_on.html', w=w, plus=True, night=night)
            rows = await pg.evaluate("[...document.querySelectorAll('#yrCmp .cmpt')[0].querySelectorAll('tbody tr')].map(r => [...r.children].map(x => x.innerText.replace(/\\s/g, '')))")
            check(tag + '便は 4 対 2（去年の 12/30 は入れない）', rows[0] == ['便', '4便', '2便', '+\u20602'], rows); t = await pg.inner_text('#yrCmp')
            check(tag + '同じ月日までの断り書き', '12月24日までの便' in t); check(tag + 'はじめての空港は那覇の1つ', [r for r in rows if r[0] == 'はじめての空港'][0][1] == '1', rows)
            check(tag + '機種・これまでの年', 'エアバスA350-900' in t and '2024年' in t and 'NaN' not in t and 'undefined' not in t, t)
            check(tag + 'これまでの年は1年ぶん全部（2025年は3便）', await pg.evaluate("[...document.querySelectorAll('#yrCmp .cmpt')].pop().querySelectorAll('tbody tr')[1].children[1].innerText") == '3')
            check(tag + 'はみ出さない', await pg.evaluate(WIDE)); await shot(pg, f'plus-cmp-{w}{"n" if night else ""}', '#yrCmp')
            await pg.click('[data-cmpm="4"]'); check(tag + '月を押すと数が出る', '5月：2026年 0便・2025年 1便' in await pg.inner_text('#yrCmp .cmpc')); await shot(pg, f'plus-bars-{w}{"n" if night else ""}', '#yrCmp .cmpc')
            await pg.click('[data-cmpy="2024"]'); check(tag + '比べる年を変えられる', '2024年' in await pg.inner_text('#yrCmp thead') )
            await pg.evaluate("fbGoYear(2025)"); await pg.wait_for_timeout(200); t = await pg.inner_text('#yrCmp'); check(tag + '前の年を開いても、終わった年どうしは1年ぶんで比べる', '2025年' in t and '2024年' in t and '日までの便' not in t and '便\t3便' in t, t)
            await pg.evaluate("fbGoYear(2024)"); await pg.wait_for_timeout(200); check(tag + 'いちばん古い年も壊れない', 'NaN' not in await pg.inner_text('#yrCmp'))
            await pg.click('#yrCmp [data-af-open]'); await pg.wait_for_timeout(400); t = await pg.inner_text('#dAfter')
            check(tag + '一覧は4便とも見える・鍵なし', t.count('飛んだ便') == 3 and '記録は、まだありません' in t and 'そらメモ＋' not in t, t); check(tag + '一覧がはみ出さない', await pg.evaluate(WIDE)); await shot(pg, f'plus-list-{w}{"n" if night else ""}'); await c.close()
        # 比べる年がない人
        c, pg = await page('plus_on.html', plus=True); await pg.evaluate("S.flights = S.flights.filter(f => f.id[0] === 'a'); CMP_Y = null; renderLog()"); t = await pg.inner_text('#yrCmp'); check('3 1年ぶんだけの人', '比べる年の便がまだありません' in t and 'よく使った空港' in t, t)
        await pg.evaluate("S.flights = []; renderLog()"); check('3 便がない人には比べる画面を出さない', '過去の年と比べる' not in await pg.inner_text('#yrCmp')); await c.close()
        # 読めないとき・そのあと
        c, pg = await page('plus_on.html'); await pg.evaluate("window.__afErr = true"); await view(pg, 'NH462'); await pg.wait_for_timeout(300); check('3 読めないとき', '読み込めませんでした' in await pg.inner_text('#fvAfter'))
        await pg.evaluate("window.__afErr = false"); await view(pg, 'NH462'); await pg.wait_for_timeout(300); check('3 開き直すと読める', 'NH999' in await pg.inner_text('#fvAfter')); await c.close()
        # 4 配る形のウェブ：売らないので、未加入の人には今までどおり何も出さない
        c, pg = await page('plus_web.html'); await view(pg, 'JL907'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cmp:$('yrCmp').innerHTML, af:$('fvAfter').innerHTML, n:__af.length, sec:$('mpPlus').closest('section').hidden, idx:mpIdxHTML().includes('そらメモ＋') })"); check('4 ウェブ（配る形）・未加入：何も出さない', r == {'cmp':'', 'af':'', 'n':0, 'sec':True, 'idx':False}, r); await c.close()
        # 4 アプリ
        c, pg = await page('plus_noiap.html', CAP); await view(pg, 'JL907'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cmp:$('yrCmp').innerHTML, af:$('fvAfter').innerHTML, n:__af.length, sec:$('mpPlus').closest('section').hidden })"); check('4 アプリ・未加入：案内も鍵も出さない', r == {'cmp':'', 'af':'', 'n':0, 'sec':True}, r); await c.close()
        c, pg = await page('plus_noiap.html', CAP, plus=True); await view(pg, 'JL907'); await pg.wait_for_timeout(300); check('4 アプリ・加入中の人は使える', 'JA' in await pg.inner_text('#fvReg') and '飛んだ便' in await pg.inner_text('#fvAfter') and '比べる' in await pg.inner_text('#yrCmp')); await c.close()
        # 5 機体の図鑑
        BOOK = "() => { goTab('book', 'main'); document.querySelector('#bookHead [data-zkside=liv]').click(); }"
        KIND = "[...document.querySelectorAll('#bookLiv .flakind')].map(x => x.dataset.fla + '/' + x.getAttribute('aria-pressed') + '/' + !!x.querySelector('.plustag')).join()"
        ALL = 'mode:all/true/false,mode:normal/false/false,mode:special/false/false'
        for name, html, init, plus in (('OFF', 'plus_off.html', '', False), ('加入', 'plus_on.html', '', True), ('買えないアプリ', 'plus_noiap.html', CAP, False), ('ウェブ（配る形）', 'plus_web.html', '', False)):
            c, pg = await page(html, init, plus=plus); await pg.evaluate(BOOK); await pg.wait_for_timeout(300); k = await pg.evaluate(KIND); await pg.click('[data-fla="mode:normal"]')
            check(f'5 図鑑・{name}：今までどおり通常塗装も見える', k == ALL and await pg.locator('#bookLiv .pllock').count() == 0 and await pg.locator('#bookLiv .flahd').count() > 5, k); await c.close()
        for w, night in ((390, False), (320, False), (390, True)):
            tag = f'5 図鑑・未加入 {w}{"夜" if night else ""}：'; c, pg = await page('plus_on.html', w=w, night=night); await pg.evaluate(BOOK); await pg.wait_for_timeout(300)
            k = await pg.evaluate(KIND); sp = await pg.evaluate("flaBook().filter(x => x.sp).length")
            check(tag + 'はじめは特別塗装・全部は出さない', k == 'mode:special/true/false,mode:normal/false/true', k); check(tag + '特別塗装機は全部見える', await pg.locator('#bookLiv .lvcard').count() == sp and sp > 100 and await pg.locator('#bookLiv .flaone').count() == 0, sp); await shot(pg, f'book-sp-{w}{"n" if night else ""}')
            await pg.click('[data-fla="mode:normal"]'); await pg.wait_for_timeout(200); t = await pg.inner_text('#bookLiv')
            r = [await pg.locator('#bookLiv ' + q).count() for q in ('.pllock', '.flaone', '.lvcard', '.flahd', '[data-fla^="st:"]')]; n = await pg.evaluate("flaBook().filter(x => !x.sp && flaGot(x)).length")
            check(tag + '通常塗装は鍵・機体は出さない・集めた数は見せる', r == [1, 0, 0, 0, 0] and n > 0 and await pg.evaluate("document.querySelector('.k-normal b').firstChild.data") == str(n) and '一覧にない機体' not in t, [r, n])
            check(tag + 'はみ出さない', await pg.evaluate("document.documentElement.scrollWidth <= innerWidth && ![...document.querySelectorAll('.flakinds *,.pllock *')].some(e => { const k = e.closest('.flakind,.pllock').getBoundingClientRect(), r = e.getBoundingClientRect(); return r.right > k.right + 1 || r.bottom > k.bottom + 1; })")); await shot(pg, f'book-lock-{w}{"n" if night else ""}')
            await pg.click('#bookLiv [data-plus-join]'); await pg.wait_for_timeout(300); check(tag + '押すとそらメモ＋の欄', await pg.evaluate("$('dSettings').open && $('mpPlus').closest('section').offsetHeight > 0 && $('mpPlus').closest('section').innerText.includes('通常塗装の機体図鑑')")); await c.close()
        await b.close(); check('JS のエラーがない', not allerr, allerr[:3])
    print('失敗', fails)
asyncio.run(main())
sys.exit(1 if fails else 0)
