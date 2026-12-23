import os, sys, json, shutil, asyncio, threading, functools, http.server, math
from playwright.async_api import async_playwright
# t290 12/23 本人「見直すときを動画みたいに機体の三人称視点で見れるように、途切れているところは連続性を持たせてほしい」
#   1 位置が届かなかった間（羽田→高知の便のように数分ずつ5回）も、1秒ごとに見て位置・向き・高さが飛ばずにつながる。その間は「推定」
#   2 記録の点・距離・最高の値は変えない。地図の道すじは、補った間だけ点線
#   3 「3D（機体の後ろから）」で機体の3Dが出て、カメラは機体の後ろ上。地面より下にもぐらない（記録の高さが -50m でも）
#   4 3D のまま ▶ で進む・補った間は「推定」の札・閉じると描き手を片づける
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'glog3d'); SHOTS = os.environ.get('SORAMEMO_SHOTS')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); MESHOPT = os.path.join(BASE, 'meshopt_decoder-0.160.0.module.js')
sys.path.insert(0, HERE); from three_local import ensure_three; ensure_three(THREE)
if not os.path.exists(MESHOPT):
    import urllib.request
    try: open(MESHOPT, 'wb').write(urllib.request.urlopen('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', timeout=30).read())
    except Exception as e: print('meshopt の部品を取れない:', e)
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:400]) if detail != '' else ''))
    if not ok: fails.append(name)
def serve():
    shutil.rmtree(WORK, ignore_errors=True); shutil.copytree(WEB, WORK)
    open(os.path.join(WORK, 'config.js'), 'w').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK))
    threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv.server_address[1]
# 羽田(35.55,139.78)→高知(33.55,133.67) のような道すじ。4秒おき。届かなかった間：16:39〜16:46、16:49〜16:53、16:58〜17:06、17:22〜17:26、17:40〜17:44
LOG = """(() => { const t0 = Date.parse('2026-12-23T16:33:00+09:00'), t1 = Date.parse('2026-12-23T17:58:00+09:00'), p = [];
  const G = [['16:39','16:46'],['16:49','16:53'],['16:58','17:06'],['17:22','17:26'],['17:40','17:44']].map(([a, b]) => [Date.parse('2026-12-23T' + a + ':00+09:00'), Date.parse('2026-12-23T' + b + ':00+09:00')]);
  // 地上で4分・離陸して西へ大きく回る・降りる
  for(let t = t0; t <= t1; t += 4000){ if(G.some(([a, b]) => t > a && t < b)) continue;
    const f = (t - t0) / (t1 - t0), m = Math.max(0, Math.min(1, (f - .05) / .9));
    const lat = 35.55 - 2.0 * m + .35 * Math.sin(Math.PI * m), lon = 139.78 - 6.11 * (m * m * (3 - 2 * m));
    const alt = f < .05 ? 5 : f > .97 ? -50 : 7500 * Math.min(1, Math.sin(Math.PI * Math.min(1, (f - .05) / .92)) * 1.6);
    p.push([t, +lat.toFixed(5), +lon.toFixed(5), Math.round(alt), null]); }
  localStorage.setItem('soramemo.gpslog', JSON.stringify([{ id:'gk', start:t0, end:t1, stop:t1, label:'JL 495 羽田→高知', p }]));
  return p.length; })()"""
async def main():
    port = serve(); errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo', bypass_csp=True)
        await c.add_init_script("localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');")
        H = {'Access-Control-Allow-Origin': '*'}
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
        await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/build/**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers=H))
        await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', lambda r: r.fulfill(path=MESHOPT, content_type='application/javascript', headers=H))
        await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.fulfill(status=404, body=''))
        await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers=H))
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(f'http://127.0.0.1:{port}/index.html'); await pg.wait_for_function('typeof gpsOpen === "function"', timeout=30000); await pg.wait_for_timeout(800)
        n = await pg.evaluate(LOG)
        before = await pg.evaluate("localStorage.getItem('soramemo.gpslog')")
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); gpsOpen('log')"); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="open"][data-id="gk"]'); await pg.wait_for_timeout(400)
        r = await pg.evaluate("""(() => { const pa = glogPath(glogCur()); let jump = 0, turn = 0, est = 0, altJump = 0, prev = null;
          for(let t = pa.t0; t <= pa.t1; t += 1){ const a = pa.at(t);
            if(prev){ jump = Math.max(jump, Math.hypot(a.x - prev.x, a.y - prev.y)); altJump = Math.max(altJump, Math.abs(a.alt - prev.alt));
              if(a.v > 60 && prev.v > 60){ let d = Math.abs(a.deg - prev.deg); d = Math.min(d, 360 - d); turn = Math.max(turn, d); } }
            if(a.est) est++; prev = a; }
          const g = pa.at(Date.parse('2026-12-23T17:02:00+09:00') / 1000);
          return { gaps:pa.gaps.length, jump:Math.round(jump), turn:+turn.toFixed(1), altJump:Math.round(altJump), est, midEst:g.est, midAlt:Math.round(g.alt) }; })()""")
        check('1 1秒ごとに見て位置・向き・高さが飛ばない（届かなかった間は推定）', r['gaps'] == 5 and r['jump'] < 400 and r['turn'] < 6 and r['altJump'] < 40 and r['est'] > 1500 and r['midEst'] and r['midAlt'] > 5000, r)
        r = await pg.evaluate("""(() => ({ dash:document.querySelectorAll('#glogSvg polyline[stroke-dasharray]').length, solid:document.querySelectorAll('#glogSvg polyline:not([stroke-dasharray])').length,
          same:localStorage.getItem('soramemo.gpslog'), txt:document.querySelector('#gpsBody').innerText }))()""")
        check('2 記録は変えない・補った間だけ点線', r['dash'] == 5 and r['solid'] == 6 and r['same'] == before, {k: v for k, v in r.items() if k != 'same' and k != 'txt'})
        await pg.evaluate("const e = document.querySelector('#glogRng'), pa = glogPath(glogCur()); e.value = Math.round((Date.parse('2026-12-23T17:02:00+09:00') / 1000 - pa.t0) / (pa.t1 - pa.t0) * 1000); e.dispatchEvent(new Event('input', { bubbles:true }))")
        await pg.wait_for_timeout(150)
        r = await pg.evaluate("document.querySelector('#glogNow').innerText.replace(/\\n/g, ' ')")
        check('2 補った間の高さ・速さに「推定」', '推定' in r and '17:0' in r, r)
        if SHOTS: await pg.screenshot(path=os.path.join(SHOTS, 't290-2d-gap.png'))
        await pg.click('[data-glog="v3"]')
        try: await pg.wait_for_function("GLOG3 && GLOG3.pl && document.querySelector('#glog3Load').hidden", timeout=30000)
        except Exception: pass
        await pg.wait_for_timeout(600)
        r = await pg.evaluate("""(() => { const G = GLOG3; if(!G || !G.pl) return { ok:false, load:document.querySelector('#glog3Load') && document.querySelector('#glog3Load').innerText };
          const a = G.a, fx = Math.sin(a.h), fz = -Math.cos(a.h), dx = G.cam.position.x - G.pl.position.x, dz = G.cam.position.z - G.pl.position.z;
          return { ok:true, map:document.querySelector('#glogLeaf').hidden, est:!document.querySelector('#glog3Est').hidden, behind:dx * fx + dz * fz < 0, above:G.cam.position.y > G.pl.position.y,
            inf:document.querySelector('#glog3Inf').textContent, fol:document.querySelector('#glogFolB').hidden }; })()""")
        check('3 3D：機体が出て、カメラは機体の後ろ上・地図は隠れる', r.get('ok') and r['map'] and r['behind'] and r['above'] and r['fol'] and '737-800' in r['inf'], r)
        check('4 補った間は3Dに「推定」の札', r.get('ok') and r['est'], r)
        px = await pg.evaluate("""(() => { const cv = document.querySelector('#glog3Cv'); GLOG3.draw(); const g = document.createElement('canvas'); g.width = 60; g.height = 60; const x = g.getContext('2d'); x.drawImage(cv, 0, 0, 60, 60);
          const d = x.getImageData(0, 0, 60, 60).data, s = new Set(); for(let i = 0; i < d.length; i += 4) s.add((d[i] >> 4) + ',' + (d[i + 1] >> 4) + ',' + (d[i + 2] >> 4)); return s.size; })()""")
        check('3 3D の絵が描かれている（色が1色でない）', px > 8, px)
        if SHOTS: await pg.screenshot(path=os.path.join(SHOTS, 't290-3d-gap.png'))
        # 最後（記録の高さ -50m）：地面の上
        await pg.evaluate("const e = document.querySelector('#glogRng'); e.value = 1000; e.dispatchEvent(new Event('input', { bubbles:true }))"); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ y:GLOG3.pl.position.y, cy:GLOG3.cam.position.y, alt:GLOG3.a.alt })")
        check('3 記録の高さが -50m でも、機体とカメラは地面の上', r['alt'] < 0 and r['y'] >= 0 and r['cy'] >= 2, r)
        if SHOTS: await pg.screenshot(path=os.path.join(SHOTS, 't290-3d-end.png'))
        await pg.evaluate("const e = document.querySelector('#glogRng'); e.value = 300; e.dispatchEvent(new Event('input', { bubbles:true })); GLOG_SPEED = 240"); await pg.wait_for_timeout(100)
        t0 = await pg.evaluate("GLOG_PLAY.t"); await pg.click('#glogPlayB'); await pg.wait_for_timeout(1500)
        r = await pg.evaluate(f"({{ d:GLOG_PLAY.t - {t0}, on:GLOG_PLAY.on }})")
        check('4 3D のまま ▶ で進む（×240 で1.5秒 ≒ 6分）', r['on'] and 200 < r['d'] < 420, r)
        if SHOTS: await pg.screenshot(path=os.path.join(SHOTS, 't290-3d-play.png'))
        await pg.click('#glogPlayB')
        await pg.click('[data-glog="v2"]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ g:GLOG3, map:!document.querySelector('#glogLeaf').hidden, g3:document.querySelector('#glog3').hidden })")
        check('4 地図にもどると3Dを片づける', r['g'] is None and r['map'] and r['g3'], r)
        await pg.click('[data-glog="v3"]'); await pg.wait_for_function("GLOG3 && GLOG3.pl", timeout=30000)
        await pg.evaluate("document.querySelector('#dGps').close()"); await pg.wait_for_timeout(100)
        r = await pg.evaluate("GLOG3")
        check('4 閉じると描き手を片づける', r is None, r)
        await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main())
