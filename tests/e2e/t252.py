import os, sys, json, shutil, asyncio, threading, functools, http.server
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 欠航・ダイバートに理由を添える（12/7 本人「欠航やダイバートに『雪のため』『強風のため』のような理由を添えたい」・画面案 docs/design/flight-reason・本人が A＋B＋C を選んだ）
#   A 空港ページの発着一覧：欠航・ダイバート・引き返し（とその可能性）の便は理由の札（押すと航空会社の文）。ダイバートは「到着済み」でなく「ダイバート」。遅れだけの便は今の文のまま
#   B 遅れ・欠航・ダイバートのお知らせ：大まかなタグ（天候）の代わりに「雪のため」
#   C 羽田の3D：押した機体のカード・追っている機体の上の札・下の一覧に理由の札（景色の中の名札には出さない）
#   文は 12/7 の本番（ODPT）の言い回しをもとにした作り物。偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'flwhy')
SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-flight-reason'); os.makedirs(SHOTS, exist_ok=True)
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js')
sys.path.insert(0, HERE); from three_local import ensure_three; HAS3 = ensure_three(THREE)
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
shutil.rmtree(WORK, ignore_errors=True); shutil.copytree(WEB, WORK)
open(os.path.join(WORK, 'config.js'), 'w').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK)); PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
now = datetime.now(timezone.utc); iso = lambda s: (now + timedelta(seconds=s)).isoformat()
jst = lambda m: (now + timedelta(hours=9, minutes=m)).strftime('%H:%M')
def row(no, place, m, kind, note=None, new=None, term='T1'): return {'time': jst(m), 'newTime': new, 'place': place, 'airline': no[:2], 'no': no, 'term': term, 'kind': kind, 'gate': None, 'note': note, 'ac': None}
FL = {'arr': [row('JL564', 'MMB', -10, 'divert', '女満別空港の降雪のため新千歳空港に着陸しました。'), row('NH24', 'ITM', 5, 'ok')],
      'dep': [row('NH59', 'CTS', 10, 'cancel', '降雪のため欠航となりました。', term='T2'),
              row('JL551', 'AKJ', 15, 'cancel', '強風のため欠航が決定しました。'),
              row('JL487', 'TAK', 20, 'late', '高松空港 視界不良のため引き返すことがあります。', new=jst(55)),
              row('NH29', 'ITM', 30, 'late', '使用する飛行機の到着遅れのため出発が遅れます。', new=jst(50), term='T2'),
              row('JL315', 'FUK', 40, 'ok')]}
NOWD = {'at': iso(-20), 'weather': {'time': iso(-600), 'wdir': 350, 'wspd': 22, 'wgst': 34, 'vis_m': 3000, 'vis_plus': False, 'sky': '雪', 'ceil_ft': 1200}, 'taf': None, 'flights': FL}
ALERTS = [{'kind': 'cancel', 'flight': 'NH59', 'dep': 'HND', 'arr': 'CTS', 'at': iso(-600), 'message': 'NH59（羽田→新千歳）は、欠航です（航空会社の運航情報。降雪のため欠航となりました。）'},
          {'kind': 'return', 'flight': 'NH639', 'dep': 'HND', 'arr': 'KMJ', 'at': iso(-300), 'message': 'NH639（羽田→熊本）は、羽田へ引き返しました（航空会社の運航情報。雷のため東京(羽田)空港へ引き返しました。）'},
          {'kind': 'delay_dep', 'flight': 'JL123', 'dep': 'HND', 'arr': 'ITM', 'at': iso(-200), 'message': 'JL123（羽田→伊丹）は、出発が約30分遅れる見込みです（定刻 10:00 → 変更後 10:30・航空会社の運航情報。使用する飛行機の到着遅れのため出発に遅延が生じています。）'}]
def pl(i, cs, lat, lon, alt, kt, hdg, fpm, ph, dist, typ, reg): return {'id': i, 'callsign': cs, 'lat': lat, 'lon': lon, 'alt_ft': alt, 'kt': kt, 'hdg': hdg, 'fpm': fpm, 'phase': ph, 'dist_km': dist, 'type': typ, 'reg': reg, 'trail': []}
PLANES = [pl('a1', 'ANA639', 35.50, 139.86, 3800, 200, 320, -700, 'arr', 9, 'B788', 'JA801A'),
          pl('a2', 'JAL487', 35.585, 139.756, 2600, 190, 337, 2200, 'dep', 4, 'B738', 'JA301J'),
          pl('a3', 'JAL318', 35.512, 139.834, 1300, 145, 337, -700, 'arr', 6, 'A359', 'JA01XJ')]
NEW = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.swipe','1');"
async def ctx(b, h=844, scale=2):
    c = await b.new_context(viewport={'width': 390, 'height': h}, device_scale_factor=scale, timezone_id='Asia/Tokyo', bypass_csp=True)
    await c.add_init_script(NEW + "Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });")
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cdn.jsdelivr.net/npm/three@**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    async def fn(r):
        u = r.request.url; name = u.split('?')[0].rsplit('/', 1)[-1]
        body = NOWD if name == 'airport-now' else {'iata': 'HND', 'at': iso(-30), 'source': 'adsb.lol', 'planes': PLANES} if name == 'airport-traffic' else ALERTS if name == 'flight_alerts' else ({} if '/functions/' in u else [])
        await r.fulfill(body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/functions/v1/**', fn); await c.route('https://fake.supabase.co/rest/**', fn)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(600)
    return c, pg, errs
async def main():
    allerr = []
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        # ---- A・B 空港ページ ----
        c, pg, errs = await ctx(b, 1400)
        await pg.evaluate("openAirport(IATA.HND.id)"); await pg.wait_for_timeout(1500)
        await pg.click('#dAirport [data-now-dir="dep"]'); await pg.wait_for_timeout(400)
        r = await pg.evaluate("""[...document.querySelectorAll('#dAirport .flist li')].map(li => ({ no: li.querySelector('.pl span').textContent, why: (li.querySelector('.fwhy summary') || {}).textContent || null, maybe: !!li.querySelector('.fwhy.maybe'), note: (li.querySelector('.fnote') || {}).textContent || null, st: li.querySelector('.fst').textContent }))""")
        d = {x['no'].split('・')[0]: x for x in r}
        check('A 欠航：雪のため・強風のため', d.get('NH 59', {}).get('why') == '雪のため' and d.get('JL 551', {}).get('why') == '強風のため', r)
        check('A 引き返す可能性：黄色の札「視界不良で引き返すことも」', d.get('JL 487', {}).get('why') == '視界不良で引き返すことも' and d['JL 487']['maybe'], d.get('JL 487'))
        check('A 遅れだけの便は今までどおり文のまま（札にしない）', d.get('NH 29', {}).get('why') is None and '到着遅れ' in (d.get('NH 29', {}).get('note') or ''), d.get('NH 29'))
        check('A 理由のない便は何も出さない', d.get('JL 315', {}).get('why') is None and d['JL 315']['note'] is None, d.get('JL 315'))
        await pg.click('#dAirport .fwhy summary >> nth=0'); await pg.wait_for_timeout(200)
        check('A 札を押すと航空会社の文がそのまま開く', '降雪のため欠航となりました。' in await pg.inner_text('#dAirport .fwhy[open]'))
        el = pg.locator('#dAirport .flist'); await el.scroll_into_view_if_needed(); await el.screenshot(path=os.path.join(SHOTS, 'a-dep.png'))
        await pg.click('#dAirport [data-now-dir="arr"]'); await pg.wait_for_timeout(400)
        t = await pg.inner_text('#dAirport .flist li >> nth=0')
        check('A ダイバート：状態は「ダイバート」・雪のため・新千歳に着陸', 'ダイバート' in t and '雪のため' in t and '新千歳に着陸' in t and '到着済み' not in t, t)
        await pg.locator('#dAirport .flist').screenshot(path=os.path.join(SHOTS, 'a-arr.png'))
        fw = pg.locator('#dAirport .fwlist')
        if await fw.count():
            txt = await fw.inner_text()
            check('B お知らせ：欠航は「雪のため」・引き返しは「雷のため」（「天候」のタグは出さない）', '雪のため' in txt and '雷のため' in txt and '天候' not in txt.replace('原文', ''), txt[:300])
            check('B 遅れのお知らせは今までどおり（前の便の遅れ）', '前の便の遅れ' in txt)
            await fw.scroll_into_view_if_needed(); await fw.screenshot(path=os.path.join(SHOTS, 'b-alerts.png'))
        else: check('B お知らせが空港ページに出る', False)
        allerr += errs; await c.close()
        # ---- C 羽田の3D ----
        if not HAS3: print('three.js がないので 3D は飛ばす')
        else:
            c, pg, errs = await ctx(b, 844)
            await pg.evaluate("a3Night = () => 'day'")
            await pg.evaluate("openAirport(IATA.HND.id)"); await pg.wait_for_timeout(800)
            await pg.click('#dAirport .a3pill [data-ap3d]')
            await pg.wait_for_function("(() => { const l = document.getElementById('a3Load'); return !!l && l.hidden; })()", timeout=60000)
            await pg.evaluate("a3Poll()"); await pg.wait_for_timeout(2500)
            r = await pg.evaluate("""(() => ({ a1: a3Why(A3.objs.get('a1').p), a2: a3Why(A3.objs.get('a2').p), a3: a3Why(A3.objs.get('a3').p), list: [...document.querySelectorAll('#a3Sheet .a3why')].map(e => e.textContent), tags: [...document.querySelectorAll('#a3Labels .a3why')].length }))()""")
            check('C 引き返した NH639（お知らせから）は「雷のため」・JL487 は「視界不良で引き返すことも」・ほかはなし', r['a1'] and r['a1']['why'] == '雷のため' and r['a2'] and r['a2']['why'] == '視界不良で引き返すことも' and r['a3'] is None, r)
            check('C 下の一覧に札・景色の中の名札には出さない', sorted(r['list']) == sorted(['雷のため', '視界不良で引き返すことも']) and r['tags'] == 0, r)
            await pg.screenshot(path=os.path.join(SHOTS, 'c-list.png'))
            await pg.evaluate("id => a3Select(id, false)", 'a1'); await pg.wait_for_timeout(800)
            check('C 押した機体のカードに札', '雷のため' in await pg.inner_text('#a3Sheet'))
            await pg.screenshot(path=os.path.join(SHOTS, 'c-card.png'))
            await pg.evaluate("id => a3Select(id, true)", 'a2'); await pg.wait_for_timeout(1200)
            t = await pg.evaluate("(document.getElementById('a3Ban') || {}).textContent || ''")
            check('C 追っている機体の上の札にも', '視界不良で引き返すことも' in t, t)
            await pg.screenshot(path=os.path.join(SHOTS, 'c-follow.png'))
            allerr += errs; await c.close()
        await b.close()
    check('JS のエラーなし', not allerr, allerr[:3])
asyncio.run(main())
srv.shutdown()
print('fails', fails)
sys.exit(1 if fails else 0)
