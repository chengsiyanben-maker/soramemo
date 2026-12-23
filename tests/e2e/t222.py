import os, sys, subprocess, shutil, threading, functools, http.server, socketserver
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.abspath(os.path.join(HERE,'..','..')); APP=os.path.join(ROOT,'ios-app'); WWW=os.path.join(APP,'www')
# iPhone のアプリの中身（ios-app/www）は、外の CDN（cdn.jsdelivr.net）を使わずに部品を読む（12/4 store-ready・ストアに出す前の宿題）
#   1 build_www.mjs が通り、www/vendor に部品と使用許諾の文がある
#   2 www/index.html に CDN の部品の URL が残っていない（マイクの文字起こしの transformers だけ CDN のまま）
#   3 書き換えた内側の script の sha256 が CSP と合っている（CSP の違反が出ない・本体の render が動く）
#   4 CDN を全部止めても、サーバーの部品（supabase-js）・地図（leaflet・maplibre）・3D（three・meshopt）・バーコード（zxing）が読める
#   5 ODPT のデータの時刻（odpt_feed_at）は、運用タブを開かなくても読み、運用の「出典と注意」にも「○時○分時点」が出る
#   6 振り返りの共有画像の出典に「時刻表 ○月○日時点」（今日でも日付で書く）
#   Supabase には接続しない（*.supabase.co への通信は止める）
import asyncio
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
def build():
    if not os.path.exists(os.path.join(ROOT,'web','index.html')):
        subprocess.run(['node','tools/build.mjs'], cwd=ROOT, check=True)
    if not os.path.exists(os.path.join(APP,'node_modules','@capacitor','core')) or not os.path.exists(os.path.join(APP,'node_modules','three')):
        subprocess.run(['npm','ci','--silent'], cwd=APP, check=True)
    r = subprocess.run(['node','build_www.mjs'], cwd=APP, capture_output=True, text=True)
    return r
FAKE_CAP = "window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: () => ({}), Plugins: {} };"
async def main():
    r = build()
    check('1 build_www.mjs が通る', r.returncode == 0, (r.stdout + r.stderr).strip()[-300:])
    if r.returncode: return
    V = os.path.join(WWW,'vendor')
    need = ['supabase.js','three.module.min.js','meshopt_decoder.module.js','leaflet/leaflet.js','leaflet/leaflet.css','leaflet/images/marker-icon.png','maplibre-gl.js','maplibre-gl.css','leaflet-maplibre-gl.js','zxing.min.js','LICENSES.txt']
    miss = [n for n in need if not os.path.exists(os.path.join(V, n))]
    check('1 vendor に部品がそろう', not miss, miss)
    lic = open(os.path.join(V,'LICENSES.txt'), encoding='utf-8').read()
    check('1 使用許諾の文に6つの部品', all(('===== ' + n + '@') in lic for n in ['@supabase/supabase-js','three','leaflet','maplibre-gl','@maplibre/maplibre-gl-leaflet','@zxing/library']))
    html = open(os.path.join(WWW,'index.html'), encoding='utf-8').read()
    import re
    left = sorted(set(re.findall(r'https://cdn\.jsdelivr\.net/npm/[^"`\'\s)]+', html)))
    check('2 CDN の部品は transformers だけ残る', left == ['https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.0.2'], left)
    check('2 capacitor.js を config.js の前に読む', html.find('<script src="capacitor.js"></script><script src="config.js"></script>') > 0)
    check('2 サービスワーカーと manifest は入れない', not os.path.exists(os.path.join(WWW,'sw.js')) and 'rel="manifest"' not in html)
    # http で配る（Capacitor の capacitor://localhost と同じく、同じ場所から相対で読む）
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    handler = functools.partial(Quiet, directory=WWW)
    srv = socketserver.ThreadingTCPServer(('127.0.0.1', 0), handler); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        async with async_playwright() as p:
            b = await p.chromium.launch(); c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo')
            await c.route(f'http://127.0.0.1:{port}/capacitor.js', lambda route: route.fulfill(body=FAKE_CAP, content_type='application/javascript'))   # 本物の capacitor.js はブラウザでは「アプリでない」と答えるので、iPhone のふりをする
            await c.add_init_script("localStorage.setItem('soramemo.onboarded','1'); window.__csp = []; document.addEventListener('securitypolicyviolation', e => __csp.push(e.violatedDirective + ' ' + e.blockedURI));")
            cdn = []; errs = []
            async def stop_cdn(route): cdn.append(route.request.url); await route.abort()
            await c.route('https://cdn.jsdelivr.net/**', stop_cdn)
            await c.route('https://*.supabase.co/**', lambda route: route.abort())
            import datetime
            now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
            feed = '{"status_at":"%s","timetable_at":"%s"}' % (now.isoformat(), (now - datetime.timedelta(days=1)).isoformat())
            odpt = []
            async def odpt_at(route): odpt.append(1); await route.fulfill(body=feed, content_type='application/json')
            await c.route('https://*.supabase.co/rest/v1/rpc/odpt_feed_at', odpt_at)
            await c.route('https://cyberjapandata.gsi.go.jp/**', lambda route: route.abort())
            await c.route('https://gsi-cyberjapan.github.io/**', lambda route: route.abort())
            pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(f'http://127.0.0.1:{port}/index.html'); await pg.wait_for_load_state('load')
            await pg.wait_for_function('typeof render === "function"', timeout=20000)
            await pg.wait_for_function('!!(window.supabase && window.supabase.createClient)', timeout=20000)
            check('4 supabase-js が中から読める', True)
            check('3 アプリの印が付く（NATIVE）', await pg.evaluate("document.documentElement.dataset.native === 'ios'"))
            res = await pg.evaluate("""async () => { const o = {};
              try{ const T = await import(A3_THREE); o.three = T.REVISION; }catch(e){ o.three = 'NG ' + e.message; }
              try{ const M = await import(A3_MESHOPT); o.meshopt = !!(M.MeshoptDecoder); }catch(e){ o.meshopt = 'NG ' + e.message; }
              try{ await loadScript(LEAFLET.js); o.leaflet = !!(window.L && L.map); }catch(e){ o.leaflet = 'NG'; }
              try{ await loadScript(MAPLIBRE.js); o.maplibre = !!window.maplibregl; }catch(e){ o.maplibre = 'NG'; }
              try{ await loadScript(ZXING_JS); o.zxing = !!window.ZXing; }catch(e){ o.zxing = 'NG'; }
              o.css = await fetch(LEAFLET.css).then(r => r.ok, () => false);
              o.mcss = await fetch(MAPLIBRE.css).then(r => r.ok, () => false);
              o.urls = [A3_THREE, A3_MESHOPT, LEAFLET.js, MAPLIBRE.js, MAPLIBRE.bridge, ZXING_JS, SUPABASE_JS].every(u => u.startsWith('./vendor/'));
              return o; }""")
            check('4 three.js（r160）', res.get('three') == '160', res.get('three'))
            check('4 meshopt', res.get('meshopt') is True, res.get('meshopt'))
            check('4 leaflet', res.get('leaflet') is True and res.get('css') is True)
            check('4 maplibre', res.get('maplibre') is True and res.get('mcss') is True)
            check('4 zxing', res.get('zxing') is True)
            check('2 部品の場所はどれも ./vendor/', res.get('urls') is True)
            check('4 CDN へは1回も取りに行かない', not cdn, cdn[:4])
            for _ in range(60):   # wait_for_function は CSP（eval なし）で使えないので、ここで待つ
                if await pg.evaluate('!!(ODPT_AT && ODPT_AT.status)'): break
                await pg.wait_for_timeout(250)
            check('5 開いて少しあとに odpt_feed_at を1回読む', len(odpt) == 1, len(odpt))
            check('5 出典の文に「○時○分時点」', await pg.evaluate("/運航情報 \\d+時\\d\\d分・時刻表 \\d+月\\d+日時点/.test(ODPT_CREDIT)"), await pg.evaluate('ODPT_CREDIT.slice(0, 80)'))
            hub = await pg.evaluate("(() => { opsHubSrc(); const t = document.getElementById('dOpsSrcBody').textContent; document.getElementById('dOpsSrc').close(); return t; })()")
            check('5 運用の「出典と注意」にも時刻', '運航情報' in hub and '時点' in hub, hub[hub.find('便・遅れ'):hub.find('便・遅れ') + 70])
            yd = await pg.evaluate("""async () => { const at = ydayOdptAt(); let ok = false;
              try{ const cv = await ydayCard({ day:'2026-12-03', flights:420, late:31, cancelled:2, avg_delay:24, modes:{} }, 'HND'); ok = !!(cv && cv.width); }catch(e){ ok = 'NG ' + e.message; }
              return { at, ok }; }""")
            import re as _re
            check('6 共有画像の出典に時刻表の日付', bool(_re.fullmatch(r'（時刻表 \d+月\d+日時点）', yd['at'])), yd['at'])
            check('6 共有画像が描ける', yd['ok'] is True, yd['ok'])
            # 運用の地図の下地：MapLibre の層が乗り、国土地理院の出典が残る（12/24：部品を新しくしたら、出典が消えたことがある）
            mp = await pg.evaluate("""async () => { const el = document.createElement('div'); el.style.cssText = 'width:300px;height:300px'; document.body.appendChild(el);
              const keep = OPS_MAP, m = OPS_MAP = L.map(el).setView([35.6, 139.8], 10); await opsBaseMap(); await new Promise(r => setTimeout(r, 500));
              const o = { gl:!!el.querySelector('.maplibregl-canvas'), at:el.querySelector('.leaflet-control-attribution').textContent }; m.remove(); el.remove(); OPS_MAP = keep; return o; }""")
            check('7 運用の地図の下地と、国土地理院の出典', mp['gl'] and mp['at'].count('国土地理院') == 1, mp)
            csp = await pg.evaluate('window.__csp')
            check('3 CSP の違反がない', not [x for x in csp if 'supabase' not in x and 'gsi' not in x], csp[:4])
            check('3 ページのエラーがない', not [e for e in errs if 'fetch' not in e.lower() and 'network' not in e.lower()], errs[:3])
            await b.close()
    finally:
        srv.shutdown()
asyncio.run(main())
print('---'); print('NG:', fails) if fails else print('全部成功')
sys.exit(1 if fails else 0)
