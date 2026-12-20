import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/20 本人「画面が消えても記録する」：iPhone のアプリでフライトログを記録している間だけ、裏でも位置を取る部品（BackgroundGeolocation）で読む
#   1 記録を始めると、ふだんの読み方（Geolocation）を止めて BackgroundGeolocation.addWatcher（「常に」の許可は頼まない・裏の知らせの文つき）
#   2 その位置がログに入る（bearing を向き、time を時刻に）
#   3 止めると removeWatcher して、画面が開いていればふだんの読み方に戻す
#   4 記録中の説明は「画面が消えても続けます」
#   偽の Capacitor・偽のサーバー（fake_sb.js）を使う
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
FAKE_CAP = """
localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.native.locwhy','1');
window.__cap = [];
const pos = () => ({ timestamp: Date.now(), coords: { latitude: 35.5494, longitude: 139.7798, accuracy: 12 } });
const plugins = {
  Geolocation: {
    getCurrentPosition: async (o) => { __cap.push(['geo.get']); return pos(); },
    watchPosition: async (o, cb) => { __cap.push(['geo.watch']); return 'cb-' + __cap.length; },
    clearWatch: async (o) => { __cap.push(['geo.clear', o.id]); }
  },
  BackgroundGeolocation: {
    addWatcher: async (o, cb) => { __cap.push(['bg.add', o]); window.__bgcb = cb; return 'bg-1'; },
    removeWatcher: async (o) => { __cap.push(['bg.remove', o.id]); window.__bgcb = null; }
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
        r = await pg.evaluate("__cap.map(x => x[0])")
        check('0 ふだんは Geolocation で読む', r == ['geo.watch'], r)
        await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cap:__cap.map(x => x[0]), opt:(__cap.find(x => x[0] === 'bg.add') || [])[1], txt:$('gpsBody').textContent })")
        check('1 記録を始めると Geolocation を止めて BackgroundGeolocation で読む', r['cap'] == ['geo.watch', 'geo.clear', 'bg.add'], r['cap'])
        o = r['opt'] or {}
        check('1 「常に」の許可は頼まない・裏の知らせの文つき', o.get('requestPermissions') is False and bool(o.get('backgroundMessage')), o)
        check('4 記録中の説明は「画面が消えても続けます」', '画面が消えても' in r['txt'], '')
        await pg.evaluate("(() => { const t = Date.now(); [[35.6,139.8,1000,100,10],[35.9,140.1,5000,200,40],[36.3,140.4,9000,230,40]].forEach(([la,lo,al,v,br],i) => __bgcb({ latitude:la, longitude:lo, accuracy:8, altitude:al, altitudeAccuracy:10, speed:v, bearing:br, time:t + (i + 1) * 60000, simulated:false }, null)); })()")
        r = await pg.evaluate("({ n:GLOG_R.p.length, h:GPS.cur.h, v:GPS.cur.v, t:GLOG_R.p[GLOG_R.p.length - 1][0] - Date.now() })")
        check('2 裏で読んだ位置がログに入る（向き・時刻も）', r['n'] >= 3 and r['h'] == 40 and r['v'] == 230 and r['t'] > 100000, r)
        await pg.evaluate("__cap.length = 0"); await pg.click('[data-glog="stop"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cap:__cap.map(x => x[0] + (x[1] ? ':' + x[1] : '')), saved:JSON.parse(localStorage.getItem('soramemo.gpslog') || '[]').length })")
        check('3 止めると removeWatcher して、ふだんの読み方に戻す', r['cap'] == ['bg.remove:bg-1', 'geo.watch'] and r['saved'] == 1, r)
        await pg.evaluate("__cap.length = 0"); await pg.click('[data-gps-close]'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("__cap.map(x => x[0])")
        check('3 閉じたら Geolocation も止める', r == ['geo.clear'], r)
        # 5 12/20 機内で位置が止まった：40秒 来なければ始め直す／部品がエラーを返したら 5秒後に始め直す
        await pg.evaluate("gpsOpen('test')"); await pg.wait_for_timeout(200)
        await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(300)
        await pg.evaluate("__bgcb({ latitude:35.6, longitude:139.8, accuracy:8, altitude:0, speed:20, bearing:339, time:Date.now() }, null)")
        await pg.evaluate("__cap.length = 0; gpsKick()"); await pg.wait_for_timeout(200)
        r = await pg.evaluate("__cap.map(x => x[0])")
        check('5 位置が来ているうちは始め直さない', r == [], r)
        await pg.evaluate("__cap.length = 0; GPS_T0 -= 60000; GPS.cur.t -= 60000; GPS.cur.got -= 60000; gpsKick()"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ cap:__cap.map(x => x[0]), rec:!!GLOG_R, txt:$('gpsBody').textContent })")
        check('5 40秒 来なければ止めて始め直す（記録は続く）', r['cap'] == ['bg.remove', 'bg.add'] and r['rec'], r['cap'])
        check('5 止まっている間は窓のそばを案内', '窓のそば' in r['txt'] and '読み直しています' in r['txt'], '')
        await pg.evaluate("__cap.length = 0; __bgcb(null, { message:'kCLErrorDomain 1', code:undefined })"); await pg.wait_for_timeout(5600)
        r = await pg.evaluate("__cap.map(x => x[0])")
        check('5 部品がエラーを返したら少しして始め直す', r == ['bg.remove', 'bg.add'], r)
        await pg.evaluate("GLOG_R.p.unshift([Date.now() - 900000, 35.5, 139.7, 0, 1])"); await pg.click('[data-glog="stop"]'); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ txt:$('gpsBody').textContent, ev:(JSON.parse(localStorage.getItem('soramemo.gpslog'))[0].ev || []).map(e => e[1].split(':')[0]) })")
        check('6 ログに、位置が届かなかった時間と読み直しの回数が出る', '位置が届かなかった時間' in r['txt'] and '読み直し 1回' in r['txt'] and '部品のエラー 1回' in r['txt'], r)
        await b.close()
    print('errors', errs if errs else [])
    if fails or errs: print('NG:', fails); sys.exit(1)
asyncio.run(main())
