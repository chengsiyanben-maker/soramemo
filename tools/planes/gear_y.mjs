// 羽田の3D（12/5 PM「車輪を地面に」）：web/3d/planes/lo の23機種の glb で、脚の寸法を測る
//   node tools/planes/gear_y.mjs          … 測って表に出すだけ
//   node tools/planes/gear_y.mjs --write  … web/3d/planes/planes.json の各機種に gearY・bodyY・legAdd・mainX・noseX を書き込む
//   node tools/planes/gear_y.mjs --check  … planes.json の値が測った値と同じか（テスト t225 が使う）
//   測り方は src/index.html の A3GLB.feet（画面と同じ関数）。単位は m・glb のまま（機首 +X・上 +Y）
//   gearY＝車輪のいちばん下・bodyY＝脚でない部品（エンジンなど）のいちばん下・legAdd＝エンジンが車輪より下に出る機種で脚を伸ばす長さ・mainX／noseX＝主脚／前脚が地面に着く所の前後
import { readFileSync, existsSync, writeFileSync, mkdirSync } from "node:fs";
const ROOT = new URL("../../", import.meta.url);
const src = readFileSync(new URL("src/index.html", ROOT), "utf8");
const m = src.match(/\/\*@A3_GLB@\*\/([\s\S]*?)\/\*@A3_GLB_END@\*\//);
const G = new Function(m[1] + "\nreturn A3GLB;")();
const BASE = process.env.SORAMEMO_TEST_WORK || "/tmp/soramemo-e2e", MO = BASE + "/meshopt_decoder-0.160.0.module.js";
if (!existsSync(MO)) { const r = await fetch("https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js"); mkdirSync(BASE, { recursive: true }); writeFileSync(MO, await r.text()); }
const { MeshoptDecoder: dec } = await import(MO); await dec.ready;
const PJ = new URL("web/3d/planes/planes.json", ROOT), pj = JSON.parse(readFileSync(PJ, "utf8"));
const KEYS = ["gearY", "bodyY", "legAdd", "mainX", "mainAft", "noseX"], out = [], bad = [];
for (const c of G.CODES) {
  const b = readFileSync(new URL(`web/3d/planes/lo/${c}.glb`, ROOT)), d = G.parse(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), dec), f = G.feet(d);
  const r = { c, gearY: f.tireY, bodyY: f.bodyY, legAdd: f.legAdd, mainX: f.mainX, mainAft: f.mainAft, noseX: f.noseX };
  out.push({ ...r, "前後の脚の間": +(f.noseX - f.mainX).toFixed(2), "表のホイールベース": pj["機種"][c]["ホイールベース (m)"] });
  const e = pj["機種"][c];
  if (process.argv.includes("--write")) for (const k of KEYS) e[k] = r[k];
  else if (KEYS.some(k => e[k] !== r[k])) bad.push(c);
}
console.table(out);
if (process.argv.includes("--write")) {
  pj["注 脚"] = "gearY＝車輪のいちばん下・bodyY＝脚でない部品（エンジンなど）のいちばん下・legAdd＝エンジンが車輪より下に出る機種で、画面で脚を伸ばす長さ（エンジンが地面から15cm浮くまで）・mainX／noseX＝主脚／前脚が地面に着く所の前後・mainAft＝主脚のいちばん後ろの車輪が着く所（機首上げの軸）。どれも glb のまま m（機首 +X・上 +Y）。tools/planes/gear_y.mjs で測った（12/5）。羽田の3D は車輪（脚を伸ばしたあと）を地面に合わせ、機首上げは主脚を軸にする";
  writeFileSync(PJ, JSON.stringify(pj, null, 1)); console.log("planes.json に書いた");
}
if (process.argv.includes("--check")) { console.log(bad.length ? "planes.json と違う機種 " + bad.join(" ") : "planes.json と同じ（23機種）"); process.exit(bad.length ? 1 : 0); }
