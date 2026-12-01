# -*- coding: utf-8 -*-
# 機種の3D を図鑑で回して見る画面の画面案を組み立てる（design/plane-3d-viewer）
# base.css（design/reg-history から写した共通の見た目＝main の web/index.html の色と文字。地 #EEF1F5）を各ページに埋め込む。
# 機体の絵は render.py が assets/planes-3d の hi を three.js で描いた PNG（img/）。触って試せるページ（p1-touch）だけは
# three.js と 787-9 の glb を1つの HTML に埋め込む（外部の読み込みなし）。寸法は planes.json（本人がくれた表）のまま
import os, sys, json, base64
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from icons import P
OUT = os.path.dirname(HERE)
IMG = os.path.join(OUT, 'img')
CSS = open(HERE + '/base.css', encoding='utf-8').read()
PL = json.load(open(HERE + '/planes.json', encoding='utf-8'))
TYPES = PL['機種']
COL = json.load(open(HERE + '/colors.json', encoding='utf-8'))
SCRATCH = os.environ.get('P3', '')   # viewer-core.min.js と glb/ がある作業用のフォルダ（p1-touch を作るときだけ要る）
P.update({
 'rot': '<path d="M4 12a8 8 0 0 1 14-5.3M20 12a8 8 0 0 1-14 5.3M18 3v4h-4M6 21v-4h4"/>',
 'expand': '<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>',
 'cube': '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
 'star': '<path d="M12 4l2.4 5 5.4.6-4 3.7 1.1 5.4L12 16l-4.9 2.7 1.1-5.4-4-3.7 5.4-.6z"/>',
 'hand': '<path d="M9 11V5.5a1.5 1.5 0 0 1 3 0V10m0-1.5a1.5 1.5 0 0 1 3 0V11m0-1a1.5 1.5 0 0 1 3 0v4.5a6 6 0 0 1-6 6h-.5a6 6 0 0 1-4.6-2.2L4.5 15a1.6 1.6 0 0 1 2.4-2L9 15"/>',
 'info': '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
 'scale': '<path d="M3 17h18M5 17v-3M9 17v-5M13 17v-3M17 17v-5"/>',
})
def ic(name, cls='ic'):
    return '<svg class="%s i-%s" viewBox="0 0 24 24" aria-hidden="true">%s</svg>' % (cls, name, P[name])

TABS = [('home', 'ホーム', 'home'), ('book', '図鑑', 'book'), ('log', 'フライト', 'plane'), ('now', 'いまの空港', 'ops'), ('me', 'マイページ', 'user')]
def tabbar(cur):
    if not cur: return ''
    out = ['<nav class="tabs" aria-label="下のタブ">']
    for k, lb, icn in TABS:
        on = k == cur
        out.append('<button type="button"%s>%s<span>%s</span>%s</button>' % (' aria-current="page"' if on else '', ic(icn), lb, '<i class="dt"></i>' if on else ''))
    return ''.join(out) + '</nav>'

def short(t):
    n = TYPES[t]['機種']
    for a in ('Boeing ', 'Airbus ', 'De Havilland ', 'Embraer '): n = n.replace(a, '')
    return {'170': 'E170', '190': 'E190'}.get(n, n)
def maker(t): return TYPES[t]['メーカー'].split('（')[0]
def f1(v): return ('%.2f' % v).rstrip('0').rstrip('.') if v % 1 else '%.1f' % v
def kb(t, hi=True):
    return os.path.getsize(os.path.join(SCRATCH, 'glb', t + '.glb')) if SCRATCH and os.path.exists(os.path.join(SCRATCH, 'glb', t + '.glb')) else 440000
def mb(t): return '約%.1fMB' % (kb(t) / 1e6 + .049)

def alpha_box(name):   # 透明でない所の範囲（CSS の px）
    im = Image.open(os.path.join(IMG, name + '.png')); b = im.getchannel('A').point(lambda a: 255 if a > 40 else 0).getbbox()
    return [v / 2 for v in b], (im.width / 2, im.height / 2)

PAGE_CSS = r'''
body{padding:0 16px 40px}
body.wt{padding-bottom:132px}
.tabs{position:fixed;left:50%;bottom:14px;width:calc(100% - 28px);max-width:402px;transform:translateX(-50%);z-index:20}
.tabs button{position:relative}
.tabs button span{white-space:nowrap;letter-spacing:-.03em}
.tabs .dt{position:absolute;bottom:7px;left:50%;width:5px;height:5px;margin-left:-2.5px;border-radius:50%;background:var(--acc)}
.top{display:flex;align-items:center;gap:8px;padding:16px 0 6px;position:relative;z-index:3}
.back{display:inline-flex;align-items:center;gap:2px;min-height:44px;padding:0 14px 0 8px;border-radius:999px;background:var(--card);box-shadow:var(--shadow);font-size:14px;font-weight:800;color:var(--strong);white-space:nowrap}
.back svg{width:20px;height:20px}
.top h1{flex:1;text-align:center;font-size:17px;margin-right:72px;white-space:nowrap}
.lead{font-size:13px;color:var(--sub);line-height:1.7}
.note{font-size:12px;color:var(--mute);line-height:1.7;margin-top:10px}
.hd{display:flex;align-items:baseline;justify-content:space-between;margin:22px 4px 10px}
.hd b{font-size:17px;font-weight:800;color:var(--strong)}
.hd span{font-size:12px;color:var(--mute);font-weight:700}
/* 展示台：地と同じ色から白へ。黒い線は使わない */
.stage{position:relative;margin:0 -16px;height:310px;overflow:hidden;background:radial-gradient(120% 80% at 50% 58%,#FFFFFF 0%,#F6F8FA 45%,var(--bg) 78%)}
:root[data-night=on] .stage{background:radial-gradient(120% 80% at 50% 58%,#232A34 0%,#171C24 50%,var(--bg) 80%)}
.stage img.pl{position:absolute;left:50%;top:50%;width:100%;max-width:390px;transform:translate(-50%,-52%)}
.stage .hint{position:absolute;left:16px;bottom:12px;display:inline-flex;align-items:center;gap:6px;min-height:32px;padding:0 12px;border-radius:999px;background:var(--pill);font-size:12px;font-weight:700;color:var(--sub)}
.stage .hint svg{width:16px;height:16px}
.stage .rb{position:absolute;right:16px;bottom:6px;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:999px;background:var(--card);box-shadow:var(--shadow);color:var(--strong)}
.stage .rb svg{width:20px;height:20px}
.sp{margin-top:-6px;position:relative;padding:18px 18px 16px;border-radius:24px}
.sp h2{font-size:22px;letter-spacing:.01em}
.sp .mk{display:block;font-size:13px;color:var(--sub);font-weight:600;margin-top:2px}
.dims{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:14px}
.dims > div{padding:10px 12px;border-radius:14px;background:var(--pill)}
.dims small{display:block;font-size:12px;color:var(--mute);font-weight:700}
.dims b{font-size:26px;line-height:1.15}
.lbl{display:flex;align-items:baseline;justify-content:space-between;margin:16px 0 8px;font-size:13px;font-weight:800;color:var(--strong)}
.lbl span{font-size:12px;color:var(--mute);font-weight:600}
.chips{display:flex;gap:8px;flex-wrap:wrap}
.chip{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0 16px 0 12px;border-radius:999px;background:var(--card);box-shadow:var(--shadow);font-weight:800;font-size:14px;color:var(--strong);white-space:nowrap}
.chip i{width:16px;height:16px;border-radius:50%;box-shadow:inset 0 0 0 1.5px rgba(255,255,255,.5)}
.chip[aria-pressed=true]{background:var(--strong);color:#fff;box-shadow:none}
:root[data-night=on] .chip i{background:transparent!important;box-shadow:inset 0 0 0 1.5px #66778C}
:root[data-night=on] .chip[aria-pressed=true]{background:transparent;color:#fff;box-shadow:inset 0 0 0 1.5px #fff}
:root[data-night=on] .chip[aria-pressed=true] i{box-shadow:inset 0 0 0 1.5px #fff}
.wide{display:flex;width:100%;margin-top:14px}
.btn{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:52px;border-radius:999px;font-size:15px;font-weight:800}
.btn.p{background:var(--strong);color:#fff}
.btn.s{background:var(--pill);color:var(--strong);margin-top:10px}
:root[data-night=on] .btn.p{background:transparent;color:#fff;box-shadow:inset 0 0 0 1.5px #fff}
.btn svg{width:20px;height:20px}
.kv{list-style:none;margin-top:6px}
.kv li{display:flex;align-items:baseline;justify-content:space-between;gap:12px;padding:12px 2px}
.kv li + li{box-shadow:0 -1px 0 var(--track)}
.kv span{font-size:13px;color:var(--sub);font-weight:700;white-space:nowrap}
.kv b{font-size:15px;color:var(--strong);font-weight:700;text-align:right}
.kv b .num{font-size:20px}
.mine{display:flex;align-items:center;gap:12px;margin-top:12px;padding:14px 16px}
.mine .n{font-size:30px;line-height:1}
.mine small{display:block;font-size:12px;color:var(--mute);font-weight:700}
.mine p{flex:1;font-size:13px;color:var(--ink);line-height:1.6}
/* 読み込み中 */
.ld{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:250px;text-align:center}
.ld .sil{height:70px;margin:0 auto 14px;width:230px;border-radius:40px}
.ld b{display:block;font-size:14px;color:var(--strong)}
.ld small{display:block;font-size:12px;color:var(--mute);font-weight:600;margin-top:2px}
.ld .bar{margin-top:10px;height:8px}
.ld .bar i{width:46%}
/* 案B：視点のピル・寸法の線 */
.vseg{display:flex;margin:4px 0 0;padding:4px;border-radius:999px;background:var(--pill);position:relative;z-index:3}
.vseg button{flex:1;min-height:44px;border-radius:999px;font-size:14px;font-weight:800;color:var(--sub)}
.vseg button[aria-pressed=true]{background:var(--card);color:var(--strong);box-shadow:var(--shadow)}
.dv{position:relative;margin:6px -16px 0;height:300px;background:radial-gradient(120% 80% at 50% 55%,#FFFFFF 0%,#F6F8FA 50%,var(--bg) 82%)}
:root[data-night=on] .dv{background:radial-gradient(120% 80% at 50% 55%,#232A34 0%,#171C24 50%,var(--bg) 82%)}
.dv .in{position:absolute;left:50%;top:0;width:358px;height:300px;transform:translateX(-50%)}
.dv img{position:absolute;left:0;top:0;width:358px;height:300px}
.dv svg.dm{position:absolute;left:0;top:0;width:358px;height:300px;overflow:visible}
.dm line{stroke:var(--strong);stroke-width:1.4}
.dm line.g{stroke:var(--sub);stroke-width:1;stroke-dasharray:2 3}
.dl{position:absolute;display:inline-flex;align-items:baseline;gap:2px;padding:2px 10px;border-radius:999px;background:var(--card);box-shadow:var(--shadow);white-space:nowrap;transform:translate(-50%,-50%)}
.dl small{font-size:12px;color:var(--mute);font-weight:700;margin-right:4px}
.dl b{font-size:18px}
.cmpimg{opacity:1}
.cmpimg.b{filter:grayscale(1) brightness(.62);opacity:.92}
:root[data-night=on] .cmpimg.b{filter:grayscale(1) brightness(1.6);opacity:.75}
.ratio{display:flex;gap:10px;margin-top:12px}
.ratio > div{flex:1;padding:12px 14px}
.ratio small{display:block;font-size:12px;color:var(--mute);font-weight:700}
.ratio b{font-size:26px}
.lgd{display:flex;gap:14px;margin-top:10px;font-size:12px;color:var(--sub);font-weight:700}
.lgd i{display:inline-block;width:12px;height:12px;border-radius:4px;margin-right:4px;vertical-align:-1px}
.mini3{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:10px}
.mini3 > div{text-align:center}
.mini3 small{display:block;font-size:12px;color:var(--mute);font-weight:700}
.mini3 b{font-size:20px}
/* 図鑑：カードに小さな絵 */
.book-head{display:flex;align-items:baseline;justify-content:space-between;margin:14px 4px 0}
.book-head h2{font-size:20px}
.book-head .p{font-size:14px;font-weight:800;color:var(--sub)}
.ent{display:flex;align-items:center;gap:12px;width:100%;margin-top:14px;padding:14px 12px 14px 16px;border-radius:22px;background:var(--card);box-shadow:var(--shadow);text-align:left}
.ent .tx{flex:1}
.ent b{display:block;font-size:16px;color:var(--strong)}
.ent small{display:block;font-size:12px;color:var(--mute);font-weight:600;margin-top:2px}
.ent .th{position:relative;width:118px;height:56px;flex:none}
.ent .th img{position:absolute;width:100px}
.ent .chev{width:20px;height:20px;color:var(--mute);flex:none}
.lvtabs{display:flex;gap:8px;margin-top:14px}
.lvtabs .chip{padding:0 16px}
.lvgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}
.lvcard{position:relative;display:flex;flex-direction:column;align-items:flex-start;padding:12px 12px 12px 14px;border-radius:20px;background:var(--card);box-shadow:var(--shadow);text-align:left;overflow:hidden;min-height:150px}
.lvcard img{width:100%;max-width:150px;align-self:center;margin:-4px 0 2px}
.lvcard b{font-size:16px;color:var(--strong);font-variant-numeric:tabular-nums}
.lvcard .nm{font-size:13px;font-weight:700;color:var(--ink)}
.lvcard small{font-size:12px;color:var(--mute);font-weight:600}
.lvcard.no img{opacity:.45;filter:grayscale(1)}
.lvcard .ty{position:absolute;right:10px;top:10px;font-size:12px;font-weight:800;color:var(--sub);padding:2px 8px;border-radius:999px;background:var(--pill)}
/* 機種の一覧 */
.tgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.tile{position:relative;display:flex;flex-direction:column;padding:6px 12px 12px;border-radius:20px;background:var(--card);box-shadow:var(--shadow);text-align:left}
.tile img{width:100%;margin:0 0 -2px}
.tile b{font-size:16px;color:var(--strong);line-height:1.3}
.tile small{font-size:12px;color:var(--mute);font-weight:600}
.tile .len{margin-top:4px;font-size:13px;color:var(--sub);font-weight:700}
.tile .len .num{font-size:18px}
.tile .got{position:absolute;right:10px;top:10px;font-size:12px;font-weight:800;color:var(--ok);padding:2px 8px;border-radius:999px;background:rgba(21,128,61,.08)}
:root[data-night=on] .tile .got{background:rgba(74,222,128,.12)}
/* 機体の1日（今の形を写したもの） */
.plsearch{display:flex;gap:8px;margin-top:8px}
.plsearch input{flex:1;min-width:0;min-height:44px;padding:0 16px;border-radius:999px;border:0;background:var(--card);box-shadow:var(--shadow);font:inherit;font-size:16px;font-weight:700;color:var(--strong)}
.plsearch button{min-height:44px;padding:0 20px;border-radius:999px;background:var(--strong);color:#fff;font-weight:800}
:root[data-night=on] .plsearch button{background:transparent;box-shadow:inset 0 0 0 1.5px #fff}
.regc{margin-top:12px;padding:16px 16px 14px;border-radius:22px}
.regc .row{display:flex;align-items:flex-start;justify-content:space-between;gap:8px}
.regc .rn{font-size:26px;font-weight:800;color:var(--strong);font-variant-numeric:tabular-nums;line-height:1.2}
.regc .sub{display:block;font-size:13px;color:var(--sub);font-weight:600}
.regc .mini{position:relative;width:128px;height:76px;flex:none;margin:-6px -6px -4px 0}
.regc .mini img{width:128px}
.go3d{display:flex;align-items:center;justify-content:space-between;gap:8px;width:100%;margin-top:10px;min-height:48px;padding:0 16px 0 14px;border-radius:999px;background:var(--pill);font-size:14px;font-weight:800;color:var(--strong)}
.go3d span{display:inline-flex;align-items:center;gap:8px}
.go3d small{font-size:12px;color:var(--mute);font-weight:700}
.go3d svg{width:20px;height:20px}
.box3{position:relative;margin:12px -4px 0;height:210px;border-radius:18px;overflow:hidden;background:radial-gradient(120% 90% at 50% 60%,#FFFFFF 0%,#F3F5F8 60%,#EBEEF2 100%)}
:root[data-night=on] .box3{background:radial-gradient(120% 90% at 50% 60%,#262D37 0%,#1B2028 70%,#171B22 100%)}
.box3 img{position:absolute;left:50%;top:0;width:358px;transform:translateX(-50%)}
.box3 .ex{position:absolute;right:8px;top:8px;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:999px;background:var(--card);box-shadow:var(--shadow);color:var(--strong)}
.box3 .ex svg{width:18px;height:18px}
.box3 .hint{position:absolute;left:10px;bottom:10px;display:inline-flex;align-items:center;gap:6px;min-height:30px;padding:0 10px;border-radius:999px;background:var(--pill);font-size:12px;font-weight:700;color:var(--sub)}
.box3 .hint svg{width:15px;height:15px}
.seg{display:flex;margin-top:12px;padding:4px;border-radius:999px;background:var(--pill)}
.seg button{flex:1;min-height:44px;border-radius:999px;font-size:14px;font-weight:800;color:var(--sub)}
.seg button[aria-pressed=true]{background:var(--card);color:var(--strong);box-shadow:var(--shadow)}
.tl{margin-top:12px;padding:6px 16px}
.tl li{display:flex;align-items:center;gap:12px;padding:12px 0;list-style:none}
.tl li + li{box-shadow:0 -1px 0 var(--track)}
.tl .t{width:52px;font-size:17px;font-weight:800;color:var(--strong);font-variant-numeric:tabular-nums}
.tl .i{flex:1}
.tl .i b{display:block;font-size:15px;color:var(--strong)}
.tl .i small{font-size:12px;color:var(--mute);font-weight:600}
.tl .g{font-size:12px;font-weight:800;color:var(--sub);padding:2px 10px;border-radius:999px;background:var(--pill)}
.rsec{display:flex;align-items:baseline;gap:8px;margin:16px 4px 0}
.rsec b{font-size:15px;color:var(--strong)}
.rsec span{font-size:12px;color:var(--mute);font-weight:700}
/* 触って試せる */
.stage canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none;cursor:grab}
'''

JS = r'''
(function(){
  var q = new URLSearchParams(location.search);
  if (q.get('n') === '1') document.documentElement.setAttribute('data-night','on');
  // 会社の色のピル（絵を差し替える）
  document.querySelectorAll('[data-col]').forEach(function(b){
    b.addEventListener('click', function(){
      document.querySelectorAll('[data-col]').forEach(function(x){ x.setAttribute('aria-pressed', String(x === b)); });
      var im = document.querySelector('[data-pl]'); if (im && b.dataset.src) im.src = b.dataset.src;
      if (window.__paint) window.__paint(b.dataset.hex);
    });
  });
})();
'''

def top(title, back='戻る'):
    return '<div class="top"><button type="button" class="back">%s%s</button><h1>%s</h1></div>' % (ic('back'), back, title)

def chips(t, cur, src_of=None):
    names = ['none'] + [k for k in COL if k != 'none' and (COL[k]['name'] in TYPES[t]['日本での運航例'])]
    out = []
    for k in names:
        src = src_of(k) if src_of else ''
        out.append('<button type="button" class="chip" data-col="%s" data-hex="%s"%s aria-pressed="%s"><i style="background:%s"></i>%s</button>' % (
            k, COL[k]['hex'], (' data-src="%s"' % src) if src else '', 'true' if k == cur else 'false', COL[k]['hex'], COL[k]['name']))
    return '<div class="chips" role="group" aria-label="会社の色">%s</div>' % ''.join(out)

def dims3(t):
    v = TYPES[t]
    return ('<div class="dims"><div><small>全長</small><b class="num">%s</b><span class="u">m</span></div>'
            '<div><small>全幅</small><b class="num">%s</b><span class="u">m</span></div>'
            '<div><small>全高</small><b class="num">%s</b><span class="u">m</span></div></div>') % (f1(v['全長 (m)']), f1(v['全幅 (m)']), f1(v['全高 (m)']))

NOTE_COL = '<p class="note">尾翼と胴体の線の色だけを、会社ごとに塗り分けた見本です。ロゴや塗装の絵柄は描いていません。</p>'

def spec_card(t, cur, src_of, more=True):
    v = TYPES[t]
    return ('<section class="card sp"><h2>%s</h2><span class="mk">%s・%s</span>%s'
            '<div class="lbl">会社の色<span>日本での運航例：%s</span></div>%s%s%s</section>') % (
        v['機種'], v['メーカー'], v['エンジン'], dims3(t), v['日本での運航例'], chips(t, cur, src_of), NOTE_COL,
        '<button type="button" class="pill wide">くわしい寸法 %s</button>' % ic('chev') if more else '')

def stage(img, hint=True, extra=''):
    return ('<div class="stage"><img class="pl" data-pl src="img/%s.png" alt="機体の3D">%s%s'
            '<button type="button" class="rb" aria-label="はじめの向きに戻す">%s</button></div>') % (
        img, '<span class="hint">%s指で回す・2本指で大きく</span>' % ic('hand') if hint else '', extra, ic('rot'))

def mine_card():
    return ('<section class="card mine"><div><b class="num n">3</b><span class="u">回</span><small>この機種に乗った</small></div>'
            '<p>最後は 11月15日 NH 241 羽田→福岡（JA873A）。フライトの記録の機材から数えます。</p></section>')

# ── 入口 ──
def p_e1():
    th = ''.join('<img src="img/th-%s.png" alt="" style="left:%dpx;top:%dpx">' % (t, x, y) for t, x, y in [('DH8D', 0, 0), ('A388', 18, 4), ('B789', 10, 12)][-1:])
    body = (top('機体図鑑', '図鑑')
            + '<div class="book-head"><h2>機体図鑑（特別塗装機）</h2><span class="p">6 / 38</span></div>'
            + '<button type="button" class="ent"><span class="tx"><b>機種を3Dで見る</b><small>23機種・回して、寸法と会社の色を見る</small></span>'
              '<span class="th">%s</span>%s</button>' % (th, ic('chev', 'ic chev'))
            + '<div class="lvtabs" role="group"><button class="chip" aria-pressed="true">すべて</button><button class="chip" aria-pressed="false">乗った</button><button class="chip" aria-pressed="false">見た</button><button class="chip" aria-pressed="false">まだ</button></div>'
            + '<div class="lvgrid">'
            + '<button type="button" class="lvcard"><span class="ty">A350-900</span><img src="img/cd-A359-JAL.png" alt=""><b>JA01XJ</b><span class="nm">★ 特別塗装（見本）</span><small>JAL・乗った・11/15</small></button>'
            + '<button type="button" class="lvcard"><span class="ty">787-9</span><img src="img/cd-B789-ANA.png" alt=""><b>JA8XXA</b><span class="nm">★ 特別塗装（見本2）</span><small>ANA・見た・11/22 羽田</small></button>'
            + '<button type="button" class="lvcard no"><span class="ty">767-300ER</span><img src="img/cd-B763-ANA.png" alt=""><b>JA8XXB</b><span class="nm">★ 特別塗装（見本3）</span><small>まだ</small></button>'
            + '<button type="button" class="lvcard no"><span class="ty">737-800</span><img src="img/cd-B738-JAL.png" alt=""><b>JA8XXC</b><span class="nm">★ 特別塗装（見本4）</span><small>まだ</small></button>'
            + '</div><p class="note">カードの絵は、その機種の3D を会社の色で塗った止まった絵（塗装の絵柄ではありません）。押すと今までどおり機体の1日へ。3D はそこから開きます。まだの機体は灰色。</p>')
    return body, 'book'

def p_e2():
    body = (top('機体の1日')
            + '<form class="plsearch"><input value="JA01XJ" aria-label="登録記号"><button type="button">探す</button></form>'
            + '<section class="card regc"><div class="row"><span><span class="rn">JA01XJ</span><span class="sub">A350-900・★特別塗装（見本）</span></span>'
              '<span class="mini"><img src="img/mini-A359-JAL.png" alt=""></span></div>'
              '<button type="button" class="go3d"><span>%sA350-900 を3Dで見る</span><small>%s %s</small></button></section>' % (ic('cube'), mb('A359'), ic('chev'))
            + '<div class="seg" role="group"><button type="button" aria-pressed="true">今日</button><button type="button" aria-pressed="false">1週間</button></div>'
            + '<div class="rsec"><b>今日</b><span>12月1日（火）</span></div>'
            + '<ul class="card tl"><li><span class="t">06:35</span><span class="i"><b>JL 301</b><small>羽田 → 福岡</small></span><span class="g">飛んだ</span></li>'
              '<li><span class="t">09:10</span><span class="i"><b>JL 306</b><small>福岡 → 羽田</small></span><span class="g">飛んだ</span></li>'
              '<li><span class="t">11:30</span><span class="i"><b>JL 907</b><small>羽田 → 那覇</small></span><span class="g">飛行中</span></li></ul>'
            + '<p class="note">入口は上のカードの中の1行だけ（案A・案B 共通）。押したときだけその機種の3D を読む（決定事項【12/1】）。機種が23機種にないときは、この行を出さない。</p>')
    return body, ''

def p_k1():
    jp = [t for t in TYPES if TYPES[t]['区分'] == '日本の航空会社']
    fo = [t for t in TYPES if TYPES[t]['区分'] != '日本の航空会社']
    got = {'B789', 'A359', 'B738', 'B763', 'DH8D'}
    tile = lambda t: ('<button type="button" class="tile">%s<img src="img/th-%s.png" alt=""><b>%s</b><small>%s</small>'
                      '<span class="len">全長 <span class="num">%s</span><span class="u">m</span></span></button>') % (
        '<span class="got">乗った</span>' if t in got else '', t, short(t), maker(t), f1(TYPES[t]['全長 (m)']))
    body = (top('機種の3D', '図鑑')
            + '<p class="lead" style="margin-top:6px">押すと回して見られます。読むのは開いた機種だけ（1機種 約0.3〜0.6MB）。</p>'
            + '<div class="lvtabs" role="group"><button class="chip" aria-pressed="true">すべて</button><button class="chip" aria-pressed="false">乗った機種</button></div>'
            + '<div class="hd"><b>日本の航空会社の機種</b><span>%d機種</span></div><div class="tgrid">%s</div>' % (len(jp), ''.join(tile(t) for t in jp))
            + '<div class="hd"><b>海外の航空会社の機種</b><span>%d機種</span></div><div class="tgrid">%s</div>' % (len(fo), ''.join(tile(t) for t in fo))
            + '<p class="note">「乗った」はフライトの記録の機材から。並びは大きい順でなく、よく見る順（仮）。</p>')
    return body, 'book'

# ── 案A 展示台 ──
SRC_B789 = lambda k: 'img/st-B789-%s.png' % k if k in ('ANA', 'JAL', 'none') else ''
def p_a0():
    ld = ('<div class="ld"><div class="sil skel"></div><b>787-9 を読み込んでいます</b><small>0.2 / %s</small><div class="bar"><i></i></div></div>' % mb('B789').replace('約', ''))
    body = top('787-9', '図鑑') + '<div class="stage">%s</div>' % ld + spec_card('B789', 'ANA', None)
    return body, ''
def p_a1():
    return top('787-9', '図鑑') + stage('st-B789-ANA') + spec_card('B789', 'ANA', SRC_B789) + mine_card(), ''
def p_a2():
    v = TYPES['B789']
    doors = len(v['ドア位置 機首から (m)'].split(','))
    kv = [('胴体の幅', '<span class="num">%s</span><span class="u">m</span>' % f1(v['胴体幅 (m)'])),
          ('前輪から主脚まで', '<span class="num">%s</span><span class="u">m</span>' % f1(v['ホイールベース (m)'])),
          ('エンジンの直径', '<span class="num">%s</span><span class="u">m</span>' % f1(v['エンジン/プロペラ径 (m)'])),
          ('主翼の後退角', '<span class="num">%d</span><span class="u">°</span>' % v['前縁後退角 (°)']),
          ('主翼の付け根', '機首から <span class="num">%s</span><span class="u">m</span>' % f1(v['主翼前縁の付け根 機首から (m)'])),
          ('翼の先', v['翼端']), ('乗り降りのドア', '片側 <span class="num">%d</span><span class="u">か所</span>' % doors),
          ('エンジン', v['エンジン']), ('メーカー', v['メーカー'])]
    body = (top('787-9', '図鑑') + stage('st-B789-ANA-r', hint=False)
            + '<section class="card sp"><h2>くわしい寸法</h2><span class="mk">Boeing 787-9</span>%s<ul class="kv">%s</ul>'
              '<p class="note">%s</p></section>' % (dims3('B789'), ''.join('<li><span>%s</span><b>%s</b></li>' % x for x in kv), PL['注'].replace('注：', '')))
    return body, ''
def p_a3():
    return top('787-9', '図鑑') + stage('st-B789-JAL') + spec_card('B789', 'JAL', SRC_B789) + mine_card(), ''
def p_a4():
    return (top('Dash 8-400', '図鑑') + stage('st-DH8D-ANA') + spec_card('DH8D', 'ANA', None)
            + '<p class="note">プロペラの機種も同じ形。運航例の会社が「ANAウイングス」なら ANA の色にまとめる（仮）。</p>'), ''

# ── 案B 寸法の線 ──
def vseg(cur):
    return '<div class="vseg" role="group" aria-label="見る向き">%s</div>' % ''.join(
        '<button type="button" aria-pressed="%s">%s</button>' % ('true' if k == cur else 'false', k) for k in ['回す', '横', '上', '前', '比べる'])
def dimlayer(name, specs):
    (x0, y0, x1, y1), _ = alpha_box(name)
    lines, labels = [], []
    for kind, label, val in specs:
        if kind == 'h-below':
            y = y1 + 24; lines += [(x0, y, x1, y), (x0, y - 7, x0, y + 7), (x1, y - 7, x1, y + 7), (x0, y1 + 4, x0, y, 'g'), (x1, y1 + 4, x1, y, 'g')]
            labels.append(((x0 + x1) / 2, y, label, val))
        if kind == 'v-right':
            x = x1 + 22; lines += [(x, y0, x, y1), (x - 7, y0, x + 7, y0), (x - 7, y1, x + 7, y1), (x1 - 40, y0, x, y0, 'g'), (x1 - 10, y1, x, y1, 'g')]
            labels.append((x - 52, y0 - 18, label, val))
        if kind == 'v-left':
            x = x0 - 16; lines += [(x, y0, x, y1), (x - 7, y0, x + 7, y0), (x - 7, y1, x + 7, y1)]
            labels.append((max(x, 52), (y0 + y1) / 2, label, val))
    svg = '<svg class="dm" viewBox="0 0 358 300" aria-hidden="true">%s</svg>' % ''.join(
        '<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f"%s/>' % (l[0], l[1], l[2], l[3], ' class="g"' if len(l) > 4 else '') for l in lines)
    lab = ''.join('<span class="dl" style="left:%.0fpx;top:%.0fpx"><small>%s</small><b class="num">%s</b><span class="u">m</span></span>' % (x, y, a, b) for x, y, a, b in labels)
    return svg + lab
def dvbox(img_html):
    return '<div class="dv"><div class="in">%s</div></div>' % img_html
def bottom_b(t, cur):
    return ('<section class="card sp" style="margin-top:8px"><h2>Boeing 787-9</h2><span class="mk">%s・%s</span>'
            '<div class="lbl">会社の色</div>%s%s</section>') % (TYPES[t]['メーカー'], TYPES[t]['エンジン'], chips(t, cur), NOTE_COL)
def p_b1():
    v = TYPES['B789']
    lay = dimlayer('dv-B789-side', [('h-below', '全長', f1(v['全長 (m)'])), ('v-right', '全高', f1(v['全高 (m)']))])
    return top('787-9', '図鑑') + vseg('横') + dvbox('<img src="img/dv-B789-side.png" alt="横から">' + lay) + bottom_b('B789', 'ANA'), ''
def p_b2():
    v = TYPES['B789']
    lay = dimlayer('dv-B789-top', [('h-below', '全長', f1(v['全長 (m)'])), ('v-left', '全幅', f1(v['全幅 (m)']))])
    return top('787-9', '図鑑') + vseg('上') + dvbox('<img src="img/dv-B789-top.png" alt="上から">' + lay) + bottom_b('B789', 'ANA'), ''
def p_b3():
    a, b = TYPES['B789'], TYPES['B738']
    body = (top('787-9', '図鑑') + vseg('比べる')
            + dvbox('<img class="cmpimg" src="img/cmp-B789-ANA.png" alt="787-9"><img class="cmpimg b" src="img/cmp-B738-none.png" alt="737-800">')
            + '<section class="card sp" style="margin-top:8px"><h2 style="font-size:18px">737-800 と比べる（同じ縮尺）</h2>'
              '<div class="lgd"><span><i style="background:#1C4FA0"></i>787-9</span><span><i style="background:#6B7280"></i>737-800</span></div>'
              '<div class="lbl">重ねる機種</div><div class="chips" role="group"><button class="chip" aria-pressed="true"><i style="background:#6B7280"></i>737-800</button>'
              '<button class="chip" aria-pressed="false"><i style="background:#6B7280"></i>A380</button><button class="chip" aria-pressed="false"><i style="background:#6B7280"></i>Dash 8-400</button>'
              '<button class="chip" aria-pressed="false">ほか ›</button></div>'
              '<div class="ratio"><div class="card"><small>長さ</small><b class="num">%.1f</b><span class="u">倍</span></div><div class="card"><small>翼の幅</small><b class="num">%.1f</b><span class="u">倍</span></div></div>'
              '<p class="note">787-9 %s m ／ 737-800 %s m（全長）。数字は本人がくれた寸法の表（公称値の概数）。</p></section>' % (
                  a['全長 (m)'] / b['全長 (m)'], a['全幅 (m)'] / b['全幅 (m)'], f1(a['全長 (m)']), f1(b['全長 (m)'])))
    return body, ''

# ── 案C 機体の1日の中で回す ──
def p_c1():
    v = TYPES['A359']
    body = (top('機体の1日')
            + '<form class="plsearch"><input value="JA01XJ" aria-label="登録記号"><button type="button">探す</button></form>'
            + '<section class="card regc"><span class="rn">JA01XJ</span><span class="sub">A350-900・★特別塗装（見本）</span>'
              '<div class="box3"><img src="img/in-A359-JAL.png" alt="A350-900 の3D"><button type="button" class="ex" aria-label="大きく">%s</button><span class="hint">%s指で回す</span></div>'
              '<div class="mini3"><div><small>全長</small><b class="num">%s</b><span class="u">m</span></div><div><small>全幅</small><b class="num">%s</b><span class="u">m</span></div><div><small>全高</small><b class="num">%s</b><span class="u">m</span></div></div>'
              '<p class="note" style="margin-top:8px">JAL の色で塗っています（この機体の会社）。ロゴと特別塗装の絵柄は描いていません。</p></section>' % (
                  ic('expand'), ic('hand'), f1(v['全長 (m)']), f1(v['全幅 (m)']), f1(v['全高 (m)']))
            + '<div class="seg" role="group"><button type="button" aria-pressed="true">今日</button><button type="button" aria-pressed="false">1週間</button></div>'
            + '<div class="rsec"><b>今日</b><span>12月1日（火）</span></div>'
            + '<ul class="card tl"><li><span class="t">06:35</span><span class="i"><b>JL 301</b><small>羽田 → 福岡</small></span><span class="g">飛んだ</span></li>'
              '<li><span class="t">11:30</span><span class="i"><b>JL 907</b><small>羽田 → 那覇</small></span><span class="g">飛行中</span></li></ul>'
            + '<p class="note">開いたときは止まった絵（約20KB）。カードの中を触ったときにだけ3D を読み、その場で回る。⤢ で案A の全画面へ。色の切り替えは全画面だけ。</p>')
    return body, ''

# ── 触って試せる（本物の3D）──
def p_p1():
    core = open(os.path.join(SCRATCH, 'viewer-core.min.js'), encoding='utf-8').read() if SCRATCH else ''
    glb = base64.b64encode(open(os.path.join(SCRATCH, 'glb', 'B789.glb'), 'rb').read()).decode() if SCRATCH else ''
    live = r'''<script>%s</script><script>
(function(){
  var cv = document.getElementById('cv'), V = makeViewer(cv, {az:.78, el:.24});
  var bin = atob('%s'), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  V.load(u.buffer).then(function(){ V.paint('#1C4FA0'); document.getElementById('ldmsg').hidden = true; });
  window.__paint = function(h){ V.paint(h); };
  var drag = null, pts = new Map(), pinch = 0;
  cv.addEventListener('pointerdown', function(e){ cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); drag = [e.clientX, e.clientY]; });
  cv.addEventListener('pointermove', function(e){
    if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 2) { var a = [...pts.values()], d = Math.hypot(a[0][0]-a[1][0], a[0][1]-a[1][1]); if (pinch) V.st.zoom = Math.min(2.6, Math.max(.7, V.st.zoom * d / pinch)); pinch = d; V.render(); return; }
    V.st.az -= (e.clientX - drag[0]) * 0.012; V.st.el = Math.min(1.2, Math.max(-.15, V.st.el + (e.clientY - drag[1]) * 0.008)); drag = [e.clientX, e.clientY]; V.render();
  });
  var up = function(e){ pts.delete(e.pointerId); if (pts.size < 2) pinch = 0; }; cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
  cv.addEventListener('wheel', function(e){ e.preventDefault(); V.st.zoom = Math.min(2.6, Math.max(.7, V.st.zoom * (e.deltaY < 0 ? 1.08 : .93))); V.render(); }, {passive:false});
  document.querySelector('.rb').addEventListener('click', function(){ V.st.az = .78; V.st.el = .24; V.st.zoom = 1; V.render(); });
  addEventListener('resize', function(){ V.resize(); V.render(); });
})();
</script>''' % (core, glb)
    st = ('<div class="stage"><canvas id="cv" aria-label="787-9 の3D。指で回す"></canvas><div class="ld" id="ldmsg"><b>読み込んでいます</b></div>'
          '<span class="hint">%s指で回す・2本指で大きく</span><button type="button" class="rb" aria-label="はじめの向きに戻す">%s</button></div>') % (ic('hand'), ic('rot'))
    body = top('787-9', '図鑑') + st + spec_card('B789', 'ANA', None, more=False) + '<p class="note">このページだけは本物の3D（本人がくれた 787-9 の glb をそのまま埋め込み）。ドラッグで回し、ホイールか2本指で大きくできます。色のピルで塗り替わります。</p>'
    return body + live, ''

def page(name, title, fn, desc):
    body, cur = fn()
    html = ('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<title>%s｜機種の3D</title><meta name="description" content="%s"><style>%s%s</style></head>'
            '<body class="%s">%s%s<script>%s</script></body></html>'
            % (title, desc, CSS, PAGE_CSS, 'wt' if cur else '', body, tabbar(cur), JS))
    open(os.path.join(OUT, name + '.html'), 'w', encoding='utf-8').write(html)

SCREENS = [
 ('e1-zukan', '入口1 機体図鑑（特別塗装機）', p_e1, '図鑑の頭に「機種を3Dで見る（23機種）」の入口。機体のカードにその機種の止まった絵（会社の色）'),
 ('e2-day', '入口2 機体の1日', p_e2, '機体の1日の上のカードに小さな絵と「A350-900 を3Dで見る（約0.5MB）」の1行。押したときだけ読む'),
 ('k1-list', '機種の一覧（23機種）', p_k1, '日本の会社の機種と海外の会社の機種に分けた2列のタイル。全長と「乗った」の札'),
 ('a0-load', '案A 読み込み中', p_a0, '寸法は先に出し、絵の所だけ骨組みと読み込みの帯'),
 ('a1-stage', '案A 展示台（おすすめ）', p_a1, '上に大きく機体、下のカードに全長・全幅・全高と会社の色のピル。この機種に乗った回数'),
 ('a3-color', '案A 色を JAL に', p_a3, '会社の色のピルを押すと尾翼と線の色が変わる。ピルは「日本での運航例」の会社と「色なし」'),
 ('a2-spec', '案A くわしい寸法', p_a2, '胴体の幅・前輪から主脚まで・エンジンの直径・後退角・ドアなど。後ろから見た向き'),
 ('a4-prop', '案A プロペラの機種', p_a4, 'Dash 8-400。どの機種も同じ形'),
 ('b1-side', '案B 寸法の線（横から）', p_b1, '向きのピル「回す・横・上・前・比べる」。横からは全長と全高の線を機体の上に重ねる'),
 ('b2-top', '案B 寸法の線（上から）', p_b2, '上からは全長と全幅'),
 ('b3-compare', '案B 大きさを比べる', p_b3, '同じ縮尺で上から重ねる。737-800・A380・Dash 8-400 など'),
 ('c1-inline', '案C 機体の1日の中で回す', p_c1, '機体の1日の上のカードの中で回す。全画面にしないので手早い。色はその機体の会社だけ'),
 ('p1-touch', '触って試せる（本物の3D）', p_p1, '787-9 の glb を埋め込んだ案A。ドラッグで回し、色のピルで塗り替わる'),
]
if not SCRATCH: SCREENS = [s for s in SCREENS if s[0] != 'p1-touch']
for s in SCREENS:
    page(s[0], s[1], s[2], s[3])
json.dump([[s[0], s[1], s[3]] for s in SCREENS], open(HERE + '/screens.json', 'w'), ensure_ascii=False, indent=1)
print('組み立て', len(SCREENS), '画面')
