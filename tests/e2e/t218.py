import os, sys, json, shutil, asyncio, threading, functools, http.server, subprocess
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 羽田の3D の飛行機を、本人がくれた機体の3D（glb 23機種）に置き換える（PM 12/1・checkin/a3-planes-glb）
#   0 glb を読む部品の単体テスト（tests/kin/a3glb.test.mjs・ブラウザなし）
#   1 出た機種の glb だけを読む（同じ機種は1回）・表にない機種は近い機種・A340 は手作りの形のまま
#   2 尾翼と胴の線は会社ごとの色（JAL 赤・ANA 青・ピーチ・ソラシド）・特別塗装機は昼だけ金・夜は会社の色をうっすら（12/5 t225 で変えた）
#   3 同じ機種は形を使い回す（形の数は機種の数だけ）・巡航は脚をしまう・地上は脚を出す
#   4 ページの防御設定（CSP）を外さずに開いても、圧縮を解く部品（WebAssembly）が動く
#   5 14機を出したときの重さ（こまの間隔・描く回数・三角形の数）を、手作りの形と比べる（swiftshader なので参考）
#   6 写真（390・375×667 の昼と夜）docs/pm/shots-a3-planes-glb/
#   偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'a3-planes-glb')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-a3-planes-glb')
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
async def open3d(b, port, sky='day', w=390, h=844, rm='no-preference', video=None, csp=True, noglb=False):
    kw = {'record_video_dir': video, 'record_video_size': {'width': w, 'height': h}} if video else {}
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1, timezone_id='Asia/Tokyo', bypass_csp=csp, reduced_motion=rm, **kw)
    await c.add_init_script(NEW + "Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });")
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
    await pg.evaluate(SEED); await pg.wait_for_timeout(2500)
    if not noglb: await waitf(pg, "Object.values(A3_GLB_RAW).every(r => r.st !== 'load')", timeout=40000)
    await pg.evaluate(SEED); await pg.wait_for_timeout(1500)   # 読むのを待つあいだに作り物の時刻が古くなるので、入れ直す
    return c, pg, errs
# 作り物の答えを3つ（110秒前・75秒前・5秒前）。見せる時刻は60秒前なので、75秒前と5秒前のあいだ
#   t1：旋回（北西→北・75秒で90度）・a2：着陸に向かう 1,500ft・a3：巡航 12,000ft・gp：75秒前で途切れた着陸機（34R の延長線上）
#   g1：プッシュバック（機首は東・西へ動く）・g2：誘導路を走る（形のファイルの線から 8m ずらす）
SEED = r"""(() => {
  const N = Date.now(), M = 110574, ml = 111320 * Math.cos(35.55 * D2R), mv = (p, dx, dy) => ({ lat: p.lat + dy / M, lon: p.lon + dx / ml });
  const P = o => ({ callsign: 'TST', type: 'B738', kt: 180, fpm: 0, phase: 'arr', dist_km: 9, trail: [], ...o });
  const t1a = P({ id: 't1', callsign: 'JAL101', type: 'A359', lat: 35.60, lon: 139.74, alt_ft: 4000, hdg: 270, kt: 200 }), v = 200 * 0.5144, R = v * 75 / (Math.PI / 2);
  const t1b = { ...t1a, ...mv(t1a, -R, R), hdg: 0 };
  const a2 = P({ id: 'a2', callsign: 'ANA202', type: 'B789', lat: 35.50, lon: 139.82, alt_ft: 1500, hdg: 337, kt: 150, fpm: -750 });
  const a2b = { ...a2, ...mv(a2, -Math.sin(23 * D2R) * 150 * .5144 * 70, Math.cos(23 * D2R) * 150 * .5144 * 70), alt_ft: 650 };
  const a3 = P({ id: 'a3', callsign: 'SKY303', lat: 35.63, lon: 139.90, alt_ft: 12000, hdg: 90, kt: 300, phase: 'dep' }), a3b = { ...a3, ...mv(a3, 300 * .5144 * 70, 0) };
  const r34 = HND_RWY.find(r => /^34|^16/.test(r[0]) || /^34|^16/.test(r[4])), thr = /^34/.test(r34[0]) ? [r34[1], r34[2]] : [r34[5], r34[6]], opp = /^34/.test(r34[0]) ? [r34[5], r34[6]] : [r34[1], r34[2]];
  const crs = bearing(thr, opp), back = (crs + 180) * D2R, gpp = P({ id: 'gp', callsign: 'JAL909', type: 'B738', lat: thr[0] + Math.cos(back) * 9000 / M, lon: thr[1] + Math.sin(back) * 9000 / ml, alt_ft: 2800, hdg: crs, kt: 150, fpm: -750 });
  const gp0 = { ...gpp, lat: gpp.lat - Math.cos(crs * D2R) * 150 * .5144 * 35 / M, lon: gpp.lon - Math.sin(crs * D2R) * 150 * .5144 * 35 / ml, alt_ft: 3200 };
  const g1 = { id: 'g1', callsign: 'ANA55', type: 'B763', lat: 35.5470, lon: 139.7830, alt_ft: 0, ground: true, phase: 'ground', hdg: 90, kt: 0 }, g1b = { ...g1, ...mv(g1, -25, 0), hdg: 270, kt: 3 };
  const s = A3.tws, ax = s[0], az = s[1], bx = s[2], bz = s[3], L = Math.hypot(bx - ax, bz - az), mx = (ax + bx) / 2 - (bz - az) / L * 8, mz = (az + bz) / 2 + (bx - ax) / L * 8;
  const ll = (x, z) => ({ lat: A3_C[0] - z / M, lon: A3_C[1] + x / ml }), th = (Math.atan2(bx - ax, -(bz - az)) / D2R + 360) % 360;
  const g2 = { id: 'g2', callsign: 'JAL77', type: 'B788', ...ll(mx, mz), alt_ft: 0, ground: true, phase: 'ground', hdg: (th + 8) % 360, kt: 15 };
  window.__TW = { x: mx, z: mz, hdg: th };
  const e1 = P({ id: 'e1', callsign: 'JAL2201', type: 'E190', reg: 'JA241J', lat: 35.47, lon: 139.86, alt_ft: 2400, hdg: 337, kt: 160, fpm: -700 });
  const e1b = { ...e1, ...mv(e1, -Math.sin(23 * D2R) * 160 * .5144 * 70, Math.cos(23 * D2R) * 160 * .5144 * 70), alt_ft: 1600 };
  const G = (id, cs, type, dx, dy, hdg) => ({ id, callsign: cs, type, ...mv({ lat: 35.5455, lon: 139.7800 }, dx, dy), alt_ft: 0, ground: true, phase: 'ground', hdg, kt: 0 });
  const xs = [G('x1', 'ANA1831', 'DH8D', 0, 0, 0), G('x2', 'APJ101', 'A21N', 90, 0, 0), G('x3', 'JAL501', 'B772', 180, 0, 0), G('x4', 'ANA9', 'B77W', 280, 0, 0), G('x5', 'ADO21', 'B38M', 380, 0, 0), G('x6', 'XXX1', 'A346', 470, 0, 0), G('x7', 'NOTYPE', '', 560, 0, 0)];
  window.__XS = xs.map(x => x.id);
  A3.snaps = [{ t: N - 110e3, planes: [t1a, a2, a3, gp0, g1, g2, e1, ...xs] }, { t: N - 75e3, planes: [t1a, a2, a3, gpp, g1, g2, e1, ...xs] }, { t: N - 5e3, planes: [t1b, a2b, a3b, g1b, g2, e1b, ...xs] }];
  A3.poll && clearInterval(A3.poll); A3.timer && clearInterval(A3.timer); A3.timer = null; a3Poll = async () => {};   // 本物の時計（A3.timer）も止める。止めないと空の答えで機体が消える A3.dirty = true;
})()"""
INFO = """(() => { const out = {}; for(const [id, o] of A3.objs){ const hd = o.g.getObjectByName('hd'), gh = o.g.getObjectByName('gearHD'); let acc = null;
  if(hd) hd.traverse(c => { if(c.isMesh && c.userData.acc && !acc) acc = c.material.color.getHex(); });
  out[id] = { type: o.p.type, cs: o.p.callsign, glb: hd ? hd.userData.glb || null : null, hd: !!hd, vis: !!(hd && hd.visible), acc, gear: !!(gh && gh.visible), geo: hd && hd.userData.glb ? (() => { let g = null; hd.traverse(c => { if(c.isMesh && !g) g = c.geometry.uuid; }); return g; })() : null }; }
  return out; })()"""
PERF = """(async () => { A3.r.info.autoReset = true; const ts = []; await new Promise(res => { const t0 = performance.now(); const f = t => { ts.push(t); A3.dirty = true; if(t - t0 < 4000) requestAnimationFrame(f); else res(); }; requestAnimationFrame(f); });
  const d = ts.slice(1).map((t, i) => t - ts[i]).sort((a, b) => a - b); let tri = 0, n = 0; A3.scene.traverse(o => { if(o.isMesh && o.visible) n++; });
  let pm = 0; const vis = c => { for(let x = c; x; x = x.parent) if(!x.visible) return false; return true; };
  for(const o of A3.objs.values()){ const hd = o.g.getObjectByName('hd'); if(hd && hd.visible) tri += hd.userData.tri || 0; o.g.traverse(c => { if((c.isMesh || c.isPoints) && vis(c)) pm++; }); }
  return { fps: Math.round(1000 / (d[d.length >> 1] || 1) * 10) / 10, p90: Math.round(d[Math.floor(d.length * .9)] || 0), planeDraws: pm, planeTri: Math.round(tri), planes: A3.objs.size, q: A3.q, max: A3_MAX }; })()"""
async def main():
    r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'kin', 'a3glb.test.mjs')], capture_output=True, text=True)
    check('0 glb を読む部品の単体テスト（tests/kin/a3glb.test.mjs）', r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[-300:])
    if not os.path.exists(THREE) or not os.path.exists(MESHOPT): print('three.js か meshopt の部品がないので飛ばす'); sys.exit(1)
    port = serve(); allerr = []; os.makedirs(SHOTS, exist_ok=True); perf = {}
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'])
        # 防御設定（CSP）を外さずに開く
        c, pg, errs = await open3d(b, port, csp=False)
        info = await pg.evaluate(INFO); raw = await pg.evaluate("Object.fromEntries(Object.entries(A3_GLB_RAW).map(([k, r]) => [k, { st: r.st, kb: Math.round((r.bytes || 0) / 1024), tri: r.d ? Math.round(r.d.tri) : 0 }]))")
        print('読んだ glb', sorted(pg.glbs)); print('中身', raw)
        check('4 CSP を外さずに開いても glb が解ける（WebAssembly）', raw and all(v['st'] == 'ok' for v in raw.values()) and len(raw) >= 8, raw)
        want = {'A359', 'B789', 'B738', 'B788', 'B763', 'E190', 'DH8D', 'A21N', 'B772', 'B77W', 'B38M'}
        got = [u.replace('.glb', '') for u in pg.glbs]
        check('1 出た機種の glb だけを読む・同じ機種は1回（B738 は SKY と機種なしで1回）', set(got) == want and len(got) == len(set(got)), sorted(got))
        check('1 A340（表にない・近いものもない）は手作りの形のまま', info['x6']['glb'] is None, info['x6'])
        check('1 機種が分からない機体は B738', info['x7']['glb'] == 'B738', info['x7'])
        check('1 ほかの機体はすべて glb の形', all(info[k]['glb'] for k in info if k != 'x6'), {k: v['glb'] for k, v in info.items()})
        red, blue, peach, ado = 0xC8102E, 0x13317D, 0xC2187A, 0x4C9BD6
        check('2 尾翼と線の色：JAL は赤・ANA は青・ピーチ・ソラシド', info['t1']['acc'] == red and info['a2']['acc'] == blue and info['x2']['acc'] == peach and info['x5']['acc'] == ado, {k: hex(v['acc'] or 0) for k, v in info.items()})
        check('2 スカイマークは青・色の決まっていない会社は白に近い灰色（ロゴは描かない）', info['a3']['acc'] == 0x2F5DA8 and info['x7']['acc'] == 0xE9ECEF, (hex(info['a3']['acc'] or 0), hex(info['x7']['acc'] or 0)))
        geo = await pg.evaluate("Object.keys(A3.glbTpl || {}).length")
        check('3 形は機種ごとに1つ（機体は写して使い回す）', geo == len(want), geo)
        await pg.evaluate("(() => { a3ToFree && a3ToFree(); const [x, z] = a3XZ(35.5455, 139.7830); A3.orb = { tx: x, tz: z, d: 520, p: 0.5 }; A3.orbMoved = true; A3.yaw = 0; A3.dirty = true; })()"); await pg.wait_for_timeout(2000)
        gi = await pg.evaluate(INFO)
        check('3 巡航（12,000ft）は脚をしまう・近くの地上の機体は glb の形で脚を出す', not gi['a3']['gear'] and gi['x1']['vis'] and gi['x1']['gear'] and gi['x3']['gear'], (gi['a3']['gear'], gi['x1'], gi['x3']['gear']))
        await pg.evaluate("a3Home && a3Home(); A3.dirty = true"); await pg.wait_for_timeout(1500)
        sp = await pg.evaluate("(() => { const p = { ...A3.objs.get('t1').p, reg: Object.keys(LIVERY_NAMES)[0] }; const g = a3GlbMesh(p); let c = null; g.traverse(x => { if(x.isMesh && x.userData.acc && c == null) c = x.material.color.getHex(); }); return c; })()")
        check('2 特別塗装機は昼だけ尾翼が金', sp == 0xC9A23A, hex(sp or 0))
        perf['glb'] = await pg.evaluate(PERF); print('重さ glb', perf['glb'])
        await pg.evaluate(SEED); await pg.wait_for_timeout(1500)
        await pg.evaluate("a3Select('a2', true)"); await pg.evaluate("A3.fside = 1; A3.fk = .45; A3.fup = .6; A3.yaw = -0.5; A3.dirty = true"); await pg.wait_for_timeout(2500)
        await pg.screenshot(path=os.path.join(SHOTS, 'day-approach-b789-390.png'))
        await pg.evaluate("document.querySelector('[data-a3-uncard]') && document.querySelector('[data-a3-uncard]').click()"); await pg.evaluate(SEED); await pg.wait_for_timeout(1000)
        await pg.evaluate("(() => { a3ToFree && a3ToFree(); const [x, z] = a3XZ(35.5455, 139.7830); A3.orb = { tx: x, tz: z, d: 520, p: 0.5 }; A3.orbMoved = true; A3.yaw = 0; A3.dirty = true; })()"); await pg.wait_for_timeout(2500)
        await pg.screenshot(path=os.path.join(SHOTS, 'day-ground-row-390.png'))
        allerr += errs; await c.close()
        # 比べる：glb を読めないとき（手作りの形）
        c, pg, errs = await open3d(b, port, noglb=True); await pg.wait_for_timeout(1500)
        info2 = await pg.evaluate(INFO)
        check('1 glb が読めないときは手作りの形のまま（エラーにしない）', all(not v['glb'] for v in info2.values()) and not errs, errs[:2])
        perf['old'] = await pg.evaluate(PERF); print('重さ 手作り', perf['old'])
        allerr += errs; await c.close()
        # 375×667 の昼と夜
        for sky in ('day', 'night'):
            c, pg, errs = await open3d(b, port, sky, 375, 667)
            if sky == 'night':
                inf = await pg.evaluate(INFO)
                want = await pg.evaluate("[a3FinNight(0xC8102E), a3FinNight(0x13317D)]")
                check('2 夜は尾翼の会社の色をうっすら（12/5 本人：真っ白にしない。JAL は赤み・ANA は青み）', inf['t1']['acc'] == want[0] and inf['a2']['acc'] == want[1] and want[0] != 0xF0F2F5, (hex(inf['t1']['acc'] or 0), hex(inf['a2']['acc'] or 0)))
            await pg.evaluate("a3Select('a2', true)"); await pg.evaluate("A3.fside = 1; A3.fk = .5; A3.fup = .6; A3.yaw = -0.5; A3.dirty = true"); await pg.wait_for_timeout(2500)
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-approach-375.png'))
            await pg.evaluate("document.querySelector('[data-a3-uncard]') && document.querySelector('[data-a3-uncard]').click()")
            await pg.evaluate("(() => { a3ToFree && a3ToFree(); const [x, z] = a3XZ(35.5455, 139.7830); A3.orb = { tx: x, tz: z, d: 520, p: 0.5 }; A3.orbMoved = true; A3.yaw = 0; A3.dirty = true; })()"); await pg.wait_for_timeout(2500)
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-ground-375.png'))
            await pg.evaluate("A3.fside = 0; A3.fk = 1; A3.fup = 1; A3.yaw = 0; a3Home && a3Home(); A3.dirty = true"); await pg.wait_for_timeout(2500)
            await pg.screenshot(path=os.path.join(SHOTS, f'{sky}-all-375.png'))
            allerr += errs; await c.close()
        c, pg, errs = await open3d(b, port, 'night')
        await pg.evaluate("a3Select('a2', true)"); await pg.evaluate("A3.fside = 1; A3.fk = .6; A3.fup = .6; A3.yaw = -0.5; A3.dirty = true"); await pg.wait_for_timeout(2500)
        await pg.screenshot(path=os.path.join(SHOTS, 'night-approach-390.png'))
        allerr += errs; await c.close()
        await b.close()
    json.dump(perf, open(os.path.join(SHOTS, 'perf.json'), 'w'), ensure_ascii=False, indent=1)
    print('JS のエラー', allerr)
    if allerr: fails.append('JS のエラー')
    print('fails', fails)
    print('全部成功' if not fails else 'errors ' + str(fails))
    sys.exit(1 if fails else 0)
asyncio.run(main())
