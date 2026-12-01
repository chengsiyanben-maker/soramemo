# -*- coding: utf-8 -*-
# 機体の3D（assets/planes-3d の hi）を three.js で描いて、画面案に貼る PNG（背景は透明・2倍）を作る。
# 準備：作業用のフォルダに viewer-core.js を esbuild で viewer-core.min.js にし、harness.html と glb/（hi の23機種）を置いて
#       python3 -m http.server 8790 で配る。このファイルは HOST のそのページを開いて撮るだけ。
# 尾翼と線の色の材質（0.84,0.16,0.24）だけを会社の色に塗り替える。ロゴは描かない
import os, json, base64, math
from playwright.sync_api import sync_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(os.path.dirname(HERE), 'img'); os.makedirs(IMG, exist_ok=True)
HOST = os.environ.get('HOST', 'http://localhost:8790/harness.html')
C = json.load(open(HERE + '/colors.json', encoding='utf-8'))
PL = json.load(open(HERE + '/planes.json', encoding='utf-8'))['機種']
col = lambda k: C[k]['hex']
jobs = []
for t in PL:   # 機種の一覧の小さい絵（見本の灰）
    jobs.append(dict(name='th-' + t, t=t, color=col('none'), az=.95, el=.26, w=300, h=170, zoom=1.2))
for t, c in [('A359', 'JAL'), ('B789', 'ANA'), ('B763', 'ANA'), ('B738', 'JAL')]:   # 図鑑のカード
    jobs.append(dict(name='cd-%s-%s' % (t, c), t=t, color=col(c), az=.95, el=.24, w=200, h=110, zoom=1.25, shadow=False))
for c in ['ANA', 'JAL', 'ZIPAIR', 'none']:   # 案A の展示台
    jobs.append(dict(name='st-B789-' + c, t='B789', color=col(c), az=.78, el=.24, w=390, h=330, zoom=1.0))
jobs.append(dict(name='st-B789-ANA-r', t='B789', color=col('ANA'), az=2.5, el=.30, w=390, h=330, zoom=1.0))
for t, c in [('A359', 'JAL'), ('DH8D', 'ANA'), ('B738', 'none')]:
    jobs.append(dict(name='st-%s-%s' % (t, c), t=t, color=col(c), az=.78, el=.24, w=390, h=330, zoom=1.0))
# 案B：横・上・前（ほぼ平行に見えるよう画角を狭く）
for v, az, el in [('side', 0.0, 0.0001), ('top', 0.0, 1.5695), ('front', math.pi / 2, 0.0001)]:
    jobs.append(dict(name='dv-B789-' + v, t='B789', color=col('ANA'), az=az, el=el, w=358, h=300, zoom=.72 if v == 'top' else .82, fov=6, shadow=False, cy=.5))
# 案B：大きさ比べ（同じ縮尺の上から）
for t, c in [('B789', 'ANA'), ('B738', 'none'), ('A388', 'none'), ('DH8D', 'none')]:
    jobs.append(dict(name='cmp-%s-%s' % (t, c), t=t, color=col(c), az=0.0, el=1.5695, w=358, h=300, fov=6, fix=104, shadow=False, cy=.5))
# 案C：機体の1日の上のカードの中・入口の小さな絵
jobs.append(dict(name='in-A359-JAL', t='A359', color=col('JAL'), az=.72, el=.22, w=358, h=210, zoom=1.02))
jobs.append(dict(name='in-A359-JAL-b', t='A359', color=col('JAL'), az=2.4, el=.28, w=358, h=210, zoom=1.02))
jobs.append(dict(name='mini-A359-JAL', t='A359', color=col('JAL'), az=.95, el=.24, w=128, h=76, zoom=1.3, shadow=False))
meta = {}
with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page()
    pg.on('pageerror', lambda e: print('エラー', e))
    pg.goto(HOST)
    for j in sorted(jobs, key=lambda j: j['t']):
        r = pg.evaluate('o => shot(o)', j)
        open(os.path.join(IMG, j['name'] + '.png'), 'wb').write(base64.b64decode(r['url'].split(',')[1]))
        meta[j['name']] = {'rect': [round(v, 1) for v in r['rect']], 'w': j['w'], 'h': j['h'], 'accent': r['acc']}
    br.close()
json.dump(meta, open(HERE + '/render.json', 'w'), ensure_ascii=False, indent=0)
print('描いた', len(jobs), '枚。色を塗れなかった機種：', sorted({k for k, v in meta.items() if not v['accent']}))
