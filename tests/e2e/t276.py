import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# ログインを切らさない・はじめに登録（12/23 本人「はじめにユーザー登録を済ませてずっとできるように」）
#   電波が弱くて入場券を取り直せないときも、端末に札があればログインしたまま。空の一覧で残した記録を消さない。保留した印も消さない
#   ログアウトはこの端末だけ。断られて切れたときは、わけを伝える。iPhone のアプリはキーチェーンの控えから戻す
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
import asyncio, json
from playwright.async_api import async_playwright
KEY = 'sb-fake-auth-token'
TOK = json.dumps({'access_token':'old', 'refresh_token':'r1', 'expires_at':1, 'user':{'id':'u1', 'email':'test@example.com', 'created_at':'2026-10-01T00:00:00Z'}})
PUT = f"localStorage.setItem('{KEY}', {json.dumps(TOK)});"
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
async def ctx(b):
    c = await b.new_context(viewport={'width':390,'height':844})
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    return c
async def openp(c, init=''):
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    if init: await pg.add_init_script(init)
    await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(1000)
    return pg, errs
ST = "({ u:user && user.id, n:S.flights.length, at:S_CACHE_AT, late:AUTH_LATE, dlg:$('dAuth').open, msg:$('msg').textContent })"
CAP = """window.__kc = { v:%s, calls:[] }; window.Capacitor = { isNativePlatform:() => true, getPlatform:() => 'ios', Plugins:{ SoraDevice:{
  keepGet:async() => { __kc.calls.push('get'); return __kc.v ? { value:__kc.v } : {}; }, keepSet:async o => { __kc.calls.push('set'); __kc.v = o.value; }, keepClear:async() => { __kc.calls.push('clear'); __kc.v = null; } } } };"""
async def main():
    allerr = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # 1 はじめて：選ぶまで出る。選んだら次から出ない
        c = await ctx(b); pg, e = await openp(c); allerr += e
        check('1 はじめて開くと登録の画面', (await pg.evaluate(ST))['dlg'])
        await pg.close(); pg, e = await openp(c); allerr += e
        check('1 選ばずに閉じた人には、次も出る', (await pg.evaluate(ST))['dlg'])
        await pg.click('#dAuth [data-au=close]'); await pg.close(); pg, e = await openp(c); allerr += e
        check('1 「登録しないで見る」を選んだら、次からは出ない', not (await pg.evaluate(ST))['dlg'])
        await pg.click('#openSettings'); await pg.wait_for_timeout(150)
        check('1 自分で開いたログインの画面は、いつもの「あとで」', 'あとで' == (await pg.inner_text('#dAuth [data-au=close]')).strip())
        await c.close()
        c = await ctx(b); pg, e = await openp(c, 'window.__startSession = true;'); allerr += e
        check('1 ログインしている人には出ない（済みの印がなくても）', not (await pg.evaluate(ST))['dlg'])
        # 2 記録を読んでから、電波が弱い（入場券を取り直せない）ときに開き直す
        for _ in range(40):   # 混んでいるときは読み込みを待つ
            if await pg.evaluate("!!localStorage.getItem('soramemo.cache.u1')"): break
            await pg.wait_for_timeout(250)
        n = await pg.evaluate('S.flights.length'); await pg.close()
        pg, e = await openp(c, PUT + 'window.__noSession = true;'); allerr += e
        r = await pg.evaluate(ST)
        check('2 ログインしたまま・残した記録が出る・登録の画面は出ない', r['u'] == 'u1' and r['n'] == n and n > 0 and r['at'] > 0 and r['late'] and not r['dlg'], r)
        q = await pg.evaluate("""(async () => { localStorage.setItem(qKey(), JSON.stringify([{ a:IATA.HND.id, ts:Date.now(), cid:'x1', lat:35.55, lon:139.78 }])); window.__rpcs = []; await flushQueue(true); return { q:qLoad().length, rpc:(window.__rpcs || []).filter(x => /check/.test(x)) }; })()""")
        check('2 入場券がない間は、保留した印を送らず残す', q['q'] == 1 and not q['rpc'], q)
        await pg.evaluate("__fake.emit('INITIAL_SESSION', null)"); await pg.wait_for_timeout(300)
        check('2 「はじめの確かめ：なし」ではログアウトしない', await pg.evaluate("user && user.id") == 'u1')
        check('2 残した記録を空で上書きしない', await pg.evaluate("JSON.parse(localStorage.getItem('soramemo.cache.u1')).s.flights.length") == n)
        await pg.evaluate("localStorage.removeItem(qKey()); window.__noSession = false; window.__startSession = true; sb.auth.getSession().then(r => __fake.emit('TOKEN_REFRESHED', r.data.session))"); await pg.wait_for_timeout(1200)
        r = await pg.evaluate(ST)
        check('2 取り直せたら、サーバーから読み直す', r['u'] == 'u1' and r['at'] == 0 and not r['late'] and r['n'] == n, r)
        # 3 サーバーに断られた（本当に切れた）
        await pg.evaluate(f"localStorage.removeItem('{KEY}'); __fake.emit('SIGNED_OUT', null)"); await pg.wait_for_timeout(900)
        r = await pg.evaluate(ST)
        check('3 本当に切れたときは、わけを伝える', r['u'] is None and 'もう一度ログイン' in r['msg'], r)
        await c.close()
        # 4 ログアウトはこの端末だけ
        c = await ctx(b); pg, e = await openp(c, 'window.__startSession = true; window.__signOutEvent = true;'); allerr += e
        await pg.evaluate("window.__startSession = false; $('logout').click()"); await pg.wait_for_timeout(900)
        r = await pg.evaluate("({ o:window.__signOut, u:user, m:$('msg').textContent })")
        check('4 ログアウトはこの端末だけ・期限切れの文は出ない', r['o'] == {'scope':'local'} and r['u'] is None and '期限' not in r['m'], r)
        await c.close()
        # 4b すべての端末からログアウト：聞いてから。サーバーに届かなければ、どの端末も切らない
        c = await ctx(b); pg, e = await openp(c, 'window.__startSession = true; window.__signOutEvent = true;'); allerr += e
        await pg.evaluate("openMyPage('acct')"); await pg.wait_for_timeout(300); await pg.click('#outAll'); await pg.wait_for_timeout(200)
        check('4b 押しただけでは切れず、確かめの画面が出る', await pg.is_visible('#dOutAll') and not await pg.evaluate('window.__signOuts'))
        await pg.click('#dOutAll [data-close]'); await pg.wait_for_timeout(200)
        check('4b 「やめる」で閉じる・ログインしたまま', not await pg.is_visible('#dOutAll') and await pg.evaluate('user && user.id') == 'u1' and not await pg.evaluate('window.__signOuts'))
        for name, js in [('札を確かめられない', "window.__userErr = { status:403, message:'x' }"), ('ほかの端末を切れない', "window.__userErr = null; window.__outErr = { status:0, message:'x' }")]:
            await pg.evaluate(js); await pg.click('#outAll'); await pg.click('#oaYes'); await pg.wait_for_timeout(400)
            r = await pg.evaluate("({ u:user && user.id, m:$('oaMsg').textContent, s:window.__signOuts || [], dis:$('oaYes').disabled })")
            check('4b ' + name + 'ときは、この端末も切らずに伝える', r['u'] == 'u1' and '確かめられませんでした' in r['m'] and 'local' not in r['s'] and not r['dis'], r)
            await pg.click('#dOutAll [data-close]'); await pg.wait_for_timeout(200)
        await pg.evaluate("window.__outErr = null; window.__signOuts = []; window.__startSession = false"); await pg.click('#outAll'); await pg.click('#oaYes'); await pg.wait_for_timeout(1000)
        r = await pg.evaluate("({ s:window.__signOuts, u:user, m:$('msg').textContent, d:$('dOutAll').open, my:$('dSettings').open, c:localStorage.getItem('soramemo.cache.u1') })")
        check('4b ほかの端末、この端末の順に切る・残した記録も消す', r['s'] == ['others', 'local'] and r['u'] is None and 'すべての端末' in r['m'] and not r['d'] and not r['my'] and r['c'] is None, r)
        await c.close()
        # 5 iPhone のアプリ：画面の保存領域が消えても、キーチェーンの控えから戻る
        c = await ctx(b); pg, e = await openp(c, CAP % json.dumps(TOK) + 'window.__noSession = true;'); allerr += e
        r = await pg.evaluate(f"({{ u:user && user.id, t:!!localStorage.getItem('{KEY}'), dlg:$('dAuth').open }})")
        check('5 控えから戻す・登録の画面は出ない', r == {'u':'u1', 't':True, 'dlg':False}, r)
        await c.close()
        c = await ctx(b); pg, e = await openp(c, CAP % 'null' + PUT + 'window.__startSession = true;'); allerr += e
        check('5 ログインしていれば控えを置く', await pg.evaluate("__kc.v") == TOK, await pg.evaluate("__kc.calls"))
        await pg.evaluate("window.__startSession = false; $('logout').click()"); await pg.wait_for_timeout(700)
        check('5 ログアウトで控えも消す', await pg.evaluate("__kc.v") is None, await pg.evaluate("__kc.calls"))
        await c.close()
        c = await ctx(b); pg, e = await openp(c, "window.Capacitor = { isNativePlatform:() => true, getPlatform:() => 'ios', Plugins:{} }; window.__startSession = true;"); allerr += e
        check('5 部品のない前のアプリでも動く', await pg.evaluate("user && user.id") == 'u1')
        await b.close()
    check('エラーなし', not allerr, allerr[:3])
    print('全部成功' if not fails else 'NG: ' + ', '.join(fails))
asyncio.run(main())
