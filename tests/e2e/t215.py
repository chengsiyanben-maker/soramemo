# 印をもらったときのカード（11/30 checkin/stamp-card-b・画面案 design/stamp-card の案B）
#   1 はじめての印：上の札「はじめての印」・訪問 1回目・集めた空港 n/86・地方の小目標・ハンコ（press）・切り欠きの位置
#   2 2回目以降：上の札「チェックイン」・訪問 2回目（B3 の形）・前回から○日ぶり・「はじめての印」は出さない・滑走路の線や節目の縁取りはない
#   3 送信待ち（サーバー版で電波がない・届かない。偽のサーバー）：淡い印・「送信待ち」・押した時刻・確定まで数に入れない文・閉じるだけ
#   4 閉じる：✕・カードの外・下へなでる。ターミナルの印の画面（openTermStamp）は今の形のまま
#   5 375×667 でもカードが画面に収まり、下までなでて押せる・横にはみ出さない
import os, sys, asyncio
HERE = os.path.dirname(os.path.abspath(__file__)); WEB = os.path.abspath(os.path.join(HERE, '..', '..', 'web'))
WORK = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
import shutil
from playwright.async_api import async_playwright
sys.path.insert(0, HERE); from stamp_perf import GEO, WATCH
INIT = "localStorage.setItem('soramemo.onboarded','1');"
fails = []
def ok(cond, msg):
    print(('ok   ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)
async def open_demo(p, w, h):
    b = await p.chromium.launch(); c = await b.new_context(viewport={'width': w, 'height': h})
    await c.add_init_script(INIT); pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + os.path.join(WEB, 'index.html')); await pg.wait_for_function('typeof render === "function"'); await pg.wait_for_timeout(600)
    await pg.evaluate('openMyPage("adv")'); await pg.click('#toggleDemo'); await pg.wait_for_timeout(300)
    return b, pg, errs
async def waitjs(pg, expr, timeout=20000):
    for _ in range(timeout // 100):
        if await pg.evaluate(expr): return True
        await pg.wait_for_timeout(100)
    return False
async def stamp(pg, iata):
    v = await pg.evaluate(f"'a:'+A.find(a=>a.iata=='{iata}').id")
    await pg.select_option('#demoAirport', v); await pg.press('#checkin', 'Enter'); await pg.wait_for_timeout(1600)
async def main():
    allerrs = []
    async with async_playwright() as p:
        b, pg, errs = await open_demo(p, 390, 844)
        # 1 はじめての印
        n0 = await pg.evaluate('visited().size')
        await stamp(pg, 'IZO')
        r = await pg.evaluate("""(() => { const d = $('dStamp'), q = s => d.querySelector(s);
          return { open: d.open, scd: d.classList.contains('scd'), st: q('.scst') && q('.scst').textContent, name: q('#scName') && q('#scName').textContent,
            mx: [...q('.scmx').children].map(c => c.querySelector('.k').textContent + ' ' + (c.querySelector('.vh') || c.querySelector('.scnum')).textContent + ' ' + [...c.querySelectorAll('.scu')].map(u => u.textContent).join(' ')).join(' '), goal: q('.scgoal') && q('.scgoal').innerText.replace(/\\s+/g, ' '), press: !!q('.stampwrap.press-on'),
            ny: parseFloat(q('.sc').style.getPropertyValue('--ny')), mxTop: q('.scmx').offsetTop, rwy: !!q('.rwy'), ring: !!q('.scst.ms'),
            share: !!q('[data-share-a]'), photo: !!q('[data-photo-a]'), lab: d.getAttribute('aria-labelledby') }; })()""")
        print(' 1:', r)
        ok(r['open'] and r['scd'], '1 スタンプのカード（.scd）が開く')
        ok(r['st'] == 'はじめてのスタンプ' and r['name'] == '出雲空港' and r['lab'] == 'scName', '1 上の札「はじめてのスタンプ」と空港名（見出しで読み上げる）')
        ok('訪問 1 回目' in r['mx'] and f'集めた空港 {n0 + 1} /86' in r['mx'], f"1 訪問 1回目・集めた空港 {n0 + 1}/86（{r['mx']}）")
        ok(r['goal'] and r['goal'].startswith('中国') and '/9' in r['goal'] and '中国がそろいます' in r['goal'], f"1 地方の小目標（{r['goal']}）")
        ok(r['press'], '1 ハンコが押される（press）')
        ok(abs(r['ny'] - (r['mxTop'] - 11)) < 1, '1 半券の切り欠きは数字のかたまりの少し上')
        ok(not r['rwy'] and not r['ring'], '1 滑走路の線・節目の縁取りはない')
        ok(r['share'] and r['photo'], '1 画像で共有・写真に押す')
        await pg.click('#dStamp .scx'); ok(not await pg.evaluate("$('dStamp').open"), '4 ✕で閉じる')
        # 2 2回目以降（ほかの空港を挟んで出雲へ戻る）
        await stamp(pg, 'ITM'); await pg.mouse.click(195, 20); await pg.wait_for_timeout(200)
        ok(not await pg.evaluate("$('dStamp').open"), '4 カードの外を押すと閉じる')
        await stamp(pg, 'IZO')
        r = await pg.evaluate("""(() => { const d = $('dStamp'), q = s => d.querySelector(s);
          return { st: q('.scst').textContent, mx: [...q('.scmx').children].map(c => c.querySelector('.k').textContent + ' ' + (c.querySelector('.vh') || c.querySelector('.scnum')).textContent + ' ' + [...c.querySelectorAll('.scu')].map(u => u.textContent).join(' ')).join(' '), body: q('.sc').innerText, flight: !!q('[data-flight]'), hint: q('.schint') && q('.schint').textContent }; })()""")
        print(' 2:', r)
        ok(r['st'] == 'スタンプ' and 'はじめてのスタンプ' not in r['body'], '2 上の札は「スタンプ」（はじめてのスタンプは出さない）')
        ok('訪問 2 回目' in r['mx'] and '前回から' in r['mx'], f"2 訪問 2回目・前回から（{r['mx']}）")
        ok(r['flight'] and r['hint'] and '伊丹 → 出雲' in r['hint'] and 'km の移動を記録しました' in r['hint'], f"2 フライトの行と「乗った便を記録する」（{r['hint']}）")
        # 4 下へなでて閉じる
        bx = await pg.locator('#dStamp .scgrab').bounding_box()
        await pg.mouse.move(bx['x'] + 20, bx['y'] + 2); await pg.mouse.down(); await pg.mouse.move(bx['x'] + 60, bx['y'] + 120, steps=5); await pg.mouse.up(); await pg.wait_for_timeout(200)
        ok(not await pg.evaluate("$('dStamp').open"), '4 上の所を下へなでると閉じる')
        # 3b 開いたあとで保留になった（混んでいる）ときは、描き直して淡い印に
        await stamp(pg, 'HND'); await pg.evaluate('scQueued()'); await pg.wait_for_timeout(100)
        ok(await pg.evaluate("$('dStamp').querySelector('.scst').textContent === '送信待ち' && $('dStamp').classList.contains('still')"), '3 開いたあとの保留は動かさずに「送信待ち」へ描き直す')
        await pg.click('#dStamp [data-close]')
        # 4 ターミナルの印の画面は今の形
        await pg.evaluate("openTermStamp(A.find(a=>a.iata=='HND').id, 'HND-T1')"); await pg.wait_for_timeout(200)
        ok(await pg.evaluate("$('dStamp').open && !$('dStamp').classList.contains('scd') && !!$('dStamp').querySelector('.row2 .btn2')"), '4 ターミナルのスタンプの画面は今の形のまま')
        await pg.evaluate("$('dStamp').close()")
        allerrs += errs; await b.close()
        # 3 送信待ち（サーバー版で電波がない：はじめから淡い印）・届かない（開いたあとで淡い印へ）
        shutil.copy(os.path.join(WEB, 'index.html'), os.path.join(WORK, 'index_server_test.html'))
        open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
        for mode in ('offline', 'busy'):
            b = await p.chromium.launch(); c = await b.new_context(viewport={'width': 390, 'height': 844}, permissions=['geolocation'])
            await c.add_init_script(INIT + GEO)
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
            pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto('file://' + os.path.join(WORK, 'index_server_test.html')); await pg.wait_for_function('typeof render === "function" && window.__fake'); await pg.wait_for_timeout(500)
            await pg.evaluate('__fake.login()'); await waitjs(pg, 'S.checkins.length >= 1'); await pg.wait_for_timeout(1200)
            await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); HOME_POS = null; POS_LAST = null; GEO_WARM = null; homeLocStop()")
            await pg.evaluate('__geo.lat = 35.5494; __geo.lon = 139.7798; __geo.delay = 200; __geo.acc = 20; window.__offline = true')
            if mode == 'offline': await pg.evaluate("Object.defineProperty(navigator, 'onLine', {configurable:true, get(){ return false; }})")
            await pg.evaluate(WATCH); await waitjs(pg, "$('dStamp').open && $('dStamp').classList.contains('scd')"); await pg.wait_for_timeout(1200)
            r = await pg.evaluate("""(() => { const d = $('dStamp'), q = s => d.querySelector(s);
              return { st: q('.scst').textContent, pale: !!q('.scmark.pale'), mx: q('.scmx').innerText.replace(/\\s+/g, ' '), note: q('.scnote') && q('.scnote').textContent,
                share: !!q('[data-share-a]'), main: q('.scpill.main').textContent, goal: !!q('.scgoal'), still: d.classList.contains('still') }; })()""")
            print(f' 3 {mode}:', r)
            ok(r['st'] == '送信待ち' and r['pale'], f'3 {mode}：淡いスタンプで「送信待ち」')
            ok('押した時刻' in r['mx'] and '端末に保存' in r['mx'] and r['note'] and '数には入れません' in r['note'], f'3 {mode}：押した時刻・端末に保存・確定まで数に入れない')
            ok(not r['share'] and not r['goal'] and r['main'] == '閉じる', f'3 {mode}：閉じるだけ（共有・小目標は出さない）')
            if mode == 'busy': ok(r['still'], '3 開いたあとで保留になったら、動かさずに描き直す')
            allerrs += errs; await b.close()
        # 5 375×667
        b, pg, errs = await open_demo(p, 375, 667)
        await stamp(pg, 'IZO')
        r = await pg.evaluate("""(() => { const d = $('dStamp'), r = d.getBoundingClientRect(), sc = d.querySelector('.sc'); sc.scrollTop = 9999;
          const m = d.querySelector('.scpill.main').getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, mainBottom: m.bottom, vh: innerHeight, sw: document.documentElement.scrollWidth }; })()""")
        print(' 5:', r)
        ok(r['top'] >= 0 and r['bottom'] <= r['vh'] and r['left'] >= 0 and r['right'] <= 375 and r['sw'] <= 375, '5 375×667 でカードが画面に収まる・横にはみ出さない')
        ok(r['mainBottom'] <= r['vh'], '5 下までなでると大きいボタンに届く')
        allerrs += errs; await b.close()
    print('errors', allerrs + fails)
asyncio.run(main())
