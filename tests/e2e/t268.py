import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 12/22 開いた画面の記録（タブ・図鑑の面・窓）と、便名・近い空港を送らないこと、電波なしの間は送らずにためること。運営者の画面 tools/usage-view
import asyncio, json
from playwright.async_api import async_playwright
bad = []
def check(n, ok, v=''):
    print(('OK ' if ok else 'NG ') + n, '' if ok else v)
    if not ok: bad.append(n)
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(); c=await b.new_context(viewport={'width':400,'height':860})
        await c.add_init_script("localStorage.setItem('soramemo.onboarded','1')")
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        sent = []
        async def rpc(route):
            if route.request.url.endswith('/log_events'): sent.append(json.loads(route.request.post_data))
            await route.fulfill(status=200, body='1', content_type='application/json')
        await c.route('https://fake.supabase.co/rest/v1/rpc/**', rpc)
        pg=await c.new_page(); errs=[]; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load'); await pg.wait_for_timeout(500)
        await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(500)
        ev = lambda: [(e['e'], e['p']) for x in sent for e in x['p_events']]
        await pg.click('nav.tabs button[data-v=book]'); await pg.click('nav.tabs button[data-v=book]')
        await pg.evaluate("document.querySelector('[data-zkseg=kigou]').click(); openMyPage(); flushEvents()"); await pg.wait_for_timeout(300)
        scr = [q for e, q in ev() if e == 'screen']
        check('はじめの画面・タブ（同じタブは1回）・図鑑の面・窓', scr == ['tab_home', 'tab_book', 'book_kigou', 'settings'], scr)
        await pg.evaluate("$('dSettings').close()")
        await pg.evaluate("""() => { for(const d of [{cand:'NH053'}, {zkNear:'1'}]){ const b = document.createElement('button'); Object.assign(b.dataset, d); document.body.appendChild(b); b.click(); b.remove(); } flushEvents(); }"""); await pg.wait_for_timeout(300)
        got = [x for x in ev() if x[0] in ('fcand_pick', 'zk_near')]
        check('便名と近い空港を送らない', got == [('fcand_pick', None), ('zk_near', None)], got)
        n = len(sent); await c.set_offline(True)
        await pg.evaluate("for(let i = 0; i < 400; i++) track('gps', 'open'); flushEvents()"); await pg.wait_for_timeout(200)
        check('電波なしでは送らず、300件までためる', len(sent) == n and await pg.evaluate('EVQ.length') == 300, (len(sent) - n))
        await c.set_offline(False); await pg.evaluate('flushEvents()'); await pg.wait_for_timeout(300)
        check('電波が戻ると50件ずつ送る', len(sent) == n + 1 and len(sent[-1]['p_events']) == 50 and await pg.evaluate('EVQ.length') == 250)
        await pg.evaluate("setAnalytics(false)"); await pg.evaluate("openMyPage(); goTab('log'); flushEvents()"); await pg.wait_for_timeout(200)
        check('オフにすると、ためた分も画面の記録も送らない', len(sent) == n + 1 and await pg.evaluate('EVQ.length') == 0)
        ids = await pg.evaluate("[...document.querySelectorAll('dialog[id]')].map(d => d.id.slice(1).toLowerCase()).filter(k => k !== 'god')")
        view = open(os.path.join(HERE,'..','..','tools','usage-view','index.html'), encoding='utf-8').read()
        miss = [i for i in ids if not (f',{i}:"' in view or f' {i}:"' in view)]
        check('運営者の画面に、全部の窓の日本語の名前がある', not miss, miss)
        # 運営者の画面
        c2=await b.new_context(viewport={'width':900,'height':1200}, device_scale_factor=2)
        await c2.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_admin.js'), content_type='application/javascript'))
        await c2.route('https://soramemo.jp/config.js', lambda r: r.fulfill(path=os.path.join(WORK,'config.js'), content_type='application/javascript'))
        a=await c2.new_page(); a.on('pageerror', lambda e: errs.append(str(e)))
        await a.goto('file://'+os.path.abspath(os.path.join(HERE,'..','..','tools','usage-view','index.html'))); await a.wait_for_timeout(300)
        async def login(m):
            await a.fill('#email', m); await a.click('#send'); await a.fill('#code', '123456'); await a.click('#verify'); await a.wait_for_timeout(300)
        await login('user@example.com'); check('運営者でない人には出さない', not await a.is_visible('#main') and '登録されていません' in await a.inner_text('#msg'))
        await login('admin@example.com'); check('2段階認証の前は出さない', not await a.is_visible('#main') and await a.is_visible('#qr img'))
        await a.fill('#totp', '654321'); await a.click('#mfaGo'); await a.wait_for_timeout(400)
        t = await a.inner_text('#screens'); check('画面の表（日本語の名前・割合）', 'ホーム' in t and '97%' in t and '羽田の3D' in t, t)
        check('開かれなかった画面', '機内の速度' in await a.inner_text('#none') and 'ホーム、' not in await a.inner_text('#none'))
        check('外から来た名前は文字のまま', await a.evaluate('window.__xss') is None)
        await a.hover('#chart [data-i="10"]'); check('日ごとの数', 'アプリ' in await a.inner_text('#tip'))
        await a.mouse.move(0, 0); await a.screenshot(path=os.path.join(WORK,'usage_view.png'), full_page=True)
        await a.select_option('#who', 'web'); check('ブラウザだけ', '羽田の3D' not in await a.inner_text('#screens'))
        check('ページのエラーなし', not errs, errs)
        await b.close()
    print('全部成功' if not bad else f'NG {len(bad)}'); sys.exit(1 if bad else 0)
asyncio.run(main())
