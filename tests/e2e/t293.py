import os, sys, asyncio, json, shutil, threading, functools, http.server
HERE=os.path.dirname(os.path.abspath(__file__)); WEB=os.path.abspath(os.path.join(HERE,'..','..','web')); WORK=os.path.join(os.environ.get('SORAMEMO_TEST_WORK','/tmp/soramemo-e2e'),'glogkeep'); SHOTS=os.environ.get('SORAMEMO_SHOTS')
# t293 12/24 本人「すべていいよー！」＝フライトログが31本目から古い順に黙って消えるのを直す
#   1 前の版の30本が、開き直したあとも1点も変わらず全部ある（Wi‑Fi の印・高さなし・道中の記録も）。31本目からも消えない
#   2 端末の空きが0でも、前の版のログは全部ある。写す途中のどこで書けなくなっても、1本もなくならない
#   3 新しいログが入らないときは、消さずに持っておいて知らせる。いらないログを消すと保存する
#   7 写す前の箱は控えに残り、欠けたログは開いたときに戻る。自分で消したログは戻らない。控えられない端末では前の箱のまま使える
#   4 空きが少なくなったら、一覧と記録の画面で知らせる  5 読めない箱には触らない
# 端末の記録は file:// だと取りこぼすことがあるので http で開く
from playwright.async_api import async_playwright
fails = []
def check(name, ok, detail=''):
    print(('OK  ' if ok else 'NG  ') + name + (('  ' + str(detail)[:300]) if detail != '' else ''))
    if not ok: fails.append(name)
def serve():
    shutil.rmtree(WORK, ignore_errors=True); os.makedirs(WORK); shutil.copy(os.path.join(WEB, 'index.html'), WORK)
    open(os.path.join(WORK, 'config.js'), 'w', encoding='utf-8').write('window.SORAMEMO_CONFIG = { supabaseUrl: "https://fake.supabase.co", supabaseAnonKey: "anon" };')
    open(os.path.join(WORK, 'blank.html'), 'w').write('<!doctype html>')
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Q, directory=WORK)); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{srv.server_address[1]}'
# 本物に近いログ：4秒おき・ぶれ・高さなし・速さなし・Wi‑Fi の点・長い途切れ
MK = r"""window.mk = (i, n, t0) => { let s = i * 7919 + 1; const R = () => (s = s * 16807 % 2147483647) / 2147483647, p = []; let t = t0 || 1790000000000 + i * 864e5, la = 35.5 - i * .3, lo = 139.7 - i * .2, al = 5;
  const st = t; for(let k = 0; k < n; k++){ t += 4000 + Math.floor(R() * 300) + (k === 200 ? 5e5 : 0); la += (R() - .3) * .012; lo -= R() * .012; al = Math.max(-50, al + (R() - .4) * 60);
    const q = [t, Math.round(la * 1e5) / 1e5, Math.round(lo * 1e5) / 1e5, i % 7 === 3 && k % 5 === 0 ? null : Math.round(al), i % 5 === 2 && k % 3 === 0 ? null : Math.round(R() * 2500) / 10]; if(i % 4 === 1 && k % 9 === 0) q[5] = "w"; p.push(q); }
  return { id:"g" + st, start:st, end:t, stop:t + 9, label:`JL ${500 + i} 羽田→高知`, ev:[[st, "hide"]], wx:{ intelsat:{ n:i } }, p }; };
window.canon = L => JSON.stringify(L.map(r => [r.id, r.start, r.end, r.stop, r.label, r.ev, r.wx, r.p]).sort((a, b) => a[1] - b[1]));
window.fill = keep => { let n = 0; for(let c = 1 << 20; c >= 1; c = c >> 1) for(;;){ try{ localStorage.setItem("zz" + n, "x".repeat(c)); n++; }catch(e){ break; } } if(keep) for(let i = 0; i < n && keep > 0; i++){ const v = localStorage.getItem("zz" + i); if(v && v.length <= keep){ localStorage.removeItem("zz" + i); keep -= v.length; } } };
"""
async def main():
    url = serve(); errs = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        async def ctx():
            c = await b.new_context(viewport={'width':390,'height':844}, geolocation={'latitude':35.5494,'longitude':139.7798,'accuracy':20}, permissions=['geolocation'], timezone_id='Asia/Tokyo')
            await c.route('https://cdn.jsdelivr.net/npm/@supabase/**', lambda r: r.fulfill(path=os.path.join(HERE,'fake_sb.js'), content_type='application/javascript'))
            await c.route('https://cyberjapandata.gsi.go.jp/**', lambda r: r.abort())
            await c.add_init_script(MK)
            pg = await c.new_page(); await pg.goto(url + '/blank.html')   # アプリを開く前に、前の版の記録を置く
            await pg.evaluate("['soramemo.onboarded','soramemo.install.later','soramemo.tpTaught','soramemo.zk.notice'].forEach(k => localStorage.setItem(k, '1'))")
            return c, pg
        async def app(c, pg):
            await pg.close(); pg = await c.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
            await pg.goto(url + '/index.html')
            for _ in range(60):
                if await pg.evaluate('typeof render === "function" && typeof gpsOpen === "function" && document.readyState === "complete"'): break
                await pg.wait_for_timeout(250)
            await pg.wait_for_timeout(700); await pg.evaluate('GLOG_BQ'); return pg   # 控えと写しが終わるまで待つ
        OLD = "(n => { const L = []; for(let i = 0; i < n; i++) L.unshift(mk(i, 700)); localStorage.setItem('soramemo.gpslog', JSON.stringify(L)); window.name = ''; return canon(L); })"
        # 1
        c, pg = await ctx(); want = await pg.evaluate(OLD + '(30)'); pg = await app(c, pg)
        r = await pg.evaluate("({ got:canon(glogList()), old:localStorage.getItem('soramemo.gpslog'), n:glogList().length, first:glogList()[0].start > glogList()[29].start, size:Object.keys(localStorage).filter(k => k.startsWith('soramemo.glog1.')).reduce((s, k) => s + localStorage[k].length, 0) })")
        check('1 更新の直後：前の版の30本が1点も変わらず全部ある', r['got'] == want and r['n'] == 30 and r['first']); check('1 縮んでいる・前の箱は空になる', r['old'] is None and r['size'] < len(want) * .4, (r['size'], len(want)))
        for i in range(3):
            await pg.evaluate("i => { gpsOpen(); glogStart(); GLOG_R.p = mk(40 + i, 300, Date.now()).p; glogStop(); }", i); await pg.wait_for_timeout(50)
        check('1 31本目からも消えない', await pg.evaluate("w => glogList().length === 33 && canon(glogList().filter(r => r.wx)) === w", want))
        await pg.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close()); gpsOpen('log')"); check('1 一覧に33本', await pg.locator('#gpsBody .glogls li').count() == 33)
        pg = await app(c, pg); check('1 開き直しても33本', await pg.evaluate("w => glogList().length === 33 && canon(glogList().filter(r => r.wx)) === w", want))
        idd = await pg.evaluate("(() => { gpsOpen('log'); return glogList()[5].id; })()")
        await pg.click(f'[data-glog=open][data-id="{idd}"]'); await pg.click('[data-glog=del]'); await pg.click('[data-glog=del]')
        check('1 消すのは、消すと言った1本だけ', await pg.evaluate("id => glogList().length === 32 && !glogList().some(r => r.id === id)", idd)); await c.close()
        # 2
        c, pg = await ctx(); want = await pg.evaluate(OLD + '(30)'); await pg.evaluate('fill()'); pg = await app(c, pg)
        r = await pg.evaluate("({ got:canon(glogList()), n:glogList().length })"); check('2 空きが0でも、前の版の30本が全部ある', r['got'] == want, r['n']); await c.close()
        c, pg = await ctx(); pg = await app(c, pg)
        r = await pg.evaluate("""() => { const set = Storage.prototype.setItem, bad = []; let runs = 0;
          for(const full of [false, true]) for(let k = 0; k < 20; k++){
            localStorage.clear(); const L = []; for(let i = 0; i < 12; i++) L.unshift(mk(i, 120)); const w = canon(L); localStorage.setItem('soramemo.gpslog', JSON.stringify(L)); if(full) fill();
            let n = 0; Storage.prototype.setItem = function(a, v){ if(n++ >= k) throw new DOMException('q', 'QuotaExceededError'); return set.call(this, a, v); };
            GLOG_CACHE = null; GLOG_OLD = null; GLOG_BKED = localStorage.getItem('soramemo.gpslog'); if(canon(glogList()) !== w) bad.push([full, k, '途中']);
            Storage.prototype.setItem = set; GLOG_CACHE = null; GLOG_OLD = null; GLOG_BKED = localStorage.getItem('soramemo.gpslog'); if(canon(glogList()) !== w) bad.push([full, k, 'あと']); runs++; }
          localStorage.clear(); return { bad, runs }; }"""); check('2 写す途中のどこで書けなくなっても、1本もなくならない', not r['bad'] and r['runs'] == 40, r); await c.close()
        # 3
        c, pg = await ctx(); want = await pg.evaluate(OLD + '(30)'); pg = await app(c, pg); await pg.evaluate('glogList(), fill()')
        await pg.evaluate("gpsOpen(); glogStart(); GLOG_R.p = mk(60, 300, Date.now()).p; window.newId = GLOG_R.id; glogStop()"); await pg.wait_for_timeout(100)
        t = await pg.inner_text('#gpsBody'); r = await pg.evaluate("w => ({ n:glogList().length, old:canon(glogList().filter(r => r.wx)) === w, has:glogList()[0].id === newId })", want)
        check('3 入らないとき：前のログは消えず、新しいログも一覧に出て、知らせる', r['n'] == 31 and r['old'] and r['has'] and '1件のGPS記録をまだ保存できていません' in t, (r, t[:90]))
        if SHOTS: await pg.screenshot(path=os.path.join(SHOTS, 't293_hold.png'))
        i2 = await pg.evaluate("glogList()[30].id"); await pg.click(f'[data-glog=open][data-id="{i2}"]'); await pg.click('[data-glog=del]'); await pg.click('[data-glog=del]')
        check('3 1本消すと保存して、知らせが変わる', 'まだ保存できていません' not in await pg.inner_text('#gpsBody'))
        nid = await pg.evaluate('newId'); pg = await app(c, pg); check('3 開き直しても、新しいログがある', await pg.evaluate("id => glogList().length === 30 && glogList()[0].id === id && glogList()[0].p.length === 300", nid)); await c.close()
        # 記録中の控えだけで空きがなくなるとき（長い便）は、控えをどけてしまう
        c, pg = await ctx(); pg = await app(c, pg)
        r = await pg.evaluate("(() => { gpsOpen(); glogStart(); GLOG_R.p = mk(61, 3000, Date.now()).p; glogPersist(true); fill(); glogStop(); return { n:glogList().length, p:glogList()[0].p.length, hold:GLOG_HOLD.length, rec:localStorage.getItem('soramemo.gpslog.rec') }; })()")
        check('3 記録中の控えで空きがないときも保存できる', r == {'n':1,'p':3000,'hold':0,'rec':None}, r); await c.close()
        c, pg = await ctx(); pg = await app(c, pg)
        n = await pg.evaluate("(() => { gpsOpen(); glogStart(); GLOG_R.p = mk(62, 3000, Date.now()).p; fill(60000); localStorage.removeItem('soramemo.gpslog.rec'); glogPersist(true); return GLOG_R.p.length; })()")
        await pg.evaluate("window.onbeforeunload = null"); pg = await app(c, pg); m = await pg.evaluate("GLOG_R && GLOG_R.p.length"); check('3 空きが少なくても、記録中のログは開き直すと続く', m == n, m); await c.close()
        # 4
        c, pg = await ctx(); await pg.evaluate(OLD + '(3)'); pg = await app(c, pg)
        await pg.evaluate("gpsOpen('log')"); a = await pg.inner_text('#gpsBody'); await pg.evaluate("glogList(), fill(50000), GLOG_LOWS = null, gpsOpen('log')"); z = await pg.inner_text('#gpsBody'); await pg.evaluate("gpsOpen()"); l = await pg.inner_text('#gpsBody')
        check('4 空きが十分なら何も出さない', '空きが' not in a); check('4 少なくなったら、一覧と記録の画面で知らせる', '空きが少なくなっています' in z and '空きが少なくなっています' in l)
        if SHOTS:
            await pg.screenshot(path=os.path.join(SHOTS, 't293_live.png')); await pg.evaluate("gpsOpen('log')"); await pg.screenshot(path=os.path.join(SHOTS, 't293_low.png'))
        check('4 試しに書いた物を残さない', await pg.evaluate("localStorage.getItem('soramemo.glogtest') === null")); await c.close()
        # 5
        c, pg = await ctx(); await pg.evaluate("localStorage.setItem('soramemo.gpslog', '[{\"id\":\"a\",')"); pg = await app(c, pg)
        r = await pg.evaluate("(() => { const n = glogList().length; gpsOpen(); glogStart(); GLOG_R.p = mk(1, 50, Date.now()).p; glogStop(); return { n, now:glogList().length, raw:localStorage.getItem('soramemo.gpslog') }; })()")
        check('5 読めない箱はそのまま残し、新しいログは保存できる', r == {'n':0,'now':1,'raw':'[{"id":"a",'}, r); await c.close()
        # 残せる本数（1時間半の便）
        c, pg = await ctx(); pg = await app(c, pg)
        r = await pg.evaluate("(() => { let n = 0; while(n < 1000){ if(!glogPut(mk(n % 90, 1350, 17e11 + n * 1e8))) break; n++; } const t = performance.now(); GLOG_CACHE = null; const k = glogList().length, ms = Math.round(performance.now() - t); const raw = JSON.stringify(mk(1, 1350)).length; return { n, k, ms, raw }; })()")
        check('6 1時間半の便を200本より多く残せる', r['n'] > 200 and r['k'] == r['n'], r); await c.close()
        # 7
        c, pg = await ctx(); want = await pg.evaluate(OLD + '(30)'); raw = await pg.evaluate("localStorage.getItem('soramemo.gpslog')"); pg = await app(c, pg)
        r = await pg.evaluate("glogKeepDo('readonly', b => b.getAll())"); check('7 写す前の箱が、そのままの形で控えに残る', len(r) == 1 and r[0]['raw'] == raw and await pg.evaluate("localStorage.getItem('soramemo.gpslog') === null"))
        await pg.evaluate("Object.keys(localStorage).filter(k => k.startsWith('soramemo.glog1.')).forEach((k, i) => i % 2 ? localStorage.removeItem(k) : localStorage.setItem(k, '{\"id\":\"こわれた'))"); pg = await app(c, pg)
        check('7 写した方が全部消えたり壊れたりしても、開くと30本とも戻る', await pg.evaluate("w => glogList().length === 30 && glogList().every(r => r.p.length === 700) && JSON.stringify(JSON.parse(w).map(r => r.slice(1))) === JSON.stringify(JSON.parse(canon(glogList())).map(r => r.slice(1)))", want))
        idd = await pg.evaluate("(() => { const id = glogList()[3].id; glogDel(id); return id; })()"); pg = await app(c, pg); pg = await app(c, pg)
        check('7 自分で消したログは戻らない', await pg.evaluate("id => glogList().length === 29 && !glogList().some(r => r.id === id)", idd)); await c.close()
        c, pg = await ctx(); want = await pg.evaluate(OLD + '(30)'); await c.add_init_script("IDBFactory.prototype.open = () => { throw new Error('no idb'); }"); pg = await app(c, pg)
        r = await pg.evaluate("w => { const same = canon(glogList()) === w; gpsOpen(); glogStart(); GLOG_R.p = mk(9, 300, Date.now()).p; glogStop(); return { same, n:glogList().length, box:JSON.parse(localStorage.getItem('soramemo.gpslog')).length }; }", want)
        check('7 控えられない端末：前の箱を変えずに全部出し、31本目も残る', r == {'same':True,'n':31,'box':30}, r); await c.close()
        await b.close()
    check('JS のエラーがない', not errs, errs[:3])
    if fails: print('NG:', fails); sys.exit(1)
    print('errors', fails)
asyncio.run(main())
