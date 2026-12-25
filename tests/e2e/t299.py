import os, sys, asyncio, json
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 先の便の予定と通知（12/25 本人「先の便の予定と通知」）。時計は 2026-12-26 12:00（日本）に固定
#   1 先の日の便を時刻表から入れる・便名の0・重ねて入れても1便  2 時刻表がまだない日・見つからない便・先の日の国際線は断る  3 今日の便はカード、ほかは一覧
#   4 着いたら次の便をカードに出す  5 通知：入れると予定の便を全部申し込み、足す・消すと合わせる。やめると外す  6 前の版で覚えた1便を引き継ぐ  7 チェックインでできたフライトに便名を付けて予定から外す  8 図鑑にない機体
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:600]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
JST = timezone(timedelta(hours=9)); NOW = datetime(2026, 12, 26, 12, 0, tzinfo=JST); iso = lambda m: (NOW + timedelta(minutes=m)).isoformat()
CFG = 'window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };'
APP = 'https://app.test/index.html'
INIT = """localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');
localStorage.setItem('soramemo.layout', JSON.stringify({tabs:['home','book','log','ops','stats'], off:{home:[],book:[],log:[],ops:[],stats:[]}}));
Object.defineProperty(window, 'Notification', { configurable:true, value:Object.assign(function(){}, { permission:'default', requestPermission: async () => (Notification.permission = window.__deny ? 'denied' : 'granted') }) });
window.PushManager = window.PushManager || function(){};
let sub = null; const reg = { pushManager:{ getSubscription: async () => sub, subscribe: async () => (sub = { endpoint:'https://push.test/x', toJSON: () => ({ endpoint:'https://push.test/x', keys:{ p256dh:'k', auth:'a' } }), unsubscribe: async () => { sub = null; } }) }, addEventListener(){}, update: async () => {} };
Object.defineProperty(navigator, 'serviceWorker', { configurable:true, value:{ ready:Promise.resolve(reg), register: async () => reg, addEventListener(){}, getRegistration: async () => reg, controller:null } });"""
TT = {'ANA': ('2027-01-31', [['NH61', 'HND', 'CTS', '09:00', '10:35', 0, '789'], ['NH84', 'CTS', 'HND', '20:30', '22:15', 0, '772']]), 'JAL': ('2027-03-27', [['JL509', 'HND', 'CTS', '10:30', '12:05', 0, '738'], ['JL915', 'HND', 'OKA', '11:55', '14:50', 0, '359']])}
def inbound(no):
    if no != 'JL509': return {'flight': no, 'found': False}
    return {'flight': 'JL0509', 'found': True, 'dep': 'HND', 'arr': 'CTS', 'std': iso(120), 'etd': None, 'atd': None, 'reg': 'JA301J', 'phase': None, 'arr_at': iso(30), 'arr_src': 'predicted', 'turn': 35, 'late': 0,
            'inbound': {'flight': 'JL0500', 'dep': 'ITM', 'arr': 'HND', 'cancelled': False, 'phase': 'air', 'reg': 'JA301J', 'share': 0.95}}
SENT = []
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); errs = []
        c = await b.new_context(viewport={'width':390, 'height':844}, device_scale_factor=2, timezone_id='Asia/Tokyo', locale='ja-JP', bypass_csp=True); await c.add_init_script(INIT); await c.clock.set_fixed_time(NOW)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        async def api(r):
            u = r.request.url; n = u.split('?')[0].rsplit('/', 1)[1]; body = json.loads(r.request.post_data or '{}') if r.request.method == 'POST' else {}; d = []
            if n == 'inbound_aircraft': d = inbound(body.get('p_flight'))
            elif n == 'plan_timetable': t = TT[body['p_operator']]; d = {'until': t[0], 'f': t[1] if body['p_date'] <= t[0] else []}
            elif n == 'flight-live': d = {'found': False}
            elif n == 'push-subscribe': d = {'ok': True, 'key': 'QUJD', 'publicKey': 'QUJD'}; SENT.append(body) if r.request.method == 'POST' else None
            await r.fulfill(status=200, body=json.dumps(d), content_type='application/json', headers={'Access-Control-Allow-Origin':'*', 'Access-Control-Allow-Headers':'*'})
        await c.route('https://fake.supabase.co/**', api)
        async def serve(r):
            n = r.request.url.split('?')[0].rsplit('/', 1)[1]; f = os.path.join(WEB, n)
            if n == 'config.js': await r.fulfill(body=CFG, content_type='application/javascript')
            elif n == 'index.html': await r.fulfill(path=f, content_type='text/html; charset=utf-8')
            else: await r.abort()
        await c.route('https://app.test/**', serve)
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:300]))
        await pg.goto(APP); await pg.wait_for_function('typeof renderTrips === "function" && typeof sb !== "undefined" && !!sb'); await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(1200)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); goTab('home'); const h = $('homeSheet'); if(h.sheetGo) h.sheetGo('full')"); await pg.wait_for_timeout(500)
        ids = lambda: pg.evaluate("tripsGet().map(tripId).map(x => x.split('@').slice(0, 2).join('@'))")
        async def put(no, day=None):
            if await pg.is_hidden('#rideAdd'): await pg.click('[data-trip-add]')
            await pg.fill('#rideNo', no)
            if day: await pg.fill('#rideDay', day); await pg.dispatch_event('#rideDay', 'change')
            await pg.click('#rideAdd button'); await pg.wait_for_function("$('rideMsg').textContent !== '探しています…'"); await pg.wait_for_timeout(250)
            return await pg.inner_text('#rideMsg')
        check('0 予定がないとき：入れる欄だけ', await pg.is_visible('#rideAdd') and await pg.is_hidden('#tripList'))
        await put('nh061', '2027-01-08'); t = await pg.inner_text('#tripList')
        check('1 先の便を時刻表から入れる', await ids() == ['NH61@2027-01-08'] and 'NH61' in t and '羽田 → 新千歳' in t and '9:00 発' in t and '10:35 着' in t and 'あと13日' in t, t)
        check('1 入れたあと：欄は隠れる・カードはまだ出ない', await pg.is_hidden('#rideAdd') and await pg.is_hidden('#rideCard'))
        await put('NH61', '2027-01-08'); check('1 同じ便を重ねて入れても1便', len(await ids()) == 1)
        m = await put('NH61', '2027-02-20'); check('2 時刻表がまだない日', '1月31日の便まで' in m, m)
        m = await put('NH999', '2027-01-08'); check('2 時刻表にない便', '見つかりませんでした' in m, m)
        m = await put('KE705', '2027-01-08'); check('2 先の日の、ほかの航空会社', 'JAL・ANAグループの国内線だけ' in m, m)
        await pg.click('[data-trip-add]'); check('2 欄を閉じる', await pg.is_hidden('#rideAdd') and await pg.evaluate("$('rideMsg').textContent") == '')
        await put('NH84', '2027-01-11'); await put('JL915', '2026-12-27'); await pg.evaluate("delete $('rideDay').dataset.set"); await put('JL509')
        await pg.wait_for_timeout(500); t = await pg.inner_text('#tripList'); k = await pg.inner_text('#rideCard')
        check('3 今日の便はカード・ほかは日付の順の一覧', 'JL509' in k and 'JL509' not in t and t.index('JL915') < t.index('NH61') < t.index('NH84') and '明日' in t, [k, t])
        await pg.wait_for_function("document.querySelector('#rideCard .newreg')", timeout=5000); t = await pg.inner_text('#rideCard .newreg'); check('8 図鑑にない機体を知らせる', 'JA301J' in t and 'まだ図鑑にない1機です' in t, t)
        await pg.click('[data-trip-push]'); await pg.wait_for_function("tripPushOn()"); await pg.wait_for_timeout(200)
        check('5 通知を入れると予定の便を全部申し込む', sorted(SENT[-1]['flights']) == sorted(['JL509@2026-12-26', 'JL915@2026-12-27', 'NH61@2027-01-08', 'NH84@2027-01-11']), SENT[-1:]); check('5 ボタンの表示', '通知中' in await pg.inner_text('[data-trip-push]'))
        await pg.evaluate("$('rideTop').scrollIntoView({ block:'start' })"); await pg.wait_for_timeout(300); await pg.screenshot(path=os.path.join(WORK, 't299_card.png'))
        await pg.evaluate("$('tripList').scrollIntoView({ block:'center' })"); await pg.wait_for_timeout(300); await pg.screenshot(path=os.path.join(WORK, 't299_trips.png'))
        await pg.click('[data-trip-del^="NH84"]'); await pg.wait_for_timeout(300); check('5 消すと申し込みからも外す', 'NH84@2027-01-11' not in SENT[-1]['flights'] and len(SENT[-1]['flights']) == 3, SENT[-1:])
        await put('NH84', '2027-01-12'); await pg.wait_for_timeout(200); check('5 足すと申し込みにも足す', 'NH84@2027-01-12' in SENT[-1]['flights'], SENT[-1:])
        await pg.click('[data-trip-add]'); await pg.wait_for_timeout(200); await pg.screenshot(path=os.path.join(WORK, 't299_add.png')); await pg.click('[data-trip-add]')
        await pg.click('[data-trip-show^="JL915"]'); await pg.wait_for_timeout(300); check('3 明日の便を押すとカードに出る', 'JL915' in await pg.inner_text('#rideCard') and 'JL509' in await pg.inner_text('#tripList'))
        await pg.click('[data-trip-show^="JL509"]'); await pg.wait_for_timeout(300)
        await c.clock.set_fixed_time(NOW + timedelta(hours=9)); await pg.evaluate('renderRide(true)'); await pg.wait_for_timeout(400)
        k = await pg.inner_text('#rideCard'); check('4 着いたあとは次の便をカードに出す', 'JL915' in k and 'JL509' not in await pg.inner_text('#tripList'), k); await c.clock.set_fixed_time(NOW)
        n = await pg.evaluate("""(async () => { const o = sb.rpc.bind(sb); sb.rpc = async (n, a) => n === "set_flight_airline" ? { data:null, error:null } : o(n, a); S.flights.push({ id:901, from:IATA.HND.id, to:IATA.OKA.id, dep:Date.parse('2026-12-27T11:55:00+09:00'), arr:Date.parse('2026-12-27T14:50:00+09:00'), km:1500, airline:null, no:null, status:'ok' }); await applyPlan(); return S.flights.find(f => f.id === 901).no; })()""")
        check('7 できたフライトに便名を付けて、予定から外す', n == 'JL915' and 'JL915@2026-12-27' not in await ids(), [n, await ids()])
        await pg.click('[data-trip-push]'); await pg.wait_for_function("!tripPushOn()"); await pg.wait_for_timeout(200); check('5 やめると申し込みを外す', bool(SENT[-1].get('remove')) or not [f for f in SENT[-1]['flights'] if 'NH' in f], SENT[-1:])
        await pg.evaluate("localStorage.removeItem('soramemo.trips'); localStorage.setItem('soramemo.plan', JSON.stringify({ from:IATA.HND.id, to:IATA.CTS.id, airline:'JL', no:'JL509', day:'2026-12-26' })); renderRide(true)"); await pg.wait_for_timeout(400)
        await put('NH61', '2027-01-08'); check('6 前の版で覚えた1便を引き継ぐ', await ids() == ['JL509@2026-12-26', 'NH61@2027-01-08'], await ids())
        await pg.click('[data-ride-off]'); await pg.wait_for_timeout(300); check('6 カードの「やめる」で予定からも消える', await ids() == ['NH61@2027-01-08'] and await pg.is_hidden('#rideCard'), await ids())
        r = await pg.evaluate("(() => { const l = []; for(let i = 0; i < 30; i++) l.push({ from:IATA.HND.id, to:IATA.CTS.id, airline:'NH', no:'NH' + (100 + i), day:'2027-01-10' }); tripsPut(l); return [tripPut({ from:IATA.HND.id, to:IATA.CTS.id, airline:'NH', no:'NH61', day:'2027-01-09' }), tripsGet().length]; })()"); check('30便を超えたら断る', r == [False, 30], r)
        w = await pg.evaluate("(() => { renderTrips(); return [document.documentElement.scrollWidth, innerWidth]; })()"); check('横にはみ出さない', w[0] <= w[1], w)
        await b.close(); check('JS のエラーがない', not errs, errs[:3])
    print('失敗', fails)
asyncio.run(main()); sys.exit(1 if fails else 0)
