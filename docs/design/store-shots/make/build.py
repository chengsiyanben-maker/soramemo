# ストアの紹介画像（6.9 インチ 1320×2868）の HTML を作る。raw/ の画面（capture.js で撮ったもの）を枠に入れる。
# 使い方：python3 docs/design/store-shots/make/build.py
import os, html
D = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOTS = [
  # 名前, 画面, 見出し（2行）, 小さい文, 地の色。並びはストアに出す順（12/10 1.0.1：掲載の改善案の7枚の順）
  ("S1-checkin", "01-home",    ["空港に着いたら、", "印をもらう"],     "位置で判定。全国86の空港",           "light"),
  ("S3-flight",  "03-flight",  ["乗った便が、", "旅の記録に"],        "距離と空の上の時間も自動で",         "light"),
  ("S2-board",   "02-board",   ["空港のいまを、", "時刻表で"],        "遅れ・欠航とその理由も",             "navy"),
  ("S6-shugyo",  "06-shugyo",  ["修行の進み具合も、", "ひと目で"],     "今年のポイントと、届く見込み（推定）", "light"),
  ("S7-hnd3d",   "07-hnd3d",   ["羽田のいまを、", "3Dで"],            "飛んでいる機体の位置（推定）",       "navy"),
  ("S4-zukan",   "04-zukan",   ["集めた空港を、", "図鑑に"],          "全国86の空港。地方ごとに",           "light"),
  ("S5-plane3d", "05-plane3d", ["機種を3Dで、", "回して見る"],        "23機種。全長・全幅も",               "navy"),
]
NOTE = "非公式アプリです。航空会社・空港とは関係ありません。画面の記録は見本です。"
CSS = """
:root{--u:calc(min(100vw,1320px)/1320);
 --gothic:"Hiragino Sans","Hiragino Kaku Gothic ProN","Noto Sans JP","Noto Sans CJK JP","Yu Gothic UI",system-ui,sans-serif}
*{box-sizing:border-box}html,body{margin:0;background:#D9DEE5}
.c{position:relative;width:calc(1320*var(--u));height:calc(2868*var(--u));margin:0 auto;overflow:hidden;font-family:var(--gothic)}
.c.light{background:#EEF1F5;--t:#1F2937;--s:#6B7280;--n:#8A93A1;--acc:#C8102E}
.c.navy{background:#0F1B2D;--t:#F3F4F6;--s:#A7B0BC;--n:#8C97A6;--acc:#E7C873}
.h{position:absolute;left:calc(110*var(--u));right:calc(110*var(--u));top:calc(190*var(--u))}
.bar{width:calc(72*var(--u));height:calc(10*var(--u));border-radius:999px;background:var(--acc);margin-bottom:calc(44*var(--u))}
h1{margin:0;color:var(--t);font-weight:800;font-size:calc(104*var(--u));line-height:1.22;letter-spacing:.01em}
p{margin:calc(30*var(--u)) 0 0;color:var(--s);font-weight:600;font-size:calc(46*var(--u));line-height:1.4}
.ph{position:absolute;left:50%;transform:translateX(-50%);top:calc(640*var(--u));width:calc(950*var(--u));height:calc(2064*var(--u));
 border-radius:calc(84*var(--u));background:#111827;padding:calc(16*var(--u));
 box-shadow:0 calc(40*var(--u)) calc(90*var(--u)) calc(-30*var(--u)) rgba(15,27,45,.45)}
.navy .ph{background:#2B3B57}
.ph img{display:block;width:100%;height:100%;border-radius:calc(68*var(--u));object-fit:cover}
.n{position:absolute;left:0;right:0;bottom:calc(84*var(--u));text-align:center;color:var(--n);font-size:calc(30*var(--u));font-weight:600}
"""
def page(name, raw, h, sub, tone, i):
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ストアの紹介画像 {i}｜そらメモ</title><style>{CSS}</style></head><body>
<div class="c {tone}"><div class="h"><div class="bar"></div><h1>{html.escape(h[0])}<br>{html.escape(h[1])}</h1><p>{html.escape(sub)}</p></div>
<div class="ph"><img src="raw/{raw}.png" alt="{html.escape(h[0]+h[1])}の画面"></div>
<div class="n">{NOTE}</div></div></body></html>"""
for i,(name,raw,h,sub,tone) in enumerate(SHOTS,1):
    open(os.path.join(D,f"{name}.html"),"w").write(page(name,raw,h,sub,tone,i))
cards = "".join(f'<a href="{n}.html"><img src="png/{n}.png" alt=""><b>{i}. {html.escape("".join(h))}</b><small>{"6.9 インチ 1320×2868"}</small></a>' for i,(n,r,h,s,t) in enumerate(SHOTS,1))
open(os.path.join(D,"index.html"),"w").write(f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ストアの紹介画像 一覧｜そらメモ</title><style>
body{{margin:0;background:#EEF1F5;color:#374151;font-family:"Hiragino Sans","Noto Sans JP","Noto Sans CJK JP",system-ui,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:24px 16px 60px}}h1{{font-size:24px;color:#1F2937;margin:8px 0 4px}}
.lead{{font-size:14px;color:#6B7280;margin:0 0 20px;line-height:1.7}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:16px}}
a{{display:block;background:#fff;border-radius:20px;padding:10px;text-decoration:none;box-shadow:0 1px 2px rgba(17,24,39,.04),0 10px 30px -8px rgba(17,24,39,.10)}}
a img{{width:100%;border-radius:12px;display:block}}a b{{display:block;font-size:14px;color:#1F2937;margin:8px 4px 0;line-height:1.4}}
a small{{display:block;font-size:12px;color:#6B7280;margin:2px 4px 4px}}
</style></head><body><main><h1>ストアの紹介画像（iPhone 6.9 インチ）</h1>
<p class="lead">3版（12/10・1.0.1 向け）：掲載の改善案どおり7枚に。並びはストアに出す順（印→日誌→時刻表→修行→羽田の3D→図鑑→機種の3D）。羽田の3D（S7）を新しく撮り、S1・S2 の小さい文を中身の説明に直した。紺の地は3・5・7枚目。</p>
<div class="g">{cards}</div></main></body></html>""")
print("作った", len(SHOTS))
