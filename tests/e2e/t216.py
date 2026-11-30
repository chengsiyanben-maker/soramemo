# 印の共有画像（11/30 checkin/share-card-b・画面案 design/stamp-card の B6）
#   1 はじめての印から「画像で共有」：画面「画像で保存・共有」（戻る・灰色の台・画像を保存・入るもの／入れないもの）
#     画像は 4:5（1080×1350）・灰色の地に白いカード・濃い札「はじめての印」。数字は scShareStats（訪問 1回目・集めた空港 n/86・小目標）
#   2 2回目：札「チェックイン」（薄い灰）・訪問 2回目・前回から「同じ日」
#   3 印でない画像（地図）では入るもの／入れないものを出さない
#   4 共有できない端末は「画像を保存」だけ（大きいボタン）・共有できる端末は2つ。保存は blob の画像で名前つき
#   5 375×667 で横にはみ出さず、戻るで閉じる。階級のある印でも羽根が名前にかからない（下へ送る）
#   写真：docs/pm/shots-share-card-b/（390×844・375×667 の昼と夜・画像そのもの）
import os, sys, asyncio, base64
HERE = os.path.dirname(os.path.abspath(__file__)); WEB = os.path.abspath(os.path.join(HERE, '..', '..', 'web'))
SHOTS = os.path.abspath(os.path.join(HERE, '..', '..', 'docs', 'pm', 'shots-share-card-b')); os.makedirs(SHOTS, exist_ok=True)
from playwright.async_api import async_playwright
INIT = "localStorage.setItem('soramemo.onboarded','1');"
SHARE = "navigator.canShare = () => true; navigator.share = async () => {};"
fails = []
def ok(cond, msg):
    print(('ok   ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)
async def open_demo(p, w, h, share=False):
    b = await p.chromium.launch(); c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=2, timezone_id='Asia/Tokyo')
    await c.add_init_script(INIT + (SHARE if share else '')); pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + os.path.join(WEB, 'index.html')); await pg.wait_for_function('typeof render === "function"'); await pg.wait_for_timeout(600)
    await pg.evaluate('openMyPage("adv")'); await pg.click('#toggleDemo'); await pg.wait_for_timeout(300)
    return b, pg, errs
async def stamp(pg, iata):
    v = await pg.evaluate(f"'a:'+A.find(a=>a.iata=='{iata}').id")
    await pg.select_option('#demoAirport', v); await pg.press('#checkin', 'Enter'); await pg.wait_for_timeout(1700)
async def open_share(pg):
    await pg.click('#dStamp [data-share-a]'); await pg.wait_for_selector('#dShare[open]', timeout=8000); await pg.wait_for_timeout(500)
PIX = """(async () => { const img = new Image(); img.src = $('shareImg').src; await img.decode();
  const cv = document.createElement('canvas'); cv.width = img.naturalWidth; cv.height = img.naturalHeight; const x = cv.getContext('2d'); x.drawImage(img, 0, 0);
  const px = (a, b) => { const d = x.getImageData(a, b, 1, 1).data; return '#' + [d[0], d[1], d[2]].map(v => v.toString(16).padStart(2, '0')).join('').toUpperCase(); };
  return { w: img.naturalWidth, h: img.naturalHeight, bg: px(12, 12), card: px(540, 150), tag: px(140, 219), band: px(150, 1050) }; })()"""
def save_img(src, name):
    open(os.path.join(SHOTS, name), 'wb').write(base64.b64decode(src.split(',')[1]))
async def main():
    allerrs = []
    async with async_playwright() as p:
        # 1・4（共有できない端末）
        b, pg, errs = await open_demo(p, 390, 844)
        n0 = await pg.evaluate('visited().size')
        await stamp(pg, 'IZO')
        st = await pg.evaluate("(() => { const a = A.find(a => a.iata == 'IZO'), t = SC.t; return scShareStats(a, t, null); })()")
        print(' 1 数:', st)
        ok(st['isFirst'] and st['tv'] == 1 and st['got'] == n0 + 1 and st['all'] == 86 and st['k'] == '集めた空港', f"1 はじめて・訪問 1回目・集めた空港 {n0 + 1}/86")
        ok(st['goal'] and st['goal']['rg'] == '中国' and st['goal']['n'] == 9, '1 小目標（中国 n/9）')
        await open_share(pg)
        r = await pg.evaluate("""(() => { const d = $('dShare'), q = s => d.querySelector(s);
          return { sh6: d.classList.contains('sh6'), title: q('#shareTitle').textContent, back: q('#shareClose').textContent.trim(), info: !q('#shareInfo').hidden && q('#shareInfo').innerText,
            save: q('#shareSave').download, href: q('#shareSave').href.slice(0, 5), saveMain: q('#shareSave').classList.contains('main'), go: q('#shareGo').hidden, stampOpen: $('dStamp').open }; })()""")
        print(' 1 画面:', r)
        ok(r['sh6'] and r['title'] == '画像で保存・共有' and r['back'] == '戻る', '1 画面「画像で保存・共有」と戻る')
        ok(r['info'] and '入れないもの' in r['info'] and '便名' in r['info'] and '表示名' in r['info'], '1 入るもの／入れないものを書く')
        ok(r['save'] == 'soramemo-IZO.png' and r['href'] == 'blob:', '4 画像を保存は blob の画像で名前つき')
        ok(r['go'] and r['saveMain'], '4 共有できない端末は「画像を保存」だけ（大きいボタン）')
        ok(not r['stampOpen'], '1 印のカードは閉じる')
        px = await pg.evaluate(PIX); print(' 1 画像:', px)
        ok(px['w'] == 1080 and px['h'] == 1350, '1 画像は 4:5（1080×1350）')
        ok(px['bg'] == '#ECEEF2' and px['card'] == '#FFFFFF', '1 灰色の地に白いカード')
        ok(px['tag'] == '#1F2937', '1 札「はじめての印」は濃い色')
        ok(px['band'] == '#F3F4F6', '1 小目標の帯')
        save_img(await pg.get_attribute('#shareImg', 'src'), 'img-first.png')
        # 2 2回目（同じ日）
        await pg.click('#shareClose'); ok(not await pg.evaluate("$('dShare').open"), '5 戻るで閉じる')
        await stamp(pg, 'ITM'); await pg.click('#dStamp .scx'); await stamp(pg, 'IZO')
        st = await pg.evaluate("(() => { const a = A.find(a => a.iata == 'IZO'); return scShareStats(a, SC.t, null); })()")
        ok(not st['isFirst'] and st['tv'] == 2 and st['days'] == 0, f"2 チェックイン・訪問 2回目・同じ日（{st}）")
        await open_share(pg); px = await pg.evaluate(PIX)
        ok(px['tag'] == '#F1F2F4', f"2 札「チェックイン」は薄い灰（{px['tag']}）")
        save_img(await pg.get_attribute('#shareImg', 'src'), 'img-repeat.png')
        # 3 地図の画像では書かない
        await pg.click('#shareClose')
        await pg.evaluate("(async () => openShare(await mapCard(), 'soramemo-map.png'))()"); await pg.wait_for_timeout(500)
        ok(await pg.evaluate("$('dShare').open && $('shareInfo').hidden"), '3 地図の画像では入るもの／入れないものを出さない')
        await pg.click('#shareClose')
        # 5 階級のある印（記録を足して機長に）：羽根の下端が名前より上
        r = await pg.evaluate("""(async () => { const a = A.find(a => a.iata == 'IZO'), t0 = SC.t;
          for(let i = 1; i <= RANK_AT[4]; i++) S.checkins.unshift({ a: a.id, t: t0 - i * 864e5 * 3 });
          const st = scShareStats(a, t0, null); const cv = await stampCard(a, t0, null);
          const R = 118, cy = 400, end = cy + R * (70 + (barsOf(st.tier) - 1) * 9 + 5 + (st.tier === 5 ? 22 : 0)) / 54;
          openShare(cv, 'soramemo-IZO.png', 'image/png', { stamp: true });
          return { tier: st.tier, tv: st.tv, end, nameTop: 704 + Math.max(0, end + 84 - 704) - 56 }; })()""")
        print(' 5 階級:', r); await pg.wait_for_timeout(500)
        ok(r['tier'] >= 4 and r['end'] < r['nameTop'], '5 階級の羽根と帯は名前にかからない')
        save_img(await pg.get_attribute('#shareImg', 'src'), 'img-tier.png')
        allerrs += errs; await b.close()
        # 写真（共有できる端末：ボタン2つ）
        for w, h in ((390, 844), (375, 667)):
            for night in (False, True):
                b, pg, errs = await open_demo(p, w, h, share=True)
                if night: await pg.evaluate("document.documentElement.dataset.night = 'on'")
                await stamp(pg, 'HND'); await open_share(pg)
                if w == 390 and not night:
                    r = await pg.evaluate("({ go: !$('shareGo').hidden, one: $('shareGo').parentElement.classList.contains('one'), main: $('shareGo').classList.contains('main') })")
                    ok(r['go'] and not r['one'] and r['main'], '4 共有できる端末は「画像を保存」と「共有…」の2つ')
                ov = await pg.evaluate("document.querySelector('#dShare').scrollWidth <= document.querySelector('#dShare').clientWidth + 1")
                ok(ov, f'5 {w}×{h} で横にはみ出さない')
                await pg.screenshot(path=os.path.join(SHOTS, f"share-{w}{'-n' if night else ''}.png"))
                allerrs += errs; await b.close()
    ok(not allerrs, f'画面のエラーなし {allerrs[:3]}')
    print(('NG ' + str(len(fails)) + ' 件') if fails else '全部成功')
    sys.exit(1 if fails else 0)
asyncio.run(main())
