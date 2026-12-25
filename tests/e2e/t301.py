import os, sys, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 乗った機体のその後：1機のくわしい画面（12/26）
#   1 数え方（afAct）：降りる前の便・乗った便・欠航を数えない／同じ便の2行（6J74 と 6J074）は1便／国際線は飛んだ時間に入れない／記録のない日・抜け
#   2 画面：1週間より前に乗った便は期間を選べる・よく飛ぶ路線・新しい5便・戻る。鍵の付いた便からは開けない。はみ出さない
#   3 読めないとき・記録がないとき（「飛んでいない」と書かない）
#   偽のサーバーを使う（数字は作り物）。本物の Supabase には接続しない
from playwright.async_api import async_playwright
SHOTS = os.environ.get('SORAMEMO_SHOTS'); fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:600]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
SRC = open(os.path.join(WEB, 'index.html'), encoding='utf-8').read()
open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
open(os.path.join(WORK, 'after.html'), 'w', encoding='utf-8').write(SRC.replace('PLUS_WEB=!1', 'PLUS_WEB=!0'))
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');"
# 時計は 2026-12-24 21:00 JST
SETUP = """() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); const id = i => IATA[i].id, T = s => Date.parse(s + ':00+09:00'), iso = (s, m = 0) => new Date(T(s) + m * 6e4).toISOString();
  const F = (i, a, b, d, no) => ({ id:i, from:id(a), to:id(b), dep:T(d), arr:T(d) + 6e6, km:km(BY[id(a)], BY[id(b)]), airline:no.slice(0, 2), no, fare:null, seat:null, price:null });
  S = blank(); S.checkins = [{ a:id('HND'), t:T('2026-12-20T08:00'), acc:20, term:null }];
  S.flights = [F('a1','HND','CTS','2026-11-01T08:00','JL501'), F('a2','HND','KOJ','2026-12-10T08:00','6J71'), F('a4','OKA','HND','2026-12-20T12:00','NH462')];
  FACTS = new Map([['JL501|2026-11-01|HND',{reg:'JA01TT',type:'B738'}],['6J71|2026-12-10|HND',{reg:'JA02TT',type:'B738'}],['NH462|2026-12-20|OKA',{reg:'JA03TT',type:'B789'}]]); FACTS_KEY = 'seeded'; window.loadFacts = async () => {};
  const leg = (day, hm, no, dep, arr, x = {}) => ({ day, kind:'odpt', flight:no, callsign:null, dep, arr, std:iso(day + 'T' + hm), sta:iso(day + 'T' + hm, 90), atd:iso(day + 'T' + hm, 5), ata:iso(day + 'T' + hm, 95), atd_src:'odpt', ata_src:'odpt', dep_delay:5, arr_delay:5, cancelled:false, diverted_to:null, type:'B738', est:false, ...x });
  const adsb = (day, hm, no, dep, arr, x = {}) => leg(day, hm, no, dep, arr, { kind:'no_odpt', std:null, sta:null, atd_src:'adsb', ata_src:'adsb', dep_delay:null, arr_delay:null, est:true, ...x });
  const L = { JA01TT:[], JA02TT:[], JA03TT:[] };
  for(let i = 1; i <= 30; i++){ const d = addDay('2026-12-24', -i); if(i === 3 || i === 12) continue; L.JA01TT.push(leg(d, '07:00', 'JL101', 'HND', 'ITM'), leg(d, '10:00', 'JL104', 'ITM', 'HND'), leg(d, '14:00', 'JL515', 'HND', 'CTS'), leg(d, '18:00', 'JL526', 'CTS', 'HND')); }
  // 2行で返る会社・空港の分からない便・欠航・乗る前と乗った便
  L.JA02TT.push(adsb('2026-12-10', '06:00', '6J70', 'KOJ', 'HND'), adsb('2026-12-10', '08:00', '6J71', 'HND', 'KOJ'));
  for(const d of ['2026-12-10', '2026-12-20', '2026-12-23']) L.JA02TT.push(leg(d, '11:00', '6J074', 'KOJ', 'HND', { atd_src:'adsb', ata_src:'adsb' }), adsb(d, '11:04', '6J74', null, 'HND'));
  L.JA02TT.push(adsb('2026-12-23', '15:00', '6J35', 'NGS', null), leg('2026-12-23', '18:00', '6J037', 'HND', 'NGS', { cancelled:true }));
  // 国際線：降りる前の便・海外へ向かった便（記録の終わりは日本の外へ出た時刻）・帰りは出発の空港が分からない
  L.JA03TT.push(leg('2026-12-20', '07:00', 'NH463', 'HND', 'OKA'), leg('2026-12-20', '12:00', 'NH462', 'OKA', 'HND'), leg('2026-12-20', '18:00', 'NH471', 'HND', 'OKA'), leg('2026-12-21', '08:00', 'NH460', 'OKA', 'HND'), adsb('2026-12-23', '05:00', 'NH208', null, 'HND', { kind:'nomatch' }), leg('2026-12-24', '20:00', 'NH207', 'HND', 'MXP', { ata:iso('2026-12-24T20:40'), ata_src:'adsb' }));
  window.__legs = L; window.__rw = []; window.rpcPost = async (n, a) => { if(n !== 'reg_week') return null; window.__rw.push(a.p_reg + a.p_days); if(window.__rwErr) return null; const from = addDay('2026-12-24', 1 - a.p_days); return { reg:a.p_reg, from, to:'2026-12-24', odpt:true, summary:{}, legs:(window.__legs[a.p_reg] || []).filter(l => l.day >= from) }; };
  const Z = (cs, a, b, s) => ({ callsign:cs, dep:a, arr:b, first:iso(s), last:iso(s, 90) }), since = { JL501:'2026-11-01T09:40', '6J71':'2026-12-10T09:35', NH462:'2026-12-20T14:20' };
  const rpc0 = sb.rpc; sb.rpc = async (n, a) => { if(n !== 'plane_after') return rpc0(n, a); const free = 'NH462|2026-12-20|OKA', ks = a.p.map(x => x.f + '|' + x.d + '|' + x.a).filter(k => FACTS.has(k) && (window.__plus || k === free));
    return { data:{ plus:!!window.__plus, free:{ f:'NH462', d:'2026-12-20', a:'OKA' }, items:ks.map(k => { const [f, d, a] = k.split('|'), x = FACTS.get(k); return { f, d, a, reg:x.reg, type:x.type, since:iso(since[f]), legs:f === 'JL501' ? 1234 : 4, days:3, aps:3, top:['HND', 2], next:Z('ANA471', 'HND', 'OKA', '2026-12-20T18:00'), last:{ ...Z('ANA207', 'HND', 'MXP', '2026-12-24T20:00'), last:iso('2026-12-24T20:40') } }; }) }, error:null }; };
  VIEW.log = 'year'; goTab('log'); render(); renderLog(); }"""
WIDE = "(() => { const W = innerWidth, r0 = $('dAfter'); return document.documentElement.scrollWidth <= W && r0.scrollWidth <= r0.clientWidth && ![...r0.querySelectorAll('.fbcard *,.fbtile *,.fbh *,.rwmap *,.afseg *')].some(e => { if(e.closest('svg')) return false; const r = e.getBoundingClientRect(), k = e.closest('.fbtile,.fbcard,.rwmap'), q = k && k.getBoundingClientRect(); return r.width && (r.right > W + 1 || r.left < -1 || q && r.right > q.right + 1); }); })()"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); allerr = []
        async def page(w=390, plus=False, night=False):
            c = await b.new_context(viewport={'width': w, 'height': 844}, device_scale_factor=2 if SHOTS else 1, timezone_id='Asia/Tokyo', bypass_csp=True); await c.add_init_script(LS + f"window.__plus = {str(plus).lower()};")
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}))
            pg = await c.new_page(); pg.on('pageerror', lambda e: allerr.append(str(e))); await pg.clock.install(time='2026-12-24T12:00:00Z')
            await pg.goto('file://' + os.path.join(WORK, 'after.html')); await pg.wait_for_function('typeof afAct === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(500)
            await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(700); await pg.evaluate('loadPlus()'); await pg.evaluate(SETUP); await pg.wait_for_timeout(300)
            if night: await pg.evaluate("document.documentElement.dataset.night = 'on'; document.documentElement.dataset.palette = 'board'")
            return c, pg
        async def shot(pg, n):
            if not SHOTS: return
            os.makedirs(SHOTS, exist_ok=True); h = await pg.evaluate("$('dAfter').scrollHeight"); v = pg.viewport_size
            await pg.set_viewport_size({'width':v['width'], 'height':min(h + 20, 4000)}); await pg.wait_for_timeout(200); await pg.screenshot(path=os.path.join(SHOTS, n + '.png')); await pg.set_viewport_size(v)
        view = lambda pg, no: pg.evaluate("no => fbOpenView(fbEntries().find(x => x.f && x.f.no === no).key)", no)
        # 1 数え方
        c, pg = await page(plus=True)
        A = "async (a) => { await afLoad([a[0]]); const x = AF.by.get(a[0]), d = await afWeek(x.reg, a[1]), r = afAct(x, d, a[1]); return { n:r.legs.map(l => afNo(l)), min:r.min, minN:r.minN, none:r.none, gap:r.gap, noAp:r.noAp, rt:r.routes, aps:r.aps, lo:r.lo }; }"
        r = await pg.evaluate(A, ['6J71|2026-12-10|HND', 31])
        check('1 2行で返る便は1便・乗る前と乗った便と欠航は数えない', r['n'] == ['6J74', '6J74', '6J74', '6J35'], r)
        check('1 まとめても空港は残る・分からない便は路線に入れない', r['rt'] == [['HND|KOJ', 3]] and r['noAp'] == 1, r); check('1 飛んだ時間は空港の分かる国内の便だけ', r['minN'] == 3 and r['min'] == 270, r)
        check('1 記録のない日（乗った日と今日は数えない）・抜け', r['none'] == 11 and r['gap'] == 3 and r['lo'] == '2026-12-10', r)
        r = await pg.evaluate(A, ['NH462|2026-12-20|OKA', 7])
        check('1 国際線：飛んだ時間に入れない', r['n'] == ['NH471', 'NH460', 'NH208', 'NH207'] and r['minN'] == 2 and r['min'] == 180 and r['aps'] == 3, r)
        await c.close()
        # 2 画面
        for w, night in ((390, False), (320, False), (390, True)):
            tag = f'2 {w}{"夜" if night else ""}：'; sfx = f'{w}{"n" if night else ""}'; c, pg = await page(w=w, night=night)
            await view(pg, 'NH462'); await pg.wait_for_timeout(300); await pg.click('#fvAfter [data-af-one]'); await pg.wait_for_timeout(300); t = await pg.inner_text('#dAfter')
            check(tag + '新しい1便は無料で開ける・海外へ向かった便', 'JA03TT' in t and 'ミラノへ向かいました' in t and '日本の外は見えない' in t and 'あなたが降りてからの活動' in t and 'そらメモ＋' not in t, t)
            check(tag + '1週間以内の便には期間の切り替えを出さない・7日ぶんだけ読む', await pg.locator('#dAfter .afseg').count() == 0 and await pg.evaluate('__rw.join()') == 'JA03TT7'); check(tag + 'はみ出さない', await pg.evaluate(WIDE)); await shot(pg, f'one-new-{sfx}')
            await pg.click('#dAfter [data-af-back]'); await pg.wait_for_timeout(200); check(tag + '戻ると、1便のくわしい所', await pg.evaluate("!$('dAfter').open && $('dFbView').open && AF.one === null"))
            await pg.click('#fvAfter [data-af-open]'); await pg.wait_for_timeout(300); check(tag + '鍵の付いた便には、くわしく見るがない', await pg.locator('#dAfter [data-af-one]').count() == 1)
            await pg.evaluate("afOneOpen('JL501|2026-11-01|HND')"); check(tag + '鍵の付いた便は、呼んでも開かない', await pg.evaluate('AF.one === null')); await c.close()
            c, pg = await page(w=w, plus=True, night=night); await pg.evaluate('afOpen()'); await pg.wait_for_timeout(400); await pg.click('[data-af-one^="JL501"]'); await pg.wait_for_timeout(300); t = await pg.inner_text('#dAfter')
            check(tag + '前に乗った便：合計と7日', '1,234' in t and 'この7日' in t and 'この31日' in t and '羽田に着きました' in t and '記録のない日が1日' in t, t); check(tag + 'はみ出さない（7日）', await pg.evaluate(WIDE))
            rt = await pg.evaluate("[...document.querySelectorAll('#dAfter .afrt li')].map(x => x.innerText.replace(/\\s+/g, ' ').trim())"); check(tag + 'よく飛ぶ路線（往復を1つに・7日）', rt == ['羽田 ↔ 新千歳 10便', '羽田 ↔ 伊丹 10便'], rt)
            check(tag + '新しい5便は新しい順', (await pg.inner_text('#dAfter .afnew li')).startswith('JL526') and await pg.locator('#dAfter .afnew li').count() == 5)
            await pg.click('[data-af-days="31"]'); await pg.wait_for_timeout(300); t = await pg.inner_text('#dAfter'); check(tag + '31日に切り替わる', '112' in t and '56便' in t.replace('\n', '').replace(' ', '') and '記録のない日が2日' in t, t); check(tag + 'はみ出さない（31日）', await pg.evaluate(WIDE)); await shot(pg, f'one-old-{sfx}')
            await pg.click('#dAfter [data-af-back]'); await pg.wait_for_timeout(200); check(tag + '戻ると一覧', await pg.evaluate("$('dAfter').open && AF.one === null") and '乗った機体のその後' in await pg.inner_text('#dAfter'))
            await pg.click('[data-af-one^="6J71"]'); await pg.wait_for_timeout(200); await pg.keyboard.press('Escape'); await pg.wait_for_timeout(200); check(tag + 'Esc でも一覧に戻る', await pg.evaluate("$('dAfter').open && AF.one === null")); await c.close()
        # 3 読めない・記録がない
        c, pg = await page(plus=True); await pg.evaluate('window.__rwErr = true; afOpen()'); await pg.wait_for_timeout(400); await pg.click('[data-af-one^="NH462"]'); await pg.wait_for_timeout(300); t = await pg.inner_text('#dAfter'); check('3 読めないとき：最後の記録だけ出す', '読み込めませんでした' in t and 'ミラノへ' in t, t); await c.close()
        c, pg = await page(plus=True); await pg.evaluate('window.__legs = {}; afOpen()'); await pg.wait_for_timeout(400); await pg.click('[data-af-one^="JL501"]'); await pg.wait_for_timeout(300); t = await pg.inner_text('#dAfter'); check('3 記録がないとき：飛んでいないと書かない', '記録がありません' in t and '見えなかっただけかは分かりません' in t and '飛んでいません' not in t, t); await c.close()
        await b.close(); check('JS のエラーがない', not allerr, allerr[:3])
    print('失敗', fails)
asyncio.run(main())
sys.exit(1 if fails else 0)
