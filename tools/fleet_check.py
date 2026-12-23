#!/usr/bin/env python3
"""JAL と ANA の全機体の一覧（data/fleet_jal_ana.json）を、位置の記録と見比べる。読むだけで、一覧は書き換えない。

  python3 tools/fleet_check.py            足りない機体・飛んでいない機体を出す（600機ほどを1機ずつ聞くので、10分ほどかかる）
  python3 tools/fleet_check.py --listed   一覧にある機体だけ見る

見るもの：
  ・候補の登録記号と機種 … tar1090-db（https://github.com/wiedehopf/tar1090-db の csv）。候補を出すためだけに使う
  ・飛んでいるか・どの会社の便か … そらメモの全機の記録（reg_history・過去30日。adsb.lol・ODbL）
出たものは、そのまま足さない／消さない。会社の発表や報道で確かめてから data/fleet_jal_ana.json を直し、asof をその日にして node tools/build.mjs。
  ・「30日飛んでいない」は整備中のこともある。退役の報道・国交省の登録の抹消を確かめてから消す
  ・スプリング・ジャパン（JA01GR〜）は JAL の便名でも飛ぶが、この一覧には入れていない（ZIPAIR・Peach も）
"""
import collections, gzip, json, os, re, sys, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = open(os.path.join(ROOT, "web", "config.js"), encoding="utf-8").read()
URL = re.search(r'supabaseUrl: "([^"]+)"', CFG)[1]; KEY = re.search(r'supabaseAnonKey: "([^"]+)"', CFG)[1]   # 公開してよい鍵（anon）
TYPES = set("B738 B38M B763 B762 B772 B77L B773 B77W B788 B789 B78X A320 A20N A321 A21N A359 A35K A388 E170 E190 E290 AT45 AT46 AT75 AT76 DH8C DH8D".split())
GROUP = {"JAL", "JTA", "JLJ", "JAC", "NTH", "RAC", "ANA", "AKX", "NCA"}
norm = lambda r: re.sub(r"^JA-", "JA", r)

def history(reg):
    req = urllib.request.Request(URL + "/rest/v1/rpc/reg_history", json.dumps({"p_reg": reg, "p_days": 30}).encode(),
                                 {"apikey": KEY, "Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r: return json.load(r) or []
        except OSError:
            if i == 2: raise
            time.sleep(2 * (i + 1))

def main():
    d = json.load(open(os.path.join(ROOT, "data", "fleet_jal_ana.json"), encoding="utf-8"))
    raw = d["raw"]; listed = {r: k for k in d["list"] for r in k["regs"]}
    cand = {raw.get(r, r): k["ty"] for r, k in listed.items()}
    if "--listed" not in sys.argv:
        with urllib.request.urlopen("https://raw.githubusercontent.com/wiedehopf/tar1090-db/csv/aircraft.csv.gz", timeout=60) as r: body = r.read()
        for line in gzip.decompress(body).decode("utf-8", "replace").splitlines():
            p = line.split(";")
            if len(p) > 2 and re.fullmatch(r"JA-?[0-9A-Z]{3,4}", p[1]) and p[2] in TYPES: cand.setdefault(p[1], p[2])
    idle, new, wrong, bad = [], [], [], []
    for reg, ty in sorted(cand.items()):
        try: legs = history(reg)
        except OSError as e: bad.append(f"{reg} {e}"); continue
        time.sleep(.1)
        cs = collections.Counter((x.get("callsign") or "")[:3] for x in legs); top = cs.most_common(1)[0][0] if cs else ""
        types = collections.Counter(x["type"] for x in legs if x.get("type")); seen = types.most_common(1)[0][0] if types else ""
        k = listed.get(norm(reg))
        if k:
            if not legs: idle.append(f"{norm(reg)}（{k['co']} {k['ty']}）")
            elif seen and seen != k["ty"]: wrong.append(f"{norm(reg)}：一覧は {k['ty']}・記録は {seen}")
        elif top in GROUP: new.append(f"{norm(reg)} {seen or ty} {dict(cs.most_common(3))}")
    for t, l in (("一覧にあるが、30日飛んでいない（整備中か退役か確かめる）", idle), ("一覧にないが、グループの便で飛んでいる", new), ("機種が違う", wrong), ("読めなかった", bad)):
        print(f"\n■ {t}：{len(l)}機"); print("\n".join("  " + x for x in l))
    print(f"\n一覧は {d['asof']} 時点・{len(listed)}機")

if __name__ == "__main__": main()
