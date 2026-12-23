import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# パスワードでのログイン（12/15 本人「パスワードも入れるか」「1.0で」）
#   ログインの画面 → 上の切り替えで「パスワード」→ 違うパスワードは断る → 正しいパスワードで入る（ロボット除けなし＝アプリの道：サーバーの pw-login → setSession）
#   マイページの「パスワード」→ 設定する（8文字以上・英字と数字）→ 設定済みになる／忘れたときはメールのコードへ戻る
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
import asyncio
from playwright.async_api import async_playwright
SHOTS = os.path.join(WORK, 'password_shots'); os.makedirs(SHOTS, exist_ok=True)
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
LINT = """(() => { const d = document.querySelector('dialog[open]') || document.body, bad = [], over = [];
  for(const e of d.querySelectorAll('button, input')){ const r = e.getBoundingClientRect(); if(!r.width || getComputedStyle(e).visibility === 'hidden') continue; if(r.height < 44 && !e.closest('.steps') && !e.classList.contains('back')) bad.push((e.textContent || e.id).trim().slice(0, 12) + ':' + Math.round(r.height)); if(r.right > innerWidth + 1) over.push((e.textContent || e.id).trim().slice(0, 12)); }
  return { bad, over }; })()"""
async def page(b, init):
    c = await b.new_context(viewport={'width':390,'height':844}, device_scale_factor=2, geolocation={'latitude':35.55,'longitude':139.78,'accuracy':20}, permissions=['geolocation'])
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    await c.add_init_script("localStorage.setItem('soramemo.onboarded','1');" + init)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(400)
    return c, pg, errs
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # 1. パスワードでログイン
        c, pg, errs = await page(b, "window.__pw = 'sora1234';")
        await pg.evaluate('authOpen("login", "login")'); await pg.wait_for_timeout(100)
        t = await pg.inner_text('#dAuth')
        check('ログインの画面で「メールのコード」「パスワード」を選べる', 'メールのコード' in t and 'パスワード' in t and await pg.locator('#dAuth .au-way button').count() == 2, t[-200:])
        await pg.fill('#auEmail', 'sora@example.jp')
        await pg.click('#dAuth [data-au=to-pw]'); await pg.wait_for_timeout(100)
        check('パスワードの画面へ（メールは引き継ぐ）', await pg.evaluate('AU.step') == 'pw' and await pg.input_value('#auEmail') == 'sora@example.jp')
        check('パスワードの欄は伏せ字・current-password', await pg.get_attribute('#auPw', 'type') == 'password' and await pg.get_attribute('#auPw', 'autocomplete') == 'current-password')
        r = await pg.evaluate(LINT); check('パスワードの画面：押す所 44 以上・はみ出しなし', not r['bad'] and not r['over'], r)
        await pg.screenshot(path=os.path.join(SHOTS, '01-pw-login.png'))
        await pg.fill('#auPw', 'wrong999'); await pg.click('#dAuth [data-au=pw-login]'); await pg.wait_for_timeout(300)
        msg = await pg.inner_text('#auMsg')
        check('違うパスワードは断る', 'パスワードが違います' in msg and await pg.evaluate('!user'), msg)
        check('サーバーの pw-login を呼ぶ（アプリの道）', await pg.evaluate('(window.__pwFn||[]).length') == 1 and await pg.evaluate('(window.__pwCalls||[]).length') == 0)
        check('断ったら欄を空に', await pg.input_value('#auPw') == '')
        await pg.click('#dAuth [data-au=pw-show]'); await pg.wait_for_timeout(50)
        check('「表示」で見える', await pg.get_attribute('#auPw', 'type') == 'text')
        await pg.fill('#auPw', 'sora1234'); await pg.press('#auPw', 'Enter'); await pg.wait_for_timeout(600)
        check('正しいパスワードで入る（setSession）', await pg.evaluate('!!user && user.id === "u1"') and await pg.evaluate('window.__setSession && window.__setSession.refresh_token') == 'rt-pw')
        check('入ったら画面を閉じる', not await pg.evaluate('$("dAuth").open'), await pg.evaluate('AU.flow + ":" + AU.step'))
        check('1. エラーなし', not errs, errs); await c.close()
        # 2. 5回続けて違うと休む・回数が多すぎるとき
        c, pg, errs = await page(b, "window.__pw = 'sora1234';")
        await pg.evaluate('authOpen("login", "login")'); await pg.click('#dAuth [data-au=to-pw]'); await pg.wait_for_timeout(400); await pg.fill('#auEmail', 'sora@example.jp')
        for i in range(5):
            await pg.fill('#auPw', 'bad' + str(i) + 'xxxxx'); await pg.click('#dAuth [data-au=pw-login]'); await pg.wait_for_timeout(200)
            try: await pg.wait_for_function(f'(window.__pwFn||[]).length >= {i + 1} && !AU.busy', timeout=3000)
            except Exception: check(f'違うパスワード {i + 1} 回目を送る', False, await pg.evaluate('AU.msg'))
        await pg.fill('#auPw', 'sora1234'); await pg.click('#dAuth [data-au=pw-login]'); await pg.wait_for_timeout(200)
        msg = await pg.inner_text('#auMsg')
        check('5回続けて違うと10分休む（正しくても送らない）', '少し休みます' in msg and await pg.evaluate('(window.__pwFn||[]).length') == 5, msg)
        await pg.evaluate("localStorage.removeItem('soramemo.pwFail'); window.__pwTooMany = true")
        await pg.fill('#auPw', 'sora1234'); await pg.click('#dAuth [data-au=pw-login]'); await pg.wait_for_timeout(200)
        msg = await pg.inner_text('#auMsg'); check('サーバーが回数で断ったとき', '回数が多すぎます' in msg, msg)
        await pg.click('#dAuth [data-au=pw-forgot]'); await pg.wait_for_timeout(100)
        msg = await pg.inner_text('#auMsg')
        check('忘れたとき：メールのコードの画面へ戻って案内', await pg.evaluate('AU.step') == 'login' and 'マイページの「パスワード」' in msg, msg)
        check('2. エラーなし', not errs, errs); await c.close()
        # 3. マイページで設定する
        c, pg, errs = await page(b, "")
        await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(500)
        await pg.evaluate('updateAuthUI()')
        check('マイページ：パスワードの行（未設定）', not await pg.evaluate('$("pwRow").hidden') and '未設定' in await pg.inner_text('#pwNow') and await pg.inner_text('#pwEdit') == '設定する')
        await pg.evaluate('$("pwEdit").click()'); await pg.wait_for_timeout(100)
        check('設定の画面', await pg.evaluate('AU.flow + ":" + AU.step') == 'pwset' + ':pwset' and await pg.get_attribute('#auPw', 'autocomplete') == 'new-password')
        await pg.fill('#auPw', 'abcdefgh'); await pg.wait_for_timeout(50)
        check('英字だけは保存できない', not await pg.is_enabled('#auFoot [data-au=pw-save]'))
        await pg.fill('#auPw', 'abc123'); await pg.wait_for_timeout(50)
        check('8文字未満は保存できない', not await pg.is_enabled('#auFoot [data-au=pw-save]'))
        await pg.fill('#auPw', 'sora2026x'); await pg.wait_for_timeout(50)
        check('8文字以上・英字と数字で保存できる', await pg.is_enabled('#auFoot [data-au=pw-save]'))
        r = await pg.evaluate(LINT); check('設定の画面：押す所 44 以上・はみ出しなし', not r['bad'] and not r['over'], r)
        await pg.screenshot(path=os.path.join(SHOTS, '02-pw-set.png'))
        await pg.click('#auFoot [data-au=pw-save]'); await pg.wait_for_timeout(300)
        u = await pg.evaluate('window.__updateUser')
        check('updateUser にパスワードと pw_set', u and u.get('password') == 'sora2026x' and u.get('data', {}).get('pw_set') is True, u)
        check('保存したら閉じて「設定済み」「変える」', not await pg.evaluate('$("dAuth").open') and '設定済み' in await pg.inner_text('#pwNow') and await pg.inner_text('#pwEdit') == '変える')
        # 弱いと言われたとき
        await pg.evaluate("window.__updErr = {code:'weak_password', message:'Password is known to be weak'}"); await pg.evaluate('$("pwEdit").click()'); await pg.wait_for_timeout(100)
        check('2回目は「変える」の見出し', 'パスワードを\n変える' in await pg.inner_text('#dAuth h1') or '変える' in await pg.inner_text('#dAuth h1'))
        await pg.fill('#auPw', 'password1'); await pg.click('#auFoot [data-au=pw-save]'); await pg.wait_for_timeout(300)
        msg = await pg.inner_text('#auMsg'); check('弱いパスワードの案内', '弱すぎる' in msg and await pg.evaluate('$("dAuth").open'), msg)
        check('3. エラーなし', not errs, errs); await c.close()
        # 4. パスワードでの新規登録：メールはコードで1回だけ確かめる → 同意 → パスワードを設定
        NEWP = "[{user_id:'u1', display_name:null, persona:'unanswered', terms_version:null, privacy_version:null, agreed_at:null}]"
        async def signup(init):
            c, pg, errs = await page(b, init)
            await pg.evaluate('authOpen("login", "pw")'); await pg.wait_for_timeout(100)
            await pg.fill('#auEmail', 'new@example.jp'); await pg.fill('#auPw', 'abc'); await pg.click('#dAuth [data-au=pw-signup]'); await pg.wait_for_timeout(100)
            check('短いパスワードでは送らない', '8文字以上' in await pg.inner_text('#auMsg') and await pg.evaluate('!window.__otp && AU.step === "pw"'))
            await pg.fill('#auPw', 'sora2026x'); await pg.click('#dAuth [data-au=pw-signup]'); await pg.wait_for_timeout(300)
            check('新規登録 → コードの画面（確認は1回だけと書く）', await pg.evaluate('AU.step') == 'code' and '1回だけ' in await pg.inner_text('#dAuth') and await pg.evaluate('!window.__updateUser'))
            await pg.fill('#auCode', '12345678'); await pg.dispatch_event('#auCode', 'input'); await pg.click('#dAuth [data-au=verify]'); await pg.wait_for_timeout(700)
            return c, pg, errs
        c, pg, errs = await signup(f"window.__profiles = {NEWP}; window.__viewPrefs = []; window.__userCreatedAt = new Date().toISOString();")
        check('コード → 同意（まだパスワードは設定しない）', await pg.evaluate('AU.step') == 'terms' and 'パスワードも設定します' in await pg.inner_text('#dAuth') and await pg.evaluate('!window.__updateUser && !window.__agree'))
        await pg.click('#dAuth [data-au=agree]'); await pg.wait_for_timeout(900); u = await pg.evaluate('window.__updateUser')
        check('同意 → 登録が終わり、決めたパスワードを設定', not await pg.evaluate('$("dAuth").open') and await pg.evaluate('!!window.__agree') and u and u.get('password') == 'sora2026x' and u.get('data', {}).get('pw_set') is True, u)
        check('パスワードは残さない（変数・端末の保存）', await pg.evaluate("!AU.pw && !AU.pwNew && !JSON.stringify(localStorage).includes('sora2026x')"))
        check('4. エラーなし', not errs, errs); await c.close()
        # 5. 登録のあるメールで「新規登録」：ログインになり、パスワードは変えない
        c, pg, errs = await signup("window.__userCreatedAt = '2026-10-01T00:00:00Z';")
        check('登録のあるメール：ログインし、パスワードは変えない', await pg.evaluate('!!user && !$("dAuth").open && !window.__updateUser && !AU.pwNew'), await pg.evaluate('AU.step'))
        check('5. エラーなし', not errs, errs); await c.close()
        # 6. 375×667：パスワードの画面もボタンまで収まる
        c, pg, errs = await page(b, ""); await pg.set_viewport_size({'width':375,'height':667})
        await pg.evaluate('authOpen("login", "pw")'); await pg.wait_for_timeout(200)
        r = await pg.evaluate("[...document.querySelectorAll('#auFoot button')].map(e => Math.round(e.getBoundingClientRect().bottom)).concat(innerHeight)")
        check('375×667：下のボタンが全部見える', max(r[:-1]) <= r[-1], r); r = await pg.evaluate(LINT); check('375×667：押す所 44 以上・はみ出しなし', not r['bad'] and not r['over'], r)
        check('6. エラーなし', not errs, errs); await c.close()
        await b.close()
    print('errors', fails)
asyncio.run(main())
