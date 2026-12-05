import os, sys, json, shutil, asyncio, threading, functools, http.server, subprocess
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 羽田の3D をもっと本物らしく（PM 12/5 22時55分・本人 OK・checkin/hnd3d-real）
#   1 車輪を地面に（滑走路・誘導路・駐機場の面の上）  2 離陸の機首上げ（Vr を超えて約3秒・主脚を軸に）  3 接地の沈み込みと約3秒で前輪を下ろす
#   4 脚の出し入れ（離陸後 500ft でしまう・1,000ft より下で出す）  5 旋回の傾きは 25度まで・地上は傾けない  6 夜の尾翼は会社の色がうっすら
#   7 追っている機体の上のカードに、ほかの機体の札が隠れない  8 写真（昼と夜：地上の横・離陸の機首上げ・着陸）と離陸の動画（10秒）
#   作り物の動き（SIM）で a3Planes を差し替える。偽のサーバーを使う。本物の Supabase には接続しない
#   土台（サーバー・開き方）は t218 を写した
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'hnd3d-real')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-hnd3d-real')
sys.path.insert(0, HERE); from three_local import ensure_three; ensure_three(THREE)
MESHOPT = os.path.join(BASE, 'meshopt_decoder-0.160.0.module.js')
def ensure_meshopt():
    if os.path.exists(MESHOPT) and os.path.getsize(MESHOPT) > 10000: return True
    import urllib.request
    try:
        with urllib.request.urlopen('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', timeout=30) as r: d = r.read()
        open(MESHOPT + '.part', 'wb').write(d); os.replace(MESHOPT + '.part', MESHOPT); return True
    except Exception as e: print('meshopt の部品を取れない:', e); return False
ensure_meshopt()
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
NOWD = {'at': iso(-20), 'weather': {'time': iso(-600), 'wdir': 170, 'wspd': 14, 'wgst': None, 'vis_m': 10000, 'vis_plus': True, 'sky': '晴れ', 'ceil_ft': None}, 'taf': None, 'flights': {'arr': [], 'dep': []}}
NEW = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.swipe','1'); localStorage.setItem('soramemo_a3_guide','1');"
async def waitf(pg, expr, timeout=40000):   # wait_for_function は文字を eval で動かすので、CSP を外さないページでは使えない。evaluate で見に行く
    t = 0
    while t < timeout:
        try:
            if await pg.evaluate(expr): return
        except Exception: pass
        await pg.wait_for_timeout(200); t += 200
    raise TimeoutError(expr)
async def open3d(b, port, sky='day', w=390, h=844, rm='no-preference', video=None, csp=True, noglb=False, phys=True, init=''):
    kw = {'record_video_dir': video, 'record_video_size': {'width': w, 'height': h}} if video else {}
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1, timezone_id='Asia/Tokyo', bypass_csp=csp, reduced_motion=rm, **kw)
    await c.add_init_script(NEW + "Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });" + init)
    if not phys: await c.route('**/vendor/rapier/**', lambda r: r.fulfill(status=404, body='no'))   # 物理が読めないとき（今の計算で動く）
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cdn.jsdelivr.net/npm/three@**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    async def fn(r):
        name = r.request.url.split('/functions/v1/')[1].split('?')[0]
        body = {'iata': 'HND', 'at': iso(-30), 'source': 'adsb.lol', 'planes': [], 'ground': []} if name == 'airport-traffic' else NOWD if name == 'airport-now' else {}
        await r.fulfill(body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/functions/v1/**', fn)
    await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', lambda r: r.fulfill(path=MESHOPT, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    if noglb: await c.route('**/3d/planes/lo/*.glb', lambda r: r.fulfill(status=404, body='no'))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); glbs = []
    pg.on('request', lambda r: glbs.append(r.url.split('/')[-1]) if '/3d/planes/' in r.url else None); pg.glbs = glbs
    raps = []; pg.on('request', lambda r: raps.append(r.url) if '/vendor/rapier/' in r.url else None); pg.raps = raps
    await pg.goto(f'http://127.0.0.1:{port}/index.html')
    await waitf(pg, 'document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(600)
    if sky == 'night': await pg.evaluate("document.documentElement.dataset.night = 'on'")
    await pg.evaluate("s => { a3Night = () => s; window.A3_QLOCK = 1; }", sky)
    await pg.evaluate("openAirport(IATA.HND.id)"); await pg.wait_for_timeout(600)
    await pg.click('#dAirport .a3pill [data-ap3d]')
    await waitf(pg, "(() => { const l = document.getElementById('a3Load'); return !!l && l.hidden; })()", timeout=40000)
    await waitf(pg, "!!(A3 && A3.shape)", timeout=20000)
    await pg.evaluate(SIM); await pg.wait_for_timeout(2500)
    if not noglb: await waitf(pg, "Object.values(A3_GLB_RAW).every(r => r.st !== 'load')", timeout=40000)
    await waitf(pg, "A3.lite || (A3.physSt && A3.physSt !== 'load')", timeout=40000)
    await pg.wait_for_timeout(800)
    return c, pg, errs

# 作り物の動き：時計（__CLK）を進めると、その時刻の機体を返す。Date.now も __CLK にする（動画を1こまずつ撮るため）
#   dep：34R の端から 2.2m/s² で加速し、Vr から4秒で浮いて 2,500ft/分で上がる（B788 ANA）
#   arr：34L に 3度で降り、接地して 2.5m/s² で減速（B738 JAL）
#   gnd：誘導路の上で止まっている（B789 ANA）・aside：上のカードの裏に来るよう追う機体の前の上空（A21N・500m）
SIM = r"""(() => {
  const M = 110574, ml = 111320 * Math.cos(35.55 * D2R), KT = 0.5144, FT = 0.3048;
  const real = Date.now.bind(Date); window.__CLK = real(); Date.now = () => window.__CLK; window.__TICK = setInterval(() => { if(!window.__HOLD) window.__CLK += 50; }, 50);
  const R = (a, b) => HND_RWY.find(r => r[0] === a || r[4] === a) || HND_RWY.find(r => r[0] === b || r[4] === b);
  const ends = (rw, name) => rw[0] === name ? [[rw[1], rw[2]], [rw[5], rw[6]]] : [[rw[5], rw[6]], [rw[1], rw[2]]];
  const [d0, d1] = ends(R('34R', '34L'), R('34R', '34L')[0] === '34R' || R('34R', '34L')[4] === '34R' ? '34R' : '34L');
  const [a0, a1] = ends(R('34L', '34R'), R('34L', '34R')[0] === '34L' || R('34L', '34R')[4] === '34L' ? '34L' : '34R');
  const brg = (p, q) => (Math.atan2((q[1] - p[1]) * ml, (q[0] - p[0]) * M) / D2R + 360) % 360;
  const at = (p, h, d) => [p[0] + Math.cos(h * D2R) * d / M, p[1] + Math.sin(h * D2R) * d / ml];
  const hd = brg(d0, d1), ha = brg(a0, a1);
  const S = window.__S = { t0: window.__CLK, dep: 0, arr: 0 };
  const VR = A3K.vr('B788')[0];
  function dep(t){   // t 秒（滑走のはじめから）
    const a = 2.2, tlo = VR * KT / a + 4, vlo = a * tlo;   // Vr から4秒で浮く
    let s, v, alt = 0, fpm = 0, ground = true;
    if(t <= tlo){ s = a * t * t / 2; v = a * t; }
    else { const u = t - tlo; v = Math.min(175 * KT, vlo + 1.2 * u); s = a * tlo * tlo / 2 + vlo * u + .6 * u * u; fpm = Math.min(2500, u * 900); alt = Math.max(0, (u < 2.78 ? 450 * u * u / 2 / 60 * 2 : 0) + (u >= 2.78 ? 2500 / 60 * (u - 1.39) : 0)); ground = alt <= 0; }
    const [lat, lon] = at(d0, hd, s); return { id: 'dep', callsign: 'ANA684', reg: 'JA788A', type: 'B788', lat, lon, alt_ft: alt, ground: ground && t <= tlo, phase: 'dep', hdg: hd, kt: v / KT, fpm, dist_km: 1, k: { rate: 0, est: null, op: 1, mv: true } };
  }
  function arr(t){   // t 秒（接地まで -t・あとは +t）
    const vap = 140 * KT;
    if(t < 0){ const d = -t * vap, alt = d * Math.tan(3 * D2R) / FT, [lat, lon] = at(a0, ha, -d + 400); return { id: 'arr', callsign: 'JAL110', reg: 'JA331J', type: 'B738', lat, lon, alt_ft: Math.max(1, alt), ground: false, phase: 'arr', hdg: ha, kt: 140, fpm: -740, dist_km: 2, k: { rate: 0, est: null, op: 1, mv: true } }; }
    const v = Math.max(20 * KT, vap - 2.5 * t), s = 400 + vap * t - 1.25 * t * t, [lat, lon] = at(a0, ha, s);
    return { id: 'arr', callsign: 'JAL110', reg: 'JA331J', type: 'B738', lat, lon, alt_ft: 0, ground: true, phase: 'arr', hdg: ha, kt: v / KT, fpm: 0, dist_km: 0, k: { rate: 0, est: null, op: 1, mv: true } };
  }
  const s = A3.tws || [0, 0, 0, -100], ax = s[0], az = s[1], bx = s[2], bz = s[3], mx = (ax + bx) / 2, mz = (az + bz) / 2, th = (Math.atan2(bx - ax, -(bz - az)) / D2R + 360) % 360;
  const gnd = { id: 'gnd', callsign: 'ANA251', type: 'B789', lat: A3_C[0] - mz / M, lon: A3_C[1] + mx / ml, alt_ft: 0, ground: true, phase: 'ground', hdg: th, kt: 0, k: { rate: 0, est: null, op: 1, mv: false } };
  window.__GND = { x: mx, z: mz };
  window.__SIMF = now => { const t = (now - S.t0) / 1000, out = [gnd];
    if(S.depOn) out.push(dep(t - S.dep)); if(S.arrOn) out.push(arr(t - S.arr));
    if(S.aside){ const o = A3.objs.get(A3.sel); if(o){ const p = o.p, h = (p.hdg || 0) * D2R; out.push({ id: 'aside', callsign: '', reg: 'JA78YK', type: 'A21N', lat: p.lat + Math.cos(h) * 1600 / M + Math.cos(h + Math.PI / 2) * 160 / M, lon: p.lon + Math.sin(h) * 1600 / ml + Math.sin(h + Math.PI / 2) * 160 / ml, alt_ft: window.__ASALT || 820, ground: false, phase: 'arr', hdg: p.hdg, kt: 150, fpm: -700, dist_km: 3, k: { rate: 0, est: null, op: 1, mv: true } }); } }
    if(S.many) for(let i = 0; i < 10; i++){ const d = 120 + i * 90 + t * 8; out.push({ ...gnd, id: 'm' + i, callsign: 'JAL' + (300 + i), type: ['B738', 'B788', 'A359', 'B772', 'E190'][i % 5], lat: gnd.lat - Math.cos(th * D2R) * d / M, lon: gnd.lon - Math.sin(th * D2R) * d / ml, kt: 15, k: { rate: 0, est: null, op: 1, mv: true } }); }   // 重さを測る：誘導路を走る10機
    return out; };
  a3Planes = now => window.__SIMF(now);
  A3.snaps = [{ t: window.__CLK, planes: [] }];
  A3.poll && clearInterval(A3.poll); A3.timer && clearInterval(A3.timer); A3.timer = null; a3Poll = async () => {}; A3.dirty = true;
})()"""
# いまの機体の様子：脚のいちばん下の高さ（世界）・地面の面・機首・傾き・脚の倍率
ST = """(id => { const o = A3.objs.get(id); if(!o) return null; const T = A3.THREE, b = new T.Box3(), v = new T.Vector3(); o.g.updateMatrixWorld(true);
  const gh = o.g.getObjectByName('gearHD'); let gy = null, by = null, tail = null; const all = new T.Box3();
  if(gh && gh.visible){ gh.traverse(c => { if(c.isMesh){ b.setFromObject(c, true); gy = gy == null ? b.min.y : Math.min(gy, b.min.y); } }); }
  const hd = o.g.getObjectByName('hd'); if(hd) hd.traverse(c => { if(c.isMesh && c.parent && c.parent.name !== 'gearHD'){ b.setFromObject(c, true); by = by == null ? b.min.y : Math.min(by, b.min.y); } });
  return { kt: Math.round(o.p.kt || 0), alt: Math.round(o.p.alt_ft || 0), gnd: A3K.onGround(o.p), pt: +(o.pt || 0).toFixed(2), bk: +(o.bk || 0).toFixed(2), gr: +(o.gr ?? 1).toFixed(3), gy, by, surf: o.sfy, y: o.g.position.y, rot: o.rotT != null, td: o.tdT != null, hd: !!(hd && hd.visible), glb: hd ? hd.userData.glb : null, ghs: gh ? gh.scale.y : null, ghv: !!(gh && gh.visible), ph: o.ph ? { dy: +o.ph.dy.toFixed(3), pt: +(o.ph.pt / D2R).toFixed(2), rl: +(o.ph.rl / D2R).toFixed(2), comp: +o.ph.comp.toFixed(3) } : null }; })"""
async def adv(pg, sec, step=0.1):   # 作り物の時計を sec 秒進める（1こまずつ描く）
    await pg.evaluate("window.__HOLD = 1")
    n = int(round(sec / step))
    for i in range(n):
        await pg.evaluate("s => { window.__CLK += s * 1000; A3.dirty = true; }", step)
        await pg.wait_for_timeout(35)
    await pg.evaluate("A3.dirty = true"); await pg.wait_for_timeout(60)
async def a3home(pg):   # 地上の機体（gnd）のあたりを近くから
    await pg.evaluate("(() => { a3ToFree && a3ToFree(); A3.orb = { tx: __GND.x, tz: __GND.z, d: 600, p: 0.4 }; A3.orbMoved = true; A3.dirty = true; })()")
async def follow(pg, id, side=0, low=False):   # low＝写真用に低い横から（目の高さ 約6m・約110m 離れて）
    await adv(pg, .2)   # 機体が出てから選ぶ（出る前に選ぶと上のカードが出ない）
    await pg.evaluate("([id, s, low]) => { a3Select(id, true); A3.fside = s; if(low){ A3.fup = .08; A3.fk = .55; } a3Aux(); A3.dirty = true; }", [id, side, low]); await pg.wait_for_timeout(400)
async def main():
    r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'kin', 'a3kin.test.mjs')], capture_output=True, text=True)
    check('0 動きの計算の単体テスト（tests/kin/a3kin.test.mjs）', r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[-300:])
    r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'kin', 'a3glb.test.mjs')], capture_output=True, text=True)
    check('0 glb を読む部品の単体テスト（tests/kin/a3glb.test.mjs）', r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[-300:])
    pj = json.load(open(os.path.join(WEB, '3d', 'planes', 'planes.json'), encoding='utf8'))['機種']
    check('1 planes.json の23機種に gearY（車輪のいちばん下）と脚の位置がある', all(isinstance(v.get('gearY'), (int, float)) and v['gearY'] < 0 and '脚' in v for v in pj.values()), [k for k, v in pj.items() if 'gearY' not in v])
    if not os.path.exists(THREE) or not os.path.exists(MESHOPT): print('three.js か meshopt の部品がないので飛ばす'); sys.exit(1)
    port = serve(); allerr = []; os.makedirs(SHOTS, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        for sky, phys in [('day', True), ('night', True), ('day', False)]:   # 物理あり（昼・夜）と、物理が読めないとき（今の計算）
            c, pg, errs = await open3d(b, port, sky=sky, phys=phys)
            P = '物理' if phys else '計算'; full = (sky == 'day'); shot = phys
            st0 = await pg.evaluate("[A3.physSt, A3.physMs || 0, A3.phys ? A3.phys.n : 0]"); print(sky, P, '物理の状態', st0, pg.raps)
            if phys and sky == 'day':
                check('9 物理エンジン（Rapier）を羽田の3D を開いたあとに自分のサイト（vendor/rapier）から1回だけ読む・面の箱を作る', st0[0] == 'ok' and len(pg.raps) == 1 and '/vendor/rapier/rapier.mjs' in pg.raps[0] and st0[2] > 100, (st0, pg.raps))
            if not phys:
                check('9 物理が読めないときは今の計算で動く（エラーにしない）', st0[0] == 'err' and not errs, (st0, errs))
            await pg.evaluate("(() => { const [x, z] = [__GND.x, __GND.z]; a3ToFree && a3ToFree(); A3.orb = { tx: x, tz: z, d: 300, p: 0.3 }; A3.orbMoved = true; A3.dirty = true; })()"); await adv(pg, 1)
            g = await pg.evaluate(ST, 'gnd'); print(sky, '地上', g)
            if full:
                check('1 誘導路の機体：面の高さは 1.0m（誘導路）', g and abs((g['surf'] or 0) - 1.0) < .01, g and g['surf'])
                check('1 車輪のいちばん下が誘導路の面の上（±8cm）・胴とエンジンは面より上', g and g['gy'] is not None and abs(g['gy'] - 1.0) < .08 and g['by'] > 1.0 + .05, g and (g['gy'], g['by']))
                sf = await pg.evaluate("(() => { const r = HND_RWY[0], [x1, z1] = a3XZ(r[1], r[2]), [x2, z2] = a3XZ(r[5], r[6]); return [a3SurfY(null, (x1 + x2) / 2, (z1 + z2) / 2), a3SurfY(null, 6000, 6000)]; })()")
                check('1 滑走路の上は 1.2m・空港の外（駐機場あつかい）は 0.8m', sf == [1.2, 0.8], sf)
                gl = await pg.evaluate("Object.fromEntries(Object.entries(A3_GLB_RAW).filter(([k, r]) => r.gm).map(([k, r]) => [k, [+r.gm.gy.toFixed(2), +r.gm.other.toFixed(2), +r.gm.mainX.toFixed(2)]]))")
                check('1 画面で測った車輪の下（gearY）が planes.json と同じ', all(abs(v[0] - pj[k]['gearY']) < .02 for k, v in gl.items()) and len(gl) >= 1, gl)
            # 地上の横から（写真）
            await follow(pg, 'gnd', 1, True); await adv(pg, .6)
            await pg.evaluate("a3Aux()"); await (pg.screenshot(path=os.path.join(SHOTS, f'1-ground-side-{sky}.png')) if shot else asyncio.sleep(0))
            # 離陸
            await pg.evaluate("__S.depOn = 1; __S.dep = (__CLK - __S.t0) / 1000"); await follow(pg, 'dep', 1, True)
            vr = await pg.evaluate("A3K.vr('B788')"); a, tvr = 2.2, (await pg.evaluate("A3K.vr('B788')[0]")) * 0.5144 / 2.2
            await adv(pg, tvr - 0.5, 0.5)
            s0 = await pg.evaluate(ST, 'dep'); await adv(pg, 1.6); s1 = await pg.evaluate(ST, 'dep'); await adv(pg, 1.9); s2 = await pg.evaluate(ST, 'dep')
            print(sky, '離陸', s0, s1, s2)
            if full:
                check('2 Vr の手前は機首 0・Vr から約1.5秒で半分ほど・約3.5秒で機首上げの角度（B788 は 9度）', s0['pt'] < .3 and 2 < s1['pt'] < 7.5 and abs(s2['pt'] - vr[1]) < 1.0, (s0['pt'], s1['pt'], s2['pt'], vr))
                check(f'2 機首上げのあいだ主脚は地面に着いたまま（脚の下が面の ±12cm）・胴は面より上（{P}）', s2['gnd'] and s2['gy'] is not None and abs(s2['gy'] - 1.2) < .12 and s2['by'] > 1.2, (s2['gy'], s2['by'], s2['surf'], s2['ph']))
                if phys: check('2 物理：機首は目標（今の計算）に約2度以内でついていく・前輪が浮く（後ろの車輪が支点）', s2['ph'] and abs(s2['ph']['pt'] - s2['pt']) < 2.0 and s2['ph']['pt'] > 5, (s2['pt'], s2['ph']))
            await pg.evaluate("a3Aux()"); await (pg.screenshot(path=os.path.join(SHOTS, f'2-rotate-{sky}.png')) if shot else asyncio.sleep(0))
            await adv(pg, 8, 0.5); s3 = await pg.evaluate(ST, 'dep'); await adv(pg, 12, 0.5); s4 = await pg.evaluate(ST, 'dep'); print(sky, '上昇', s3, s4)
            if full:
                check('4 離陸後 500ft までは脚を出したまま・上がったらしまう（縮めて隠す）', (s3['alt'] < 500 and s3['gr'] > .9) or s3['alt'] >= 500, s3)
                check('4 脚をしまった（500ft を過ぎて約4秒たったあと）', s4['alt'] > 600 and s4['gr'] < .1 and not s4['ghv'], s4)
            await pg.evaluate("__S.depOn = 0")
            # 着陸
            ta = "s => { __S.arr = (__CLK - __S.t0) / 1000 + s; A3.dirty = true; }"   # 接地まで s 秒の所へ
            await pg.evaluate("__S.arrOn = 1"); await pg.evaluate(ta, 118); await follow(pg, 'arr', 1, True)
            await adv(pg, 2, 0.5); q0 = await pg.evaluate(ST, 'arr')
            await pg.evaluate(ta, 62); await adv(pg, 5, 0.5); q1 = await pg.evaluate(ST, 'arr')
            await pg.evaluate(ta, 6); await adv(pg, 6.1, 0.1); q2 = await pg.evaluate(ST, 'arr')   # 接地の 0.1秒後
            ys = []
            for i in range(6):
                await adv(pg, .1, .1); ys.append(await pg.evaluate(ST, 'arr'))
            await adv(pg, 1.3); q3 = await pg.evaluate(ST, 'arr'); await (pg.screenshot(path=os.path.join(SHOTS, f'3-landing-{sky}.png')) if shot else asyncio.sleep(0))
            await adv(pg, 2.0); q4 = await pg.evaluate(ST, 'arr')
            print(sky, '着陸', q0, q1, q2, [round(x['gy'] or 0, 3) for x in ys], q3, q4)
            if full:
                check('4 着陸：2,000ft では脚をしまっている・1,000ft より下で出す', q0['alt'] > 1000 and q0['gr'] < .2 and q1['alt'] < 1000 and q1['gr'] > .8, (q0['alt'], q0['gr'], q1['alt'], q1['gr']))
                if phys:
                    dys = [x['ph']['dy'] if x['ph'] else 9 for x in [q2] + ys]
                    check('3 物理：接地で胴が沈み（10cm 以上）0.6秒あとにはほぼ戻る・車輪は面に着いたまま（±10cm・脚が縮む）', min(dys) < -.1 and abs(dys[-1]) < .08 and all(x['gy'] is not None and abs(x['gy'] - 1.2) < .1 for x in [q2] + ys), (dys, [round(x['gy'] or 0, 3) for x in [q2] + ys]))
                else:
                    low = min([q2] + ys, key=lambda x: x['gy'] if x['gy'] is not None else 9)
                    check('3 接地の直後に脚が少し沈み（面より 10cm 以上下）、0.6秒あとには戻る（計算）', q2['td'] and low['gy'] is not None and low['gy'] < 1.2 - .1 and abs(ys[-1]['gy'] - 1.2) < .08, ([round(x['gy'] or 0, 3) for x in [q2] + ys]))
                check('3 接地のあと約3秒で前輪を下ろす（1.3秒後はまだ上がっている・3.4秒後は 0.5度より下）', q3['pt'] > .8 and q4['pt'] < .5, (q2['pt'], q3['pt'], q4['pt']))
            await pg.evaluate("__S.arrOn = 0")
            # 旋回の傾き（作り物の答えで）
            if full:
                bk = await pg.evaluate("[A3K.bank({ alt_ft: 3000, kt: 300 }, 6), A3K.bank({ ground: true, alt_ft: 0, kt: 20 }, 6)]")
                check('5 傾きは最大 25度・地上は 0', bk == [25, 0], bk)
            # 尾翼の色
            fin = await pg.evaluate("(() => { const o = A3.objs.get('gnd'); let c = null, e = null; o.g.getObjectByName('hd').traverse(x => { if(x.isMesh && x.userData.acc && c == null){ c = x.material.color.getHex(); e = x.material.emissive ? x.material.emissive.getHex() : 0; } }); return [c, e]; })()")
            print(sky, '尾翼', [hex(v or 0) for v in fin])
            if sky == 'night':
                rgb = lambda h: ((h >> 16) & 255, (h >> 8) & 255, h & 255)
                r_, g_, b_ = rgb(fin[0])
                check('6 夜の尾翼は真っ白でなく、会社の色（ANA の青）がうっすら分かる（青が赤より 25 以上強い・白 F0F2F5 でない）', fin[0] != 0xF0F2F5 and b_ - r_ >= 25 and fin[1] != 0, hex(fin[0]))
            else:
                check('6 昼の尾翼は会社の色のまま（ANA の青）', fin[0] == 0x13317D, hex(fin[0]))
            # 7 上のカードと札
            await follow(pg, 'gnd', 0); await pg.evaluate("__S.aside = 1")
            for alt in range(320, 700, 20):   # 機体が上のカードの裏（カードの上の端〜下の端の少し下）に来る高さを探す
                await pg.evaluate("a => { window.__ASALT = a; A3.dirty = true; }", alt); await adv(pg, .3)
                sc = await pg.evaluate("(() => { const o = A3.objs.get('aside'), b = document.getElementById('a3Ban').getBoundingClientRect(), s = document.getElementById('a3Stage').getBoundingClientRect(); return o && o.sy != null ? [o.sy + s.top, b.top, b.bottom] : null; })()")
                if sc and sc[0] < sc[2] + 40: break
            await adv(pg, 1)
            lab = await pg.evaluate("""(() => { const ban = document.getElementById('a3Ban').getBoundingClientRect(), out = []; for(const el of document.querySelectorAll('#a3Labels .a3tag')){ const r = el.getBoundingClientRect(); out.push({ id: el.dataset.a3Pick, t: el.textContent, top: r.top, bottom: r.bottom, left: r.left, right: r.right, hit: r.left < ban.right && r.right > ban.left && r.top < ban.bottom && r.bottom > ban.top }); } return { ban: [ban.top, ban.bottom], labels: out, scr: (() => { const o = A3.objs.get('aside'), s = document.getElementById('a3Stage').getBoundingClientRect(); return o && o.sy != null ? [o.sx + s.left, o.sy + s.top] : null; })() }; })()""")
            print(sky, '札', lab)
            if full:
                hid = any(l['id'] == 'aside' for l in lab['labels'])
                check('7 カードの裏かその上（上の操作の所）に来た機体（便名なし）の札を、カードに重ねずカードの下に出す', lab['scr'] and lab['scr'][1] < lab['ban'][1] + 40 and hid and not any(l['hit'] for l in lab['labels']) and all(l['top'] >= lab['ban'][1] for l in lab['labels'] if l['id'] == 'aside'), lab)
            await pg.evaluate("a3Aux()"); await (pg.screenshot(path=os.path.join(SHOTS, f'4-follow-tag-{sky}.png')) if shot else asyncio.sleep(0))
            await pg.evaluate("__S.aside = 0")
            if phys and sky == 'day':   # 重さ：誘導路を走る10機＋ほか（物理に入るのは最大8機）
                await pg.evaluate("__S.many = 1"); await a3home(pg); await adv(pg, 1.5)
                pf = await pg.evaluate("""(() => { let ts = 0, tp = 0; for(let i = 0; i < 120; i++){ window.__CLK += 33; const now = __CLK, ps = a3Planes(now); let t0 = performance.now(); a3Sync(ps, now); const t1 = performance.now(); a3PhysStep(now); tp += performance.now() - t1; ts += t1 - t0; } return { sync: +(ts / 120).toFixed(3), phys: +(tp / 120).toFixed(3), n: A3.physN, planes: A3.objs.size }; })()""")
                print('重さ（1こまあたり ms）', pf)
                check('9 物理に入るのは最大8機・1こまの物理の計算は 4ms まで（swiftshader の参考）', pf['n'] <= 8 and pf['n'] >= 6 and pf['phys'] < 4, pf)
                json.dump(pf, open(os.path.join(SHOTS, 'perf.json'), 'w'), ensure_ascii=False, indent=1)
                await pg.evaluate("__S.many = 0; a3SetLite(true)"); await adv(pg, .5)
                lt = await pg.evaluate("[A3.lite, A3.physN, [...A3.objs.values()].filter(o => o.ph).length]")
                check('9 軽い表示に切り替えたら物理を使わない（体を外す）', lt[0] and lt[1] == 0 and lt[2] == 0, lt)
            allerr += errs; await c.close()
        # 電池が少ないときは物理を読まない（軽い表示で開く）
        c, pg, errs = await open3d(b, port, sky='day', init="navigator.getBattery = async () => ({ level: .1, charging: false });")
        lb = await pg.evaluate("[A3.lite, A3.physSt || null]"); await adv(pg, 1)
        check('9 電池が少ないとき（軽い表示）は物理エンジンを読まない', lb[0] and not pg.raps, (lb, pg.raps))
        allerr += errs; await c.close()
        # 8 離陸の動画（10秒・昼・横から）：作り物の時計を 1/30 秒ずつ進めて1こまずつ撮り、30こま/秒の動画にする
        c, pg, errs = await open3d(b, port, sky='day')
        await pg.evaluate("__S.depOn = 1; __S.dep = (__CLK - __S.t0) / 1000"); await follow(pg, 'dep', 1, True)
        tvr = (await pg.evaluate("A3K.vr('B788')[0]")) * 0.5144 / 2.2
        await adv(pg, tvr - 4, 0.5)
        fr = os.path.join(WORK, 'frames'); shutil.rmtree(fr, ignore_errors=True); os.makedirs(fr)
        await pg.evaluate("window.__HOLD = 1")
        for i in range(300):
            await pg.evaluate("() => { window.__CLK += 1000 / 30; A3.dirty = true; }"); await pg.wait_for_timeout(45)
            await pg.screenshot(path=os.path.join(fr, f'{i:04d}.png'))
        mp4 = os.path.join(SHOTS, '5-takeoff-day.mp4')
        rr = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', '30', '-i', os.path.join(fr, '%04d.png'), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '26', '-pix_fmt', 'yuv420p', '-vf', 'scale=390:-2', mp4], capture_output=True, text=True)
        check('8 離陸の動画（10秒・30こま）を作れた', rr.returncode == 0 and os.path.exists(mp4) and os.path.getsize(mp4) > 50000, rr.stderr[-300:])
        allerr += errs; await c.close()
        await b.close()
    print('JS のエラー', allerr)
    if allerr: fails.append('JS のエラー')
    print('fails', fails)
    print('全部成功' if not fails else 'errors ' + str(fails))
    sys.exit(1 if fails else 0)
asyncio.run(main())
