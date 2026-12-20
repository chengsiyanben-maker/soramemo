import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t260 12/20 機内で離陸のころに記録が止まった件：iPhone のアプリの中の FlightLog が位置をためて、web の側が take() で受け取る
#   1 記録を始めると FlightLog.start({ fresh:true })（BackgroundGeolocation は使わない）
#   2 "pos" の知らせで take() し、ためてあった点を古い順にログへ入れる（画面が消えていた間の点も）
#   3 アプリに戻ったら take() する
#   4 止めると FlightLog.stop()
#   5 FlightLog の無いビルド（start が断られる）では BackgroundGeolocation に戻る
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
FAKE_CAP = """
localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.native.locwhy','1');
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
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
    if not os.path.exists(os.path.join(WORK, 'config.js')):
        open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo'); await c.add_init_script(FAKE_CAP)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof gpsOpen === "function" && NATIVE'); await pg.wait_for_timeout(800)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); __cap.length = 0; gpsOpen('test')"); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cap:__cap.map(x => x[0]), opt:(__cap.find(x => x[0] === 'fl.start') || [])[1], ls:Object.keys(__ls).sort() })")
        check('1 記録を始めると FlightLog.start({ fresh:true })', 'fl.start' in r['cap'] and 'bg.add' not in r['cap'] and (r['opt'] or {}).get('fresh') is True and r['ls'] == ['err', 'pos'], r)
        # 画面が消えていた20分の点（1分おき）が、まとめて届く
        await pg.evaluate("(() => { const t = Date.now(); for(let i = 1; i <= 20; i++) __buf.push({ t:t + i * 60000, lat:35.55 + i * 0.05, lon:139.78 + i * 0.03, acc:10, alt:i * 300, altAcc:10, spd:200, crs:340 }); __ls.pos({ n:20 }); })()")
        await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ n:GLOG_R.p.length, alt:GLOG_R.p[GLOG_R.p.length - 1][3], v:GPS.cur.v, h:GPS.cur.h })")
        check('2 ためてあった点を古い順にログへ入れる', r['n'] >= 20 and r['alt'] == 6000 and r['v'] == 200 and r['h'] == 340, r)
        await pg.evaluate("__buf.push({ t:Date.now() + 22 * 60000, lat:36.7, lon:140.5, acc:10, alt:6500, spd:210, crs:345 }); __cap.length = 0; document.dispatchEvent(new Event('visibilitychange'))"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cap:__cap.map(x => x[0]), alt:GLOG_R.p[GLOG_R.p.length - 1][3] })")
        check('3 アプリに戻ったら take() する', 'fl.take' in r['cap'] and r['alt'] == 6500, r)
        await pg.evaluate("__cap.length = 0"); await pg.click('[data-glog="stop"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cap:__cap.map(x => x[0]), saved:JSON.parse(localStorage.getItem('soramemo.gpslog') || '[]').length })")
        check('4 止めると FlightLog.stop() して、ふだんの読み方に戻す', r['cap'][:1] == ['fl.stop'] and 'geo.watch' in r['cap'] and r['saved'] == 1, r)
        await pg.evaluate("__flNG = true; __cap.length = 0; glogStart()"); await pg.wait_for_timeout(400)
        r = await pg.evaluate("__cap.map(x => x[0])")
        check('5 FlightLog が断られたら BackgroundGeolocation に戻る', 'fl.start' in r and r[-1] == 'bg.add', r)
        await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main())
