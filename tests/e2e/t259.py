import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/20 機内 Wi‑Fi の飛行データで GPS を補う（JAL 国内線の機内 Wi‑Fi＝Panasonic の flightdata/v1）
#   1 GPS が届いている間は機内 Wi‑Fi を読まない
#   2 GPS が届かないと CapacitorHttp で Panasonic の URL を読み、速さ・高さ・位置を出す（高さ ft→m・速さ kt→km/h・緯度経度の形を読み解く）
#   3 記録中ならログに入り、点に "w" の印。ログの画面に「機内 Wi‑Fi の値で記録」
#   4 つながらないときは間をあける（すぐには読み直さない）
#   5 値の読み解き（符号 "8" はマイナス・小数の緯度経度・おかしな値は外す）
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
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch(**({'executable_path': os.environ['SORAMEMO_CHROME']} if os.environ.get('SORAMEMO_CHROME') else {}))
        c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo'); await c.add_init_script(FAKE_CAP)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof gpsOpen === "function" && typeof ifwTick === "function" && NATIVE'); await pg.wait_for_timeout(800)
        # 5 値の読み解き
        r = await pg.evaluate("""(() => { const a = ifwParse(%s); const b = ifwParse({ td_id_fltdata_present_position_latitude:"-33.95", td_id_fltdata_present_position_longitude:"151.18", td_id_fltdata_altitude:"8000500", td_id_fltdata_ground_speed:"09999" });
          const s = ifwParse({ td_id_fltdata_present_position_latitude:"80033570", td_id_fltdata_present_position_longitude:"80151100" });
          return { lat:a.lat, lon:a.lon, alt:a.alt, v:a.v, h:a.h, no:a.no, tail:a.tail, blat:b.lat, blon:b.lon, balt:b.alt, bv:b.v, slat:s.lat, slon:s.lon, none:ifwParse({}), str:!!ifwParse(JSON.stringify(%s)) }; })()""" % (__import__('json').dumps(DATA), __import__('json').dumps(DATA)))
        check('5 緯度経度（度・分・0.1分）', abs(r['lat'] - (41 + 30.5/60)) < 1e-6 and abs(r['lon'] - (141 + 12.3/60)) < 1e-6, r)
        check('5 高さ ft→m・速さ kt→m/s・方位・便名・機体', abs(r['alt'] - 37000*0.3048) < 0.01 and abs(r['v'] - 560*0.514444) < 0.01 and r['h'] == 20 and r['no'] == 'JL515' and r['tail'] == 'JA737X', r)
        check('5 小数の緯度経度・符号 "8" はマイナス・速すぎる値は外す', r['blat'] == -33.95 and r['blon'] == 151.18 and abs(r['balt'] - (-500*0.3048)) < 0.01 and r['bv'] is None, r)
        check('5 南・西（"8"）の緯度経度', abs(r['slat'] + (33 + 57.0/60)) < 1e-6 and abs(r['slon'] + (151 + 10.0/60)) < 1e-6, r)
        check('5 位置がなければ null・文字の JSON も読む', r['none'] is None and r['str'], r)
        # 1 GPS が届いている間は読まない
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); __ifw.data = %s; gpsOpen('test')" % __import__('json').dumps(DATA)); await pg.wait_for_timeout(300)
        await pg.evaluate("__geocb({ timestamp: Date.now(), coords: { latitude: 35.6, longitude: 139.8, accuracy: 10, altitude: 100, speed: 50 } }, null)")
        await pg.evaluate("__cap.length = 0; IFW.next = 0; ifwTick()"); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ http:__cap.filter(x => x[0] === 'http').length, txt:$('gpsBody').textContent })")
        check('1 GPS が届いている間は機内 Wi‑Fi を読まない', r['http'] == 0 and '機内 Wi‑Fi の飛行機の値' not in r['txt'], r['http'])
        # 2 GPS が古くなると読む
        await pg.evaluate("GPS.cur.t = Date.now() - 60000; IFW.next = 0; ifwTick()"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ urls:__cap.filter(x => x[0] === 'http').map(x => x[1]), txt:$('gpsBody').textContent })")
        check('2 GPS が届かないと Panasonic の URL を読む', len(r['urls']) == 1 and r['urls'][0].startswith('http://services.inflightpanasonic.aero/inflight/services/flightdata/v1/flightdata'), r['urls'])
        t = r['txt']
        check('2 機内 Wi‑Fi の値と分かる文・便名', '機内 Wi‑Fi の飛行機の値' in t and 'JL515' in t and '参考' in t, t[:160])
        check('2 速さ（1037 km/h）と高さ（37,000 ft）を出す', ('1,037' in t or '1037' in t) and ('37,000' in t or '37000' in t) and '高さ（機内 Wi‑Fi）' in t, t[:400])
        # 3 記録中ならログに入る（"w" の印）
        await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(300)
        await pg.evaluate("""(() => { const d = __ifw.data; d.td_id_fltdata_present_position_latitude = "00041305"; IFW.next = 0; return ifwTick(); })()"""); await pg.wait_for_timeout(200)
        await pg.evaluate("""(() => { const d = __ifw.data; d.td_id_fltdata_present_position_latitude = "00041500"; IFW.next = 0; const t0 = Date.now; Date.now = () => t0() + 30000; return ifwTick().then(() => { Date.now = t0; }); })()"""); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ p:GLOG_R.p.map(q => q[5] || ''), alt:GLOG_R.p.map(q => q[3]) })")
        check('3 記録中は機内 Wi‑Fi の点がログに入り "w" の印', len(r['p']) >= 2 and all(x == 'w' for x in r['p']) and r['alt'][-1] == round(37000*0.3048), r)
        await pg.click('[data-glog="stop"]'); await pg.wait_for_timeout(300)
        t = await pg.evaluate("$('gpsBody').textContent")
        check('3 ログの画面に「機内 Wi‑Fi の値で記録」', '機内 Wi‑Fi の値で記録' in t, t[:120])
        # 4 つながらないときは間をあける
        await pg.evaluate("gpsOpen('test'); GPS.cur = null; IFW.cur = null; __ifw.status = 0; IFW.next = 0; IFW.fails = 0; __cap.length = 0; gpsRender()"); await pg.wait_for_timeout(200)
        await pg.evaluate("ifwTick()"); await pg.wait_for_timeout(200)
        await pg.evaluate("ifwTick()"); await pg.wait_for_timeout(200)
        r = await pg.evaluate("({ n:__cap.filter(x => x[0] === 'http').length, wait:IFW.next - Date.now(), txt:$('gpsBody').textContent })")
        check('4 つながらないと すぐには読み直さない（15秒より長くあける）', r['n'] == 1 and r['wait'] > 15000, r['n'])
        check('4 つながらないときは GPS の案内のまま', 'GPS を探しています' in r['txt'], '')
        check('ページのエラーなし', not errs, errs[:3])
        await b.close()
    print('FAIL' if fails else 'ALL OK', len(fails)); sys.exit(1 if fails else 0)
asyncio.run(main())
