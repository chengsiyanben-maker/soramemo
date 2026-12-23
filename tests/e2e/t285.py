import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/23 JAL の 737（JAL497・JA302J）の機内 Wi‑Fi は Intelsat。Panasonic だけでなく Intelsat の位置でも GPS の途切れを補う
#   1 読み解き：海からの高さ（aboveSeaLevel）・mph の速さ・便名。無い値と 0 は null、0,0 と範囲の外は使わない
#   2 新しさ：utcTime が進まない・飛んでいるのに位置が動かない値は使わない。時計がずれていても進んでいれば使う
#   3 自動の見分け：Panasonic が読めなければ Intelsat、次からは Intelsat を先に
#   4 記録中：FlightLog に2つの URL、ためた値が "w" でログに入る（時刻は utcTime）、古い値は入らない
#   5 読み取りの控え：項目の名前と決めた値だけ。IP・MAC アドレスは残らない
#   偽の Capacitor・偽のサーバー（fake_sb.js）を使う
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
FAKE_CAP = """
localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1');
window.__cap = []; window.__data = null;
const plugins = {
  Geolocation: { getCurrentPosition: async () => ({ timestamp: Date.now(), coords: { latitude: 35.5494, longitude: 139.7798, accuracy: 12 } }), watchPosition: async (o, cb) => { window.__geocb = cb; return 'cb'; }, clearWatch: async () => {} },
  FlightLog: {
    start: async (o) => { __cap.push(['fl.start', o]); return { wifi: !!(o.wifi || o.wifis) }; }, stop: async () => {},
    take: async () => { const p = window.__flbuf || []; window.__flbuf = []; return { points: p }; }, addListener: async () => ({ remove: () => {} })
  },
  CapacitorHttp: { request: async (o) => { __cap.push(['http', o.url]); if(!__data || !o.url.includes('inflightinternet.com')) throw new Error('offline'); return { status:200, data:__data, headers:{} }; } },
  Share: { share: async () => ({}) }, Browser: { open: async () => {} }
};
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: (n) => plugins[n], Plugins: plugins };
// Intelsat の応答の形（海外の会社の便の公開されている例と同じ項目。値は作りもの）
window.ifiRaw = (f, s) => ({ Response:{ status:200, flightInfo:Object.assign({ tailNumber:"JA302J", flightNumberInfo:"JAL497", latitude:34.6, longitude:137.2, altitude:21000.5, utcTime:new Date(Date.now() - 5000).toISOString(), hspeed:480.5, vspeed:0.1 }, f),
  ipAddress:"172.19.1.2", macAddress:"AA:BB:CC:DD:EE:FF", device_iid:"secret-iid", serviceInfo:{ service:"Active" }, systemInfo:Object.assign({ systemType:"2KU", horizontalVelocity:"480.5", aboveGndLevel:"21000.5", aboveSeaLevel:"28000.5", flightPhase:"EN_ROUTE" }, s) } });
"""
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
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof gpsOpen === "function" && typeof ifiParse === "function" && NATIVE'); await pg.wait_for_timeout(800)
        # 1 読み解き
        r = await pg.evaluate("ifwParse(JSON.stringify(ifiRaw()))")
        check('1 位置・便名・機体番号', r['lat'] == 34.6 and r['lon'] == 137.2 and r['no'] == 'JAL497' and r['tail'] == 'JA302J', r)
        check('1 高さは海からの高さ（28,000 ft）', abs(r['alt'] - 28000.5*0.3048) < 0.01, r['alt'])
        check('1 速さは mph（480.5 → 773 km/h）', abs(r['v']*3.6 - 773.3) < 0.5, r['v']*3.6)
        r = await pg.evaluate("[ifwParse(ifiRaw({ altitude:undefined, hspeed:undefined }, { aboveSeaLevel:undefined, horizontalVelocity:undefined })), ifwParse(ifiRaw({ hspeed:0 }, { aboveSeaLevel:'0', horizontalVelocity:'0' })), ifwParse(ifiRaw({}, { aboveSeaLevel:null }))].map(w => w && [w.lat, w.alt, w.v])")
        check('1 高さ・速さが無い、または 0 のときは null', r[0] == [34.6, None, None] and r[1] == [34.6, None, None] and r[2][1] is None, r)
        r = await pg.evaluate("[{ latitude:0, longitude:0 }, { latitude:null }, { latitude:'' }, { latitude:95 }, { longitude:'x' }].map(f => ifwParse(ifiRaw(f)))")
        check('1 0,0・空・範囲の外の位置は使わない', r == [None]*5, r)
        # 2 新しさ
        r = await pg.evaluate("""(() => { const N = Date.now(), iso = d => new Date(N + d).toISOString();
          const run = list => { IFW.seen = null; return list.map(([rx, u, lat, sp]) => { const w = ifwParse(ifiRaw({ utcTime:u, latitude:lat, hspeed:sp === undefined ? 480 : sp })); w.t = N + rx; return ifwFresh(w) ? w.t - N : false; }); };
          return { ok:run([[0, iso(-5000), 34.6], [15000, iso(10000), 34.61]]), stop:run([[0, iso(-5000), 34.6], [15000, iso(-5000), 34.6]]), frozen:run([[0, iso(-5000), 34.6], [15000, iso(10000), 34.6]]),
            skew:run([[0, iso(-600000), 34.6], [15000, iso(-585000), 34.61]]), old:run([[0, iso(-600000), 34.6], [15000, iso(-600000), 34.6]]), none:run([[0, null, 34.6], [15000, null, 34.61], [30000, null, 34.61]]) }; })()""")
        check('2 新しい値は utcTime の時刻で使う', r['ok'] == [-5000, 10000], r['ok'])
        check('2 utcTime が進まない・位置が動かないと使わない', r['stop'] == [-5000, False] and r['frozen'] == [-5000, False], r)
        check('2 時計が10分ずれていても、進んでいれば使う・止まっていれば使わない', r['skew'] == [False, 15000] and r['old'] == [False, False], r)
        check('2 utcTime が無くても、位置が動いていれば使う', r['none'] == [0, 15000, False], r['none'])
        # 3 自動の見分け（記録していないとき）
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); IFW.seen = null; IFW.cur = null; IFW.at = 0; __data = ifiRaw(); gpsOpen('test'); GPS.cur = null; IFW.busy = false; IFW.next = 0; __cap.length = 0; ifwTick()"); await pg.wait_for_timeout(400)
        r = await pg.evaluate("({ u:__cap.filter(x => x[0] === 'http').map(x => x[1]), t:$('gpsBody').textContent })")
        check('3 Panasonic が読めなければ Intelsat を読む', len(r['u']) == 2 and 'inflightpanasonic' in r['u'][0] and r['u'][1].startswith('https://wifi.inflightinternet.com/abp/v2/statusTray?'), r['u'])
        check('3 画面に高さ 28,000 ft・速さ 773 km/h・便名', '28,00' in r['t'] and '773' in r['t'] and 'JAL497' in r['t'], r['t'][:200])
        await pg.evaluate("GPS.cur = null; __data = ifiRaw({ latitude:34.62, utcTime:new Date().toISOString() }); IFW.next = 0; __cap.length = 0; ifwTick()"); await pg.wait_for_timeout(300)
        r = await pg.evaluate("__cap.filter(x => x[0] === 'http').map(x => x[1])")
        check('3 次からは Intelsat を先に読む', len(r) == 1 and 'inflightinternet' in r[0], r)
        # 4 記録中（アプリの中で読んだ分）
        await pg.evaluate("__cap.length = 0"); await pg.click('[data-glog="start"]'); await pg.wait_for_timeout(400)
        r = await pg.evaluate("__cap.filter(x => x[0] === 'fl.start').map(x => x[1].wifis)")
        check('4 FlightLog に2つの URL を渡す', r and len(r[-1]) == 2 and 'panasonic' in r[-1][0] and 'inflightinternet' in r[-1][1], r)
        r = await pg.evaluate("""(async () => { const t = Date.now() + 60000, iso = d => new Date(t + d).toISOString(), w = (d, lat, x) => Object.assign({ src:"intelsat", latitude:lat, longitude:137.2, hspeed:480, aboveSeaLevel:"28000", utcTime:iso(d), tailNumber:"JA302J", flightNumberInfo:"JAL497" }, x);
          GLOG_R.p = []; GLOG_R.wx = undefined; IFW.seen = null; __flbuf = [
            { t:t, lat:34.5, lon:137.3, acc:20, alt:8000, spd:210 },
            { t:t + 24000, w:{ src:"panasonic", err:"net -1003" } },
            { t:t + 25000, w:w(21000, 34.55, { keys:["ipAddress", "flightInfo.latitude"] }) },
            { t:t + 40000, w:w(21000, 34.55) },
            { t:t + 55000, w:w(51000, 34.60, { hspeed:0, aboveSeaLevel:undefined }) } ];
          await gpsFlTake(); return { t, p:GLOG_R.p, wx:GLOG_R.wx }; })()""")
        P = r['p']
        check('4 GPS と Intelsat の点が入り、進まない値は入らない', [q[0]-r['t'] for q in P] == [0, 21000, 51000], P)
        check('4 Intelsat の点に "w"', [q[5] if len(q) > 5 else '' for q in P] == ['', 'w', 'w'], P)
        check('4 高さ・速さが分からない点は 0 でなく null', P[2][3] is None and P[2][4] is None and P[1][3] == 8534, P)
        # 5 控え
        x = r['wx']; check('5 読めた3回・使えた2回・エラーと項目の名前', x['intelsat']['n'] == 3 and x['intelsat']['use'] == 2 and x['panasonic']['err'] == 'net -1003' and 'flightInfo.latitude' in x['intelsat']['keys'], x)
        t = await pg.evaluate("(() => { delete GLOG_R.wx; const o = ifiRaw(); ifwNote(o, ifwParse(o), true); return JSON.stringify(GLOG_R.wx); })()")
        check('5 IP・MAC アドレスなどは残らない', '172.19' not in t and 'AA:BB' not in t and 'secret' not in t and '28000.5' in t, t)
        await pg.click('[data-glog="stop"]'); await pg.wait_for_timeout(500)
        t = await pg.evaluate("(() => { const d = document.querySelector('#gpsBody details.ifwnote'); if(!d) return ''; d.open = true; d.scrollIntoView({ block:'center' }); return d.textContent; })()")
        check('5 ログの画面に「機内 Wi‑Fi の読み取りの記録」', '読み取りの記録' in t and 'Intelsat' in t and 'aboveSeaLevel=28000.5' in t, t)
        if os.environ.get('SHOT'): await pg.screenshot(path=os.environ['SHOT'])
        check('ページのエラーなし', not errs, errs[:3])
        await b.close()
    print('FAIL' if fails else 'ALL OK', len(fails), fails); sys.exit(1 if fails else 0)
asyncio.run(main())
