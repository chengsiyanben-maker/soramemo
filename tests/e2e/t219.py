import os, sys, json, shutil, asyncio, threading, functools, http.server
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
# 機種の3D を図鑑で回して見る（12/1 本人 OK・画面案 design/plane-3d-viewer #311 の案A 展示台＋「同じ縮尺で比べる」・checkin/plane-3d-viewer）
#   1 入口：機体図鑑（特別塗装機）の頭の1枚 → 機種の一覧（日本の会社 18・海外の会社 5・全長・「乗った」の札・「乗った機種」の絞り込み）
#   2 展示台：開いた機種の hi の glb だけを読む・寸法3つ・会社の色は運航例の会社だけ＋色なし（押すと尾翼の色が変わる）・指で回す・向きを戻す・乗った回数と最後の便
#   3 くわしい寸法：表の値（null の行は出さない・ドアは乗降の数）＋同じ縮尺で比べる（相手は lo の glb・長さと翼の幅の倍）・ほかの機種を選ぶ
#   4 機体の1日の上のカードの1行（23機種のときだけ・大きさ）→ 展示台に直接・その機体の会社の色で開く・戻ると閉じる
#   5 読めないときは「もう一度」・390／375 で横にはみ出さない・夜（案内板の配色）はピルの色の点を灰の輪に
#   6 写真（390・375×667 の昼と夜）docs/pm/shots-plane-3d-viewer/
#   偽のサーバーを使う。本物の Supabase には接続しない
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, '..', '..')); WEB = os.path.join(ROOT, 'web')
BASE = os.environ.get('SORAMEMO_TEST_WORK', '/tmp/soramemo-e2e'); WORK = os.path.join(BASE, 'plane-3d-viewer')
THREE = os.path.join(BASE, 'three-0.160.0.module.min.js'); SHOTS = os.path.join(ROOT, 'docs', 'pm', 'shots-plane-3d-viewer')
sys.path.insert(0, HERE); from three_local import ensure_three; ensure_three(THREE)
MESHOPT = os.path.join(BASE, 'meshopt_decoder-0.160.0.module.js')
def ensure_meshopt():
    if os.path.exists(MESHOPT) and os.path.getsize(MESHOPT) > 10000: return True
    import urllib.request
    try:
        with urllib.request.urlopen('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', timeout=30) as r: d = r.read()
        open(MESHOPT + '.part', 'wb').write(d); os.replace(MESHOPT + '.part', MESHOPT); return True
    except Exception as e: print('meshopt の部品を取れない:', e); return False
ensure_meshopt()
SPEC = json.load(open(os.path.join(WEB, '3d', 'planes', 'planes.json'), encoding='utf-8'))['機種']
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
def serve():
    shutil.rmtree(WORK, ignore_errors=True); shutil.copytree(WEB, WORK)
    open(os.path.join(WORK, 'config.js'), 'w').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK))
    threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv.server_address[1]
JST = timezone(timedelta(hours=9)); now = datetime.now(timezone.utc)
day0 = datetime(now.astimezone(JST).year, now.astimezone(JST).month, now.astimezone(JST).day, tzinfo=JST)
at = lambda h, m: (day0 + timedelta(hours=h, minutes=m)).astimezone(timezone.utc).isoformat()
HIST = {'JA873A': [{'day': day0.strftime('%Y-%m-%d'), 'callsign': 'ANA241', 'dep': 'HND', 'arr': 'FUK', 'first': at(6, 30), 'last': at(8, 20), 'type': 'B789'}],
        'JA01XJ': [{'day': day0.strftime('%Y-%m-%d'), 'callsign': 'JAL301', 'dep': 'HND', 'arr': 'FUK', 'first': at(6, 30), 'last': at(8, 20), 'type': 'A359'}],
        'JA8999': [{'day': day0.strftime('%Y-%m-%d'), 'callsign': 'XXX1', 'dep': 'HND', 'arr': 'FUK', 'first': at(6, 30), 'last': at(8, 20), 'type': 'A343'}]}
NEW = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.swipe','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.ops.hub','0');"
# 乗った便（フライトの記録）：787-9 に3回（最後は NH241 羽田→福岡 JA873A）・737-800 に1回・機種の分からない便1回
SEED = r"""(() => {
  const H = IATA.HND.id, F = IATA.FUK.id, C = IATA.CTS.id, d = n => Date.now() - n * 86400e3;
  const fl = [{ no:'NH241', from:H, to:F, dep:d(3) }, { no:'NH245', from:H, to:F, dep:d(20) }, { no:'NH60', from:C, to:H, dep:d(30) }, { no:'JL501', from:H, to:C, dep:d(10) }, { no:'JL999', from:H, to:C, dep:d(12) }]
    .map((f, i) => ({ id:'t219-' + i, km:900, ...f }));
  S.flights.push(...fl);
  const x = { NH241:{ reg:'JA873A', type:'B789' }, NH245:{ reg:'JA830A', type:'B789' }, NH60:{ reg:'JA871A', aircraft:'B789' }, JL501:{ reg:'JA301J', type:'B738' }, JL999:{ reg:null } };
  for(const f of fl){ const k = factKey(f); if(k) FACTS.set(k, x[f.no]); }
  FACTS_KEY = 'seeded';
  return fl.map(factKey).filter(Boolean).length;
})()"""
async def waitf(pg, expr, timeout=40000):
    t = 0
    while t < timeout:
        try:
            if await pg.evaluate(expr): return True
        except Exception: pass
        await pg.wait_for_timeout(200); t += 200
    raise TimeoutError(expr)
async def page(b, port, w=390, h=844, failglb=False):
    c = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=1, timezone_id='Asia/Tokyo', bypass_csp=True)
    await c.add_init_script(NEW)
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/build/**', lambda r: r.fulfill(path=THREE, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    await c.route('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js', lambda r: r.fulfill(path=MESHOPT, content_type='application/javascript', headers={'Access-Control-Allow-Origin': '*'}))
    await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.fulfill(status=404, body=''))
    async def h_(r):
        u = r.request.url; name = u.split('?')[0].rsplit('/', 1)[-1]; p = {}
        try: p = json.loads(r.request.post_data or '{}')
        except Exception: pass
        if name == 'reg_history': body = HIST.get(p.get('p_reg'), [])
        elif name == 'reg_week': body = {'reg': p.get('p_reg'), 'from': None, 'to': None, 'odpt': True, 'summary': {'legs': 0, 'air_min': 0, 'late15': 0, 'est': 0}, 'legs': []}
        elif name.startswith('predict_rotation'): body = {'reg': p.get('p_reg'), 'known': None, 'next': []}
        elif '/functions/' in u: body = {}
        else: body = []
        await r.fulfill(status=200, body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/**', h_)
    if failglb: await c.route('**/3d/planes/hi/*.glb', lambda r: r.fulfill(status=404, body='no'))
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e))); reqs = []
    pg.on('request', lambda r: reqs.append('/'.join(r.url.split('/')[-2:])) if '/3d/planes/' in r.url else None); pg.reqs = reqs
    await pg.goto(f'http://127.0.0.1:{port}/index.html')
    await waitf(pg, 'document.readyState === "complete" && typeof render === "function"'); await pg.wait_for_timeout(500)
    await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    return c, pg, errs
async def nowide(pg):
    return await pg.evaluate("(() => { const W = innerWidth; const d = document.querySelector('#dP3[open]'); if(!d) return 'closed'; const bad = [...d.querySelectorAll('.dlg *')].filter(e => { if(e.closest('.p3stage')) return false; const r = e.getBoundingClientRect(); return r.width > 0 && (r.left < -1 || r.right > W + 1); }).map(e => e.className || e.tagName); return d.scrollWidth <= W + 1 && !bad.length ? true : bad.slice(0, 5); })()")
async def accHex(pg):
    # 塗装の絵を当てているとき（P3_LOGO など）は、絵の尾翼の所の色を読む。当てていないときは材質の色
    return await pg.evaluate("""(() => { if(!P3V || !P3V.model) return null; const U = P3V.model.userData, lv = P3V.air && U.lv && U.lv.lvT.value;
      if(!lv) return [...new Set(U.acc.map(m => '#' + m.color.getHexString()))];
      const c = lv.image, B = U.lv.lvB.value, x = Math.round((U.fin.mx - B.x) / (B.y - B.x) * c.width), y = Math.round((1 - (U.fin.y0 + U.fin.h * .9 - B.z) / B.w) * c.height / 2);
      const p = c.getContext('2d').getImageData(x, y, 1, 1).data; return ['#' + [p[0], p[1], p[2]].map(v => v.toString(16).padStart(2, '0')).join('')]; })()""")
async def shot(pg, name):
    os.makedirs(SHOTS, exist_ok=True); await pg.wait_for_timeout(250); await pg.screenshot(path=os.path.join(SHOTS, name + '.png'))
async def main():
    port = serve()
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist']); allerr = []
        for W, H in ((390, 844), (375, 667)):
            tag = f'[{W}]'; sfx = '' if W == 390 else '-667'
            c, pg, errs = await page(b, port, W, H)
            n = await pg.evaluate(SEED); check(tag + ' 乗った便を入れた', n == 5, n)
            # 1 入口：機体図鑑の頭
            await pg.evaluate("goTab('book')"); await pg.wait_for_timeout(400); await pg.evaluate("setBookSeg('liv'); renderVisible()"); await pg.wait_for_timeout(500)
            ent = pg.locator('#bookLiv .p3entry')
            check(tag + ' 図鑑の頭に「機種を3Dで見る」', await ent.count() == 1 and '23機種' in await ent.inner_text(), await ent.count())
            check(tag + ' 入口は見出しのすぐ下（集めた数の上）', await pg.evaluate("(() => { const e = document.querySelector('#bookLiv .p3entry'); return e.previousElementSibling.classList.contains('book-head') && e.nextElementSibling.classList.contains('lvhero'); })()"))
            check(tag + ' 図鑑を開いただけでは3D を読まない', not [r for r in pg.reqs if r.endswith('.glb')], pg.reqs)
            if W == 390: await shot(pg, 'e1-zukan' + sfx)
            await ent.click(); await waitf(pg, "!!document.querySelector('#dP3[open] .p3card[data-p3pick]')", 15000)
            nj = await pg.evaluate("document.querySelectorAll('#dP3 .p3grid')[0].querySelectorAll('.p3card').length"); no = await pg.evaluate("document.querySelectorAll('#dP3 .p3grid')[1].querySelectorAll('.p3card').length")
            check(tag + ' 一覧：日本の会社18・海外の会社5', nj == 18 and no == 5, (nj, no))
            t = await pg.inner_text('#dP3')
            check(tag + ' 一覧：見出しと全長（787-9 62.8 m）', '日本の航空会社の機種' in t and '海外の航空会社の機種' in t and '62.8' in t and '機種の3D' in t)
            rode = await pg.evaluate("[...document.querySelectorAll('#dP3 .p3card')].filter(c => c.querySelector('.rode')).map(c => c.dataset.p3pick)")
            check(tag + ' 「乗った」の札は 787-9 と 737-800 だけ', sorted(rode) == ['B738', 'B789'], rode)
            check(tag + ' 一覧の絵は webp・まだ glb は読まない', await pg.evaluate("[...document.querySelectorAll('#dP3 .p3card img')].every(i => /th\\/[A-Z0-9]+\\.webp$/.test(i.getAttribute('src')))") and not [r for r in pg.reqs if r.endswith('.glb')])
            check(tag + ' 横にはみ出さない（一覧）', await nowide(pg) is True, await nowide(pg))
            await shot(pg, 'k1-list' + sfx)
            await pg.click('#dP3 [data-p3tab="rode"]'); await pg.wait_for_timeout(200)
            check(tag + ' 「乗った機種」で2つに絞る', await pg.evaluate("document.querySelectorAll('#dP3 .p3card').length") == 2)
            await pg.click('#dP3 [data-p3tab="all"]'); await pg.wait_for_timeout(200)
            # 2 展示台
            await pg.click('#dP3 [data-p3pick="B789"]')
            await waitf(pg, "(() => { const l = document.getElementById('p3Load'); return !!l && l.hidden && !!P3V; })()", 40000); await pg.wait_for_timeout(400)
            glbs = [r for r in pg.reqs if r.endswith('.glb')]
            check(tag + ' 開いた機種の hi の glb だけを読む', glbs == ['hi/B789.glb'], glbs)
            t = await pg.inner_text('#dP3')
            check(tag + ' 名前・寸法3つ（62.8・60.1・17）', 'Boeing 787-9' in t and '62.8' in t and '60.1' in t and '17' in t and 'ボーイング（米国）・ターボファン×2' in t, t[:200])
            pills = await pg.evaluate("[...document.querySelectorAll('#dP3 [data-p3air-set]')].map(b => b.textContent.trim())")
            check(tag + ' 会社の色は運航例の会社だけ＋色なし（色なし・JAL・ANA）', pills == ['色なし', 'JAL', 'ANA'], pills)
            check(tag + ' はじめは色なし（尾翼は灰）', await pg.get_attribute('#dP3 [data-p3air-set=""]', 'aria-pressed') == 'true' and await accHex(pg) is not None and all(h != '#c8102e' for h in await accHex(pg)), await accHex(pg))
            px = await pg.evaluate("(() => { const c = document.getElementById('p3Cv'), g = P3V.r.getContext(), w = g.drawingBufferWidth, h = g.drawingBufferHeight, a = new Uint8Array(w * h * 4); g.readPixels(0, 0, w, h, g.RGBA, g.UNSIGNED_BYTE, a); let n = 0; for(let i = 3; i < a.length; i += 4) if(a[i] > 0) n++; return n / (w * h); })()")
            check(tag + ' 機体が描かれている（キャンバスの8%以上に色）', px > 0.08, round(px, 3))
            await pg.click('#dP3 [data-p3air-set="ANA"]'); await pg.wait_for_timeout(250)
            check(tag + ' ANA を押すと尾翼と線が ANA の色', await accHex(pg) == ['#13317d'] and await pg.get_attribute('#dP3 [data-p3air-set="ANA"]', 'aria-pressed') == 'true', await accHex(pg))
            t = await pg.inner_text('#dP3 .p3ride')
            check(tag + ' この機種に乗った3回・最後は NH241 羽田→福岡（JA873A）', '3' in t and '最後は' in t and 'NH241' in t and '羽田→福岡' in t and 'JA873A' in t, t)
            check(tag + ' 横にはみ出さない（展示台）', await nowide(pg) is True, await nowide(pg))
            await shot(pg, 'a1-stage' + sfx)
            await pg.evaluate("document.getElementById('dP3').scrollTop = 99999"); await shot(pg, 'a1-stage-bottom' + sfx); await pg.evaluate("document.getElementById('dP3').scrollTop = 0")
            az0 = await pg.evaluate('P3V.az'); box = await pg.locator('#p3Cv').bounding_box()
            await pg.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2); await pg.mouse.down(); await pg.mouse.move(box['x'] + box['width'] / 2 + 120, box['y'] + box['height'] / 2 + 20, steps=6); await pg.mouse.up()
            az1 = await pg.evaluate('P3V.az'); check(tag + ' 指で回す（向きが変わる）', abs(az1 - az0) > 0.5, (az0, az1))
            await pg.mouse.move(box['x'] + 60, box['y'] + 60); await pg.mouse.wheel(0, -300); await pg.wait_for_timeout(150)
            check(tag + ' ホイールで大きく', await pg.evaluate('P3V.zoom') > 1.05)
            await pg.click('#dP3 [data-p3reset]'); await pg.wait_for_timeout(150)
            check(tag + ' 向きを戻す', await pg.evaluate('Math.abs(P3V.az - P3V.az0) < 1e-9 && P3V.zoom === 1'))
            # 3 くわしい寸法と比べる
            await pg.click('#dP3 [data-p3spec]')
            await waitf(pg, "(() => { const l = document.getElementById('p3CmpLoad'); return !!l && l.hidden && !!P3C; })()", 40000); await pg.wait_for_timeout(300)
            t = await pg.inner_text('#dP3')
            check(tag + ' くわしい寸法：胴体の幅 5.77・前輪から主脚まで 25.85・後退角 33・翼の先・ドア片側4か所', all(x in t for x in ['胴体の幅', '5.77', '25.85', '33', 'レイクドウィングチップ', '片側', '4']) and '主脚の左右の間' not in t, t[:400])
            check(tag + ' 注は寸法の表のまま', '公称値の概数' in t)
            check(tag + ' 比べる相手は 737-800（lo の glb）', '737-800 と比べる（同じ縮尺）' in t and 'lo/B738.glb' in pg.reqs and 'hi/B738.glb' not in pg.reqs, [r for r in pg.reqs if r.endswith('.glb')])
            rl = await pg.evaluate("[...document.querySelectorAll('#dP3 .p3ratio b')].map(b => b.textContent)")
            el = f"{SPEC['B789']['全長 (m)'] / SPEC['B738']['全長 (m)']:.1f}倍"; es = f"{SPEC['B789']['全幅 (m)'] / SPEC['B738']['全幅 (m)']:.1f}倍"
            check(tag + ' 長さと翼の幅の倍', rl == [el, es], (rl, el, es))
            check(tag + ' 上から見た絵の印は ANA の色', await pg.evaluate("getComputedStyle(document.querySelector('#dP3 .p3leg i.me')).backgroundColor") == 'rgb(19, 49, 125)')
            check(tag + ' 横にはみ出さない（くわしい寸法）', await nowide(pg) is True, await nowide(pg))
            await shot(pg, 'a2-spec' + sfx)
            await pg.locator('#dP3 .p3cmp').scroll_into_view_if_needed(); await shot(pg, 'b3-compare' + sfx)
            await pg.click('#dP3 [data-p3cmp="A388"]'); await waitf(pg, "(() => { const l = document.getElementById('p3CmpLoad'); return !!l && l.hidden && !!P3C; })()", 40000)
            check(tag + ' A380 と比べる', 'A380 と比べる' in await pg.inner_text('#dP3') and 'lo/A388.glb' in pg.reqs)
            await pg.select_option('#dP3 [data-p3cmp-sel]', 'DH8D' if W == 390 else 'E170'); await waitf(pg, "(() => { const l = document.getElementById('p3CmpLoad'); return !!l && l.hidden && !!P3C; })()", 40000)
            tg = 'Dash 8-400' if W == 390 else 'Embraer 170'
            check(tag + ' ほかの機種を選ぶ（' + tg + '）', tg + ' と比べる' in await pg.inner_text('#dP3'))
            await pg.click('#dP3 [data-p3back]'); await pg.wait_for_timeout(300)
            check(tag + ' 戻ると展示台（色は ANA のまま）', await pg.evaluate("P3.page") == 'stage' and await pg.get_attribute('#dP3 [data-p3air-set="ANA"]', 'aria-pressed') == 'true')
            check(tag + ' 同じ機種は2回読まない', [r for r in pg.reqs if r.endswith('.glb')].count('hi/B789.glb') == 1)
            await pg.click('#dP3 [data-p3back]'); await pg.wait_for_timeout(300)
            check(tag + ' 一覧から開いたときは一覧に戻る', await pg.evaluate("P3.page") == 'list')
            # プロペラの機種：エンジンの代わりにプロペラの直径
            await pg.click('#dP3 [data-p3pick="DH8D"]'); await pg.click('#dP3 [data-p3spec]'); await pg.wait_for_timeout(300)
            t = await pg.inner_text('#dP3'); check(tag + ' プロペラの機種は「プロペラの直径」', 'プロペラの直径' in t and 'エンジンの直径' not in t)
            await pg.evaluate("$('dP3').close()"); await pg.wait_for_timeout(200)
            check(tag + ' 閉じると描き手を片づける', await pg.evaluate("P3V === null && P3C === null && P3 === null"))
            # 4 機体の1日の1行
            await pg.evaluate("openPlane('JA873A')"); await pg.wait_for_timeout(1200)
            row = pg.locator('#dPlane .p3row')
            lb = await row.get_attribute('aria-label') if await row.count() else ''
            check(tag + ' 機体の1日のカードの登録記号の右に「3Dで見る」（読み上げは「787-9 を3Dで見る（約0.4MB）」）', await row.count() == 1 and '3Dで見る' in await row.inner_text() and '0.4MB' in await row.inner_text() and lb == '787-9 を3Dで見る（約0.4MB）', lb)
            hb = await pg.evaluate("(() => { const c = document.querySelector('#dPlane .spcard'), r = document.querySelector('#dPlane .p3row').getBoundingClientRect(), k = c.getBoundingClientRect(); return [Math.round(k.height), r.right <= k.right + 1, r.height >= 44]; })()")
            check(tag + ' カードの高さは増やさない（90px 以下）・ピルはカードの中・44px 以上', hb[0] <= 90 and hb[1] and hb[2], hb)
            if W == 390: await shot(pg, 'e2-day' + sfx)
            else: await shot(pg, 'e2-day' + sfx)
            await row.click(); await waitf(pg, "(() => { const l = document.getElementById('p3Load'); return !!l && l.hidden && !!P3V; })()", 40000)
            check(tag + ' 押すと展示台に直接・ANA の機体なので ANA の色', await pg.evaluate("P3.page") == 'stage' and await pg.get_attribute('#dP3 [data-p3air-set="ANA"]', 'aria-pressed') == 'true' and await accHex(pg) == ['#13317d'])
            await pg.click('#dP3 [data-p3back]'); await pg.wait_for_timeout(200)
            check(tag + ' 機体の1日から開いたときは戻ると閉じる（機体の1日に戻る）', not await pg.evaluate("$('dP3').open") and await pg.evaluate("$('dPlane').open"))
            await pg.evaluate("$('dPlane').close(); openPlane('JA01XJ')"); await pg.wait_for_timeout(1000)
            t = await pg.get_attribute('#dPlane .p3row', 'aria-label'); check(tag + ' A350-900 の機体も入口（約0.5MB）', t == 'A350-900 を3Dで見る（約0.5MB）', t)
            await pg.evaluate("$('dPlane').close(); openPlane('JA8999')"); await pg.wait_for_timeout(1000)
            check(tag + ' 23機種にない機種（A343）は1行を出さない', await pg.locator('#dPlane .p3row').count() == 0)
            await pg.evaluate("$('dPlane').close()")
            # 運用タブの中の機体の1日（見出しの1行）にはピルを出さない
            await pg.evaluate("goTab('ops')"); await pg.wait_for_timeout(500); await pg.evaluate("opsPlOpen('JA873A')"); await pg.wait_for_timeout(1200)
            check(tag + ' 運用タブの中の機体の1日には出さない（見出しが1行なので高さが増える。報告で本人に聞く）', await pg.evaluate("[...document.querySelectorAll('#opsPlDay .p3row')].every(e => !e.getBoundingClientRect().width)"))
            await pg.evaluate("goTab('book')"); await pg.wait_for_timeout(300)
            # 5 夜（案内板の配色）
            await pg.evaluate("document.documentElement.dataset.palette = 'board'; document.documentElement.dataset.night = 'on'")
            await pg.evaluate("p3Open('B789', { air:'JAL', from:'list' })"); await waitf(pg, "(() => { const l = document.getElementById('p3Load'); return !!l && l.hidden && !!P3V; })()", 40000)
            dot = await pg.evaluate("getComputedStyle(document.querySelector('#dP3 [data-p3air-set=\"JAL\"] i')).backgroundColor")
            check(tag + ' 夜はピルの色の点を灰の輪に（機体は JAL の白い尾翼のまま）', dot in ('rgba(0, 0, 0, 0)', 'transparent') and await accHex(pg) == ['#ffffff'], (dot, await accHex(pg)))
            bg = await pg.evaluate("getComputedStyle(document.getElementById('dP3')).backgroundColor"); check(tag + ' 夜の地', bg == 'rgb(14, 16, 20)', bg)
            await shot(pg, 'a1-stage-n' + sfx)
            await pg.click('#dP3 [data-p3spec]'); await waitf(pg, "(() => { const l = document.getElementById('p3CmpLoad'); return !!l && l.hidden && !!P3C; })()", 40000)
            await pg.locator('#dP3 .p3cmp').scroll_into_view_if_needed(); await shot(pg, 'b3-compare-n' + sfx)
            await pg.click('#dP3 [data-p3back]'); await pg.click('#dP3 [data-p3back]'); await pg.wait_for_timeout(300); await shot(pg, 'k1-list-n' + sfx)
            check(tag + ' 横にはみ出さない（夜の一覧）', await nowide(pg) is True, await nowide(pg))
            await pg.evaluate("$('dP3').close(); goTab('book'); setBookSeg('liv'); renderVisible()"); await pg.wait_for_timeout(300)
            if W == 390: await shot(pg, 'e1-zukan-n' + sfx)
            allerr += errs; await c.close()
        # 読めないとき
        c, pg, errs = await page(b, port, 390, 844, failglb=True)
        await pg.evaluate("p3Open('B738')"); await waitf(pg, "!!document.querySelector('#p3Load.err')", 30000)
        t = await pg.inner_text('#p3Load'); check('glb が読めないときは「読み込めませんでした」と「もう一度」', '読み込めませんでした' in t and await pg.locator('#p3Load [data-p3retry]').count() == 1, t)
        check('読めなくても寸法は出る', '39.5' in await pg.inner_text('#dP3'))
        allerr += errs; await c.close()
        await b.close()
        check('ページのエラーなし', not allerr, allerr[:3])
    print('NG の数', len(fails), fails)
    print('errors', fails)
asyncio.run(main())
