import os, sys, json, shutil, asyncio, threading, functools, http.server
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 機体専用の画面（12/22 本人「機体専用の画面を作って、3Dと、この先の運用予想と今までの運用を出して」）
#   1 フライトの1便のくわしい所の「機体」を押すと開く。3D（その機体の会社の塗装・登録記号）→ この先の運用（予想）→ これまでの運用、の順
#   2 予想：夜をまたいで「明日」の見出しが出る・分母つきの確からしさ・つながりが切れたとき・記録が足りないとき・移行の前（plane_outlook がない）
#   3 これまで：31日分を読み、はじめは7日・押すと残り。4 記録のない機体・3D のない機種・読めないとき
#   5 上の「戻る」が iPhone の時計の帯に重ならない（送ったあとも）・横にはみ出さない・閉じると描き手を片づける
#   偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'aircraft-page'); SHOTS = os.environ.get('SORAMEMO_SHOTS')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); MESHOPT = os.path.join(BASE, 'meshopt_decoder-0.160.0.module.js')
sys.path.insert(0, HERE); from three_local import ensure_three; ensure_three(THREE)
if not os.path.exists(MESHOPT):
    import urllib.request
    try: open(MESHOPT, 'wb').write(urllib.request.urlopen('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', timeout=30).read())
    except Exception as e: print('meshopt の部品を取れない:', e)
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:300]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
def serve():
    shutil.rmtree(WORK, ignore_errors=True); shutil.copytree(WEB, WORK)
    open(os.path.join(WORK, 'config.js'), 'w').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK))
    threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv.server_address[1]
JST = timezone(timedelta(hours=9)); now = datetime.now(timezone.utc); jn = now.astimezone(JST)
D = lambda n: (jn + timedelta(days=n)).strftime('%Y-%m-%d'); iso = lambda t: t.astimezone(timezone.utc).isoformat()
def T(n, h, m): x = jn + timedelta(days=n); return datetime(x.year, x.month, x.day, h, m, tzinfo=JST)
def week(typ='A359', air='JL', cs='JAL', days=20):
    legs = []
    for n in range(1, days + 1):
        for no, a, b, h in ((506, 'CTS', 'HND', 10), (517, 'HND', 'CTS', 13), (516, 'CTS', 'HND', 15), (527, 'HND', 'CTS', 18), (530, 'CTS', 'HND', 21)):
            legs.append({'day': D(-n), 'kind': 'odpt', 'flight': f'{air}{no}', 'callsign': f'{cs}{no}', 'dep': a, 'arr': b, 'std': iso(T(-n, h, 15)), 'sta': iso(T(-n, h + 1, 55)), 'atd': iso(T(-n, h, 31)), 'ata': iso(T(-n, h + 1, 58)),
                         'atd_src': 'odpt', 'ata_src': 'odpt', 'dep_delay': 16, 'arr_delay': 3, 'cancelled': False, 'diverted_to': None, 'type': typ, 'est': False, 'usual_arr': None, 'usual_n': None, 'usual_late': None})
    return {'from': D(-30), 'to': D(0), 'odpt': True, 'summary': {'legs': len(legs), 'air_min': 87 * len(legs), 'late15': 0, 'est': 0}, 'legs': legs}
EMPTY = {'from': D(-30), 'to': D(0), 'odpt': False, 'summary': {'legs': 0, 'air_min': 0, 'late15': 0, 'est': 0}, 'legs': []}
known = lambda cs, a, b, mins=60: {'callsign': cs, 'dep': a, 'arr': b, 'first': iso(now - timedelta(minutes=mins + 90)), 'last': iso(now - timedelta(minutes=mins))}
st = lambda cs, a, b, hm, n, of, sh, d=1, **k: {'callsign': cs, 'dep': a, 'arr': b, 'time': hm, 'day': D(d), 'seen': n, 'seen_of': of, 'share': sh, 'src': 'learn', **k}
OUT = {'JA14XJ': {'src': 'reg', 'method': 'learn_out', 'estimate': True, 'type': 'A359', 'known': known('JAL530', 'CTS', 'HND'), 'missed': None,
                  'next': [st('JAL501', 'HND', 'CTS', '06:40', 9, 10, .9, night=True), st('JAL506', 'CTS', 'HND', '10:35', 14, 16, .78), st('JAL517', 'HND', 'CTS', '13:15', 14, 21, .52)]},
       'JA15XJ': {'src': 'reg', 'method': 'learn_out', 'estimate': True, 'type': 'A359', 'known': known('JAL530', 'CTS', 'HND', 700), 'missed': st('JAL501', 'HND', 'CTS', '06:40', 9, 10, .9, 0), 'next': []},
       'JA16XJ': {'src': 'reg', 'method': 'learn_out', 'estimate': True, 'type': 'A359', 'known': known('JAL916', 'OKA', 'HND', 1), 'missed': None, 'next': []},
       'JA805F': {'src': 'reg', 'method': 'learn_out', 'estimate': True, 'type': 'A343', 'known': known('XXX1', 'HND', 'OKA'), 'missed': None, 'next': []}}
WK = {'JA14XJ': week(), 'JA15XJ': week(), 'JA805F': week('A343', 'XX', 'XXX', 3), 'JA873A': week('B789', 'NH', 'ANA')}
NEW = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');"
async def waitf(pg, expr, timeout=30000):
    t = 0
    while t < timeout:
        try:
            if await pg.evaluate(expr): return True
        except Exception: pass
        await pg.wait_for_timeout(150); t += 150
    raise TimeoutError(expr)
async def page(b, port, w, h, fail=(), night=False, dpr=1):
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=dpr, timezone_id='Asia/Tokyo', bypass_csp=True)
    await c.add_init_script(NEW)
    H = {'Access-Control-Allow-Origin': '*'}
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/build/**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers=H))
    await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', lambda r: r.fulfill(path=MESHOPT, content_type='application/javascript', headers=H))
    await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.fulfill(status=404, body=''))
    calls = []
    async def h_(r):
        u = r.request.url; name = u.split('?')[0].rsplit('/', 1)[-1]; p = {}
        try: p = json.loads(r.request.post_data or '{}')
        except Exception: pass
        reg = p.get('p_reg') if isinstance(p, dict) else None
        if reg: calls.append((name, reg, p.get('p_days')))
        if name in fail: await r.fulfill(status=404, body='{}', headers=H); return
        if name == 'plane_outlook': body = OUT.get(reg, {'src': 'reg', 'known': None, 'next': []})
        elif name == 'reg_week': body = {'reg': reg, **WK.get(reg, EMPTY)}
        elif name == 'predict_rotation_v2' and reg == 'JA14XJ': body = {**OUT[reg], 'method': 'learn_hi', 'next': [{k: v for k, v in OUT[reg]['next'][0].items() if k != 'day'}]}
        elif name == 'predict_rotation' and reg == 'JA16XJ': body = {'reg': reg, 'known': {'flight': 'JL917', 'dep': 'HND', 'arr': 'OKA', 'std': iso(now - timedelta(minutes=270)), 'sta': iso(now - timedelta(minutes=100)), 'phase': 'landed'},
            'next': [{'flight': 'JL2088', 'dep': 'OKA', 'arr': 'ITM', 'std': iso(now + timedelta(minutes=30)), 'sta': iso(now + timedelta(minutes=145)), 'seen': 57, 'of': 58, 'share': .98}]}
        elif name.startswith('predict_rotation'): body = {'reg': reg, 'known': None, 'next': []}
        elif '/functions/' in u: body = {}
        else: body = []
        await r.fulfill(status=200, body=json.dumps(body), content_type='application/json', headers=H)
    await c.route('https://fake.supabase.co/**', h_)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); pg.calls = calls
    cdp = await c.new_cdp_session(pg)
    try: await cdp.send('Emulation.setSafeAreaInsetsOverride', {'insets': {'top': 59, 'bottom': 34}})
    except Exception as e: print('余白のまねができない', e)
    await pg.goto(f'http://127.0.0.1:{port}/index.html'); await waitf(pg, 'document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(400)
    await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    if night: await pg.evaluate("document.documentElement.dataset.night = 'on'; document.documentElement.dataset.palette = 'board'")
    return c, pg, errs
SEED = """(() => { const f = { id:'t271', no:'JL530', airline:'JL', from:IATA.CTS.id, to:IATA.HND.id, km:820, dep:Date.now() - 2 * 864e5, arr:Date.now() - 2 * 864e5 + 72e5 }; S.flights.push(f);
  FACTS.set(factKey(f), { reg:'JA14XJ', type:'A359' }); FACTS_KEY = 'seeded'; goTab('log'); renderLog(); const e = fbEntries().find(x => x.f && x.f.no === 'JL530'); fbOpenView(e.key); return !!e; })()"""
READY = "ACV && ACV.model && ACV.pk && document.querySelector('#acLoad') && document.querySelector('#acLoad').hidden"
WIDE = "(() => { const W = innerWidth, d = document.querySelector('#dAircraft'); return d.scrollWidth <= W && ![...d.querySelectorAll('.dlg *')].some(e => { if(e.closest('svg,.p3stage')) return false; const r = e.getBoundingClientRect(); return r.width && (r.right > W + 1 || r.left < -1); }); })()"
async def shot(pg, n):
    if SHOTS: os.makedirs(SHOTS, exist_ok=True); await pg.wait_for_timeout(500); await pg.screenshot(path=os.path.join(SHOTS, n + '.png'))
async def size(b, port, W, H):
    tag = f'[{W}] '; c, pg, errs = await page(b, port, W, H, dpr=2 if SHOTS else 1)
    check(tag + '1便のくわしい所を開く', await pg.evaluate(SEED))
    await waitf(pg, "!document.querySelector('#fvAc').disabled")
    box = await pg.locator('#fvAc').bounding_box(); check(tag + '「機体」は押せる札（44px 以上・読み上げつき）', box['height'] >= 44 and 'JA14XJ' in (await pg.get_attribute('#fvAc', 'aria-label')), box)
    if W == 390: await pg.locator('#fvAc').scroll_into_view_if_needed(); await shot(pg, '0-entry')
    await pg.click('#fvAc'); await waitf(pg, "document.querySelector('#dAircraft').open"); await waitf(pg, READY); await waitf(pg, "document.querySelectorAll('#acPast .rwday').length > 0")
    t = await pg.inner_text('#dAircraft')
    check(tag + '登録記号・機種・会社', all(x in t for x in ('JA14XJ', 'A350-900', 'JAL')), t[:200])
    check(tag + '順番：3D → この先 → これまで', await pg.evaluate("['acStage','acNext','acPast'].map(i => document.getElementById(i).getBoundingClientRect().top).every((y, i, a) => !i || y > a[i - 1])"))
    check(tag + '3D は JAL の塗装・登録記号の絵が当たっている', await pg.evaluate("ACV.air === 'JAL' && ACV.model.userData.lv.lvOn.value === 1 && !!ACV.liv"))
    check(tag + '乗った回数と便', '乗ったのは 1回' in t and 'JL530' in t)
    nx = await pg.inner_text('#acNext')
    check(tag + '予想：明日の見出し・3便・分母つき・根拠', all(x in nx for x in ('明日', 'JL501', 'JL506', 'JL517', '10回中', '根拠', '予想です。保証しません')), nx)
    check(tag + 'これまで：31日を1回で読む', [x for x in pg.calls if x[0] == 'reg_week'] == [('reg_week', 'JA14XJ', 31)], pg.calls)
    n0 = await pg.locator('#acPast .rwday').count(); await pg.click('[data-acall]'); n1 = await pg.locator('#acPast .rwday').count()
    check(tag + 'はじめは7日・押すと残り（記録のない古い日は並べない）', n0 == 7 and n1 == 21, (n0, n1))
    check(tag + '社名の注意と非公式の表示', '各航空会社とは関係ありません' in t)
    check(tag + '横にはみ出さない', await pg.evaluate(WIDE))
    top = await pg.evaluate("document.querySelector('#dAircraft .mp-back').getBoundingClientRect().top"); await pg.evaluate("document.querySelector('#dAircraft').scrollTop = 900"); await pg.wait_for_timeout(200)
    top2 = await pg.evaluate("document.querySelector('#dAircraft .mp-back').getBoundingClientRect().top"); check(tag + '「戻る」が時計の帯（59px）より下。送ったあとも', top >= 59 and top2 >= 59, (top, top2))
    if W == 390:
        await pg.evaluate("document.querySelector('#dAircraft').scrollTop = 0"); await shot(pg, '1-top')
        for i, sel in ((2, '#acHead'), (3, '#acPast')): await pg.evaluate(f"(() => {{ const d = document.querySelector('#dAircraft'); d.scrollTop += document.querySelector('{sel}').getBoundingClientRect().top - 130; }})()"); await shot(pg, f'{i}-scroll')
        a0 = await pg.evaluate('ACV.az'); await pg.evaluate("document.querySelector('#dAircraft').scrollTop = 0"); bx = await pg.locator('#acCv').bounding_box()
        await pg.mouse.move(bx['x'] + 200, bx['y'] + 120); await pg.mouse.down(); await pg.mouse.move(bx['x'] + 100, bx['y'] + 120); await pg.mouse.up()
        a1 = await pg.evaluate('ACV.az'); await pg.click('#dAircraft [data-p3reset]'); check(tag + '指で回る・向きを戻す', a1 != a0 and await pg.evaluate('ACV.az === ACV.az0'))
    await pg.click('#dAircraft .mp-back'); await pg.wait_for_timeout(300)
    check(tag + '戻るで1便のくわしい所に戻り、3D を片づける', await pg.evaluate("!document.querySelector('#dAircraft').open && document.querySelector('#dFbView').open && ACV === null && AC === null"))
    check(tag + 'ページのエラーなし', not [e for e in errs if e != 'Event'], errs); await c.close()
async def rest(b, port):
    c, pg, errs = await page(b, port, 390, 844)
    op = lambda reg: pg.evaluate(f"openAircraft('{reg}')")
    await op('JA16XJ'); await waitf(pg, "document.querySelector('#acNext .rtl')"); await pg.wait_for_timeout(300); t = await pg.inner_text('#acNext')
    check('運航情報が古いとき：新しい観測の便（JL916）を出し、前の便（JL917）を最後の便にしない', 'JL916' in t and 'JL917' not in t, t)
    await op('JA15XJ'); await waitf(pg, "document.querySelectorAll('#acPast .rwday').length > 0"); t = await pg.inner_text('#acNext')
    check('つながりが切れたとき：予想を出さず、理由と便を書く', 'いつもの続きに入っていません' in t and 'JL501' in t and 'ここから予想' not in t, t)
    await op('JA805F'); await waitf(pg, "document.querySelectorAll('#acPast .rwday').length > 0"); t = await pg.inner_text('#dAircraft')
    check('3D のない機種：3D はないと書き、記録は出す', '3Dは、まだありません' in t and await pg.locator('#acPast .rwday').count() >= 3 and await pg.locator('#acCv').count() == 0, t[:300])
    check('記録が足りないとき：予想できないと書く', '予想できません' in t)
    await op('JA99ZZ'); await waitf(pg, "/飛んだ記録はありません/.test(document.querySelector('#acPast').innerText)"); t = await pg.inner_text('#dAircraft')
    check('記録のない機体：機種・予想・これまでの全部に理由', '機種の記録がない' in t and 'まだ見えていません' in t, t[:300])
    await op('JA873A'); await waitf(pg, READY); check('ANA の機体は ANA の塗装', await pg.evaluate("ACV.air === 'ANA'"))
    await op('JA14XJ'); await op('JA873A'); await waitf(pg, READY); check('続けて別の機体を開いても、あとの機体だけ', await pg.evaluate("AC.reg === 'JA873A' && ACV.air === 'ANA' && document.querySelector('#acHead h2').textContent === 'JA873A'"))
    check('ページのエラーなし（いろいろな機体）', not [e for e in errs if e != 'Event'], errs); await c.close()
async def fall(b, port):
    c, pg, errs = await page(b, port, 390, 844, fail=('plane_outlook', 'reg_week'), night=True)
    await pg.evaluate("openAircraft('JA14XJ', { type:'A359', air:'JL' })"); await waitf(pg, "/読み込めませんでした/.test(document.querySelector('#acPast').innerText)"); await waitf(pg, "/JL501/.test(document.querySelector('#acNext').innerText)")
    check('移行の前（plane_outlook がない）は今の予想・記録が読めないときはそう書く', True); await waitf(pg, READY)
    check('記録が読めなくても、開いた便の機種と会社で3D', await pg.evaluate("ACV.air === 'JAL'")); await shot(pg, '4-night'); await c.close()
async def main():
    port = serve()
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'])
        await asyncio.gather(size(b, port, 390, 844), size(b, port, 375, 667), rest(b, port), fall(b, port)); await b.close()
    print('NG の数', len(fails), fails); sys.exit(1 if fails else 0)
asyncio.run(main())
