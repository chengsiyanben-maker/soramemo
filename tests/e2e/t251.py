import os, sys, json, shutil, asyncio, threading, functools, http.server, subprocess, gzip
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 羽田の3D をもっと本物らしく（PM 12/5 22時55分・23時・checkin/a3-real）
#   0 動きの計算と glb を読む部品の単体テスト（tests/kin/a3kin.test.mjs・a3glb.test.mjs）・planes.json の脚の値がアプリの測り方と同じ
#   1 車輪を地面に：地上の機体の車輪のいちばん下が地面の高さ（誘導路 1.0m・滑走路 1.2m）にある・発動機が地面に埋まらない
#   2 離陸の機首上げ：VR に届いてから約3秒で 7〜10度・主脚が地面に残る（支点）・浮いたあとは上昇の角度
#   3 着陸の接地：接地の瞬間に少し沈む → 約3秒で前輪を下ろす
#   4 脚の出し入れ：離陸のあと約150m でしまう・着陸の前の約300m で出す
#   5 旋回の傾き：25度まで・地上は傾けない
#   6 夜の機体の色：会社の色がうっすら（真っ白にしない）
#   7 追っている機体の札：「○○ を追っています」のカードに重ならない（カードの下にずらす）
#   8 Rapier：開いたときだけ読む・近くの最大8機・軽い表示では読まない・読み込みの量と重さ（swiftshader なので参考）
#   9 写真（390 の昼と夜：地上の機体の横から・離陸の機首上げ・着陸）と離陸の動画（約12秒）docs/pm/shots-a3-real-1205/
#   偽のサーバーを使う。本物の Supabase には接続しない。時計は作り物（こまごとに進める）なので、描くのが遅くても動きは本物の速さ
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'a3-real')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-a3-real-1205')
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
async def open3d(b, port, sky='day', w=390, h=844, rm='no-preference', video=None, csp=True, noglb=False, dsf=1, lite=False, battery=False):
    kw = {'record_video_dir': video, 'record_video_size': {'width': w, 'height': h}} if video else {}
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=dsf, timezone_id='Asia/Tokyo', bypass_csp=csp, reduced_motion=rm, **kw)
    await c.add_init_script(NEW + "Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });" + ("navigator.getBattery = async () => ({ level: .1, charging: false });" if battery else ""))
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
    await pg.goto(f'http://127.0.0.1:{port}/index.html')
    await waitf(pg, 'document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(600)
    if sky == 'night': await pg.evaluate("document.documentElement.dataset.night = 'on'")
    await pg.evaluate("s => { a3Night = () => s; window.A3_QLOCK = 1; }", sky)
    await pg.evaluate("openAirport(IATA.HND.id)"); await pg.wait_for_timeout(600)
    await pg.click('#dAirport .a3pill [data-ap3d]')
    await waitf(pg, "(() => { const l = document.getElementById('a3Load'); return !!l && l.hidden; })()", timeout=40000)
    await waitf(pg, "!!(A3 && A3.shape)", timeout=20000)
    if lite: await pg.evaluate("a3SetLite(true)"); await pg.wait_for_timeout(800)
    await pg.evaluate(CLOCK); await pg.evaluate(SEED, 0); await pg.evaluate("__step(1500)")
    if not noglb: await waitf(pg, "Object.values(A3_GLB_RAW).every(r => r.st !== 'load')", timeout=40000)
    if not lite: await waitf(pg, "!!(A3.phys && A3.phys.done)", timeout=40000)
    return c, pg, errs
# 作り物の時計：Date.now を止め、__step(ms) でこまを1つずつ進めて描く（画面のないソフトの描画は遅いので、本物の時計だと動きが飛ぶ）
CLOCK = r"""(() => { if(window.__T) return; const real = Date.now.bind(Date); window.__T = real(); Date.now = () => window.__T;
  A3.paused = true; cancelAnimationFrame(A3.raf);
  window.__step = (ms, n = 1) => { for(let i = 0; i < n; i++){ window.__T += ms / n; A3.lastAt = window.__T - 8000; if(A3.err === "pos") A3.err = false; A3.paused = false; A3.dirty = true; a3Loop(); cancelAnimationFrame(A3.raf); A3.paused = true; } a3Status(); };
})()"""
# 作り物の答え：2秒ごとの答えを τ＝-60〜+80 秒ぶん（τ は見せる時刻で、τ=0 が今の作り物の時計の「1分前」）
#   dep：ANA684（B789）が 34R から離陸。τ=0 で 135ノット・毎秒4ノットで加速・VR 155 は τ≈5・170ノットで浮く（τ≈8.75）・そのあと上昇（2,500ft/分まで）
#   arr：JAL123（B738）が 34L に着陸。3度の角度・140ノット・τ=6 で接地・そのあと毎秒2.5ノットで減速
#   tn：旋回中（右へ毎秒3度・250ノット・5,000ft）・g*：誘導路の近くに止まっている機体の列（横から見る用）
SEED = r"""(t0off) => {
  const M = 110574, ml = 111320 * Math.cos(35.55 * D2R), base = Date.now() - A3_DELAY + t0off, KT = 0.5144;
  const R = HND_RWY.find(r => r[4] === '34R'), A = [R[5], R[6]], B = [R[1], R[2]], crs = bearing(A, B);   // 34R の端から北へ
  const RA = HND_RWY.find(r => r[4] === '34L'), AA = [RA[5], RA[6]], BA = [RA[1], RA[2]], crsA = bearing(AA, BA);
  const at = (o, d, h) => { const la = o.lat ?? o[0], lo = o.lon ?? o[1]; return { lat: la + Math.cos(h * D2R) * d / M, lon: lo + Math.sin(h * D2R) * d / ml }; };
  // 離陸：地上の加速は τ<8.75、そのあと上昇
  const v0 = 135, acc = 4, tlo = (170 - v0) / acc, tst = -v0 / acc;   // 止まっていた所から
  const sAt = t => { const tt = Math.max(tst, t); if(tt <= tlo) return (v0 * (tt) + acc * tt * tt / 2 - (v0 * tst + acc * tst * tst / 2)) * KT; const sl = (v0 * tlo + acc * tlo * tlo / 2 - (v0 * tst + acc * tst * tst / 2)) * KT, u = tt - tlo; return sl + (170 * u + Math.min(u, 10) * u * .5) * KT; };
  const altAt = t => { if(t <= tlo) return 0; const u = t - tlo; return u < 3 ? 2500 / 60 * u * u / 6 : 2500 / 60 * (u - 1.5); };
  const dep = t => { const g = t <= tlo, kt = g ? Math.max(0, v0 + acc * t) : 170 + Math.min(10, t - tlo) * .5, al = altAt(t);
    return { id: 'dep', callsign: 'ANA684', type: 'B789', ...at(A, 700 + sAt(t), crs), alt_ft: g ? 0 : al, ground: g, phase: 'dep', hdg: crs, kt, fpm: g ? 0 : Math.min(2500, (t - tlo) / 3 * 2500), trail: [] }; };
  // 着陸：τ=6 で接地点（端から 450m）・その前は3度で降りる
  const ttd = 6, vA = 140;
  const arrS = t => t <= ttd ? -(ttd - t) * vA * KT : (vA * (t - ttd) - 1.25 * Math.min(t - ttd, 32) ** 2) * KT;
  const arr = t => { const g = t > ttd, s = arrS(t), kt = g ? Math.max(25, vA - 2.5 * (t - ttd)) : vA, al = g ? 0 : Math.max(0, -s * Math.tan(3 * D2R) / 0.3048);
    return { id: 'arr', callsign: 'JAL123', type: 'B738', ...at(AA, 450 + s, crsA), alt_ft: al, ground: g, phase: 'arr', hdg: crsA, kt, fpm: g ? 0 : (al < 40 ? -250 : -740), trail: [] }; };
  // 旋回：右へ毎秒3度
  const tn = t => { const v = 250 * KT, w = 3 * D2R, h0 = 200, r = v / w, a = h0 * D2R + w * t, c0 = [35.60, 139.86];
    const cx = Math.cos((h0 + 90) * D2R) * r, cy = Math.sin((h0 + 90) * D2R) * r, px = -cx + Math.cos(a + Math.PI / 2) * r * 0 + (Math.sin(a) - Math.sin(h0 * D2R)) * r * 0;
    const x = r * (-Math.cos(a) + Math.cos(h0 * D2R)), y = r * (Math.sin(a) - Math.sin(h0 * D2R));
    return { id: 'tn', callsign: 'SKY55', type: 'B738', lat: c0[0] + x / M, lon: c0[1] + y / ml, alt_ft: 5000, ground: false, phase: 'arr', hdg: (h0 + 3 * t + 3600) % 360, kt: 250, fpm: 0, trail: [] }; };
  // 地上の列：34R の西の誘導路ぞい
  const G = (id, cs, type, d, off) => ({ id, callsign: cs, type, ...at(at(A, d, crs), off, crs - 90), alt_ft: 0, ground: true, phase: 'ground', hdg: crs, kt: 0, trail: [] });
  const row = [G('g1', 'ANA101', 'B788', 1200, 180), G('g2', 'JAL501', 'A359', 1400, 180), G('g3', 'APJ101', 'A21N', 1600, 180), G('g4', 'ANA9', 'B77W', 1800, 180)];
  const extra = window.__EXTRA || [];
  const snaps = []; for(let t = -60; t <= 90; t += 2) snaps.push({ t: base + t * 1000, planes: [dep(t), arr(t), tn(t), ...row, ...extra] });
  A3.snaps = snaps; window.__SC = { crs, crsA, tlo, ttd };
  A3.poll && clearInterval(A3.poll); A3.timer && clearInterval(A3.timer); A3.timer = null; a3Poll = async () => {};
}"""
# 1機の様子：位置・姿勢・脚・地面の高さ・脚のいちばん下（世界の y）・発動機のいちばん下・会社の色
INFO = r"""(id) => { const o = A3.objs.get(id); if(!o) return null; const T = A3.THREE, hd = o.g.getObjectByName('hd'), gh = o.g.getObjectByName('gearHD');
  o.g.updateMatrixWorld(true); const box = new T.Box3(), gb = gh && gh.visible ? new T.Box3().setFromObject(gh) : null; let eng = Infinity, acc = null, accE = null;
  if(hd) hd.traverse(c => { if(c.isMesh && !c.userData.acc){ let p = c; let inGear = false; while(p){ if(p === gh) inGear = true; p = p.parent; } if(!inGear){ const b = new T.Box3().setFromObject(c); eng = Math.min(eng, b.min.y); } }
    if(c.isMesh && c.userData.acc && acc == null){ acc = c.material.color.getHex(); accE = c.material.emissive ? c.material.emissive.getHex() : null; } });
  const gnd = a3GroundY(o.g.position.x, o.g.position.z), real = o.g.scale.x / a3Len(o.p.type);
  return { t: Date.now(), kt: o.p.kt, alt: o.p.alt_ft, ground: !!o.p.ground, pitch: o.g.rotation.x / D2R, bank: -o.g.rotation.z / D2R, gk: o.gk, gearVis: !!(gh && gh.visible), gearMin: gb ? gb.min.y : null,
    bodyMin: isFinite(eng) ? eng : null, gnd, real, y: o.g.position.y, phys: o.phys || 0, hd: !!(hd && hd.visible), glb: hd ? hd.userData.glb : null, acc, accE, su: o.su ? o.su.c : 0, L: o.g.scale.x }; }"""
PERF = """(async () => { const ts = []; A3.paused = false; window.__T = null; const real = Date.now; Date.now = () => performance.timeOrigin + performance.now(); a3Loop();
  await new Promise(res => { const t0 = performance.now(); const f = t => { ts.push(t); A3.dirty = true; if(t - t0 < 4000) requestAnimationFrame(f); else res(); }; requestAnimationFrame(f); });
  const d = ts.slice(1).map((t, i) => t - ts[i]).sort((a, b) => a - b); return { fps: Math.round(1000 / (d[d.length >> 1] || 1) * 10) / 10, p90: Math.round(d[Math.floor(d.length * .9)] || 0), planes: A3.objs.size, phys: A3.phys && A3.phys.on ? A3.phys.pick.size : 0, q: A3.q }; })()"""
FOLLOW = "([id, side, k, up, yaw]) => { a3Select(id, true); A3.fside = side; A3.fk = k; A3.fup = up; A3.yaw = yaw; a3Aux(); A3.dirty = true; }"
async def until(pg, sc_expr, step=100, limit=60000):   # 作り物の時計を進めて、条件になるまで
    t = 0
    while t < limit:
        if await pg.evaluate(sc_expr): return True
        await pg.evaluate(f"__step({step})"); t += step
    return False
async def main():
    for f in ['a3kin', 'a3glb']:
        r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'kin', f + '.test.mjs')], capture_output=True, text=True)
        check(f'0 単体テスト tests/kin/{f}.test.mjs', r.returncode == 0, (r.stdout.strip().splitlines() or [r.stderr[-300:]])[-1])
    if not os.path.exists(THREE) or not os.path.exists(MESHOPT): print('three.js か meshopt の部品がないので飛ばす'); sys.exit(1)
    r = subprocess.run(['node', os.path.join(ROOT, 'tools', 'a3_gear.mjs'), MESHOPT], capture_output=True, text=True)
    pj = json.load(open(os.path.join(WEB, '3d', 'planes', 'planes.json'), encoding='utf-8'))
    check('0 planes.json の脚の値（車輪の下・主脚・前輪）が23機種とも入っている', all(pj['機種'][c].get('車輪の下 y (m)') is not None and pj['機種'][c].get('主脚 x (m)') is not None for c in pj['機種'] if pj['機種'][c].get('file')), r.stderr[-200:])
    port = serve(); os.makedirs(SHOTS, exist_ok=True); allerr = []; res = {}
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        for sky in ['day', 'night']:
            c, pg, errs = await open3d(b, port, sky=sky, dsf=2, csp=False)
            ph = await pg.evaluate("({ on: A3.phys.on, err: A3.phys.err || null, n: A3.phys.n || 0, ms: A3.phys.ms || 0 })")
            if sky == 'day': check('8 Rapier を CSP のまま読めた（地面の当たりの形）', ph['on'] and ph['n'] > 50, ph); res['phys'] = ph
            # ---- 1 地上の機体の横から
            await pg.evaluate(FOLLOW, ['g2', 1, .8, .35, 0.25]); await pg.evaluate("__step(2500, 25)")
            g = await pg.evaluate(INFO, 'g2'); g1 = await pg.evaluate(INFO, 'g4')
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-ground-side-390.png'))
            if sky == 'day':
                check('1 車輪のいちばん下が地面の高さ（A350・±15cm）', g['gearMin'] is not None and abs(g['gearMin'] - g['gnd']) < .15 * max(1, g['real']), g)
                check('1 発動機が地面に埋まらない（A350・777-300ER は脚を伸ばした）', g['bodyMin'] > g['gnd'] + .05 and g1['bodyMin'] > g1['gnd'] + .05, (g['bodyMin'], g['gnd'], g1['bodyMin'], g1['gnd']))
                check('1 地上は傾けない', abs(g['bank']) < 1.5, g['bank'])
                check('8 追っている地上の機体は Rapier の光線で地面を測る', g['phys'] == 1, g['phys'])
            # ---- 6 夜の色
            if sky == 'night':
                check('6 夜も会社の色（JAL の赤）・うっすら自分で光る・真っ白にしない', g['acc'] == 0xC8102E and g['accE'] not in (None, 0) and g['acc'] != 0xF0F2F5, (hex(g['acc'] or 0), hex(g['accE'] or 0)))
            # ---- 2 離陸の機首上げ（横から）
            await pg.evaluate("__EXTRA = []"); await pg.evaluate(SEED, 0)
            await pg.evaluate(FOLLOW, ['dep', 1, .8, .3, 0.35]); await pg.evaluate("__step(1000, 10)")
            tl = []
            for k in range(70):   # τ=1〜15 秒を 0.2 秒ごと
                await pg.evaluate("__step(200, 2)"); tl.append(await pg.evaluate(INFO, 'dep'))
                if sky == 'day' and abs(tl[-1]['kt'] - 162) < 1.2 and 'rot' not in res: res['rot'] = 1; await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-takeoff-rotate-390.png'))
                if sky == 'night' and tl[-1]['alt'] and tl[-1]['alt'] > 40 and 'rotn' not in res: res['rotn'] = 1; await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-takeoff-rotate-390.png'))
            if sky == 'day':
                vr = next((x for x in tl if x['kt'] >= 155 and x['ground']), None); lo = next((x for x in tl if not x['ground']), None)
                before = [x['pitch'] for x in tl if x['ground'] and x['kt'] < 154]
                at3 = [x for x in tl if x['ground'] and vr and 2.8 <= (x['t'] - vr['t']) / 1000 <= 3.4]
                check('2 VR より前は機首を上げない', max(before or [0]) < .5, max(before or [0]))
                check('2 VR から約3秒で 7〜10度（787 は9度）', bool(at3) and 7 <= at3[0]['pitch'] <= 10, [round(x['pitch'], 1) for x in at3][:3])
                mid = [x for x in tl if x['ground'] and x['pitch'] > 5]
                check('2 機首を上げているあいだ主脚は地面（車輪のいちばん下 ≒ 地面）', bool(mid) and all(abs(m['gearMin'] - m['gnd']) < .2 * max(1, m['real']) for m in mid), [round(m['gearMin'] - m['gnd'], 2) for m in mid][:4])
                air = [x for x in tl if not x['ground'] and x['alt'] > 150]
                check('2 浮いたあとは上昇の角度（8度以上）', bool(air) and all(x['pitch'] >= 7.5 for x in air[-5:]), [round(x['pitch'], 1) for x in air[-5:]])
                res['tl'] = [(round(x['kt']), round(x['pitch'], 1), x['ground'], round(x['alt'] or 0)) for x in tl[::5]]
            # ---- 4 脚をしまう（500ft より上・約7秒）
            ok = await until(pg, "(() => { const o = A3.objs.get('dep'); return o && o.p.alt_ft > 520; })()", step=500)
            g500 = await pg.evaluate(INFO, 'dep'); await pg.evaluate("__step(8000, 16)"); g8 = await pg.evaluate(INFO, 'dep')
            if sky == 'day': check('4 離陸のあと約150m（500ft）でしまい始め、約7秒でしまいきる', ok and g500['gearVis'] and not g8['gearVis'] and g8['gk'] == 0, (g500['alt'], g500['gk'], g8['alt'], g8['gk']))
            # ---- 3 着陸（横から）・接地で沈む
            await pg.evaluate(SEED, -2000); await pg.evaluate(FOLLOW, ['arr', 1, .8, .3, -0.3]); await pg.evaluate("__step(1000, 10)")
            al = []
            for k in range(60):
                await pg.evaluate("__step(100, 1)"); al.append(await pg.evaluate(INFO, 'arr'))
                if not al[-1]['ground'] and al[-1]['alt'] < 25 and f'ld{sky}' not in res: res[f'ld{sky}'] = 1; await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-landing-flare-390.png'))
            td = next((i for i, x in enumerate(al) if x['ground']), None)
            await pg.evaluate("__step(1000, 10)"); await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-landing-touchdown-390.png'))
            for k in range(40): await pg.evaluate("__step(100, 1)"); al.append(await pg.evaluate(INFO, 'arr'))
            if sky == 'day' and td is not None:
                sink = max(x['su'] for x in al[td:td + 8]); p0 = al[td]['pitch']; p4 = [x['pitch'] for x in al if x['ground'] and (x['t'] - al[td]['t']) / 1000 > 4.6]
                check('3 接地の瞬間に少し沈む（ばね 5〜25cm）・約0.3秒で戻る', .05 < sink < .25 and abs(al[min(len(al) - 1, td + 6)]['su']) < sink * .5, (round(sink, 3), [round(x['su'], 3) for x in al[td:td + 8]]))
                check('3 接地のあと約3秒で前輪を下ろす（機首 3度以上 → 0）', p0 >= 3 and bool(p4) and max(p4) < .3, (round(p0, 1), [round(x, 1) for x in p4[:3]]))
                pre = [x for x in al[:td] if x['alt'] < 900 and x['alt'] > 0]
                check('4 着陸の前（300m より下）は脚を出している', bool(pre) and all(x['gearVis'] for x in pre), [(round(x['alt']), x['gearVis']) for x in pre][:3])
            # ---- 5 旋回の傾き
            await pg.evaluate("__step(500, 5)"); tn = await pg.evaluate(INFO, 'tn')
            if sky == 'day': check('5 旋回中（250ノット・毎秒3度）は右に傾く・25度まで', 15 < tn['bank'] <= 25.01, round(tn['bank'], 1))
            allerr += errs; await c.close()
        # ---- 7 札：上のカードの裏に来る空の機体の札は、カードの下へ
        c, pg, errs = await open3d(b, port, csp=False)
        await pg.evaluate(FOLLOW, ['dep', 1, .8, .3, 0.35]); await pg.evaluate("__step(1000, 10)")
        await pg.evaluate("""(() => { const T = A3.THREE, st = document.getElementById('a3Stage').getBoundingClientRect(), bn = document.getElementById('a3Ban').getBoundingClientRect();
          const ndc = new T.Vector3(((st.width * .72) / st.width) * 2 - 1, -(((bn.bottom - st.top) - 22) / st.height) * 2 + 1, .5).unproject(A3.cam), dir = ndc.sub(A3.cam.position).normalize(), pt = A3.cam.position.clone().add(dir.multiplyScalar(Math.min(9000, 500 / Math.max(.02, dir.y))));   // カードの裏（カードの下の端の少し上）に見える空の機体
          const M = 110574, ml = 111320 * Math.cos(A3_C[0] * D2R); window.__EXTRA = [{ id: 'tg', callsign: 'JAL777', type: 'B763', lat: A3_C[0] - pt.z / M, lon: A3_C[1] + pt.x / ml, alt_ft: pt.y / 0.3048, ground: false, phase: 'arr', hdg: 0, kt: 0, fpm: 0, trail: [] }]; })()""")
        await pg.evaluate(SEED, 1000); await pg.evaluate("__step(600, 6)")
        lab = await pg.evaluate("""(() => { const el = A3.labels.get('tg'), bn = document.getElementById('a3Ban').getBoundingClientRect(), o = A3.objs.get('tg'); if(!el) return { none: true, sy: o && o.sy, sx: o && o.sx, alt: o && o.p.alt_ft, ban: bn.bottom, n: A3.labels.size }; const r = el.getBoundingClientRect();
          return { top: r.top, bottom: r.bottom, banBottom: bn.bottom, moved: el.classList.contains('moved'), over: r.top < bn.bottom && r.bottom > bn.top && r.left < bn.right && r.right > bn.left }; })()""")
        await pg.screenshot(path=os.path.join(SHOTS, 'day-follow-label-390.png'))
        check('7 追っているときの上のカードに札が重ならない（カードの下に出す）', not lab.get('none') and not lab['over'] and lab['top'] >= lab['banBottom'], lab)
        # ---- 10 開いてすぐの1分（答えが1つだけ）：地上を走る機体は誘導路に沿って動く・札は「推定」（12/7）
        g1 = await pg.evaluate("""(() => { const S = A3.tws; let i = 0, L = 0; for(let k = 0; k < S.length; k += 4){ const l = Math.hypot(S[k + 2] - S[k], S[k + 3] - S[k + 1]); if(l > L){ L = l; i = k; } }
          const mx = (S[i] + S[i + 2]) / 2, mz = (S[i + 1] + S[i + 3]) / 2, hdg = (Math.atan2(S[i + 2] - S[i], -(S[i + 3] - S[i + 1])) * 180 / Math.PI + 360) % 360, M = 110574, ml = 111320 * Math.cos(A3_C[0] * D2R);
          const T0 = window.__T, mk = (kt, id, dx) => ({ id, callsign: id, type: 'B738', lat: A3_C[0] - mz / M, lon: A3_C[1] + (mx + dx) / ml, alt_ft: 0, ground: true, phase: 'dep', hdg, kt, fpm: 0, trail: [] });
          A3.snaps = [{ t: T0, planes: [mk(18, 'tx', 0), mk(0, 'st', 40)] }]; A3.gp = null;
          const at = (t, id) => a3Planes(t).find(p => p.id === id), xz = p => a3XZ(p.lat, p.lon), out = [];
          for(const s of [0, 20, 40, 60]){ const q = at(T0 + s * 1000, 'tx'), [x, z] = xz(q), sn = A3K.snap(x, z, q.hdg, S, 60); out.push({ s, x, z, d: sn ? sn.d : 99, est: q.est, mv: q.k.mv }); }
          const st0 = xz(at(T0, 'st')), st1 = xz(at(T0 + 40e3, 'st'));
          return { out, len: L, stMoved: Math.hypot(st1[0] - st0[0], st1[1] - st0[1]), stEst: at(T0, 'st').est, end: xz(at(T0 + 60e3, 'tx')), b: [a3XZ(A3.snaps[0].planes[0].lat, A3.snaps[0].planes[0].lon)] }; })()""")
        o = g1['out']; mv = [round(((o[k + 1]['x'] - o[k]['x']) ** 2 + (o[k + 1]['z'] - o[k]['z']) ** 2) ** .5) for k in range(3)]
        check('10 開いてすぐ（答えが1つ）：18ノットの地上の機体は20秒ごとに約185m 動く', all(120 < m < 200 for m in mv), mv)
        check('10 動く先も誘導路の中心線の上（5m 以内）・札は推定・動きとして描く', all(x['d'] < 5 for x in o) and all(x['est'] == 'gnd' and x['mv'] for x in o[:3]), [(round(x['d'], 1), x['est'], x['mv']) for x in o])
        check('10 1分たつと答えの位置にぴったり（その後の答えへ途切れずにつながる）', ((g1['end'][0] - g1['b'][0][0]) ** 2 + (g1['end'][1] - g1['b'][0][1]) ** 2) ** .5 < 2, (g1['end'], g1['b']))
        check('10 止まっている機体（0ノット）は動かさない・推定にしない', g1['stMoved'] < .5 and g1['stEst'] is None, (g1['stMoved'], g1['stEst']))
        # ---- 8 重さ（参考）・軽い表示では Rapier を読まない
        await pg.evaluate("a3ToFree(); A3.orb = { tx: 0, tz: 0, d: 2600, p: .55 }; A3.orbMoved = true; A3.dirty = true")
        res['perf'] = await pg.evaluate(PERF); print('重さ（swiftshader・参考）', res['perf'])
        allerr += errs; await c.close()
        c, pg, errs = await open3d(b, port, csp=False, battery=True)
        lt = await pg.evaluate("({ lite: A3.lite, phys: A3.phys ? !!A3.phys.on : false, skip: A3.phys && A3.phys.skip, req: performance.getEntriesByType('resource').some(e => e.name.includes('rapier')) })")
        check('8 電池が少ないとき（軽い表示）は Rapier を読まない', lt['lite'] and not lt['phys'] and not lt['req'], lt)
        allerr += errs; await c.close()
        # ---- 9 離陸の動画（昼・横から・約12秒・24こま/秒）
        if os.environ.get('A3_VIDEO', '1') == '1':
            c, pg, errs = await open3d(b, port, csp=False, dsf=2)
            await pg.evaluate(SEED, 0); await pg.evaluate(FOLLOW, ['dep', 1, .65, .3, 0.35]); await pg.evaluate("__step(1000, 10)")
            fd = os.path.join(BASE, 'a3-real-frames'); shutil.rmtree(fd, ignore_errors=True); os.makedirs(fd)
            for k in range(12 * 24):
                await pg.evaluate("__step(1000 / 24)"); await pg.screenshot(path=os.path.join(fd, f'f{k:04d}.png'))
            out = os.path.join(SHOTS, 'day-takeoff-390.mp4')
            r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', '24', '-i', os.path.join(fd, 'f%04d.png'), '-vf', 'scale=780:-2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '24', '-movflags', '+faststart', out], capture_output=True, text=True)
            check('9 離陸の動画を作った', r.returncode == 0 and os.path.exists(out), r.stderr[-300:])
            allerr += errs; await c.close()
        await b.close()
    vend = os.path.join(WEB, 'vendor', 'rapier3d-compat-0.21.0.mjs'); raw = open(vend, 'rb').read()
    print('Rapier の読み込み：', round(len(raw) / 1024), 'KB（gzip', round(len(gzip.compress(raw)) / 1024), 'KB）・初期化', res.get('phys', {}).get('ms'), 'ms')
    print('離陸の様子（ノット・機首・地上・高さ）', res.get('tl'))
    check('ページの不具合なし', not allerr, allerr[:3])
    print('errors', fails)
asyncio.run(main())
