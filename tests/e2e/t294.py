import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# はじめて入れた人が迷った所の直し（12/24 本人「初めて入れた人の印象を見たい」→「入口・1便目・表示の誤りを直す」）
#   ・はじめの画面：何のアプリかの一文と絵。ボタンが画面に収まる
#   ・便の入力：便名と日付が先。登録していない人が残そうとしたら、理由と入れた便を出す
#   ・ホーム：手で残した便も数える・次に乗る日の「あと◯日」が見える・タブの吹き出しを「はじめの3つ」に重ねない
#   ・3文字の記号がない空港（調布・新島・神津島）を、それぞれの名前で出す
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
import asyncio, datetime
from playwright.async_api import async_playwright
SHOTS = os.path.join(WORK, 'shots-first-impression'); os.makedirs(SHOTS, exist_ok=True)
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
async def page(b, w=390, h=844, init=''):
    c = await b.new_context(viewport={'width':w,'height':h}, device_scale_factor=2, geolocation={'latitude':36.5,'longitude':138.2,'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
    await c.add_init_script("localStorage.setItem('soramemo.install.later','1');" + init)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://'+os.path.join(WORK,'index_server_test.html'))
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(700)
    return c, pg, errs
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for w, h in ((390, 844), (430, 932), (375, 667), (320, 568)):
            c, pg, errs = await page(b, w, h)
            for apple in (False, True):   # iPhone のアプリでは Apple のボタンが1つ増える
                if apple: await pg.evaluate("document.querySelector('.au-ways').insertAdjacentHTML('beforeend', '<button class=\"au-apple\" type=\"button\">Appleで続ける</button>')")
                t = await pg.inner_text('#dAuth'); r = await pg.evaluate("(() => { const a = document.querySelector('.au-art'), q = s => document.querySelector(s).getBoundingClientRect(); return { sh:$('dAuth').scrollHeight, ch:$('dAuth').clientHeight, sw:$('dAuth').scrollWidth, cw:$('dAuth').clientWidth, art:a ? a.offsetHeight : 0, bottom:a ? a.getBoundingClientRect().bottom : 0, foot:q('.au-ways').top }; })()")
                n = f'{w}×{h}{"・Apple あり" if apple else ""}'
                check(f'{n}：何のアプリかの一文', '乗った便を地図に残す' in t and '登録しないで見る' in t)
                check(f'{n}：1画面に収まり、絵がボタンに重ならない', (h < 600 and apple or r['sh'] <= r['ch'] + 1) and r['sw'] <= r['cw'] and r['bottom'] <= r['foot'], r)
                if h >= 800: check(f'{n}：絵が見える', r['art'] >= 120, r)
                await pg.screenshot(path=os.path.join(SHOTS, f'first-{w}x{h}{"-apple" if apple else ""}.png'))
            check(f'{w}×{h}：JS のエラーがない', not errs, errs[:3]); await c.close()
        c, pg, errs = await page(b, init="window.__userCreatedAt = new Date().toISOString();")
        await pg.click('#dAuth [data-au=close]'); await pg.wait_for_timeout(300)
        # 空港の名前と、あと◯日
        await pg.click('[data-f3="plan"]'); await pg.wait_for_timeout(200)
        ops = await pg.evaluate("[...$('obFrom').options].map(o => o.text)")
        check('空港の一覧に同じ名前がない・「—」がない', len(ops) == len(set(ops)) and not any('—' in o for o in ops), [o for o in ops if ops.count(o) > 1 or '—' in o])
        check('調布・新島・神津島がそれぞれある', all(x in ops for x in ('調布', '新島', '神津島')))
        hnd, cts, chofu = [await pg.evaluate(f"A.find(a => a.name.startsWith('{x}')).id") for x in ('東京国際', '新千歳', '調布')]
        day = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=9, days=17)).strftime('%Y-%m-%d')
        await pg.select_option('#obFrom', str(chofu)); await pg.select_option('#obTo', str(cts)); await pg.fill('#obDay', day); await pg.dispatch_event('#obDay', 'change'); await pg.click('[data-ob=save]'); await pg.wait_for_timeout(400)
        check('入れた直後に「あと17日」', 'あと17日' in await pg.evaluate('document.body.innerText'))
        r = await pg.evaluate("(() => { const e = document.querySelector('#first3 .dl'); return e && [e.innerText.replace(/\\s/g, ''), e.getBoundingClientRect().bottom <= document.querySelector('nav.tabs .in').getBoundingClientRect().top]; })()")
        check('「あと17日」がタブ帯に隠れずに見える', r == ['あと17日', True], r); await pg.screenshot(path=os.path.join(SHOTS, 'plan.png'))
        check('予定のカードの空港も名前', '調布' in await pg.evaluate("$('obPlanCard').textContent") and '—' not in await pg.evaluate("$('obPlanCard').textContent"))
        # 便の入力
        await pg.click('[data-f3="flight"]'); await pg.wait_for_timeout(500)
        o = await pg.evaluate("(() => { const t = id => $(id).getBoundingClientRect().top; return [t('mNo'), t('mDate'), t('mFrom'), t('mAirline'), $('mNo').scrollWidth <= $('mNo').clientWidth]; })()")
        check('便名と日付が、空港より先', o[0] == o[1] < o[2] < o[3] and o[4], o); await pg.screenshot(path=os.path.join(SHOTS, 'form.png'))
        await pg.fill('#mNo', 'JL509'); await pg.fill('#mDate', '2026-11-03'); await pg.select_option('#mFrom', str(hnd)); await pg.select_option('#mTo', str(cts))
        await pg.evaluate('__fake.db.checkins.length = 0; __fake.db.flights.length = 0; __fake.db.manual_flights.length = 0; clearTimeout(MNO_T)')
        await pg.click('#mAdd'); await pg.wait_for_timeout(300); t = await pg.inner_text('#dAuth')
        check('登録の画面に、理由と入れた便', 'この便を残すために' in t and 'そのまま残ります' in t and '羽田 → 新千歳' in t and 'JL509' in t, t); await pg.screenshot(path=os.path.join(SHOTS, 'why.png'))
        await pg.click('#dAuth [data-au=to-code]'); await pg.wait_for_timeout(100); await pg.click('#dAuth [data-au=to-way]'); await pg.wait_for_timeout(100)
        check('メールの画面から戻っても、理由が残る', 'この便を残すために' in await pg.inner_text('#dAuth'))
        await pg.evaluate("authClose()"); await pg.click('#openSettings'); await pg.wait_for_timeout(300)
        check('ふつうに開いたときは、理由を出さない', 'この便を残すために' not in await pg.inner_text('#dAuth')); await pg.evaluate("authClose()")
        await pg.click('#mAdd'); await pg.wait_for_timeout(300); await pg.click('#dAuth [data-au=to-code]'); await pg.wait_for_timeout(150); await pg.fill('#auEmail', 'new@example.com'); await pg.click('[data-au="login-send"]'); await pg.wait_for_timeout(500)
        await pg.fill('#auCode', '12345678'); await pg.wait_for_timeout(200)
        if await pg.is_visible('[data-au="verify"]'): await pg.click('[data-au="verify"]')
        await pg.wait_for_timeout(900)
        if await pg.is_visible('[data-au="agree"]'): await pg.click('[data-au="agree"]')
        await pg.wait_for_timeout(2500); await pg.evaluate("goTab('home')"); await pg.wait_for_timeout(600)
        check('ホームのフライトが 1（手で残した便も数える）', await pg.inner_text('#hsFl') == '1' and await pg.is_visible('#homeStrip'), await pg.inner_text('#hsFl'))
        check('はじめの3つに、タブの吹き出しを重ねない', await pg.is_visible('#first3') and await pg.locator('#tpTip').count() == 0); await pg.screenshot(path=os.path.join(SHOTS, 'home.png'))
        await pg.click('#obTryX'); await pg.wait_for_timeout(200)
        check('閉じたあとは、吹き出しが出せる', await pg.evaluate('tpTipMaybe()') is True)
        # 案内板：相手が分からない推定の便
        x = await pg.evaluate("[true, false].map(i => { const h = document.createElement('div'); TT_USUAL.set(ttKey('arr'), { rows:[{ flight:'BC304', other:null, sched:new Date(Date.now() + 36e5).toISOString(), usual:true, intl:i, aircraft:'B738' }], to:Date.now() + 1e9, at:Date.now(), busy:false }); h.innerHTML = boardTT({ next_arr:[], bad:[] }, Date.now(), 'arr'); return h.querySelector('.c-dst b').textContent; })")
        check('相手が分からない便：海外の会社は「海外」、国内の会社は「国内」', x == ['海外', '国内'], x)
        check('JS のエラーがない', not errs, errs[:3]); await c.close(); await b.close()
    print('errors', fails); sys.exit(1 if fails else 0)
asyncio.run(main())
