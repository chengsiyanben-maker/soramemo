import os, sys, json, shutil, asyncio, threading, functools, http.server, subprocess
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 羽田の3D をもっと本物らしく（PM 12/5 22時55分・本人 OK・checkin/a3-motion）
#   0 動きの計算の単体テスト（tests/kin/a3kin.test.mjs）と、planes.json の脚の値が glb から測った値と同じか
#   1 車輪を地面に：地上の機体の車輪のいちばん下が、その所の地面（滑走路・誘導路・駐機場）の高さ。エンジンも地面に埋まらない
#     追う視点では地面の重ね順の補正（polygonOffset の傾きの分）を外し、地面が機体の下の方を覆わない
#   2 離陸の機首上げ：Vr の前は 0 度・Vr から約3秒で 7〜10 度・そのあいだ主脚は地面のまま
#   3 着陸の接地：接地の瞬間に少し沈む（0.3秒ほど）→ 約3秒で機首を下ろす
#   4 脚の出し入れ：離陸後 約150m（500ft）でしまう・着陸前 約300m（1,000ft）で出す（少しずつ）
#   5 旋回の傾き：最大 25度・地上では傾けない
#   6 夜の機体の色：尾翼と線は会社の色がうっすら分かる（真っ白にしない）
#   7 追っている時の札は上の「○○ を追っています」のカードに隠れない（カードの下に出す）
#   8 写真（昼と夜：地上の機体の横から・離陸の機首上げ・着陸）と離陸の短い動画 docs/pm/shots-a3-motion/
#   偽のサーバーを使う。本物の Supabase には接続しない。時計は Date.now を差し替えて止める
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'a3-motion')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-a3-motion')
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
VIDEO = '--video' in sys.argv or os.environ.get('A3_MOTION_VIDEO') == '1'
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
NOWD = {'at': iso(-20), 'weather': {'time': iso(-600), 'wdir': 340, 'wspd': 10, 'wgst': None, 'vis_m': 10000, 'vis_plus': True, 'sky': '晴れ', 'ceil_ft': None}, 'taf': None, 'flights': {'arr': [], 'dep': []}}
NEW = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.swipe','1'); localStorage.setItem('soramemo_a3_guide','1');"
# 時計：window.__T があればそれを今の時刻にする（写真は止めた時計で撮る。動画は本物の時計）
CLOCK = "(() => { const n0 = Date.now.bind(Date); Date.now = () => window.__T != null ? window.__T : n0(); })();"
async def waitf(pg, expr, timeout=40000):
    t = 0
    while t < timeout:
        try:
            if await pg.evaluate(expr): return
        except Exception: pass
        await pg.wait_for_timeout(200); t += 200
    raise TimeoutError(expr)
async def open3d(b, port, sky='day', w=390, h=844, video=None):
    kw = {'record_video_dir': video, 'record_video_size': {'width': w, 'height': h}} if video else {}
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1, timezone_id='Asia/Tokyo', bypass_csp=True, **kw)
    await c.add_init_script(NEW + CLOCK + "Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });")
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cdn.jsdelivr.net/npm/three@**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    async def fn(r):
        name = r.request.url.split('/functions/v1/')[1].split('?')[0]
        body = {'iata': 'HND', 'at': iso(-30), 'source': 'adsb.lol', 'planes': [], 'ground': []} if name == 'airport-traffic' else NOWD if name == 'airport-now' else {}
        await r.fulfill(body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/functions/v1/**', fn)
    await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', lambda r: r.fulfill(path=MESHOPT, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e) if errs else str(e) + ' ' + str(getattr(e, 'stack', ''))[:600]))
    await pg.goto(f'http://127.0.0.1:{port}/index.html')
    await waitf(pg, 'document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(600)
    if sky == 'night': await pg.evaluate("document.documentElement.dataset.night = 'on'")
    await pg.evaluate("s => { a3Night = () => s; window.A3_QLOCK = 1; }", sky)
    await pg.evaluate("openAirport(IATA.HND.id)"); await pg.wait_for_timeout(600)
    await pg.click('#dAirport .a3pill [data-ap3d]')
    await waitf(pg, "(() => { const l = document.getElementById('a3Load'); return !!l && l.hidden; })()", timeout=40000)
    await waitf(pg, "!!(A3 && A3.shape)", timeout=20000)
    await pg.evaluate(SEED, 0); await pg.wait_for_timeout(2500)
    await waitf(pg, "Object.values(A3_GLB_RAW).length >= 4 && Object.values(A3_GLB_RAW).every(r => r.st !== 'load')", timeout=40000)
    return c, pg, errs
# 作り物の動き。T0（離陸滑走の始まり）を基準に、10秒ごとの答えを作る（本物は20秒ごと）
#   tk：ANA の B788 が 34R から離陸（加速 2.2m/s²・Vr 150kt・浮くのは 160kt・上昇 2,500ft/分）
#   ld：JAL の B789 が 34L に着陸（140kt・3度・接地のあと 2.5m/s² で減速）。接地は T0+40秒
#   tx：誘導路を走る B738・pk：駐機場の A21N・cl：3,000ft で右へ旋回（3度/秒）・lb：追う機体の上の方を飛ぶ機体（札の確かめ）
SEED = r"""(off => {
  const N = window.__T0 = (window.__T0base = window.__T0base || Date.now()) + (off || 0), M = 110574, ml = 111320 * Math.cos(35.55 * D2R), KT = 0.5144;
  const at = (p, brg, m) => ({ lat: p[0] + Math.cos(brg * D2R) * m / M, lon: p[1] + Math.sin(brg * D2R) * m / ml }), arr = o => [o.lat, o.lon];
  const R = HND_RWY, c34R = [R[2][5], R[2][6]], c16L = [R[2][1], R[2][2]], b34R = bearing(c34R, c16L), a34L = [R[0][5], R[0][6]], a16R = [R[0][1], R[0][2]], b34L = bearing(a34L, a16R);
  const snaps = {};
  const put = (t, p) => { (snaps[t] = snaps[t] || []).push(p); };
  // 離陸：T0 から加速（Vr のあたりで 1.8m/s²）。浮くのは Vr＋12kt のとき（Vr から約3.4秒）
  const V = A3K.vr('B788'), acc = 1.8, vlof = (V.vr + 12) * KT, t1 = vlof / acc, s1 = .5 * acc * t1 * t1;
  window.__TK = { t0: N, vr: V.vr * KT / acc, t1, s1, rot: V.rot };
  for(let t = -20; t <= 100; t += 10){
    const T = N + t * 1000, base = { id: 'tk', callsign: 'ANA684', type: 'B788', reg: 'JA801A', phase: 'dep', dist_km: 1, trail: [] };
    if(t <= 0) put(T, { ...base, ...at(c34R, b34R, 0), hdg: b34R, kt: 0, alt_ft: 0, ground: true, fpm: 0 });
    else if(t < t1) put(T, { ...base, ...at(c34R, b34R, .5 * acc * t * t), hdg: b34R, kt: acc * t / KT, alt_ft: 0, ground: true, fpm: 0 });
    else { const dt = t - t1; put(T, { ...base, ...at(c34R, b34R, s1 + vlof * dt * 1.03), hdg: b34R, kt: Math.min((vlof + acc * dt) / KT, V.vr + 25), alt_ft: dt * 2500 / 60, ground: false, fpm: 2500 }); }
  }
  // 着陸：接地 TD＝T0+40秒・接地点は 34L の端から 400m
  const TD = 40, vap = 140 * KT, dec = 2.5, td = arr(at(a34L, b34L, 400));
  window.__LD = { td: N + TD * 1000 };
  for(let t = -110; t <= 100; t += 10){
    const T = N + t * 1000, base = { id: 'ld', callsign: 'JAL110', type: 'B789', reg: 'JA861J', phase: 'arr', dist_km: 2, trail: [] }, dt = t - TD;
    if(dt < 0){ const d = -dt * vap; put(T, { ...base, ...at(td, b34L + 180, d), hdg: b34L, kt: 140, alt_ft: d * Math.tan(3 * D2R) / .3048, ground: false, fpm: -740 }); }
    else { const v = Math.max(15 * KT, vap - dec * dt), s = dt < (vap - 15 * KT) / dec ? vap * dt - .5 * dec * dt * dt : 0; put(T, { ...base, ...at(td, b34L, s || (vap * vap - (15 * KT) ** 2) / 2 / dec + (dt - (vap - 15 * KT) / dec) * 15 * KT), hdg: b34L, kt: v / KT, alt_ft: 0, ground: true, fpm: 0 }); }
  }
  // 誘導路（形のファイルの線の上）・駐機場・旋回・札
  const s = A3.tws || (A3.tws = A3K.segs(A3.shape.twy)), ax = s[40], az = s[41], bx = s[42], bz = s[43], ll = (x, z) => ({ lat: A3_C[0] - z / M, lon: A3_C[1] + x / ml }), th = (Math.atan2(bx - ax, -(bz - az)) / D2R + 360) % 360;
  // 駐機場（地面 0.8m）の所を、第1ターミナルの近くから探す（まわり 40m も駐機場の所）
  const PK = (() => { const [x0, z0] = a3XZ(35.5455, 139.7800); for(let r = 0; r < 1500; r += 20) for(let a = 0; a < 360; a += 15){ const x = x0 + Math.cos(a * D2R) * r, z = z0 + Math.sin(a * D2R) * r;
    if([[0, 0], [40, 0], [-40, 0], [0, 40], [0, -40]].every(([dx, dz]) => a3SurfCalc(x + dx, z + dz) === A3_SURF.apron)) return ll(x, z); } return { lat: 35.5455, lon: 139.78 }; })();
  const cl0 = arr(at(c16L, 340, 6000)), vcl = 220 * KT, rcl = vcl / (3 * D2R);   // 3度/秒で右へ回る円（中心 cl0・半径 v/ω）
  for(let t = -20; t <= 100; t += 10){
    const T = N + t * 1000, h = (90 + 3 * (t + 20)) % 360, a = h * D2R;   // 向き h のとき、中心から見た機体の方角は h−90
    put(T, { id: 'tx', callsign: 'SKY11', type: 'B738', ...ll(ax + (bx - ax) * .5, az + (bz - az) * .5), alt_ft: 0, ground: true, phase: 'ground', hdg: th, kt: 0 });
    put(T, { id: 'pk', callsign: 'APJ1', type: 'A21N', ...PK, alt_ft: 0, ground: true, phase: 'ground', hdg: 300, kt: 0 });
    put(T, { id: 'cl', callsign: 'JAL500', type: 'B763', lat: cl0[0] + Math.cos(a - Math.PI / 2) * rcl / M, lon: cl0[1] + Math.sin(a - Math.PI / 2) * rcl / ml, hdg: h, kt: 220, alt_ft: 3000, ground: false, fpm: 0, phase: 'arr' });
  }
  A3.snaps = Object.keys(snaps).map(Number).sort((a, b) => a - b).map(t => ({ t, planes: snaps[t] }));
  A3.poll && clearInterval(A3.poll); A3.timer && clearInterval(A3.timer); A3.timer = null; a3Poll = async () => {}; A3.dirty = true;
})"""
# 見せる時刻＝今−A3_DELAY。止めた時計を「見せる時刻が t（T0 からの秒）」に合わせ、そこまで 1/15 秒ずつ進めて描く（姿勢は少しずつ動くので）
STEP = """async ([t, pre]) => { const T0 = window.__T0; const end = T0 + t * 1000 + A3_DELAY; let cur = end - (pre || 4) * 1000;
  for(; cur <= end; cur += 66){ window.__T = cur; A3.dirty = true; await new Promise(r => requestAnimationFrame(() => r())); }
  window.__T = end; A3.dirty = true; await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }"""
# 機体の今の様子：姿勢・車輪のいちばん下（世界の y）・脚の大きさ・ほかの部品のいちばん下・その所の地面
POSE = """id => { const T = A3.THREE, o = A3.objs.get(id); if(!o) return null; o.g.updateMatrixWorld(true);
  const hd = o.g.getObjectByName('hd'), gh = o.g.getObjectByName('gearHD'); let by = Infinity;
  let wy = Infinity; const v = new T.Vector3(); if(gh && gh.visible) gh.traverse(c => { if(c.isMesh){ const a = c.geometry.attributes.position; for(let i = 0; i < a.count; i++){ v.fromBufferAttribute(a, i).applyMatrix4(c.matrixWorld); if(v.y < wy) wy = v.y; } } });
  if(hd) hd.traverse(c => { if(c.isMesh){ let q = c; let inGear = false; for(; q; q = q.parent) if(q === gh) inGear = true; if(inGear) return; const a = c.geometry.attributes.position; for(let i = 0; i < a.count; i += 3){ v.fromBufferAttribute(a, i).applyMatrix4(c.matrixWorld); if(v.y < by) by = v.y; } } });
  const x = o.g.position.x, z = o.g.position.z;
  return { pt: o.pt || 0, bk: o.bk || 0, gr: o.gr == null ? null : o.gr, gvis: !!(gh && gh.visible), lo: !!(o.lo && o.lo.visible), far: o.cd, gsc: gh ? gh.scale.y : null, wheel: isFinite(wy) ? wy : null, body: isFinite(by) ? by : null,
    surf: typeof a3SurfY === 'function' ? a3SurfY(x, z) : 0, y: o.g.position.y, sink: o.sk || 0, glb: hd ? hd.userData.glb || null : null, hd: !!(hd && hd.visible), alt: o.p.alt_ft, kt: o.p.kt, ground: !!o.p.ground,
    acc: (() => { let c = null; if(hd) hd.traverse(m => { if(m.isMesh && m.userData.acc && c == null) c = m.material.color.getHex(); }); return c; })() }; }"""
FOLLOW = "([id, side, k, up, yaw]) => { a3Select(id, true); A3.fside = side; A3.fk = k; A3.fup = up; A3.yaw = yaw; A3.card = false; a3Sheet && a3Sheet(); a3Aux(); A3.dirty = true; }"
async def main():
    r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'kin', 'a3kin.test.mjs')], capture_output=True, text=True)
    check('0 動きの計算の単体テスト（tests/kin/a3kin.test.mjs）', r.returncode == 0, (r.stdout.strip().splitlines() or [r.stderr[-300:]])[-1])
    r = subprocess.run(['node', os.path.join(ROOT, 'tools', 'planes', 'gear_y.mjs'), '--check'], capture_output=True, text=True)
    check('0 planes.json の脚の値（gearY・legAdd・mainX・noseX）が glb から測った値と同じ', r.returncode == 0, (r.stdout.strip().splitlines() or [r.stderr[-300:]])[-1])
    if not os.path.exists(THREE) or not os.path.exists(MESHOPT): print('three.js か meshopt の部品がないので飛ばす'); sys.exit(1)
    port = serve(); allerr = []; os.makedirs(SHOTS, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        for sky in ('day', 'night'):
            c, pg, errs = await open3d(b, port, sky)
            tk = await pg.evaluate("window.__TK")
            # 1 地上の機体：横から
            await pg.evaluate(STEP, [10, 2])
            await pg.evaluate(FOLLOW, ['pk', 1, .42, .25, 0]); await pg.evaluate(STEP, [10.5, .5]); await pg.wait_for_timeout(800); await pg.evaluate(STEP, [10.6, .1])
            pk = await pg.evaluate(POSE, 'pk'); tx = await pg.evaluate(POSE, 'tx')
            if sky == 'day':
                print('駐機場', pk); print('誘導路', tx)
                check('1 駐機場の機体（A21N・glb）の車輪のいちばん下が駐機場の地面の高さ（±0.1m）', pk and pk['glb'] == 'A21N' and pk['wheel'] is not None and abs(pk['wheel'] - pk['surf']) <= .1 and pk['surf'] >= .7, pk and (pk['wheel'], pk['surf']))
                check('1 エンジンなどほかの部品も地面に埋まらない（車輪より下に出る機種は脚を伸ばした）', pk and pk['body'] is not None and pk['body'] >= pk['surf'] - .02, pk and (pk['body'], pk['surf']))
                po = await pg.evaluate("(A3.gndMats || []).map(m => m.polygonOffsetFactor)")
                check('1 追う視点では地面の重ね順の補正の傾きの分を外す（地面が機体の下の方を覆わない）', po and all(f == 0 for f in po), po)
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-ground-side-390.png'))
            # 2 離陸：Vr の少し前・Vr から 1.5秒・3.5秒・浮いたあと
            await pg.evaluate(FOLLOW, ['tk', 1, .55, .3, 0])
            res = {}
            for name, t in (('before', tk['vr'] - 1.5), ('r15', tk['vr'] + 1.5), ('r35', tk['vr'] + 3.0)):
                await pg.evaluate(STEP, [t, 5 if name == 'before' else 3]); res[name] = await pg.evaluate(POSE, 'tk')
            if sky == 'day':
                print('離陸', {k: (round(v['pt'], 1), round(v['wheel'] - v['surf'], 2) if v['wheel'] is not None else None, round(v['kt'])) for k, v in res.items()})
                check('2 Vr の前は機首を上げない', abs(res['before']['pt']) < .5, res['before']['pt'])
                check('2 Vr から 1.5秒で機首は途中（3〜7度）', 3 <= res['r15']['pt'] <= 7, res['r15']['pt'])
                check('2 Vr から約3秒で 7〜10度', 7 <= res['r35']['pt'] <= 10.5, res['r35']['pt'])
                check('2 機首を上げているあいだ主脚は地面のまま（±0.15m）', all(v['wheel'] is not None and abs(v['wheel'] - v['surf']) <= .15 for v in (res['r15'], res['r35'])), [(round(v['wheel'], 2), v['surf']) for v in (res['r15'], res['r35'])])
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-takeoff-rotate-390.png'))
            # 4 脚：離陸後 400ft では出したまま・700ft でしまう（約4秒かけて）
            t400 = tk['t1'] + 400 / (2500 / 60); t800 = tk['t1'] + 800 / (2500 / 60)
            await pg.evaluate(STEP, [t400, 4]); g400 = await pg.evaluate(POSE, 'tk')
            await pg.evaluate(STEP, [t800, 6]); g800 = await pg.evaluate(POSE, 'tk')
            if sky == 'day':
                print('脚（離陸）', (g400['alt'], g400['gr'], g400['gvis']), (g800['alt'], g800['gr'], g800['gvis']))
                check('4 離陸のあと 400ft（約120m）は脚を出したまま', g400['gvis'] and (g400['gr'] or 0) > .95, (g400['alt'], g400['gr']))
                check('4 800ft（約240m）ではしまい終わっている（500ft でしまい始め、約4秒）', not g800['gvis'] or (g800['gr'] or 0) < .05, (g800['alt'], g800['gr']))
                check('2 浮いたあとは上昇の角度（8〜15度）', 8 <= g400['pt'] <= 15, g400['pt'])
            # 3 着陸：接地の前・接地から 0.15秒（沈む）・0.6秒・4.5秒（前輪を下ろした）
            await pg.evaluate(FOLLOW, ['ld', 1, .55, .3, 0])
            ld = await pg.evaluate("window.__LD"); TD = (ld['td'] - await pg.evaluate("window.__T0")) / 1000
            t1200 = TD - (1200 * .3048 / 0.0524) / (140 * .5144); t800a = TD - (800 * .3048 / 0.0524) / (140 * .5144)
            await pg.evaluate(STEP, [t1200, 4]); l1200 = await pg.evaluate(POSE, 'ld')
            await pg.evaluate(STEP, [t800a, 6]); l800 = await pg.evaluate(POSE, 'ld')
            await pg.evaluate(STEP, [TD - .5, 6]); lb = await pg.evaluate(POSE, 'ld')
            if sky == 'day': await pg.screenshot(path=os.path.join(SHOTS, 'day-landing-flare-390.png'))
            await pg.evaluate(STEP, [TD + .12, .6]); l1 = await pg.evaluate(POSE, 'ld')
            await pg.evaluate(STEP, [TD + .7, .55]); l2 = await pg.evaluate(POSE, 'ld')
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-landing-touchdown-390.png'))
            await pg.evaluate(STEP, [TD + 4.6, 3.9]); l3 = await pg.evaluate(POSE, 'ld')
            if sky == 'day':
                print('着陸', [(round(v['pt'], 1), round(v['sink'], 2), v['ground'], round(v['alt'] or 0)) for v in (lb, l1, l2, l3)])
                print('脚（着陸）', (l1200['alt'], l1200['gr']), (l800['alt'], l800['gr']))
                check('4 着陸前 1,200ft（約370m）は脚をしまったまま', (l1200['gr'] or 0) < .05, (l1200['alt'], l1200['gr']))
                check('4 800ft（約240m）では出し終わっている（1,000ft で出し始め）', l800['gvis'] and (l800['gr'] or 0) > .95, (l800['alt'], l800['gr']))
                check('3 接地の直前は機首を上げている（引き起こし 3〜7度）', 3 <= lb['pt'] <= 7.5, lb['pt'])
                check('3 接地から 0.12秒で少し沈む', l1['sink'] > .3, l1['sink'])
                check('3 0.7秒で沈みは戻っている（0.3秒ほど）', l2['sink'] < .05, l2['sink'])
                check('3 接地から約4.5秒で機首を下ろし終わる（約3秒で）', abs(l3['pt']) < .5 and l2['pt'] > 2, (l2['pt'], l3['pt']))
                check('3 接地のあとも車輪は地面の高さ（±0.15m）', l3['wheel'] is not None and abs(l3['wheel'] - l3['surf']) <= .15, (l3['wheel'], l3['surf']))
            # 5 旋回の傾き
            await pg.evaluate(STEP, [30, 6]); cl = await pg.evaluate(POSE, 'cl')
            if sky == 'day':
                check('5 旋回（220kt・3度/秒）は右へ傾く・最大 25度', 15 <= cl['bk'] <= 25.01, cl['bk'])
                check('5 地上の機体は傾けない', abs(pk['bk']) < .01 and abs(res['r35']['bk']) < .01, (pk['bk'], res['r35']['bk']))
            # 6 夜の色
            if sky == 'night':
                inf = await pg.evaluate(POSE, 'tk'); inf2 = await pg.evaluate(POSE, 'ld')
                def hue(hx):
                    r_, g_, b_ = (hx >> 16) & 255, (hx >> 8) & 255, hx & 255; return (r_, g_, b_)
                a, j = hue(inf['acc'] or 0), hue(inf2['acc'] or 0)
                check('6 夜も ANA の尾翼は青みが分かる（真っ白にしない）', a[2] > a[0] + 30 and a != (0xF0, 0xF2, 0xF5), a)
                check('6 夜も JAL の尾翼は赤みが分かる', j[0] > j[2] + 30, j)
            # 7 札：追っている時、ほかの機体の札が上のカードに隠れない
            await pg.evaluate(FOLLOW, ['tk', 0, 1, 1, 0]); await pg.evaluate(STEP, [tk['t1'] + 25, 3]); await pg.wait_for_timeout(500)
            lab = await pg.evaluate("""(() => { const st = document.getElementById('a3Stage').getBoundingClientRect(), bn = document.getElementById('a3Ban'); const br = bn && !bn.hidden ? bn.getBoundingClientRect() : null;
              return { ban: br ? [br.left, br.top, br.right, br.bottom] : null, tags: [...document.querySelectorAll('#a3Labels .a3tag')].map(e => { const r = e.getBoundingClientRect(); return [e.textContent, r.left, r.top, r.right, r.bottom]; }) }; })()""")
            # 札を必ず1つ確かめる：追う機体の少し上の空の機体を作って、カードの裏に来る所へ置く
            hid = await pg.evaluate("""(() => { const o = A3.objs.get('tk'); const T = A3.THREE, st = document.getElementById('a3Stage'), H = st.clientHeight, W = st.clientWidth, bn = document.getElementById('a3Ban').getBoundingClientRect(), s0 = st.getBoundingClientRect();
              const yb = bn.top - s0.top + 10; const v = new T.Vector3(0, -(yb / H) * 2 + 1, .98).unproject(A3.cam);
              window.__probe = { y: yb }; const ray = v.sub(A3.cam.position).normalize(), p = A3.cam.position.clone().add(ray.multiplyScalar(2500)); const ml = 111320 * Math.cos(35.55 * D2R);
              const pl = { id: 'lb', callsign: 'JAL777', type: 'B738', lat: A3_C[0] - p.z / 110574, lon: A3_C[1] + p.x / ml, alt_ft: p.y / .3048, hdg: 0, kt: 250, fpm: 0, ground: false, phase: 'arr', dist_km: 3, trail: [] };
              for(const s of A3.snaps) s.planes.push({ ...pl }); return pl.alt_ft; })()""")
            await pg.evaluate("A3.dirty = true"); await pg.wait_for_timeout(600)
            lab = await pg.evaluate("""(() => { const bn = document.getElementById('a3Ban'); const br = bn && !bn.hidden ? bn.getBoundingClientRect() : null; const e = document.querySelector('#a3Labels .a3tag[data-a3-pick="lb"]'); const o = A3.objs.get('lb');
              const r = e ? e.getBoundingClientRect() : null, s0 = document.getElementById('a3Stage').getBoundingClientRect(); return { ban: br && [br.left, br.top, br.right, br.bottom], tag: r && [e.textContent, r.left, r.top, r.right, r.bottom], sy: o && o.sy != null ? o.sy + s0.top : null }; })()""")
            if sky == 'day':
                print('札', lab)
                ok = lab['ban'] and lab['tag'] and (lab['tag'][2] >= lab['ban'][3] - .5)
                check('7 追っている時、カードの裏に来る機体の札はカードの下に出す（隠れない）', ok, lab)
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-follow-label-390.png'))
            allerr += errs; await c.close()
        # 8 離陸の動画（約10秒・本物の時計。Vr の約4秒前から）
        if VIDEO:
            vd = os.path.join(BASE, 'a3-motion-video'); shutil.rmtree(vd, ignore_errors=True)
            c, pg, errs = await open3d(b, port, 'day', 390, 844, video=vd)
            tk = await pg.evaluate("window.__TK")
            await pg.evaluate(FOLLOW, ['tk', 1, .6, .35, -0.35])
            # 本物の時計で進める：見せる時刻が Vr−4秒 になるよう T0 をずらす
            await pg.evaluate("t => { window.__T = null; const want = Date.now() - A3_DELAY - t * 1000; window.__T0base = want; }", tk['vr'] - 4)
            await pg.evaluate(SEED, 0); await pg.evaluate("A3.dirty = true")
            await pg.wait_for_timeout(13000)
            path = await pg.video.path(); allerr += errs; await c.close()
            out = os.path.join(SHOTS, 'takeoff-day-390.mp4')   # 読み込みの所を除いた最後の約11秒（Vr の約4秒前から）を H.264 に
            r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-sseof', '-11', '-i', path, '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '26', '-pix_fmt', 'yuv420p', '-an', out], capture_output=True, text=True)
            if r.returncode != 0: out = os.path.join(SHOTS, 'takeoff-day-390.webm'); shutil.copy(path, out)
            print('動画', out, os.path.getsize(out))
        await b.close()
    print('JS のエラー', allerr)
    if allerr: fails.append('JS のエラー')
    print('全部成功' if not fails else 'errors ' + str(fails))
    sys.exit(1 if fails else 0)
asyncio.run(main())
