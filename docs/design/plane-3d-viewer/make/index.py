# -*- coding: utf-8 -*-
# 一覧ページ（index.html）を作る。画像は同じフォルダの png/ を使う（外部の読み込みなし）
import os, json
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
CSS = open(HERE + '/base.css', encoding='utf-8').read()
SCREENS = json.load(open(HERE + '/screens.json', encoding='utf-8'))
M = json.load(open(HERE + '/measure.json', encoding='utf-8'))
tot = {k: sum(len(v.get(k, [])) for v in M['measure'].values()) for k in ['small', 'tap', 'over', 'cut']}
rm = sum(v.get('running', 0) for k, v in M['measure'].items() if k.endswith('-rm'))
cards = []
for name, title, desc in SCREENS:
    cards.append('<article class="card it"><h2>%s</h2><p class="lead">%s</p><div class="sh2"><a href="%s.html"><img src="png/%s.png" alt="%s 昼"></a><a href="%s.html?n=1"><img src="png/%s-n.png" alt="%s 夜"></a></div>'
                 '<p class="lk"><a class="pill" href="%s.html">開く</a><a class="pill" href="%s.html?n=1">夜</a></p></article>' % (title, desc, name, name, title, name, name, title, name, name))
html = '''<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>機種の3D｜画面案</title><style>%s
body{max-width:860px;padding:24px 16px 60px}
h1{font-size:24px;margin-bottom:6px}
.intro{font-size:14px;color:var(--ink);line-height:1.8}
.warn{margin:14px 0;padding:14px 16px;border-radius:16px;background:#FFF7E6;color:#7A4B00;font-size:13px;line-height:1.7}
.it{margin-top:18px}.it h2{font-size:18px}
.sh2{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:10px;align-items:start}
.sh2 img{width:100%%;border-radius:14px;box-shadow:var(--shadow)}
.lk{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.lk .pill{text-decoration:none;font-size:13px}
table{width:100%%;border-collapse:separate;border-spacing:0 6px;font-size:13px;margin-top:8px}
td,th{padding:8px 10px;text-align:left;vertical-align:top;background:var(--card)}
th{color:var(--sub);font-weight:700;background:transparent}
td:first-child{border-radius:12px 0 0 12px;font-weight:800;color:var(--strong);white-space:nowrap}
td:last-child{border-radius:0 12px 12px 0}
</style></head><body>
<h1>機種の3D（画面案）</h1>
<p class="intro">本人がくれた23機種の3D（assets/planes-3d の hi）を、図鑑で回して見る画面の案です。機体の絵は本物の glb を three.js で描いた絵で、尾翼と胴体の線の色だけを会社ごとに塗り分けています（ロゴは描いていません）。寸法は planes.json のまま。「触って試せる」のページだけは本物の3D が動きます。</p>
<p class="warn"><b>画面案です。アプリには入れていません。</b>入口は図鑑の頭の「機種を3Dで見る」と、機体の1日の上のカードの1行。図鑑のカードを押すと今までどおり機体の1日へ（12/1 の決定）。会社の色は仮の色です。</p>
<table><tr><th></th><th>案A 展示台（おすすめ）</th><th>案B 寸法の線</th><th>案C 機体の1日の中で</th></tr>
<tr><td>見え方</td><td>全画面の上に大きく、下のカードに大きな数字3つ</td><td>横・上・前から寸法の線を重ねる。同じ縮尺で比べられる</td><td>上のカードの中で回す。全画面にしない</td></tr>
<tr><td>寸法</td><td>数字のカード＋「くわしい寸法」</td><td>機体の上に線と数字（いちばん分かりやすい）</td><td>小さな数字3つだけ</td></tr>
<tr><td>色の切り替え</td><td>ピル（色なし＋運航例の会社）</td><td>ピル</td><td>その機体の会社の色だけ</td></tr>
<tr><td>作る手間</td><td>少ない（羽田の3D の読み込みを使える）</td><td>中くらい（向きごとのカメラと線の計算）</td><td>少ないが、機体の1日が重くなる</td></tr></table>
%s
<p style="margin-top:18px;font-size:12px;color:var(--mute)">測った値（390×844・375×667・夜）：12px 未満 %d・44 未満のボタン %d・はみ出し %d・字の切れ %d・エラー %d・動きを減らす設定で動くもの %d。全体の写真は png/*-full.png。作り方：make/render.py（機体の絵）→ make/build.py → make/shoot.py → make/index.py</p>
</body></html>''' % (CSS, ''.join(cards), tot['small'], tot['tap'], tot['over'], tot['cut'], len(M['errors']), rm)
open(os.path.join(OUT, 'index.html'), 'w', encoding='utf-8').write(html)
print('一覧を作った')
