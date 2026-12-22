import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t265 12/22 本人「すべて直そう、無料でいいよ」：年のまとめの画像の共有をだれでも・App Store への入口
#   1 そらメモ＋でない人にも「この年を画像で共有」が出て、画像ができる。便のない年は出ない
#   2 画像の便・距離は画面のタイルと同じ（手で足した便も入る。車などは入れない）
#   3 くわしい内訳（#yrPlus）は今までどおりそらメモ＋だけ
#   4 App Store のリンク：ウェブのマイページ・空港のいま・サポート。アプリの中では出さない
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
URL = 'https://apps.apple.com/jp/app/id6843208033'
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.native.locwhy','1');"
CAP = LS + "window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: () => ({}), Plugins: {} };"
SETUP = """() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); const id = i => IATA[i].id, t0 = Date.parse('2026-02-01T08:00:00+09:00');
  S = blank(); S.checkins = [{a:id('HND'),t:t0,acc:20,term:null},{a:id('CTS'),t:t0+7.2e6,acc:20,term:null}];
  S.flights = [{id:'a1',from:id('HND'),to:id('CTS'),dep:t0,arr:t0+7.2e6,km:820,airline:'JL',no:'JL501'}];
  S.manual = [{from:id('ITM'),to:id('OKA'),d:'2026-03-03',airline:'NH'},{from:id('ITM'),to:id('OKA'),d:'2026-03-04',airline:'NH'},{from:id('ITM'),to:id('OKA'),d:'2024-04-04',airline:null}];
  render(); goTab('log'); FB_Y = 2026; VIEW.log = 'year'; renderLog(); }"""
async def main():
    shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
    if not os.path.exists(os.path.join(WORK, 'config.js')):
        open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        async def page(init):
            c = await b.new_context(viewport={'width':390,'height':844}, timezone_id='Asia/Tokyo'); await c.add_init_script(init)
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof yearCard === "function"'); await pg.wait_for_timeout(800)
            return pg
        pg = await page(LS); await pg.evaluate(SETUP); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ plus:plusOn(), btn:!!document.querySelector('#flights [data-fbyshare]'), sub:$('yrPlus').innerHTML })")
        check('1 そらメモ＋でなくても「この年を画像で共有」が出る', not r['plus'] and r['btn'], r)
        check('3 くわしい内訳は出ない', r['sub'] == '', r)
        await pg.click('#flights [data-fbyshare]'); await pg.wait_for_selector('#dShare[open]'); await pg.wait_for_timeout(500)
        r = await pg.evaluate("({ src:$('shareImg').src.length, name:$('shareGo').dataset.fname })")
        check('1 押すと画像の画面が出る', r['src'] > 10000 and r['name'] == 'soramemo-2026.png', r)
        await pg.screenshot(path=os.path.join(WORK, 't265-year.png'))
        r = await pg.evaluate("(() => { const a = yearStats(2026), s = fbSum(fbEntries().filter(e => fbYOf(e) === 2026)); return { n:a.fs.length, km:Math.round(a.km), sn:s.n, skm:Math.round(s.km), mar:a.m[2] }; })()")
        check('2 便・距離は画面と同じで、手で足した便も入る', r['n'] == r['sn'] == 3 and r['km'] == r['skm'] and r['mar']['f'] == 2, r)
        r = await pg.evaluate("(() => { $('dShare').close(); S = blank(); render(); VIEW.log = 'year'; renderLog(); return !!document.querySelector('#flights [data-fbyshare]'); })()")
        check('1 便がなければ出ない', r is False, r)
        r = await pg.evaluate("(openMyPage('adv'), { h:$('storeRow').offsetHeight, u:$('storeRow').querySelector('a').href })")
        check('4 マイページに App Store のリンク', r['h'] >= 44 and r['u'] == URL, r)
        nv = await page(CAP); await nv.evaluate("openMyPage('adv')")
        r = await nv.evaluate("({ native:NATIVE, h:$('storeRow').offsetHeight })"); check('4 アプリの中では出ない', r['native'] and r['h'] == 0, r)
        import glob
        pages = [os.path.join(WEB, x) for x in ('index.html', 'support.html', 'now.html')] + glob.glob(os.path.join(WEB, 'now-*.html'))
        bad = [os.path.basename(f) for f in pages if URL not in open(f, encoding='utf-8').read() or 'name="apple-itunes-app"' not in open(f, encoding='utf-8').read()]
        check('4 公開ページすべてにリンクと Safari の案内', len(pages) == 17 and not bad, (len(pages), bad))
        await b.close()
    print('errors', errs + fails)
    sys.exit(1 if errs or fails else 0)
asyncio.run(main())
