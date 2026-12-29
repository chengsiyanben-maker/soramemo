import os, sys, asyncio, json
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# カレンダーから取り込む（12/26）。時計は 2026-12-26 12:00（日本）に固定
#   1 予定の文から便を読む：便名の書き方・区間・時差の表記（GMT-6）を便名と読まない・便でない予定は拾わない
#   2 一覧：これから／これまで・記録済み・1年より前・今の時刻表からの推定も選んでおき、しるしを付ける・取り込めない予定と理由・カレンダーの切り替え
#   3 取り込み：国内線は import_manual_flights、国際線は intl_flights、先の便は予定へ。予定の文をサーバーへ送らない。もう一度開くと全部「記録済み」
#   4 許可がない・見つからない・電波がない・ログインしていない・ウェブでは入口を出さない
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:700]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
JST = timezone(timedelta(hours=9)); NOW = datetime(2026, 12, 26, 12, 0, tzinfo=JST)
CFG = 'window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };'
APP = 'https://app.test/index.html'
INIT = """localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');"""
CAP = """window.__calReads = []; const cal = { read: async o => { __calReads.push(o); if(window.__calErr) throw Object.assign(new Error('x'), { code:window.__calErr }); return { calendars:[{ id:'c1', title:'個人' }, { id:'c2', title:'仕事' }, { id:'c3', title:'使わない' }], events:window.__calEv || [] }; } };
const any = new Proxy({}, { get: (_, k) => k === 'then' ? undefined : async () => ({}) });
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', isPluginAvailable: () => true, registerPlugin: n => n === 'SoraCalendar' ? cal : any, Plugins: {} };"""
ms = lambda s, tz=JST: int(datetime.fromisoformat(s).replace(tzinfo=tz).timestamp() * 1000)
def ev(title, start, end=None, cal='c1', loc='', notes='', tz=JST, end_tz=None):
    a = ms(start, tz); return dict(title=title, location=loc, notes=notes, start=a, end=ms(end, end_tz or tz) if end else a + 95 * 60_000, allDay=False, cal=cal)
def day(title, d, days=1, cal='c1', notes=''): return dict(title=title, location='', notes=notes, start=ms(d + 'T00:00'), end=ms(d + 'T00:00') + days * 86400_000, allDay=True, day=d, days=days, cal=cal)
E = lambda t, loc='', notes='': dict(title=t, location=loc, notes=notes, start=ms('2026-08-01T10:00'), end=ms('2026-08-01T12:00'), allDay=False, cal='c1')
# 題名・場所・メモ → [[便名, 出発の候補, 到着の候補, どちらか]]
PARSE = [
    (E('JL509 羽田→新千歳'), [['JL509', 'HND', 'CTS', '']]), (E('JAL 509便 東京(羽田)-札幌(新千歳)'), [['JL509', 'HND', 'CTS', '']]), (E('ANA061便　東京（羽田）～札幌（千歳）'), [['NH61', 'HND', 'CTS', '']]),
    (E('ＮＨ８４　ＣＴＳ→ＨＮＤ'), [['NH84', 'CTS', 'HND', '']]), (E('✈ HND-CTS • NH 061'), [['NH61', 'HND', 'CTS', '']]), (E('スカイマーク 717便 羽田発 新千歳行き'), [['BC717', 'HND', 'CTS', '']]),
    (E('Flight to Dallas (JL 12)', 'Tokyo HND'), [['JL12', 'HND', 'DFW', '']]), (E('ダラス行きのフライト（JL 12）', '羽田空港'), [['JL12', 'HND', 'DFW', '']]), (E('新千歳行き NH61', '羽田空港 第2ターミナル, 大田区羽田空港3-4-2, 東京都'), [['NH61', 'HND', 'CTS', '']]),
    (E('JL12 NRT-DFW GMT-6'), [['JL12', 'NRT', 'DFW', '']]), (E('NRT→DFW GMT-6'), []), (E('Flight DFW-MCO GMT-5', '', 'AA 2345 Terminal A'), [['AA2345', 'DFW', 'MCO', '']]), (E('会議 GMT+9 / UTC 9', 'Zoom'), []), (E('フライト NRT→DFW GMT6'), [[None, 'NRT', 'DFW', '']]),
    (E('台北（松山）→羽田 NH852'), [['NH852', 'TSA', 'HND', '']]), (E('NH591 羽田→松山'), [['NH591', 'HND', 'MYJ', '']]), (E('JL123 東京→大阪'), [['JL123', 'HND/NRT', 'ITM/KIX/UKB', '']]), (E('KE704 ソウル(仁川)→成田'), [['KE704', 'ICN', 'NRT', '']]),
    (E('羽田→那覇→羽田 JL915/JL920'), [['JL915', 'HND', 'OKA', ''], ['JL920', 'OKA', 'HND', '']]), (E('JL915 / JL920 フライト'), [['JL915', '', '', ''], ['JL920', '', '', '']]), (E('那覇 JL915'), [['JL915', '', '', 'OKA']]), (E('出張', '', 'JL509 羽田→新千歳'), []),
    (E('沖縄旅行のフライト', '', '予約番号 ABC123\nNH477便\n12:00 東京(羽田)発\n14:50 沖縄(那覇)着'), [['NH477', 'HND', 'OKA', '']]), (E('フライト', '', 'NH477便\n12:00 東京(羽田)発\n14:50 沖縄(那覇)着'), [['NH477', 'HND', 'OKA', '']]),
    (E('JL509 オンラインチェックイン'), []), (E('お父さんの迎え JL509 羽田'), []), (E('【キャンセル】JL509 羽田→新千歳'), []), (E('東京→大阪 新幹線 のぞみ'), []), (E('松山さんと打ち合わせ T2 15:00'), []), (E('AM 10:30 羽田集合'), []), (E('NH 10:30 羽田'), []), (E('会議室 A3 205 名古屋'), []),
    (E('長崎空港で待ち合わせ'), []), (E('セブンで買い物 JL'), []), (E('B737 見学 羽田空港'), []),
]
EV = [
    ev('JL509 羽田→新千歳', '2026-08-01T10:30', '2026-08-01T12:05'), ev('JAL 509便 東京(羽田)-札幌(新千歳)', '2026-08-01T10:30', '2026-08-01T12:05', 'c2'),   # 2つのカレンダーに同じ便
    ev('JL530 新千歳→羽田', '2026-12-20T21:00', '2026-12-20T22:35'),   # 記録済み
    ev('NH61 フライト', '2026-12-10T09:00', '2026-12-10T10:35', 'c2'), ev('NH84 フライト', '2026-07-03T20:30', '2026-07-03T22:15', 'c2'),   # 区間なし：その日の記録から・今の時刻表から（推定）
    ev('✈ NRT→DFW JL12 GMT-6', '2026-09-10T18:00', '2026-09-10T16:00', 'c1', end_tz=timezone(timedelta(hours=-5))), ev('JL11 DFW→NRT', '2026-09-17T11:00', '2026-09-18T14:00', 'c1', tz=timezone(timedelta(hours=-5)), end_tz=JST),
    ev('AA2345 DFW→MCO GMT-5', '2026-09-11T08:00', '2026-09-11T11:30', 'c1', tz=timezone(timedelta(hours=-5))),
    ev('JL915 羽田→那覇', '2024-05-01T11:55', '2024-05-01T14:50'), day('JL901 羽田→那覇', '2026-06-01'), day('沖縄旅行 JL915 羽田→那覇', '2026-06-10', 3),
    ev('KE9999 フライト', '2026-05-01T10:00', '2026-05-01T12:00'),
    ev('NH61 羽田→新千歳', '2027-01-08T09:00', '2027-01-08T10:35'), ev('JL44 羽田→ロンドン', '2027-02-10T11:00', '2027-02-10T15:00', 'c1', end_tz=timezone.utc), ev('歯医者', '2026-12-28T10:00'), ev('JL921 羽田→那覇', '2026-12-26T11:30', '2026-12-26T14:20'),
]
TT = {'ANA': ('2027-01-31', [['NH84', 'CTS', 'HND', '20:30', '22:15', 0, '772']]), 'JAL': ('2027-03-27', [])}
SENT = []
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); errs = []
        async def ctx(native=True):
            c = await b.new_context(viewport={'width':390, 'height':844}, device_scale_factor=2, timezone_id='Asia/Tokyo', locale='ja-JP', bypass_csp=True); await c.add_init_script(INIT + (CAP if native else '')); await c.clock.set_fixed_time(NOW)
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            async def api(r):
                n = r.request.url.split('?')[0].rsplit('/', 1)[1]; raw = r.request.post_data or ''; SENT.append((n, raw)); d = []
                if n == 'flight_lookup':
                    q = json.loads(raw); d = {'rows': [{'flight':'NH061', 'dep':'HND', 'arr':'CTS', 'src':'history'}] if q == {'p_date':'2026-12-10', 'p_flight':'NH61'} else []}
                elif n == 'plan_timetable': t = TT[json.loads(raw)['p_operator']]; d = {'until': t[0], 'f': t[1]}
                await r.fulfill(status=200, body=json.dumps(d), content_type='application/json', headers={'Access-Control-Allow-Origin':'*', 'Access-Control-Allow-Headers':'*'})
            await c.route('https://fake.supabase.co/**', api)
            async def serve(r):
                n = r.request.url.split('?')[0].rsplit('/', 1)[1]; f = os.path.join(WEB, n)
                if n == 'config.js': await r.fulfill(body=CFG, content_type='application/javascript')
                elif n == 'index.html': await r.fulfill(path=f, content_type='text/html; charset=utf-8')
                else: await r.abort()
            await c.route('https://app.test/**', serve)
            pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:300]))
            await pg.goto(APP); await pg.wait_for_function('typeof calOpen === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(600)
            return c, pg
        c, pg = await ctx(False); await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); goTab('log'); setLogSeg('book')")
        check('4 ウェブでは入口を出さない', await pg.locator('.calgo:visible').count() == 0); await c.close()
        c, pg = await ctx()
        got = await pg.evaluate("l => l.map(e => calParse(e).map(q => [q.no, (q.dep || []).join('/'), (q.arr || []).join('/'), (q.any || []).join('/')]))", [x[0] for x in PARSE])
        for (e, want), g in zip(PARSE, got): check('1 ' + e['title'], g == want, [g, want])
        # ---- 4 ログインしていない人：見つける所までは見せ、これまでの便の取り込みで登録へ
        await pg.evaluate("ev => { window.__calEv = ev; document.querySelectorAll('dialog[open]').forEach(d => d.close()); calOpen(); }", EV); await pg.wait_for_selector('[data-cal-save]')
        await pg.click('[data-cal-save]'); await pg.wait_for_timeout(300); check('4 ログインしていないと登録・ログインへ', await pg.evaluate("$('dAuth').open") and await pg.evaluate("$('dCal').open"))
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())"); await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(1200)
        await pg.evaluate("""() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); const R = sb.rpc.bind(sb), F = sb.from.bind(sb); window.__imp = []; window.__intl = [];
          S.manual = [{ from:IATA.CTS.id, to:IATA.HND.id, d:'2026-12-20', airline:'JL', no:'JL530' }]; S.flights = []; S.intl = [];
          sb.rpc = async (n, a) => { if(n !== 'import_manual_flights') return R(n, a); if(window.__impErr) return { data:null, error:{ message:'x' } }; __imp.push(...a.p_rows); a.p_rows.forEach(r => S.manual.push({ from:r.from, to:r.to, d:r.date, airline:r.airline, no:r.no })); return { data:a.p_rows.length, error:null }; };
          const o = idemInsert; idemInsert = async (t, rows) => { if(t !== 'intl_flights') return o(t, rows); __intl.push(...rows); rows.forEach(g => S.intl.push({ dep:g.dep, arr:g.arr, d:g.flown_on, no:g.flight_no })); return { error:null }; }; reload = async () => render(); goTab('log'); $('flAdd').click(); }"""); await pg.wait_for_timeout(300)
        if os.environ.get('SHOT'): await pg.evaluate("window.scrollTo(0, 0)"); await pg.screenshot(path=os.environ['SHOT'] + '-entry.png')
        n0 = len(SENT); await pg.click('#lsBook [data-cal-go]'); await pg.wait_for_selector('[data-cal-save]')
        r = await pg.evaluate("__calReads.at(-1)"); check('2 過去10年と先の1年を読む', r['from'] < ms('2017-01-01T00:00') and r['to'] > ms('2027-12-20T00:00'), r)
        L = await pg.evaluate("[...document.querySelectorAll('#dCal .calrow')].map(x => [x.innerText.replace(/\\s+/g, ' '), x.querySelector('input').checked, x.querySelector('input').disabled])"); find = lambda *w: next((x for x in L if all(k in x[0] for k in w)), None)
        check('2 同じ便は1つ', len([x for x in L if 'JL509' in x[0]]) == 1, L); check('2 選んでおく', find('8/1', '羽田 → 新千歳', 'JL509')[1:] == [True, False])
        check('2 区間なし：その日の記録から', (find('12/10', '羽田 → 新千歳', 'NH61') or [0, 0])[1] is True, L); check('2 今の時刻表からの推定も選んでおく', (find('7/3', '新千歳 → 羽田', '区間は推定') or [0, 0, 1])[1:] == [True, False], L); check('2 推定の便があると先に伝える', '区間を推定した便が1便あります' in await pg.inner_text('.calest'))
        check('2 記録済み・1年より前は選べない', find('12/20', '記録済み')[2] and find('5/1', '1年より前')[2], L); check('2 終日の予定', find('6/1', 'JL901') is not None, L)
        check('2 国際線の日付は出発の空港の日付', find('9/10', '成田 → ダラス', 'JL12') and find('9/17', 'ダラス → 成田', 'JL11'), L)
        t = await pg.inner_text('#dCalBody'); check('2 先の便が上・今日飛んでいる便も先の便', t.index('これからの便') < t.index('JL44') < t.index('これまでの便') < t.index('JL530') and t.index('JL921') < t.index('これまでの便'), t)
        await pg.evaluate("document.querySelector('.calng').open = true"); g = await pg.inner_text('.calng'); check('2 取り込めない予定と理由', '3件' in g and '日本を発着しない' in g and '何日かにわたる' in g and '区間が分かりません' in g and '歯医者' not in t, g)
        check('2 便のあるカレンダーだけ切り替えに出す', await pg.locator('.calcals .chip').all_inner_texts() == ['個人', '仕事'])
        await pg.click('.calcals .chip:nth-child(1)'); check('2 カレンダーを外すとその便も消える', 'JL12' not in await pg.inner_text('#dCalBody') and 'JL509' in await pg.inner_text('#dCalBody')); await pg.click('.calcals .chip:nth-child(1)')
        n = await pg.inner_text('[data-cal-save]'); await pg.locator('.calrow', has_text='JL901').click(); m = await pg.inner_text('[data-cal-save]'); check('2 押すと1便外れる', (n, m) == ('9便を取り込む', '8便を取り込む'), [n, m])
        await pg.click('[data-cal-all]'); check('2 すべて外す', await pg.is_disabled('[data-cal-save]')); await pg.click('[data-cal-all]'); check('2 すべて選ぶ（推定の便も）', await pg.inner_text('[data-cal-save]') == '9便を取り込む')
        if os.environ.get('SHOT'):
            await pg.evaluate("document.querySelector('.calng').open = false; $('dCal').scrollTop = 0"); await pg.wait_for_timeout(200); await pg.screenshot(path=os.environ['SHOT'] + '-list.png')
            await pg.evaluate("$('dCal').scrollTop = 9999"); await pg.wait_for_timeout(200); await pg.screenshot(path=os.environ['SHOT'] + '-list2.png')
            await pg.evaluate("document.documentElement.dataset.night = 'on'; $('dCal').scrollTop = 0"); await pg.wait_for_timeout(200); await pg.screenshot(path=os.environ['SHOT'] + '-night.png'); await pg.evaluate("delete document.documentElement.dataset.night")
        for w in (320, 390):
            await pg.set_viewport_size({'width':w, 'height':844}); x = await pg.evaluate("[$('dCal').scrollWidth, $('dCal').clientWidth, document.querySelector('.calbar').getBoundingClientRect().bottom <= innerHeight + 1]"); check(f'2 横にはみ出さない・下のボタンが見える（{w}）', x[0] <= x[1] and x[2], x)
        # ---- 3 取り込み
        await pg.evaluate("window.__impErr = true"); await pg.click('[data-cal-save]'); await pg.wait_for_function("!CAL.busy"); m = await pg.inner_text('.calbar .msg')
        check('3 失敗したら伝えて、押し直せる', '取り込めなかった便があります' in m and await pg.is_enabled('[data-cal-save]'), m); await pg.evaluate("window.__impErr = false; tripsPut([]); planPut(null); calRender()")
        await pg.click('[data-cal-save]'); await pg.wait_for_selector('[data-cal-see]'); t = await pg.inner_text('.calmsg b'); check('3 入れた数', t == '6便をフライトに、3便を予定に入れました', t)
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'] + '-done.png')
        i = await pg.evaluate("[__imp.map(r => [r.date, BY[r.from].iata, BY[r.to].iata, r.airline, r.no]), __intl.map(r => [r.flown_on, r.dep, r.arr, r.flight_no, r.airline, r.distance_km > 9000, !!r.client_id])]")
        check('3 国内線', sorted(i[0]) == [['2026-06-01', 'HND', 'OKA', 'JL', 'JL901'], ['2026-07-03', 'CTS', 'HND', 'NH', 'NH84'], ['2026-08-01', 'HND', 'CTS', 'JL', 'JL509'], ['2026-12-10', 'HND', 'CTS', 'NH', 'NH61']], i[0]); check('3 国際線', sorted(i[1]) == [['2026-09-10', 'NRT', 'DFW', 'JL12', 'JL', True, True], ['2026-09-17', 'DFW', 'NRT', 'JL11', 'JL', True, True]], i[1])
        t = await pg.evaluate("tripsGet().map(p => [tripId(p), p.t1, p.t2, !!p.intl])"); check('3 先の便は予定へ', [x[1:] for x in t] == [['11:30', '14:20', False], ['09:00', '10:35', False], ['11:00', None, True]], t); check('3 今日の便はカードに出す', await pg.evaluate("ridePlan().no") == 'JL921')
        bad = [s for s in SENT[n0:] if any(w in s[1] for w in ('歯医者', '沖縄旅行', 'フライト', '羽田→', '東京(', 'GMT'))]; check('3 予定の文を送らない', not bad, bad); q = sorted({s[1] for s in SENT[n0:] if s[0] == 'flight_lookup'}); check('3 引くのは区間のない便だけ・便名と日付だけ', len(q) == 3 and all(set(json.loads(x)) == {'p_date', 'p_flight'} for x in q), q)
        await pg.click('[data-cal-see]'); check('3 フライトの一覧へ', await pg.evaluate("currentView()") == 'log' and not await pg.evaluate("$('dCal').open"))
        await pg.evaluate("calOpen()"); await pg.wait_for_selector('[data-cal-save]'); t = await pg.evaluate("[...document.querySelectorAll('#dCal .calrow:not(.no)')].map(x => x.innerText)"); check('3 もう一度開くと、入れた便は選べない', t == [], t)
        # 推定した区間が違っていても、同じ日の同じ便名の記録・予定があれば二重に入れない
        r = await pg.evaluate("(() => { const m = S.manual, r = { no:'NH84', al:'NH', dep:'CTS', arr:'HND', day:'2026-07-03', past:true, est:true }; S.manual = [{ from:IATA.OKA.id, to:IATA.HND.id, d:'2026-07-03', airline:'NH', no:'NH084' }]; const x = [calBlock(r), calBlock({ ...r, est:false })]; S.manual = m; return x; })()"); check('3 推定の便：同じ日の同じ便名は記録済み', r == ['記録済み', ''], r)
        r = await pg.evaluate("(async () => { const e = (title, cal) => ({ title, location:'', notes:'', start:Date.parse('2026-07-03T20:30+09:00'), end:Date.parse('2026-07-03T22:15+09:00'), allDay:false, cal }); return (await calFind([e('NH84 フライト', 'c1'), e('NH84 那覇→羽田', 'c2')])).rows.map(x => [x.dep, x.arr, x.est, [...x.cals].sort().join()]); })()"); check('3 区間を書いた予定があれば、推定は出さない', r == [['OKA', 'HND', False, 'c1,c2']], r)
        # ---- 4
        await c.set_offline(True); await pg.evaluate("S.manual = S.manual.filter(m => m.no !== 'NH84'); CAL.rows.forEach(r => { if(r.no === 'NH84') CAL.pick.add(r.k); }); calRender()"); await pg.click('[data-cal-save]'); check('4 電波がないと伝える', '電波がない' in await pg.inner_text('.calbar .msg')); await c.set_offline(False)
        r = await pg.evaluate("(() => { const l = []; for(let i = 0; i < 40; i++) l.push({ from:IATA.HND.id, to:IATA.CTS.id, airline:'NH', no:'NH' + (100 + i), day:'2027-01-10' }); tripsPut([]); planPut(null); return [tripPutMany(l), tripsGet().length]; })()"); check('4 予定は30便まで', r == [30, 30], r)
        await pg.evaluate("window.__calErr = 'DENIED'; calOpen()"); await pg.wait_for_selector('[data-cal-set]'); check('4 許可がない：設定を開く', '読めません' in await pg.inner_text('#dCalBody'))
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'] + '-denied.png')
        await pg.evaluate("window.__calErr = 'X'; calOpen()"); await pg.wait_for_function("CAL.st === 'err'"); check('4 読めなかった：もう一度', await pg.is_visible('#dCal [data-cal-go]')); await pg.evaluate("window.__calErr = null; window.__calEv = []; calOpen()"); await pg.wait_for_function("CAL.st === 'list'"); check('4 見つからない', '便が見つかりませんでした' in await pg.inner_text('#dCalBody'))
        await pg.click('#dCal .fbback'); await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(300); check('4 ホームの予定の欄にも入口', await pg.evaluate("!document.querySelector('#rideAdd .calgo').hidden"))
        await b.close(); check('JS のエラーがない', not errs, errs[:3])
    print('失敗', fails)
asyncio.run(main()); sys.exit(1 if fails else 0)
