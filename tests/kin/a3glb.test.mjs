// 羽田の3D の機体の形（本人がくれた glb 23機種・12/1 checkin/a3-planes-glb）を読む部品の単体テスト。ブラウザも three.js も使わない
//   node tests/kin/a3glb.test.mjs   （src/index.html の /*@A3_GLB@*/〜/*@A3_GLB_END@*/ だけを取り出して動かす。meshopt の部品は作業用フォルダか CDN から）
import { readFileSync, existsSync, writeFileSync, mkdirSync } from "node:fs";
const ROOT = new URL("../../", import.meta.url);
const src = readFileSync(new URL("src/index.html", ROOT), "utf8");
const m = src.match(/\/\*@A3_GLB@\*\/([\s\S]*?)\/\*@A3_GLB_END@\*\//);
if (!m) { console.log("NG  A3_GLB のかたまりが見つからない"); process.exit(1); }
const G = new Function(m[1] + "\nreturn A3GLB;")();
const fails = [];
const check = (name, ok, detail = "") => { console.log((ok ? "OK  " : "NG  ") + name + (detail !== "" ? "  " + JSON.stringify(detail) : "")); if (!ok) fails.push(name); };
// 機種の当てはめ
const cases = { B789: "B789", B788: "B788", B78X: "B78X", B773: "B77W", B77W: "B77W", B77L: "B772", B772: "B772", B762: "B763", B764: "B763", B763: "B763", B744: "B744", B748: "B748", B737: "B738", B739: "B738", B38M: "B38M", B39M: "B38M",
  A320: "A20N", A319: "A20N", A20N: "A20N", A321: "A21N", A21N: "A21N", A332: "A333", A333: "A333", A339: "A339", A359: "A359", A35K: "A35K", A388: "A388", BCS1: "BCS3", E170: "E170", E75L: "E170", E190: "E190", E195: "E190", AT45: "AT46", AT76: "AT76", DH8D: "DH8D", DH8C: "DH8D" };
const bad = Object.entries(cases).filter(([t, c]) => G.code(t) !== c).map(([t, c]) => [t, G.code(t), c]);
check("機種の当てはめ（近い機種へ）", bad.length === 0, bad);
check("A340・CRJ は null（手作りの形）・分からない細い胴のジェットは B738", G.code("A346", "q") === null && G.code("CRJ7", "r") === null && G.code("", "n") === "B738" && G.code("ZZZZ", "n") === "B738");
check("23機種とも表にある", G.CODES.length === 23 && G.CODES.every((c) => G.code(c) === c));
// glb を読む（meshopt の部品があれば23機種とも）
const BASE = process.env.SORAMEMO_TEST_WORK || "/tmp/soramemo-e2e", MO = BASE + "/meshopt_decoder-0.160.0.module.js";
if (!existsSync(MO)) { try { const r = await fetch("https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js"); if (r.ok) { mkdirSync(BASE, { recursive: true }); writeFileSync(MO, await r.text()); } } catch (e) {} }
if (!existsSync(MO)) { console.log("meshopt の部品がないので glb を読むところは飛ばす"); }
else {
  const { MeshoptDecoder: dec } = await import(MO); await dec.ready;
  const meta = JSON.parse(readFileSync(new URL("web/3d/planes/planes.json", ROOT), "utf8"))["機種"];
  const res = [];
  for (const c of G.CODES) {
    const b = readFileSync(new URL(`web/3d/planes/lo/${c}.glb`, ROOT)), d = G.parse(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), dec);
    const L = d.box.max[0] - d.box.min[0], S = d.box.max[2] - d.box.min[2], H = d.box.max[1] - d.box.min[1], mt = meta[c];
    res.push({ c, L: +L.toFixed(1), S: +S.toFixed(1), H: +H.toFixed(1), tri: Math.round(d.tri), acc: d.parts.filter((p) => G.isAcc(d.mats[p.mat])).length, gear: d.parts.filter((p) => G.isGear(d.mats[p.mat])).length, mL: mt["全長 (m)"], mS: mt["全幅 (m)"] });
  }
  const off = res.filter((r) => Math.abs(r.L - r.mL) / r.mL > .1 || Math.abs(r.S - r.mS) / r.mS > .1);
  check("23機種とも読める・長さと翼幅は表の公称値と10%以内（E170・E190 の形は約9%長い。画面では機種の長さに合わせる）（機首 +X・右の翼 +Z）", res.length === 23 && off.length === 0, off);
  check("23機種とも会社の色に塗り替える部品（尾翼と線）がある", res.every((r) => r.acc >= 1), res.filter((r) => !r.acc).map((r) => r.c));
  check("23機種とも脚の部品（しまう所）がある", res.every((r) => r.gear >= 1), res.filter((r) => !r.gear).map((r) => r.c));
  check("1機種の三角形は6万まで（空港の3D用の軽い版）", res.every((r) => r.tri < 60000), res.map((r) => r.c + ":" + r.tri).join(" "));
}
console.log(fails.length ? "errors " + JSON.stringify(fails) : "全部成功");
process.exit(fails.length ? 1 : 0);
