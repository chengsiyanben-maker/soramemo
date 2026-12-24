import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# はじめて開いたとき（12/23 本人「新規ユーザーの入口をもっと簡略化して」）：登録・ログインの1画面 →（登録しないで見る）→ ホーム。使い方・メモ・予定・位置の許可は聞かない
#   メモ（O3）と予定（O4）はマイページから。位置の許可は、はじめて半券を切ったときに端末の確認だけ
#   範囲の中で半券を切ると b1（登録しないと印は押されない）→ やめると押されない → 登録すると、その印を押す
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
import asyncio, json, datetime
from playwright.async_api import async_playwright
SHOTS = os.path.join(HERE, '..', '..', 'docs', 'pm', 'shots-onboarding-b'); os.makedirs(SHOTS, exist_ok=True)
FRESH = 'window.__userCreatedAt = new Date().toISOString();'
NEW = "[{user_id:'u1', display_name:null, persona:'unanswered', terms_version:null, privacy_version:null, agreed_at:null}]"
HANEDA = (35.5494, 139.7798)
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
async def page(b, w=390, h=844, init='', shots=True, geo=HANEDA):
    c = await b.new_context(viewport={'width':w,'height':h}, device_scale_factor=2 if shots else 1, geolocation={'latitude':geo[0],'longitude':geo[1],'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    await c.add_init_script("localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');" + init)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://'+os.path.join(WORK,'index_server_test.html')); await pg.wait_for_load_state('load')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(600)
    return c, pg, errs
async def step(pg): return await pg.evaluate('$("dAuth").open ? AU.flow + ":" + AU.step : "closed"')
async def shot(pg, name): await pg.screenshot(path=os.path.join(SHOTS, name + '.png'))
# 横のはみ出し・12px 未満の字・押す所の高さ（見えているボタン）
LINT = """(() => { const d = document.querySelector('dialog[open]') || document.body, bad = [], small = [], over = [];
  for(const e of d.querySelectorAll('button, select, input, a')){ const r = e.getBoundingClientRect(); if(!r.width || getComputedStyle(e).visibility === 'hidden') continue; if(r.height < 44 && !e.closest('.steps')) bad.push((e.textContent || e.id || e.tagName).trim().slice(0, 12) + ':' + Math.round(r.height)); if(r.right > innerWidth + 1) over.push((e.textContent || '').trim().slice(0, 12)); }
  for(const e of d.querySelectorAll('*')){ if(!e.childNodes.length || ![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue; const f = parseFloat(getComputedStyle(e).fontSize); if(f < 12) small.push(e.textContent.trim().slice(0, 10) + ':' + f); }
  return { bad, small, over, sw: document.documentElement.scrollWidth, iw: innerWidth }; })()"""
async def lint(pg, label):
    r = await pg.evaluate(LINT)
    check(f'{label}：はみ出しなし・12px 未満なし・押す所 44 以上', not r['bad'] and not r['small'] and not r['over'] and r['sw'] <= r['iw'], r)
async def main():
    day = (datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=9) + datetime.timedelta(days=14)).strftime('%Y-%m-%d')
    async with async_playwright() as p:
        b = await p.chromium.launch()
        # 1. はじめて開く：そのままホーム
        c, pg, errs = await page(b, init=f"window.__profiles = {NEW}; window.__viewPrefs = []; {FRESH}")
        check('はじめて開くと、登録・ログインの画面が1つだけ', await step(pg) == 'login:way' and await pg.locator('dialog[open]').count() == 1 and not await pg.evaluate("$('dGuide').open"), await step(pg))
        await lint(pg, 'はじめての登録')
        check('選ぶまでは「済み」にしない', await pg.evaluate("localStorage.getItem('soramemo.onboarded')") is None)
        await pg.click('#dAuth [data-au=close]'); await pg.wait_for_timeout(150)
        check('「登録しないで見る」でホームへ', await step(pg) == 'closed' and await pg.evaluate('currentView()') == 'home')
        check('ホームだけで入口がそろう：半券・はじめの3つ・羽田のいま・デモ・ログイン', await pg.is_visible('#checkin') and await pg.is_visible('#obTryGo') and await pg.is_visible('[data-gate-demo]') and 'ログイン' in await pg.inner_text('#openSettings') and 'はじめの3つ' in await pg.inner_text('#first3')); await shot(pg, 'o1-intro')
        check('開いた記録は1回だけ', await pg.evaluate("localStorage.getItem('soramemo.onboarded')") == '1')
        check('ホームに重ねて何も聞かない', await pg.locator('dialog[open]').count() == 0)
        # メモと予定はマイページの入口から（ここでは同じ画面を直に開く）
        hnd, cts, fuk = [await pg.evaluate(f"IATA.{x}.id") for x in ('HND', 'CTS', 'FUK')]
        await pg.evaluate("obnOpen('o3')"); await pg.wait_for_timeout(100)
        check('メモ：0件は「これから最初の1空港へ」', await step(pg) == 'onb:o3' and 'これから最初の1空港へ' in await pg.inner_text('#dAuth'))
        await pg.click(f'[data-ob-memo="{hnd}"]'); await pg.click(f'[data-ob-memo="{cts}"]')
        await pg.click('[data-ob-rg="九州"]'); await pg.wait_for_timeout(50)
        await pg.click(f'.obrg.open [data-ob-memo="{fuk}"]'); await pg.wait_for_timeout(50)
        check('メモ：選んだ数がその場で増える（3 / 86）', await pg.inner_text('#obMemoN') == '3')
        check('メモ：選んだ空港は淡いピン（押した状態）', await pg.evaluate(f"document.querySelector('[data-ob-memo=\"{hnd}\"]').getAttribute('aria-pressed')") == 'true')
        await shot(pg, 'o3-visited'); await lint(pg, 'メモ')
        await pg.click('[data-ob=save]'); await pg.wait_for_timeout(300)
        await pg.evaluate("obnOpen('o4')"); await pg.wait_for_timeout(100)
        await pg.select_option('#obFrom', str(hnd)); await pg.wait_for_timeout(50)
        await pg.click('[data-ob=save]'); await pg.wait_for_timeout(100)
        check('予定：出発だけでは保存しない', await step(pg) == 'onb:o4')
        await pg.select_option('#obTo', str(cts)); await pg.wait_for_timeout(50)
        await pg.fill('#obDay', day); await pg.dispatch_event('#obDay', 'change'); await pg.wait_for_timeout(50)
        check('予定：そろうと「あと14日」', 'あと14日' in await pg.inner_text('#dAuth'))
        await shot(pg, 'o4-plan'); await lint(pg, '予定')
        await pg.click('[data-ob=save]'); await pg.wait_for_timeout(400)
        ob = await pg.evaluate("JSON.parse(localStorage.getItem('soramemo.ob'))")
        check('メモ・予定は端末に（サーバーには送らない）', sorted(ob['memo']) == sorted([hnd, cts, fuk]) and ob['plan']['day'] == day, ob)
        check('構成は変えない（全部乗せのまま）', await pg.evaluate('PERSONA') == 'all')
        await pg.wait_for_function('$("bpass").dataset.state === "in"', timeout=10000)
        check('ログインしていなくても半券は同じ形（範囲の中）', await pg.evaluate('$("bpass").dataset.state') == 'in' and '右へ' in await pg.inner_text('#checkin'))
        check('ホーム：「いま空港にいなくても試せます」', await pg.is_visible('#obTry') and '羽田のいまを見る' in await pg.inner_text('#obTry') and not await pg.is_visible('#gateNorm'))
        await pg.evaluate('$("homeSheet").sheetGo("full")'); await pg.wait_for_timeout(400)
        check('ホーム：次のフライト（HND → CTS・あと14日）', await pg.is_visible('#obPlanCard') and 'HND → CTS' in await pg.inner_text('#obPlanCard') and '14' in await pg.inner_text('#obPlanCard'))
        await pg.evaluate('$("homeSheet").sheetGo("half")'); await pg.wait_for_timeout(400); await shot(pg, 'o6-home')
        await pg.evaluate("goTab('book')"); await pg.wait_for_timeout(700)
        check('図鑑：メモの空港は淡く（3つ）', await pg.locator('#zkBody .zk-ap.memo').count() >= 3, await pg.locator('#zkBody .zk-ap.memo').count())
        await pg.evaluate(f"zkJump && zkJump('関東')"); await pg.wait_for_timeout(300); await shot(pg, 'book-memo')
        await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(500)
        # 2. 半券を切る → b1。やめると印は押されない
        n0 = await pg.evaluate('__fake.db.checkins.length')
        await pg.evaluate('checkin()'); await pg.wait_for_function('$("dObReg").open', timeout=10000)
        t = await pg.inner_text('#dObReg')
        check('範囲の中で切ると b1（スタンプを残すために登録）', '記録をバックアップ' in t and '登録しないと' in t and 'スタンプはもらえません' in t and '無料' in t, t[:120])
        check('b1：登録とログインを選ばせない・コードかパスワードを選べる', '登録済みの方は' not in t and 'メールのコードで続ける' in t and 'パスワードで続ける' in t)
        check('b1：メモ（3空港）と予定はこの端末にだけ残る、と書く', '3空港' in t and 'この端末にだけ' in t)
        await shot(pg, 'b1-backup'); await lint(pg, 'b1')
        await pg.click('[data-obreg=later]'); await pg.wait_for_timeout(200)
        check('「いまはやめる」：スタンプは押されず、そう伝える', await pg.evaluate('__fake.db.checkins.length') == n0 and 'スタンプはもらえていません' in await pg.inner_text('#msg') and await pg.evaluate('S.checkins.length') == 0)
        # 3. もう一度切って登録 → コード → 同意 → その印を押す
        await pg.evaluate('checkin()'); await pg.wait_for_function('$("dObReg").open', timeout=10000)
        await pg.click('[data-obreg=send]'); await pg.wait_for_timeout(100)
        check('メールが空なら送らない', 'メールアドレス' in await pg.inner_text('#obRegMsg') and await pg.evaluate('!window.__otp'))
        await pg.fill('#obRegEmail', 'sora@example.jp'); await pg.click('[data-obreg=send]'); await pg.wait_for_timeout(400)
        o = await pg.evaluate('JSON.stringify(window.__otp)')
        check('確認コードを送る（アカウントを作る）→ コードの画面', await step(pg) == 'login:code' and '"shouldCreateUser":true' in o and 'sora@example.jp' in o, o[:120])
        await pg.fill('#auCode', '12345678'); await pg.dispatch_event('#auCode', 'input'); await pg.click('#dAuth [data-au=verify]'); await pg.wait_for_timeout(700)
        check('コード → 同意（名前・使い方は聞かない）', await step(pg) == 'signup:terms'); await lint(pg, '同意')
        await pg.click('#dAuth [data-au=agree]'); await pg.wait_for_timeout(1500)
        check('同意 → ホームへ', await step(pg) == 'closed')
        await pg.wait_for_function(f'__fake.db.checkins.length > {n0}', timeout=10000)
        check('登録を終えると、そのスタンプを押す（サーバーで判定し直す）', await pg.evaluate('__fake.db.checkins.length') == n0 + 1 and await pg.evaluate(f'__fake.db.checkins[__fake.db.checkins.length - 1].airport_id === {hnd}'))
        await pg.wait_for_timeout(600); await shot(pg, 'b1-after-stamp')
        check('ログインしたら「試せます」は出ない', not await pg.is_visible('#homeGate'))
        check('はじめての流れ・登録：エラーなし', not errs, errs); await c.close()

        # 4. 範囲の外で切る → 登録の画面は出さない（距離の文）
        c, pg, errs = await page(b, init="localStorage.setItem('soramemo.onboarded','1');", shots=False, geo=(35.69, 139.70))
        await pg.evaluate('checkin()'); await pg.wait_for_timeout(1500)
        check('範囲の外：b1 は出さず、押せない理由を出す（ログインした人と同じ文）', not await pg.evaluate('$("dObReg").open') and len((await pg.inner_text('#msg')).strip()) > 0 and await pg.evaluate('__fake.db.checkins.length') == 1, await pg.inner_text('#msg'))
        check('範囲の外：エラーなし', not errs, errs); await c.close()

        # 5. ホームの「ログイン」「デモで試す」・マイページからメモと予定を直す
        c, pg, errs = await page(b, init="localStorage.setItem('soramemo.onboarded','1');", shots=False)
        await pg.click('#openSettings'); await pg.wait_for_timeout(200)
        check('ホームの「ログイン」→ ログイン・登録の画面', await step(pg) == 'login:way')
        await pg.keyboard.press('Escape'); await pg.wait_for_timeout(200)
        check('Esc で閉じるとホーム', await step(pg) == 'closed')
        await pg.click('[data-gate-demo]'); await pg.wait_for_timeout(900)
        check('ホームの「デモで試す」1回でデモが始まる', await pg.evaluate('demo') is True)
        await pg.evaluate("$('toggleDemo').click()"); await pg.wait_for_timeout(700)
        await pg.evaluate("__fake.login()"); await pg.wait_for_timeout(1200)
        await pg.evaluate("openMyPage && openMyPage('acct')"); await pg.wait_for_timeout(300)
        await pg.evaluate("$('memoEdit').click()"); await pg.wait_for_timeout(200)
        check('マイページの「行ったことがある空港（メモ）」からメモを開く', await step(pg) == 'onb:o3' and '保存する' in await pg.inner_text('#auFoot'))
        await pg.click(f'[data-ob-memo="{await pg.evaluate("IATA.ITM.id")}"]'); await pg.click('[data-ob=save]'); await pg.wait_for_timeout(200)
        check('メモを直して保存', await step(pg) == 'closed' and await pg.evaluate("JSON.parse(localStorage.getItem('soramemo.ob')).memo.includes(IATA.ITM.id)"))
        await pg.evaluate("openMyPage('acct')"); await pg.evaluate("$('planEdit').click()"); await pg.wait_for_timeout(200)
        check('マイページの「次のフライトの予定・身近な空港」から予定を開く', await step(pg) == 'onb:o4' and '保存する' in await pg.inner_text('#auFoot'))
        await pg.click('[data-ob-myap] >> nth=1'); await pg.click('[data-ob=save]'); await pg.wait_for_timeout(200)
        check('身近な空港を保存（メモは消えない）', await pg.evaluate("(o => !!o.myAp && o.memo.length)(JSON.parse(localStorage.getItem('soramemo.ob')))") == 1)
        check('ログイン・メモの直し：エラーなし', not errs, errs); await c.close()

        # 6. 375×667：全部の段が送らずにボタンまで届く
        c, pg, errs = await page(b, 375, 667)
        await lint(pg, '667 はじめての登録')
        r = await pg.evaluate("(() => { const b = document.querySelector('#dAuth [data-au=demo]').getBoundingClientRect(); return [Math.round(b.bottom), innerHeight]; })()")
        check('667 はじめての登録：「デモで試す」まで送らずに見える', r[0] <= r[1], r)
        await pg.click('#dAuth [data-au=close]'); await pg.wait_for_timeout(150)
        for s in ('o3', 'o4'):
            await pg.evaluate(f"obnOpen('{s}')"); await pg.wait_for_timeout(80)
            await shot(pg, f'{s}-667'); await lint(pg, f'667 {s}')
            r = await pg.evaluate("(() => { const b = document.querySelector('#auFoot .cta').getBoundingClientRect(); return [Math.round(b.top), Math.round(b.bottom), innerHeight]; })()")
            check(f'667 {s}：下のボタンは送らずに押せる（画面の中）', r[1] <= r[2] and r[0] >= 0, r)
        await pg.evaluate("AU.flow = 'login'; authClose(); localStorage.setItem('soramemo.onboarded','1'); obHomeRender()"); await pg.wait_for_timeout(800)
        await shot(pg, 'o6-home-667')
        r = await pg.evaluate("(() => { const z = document.querySelector('.leaflet-control-zoom-in'); if(!z) return 'none'; const q = z.getBoundingClientRect(), t = document.elementFromPoint(q.left + q.width/2, q.top + q.height/2); return !!t && (t === z || z.contains(t)); })()")
        check('667 ホーム：「試せます」があっても地図の＋が押せる', r is True or r == 'none', r)
        await pg.evaluate('checkin()'); await pg.wait_for_function('$("dObReg").open', timeout=10000); await pg.wait_for_timeout(300)
        await shot(pg, 'b1-backup-667'); await lint(pg, '667 b1')
        check('667：エラーなし', not errs, errs); await c.close()
        await b.close()
    print('errors', fails)
asyncio.run(main())
