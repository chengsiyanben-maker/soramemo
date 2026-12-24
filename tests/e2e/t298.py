import os, sys, asyncio
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web'))
# 版 1.0.1 を出す前の点検（12/25）：そらメモ＋に加入中の人が、電波のない所（機内など）で開いたとき。App Store とサーバーは作り物
#   1 つながって開いたあと、電波なしで開き直しても加入中のまま（鍵も申し込みの案内も出ない）  2 電波が弱くて先に端末の記録を出すときも同じ
#   3 plus_status だけ読めないときも同じ  4 期限が過ぎた控え・ほかの人の控えは使わない。ログアウトで消える  5 未加入の人は鍵のまま
#   6 復元：1件目が使えない記録でも、残りの記録を送る
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:500]) if detail != '' and not ok else ''))
    if not ok: fails.append(name)
CFG = 'window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };'
APP = 'https://app.test/index.html'   # file:// だと、重いときにテスト用ブラウザが localStorage を取りこぼす。作り物の住所で開く
LS = "localStorage.setItem('soramemo.onboarded','1'); localStorage.setItem('soramemo.persona','all'); localStorage.setItem('soramemo.zk.notice','new'); localStorage.setItem('soramemo.install.later','1');"
CAP = """window.__restore = [];
const Store = { products: async ({ ids }) => ({ products: ids.map(id => ({ id, name:id, price:'¥500', period:/year/.test(id) ? '1year' : '1month', trial:'' })) }), purchase: async () => ({ jws:'J' }), restore: async () => ({ jws:__restore }), current: async () => ({ jws:[] }), manage: async () => {}, start: async () => {}, addListener: async () => ({ remove(){} }) };
window.Capacitor = { isNativePlatform: () => true, getPlatform: () => 'ios', registerPlugin: n => n === 'Store' ? Store : ({}), Plugins: {} };
Object.assign(window, JSON.parse(sessionStorage.getItem('w') || '{}'));
if(window.__uid) localStorage.setItem('sb-fake-auth-token', JSON.stringify({ refresh_token:'r', access_token:'a', user:{ id:__uid, email:'test@example.com' } }));
let sbLib; Object.defineProperty(window, 'supabase', { configurable:true, get:() => sbLib, set:v => { const cc = v.createClient; v.createClient = (...a) => { const c = cc(...a), rpc = c.rpc.bind(c), inv = c.functions.invoke.bind(c.functions);
  c.rpc = async (n, x) => n === 'plus_status' && (window.__qFail || window.__psFail) ? { data:null, error:{ message:'TypeError: Failed to fetch' } } : rpc(n, x);
  window.__sent = []; c.functions.invoke = async (n, o) => { if(n !== 'plus-apple') return inv(n, o); __sent.push(o.body.jws); if(o.body.jws === 'BAD') return { data:null, error:{ context:{ json: async () => ({ error:'使えない記録' }) } } }; window.__plus = true; return { data:{ plus:true }, error:null }; }; return c; }; sbLib = v; } });"""
ST = """(() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); goTab('book'); BOOK_SEG = 'liv'; renderLivBook(); FB_ES = fbEntries(); FB_Y = new Date(FB_ES[0] ? FB_ES[0].t : Date.now()).getFullYear(); if(!$('yrCmp')) document.body.insertAdjacentHTML('beforeend', '<div id="yrCmp"></div>'); renderCmp(); openMyPage('acct');
  return { plus:PLUS, on:plusOn(), cached:!!S_CACHE_AT, rec:S.flights.length, lock:document.querySelectorAll('#bookLiv .pllock').length, tag:document.querySelectorAll('#bookLiv .plustag').length, cmp:document.querySelectorAll('#yrCmp .pllock').length, info:$('plusInfo').innerText, buy:document.querySelectorAll('[data-iap=buy]').length }; })()"""
GOOD = lambda r: r['plus'] and r['rec'] > 0 and not r['lock'] and not r['tag'] and not r['cmp'] and '加入中' in r['info'] and not r['buy']
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); errs = []
        c = await b.new_context(viewport={'width':390, 'height':844}, timezone_id='Asia/Tokyo', bypass_csp=True); await c.add_init_script(LS + CAP)
        await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
        await c.route('https://fake.supabase.co/**', lambda r: r.fulfill(status=200, body='[]', content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}))
        async def serve(r):
            n = r.request.url.split('?')[0].rsplit('/', 1)[1]; f = os.path.join(WEB, n)
            if n == 'config.js': await r.fulfill(body=CFG, content_type='application/javascript')
            elif n == 'index.html': await r.fulfill(path=f, content_type='text/html; charset=utf-8')
            else: await r.abort()
        await c.route('https://app.test/**', serve)
        pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:300]))
        async def open_(uid='u1', **w):
            if pg.url == 'about:blank': await pg.goto(APP)
            await pg.evaluate("w => sessionStorage.setItem('w', JSON.stringify(w))", dict(w, __uid=uid, __startSession=True)); await pg.reload()
            await pg.wait_for_function('typeof renderLivBook === "function" && typeof sb !== "undefined" && !!sb && !!user && !SRV_ST && S.flights.length > 0'); await pg.wait_for_timeout(600)
        await open_(__plus=True); r = await pg.evaluate(ST); check('0 つながって開く：加入中', GOOD(r) and not r['cached'], r)
        await open_(__plus=True, __qFail=True); r = await pg.evaluate(ST); check('1 電波なしで開く：加入中のまま', GOOD(r) and r['cached'], r)
        await open_(__plus=True, __netDelay=20000); r = await pg.evaluate(ST); check('2 電波が弱い：端末の記録を出している間も加入中', GOOD(r) and r['cached'], r)
        await open_(__plus=True, __psFail=True); r = await pg.evaluate(ST); check('3 加入の状態だけ読めない：加入中のまま', GOOD(r) and not r['cached'], r)
        KEEP = "ms => localStorage.setItem('soramemo.plus.u1', JSON.stringify({ on:true, until:Date.now() - ms }))"
        await pg.evaluate(KEEP, 864e5); await open_(__qFail=True); r = await pg.evaluate(ST); check('4 更新の日の次の日に電波なしで開く：加入中のまま・過ぎた日付は出さない', GOOD(r) and r['info'] == '加入中。', r)
        await pg.evaluate(KEEP, 4 * 864e5); await open_(__qFail=True); r = await pg.evaluate(ST); check('4 期限の過ぎた控えは使わない', not r['plus'] and r['cached'], r)
        await open_(__plus=True); await open_(); r = await pg.evaluate(ST); check('4 サーバーが未加入と言えば未加入', not r['plus'] and r['lock'] + r['tag'] > 0, r)
        await open_(__qFail=True); r = await pg.evaluate(ST); check('5 未加入の人：電波なしでも未加入', not r['plus'] and r['cached'], r)
        await open_(__plus=True); r = await pg.evaluate("(async () => { const has = !!localStorage.getItem('soramemo.plus.u1'); await $('logout').onclick(); return [has, localStorage.getItem('soramemo.plus.u1'), PLUS]; })()"); check('4 ログアウトで控えが消える', r == [True, None, False], r)
        await open_(); await pg.evaluate("__restore = ['BAD', 'R2']; openMyPage('acct')"); await pg.wait_for_timeout(300); await pg.evaluate("iapAct('restore')"); await pg.wait_for_timeout(400)
        r = await pg.evaluate("({ sent:__sent, plus:PLUS, msg:IAP_MSG })"); check('6 復元：使えない記録があっても、残りで加入になる', r['sent'] == ['BAD', 'R2'] and r['plus'] and '有効になりました' in r['msg'], r)
        await pg.evaluate("PLUS = false; window.__plus = false; __restore = ['BAD']; __sent.length = 0; iapAct('restore')"); await pg.wait_for_timeout(400); r = await pg.evaluate("IAP_MSG"); check('6 復元：使える記録がなければ理由を出す', r == '使えない記録', r)
        await b.close(); check('JS のエラーがない', not errs, errs[:3])
    print('失敗', fails)
asyncio.run(main()); sys.exit(1 if fails else 0)
