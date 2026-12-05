// 羽田の3D の機体（web/3d/planes/lo/*.glb）の車輪を測って planes.json に書く（12/5 checkin/hnd3d-real）
//   node tools/a3_gear_measure.mjs [--write]
//   gearY＝車輪のいちばん下の高さ（m・glb の原点から。上 +Y）・脚：前輪と主脚（いちばん後ろの車輪）の前後の位置（m・機首 +X）と主脚の左右の幅の半分（m）
//   脚の部品は材質の色で見分ける（A3GLB.isGear と同じ）。前輪＝いちばん前の車輪のかたまり、主脚＝それ以外
import { readFileSync, writeFileSync, existsSync } from "node:fs";
const ROOT = new URL("../", import.meta.url);
const src = readFileSync(new URL("src/index.html", ROOT), "utf8");
const G = new Function(src.match(/\/\*@A3_GLB@\*\/([\s\S]*?)\/\*@A3_GLB_END@\*\//)[1] + "\nreturn A3GLB;")();
const MO = (process.env.SORAMEMO_TEST_WORK || "/tmp/soramemo-e2e") + "/meshopt_decoder-0.160.0.module.js";
if (!existsSync(MO)) { console.log("meshopt の部品がない（tests/kin/a3glb.test.mjs を先に流す）"); process.exit(1); }
const { MeshoptDecoder: dec } = await import(MO); await dec.ready;
const PJ = new URL("web/3d/planes/planes.json", ROOT), J = JSON.parse(readFileSync(PJ, "utf8"));
const deq = (v, ct, norm) => !norm ? v : ct === 5120 ? Math.max(v / 127, -1) : ct === 5121 ? v / 255 : ct === 5122 ? Math.max(v / 32767, -1) : ct === 5123 ? v / 65535 : v;
const r2 = (v) => Math.round(v * 100) / 100, out = {};
for (const c of G.CODES) {
  const b = readFileSync(new URL(`web/3d/planes/lo/${c}.glb`, ROOT)), d = G.parse(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), dec);
  const pts = [];   // 脚の頂点（世界の座標）
  for (const p of d.parts) { if (!G.isGear(d.mats[p.mat])) continue; const W = p.m4, q = p.pos;
    for (let k = 0; k < q.a.length; k += q.n) { const v = [0, 1, 2].map((i) => deq(q.a[k + i], q.ct, q.norm));
      pts.push([0, 1, 2].map((r) => W[r] * v[0] + W[4 + r] * v[1] + W[8 + r] * v[2] + W[12 + r])); } }
  const gy = Math.min(...pts.map((p) => p[1])), low = pts.filter((p) => p[1] < gy + 0.25);   // 地面に着く所（いちばん下から 25cm）
  const xs = low.map((p) => p[0]), xmax = Math.max(...xs);
  const nose = low.filter((p) => p[0] > xmax - 1.5), main = low.filter((p) => p[0] <= xmax - 1.5);
  const avg = (a, i) => a.reduce((s, p) => s + p[i], 0) / (a.length || 1);
  const mainX = main.length ? Math.min(...main.map((p) => p[0])) : xmax, half = main.length ? Math.max(...main.map((p) => Math.abs(p[2]))) : 0;
  out[c] = { gearY: r2(gy), 前輪: r2(avg(nose, 0)), 主脚: r2(mainX), 主脚の幅の半分: r2(half), 箱の下: r2(d.box.min[1]), 長さ: r2(d.box.max[0] - d.box.min[0]) };
}
console.table(out);
if (process.argv.includes("--write")) {
  for (const [c, v] of Object.entries(out)) { const t = J["機種"][c]; if (!t) continue; t.gearY = v.gearY; t["脚"] = { 前輪: v.前輪, 主脚: v.主脚, 主脚の幅の半分: v.主脚の幅の半分 }; }
  J["gearY の説明"] = "gearY＝車輪のいちばん下の高さ（m・glb の原点から）。脚＝前輪と主脚（いちばん後ろの車輪）の前後の位置（m・機首 +X）と主脚の幅の半分（m）。tools/a3_gear_measure.mjs で glb から測った（12/5）";
  writeFileSync(PJ, JSON.stringify(J, null, 1) + "\n"); console.log("planes.json に書いた");
}
