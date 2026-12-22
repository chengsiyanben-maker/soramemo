import os, sys, asyncio, shutil
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# t264 12/22 評価のお願い（Apple の標準の窓だけ。審査 5.6.1）
#   1 印が3つ・2日以上の人が印のカードを閉じて2秒なにもしないと、1回だけ頼む。すぐ次の印では頼まない・120日たてばまた頼む
#   2 頼まないとき：印が少ない・同じ日だけ・デモ・送信待ち・返事待ち・取り消された印・ほかの画面が開いている・すぐ次の操作をした
#   3 頼めなかった（部品がない）ときは、頼んだことにしない
#   4 マイページの「App Store で評価する」はアプリだけに出る
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.native.locwhy','1');"
FAKE_CAP = LS + """
window.__rv = 0; window.__rvNG = false;
const plugins = {
  Geolocation: { getCurrentPosition: async () => ({ timestamp: Date.now(), coords: { latitude: 35.5494, longitude: 139.7798, accuracy: 12 } }), watchPosition: async () => 'cb-1', clearWatch: async () => {} },
  StoreReview: { request: async () => { if(__rvNG) throw Object.assign(new Error('not implemented'), { code:'UNIMPLEMENTED' }); __rv++; } },
  Share: { share: async () => ({}) }, Browser: { open: async () => {} }
};
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: (n) => plugins[n], Plugins: plugins };
"""
# 印の並び（何日前か）で場を作り、印のカードを出して閉じる。2.4秒待って頼んだ回数を返す
RUN = """async ({ days, asked }) => {
  document.querySelectorAll('dialog[open]').forEach(d => d.close()); clearTimeout(rvArm.T); demo = false; __rvNG = false; __rv = 0;
  localStorage.removeItem('soramemo.native.reviewAsked'); if(asked != null) localStorage.setItem('soramemo.native.reviewAsked', String(Date.now() - asked * 864e5));
  const a = IATA.HND, now = Date.now(); S.checkins = days.map(d => ({ a:a.id, t:now - d * 864e5, acc:10, term:null }));
  showStamp(a, now, false, null, null, false);
  /*PRE*/
  $('dStamp').close(); await new Promise(r => setTimeout(r, 300));
  /*MID*/
  await new Promise(r => setTimeout(r, 2100));
  const out = { n:__rv, saved:!!localStorage.getItem('soramemo.native.reviewAsked') };
  document.querySelectorAll('dialog[open]').forEach(d => d.close()); clearTimeout(rvArm.T); demo = false; return out; }"""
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
            await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_function('typeof rvArm === "function"'); await pg.wait_for_timeout(800)
            return pg
        pg = await page(FAKE_CAP)
        async def run(days, asked=None, pre=None, mid=None): return await pg.evaluate(RUN.replace('/*PRE*/', (pre or '') + ';').replace('/*MID*/', (mid or '') + ';'), dict(days=days, asked=asked))
        OKD = [9, 3, 0]
        r = await run(OKD); check('1 印3つ・3日ぶんで1回頼み、頼んだ日を残す', r == {'n':1, 'saved':True}, r)
        r = await run(OKD, asked=30); check('1 30日前に頼んだ人には頼まない', r['n'] == 0, r)
        r = await run(OKD, asked=121); check('1 121日たてばまた頼む', r['n'] == 1, r)
        r = await run([3, 0]); check('2 印2つでは頼まない', r == {'n':0, 'saved':False}, r)
        r = await run([0, 0, 0]); check('2 同じ日だけでは頼まない', r['n'] == 0, r)
        for name, kw in [('デモ', dict(pre='demo = true')), ('送信待ち', dict(pre='SC.queued = true')), ('サーバーの返事待ち', dict(pre='S.checkins[2].pending = true')),
                         ('取り消された印', dict(pre='S.checkins.pop(); S.checkins.push({ a:S.checkins[0].a, t:Date.now() - 5 * 864e5 })')),
                         ('ほかの画面が開いている', dict(mid='openMyPage()')), ('すぐ次の操作をした', dict(mid="document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles:true }))"))]:
            r = await run(OKD, **kw); check(f'2 {name}のときは頼まない', r == {'n':0, 'saved':False}, r)
        r = await run(OKD, pre='__rvNG = true'); check('3 部品がないときは頼んだことにしない', r == {'n':0, 'saved':False}, r)
        await pg.evaluate("openMyPage()"); await pg.locator('#rateP').scroll_into_view_if_needed(); await pg.wait_for_timeout(300)
        r = await pg.evaluate("({ v:$('rateP').querySelector('a').offsetHeight >= 44, h:$('rateP').querySelector('a').href })")
        check('4 マイページに「App Store で評価する」', r['v'] and r['h'] == 'https://apps.apple.com/jp/app/id6843208033?action=write-review', r)
        await pg.screenshot(path=os.path.join(WORK, 't264-mypage.png'))
        pw = await page(LS); r = await pw.evaluate("(openMyPage(), rvArm(), { v:$('rateP').offsetHeight, T:rvArm.T })")
        check('4 ブラウザには出ない・頼まない', r['v'] == 0 and r.get('T') is None, r)
        await b.close()
    print('errors', errs + fails)
    sys.exit(1 if errs or fails else 0)
asyncio.run(main())
