import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/20 CTS→HND で位置が 8分・12分 途切れた件（機内 Wi‑Fi で補っていたのに）
#   1 ずれの大きい GPS の値（150m より大きい）は「届いていない」と同じに扱い、機内 Wi‑Fi を読む
#   2 記録中は FlightLog（アプリの中）に Wi‑Fi の URL を渡し、web の側では読まない（画面が消えると web の側は止まるため）
#   3 FlightLog がためた Wi‑Fi の値（{ t, w }）も、GPS の点と時刻の順にログに入り、"w" の印
#   4 途切れの案内に「画面が消えた ○回」
#   偽の Capacitor・偽のサーバー（fake_sb.js）を使う
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
FAKE_CAP = """
localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.native.locwhy','1');
window.__cap = []; window.__ifw = { status:200, data:null };
const plugins = {
  Geolocation: {
    getCurrentPosition: async (o) => { __cap.push(['geo.get']); return { timestamp: Date.now(), coords: { latitude: 35.5494, longitude: 139.7798, accuracy: 12 } }; },
    watchPosition: async (o, cb) => { __cap.push(['geo.watch']); window.__geocb = cb; return 'cb-' + __cap.length; },
    clearWatch: async (o) => { __cap.push(['geo.clear', o.id]); }
  },
  FlightLog: {
    start: async (o) => { __cap.push(['fl.start', o]); return { wifi: !!o.wifi }; },
    stop: async () => { __cap.push(['fl.stop']); },
    take: async () => { const p = window.__flbuf || []; window.__flbuf = []; return { points: p }; },
    addListener: async (n, f) => { (window.__fll = window.__fll || {})[n] = f; return { remove: () => {} }; }
  },
  BackgroundGeolocation: {
    addWatcher: async (o, cb) => { __cap.push(['bg.add', o]); window.__bgcb = cb; return 'bg-1'; },
    removeWatcher: async (o) => { __cap.push(['bg.remove', o.id]); window.__bgcb = null; }
  },
  CapacitorHttp: { request: async (o) => { __cap.push(['http', o.url]); if(__ifw.status !== 200) throw new Error('offline'); return { status:200, data:__ifw.data, headers:{} }; } },
  Share: { share: async () => ({}) }, Browser: { open: async () => {} }
};
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: (n) => plugins[n], Plugins: plugins };
"""
# 北緯 41度30.5分・東経 141度12.3分、37000 ft、560 kt、方位 20度（Panasonic の形）
DATA = {"td_id_fltdata_present_position_latitude":"00041305","td_id_fltdata_present_position_longitude":"00141123",
        "td_id_fltdata_altitude":"037000","td_id_fltdata_ground_speed":"0560","td_id_fltdata_true_heading":"20",
        "td_id_fltdata_flight_number":"JL515","td_id_airframe_tail_number":"JA737X","td_id_weight_on_wheels":"0"}
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
    if not os.path.exists(os.path.join(WORK, 'config.js')):
        open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []; J = __import__('json').dumps
    async with async_playwright() as p:
        b = await p.chromium.launch(**({'executable_path': os.environ['SORAMEMO_CHROME']} if os.environ.get('SORAMEMO_CHROME') else {}))
        c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo'); await c.add_init_script(FAKE_CAP)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof gpsOpen === "function" && typeof ifwApply === "function" && NATIVE'); await pg.wait_for_timeout(800)
        # 1 ずれの大きい GPS は届いていないのと同じ（記録していないとき＝web の側で読む）
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); __ifw.data = %s; gpsOpen('test')" % J(DATA)); await pg.wait_for_timeout(300)
        await pg.evaluate("__geocb({ timestamp: Date.now(), coords: { latitude: 35.6, longitude: 139.8, accuracy: 10 } }, null)")
        await pg.evaluate("__cap.length = 0; IFW.next = 0; ifwTick()"); await pg.wait_for_timeout(200)
        n0 = await pg.evaluate("__cap.filter(x => x[0] === 'http').length")
        await pg.evaluate("__geocb({ timestamp: Date.now(), coords: { latitude: 35.6, longitude: 139.8, accuracy: 1500 } }, null)")
        await pg.evaluate("__cap.length = 0; IFW.next = 0; ifwTick()"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ http:__cap.filter(x => x[0] === 'http').length, txt:$('gpsBody').textContent })")
        check('1 良い GPS の間は読まない', n0 == 0, n0)
        check('1 ずれ 1500m の GPS しか来ないときは機内 Wi‑Fi を読んで出す', r['http'] == 1 and '機内 Wi‑Fi の飛行機の値' in r['txt'], r['http'])
        # 2 記録を始めると FlightLog に URL を渡し、web の側では読まない
        await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(400)
        r = await pg.evaluate("({ st:__cap.filter(x => x[0] === 'fl.start').map(x => x[1]), wifi:!!(GPS_W && GPS_W.fl && GPS_W.wifi) })")
        check('2 FlightLog.start に機内 Wi‑Fi の URL', r['st'] and str(r['st'][-1].get('wifi','')).startswith('http://services.inflightpanasonic.aero/') and r['wifi'], r)
        await pg.evaluate("GPS.cur = null; __cap.length = 0; IFW.next = 0; ifwTick()"); await pg.wait_for_timeout(200)
        n = await pg.evaluate("__cap.filter(x => x[0] === 'http').length")
        check('2 記録中は web の側では読まない（アプリの中が読む）', n == 0, n)
        # 3 ためた点（GPS と Wi‑Fi、順不同）を時刻の順に入れる
        await pg.evaluate("""(() => { const t = Date.now() + 60000, d = (lat, alt) => Object.assign({}, %s, { td_id_fltdata_present_position_latitude:lat, td_id_fltdata_altitude:alt });
          GLOG_R.p = []; __flbuf = [
            { t:t + 20000, w:d("00041400", "036000") },
            { t:t, lat:41.40, lon:141.10, acc:20, alt:10000, spd:250 },
            { t:t + 40000, w:d("00041500", "035000") } ];
          return gpsFlTake(); })()""" % J(DATA)); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ p:GLOG_R.p.map(q => [q[0], q[5] || '', q[3]]) })")
        ts = [q[0] for q in r['p']]; mk = [q[1] for q in r['p']]
        check('3 GPS と Wi‑Fi の点が3つとも時刻の順に入る', len(ts) == 3 and ts == sorted(ts), r)
        check('3 Wi‑Fi の点に "w"・GPS の点には付かない', mk == ['', 'w', 'w'], mk)
        check('3 Wi‑Fi の高さ（35,000 ft）', r['p'][-1][2] == round(35000*0.3048), r['p'][-1])
        # 4 途切れの案内に「画面が消えた」
        t = await pg.evaluate("""(() => { const t = Date.now(); return glogGapHTML({ p:[[t - 900000, 41, 141, null, null], [t, 41.1, 141.1, null, null]], ev:[[t - 800000, "hide"], [t - 100000, "show"], [t - 100000, "kick"]] }); })()""")
        check('4 途切れの案内に「画面が消えた 1回」', '画面が消えた 1回' in t and '15分' in t, t)
        check('ページのエラーなし', not errs, errs[:3])
        await b.close()
    print('FAIL' if fails else 'ALL OK', len(fails)); sys.exit(1 if fails else 0)
asyncio.run(main())
