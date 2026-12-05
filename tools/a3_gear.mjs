// 羽田の3D：各機種の glb（web/3d/planes/lo）から脚の寸法を測り、planes.json に書く（12/5 checkin/a3-real・PM「車輪を地面に」）
//   node tools/a3_gear.mjs [meshopt_decoder.module.js の場所]
//   測り方はアプリと同じ（src/index.html の /*@A3_GLB@*/ の gearInfo）。アプリは glb を読んだときに同じ値を出すので、この表は確かめと記録用
//   書くもの（glb の座標のまま・機首 +X・上 +Y・m）：
//     "車輪の下 y (m)" 脚のいちばん低い点 ／ "胴の下 y (m)" 脚を除いたいちばん低い点（多くは発動機の下） ／ "脚を伸ばす (m)" 発動機が埋まらないよう脚を伸ばす長さ
//     "前輪 x (m)" "主脚 x (m)" "主脚のいちばん後ろ x (m)" "主脚の幅 (m)" 接地する車輪の位置（機首上げの支点・車輪ごとの光線） ／ "全長 glb (m)" "尾 x glb (m)" 長さ1に直すときの分母と起点
import { readFileSync, writeFileSync, existsSync } from "node:fs";
const ROOT = new URL("../", import.meta.url);
const src = readFileSync(new URL("src/index.html", ROOT), "utf8");
const G = new Function(src.match(/\/\*@A3_GLB@\*\/([\s\S]*?)\/\*@A3_GLB_END@\*\//)[1] + "\nreturn A3GLB;")();
const MO = process.argv[2] || (process.env.SORAMEMO_TEST_WORK || "/tmp/soramemo-e2e") + "/meshopt_decoder-0.160.0.module.js";
if (!existsSync(MO)) { console.error("meshopt の部品がない: " + MO + "（three@0.160.0 の examples/jsm/libs/meshopt_decoder.module.js）"); process.exit(1); }
const { MeshoptDecoder: dec } = await import(MO); await dec.ready;
const PJ = new URL("web/3d/planes/planes.json", ROOT), J = JSON.parse(readFileSync(PJ, "utf8"));
for (const c of G.CODES) {
  const b = readFileSync(new URL(`web/3d/planes/lo/${c}.glb`, ROOT)), d = G.parse(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), dec), g = G.gearInfo(d), e = J["機種"][c];
  if (!e || !g) { console.log(c, "脚が測れない"); continue; }
  Object.assign(e, { "車輪の下 y (m)": g.low, "胴の下 y (m)": g.body, "脚を伸ばす (m)": g.ext, "前輪 x (m)": g.nose, "主脚 x (m)": g.main, "主脚のいちばん後ろ x (m)": g.rear, "主脚の幅 (m)": g.track, "全長 glb (m)": g.len, "尾 x glb (m)": g.x0 });
  console.log(c.padEnd(5), JSON.stringify(g), "ホイールベース（表）", e["ホイールベース (m)"], "（測った）", g.main == null ? "-" : Math.round((g.nose - g.main) * 10) / 10);
}
J["脚の測り方"] = `車輪の下・胴の下・脚を伸ばす・前輪・主脚・主脚のいちばん後ろ・主脚の幅・全長 glb・尾 x glb は tools/a3_gear.mjs で lo の glb から測った値（glb の座標のまま・m）。羽田の3D は地上の機体の車輪のいちばん下を地面の高さに合わせ、機首上げは主脚のいちばん後ろの車輪を支点にする。発動機の下が車輪より低い形は、発動機の下に ${G.CLR}m の隙間があくまで脚を伸ばす`;
writeFileSync(PJ, JSON.stringify(J, null, 1) + "\n");
