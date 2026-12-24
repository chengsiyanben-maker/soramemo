import os, sys, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# そらメモ＋のアプリ内課金（12/24 ON）：iPhone のアプリの中の申し込みの画面。App Store とサーバーは作り物（本物には接続しない）
#   1 ログイン前：値段・自動更新の説明・規約は見える。買うボタンは出さず、ログインへ
#   2 未加入：月額と年額・無料体験の言い方（対象の人だけ）・購入を復元・管理・規約の3つ。はみ出さない
#   3 買う：サーバーに購入の記録と本人の ID を送り、加入になる。取り消し・承認待ち・サーバーの失敗・値段が読めないとき
#   4 復元・通常塗装の鍵から申し込みの画面へ・加入すると開く
from playwright.async_api import async_playwright
SHOTS = os.environ.get('SORAMEMO_SHOTS'); fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:500]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
open(os.path.join(WORK, 'iap.html'), 'w', encoding='utf-8').write(open(os.path.join(WEB, 'index.html'), encoding='utf-8').read())
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');"
CAP = """window.__st = { calls:[], buy:'ok', restore:['R'], current:[], trial:'', products:true };
const Store = { products: async ({ ids }) => { __st.calls.push('products'); if(!__st.products) throw new Error('x'); return { products: ids.map(id => /year/.test(id) ? { id, name:'年額', price:'¥4,800', period:'1year', trial:__st.trial } : { id, name:'月額', price:'¥500', period:'1month', trial:'' }) }; },
  purchase: async o => { __st.calls.push(['purchase', o.id, o.account]); if(__st.buy !== 'ok') throw Object.assign(new Error('買えません'), { code:__st.buy }); return { jws:'J' }; },
  restore: async () => { __st.calls.push('restore'); return { jws:__st.restore }; }, current: async () => ({ jws:__st.current }), manage: async () => { __st.calls.push('manage'); }, start: async () => {}, addListener: async () => ({ remove(){} }) };
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: n => n === 'Store' ? Store : ({}), Plugins: {} };"""
HOOK = """() => { window.__sent = []; const inv = sb.functions.invoke.bind(sb.functions); sb.functions.invoke = async (n, o) => { if(n !== 'plus-apple') return inv(n, o); __sent.push(o.body.jws);
  if(window.__srvErr) return { data:null, error:{ context:{ json: async () => ({ error:'この購入は、ほかのアカウントで使われています。' }) } } }; window.__plus = true; return { data:{ plus:true }, error:null }; };
  const rpc = sb.rpc.bind(sb); sb.rpc = async (n, a) => n === 'plus_status' ? { data:{ plus:!!window.__plus, until:window.__plus ? '2027-12-24T12:00:00Z' : null }, error:null } : rpc(n, a); }"""
WIDE = "(() => { const s = $('mpPlus').closest('section').getBoundingClientRect(); return document.documentElement.scrollWidth <= innerWidth && ![...document.querySelectorAll('#iapBox *')].some(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > s.right + 1 || r.left < s.left - 1); }); })()"
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); allerr = []
        async def page(w=390, h=844, login=True, st='', night=False):
            c = await b.new_context(viewport={'width':w, 'height':h}, device_scale_factor=3 if SHOTS else 1, timezone_id='Asia/Tokyo', bypass_csp=True); await c.add_init_script(LS + CAP + st)
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}))
            pg = await c.new_page(); pg.on('pageerror', lambda e: allerr.append(str(e)))
            await pg.goto('file://' + os.path.join(WORK, 'iap.html')); await pg.wait_for_function('typeof iapRender === "function" && typeof sb !== "undefined" && !!sb'); await pg.evaluate(HOOK); await pg.wait_for_timeout(400)
            if login: await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(700)
            if night: await pg.evaluate("document.documentElement.dataset.night = 'on'; document.documentElement.dataset.palette = 'board'")
            await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); openMyPage('acct'); $('mpPlus').scrollIntoView({block:'start'})"); await pg.wait_for_timeout(400); return c, pg
        async def shot(pg, n):
            if SHOTS: os.makedirs(SHOTS, exist_ok=True); await pg.screenshot(path=os.path.join(SHOTS, n + '.png'))
        sec = "$('mpPlus').closest('section').innerText"
        LAW = ('利用規約', 'プライバシーポリシー', '特定商取引法')
        # 1
        c, pg = await page(login=False); t = await pg.evaluate(sec)
        check('1 ログイン前：値段・説明・規約が見え、買うボタンはない', '¥500' in t and '¥4,800' in t and '自動で更新' in t and all(x in t for x in LAW) and 'ログインして申し込む' in t and await pg.locator('[data-iap=buy]').count() == 0, t)
        await shot(pg, 'iap-guest'); await pg.click('[data-iap=login]'); await pg.wait_for_timeout(300); check('1 ログインの画面へ', not await pg.evaluate("$('dSettings').open") and await pg.evaluate("document.querySelectorAll('dialog[open]').length > 0")); await c.close()
        # 2
        for w, h, night in ((390, 844, False), (320, 568, False), (375, 667, True)):
            c, pg = await page(w, h, night=night); t = await pg.evaluate(sec); tag = f'2 {w}{"夜" if night else ""}：'
            check(tag + '月額・年額・復元・管理・規約', '¥500／1か月' in t and '¥4,800／1年' in t and '購入を復元' in t and '管理・解約' in t and '24時間前' in t and all(x in t for x in LAW) and '無料。そのあと' not in t, t)
            check(tag + '無料の先読みを有料の中身に入れない・Stripe のボタンを出さない', 'ステータスの先読み' not in t and not await pg.evaluate("$('plusBtn').offsetHeight || $('plusBtnYear').offsetHeight || $('plusPriceNote').offsetHeight"), t)
            check(tag + 'はみ出さない', await pg.evaluate(WIDE)); await shot(pg, f'iap-{w}{"n" if night else ""}'); await c.close()
        c, pg = await page(st="__st.trial = '7day';"); t = await pg.evaluate(sec); check('2 無料体験の対象の人：請求される値段と一緒に出す', 'はじめの1週間は無料。そのあと自動で ¥4,800／1年' in t and t.count('は無料。そのあと') == 1, t); check('2 無料体験：はみ出さない', await pg.evaluate(WIDE)); await shot(pg, 'iap-trial')
        big, small = await pg.evaluate("[...document.querySelectorAll('.iapplan')].pop() && (e => [parseFloat(getComputedStyle(e.querySelector('b')).fontSize), parseFloat(getComputedStyle([...e.querySelectorAll('small')].pop()).fontSize)])([...document.querySelectorAll('.iapplan')].pop())"); check('2 値段の字は無料体験の字より大きい', big > small, (big, small)); await c.close()
        # 3
        c, pg = await page(); await pg.click('[data-iap=buy] >> nth=1'); await pg.wait_for_timeout(500); t = await pg.evaluate(sec)
        r = await pg.evaluate("({ sent:__sent, call:__st.calls.filter(Array.isArray), id:user.id, plus:PLUS })"); check('3 買う：本人の ID を付け、記録をサーバーに送って加入になる', r['sent'] == ['J'] and r['call'] == [['purchase', 'jp.soramemo.app.plus.year', r['id']]] and r['plus'], r)
        check('3 加入中の画面', '有効になりました' in t and '2027/12/24' in t and '管理・解約' in t and '申し込む' not in t, t); await shot(pg, 'iap-done'); await pg.click('[data-iap=manage]'); await pg.wait_for_timeout(200); check('3 管理・解約は App Store の画面', await pg.evaluate("__st.calls.includes('manage')")); await c.close()
        for code, want in (('CANCELED', None), ('PENDING', '承認を待っています'), ('FAILED', '買えません')):
            c, pg = await page(st=f"__st.buy = '{code}';"); await pg.click('[data-iap=buy] >> nth=0'); await pg.wait_for_timeout(400); r = await pg.evaluate("({ msg:($('iapBox').querySelector('.msg') || {}).innerText || null, plus:PLUS, dis:document.querySelector('[data-iap=buy]').disabled, sent:__sent.length })")
            check(f'3 {code}：加入にしない・また押せる', (r['msg'] is None if want is None else want in (r['msg'] or '')) and not r['plus'] and not r['dis'] and r['sent'] == 0, r); await c.close()
        c, pg = await page(st="window.__srvErr = true;"); await pg.click('[data-iap=buy] >> nth=0'); await pg.wait_for_timeout(400); t = await pg.evaluate(sec); check('3 サーバーが断ったときの理由', 'ほかのアカウントで使われています' in t and not await pg.evaluate('PLUS'), t); await c.close()
        c, pg = await page(st="__st.products = false;"); t = await pg.evaluate(sec); check('3 値段が読めない', '値段を読み込めません' in t and await pg.locator('[data-iap=buy]').count() == 0, t); await pg.evaluate("__st.products = true"); await pg.click('[data-iap=reload]'); await pg.wait_for_timeout(300); check('3 もう一度読み込む', await pg.locator('[data-iap=buy]').count() == 2); await c.close()
        # 4
        c, pg = await page(st="__st.restore = [];"); await pg.click('[data-iap=restore]'); await pg.wait_for_timeout(400); check('4 復元：購入がない', '見つかりませんでした' in await pg.evaluate(sec)); await pg.evaluate("__st.restore = ['R']"); await pg.click('[data-iap=restore]'); await pg.wait_for_timeout(400); check('4 復元できる', await pg.evaluate("PLUS && __sent.join() === 'R'")); await c.close()
        c, pg = await page(); await pg.evaluate("$('dSettings').close(); goTab('book', 'main'); document.querySelector('#bookHead [data-zkside=liv]').click()"); await pg.wait_for_timeout(300); await pg.click('[data-fla="mode:normal"]'); await pg.wait_for_timeout(200)
        check('4 アプリ：通常塗装は鍵', await pg.locator('#bookLiv .pllock').count() == 1); await shot(pg, 'iap-lock'); await pg.click('#bookLiv [data-plus-join]'); await pg.wait_for_timeout(400); check('4 鍵から申し込みの画面', await pg.locator('[data-iap=buy]').count() == 2 and await pg.evaluate("$('mpPlus').getBoundingClientRect().top < innerHeight"))
        await pg.click('[data-iap=buy] >> nth=0'); await pg.wait_for_timeout(500); await pg.evaluate("$('dSettings').close(); goTab('book', 'main')"); await pg.wait_for_timeout(300); check('4 加入すると通常塗装が開く', await pg.locator('#bookLiv .pllock').count() == 0); await c.close()
        c, pg = await page(st="__st.current = ['C'];"); check('4 開いたとき、いま有効な記録をサーバーにそろえる', await pg.evaluate("__sent.join() === 'C' && PLUS")); check('4 退会の説明：App Store の解約は自分で', '止まりません' in await pg.evaluate("$('delNote').textContent"))
        await pg.evaluate("mpPage(null)"); check('4 マイページの目次に「そらメモ＋」', '加入中' in await pg.evaluate("document.querySelector('#mpIdx [data-plus-join]').innerText")); await c.close()
        await b.close(); check('JS のエラーがない', not allerr, allerr[:3])
    print('失敗', fails)
asyncio.run(main())
sys.exit(1 if fails else 0)
