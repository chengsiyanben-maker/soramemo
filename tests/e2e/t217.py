import os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 機体の1週間（#290 案A・11/30 本人 OK・checkin/reg-history）
#   1 機体の1日の上に「今日｜1週間」。今日の側に1週間の小さな帯（日ごとの便の数）。押すと1週間
#   2 1週間：期間・まとめ（便の数・飛んだ時間・15分以上の遅れ・推定の便）・紺の地図（空港を結んだ線・今日・推定は点線）・よく飛んだ区間
#   3 日ごとのカード：今日と前の2日は開き、ほかはたたむ。飛ばなかった日は「飛んだ記録なし」。行は odpt＝定刻と実際・遅れ、nomatch＝ごろ・推定、欠航
#   4 地図を大きく → 日のピルでその日だけ明るく。「今日」に戻ると機体の1日の地図
#   5 ODPT にない会社の機体：すべて推定・定刻と遅れなし・「いつもより」
#   6 入口：いまの空港の「機体」（タブの中）・openRegWeek（撮る人の機体のくわしく用）・図鑑の文
#   7 390・375 で横にはみ出さない。昼と夜の写真
#   偽のサーバー（fake_sb.js）を使う。本物の Supabase には接続しない
import asyncio, json, collections
from datetime import datetime, timedelta, timezone
from playwright.async_api import async_playwright
JST = timezone(timedelta(hours=9)); _d = datetime.now(timezone.utc)
base = datetime(_d.year, _d.month, _d.day, tzinfo=JST)
def at(day, h, m): return (base + timedelta(days=-day, hours=h, minutes=m)).astimezone(timezone.utc).isoformat()
dkey = lambda day: (base - timedelta(days=day)).strftime('%Y-%m-%d')
NOW = (base + timedelta(hours=14, minutes=50)).astimezone(timezone.utc)
def L(day, fl, dep, arr, std, atd, sta, ata, kind='odpt', **k):
    d = {'day': dkey(day), 'kind': kind, 'flight': fl, 'callsign': 'JAL' + fl[2:], 'dep': dep, 'arr': arr,
         'std': at(day, *std) if std else None, 'sta': at(day, *sta) if sta else None, 'atd': at(day, *atd) if atd else None, 'ata': at(day, *ata) if ata else None,
         'atd_src': 'odpt' if kind == 'odpt' else 'adsb', 'ata_src': 'odpt' if kind == 'odpt' else 'adsb', 'dep_delay': None, 'arr_delay': None,
         'cancelled': False, 'diverted_to': None, 'type': 'A359', 'est': kind != 'odpt', 'usual_arr': None, 'usual_n': None, 'usual_late': None}
    if kind == 'odpt' and std and atd: d['dep_delay'] = (atd[0] * 60 + atd[1]) - (std[0] * 60 + std[1])
    if kind == 'odpt' and sta and ata: d['arr_delay'] = (ata[0] * 60 + ata[1]) - (sta[0] * 60 + sta[1])
    d.update(k); return d
LEGS = [
    L(0, 'JL301', 'HND', 'FUK', (6, 30), (6, 33), (8, 25), (8, 28)), L(0, 'JL306', 'FUK', 'HND', (9, 5), (9, 12), (10, 40), (10, 47)),
    L(0, 'JL905', 'HND', 'OKA', (12, 0), (12, 16), (14, 40), None),
    L(1, 'JL501', 'HND', 'CTS', (6, 45), (6, 47), (8, 20), (8, 22)), L(1, 'JL506', 'CTS', 'HND', (9, 15), (9, 15), (10, 55), (10, 55)),
    L(1, 'JL323', 'HND', 'FUK', (15, 0), (15, 18), (16, 55), (17, 13)), L(1, 'JL340', 'FUK', 'HND', None, (21, 52), None, (23, 27), kind='nomatch'),
    L(2, 'JL505', 'HND', 'CTS', (9, 20), (9, 26), (10, 55), (11, 1)), L(2, 'JL510', 'CTS', 'HND', (12, 10), None, (13, 50), None, cancelled=True),
    L(4, 'JL103', 'HND', 'ITM', (7, 0), (7, 2), (8, 5), (8, 6)), L(4, 'JL104', 'ITM', 'HND', (9, 0), (9, 3), (10, 5), (10, 9)),
    L(5, 'JL901', 'HND', 'OKA', (6, 20), (6, 22), (9, 0), (9, 2)), L(6, 'JL902', 'OKA', 'HND', (10, 0), (10, 4), (12, 20), (12, 22))]
WEEK = {'reg': 'JA01XJ', 'from': dkey(6), 'to': dkey(0), 'odpt': True,
        'summary': {'legs': 12, 'air_min': 1234, 'late15': 1, 'est': 1}, 'legs': LEGS}
EST = [L(0, 'BC3', 'HND', 'FUK', None, (7, 9), None, (8, 59), kind='no_odpt', usual_late=0, flight='BC3', callsign='SKY3'),
       L(0, 'BC8', 'FUK', 'HND', None, (10, 6), None, (11, 36), kind='no_odpt', usual_late=6, flight='BC8', callsign='SKY8'),
       L(2, 'BC101', 'UKB', 'HND', None, (7, 31), None, (8, 36), kind='no_odpt', usual_late=-4, flight='BC101', callsign='SKY101')]
WEEK_EST = {'reg': 'JA73NX', 'from': dkey(6), 'to': dkey(0), 'odpt': False, 'summary': {'legs': 3, 'air_min': 245, 'late15': 0, 'est': 3}, 'legs': EST}
HIST = [{'day': dkey(0), 'callsign': cs, 'dep': d, 'arr': a, 'first': at(0, *f), 'last': at(0, *l), 'type': 'A359'} for cs, d, a, f, l in [
    ('JAL301', 'HND', 'FUK', (6, 33), (8, 28)), ('JAL306', 'FUK', 'HND', (9, 12), (10, 47)), ('JAL905', 'HND', 'OKA', (12, 16), (14, 48))]]
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)) if detail != '' else ''))
    if not ok: fails.append(name)
async def page(b, width=390, height=844):
    c = await b.new_context(viewport={'width': width, 'height': height}, timezone_id='Asia/Tokyo')
    await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE, 'fake_sb.js'), content_type='application/javascript'))
    reqs = []
    async def h(r):
        u = r.request.url; path = u.split('fake.supabase.co')[1].split('?')[0]; name = path.rsplit('/', 1)[-1]
        body = None
        if name == 'reg_week':
            p = json.loads(r.request.post_data or '{}'); reqs.append(('reg_week', p.get('p_reg'), p.get('p_days')))
            body = WEEK_EST if p.get('p_reg') == 'JA73NX' else WEEK
        elif name == 'reg_history' and json.loads(r.request.post_data or '{}').get('p_reg') == 'JA73NX':
            reqs.append((name,)); body = []
        else:
            reqs.append((name,))
            body = {'reg_history': HIST, 'predict_rotation_v2': {'reg': 'JA01XJ', 'known': None, 'next': []}, 'predict_rotation': {'reg': 'JA01XJ', 'known': None, 'next': []},
                    'predict_rotation_reg': {'reg': 'JA01XJ', 'known': None, 'next': [], 'src': 'reg'}, 'special_now': [], 'airport-traffic': {'planes': [], 'at': NOW.isoformat()}}.get(name, {} if '/functions/' in u else [])
        await r.fulfill(status=200, body=json.dumps(body), content_type='application/json', headers={'Access-Control-Allow-Origin': '*'})
    await c.route('https://fake.supabase.co/rest/**', h); await c.route('https://fake.supabase.co/functions/**', h)
    await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.fulfill(status=404, body=''))
    await c.add_init_script("localStorage.setItem('soramemo.ops.hub','0'); localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.tpTaught','1'); localStorage.setItem('soramemo.zk.notice','1');"
                            "localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.opsAirport','HND'); localStorage.setItem('soramemo.ops.side','plane');")
    pg = await c.new_page(); await pg.clock.set_fixed_time(NOW); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.goto('file://' + os.path.join(WORK, 'index_server_test.html')); await pg.wait_for_load_state('load')
    await pg.wait_for_function('document.readyState === "complete" && typeof render === "function" && typeof sb !== "undefined" && !!sb'); await pg.wait_for_timeout(400)
    await pg.evaluate('__fake.login()'); await pg.wait_for_timeout(900)
    await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); OPS_PICKED = true")
    return c, pg, errs, reqs
async def vis(pg, sel): return await pg.evaluate("(sel => { const e = document.querySelector(sel); if(!e) return false; const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 })(%s)" % json.dumps(sel))
async def nowide(pg): return await pg.evaluate("(() => { const d = document.querySelector('dialog[open] .dlg') || document.documentElement; const W = innerWidth; return document.documentElement.scrollWidth <= W && [...document.querySelectorAll('#plWk *, .plday *')].filter(e => !e.closest('svg, .leaflet-container')).every(e => { const r = e.getBoundingClientRect(); return r.width === 0 || (r.left >= -1 && r.right <= W + 1); }); })()")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); allerr = []
        SH = os.path.join(WORK, 'shots-reg-history'); os.makedirs(SH, exist_ok=True)
        for W, H in ((390, 844), (375, 667)):
            tag = f'[{W}]'
            c, pg, errs, reqs = await page(b, W, H)
            await pg.evaluate("openPlane('JA01XJ')"); await pg.wait_for_timeout(1200)
            check(tag + ' シートで機体の1日が開く', await pg.evaluate("document.getElementById('dPlane').open"))
            check(tag + ' 「今日｜1週間」が出る・はじめは今日', await vis(pg, '#dPlaneBody .spctop .plseg.top') and await pg.get_attribute('[data-plseg="day"]', 'aria-pressed') == 'true')
            t = await pg.inner_text('#plWkStrip'); check(tag + ' 今日の側に1週間の小さな帯（12便・推定1便）', 'この機体の1週間' in t and '12' in t and '推定 1便' in t, t)
            bars = await pg.evaluate("[...document.querySelectorAll('#plWkStrip .bars i')].map(i => i.textContent + (i.className ? ':' + i.className : ''))")
            check(tag + ' 帯の日ごとの数（古い順・今日は色つき）', bars == ['1', '1', '2', '0:z', '1', '4', '3:t'], bars)
            check(tag + ' reg_week は p_days 7 で1回', [r for r in reqs if r[0] == 'reg_week'] == [('reg_week', 'JA01XJ', 7)], reqs)
            check(tag + ' 横にはみ出さない（今日）', await nowide(pg))
            if W == 390: await pg.screenshot(path=os.path.join(SH, f'day-{W}.png'))
            await pg.click('#plWkStrip .rwstrip'); await pg.wait_for_timeout(400)
            check(tag + ' 帯を押すと1週間', await vis(pg, '#plWk') and not await vis(pg, '.plday .rsec') and await pg.get_attribute('[data-plseg="week"]', 'aria-pressed') == 'true')
            t = await pg.inner_text('#plWk')
            check(tag + ' まとめ：便の数12・飛んだ時間20時間34分・遅れ1・推定1', all(x in t.replace('\n', '') for x in ['便の数12便', '飛んだ時間20時間34分', '15分以上の遅れ1便', '推定の便1便']), t[:200])
            check(tag + ' 期間と7日間', '7日間' in t and '〜' in t)
            nd = await pg.evaluate("document.querySelectorAll('#plWk .rwday').length"); check(tag + ' 日ごとのカードが7枚', nd == 7, nd)
            op = await pg.evaluate("[...document.querySelectorAll('#plWk .rwday')].map(s => { const u = s.querySelector('.rwls'); return u ? (u.hidden ? 'c' : 'o') : '-'; })")
            check(tag + ' 今日と前の2日は開き、ほかはたたむ・飛ばなかった日は「-」', op == ['o', 'o', 'o', '-', 'c', 'c', 'c'], op)
            check(tag + ' 飛ばなかった日は「飛んだ記録なし」', '飛んだ記録なし' in t)
            check(tag + ' 今日の札', await pg.evaluate("!!document.querySelector('#plWk .rwday .rwtday')"))
            check(tag + ' odpt の行：定刻と実際・遅れのピル（+3分・+18分は遅れ色）・定刻', '実際' in t and '+3分' in t and '定刻' in t and await pg.evaluate("[...document.querySelectorAll('#plWk .st.late')].some(e => e.textContent.includes('+18分'))"), '')
            check(tag + ' 飛行中の便（今日の最後）', await pg.evaluate("!!document.querySelector('#plWk .rwday .st.live')") and 'の見込み' in t)
            check(tag + ' nomatch の行：ごろ 離陸・推定', 'ごろ 離陸' in t and await pg.evaluate("!!document.querySelector('#plWk .rwr.e .st.est')"))
            check(tag + ' 欠航の行', '欠航' in t)
            check(tag + ' 区間のつながり（羽田→福岡→羽田→那覇）', '羽田→福岡→羽田→那覇' in t.replace('\n', ''), '')
            check(tag + ' 出典（ODPT と adsb.lol・ODbL）と保証しません', '公共交通オープンデータセンター' in t and 'adsb.lol' in t and 'ODbL' in t and '保証しません' in t)
            npath = await pg.evaluate("document.querySelectorAll('#plWk .wmap .lg').length"); check(tag + ' 地図の線は欠航を除く12本', npath == 12, npath)
            check(tag + ' 今日の線・推定は点線', await pg.evaluate("document.querySelectorAll('#plWk .wmap .lg.age0').length === 3 && document.querySelectorAll('#plWk .wmap .lg.est').length === 1"))
            mt = await pg.inner_text('#plWk .rwms'); check(tag + ' よく飛んだ区間（羽田–福岡 4回）', '羽田–福岡' in mt and '4' in mt, mt)
            check(tag + ' 横にはみ出さない（1週間）', await nowide(pg))
            await pg.screenshot(path=os.path.join(SH, f'week-{W}.png'))
            await pg.evaluate("document.querySelector('#dPlane .dlg').scrollTop = 0; document.getElementById('dPlane').scrollTop = 0")
            await pg.screenshot(path=os.path.join(SH, f'week-{W}-top.png'))
            # たたんだ日を開く
            await pg.evaluate("document.querySelectorAll('#plWk .rwday')[4].querySelector('[data-rwfold]').click()"); await pg.wait_for_timeout(200)
            check(tag + ' たたんだ日を押すと開く', await pg.evaluate("!document.querySelectorAll('#plWk .rwday')[4].querySelector('.rwls').hidden"))
            # 地図を大きく
            await pg.click('#plWk [data-rwbig]'); await pg.wait_for_timeout(300)
            check(tag + ' 地図を大きく：日のピル', await pg.evaluate("document.querySelectorAll('#plWk [data-rwsel]').length") == 7 and '実際に飛んだ経路ではありません' in await pg.inner_text('#plWk .rwmap'))
            await pg.click('#plWk [data-rwsel="1"]'); await pg.wait_for_timeout(200)
            check(tag + ' 日のピルでその日だけ明るく', await pg.get_attribute('#plWk .wmap', 'data-sel') == '1')
            check(tag + ' 横にはみ出さない（大きな地図）', await nowide(pg))
            if W == 390: await pg.locator('#plWk .rwmap').screenshot(path=os.path.join(SH, f'map-big-{W}.png'))
            await pg.click('#plWk [data-rwbig]'); await pg.wait_for_timeout(200)
            # 今日に戻る
            await pg.click('#dPlaneBody .plseg.top [data-plseg="day"]'); await pg.wait_for_timeout(700)
            check(tag + ' 今日に戻ると機体の1日（地図も描く）', await vis(pg, '.plday .rsec') and not await vis(pg, '#plWk') and await pg.evaluate("!!document.querySelector('#plMap.leaflet-container')"))
            # 夜
            await pg.evaluate("document.documentElement.dataset.palette = 'board'"); await pg.click('#dPlaneBody .plseg.top [data-plseg="week"]'); await pg.wait_for_timeout(300)
            await pg.evaluate("document.querySelector('#dPlane .dlg').scrollTop = 0; document.getElementById('dPlane').scrollTop = 0")
            await pg.screenshot(path=os.path.join(SH, f'week-{W}-n.png'))
            await pg.evaluate("document.documentElement.dataset.palette = ''; document.getElementById('dPlane').close()")
            # openRegWeek（撮る人の機体のくわしく用）：1週間で開く。2回目は読み直さない
            reqs.clear(); await pg.evaluate("openRegWeek('JA01XJ')"); await pg.wait_for_timeout(900)
            check(tag + ' openRegWeek は1週間で開く', await vis(pg, '#plWk .rwsum') and not await vis(pg, '.plday .rsec'))
            check(tag + ' 3分以内は reg_week を読み直さない', not any(r[0] == 'reg_week' for r in reqs), reqs)
            await pg.evaluate("document.getElementById('dPlane').close()")
            # data-rwopen の入口（撮る人の機体のくわしくに置く用）
            await pg.evaluate("(() => { const b = document.createElement('button'); b.dataset.rwopen = 'JA01XJ'; b.id = 'rwx'; b.textContent = 'x'; document.body.appendChild(b); })()")
            await pg.evaluate("document.getElementById('rwx').click()"); await pg.wait_for_timeout(700)
            check(tag + ' data-rwopen を押すと1週間で開く', await pg.evaluate("document.getElementById('dPlane').open") and await vis(pg, '#plWk .rwsum'))
            await pg.evaluate("document.getElementById('rwx').remove(); document.getElementById('dPlane').close()")
            # ODPT にない会社
            await pg.evaluate("openRegWeek('JA73NX')"); await pg.wait_for_timeout(900)
            t = await pg.inner_text('#plWk')
            check(tag + ' 推定だけの機体：すべて推定の説明・記録は2日分', 'この機体は、すべて推定です' in t and '記録は2日分' in t, t[:160])
            check(tag + ' 推定だけの機体：遅れのまとめと定刻は出さない', '15分以上の遅れ' not in t and '実際' not in t)
            t2 = t.replace('\n', ''); check(tag + ' いつもの時刻・いつもより +6分・−4分', 'いつもの時刻' in t2 and 'いつもより+6分' in t2 and 'いつもより−4分' in t2, t2[-400:])
            check(tag + ' 推定だけの機体：飛ばなかった日は「見えた記録なし」', '見えた記録なし' in t)
            check(tag + ' 推定だけの機体の地図は全部点線', await pg.evaluate("[...document.querySelectorAll('#plWk .wmap .lg')].every(e => e.classList.contains('est'))"))
            check(tag + ' 横にはみ出さない（推定だけ）', await nowide(pg))
            await pg.evaluate("document.querySelector('#dPlane .dlg').scrollTop = 0; document.getElementById('dPlane').scrollTop = 0")
            await pg.screenshot(path=os.path.join(SH, f'est-{W}.png'))
            await pg.evaluate("document.getElementById('dPlane').close()")
            # いまの空港の「機体」：タブの中の機体の1日
            await pg.evaluate("goTab('ops')"); await pg.wait_for_timeout(700)
            await pg.evaluate("opsPlOpen('JA01XJ')"); await pg.wait_for_timeout(900)
            check(tag + ' いまの空港の「機体」にも「今日｜1週間」', await vis(pg, '#opsPlDay .plseg.tab') and await vis(pg, '#opsPlDay #plWkStrip .rwstrip'))
            await pg.click('#opsPlDay .plseg.tab [data-plseg="week"]'); await pg.wait_for_timeout(300)
            check(tag + ' タブの中でも1週間', await vis(pg, '#opsPlDay #plWk .rwsum') and not await vis(pg, '#opsPlDay .plday'))
            check(tag + ' 横にはみ出さない（タブの中）', await nowide(pg))
            if W == 390: await pg.screenshot(path=os.path.join(SH, f'ops-week-{W}.png'))
            allerr += errs; await c.close()
        await b.close()
        src = open(os.path.join(HERE, '..', '..', 'src', 'index.html'), encoding='utf-8').read()
        check('図鑑の文に「1日と1週間」', 'その機体の1日と1週間を見られます' in src)
        print('fails', fails)
        print('errors', allerr if not fails else fails + allerr)
asyncio.run(main())
