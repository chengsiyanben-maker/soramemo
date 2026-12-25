import os, sys, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'); os.makedirs(WORK, exist_ok=True)
# 書体の割り当て（12/26 本人「それぞれのフォントを割り当てたい」→ 中身ごとに変える案）
#   1 空港コード・行き先・搭乗口＝標識の書体（Sign）、便名・時刻・飛行の数字＝操縦席の書体（Fly）、集計の数字とボタン＝標準
#   2 書体のファイルは外から読まず、電波がなくても出るよう最初に保存する一覧（sw.js）に入っている
#   3 390・375・320 の幅で、フライトの一覧の区間の名前と案内板の時刻が重ならない・横にはみ出さない
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:500]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
CFG = 'window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };'
INIT = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.install.later','1'); localStorage.setItem('soramemo.zk.notice','new');"
SETUP = """() => { const id = i => IATA[i].id, T = s => Date.parse('2026-12-' + s + ':00+09:00');
  S = blank(); S.flights = [{id:'f3',from:id('CTS'),to:id('HND'),dep:T('20T12:00'),arr:T('20T13:35'),km:820,airline:'JL',no:'JL513',fare:null,seat:null,price:null}];
  S.checkins = [{a:id('HND'),t:T('20T13:40'),acc:20,term:null}]; goTab('log'); render(); }"""
ROW = """w => { const d = document.createElement('div'); d.id = 't300'; d.style.cssText = 'position:fixed;left:30px;top:0;width:' + (w - 60) + 'px'; (document.querySelector('#v-ops') || document.body).appendChild(d);
  d.innerHTML = '<div class="bdtt"><ul class="ttl"><li class="tt"><span class="c-t"><b class="num sch">20:08</b></span><span class="c-c"><b class="num chg">20:28</b></span><span class="c-no"><small class="cc" data-cc="JL">JL</small><b class="num">519</b></span><span class="c-dst"><b>那覇</b></span><span class="c-eq">A359</span><span class="c-g"><b class="num">15</b></span><span class="c-st" style="overflow:hidden">搭乗中</span></li></ul></div>';
  const q = s => d.querySelector(s).getBoundingClientRect(), f = s => getComputedStyle(d.querySelector(s)).fontFamily.split(',')[0].replace(/"/g, '');
  const r = { gap1:q('.chg').left - q('.sch').right, gap2:q('.cc').left - q('.chg').right, st:d.querySelector('.c-st').scrollWidth - d.querySelector('.c-st').clientWidth, f:['.sch','.c-no b','.c-dst b','.c-g b'].map(f) }; d.remove(); return r; }"""
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); errs = []; got = set()
        c = await b.new_context(viewport={'width':390, 'height':844}, timezone_id='Asia/Tokyo', locale='ja-JP'); await c.add_init_script(INIT)
        await c.route('**/*', lambda r: r.abort())
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        async def serve(r):
            n = r.request.url.split('?')[0].split('app.test/', 1)[1] or 'index.html'
            if n == 'config.js': return await r.fulfill(body=CFG, content_type='application/javascript')
            f = os.path.join(WEB, n)
            if n.startswith('fonts/'): got.add(n)
            if n == 'index.html': await r.fulfill(path=f, content_type='text/html; charset=utf-8')
            elif n.startswith('fonts/') and os.path.exists(f): await r.fulfill(path=f, content_type='font/woff2')
            else: await r.abort()
        await c.route('https://app.test/**', serve)
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:300]))
        await pg.goto('https://app.test/index.html'); await pg.wait_for_function('typeof goTab === "function" && typeof S !== "undefined"'); await pg.wait_for_timeout(500)
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())"); await pg.evaluate(SETUP); await pg.wait_for_selector('#flights .fbrow')
        first = lambda s: pg.evaluate("s => { const e = document.querySelector(s); return e && getComputedStyle(e).fontFamily.split(',')[0].replace(/\"/g, ''); }", s)
        for s in ('#flights .fbrow .sub', '#flights .fbrow .sub b', '#flights .fbrow .d b', '#flights .fbrow .dur b'): check('1 便名・時刻・飛んだ時間は操縦席の書体 ' + s, await first(s) == 'Fly', await first(s))
        await pg.click('#flights [data-fbv]'); await pg.wait_for_selector('#dFbView .codes b')
        check('1 空港コードは標識・時刻は操縦席', await first('#dFbView .codes b') == 'Sign' and await first('#dFbView .times b') == 'Fly')
        await pg.evaluate("$('dFbView').close(); goTab('stats')"); await pg.wait_for_timeout(500)
        check('1 成績の数字とふつうの文は標準', await first('#v-stats .pp-grid b') == '-apple-system' and await first('body') == '-apple-system', [await first('#v-stats .pp-grid b'), await first('body')])
        await pg.evaluate("document.fonts.ready"); ok = await pg.evaluate("Promise.all(['700 20px Sign','700 20px Fly','400 14px Fly'].map(f => document.fonts.load(f, 'JL513 HND'))).then(a => a.every(x => x.length === 1 && x[0].status === 'loaded'))")
        check('2 3つの書体が読める', ok); names = sorted(n for n in os.listdir(os.path.join(WEB, 'fonts')) if n.startswith(('sign', 'fly'))); sw = open(os.path.join(WEB, 'sw.js'), encoding='utf-8').read()
        check('2 電波がないとき用の一覧に入っている', len(names) == 3 and all('./fonts/' + n in sw for n in names), names)
        for w in (390, 375, 320):
            await pg.set_viewport_size({'width':w, 'height':844}); await pg.evaluate("goTab('log')"); await pg.wait_for_timeout(300)
            r = await pg.evaluate("[document.documentElement.scrollWidth, innerWidth]"); check(f'3 {w}：フライトは横にはみ出さない', r[0] <= r[1], r)
            if w >= 375: r = await pg.evaluate("[...document.querySelectorAll('#flights .fbrow .rt')].map(e => [e.scrollWidth, e.clientWidth])"); check(f'3 {w}：区間の名前が切れない', r and all(x[0] <= x[1] for x in r), r)
            await pg.evaluate("goTab('ops')"); r = await pg.evaluate(ROW, w); check(f'3 {w}：案内板の定刻・変更・便名が重ならず、状況も切れない', r['gap1'] >= 1 and r['gap2'] >= 1 and r['st'] <= 0, r)
            check(f'1 {w}：案内板の書体', r['f'] == ['Fly', 'Fly', 'Sign', 'Sign'], r['f'])
        await b.close(); check('JS のエラーがない', not errs, errs[:3])
    print('失敗', fails)
asyncio.run(main()); sys.exit(1 if fails else 0)
