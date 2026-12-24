import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t263 12/20 本人「（フライトログの画面を）共有できるといい」「見直し機能がほしい」
#   1 ログの画面に ▶ とスライダー、「画像にして共有」がある
#   2 スライダーを動かすと、その時刻・高さ・速さが出て、道すじの印とグラフの縦線が動く
#   3 ▶ で最後まで進み、止まる
#   4 「画像にして共有」で 1080×1350 の画像の共有画面が出て、入るもの・入れないものを書く
#   5 一覧にもどると再生は止まる
#   6 12/21 本人「飛行機の形にして、追尾する形にできない？」：印は飛行機の形で進む向きに回り、「追いかける」で図が飛行機に寄る。押すと全体にもどる
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
FAKE_CAP = """
localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');
window.__cap = []; window.__buf = []; window.__ls = {}; window.__flNG = false;
const plugins = {
  Geolocation: {
    getCurrentPosition: async (o) => ({ timestamp: Date.now(), coords: { latitude: 35.5494, longitude: 139.7798, accuracy: 12 } }),
    watchPosition: async (o, cb) => { __cap.push(['geo.watch']); return 'cb-' + __cap.length; },
    clearWatch: async (o) => { __cap.push(['geo.clear']); }
  },
  FlightLog: {
    start: async (o) => { __cap.push(['fl.start', o]); if(__flNG) throw Object.assign(new Error('not implemented'), { code:'UNIMPLEMENTED' }); },
    stop: async () => { __cap.push(['fl.stop']); },
    take: async () => { __cap.push(['fl.take']); const p = __buf; __buf = []; return { points:p }; },
    addListener: async (n, f) => { __ls[n] = f; return { remove: () => { delete __ls[n]; } }; }
  },
  BackgroundGeolocation: {
    addWatcher: async (o, cb) => { __cap.push(['bg.add']); return 'bg-1'; },
    removeWatcher: async (o) => { __cap.push(['bg.remove']); }
  },
  Share: { share: async () => ({}) }, Browser: { open: async () => {} }
};
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: (n) => plugins[n], Plugins: plugins };
"""
LOG = """(() => { const t0 = Date.parse('2026-12-20T21:32:00+09:00'), p = [];
  for(let i = 0; i <= 120; i++){ const f = i / 120; p.push([t0 + i * 30000, +(42.78 - f * 7.23).toFixed(5), +(141.69 - f * 1.9).toFixed(5), Math.round(Math.sin(Math.PI * f) * 12000), Math.round(Math.sin(Math.PI * f) * 200 * 10) / 10]); }
  p[60].push('w');
  localStorage.setItem('soramemo.gpslog', JSON.stringify([{ id:'g1', start:t0, end:p[120][0], stop:p[120][0], label:'JL 516 新千歳→羽田', p }]));
})()"""
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
    if not os.path.exists(os.path.join(WORK, 'config.js')):
        open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo', offline=False); await c.add_init_script(FAKE_CAP)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.abort())
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof gpsOpen === "function" && NATIVE'); await pg.wait_for_timeout(800)
        await pg.evaluate(LOG)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); gpsOpen('log')"); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="open"][data-id="g1"]'); await pg.wait_for_timeout(400)
        r = await pg.evaluate("({ play:!!document.querySelector('#gpsBody [data-glog=play]'), rng:document.querySelector('#glogRng') && +document.querySelector('#glogRng').max, share:!!document.querySelector('#gpsBody [data-glog=share]'), cur:document.querySelectorAll('#gpsBody .glogcur').length })")
        check('1 ▶・スライダー・画像にして共有がある', r['play'] and r['rng'] == 1000 and r['share'] and r['cur'] == 2, r)
        await pg.evaluate("const e = document.querySelector('#glogRng'); e.value = 500; e.dispatchEvent(new Event('input', { bubbles:true }))"); await pg.wait_for_timeout(100)
        r = await pg.evaluate("""(() => { const s = document.querySelector('#glogCurS'), nw = document.querySelector('#glogNow').innerText.replace(/ +/g, ' ');
          const ls = [...document.querySelectorAll('#gpsBody .glogcur')].map(l => +l.getAttribute('x1'));
          return { nw, shown:s && s.style.display !== 'none' && (s.getAttribute('transform') !== null || !!(GLOG_MAP && GLOG_MAP._soraCur)), ls }; })()""")
        check('2 スライダーで時刻・高さ・速さとスタンプ・縦線が動く', '22:02' in r['nw'] and '39,370 ft' in r['nw'] and '推定' not in r['nw'] and r['shown'] and all(150 < x < 170 for x in r['ls']), r)
        r = await pg.evaluate("""(() => { const g = document.querySelector('#glogCurS'), sv = document.querySelector('#glogSvg');
          return { tf:g.getAttribute('transform'), path:!!g.querySelector('path'), vb:sv.getAttribute('viewBox'), fol:document.querySelector('#glogFolB').getAttribute('aria-pressed') }; })()""")
        import re as _re
        rot = _re.search(r'rotate\((-?\d+)\)', r['tf'] or '')
        vb = [float(x) for x in r['vb'].split()]
        check('6 飛行機の形で南南西を向き、追いかける（図が寄る）', r['path'] and rot and 190 <= int(rot.group(1)) <= 215 and r['fol'] == 'true' and vb[2] < 120 and vb[0] > 0, r)
        await pg.screenshot(path=os.path.join(WORK, 't263-screen.png'), full_page=False)
        await pg.click('#glogFolB'); await pg.wait_for_timeout(100)
        r = await pg.evaluate("({ vb:document.querySelector('#glogSvg').getAttribute('viewBox'), fol:document.querySelector('#glogFolB').getAttribute('aria-pressed'), t:document.querySelector('#glogFolB').textContent })")
        check('6 押すと全体にもどる', r['vb'] == '0 0 320 200' and r['fol'] == 'false' and r['t'] == '全体', r)
        await pg.screenshot(path=os.path.join(WORK, 't263-screen-all.png'), full_page=False)
        await pg.click('#glogFolB'); await pg.wait_for_timeout(100)
        await pg.evaluate("GLOG_SPEED = 2400")
        await pg.click('#glogPlayB'); await pg.wait_for_timeout(200)
        r1 = await pg.evaluate("!!(GLOG_PLAY && GLOG_PLAY.on)")
        await pg.wait_for_timeout(5000)
        r = await pg.evaluate("({ end:GLOG_PLAY.t * 1000 === JSON.parse(localStorage.getItem('soramemo.gpslog'))[0].p[120][0], on:!!GLOG_PLAY.on, v:+document.querySelector('#glogRng').value })")
        check('3 ▶ で最後まで進み、止まる', r1 and r['end'] and not r['on'] and r['v'] == 1000, r)
        await pg.click('[data-glog="share"]'); await pg.wait_for_timeout(1500)
        r = await pg.evaluate("""(async () => { const im = document.querySelector('#shareImg'); await im.decode().catch(() => {});
          return { open:document.querySelector('#dShare').open, w:im.naturalWidth, h:im.naturalHeight, info:document.querySelector('#shareInfo').hidden ? '' : document.querySelector('#shareInfo').innerText, fname:document.querySelector('#shareSave').download }; })()""")
        check('4 1080×1350 の共有の画像と、入るもの・入れないもの', r['open'] and r['w'] == 1080 and r['h'] == 1350 and '道すじ' in r['info'] and '緯度経度' in r['info'] and r['fname'] == 'soramemo-flightlog-20261220.png', r)
        img = await pg.evaluate("document.querySelector('#shareImg').src")
        import base64; open(os.path.join(WORK, 't263-share.png'), 'wb').write(base64.b64decode(img.split(',')[1]))
        await pg.evaluate("document.querySelector('#dShare').close()")
        await pg.click('#glogPlayB'); await pg.wait_for_timeout(200)
        await pg.click('#gpsBody [data-glog="logs"]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ play:GLOG_PLAY, list:!!document.querySelector('#gpsBody .glogls') })")
        check('5 一覧にもどると再生は止まる', r['play'] is None and r['list'], r)
        await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main())
