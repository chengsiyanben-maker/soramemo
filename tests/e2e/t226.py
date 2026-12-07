import math, os, sys, json, shutil, asyncio, threading, functools, http.server
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 羽田の3D の「自由」を地図アプリ（Google マップ・Apple のマップ）と同じ操作に（12/7 本人「いつも使っているのがいい」→「地図アプリと同じ」・checkin/a3-mapgesture）
#   1 1本指でなぞる＝ずらす（押した地面が指に付いてくる・向きは変わらない）  2 2本指でつまむ＝指の間へ寄る（真ん中の地面は動かない）
#   3 2本指をひねる＝回す（10度ひねってから。つまむだけでは回らない）  4 2本指をそろえて上下＝傾ける
#   5 2回たたく＝そこへ寄る・2本指で1回たたく＝離れる  6 指を離すと少し滑って止まる（動きを減らす設定では滑らない）
#   7 右上の方位の針（赤い先が北）・押すと北が上・真上に近い見下ろし。追う・立つ・飛ぶでは出さない  8 はじめての案内  9 写真（昼・夜・375）
#   偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'a3-mapgesture')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from three_local import ensure_three; ensure_three(THREE)   # 自分で用意する（t142 に頼らない・11/26 test-steady）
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
now = datetime.now(timezone.utc); iso = lambda s: (now + timedelta(seconds=s)).isoformat()
def pl(i, cs, lat, lon, alt, kt, hdg, fpm, ph, dist, typ, reg): return {'id': i, 'callsign': cs, 'lat': lat, 'lon': lon, 'alt_ft': alt, 'kt': kt, 'hdg': hdg, 'fpm': fpm, 'phase': ph, 'dist_km': dist, 'type': typ, 'reg': reg, 'trail': []}
AIR = [pl('a1', 'JAL318', 35.512, 139.8340, 1300, 145, 337, -700, 'arr', 6, 'A359', 'JA01XJ'), pl('a2', 'ANA59', 35.585, 139.7560, 2600, 190, 337, 2200, 'dep', 4, 'B789', 'JA871A'),
       pl('a3', 'ANA36', 35.470, 139.880, 3500, 200, 320, -800, 'arr', 13, 'B78X', 'JA933A'), pl('a8', 'ANA12', 35.430, 139.950, 5200, 220, 320, -900, 'arr', 20, 'B77W', 'JA781A')]
GROUND = [{'id': 'g0', 'callsign': 'JAL98', 'lat': 35.54807, 'lon': 139.77256, 'hdg': 240, 'kt': 10, 'type': 'B789', 'reg': 'JA877J', 'moving': True}]
DROP = set()   # 偽のサーバーから外す機体（「機体が消えた」の確かめ用。20秒ごとの読み直しで戻らないように）
NOWD = {'at': iso(-20), 'weather': {'time': iso(-600), 'wdir': 170, 'wspd': 14, 'wgst': None, 'vis_m': 10000, 'vis_plus': True, 'sky': '晴れ', 'ceil_ft': None}, 'taf': None, 'flights': {'arr': [], 'dep': []}}
NEW = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.swipe','1');"
async def open3d(b, port, sky='day', w=390, h=844, guide=False):
    DROP.clear()
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1, timezone_id='Asia/Tokyo', bypass_csp=True)
    await c.add_init_script(NEW + "Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });" + ("window.A3_GUIDE = true;" if guide else ""))
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cdn.jsdelivr.net/npm/three@**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    async def fn(r):
        name = r.request.url.split('/functions/v1/')[1].split('?')[0]
        body = {'iata': 'HND', 'at': iso(-30), 'source': 'adsb.lol', 'planes': [q for q in AIR if q['id'] not in DROP], 'ground': GROUND} if name == 'airport-traffic' else NOWD if name == 'airport-now' else {}
        await r.fulfill(body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/functions/v1/**', fn)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto(f'http://127.0.0.1:{port}/index.html')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(600)
    if sky == 'night': await pg.evaluate("document.documentElement.dataset.night = 'on'")
    await pg.evaluate("s => { a3Night = () => s; }", sky)
    await pg.evaluate("openAirport(IATA.HND.id)"); await pg.wait_for_timeout(600)
    await pg.click('#dAirport .a3pill [data-ap3d]')
    await pg.wait_for_function("(() => { const l = document.getElementById('a3Load'); return !!l && l.hidden; })()", timeout=40000)
    await pg.evaluate("a3Poll()"); await pg.wait_for_timeout(1500)
    return c, pg, errs
SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-a3-mapgesture'); os.makedirs(SHOTS, exist_ok=True)
# 指の動き（1こま 16ms ずつ。本物の指の速さに近く）：pts＝指ごとの [始め, 終わり]。n こまで動かし、wait ms 置いてから離す
GEST = """async ([a, b, n, wait]) => { const cv = document.getElementById('a3Cv'), sl = ms => new Promise(r => setTimeout(r, ms));
  const ev = (t, id, x, y) => cv.dispatchEvent(new PointerEvent(t, { pointerId:id, clientX:x, clientY:y, bubbles:true, pointerType:'touch', isPrimary:id === 1 }));
  for(let i = 0; i < a.length; i++) ev('pointerdown', i + 1, a[i][0], a[i][1]);
  for(let k = 1; k <= n; k++){ for(let i = 0; i < a.length; i++) ev('pointermove', i + 1, a[i][0] + (b[i][0] - a[i][0]) * k / n, a[i][1] + (b[i][1] - a[i][1]) * k / n); await sl(16); }
  await sl(wait); for(let i = 0; i < a.length; i++) ev('pointerup', i + 1, b[i][0], b[i][1]); }"""
TAP = """async ([pts]) => { const cv = document.getElementById('a3Cv'); const ev = (t, id, x, y) => cv.dispatchEvent(new PointerEvent(t, { pointerId:id, clientX:x, clientY:y, bubbles:true, pointerType:'touch', isPrimary:id === 1 }));
  pts.forEach((p, i) => ev('pointerdown', i + 1, p[0], p[1])); pts.forEach((p, i) => ev('pointerup', i + 1, p[0], p[1])); }"""   # すぐ離す（画面のないソフトの描画は1こまが遅く、待つと「たたく」の時間を超える）
FAST = """([a, b]) => { const cv = document.getElementById('a3Cv'); const ev = (t, x, y) => cv.dispatchEvent(new PointerEvent(t, { pointerId:1, clientX:x, clientY:y, bubbles:true, pointerType:'touch', isPrimary:true }));
  ev('pointerdown', a[0], a[1]); for(let k = 1; k <= 6; k++) ev('pointermove', a[0] + (b[0] - a[0]) * k / 6, a[1] + (b[1] - a[1]) * k / 6); ev('pointerup', b[0], b[1]); }"""   # 速くなぞって離す（同じ理由で、待たずに続けて送る）
DBL = """async ([x, y]) => { const cv = document.getElementById('a3Cv'), sl = ms => new Promise(r => setTimeout(r, ms)); const ev = (t, x, y) => cv.dispatchEvent(new PointerEvent(t, { pointerId:1, clientX:x, clientY:y, bubbles:true, pointerType:'touch', isPrimary:true }));
  ev('pointerdown', x, y); await sl(40); ev('pointerup', x, y); await sl(60); ev('pointerdown', x + 2, y + 1); await sl(40); ev('pointerup', x + 2, y + 1); }"""
GROUND = "([x, y]) => { const st = $('a3Stage').getBoundingClientRect(); const g = a3GroundRay(x - st.left, y - st.top); return g; }"
ORB = "(() => { const o = a3Orb(); return { tx: o.tx, tz: o.tz, d: o.d, p: o.p, yaw: A3.yaw }; })()"
async def gest(pg, a, b, n=12, wait=120): await pg.evaluate(GEST, [a, b, n, wait]); await pg.evaluate("A3.fling = null; A3.zAnim = null"); await pg.wait_for_timeout(150)
async def reset(pg): await pg.evaluate("(() => { a3Home(); const o = a3Orb(); o.d = 3000; o.p = 0.7; o.tx = 0; o.tz = 0; A3.yaw = 0.4; A3.orbMoved = true; A3.fling = null; A3.dirty = true; a3Aux(); })()"); await pg.wait_for_timeout(300)
dist = lambda a, b: math.hypot(a[0] - b[0], a[1] - b[1])
async def main():
    if not os.path.exists(THREE): print('three.js がないので飛ばす'); sys.exit(1)
    port = serve(); allerr = []
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        c, pg, errs = await open3d(b, port, 'day', 390, 844, guide=True)
        txt = await pg.evaluate("$('a3Guide').innerText")
        check('8 はじめての案内：地図アプリと同じ・ずらす（1本指）・寄る離れる（つまむ）・回す（ひねる）・傾ける・2回たたく・針', all(k in txt for k in ('地図アプリと同じ', 'ずらす', '1本指でなぞる', '寄る・離れる', '回す', '2本指をひねる', '傾ける', '2回たたく', 'N')), txt)
        await pg.wait_for_timeout(600); await pg.screenshot(path=os.path.join(SHOTS, '1-guide-day-390.png'))
        await pg.click('[data-a3-guide-ok]'); await pg.wait_for_timeout(300)
        chip = await pg.evaluate("$('a3Chips').innerText")
        check('8 はじめの札も新しい操作（1本指でずらす・2本指で寄る・回す）', '1本指でずらす' in chip and '1本指で回す' not in chip, chip)
        # 1 ずらす
        await reset(pg); o0 = await pg.evaluate(ORB); g0 = await pg.evaluate(GROUND, [150, 420])
        await gest(pg, [[150, 420]], [[260, 360]]); o1 = await pg.evaluate(ORB); g1 = await pg.evaluate(GROUND, [260, 360])
        check('1 1本指でなぞる＝ずらす：押した地面が指の下に付いてくる（10m 以内）・向きと距離は同じ', g0 and g1 and dist(g0, g1) < 10 and abs(o1['yaw'] - o0['yaw']) < 1e-6 and abs(o1['d'] - o0['d']) < 1 and dist([o0['tx'], o0['tz']], [o1['tx'], o1['tz']]) > 50, (g0, g1, o0, o1))
        # 2 つまむ（指の間へ寄る）
        await reset(pg); o0 = await pg.evaluate(ORB); g0 = await pg.evaluate(GROUND, [250, 420])
        await gest(pg, [[200, 420], [300, 420]], [[150, 420], [350, 420]]); o1 = await pg.evaluate(ORB); g1 = await pg.evaluate(GROUND, [250, 420])
        check('2 2本指で広げる＝寄る（距離が半分くらい）・2本指の真ん中の地面は動かない（15m 以内）・向きは同じ', o1['d'] < o0['d'] * .6 and g0 and g1 and dist(g0, g1) < 15 and abs(o1['yaw'] - o0['yaw']) < 1e-6, (o0, o1, g0, g1))
        # 3 ひねる
        await reset(pg); o0 = await pg.evaluate(ORB)
        cx, cy, r = 195, 420, 70; A = lambda deg: [[cx - r * math.cos(math.radians(deg)), cy - r * math.sin(math.radians(deg))], [cx + r * math.cos(math.radians(deg)), cy + r * math.sin(math.radians(deg))]]
        pts = [A(d) for d in range(0, 41, 4)]
        await pg.evaluate("""async (P) => { const cv = document.getElementById('a3Cv'), sl = ms => new Promise(r => setTimeout(r, ms)); const ev = (t, id, x, y) => cv.dispatchEvent(new PointerEvent(t, { pointerId:id, clientX:x, clientY:y, bubbles:true, pointerType:'touch', isPrimary:id === 1 }));
          P[0].forEach((q, i) => ev('pointerdown', i + 1, q[0], q[1])); for(const f of P.slice(1)){ f.forEach((q, i) => ev('pointermove', i + 1, q[0], q[1])); await sl(16); } await sl(100); P[P.length - 1].forEach((q, i) => ev('pointerup', i + 1, q[0], q[1])); }""", pts)
        await pg.wait_for_timeout(200); o1 = await pg.evaluate(ORB); dy = math.degrees(o1['yaw'] - o0['yaw'])
        check('3 2本指を右回りに40度ひねる＝回す（はじめの10度は回らないので 約30度）・距離はほぼ同じ', 22 < abs(dy) < 38 and abs(o1['d'] - o0['d']) < o0['d'] * .05, (round(dy, 1), o0['d'], o1['d']))
        # 回す向き：右回りにひねると北（の印）も右回りに回る
        n0 = await pg.evaluate("(() => { a3Compass(); return parseFloat(getComputedStyle(document.querySelector('[data-a3-north]')).getPropertyValue('--r')); })()")
        await reset(pg); await pg.wait_for_timeout(200)
        n1 = await pg.evaluate("(() => { a3Compass(); return parseFloat(getComputedStyle(document.querySelector('[data-a3-north]')).getPropertyValue('--r')); })()")
        check('3 右回りにひねると景色（北の針）も右回りに回る', ((n0 - n1 + 540) % 360) - 180 > 15, (n1, n0))
        await reset(pg); o0 = await pg.evaluate(ORB)
        await gest(pg, [[150, 420], [240, 425]], [[110, 418], [280, 427]]); o1 = await pg.evaluate(ORB)
        check('3 つまむだけ（少しのずれ）では回らない', abs(o1['yaw'] - o0['yaw']) < 1e-6, (o0['yaw'], o1['yaw']))
        # 4 傾ける
        await reset(pg); o0 = await pg.evaluate(ORB)
        await gest(pg, [[140, 420], [250, 420]], [[140, 500], [250, 500]]); o1 = await pg.evaluate(ORB)
        check('4 2本指をそろえて下へ＝傾く（見下ろしが変わる）・距離は同じ', abs(o1['p'] - o0['p']) > .15 and abs(o1['d'] - o0['d']) < 1, (o0, o1))
        # 5 2回たたく・2本指で1回たたく
        await reset(pg); o0 = await pg.evaluate(ORB); g0 = await pg.evaluate(GROUND, [250, 450])
        await pg.evaluate(DBL, [250, 450]); await pg.wait_for_timeout(700)
        o1 = await pg.evaluate(ORB); g1 = await pg.evaluate(GROUND, [250, 450])
        check('5 2回たたく＝そこへ寄る（距離が半分・たたいた所の地面は指の下に残る）', abs(o1['d'] - o0['d'] / 2) < o0['d'] * .08 and g0 and g1 and dist(g0, g1) < 20, (o0['d'], o1['d'], g0, g1))
        await pg.evaluate(TAP, [[[160, 450], [260, 450]]]); await pg.wait_for_timeout(700); o2 = await pg.evaluate(ORB)
        check('5 2本指で1回たたく＝離れる（距離が倍）', abs(o2['d'] - o1['d'] * 2) < o1['d'] * .1, (o1['d'], o2['d']))
        await reset(pg); o0 = await pg.evaluate(ORB); await pg.evaluate(TAP, [[[250, 450]]]); await pg.wait_for_timeout(700); o1 = await pg.evaluate(ORB)
        check('5 1回たたくだけでは寄らない（機体を押すのは前のまま）', abs(o1['d'] - o0['d']) < 1, (o0['d'], o1['d']))
        # 6 滑る
        await reset(pg); await pg.evaluate(FAST, [[120, 450], [300, 450]]); o1 = await pg.evaluate(ORB); fl = await pg.evaluate("!!A3.fling")
        await pg.wait_for_timeout(4000); o2 = await pg.evaluate(ORB); fl2 = await pg.evaluate("!!A3.fling")
        check('6 速くなぞって離すと少し滑ってから止まる', fl and dist([o1['tx'], o1['tz']], [o2['tx'], o2['tz']]) > 20 and not fl2, (fl, fl2, o1, o2))
        await reset(pg); await pg.evaluate(GEST, [[[120, 450]], [[300, 450]], 12, 300]); fl = await pg.evaluate("!!A3.fling")
        check('6 止めてから離したら滑らない', not fl, fl)
        # 7 方位の針
        await reset(pg); await pg.evaluate("A3.yaw = Math.PI; A3.dirty = true"); await pg.wait_for_timeout(300)
        r0 = await pg.evaluate("(() => { a3Compass(); return parseFloat(getComputedStyle(document.querySelector('[data-a3-north]')).getPropertyValue('--r')); })()")
        check('7 北が上の向きでは針はまっすぐ上（±3度）', abs(r0) < 3, r0)
        await reset(pg); await pg.wait_for_timeout(300); await pg.screenshot(path=os.path.join(SHOTS, '2-compass-day-390.png'))
        await pg.click('[data-a3-north]'); await pg.wait_for_timeout(900)
        o1 = await pg.evaluate(ORB); r1 = await pg.evaluate("(() => { a3Compass(); return parseFloat(getComputedStyle(document.querySelector('[data-a3-north]')).getPropertyValue('--r')); })()")
        check('7 針を押すと北が上（針がまっすぐ上）・真上に近い見下ろし', abs(r1) < 3 and o1['p'] > math.radians(80), (r1, o1))
        await pg.screenshot(path=os.path.join(SHOTS, '3-north-up-day-390.png'))
        sz = await pg.evaluate("(() => { const r = document.querySelector('[data-a3-north]').getBoundingClientRect(); return [r.width, r.height, document.querySelector('[data-a3-north]').getAttribute('aria-label')]; })()")
        check('7 針は 44px の丸いボタン・読み上げは「北を上にする」', sz[0] >= 44 and sz[1] >= 44 and sz[2] == '北を上にする', sz)
        await pg.click('[data-a3-mode="stand"]'); await pg.wait_for_timeout(400)
        check('7 立つでは針を出さない', not await pg.evaluate("!!document.querySelector('[data-a3-north]')"))
        await pg.click('[data-a3-mode="free"]'); await pg.wait_for_timeout(400)
        check('7 自由に戻ると針が出る', await pg.evaluate("!!document.querySelector('[data-a3-north]')"))
        allerr += errs; await c.close()
        # 動きを減らす設定：滑らない
        c = await b.new_context(viewport={'width': 390, 'height': 844}, reduced_motion='reduce'); await c.close()
        c, pg, errs = await open3d(b, port, 'day', 390, 844)
        await pg.emulate_media(reduced_motion='reduce'); await reset(pg)
        await pg.evaluate(FAST, [[120, 450], [300, 450]]); fl = await pg.evaluate("!!A3.fling")
        check('6 動きを減らす設定では滑らない', not fl, fl)
        allerr += errs; await c.close()
        # 9 夜・375
        c, pg, errs = await open3d(b, port, 'night', 390, 844, guide=True); await pg.wait_for_timeout(600)
        await pg.screenshot(path=os.path.join(SHOTS, '4-guide-night-390.png')); await pg.click('[data-a3-guide-ok]'); await reset(pg); await pg.wait_for_timeout(500)
        await pg.screenshot(path=os.path.join(SHOTS, '5-compass-night-390.png')); allerr += errs; await c.close()
        c, pg, errs = await open3d(b, port, 'day', 375, 667, guide=True); await pg.wait_for_timeout(600)
        over = await pg.evaluate("(() => { const g = $('a3Guide').getBoundingClientRect(), m = $('a3Modes').getBoundingClientRect(); return [g.bottom <= m.top, g.right <= innerWidth]; })()")
        check('9 375×667：案内が下のボタンにかからない・はみ出さない', all(over), over)
        await pg.screenshot(path=os.path.join(SHOTS, '6-guide-day-375.png')); allerr += errs; await c.close()
        await b.close()
    print('JS のエラー', allerr)
    if allerr: fails.append('JS のエラー')
    print('全部成功' if not fails else 'errors ' + str(fails))
    sys.exit(1 if fails else 0)
asyncio.run(main())
