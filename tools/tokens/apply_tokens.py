# 見た目の基準表（12/3 本人 OK・design/tokens #268）を src/index.html の CSS に当てた変換（checkin/tokens で1回だけ流した。記録として残す。もう一度流しても値は変わらない）
import re, sys, json, collections
p = 'src/index.html'; s = open(p, encoding='utf-8').read()
a = s.index('<style>') + len('<style>'); b = s.index('</style>', a)
css = s[a:b]
FS = lambda v: 12 if v <= 12 else 13 if v < 13.75 else 15 if v < 16.5 else 17 if v < 19.5 else 22 if v < 24.5 else 26 if v < 31 else 34 if v < 37 else v
def RAD(v):
    if v in (13, 14): return 12
    if v in (16, 18, 20, 24): return 22
    if v in (26, 30, 32): return 28
    return v
SKIP_FS = re.compile(r'(map|leaflet|hm-|tooltip|svg|\btext\b|tspan|\.bdtt|a3|ap3d|\.p3|#dA3|\.sh6|#dShare|leaflet|\.bdchart|\.chart|\.fch|font-face|@media print)', re.I)
SKIP_RAD = re.compile(r'(\.bdtt|a3|ap3d|\.p3|#dA3|\.sh6|#dShare|leaflet|scd|#dStamp|::-webkit)', re.I)
DARK_SEL = re.compile(r'(data-night|data-palette|dark|board|atc|hero|bdtt|night|a3|ap3d|\.p3|#dA3|\.sh6|#dShare|nav-edge|toast|\.dk)', re.I)
def lum(hexs):
    h = hexs.lstrip('#'); h = ''.join(c*2 for c in h) if len(h) == 3 else h[:6]
    try: r, g, b_ = (int(h[i:i+2], 16) / 255 for i in (0, 2, 4))
    except: return 1
    return 0.2126*r + 0.7152*g + 0.0722*b_
stats = collections.Counter(); log = []
def fix_decls(sel, body, ctx):
    sel_all = ctx + ' ' + sel
    darkbg = any(lum(m) < 0.35 for m in re.findall(r'background(?:-color)?:\s*(#[0-9A-Fa-f]{3,8})', body))
    dark = darkbg or bool(DARK_SEL.search(sel_all))
    def fs(m):
        v = float(m.group(1)); n = FS(v)
        if n != v: stats['fs %g→%g' % (v, n)] += 1
        return 'font-size:%gpx' % n
    if not SKIP_FS.search(sel_all):
        body = re.sub(r'font-size:\s*([0-9.]+)px', fs, body)
        def short(m):
            val = m.group(2)
            val2 = re.sub(r'(?<![\w.])([0-9.]+)px', lambda mm: (lambda v, n: (stats.__setitem__('font %g→%g' % (v, n), stats['font %g→%g' % (v, n)] + 1) if n != v else None) or '%gpx' % n)(float(mm.group(1)), FS(float(mm.group(1)))), val, count=1)
            return m.group(1) + val2
        body = re.sub(r'((?:^|[;\s{])font:\s*)([^;}]*)', short, body)
    if not SKIP_RAD.search(sel_all):
        wm = re.search(r'(?<![-\w])width:\s*([0-9.]+)px', body); hm = re.search(r'(?<![-\w])height:\s*([0-9.]+)px', body)
        def rad(m):
            v = float(m.group(1)); n = RAD(v)
            if wm and hm and float(wm.group(1)) == float(hm.group(1)) and float(wm.group(1)) <= 2*v + 0.5: return m.group(0)   # 丸い物はそのまま
            if hm and float(hm.group(1)) <= 2*v + 0.5: return m.group(0)   # ピルの形（高さの半分以上）はそのまま
            if n != v: stats['rad %g→%g' % (v, n)] += 1
            return 'border-radius:%gpx' % n
        body = re.sub(r'border-radius:\s*([0-9.]+)px(?=\s*[;}]|\s*$)', rad, body)
    if not dark:
        def ring(m):
            stats['ring→--t-line'] += 1; return 'inset 0 0 0 1px var(--t-line)'
        body = re.sub(r'inset 0 0 0 1px rgba\(17,\s*24,\s*39,\s*\.(?:05|06|07|08|1)\)', ring, body)
        def well(m):
            stats['well→--t-well'] += 1; return m.group(1) + 'var(--t-well)'
        body = re.sub(r'(background(?:-color)?:\s*)#(?:EEF0F3|F6F7F9)\b', well, body, flags=re.I)
        def mute(m):
            stats['#9CA3AF字→--t-mute2'] += 1; return m.group(1) + 'var(--t-mute2)'
        body = re.sub(r'((?<![-\w])color:\s*)#9CA3AF\b', mute, body, flags=re.I)
    return body
# ルールを順に（@media の中は1段だけ）
out = []; i = 0; ctx_stack = []
pat = re.compile(r'([^{}]*)\{|\}')
pos = 0; buf = []
def walk(text, ctx):
    res = []; i = 0
    while i < len(text):
        j = text.find('{', i)
        if j < 0: res.append(text[i:]); break
        sel = text[i:j]
        if sel.strip().startswith('@media') or sel.strip().startswith('@supports'):
            # 中かっこの対を探す
            depth = 1; k = j + 1
            while depth: 
                if text[k] == '{': depth += 1
                elif text[k] == '}': depth -= 1
                k += 1
            res.append(sel + '{' + walk(text[j+1:k-1], ctx + ' ' + sel) + '}'); i = k; continue
        if sel.strip().startswith('@keyframes') or sel.strip().startswith('@font-face'):
            depth = 1; k = j + 1
            while depth:
                if text[k] == '{': depth += 1
                elif text[k] == '}': depth -= 1
                k += 1
            res.append(text[i:k]); i = k; continue
        k = text.find('}', j)
        # 注の中の { } は無い前提（/* */ を外しておく）
        res.append(sel + '{' + fix_decls(sel, text[j+1:k], ctx) + '}'); i = k + 1
    return ''.join(res)
# 注（/* */）は中に { } があると困るので、いったん置き換える
comments = []
def keep(m): comments.append(m.group(0)); return '\x00%d\x00' % (len(comments) - 1)
c2 = re.sub(r'/\*.*?\*/', keep, css, flags=re.S)
c3 = walk(c2, '')
c3 = re.sub('\x00(\\d+)\x00', lambda m: comments[int(m.group(1))], c3)
s = s[:a] + c3 + s[b:]
open(p, 'w', encoding='utf-8').write(s)
for k, v in sorted(stats.items()): print(k, v)
