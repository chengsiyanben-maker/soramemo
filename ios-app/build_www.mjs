// iPhone のアプリに入れるファイルを作る（決定事項【11/18】作り方 A：今の web を Capacitor で包む）
//   先に web/ を作る（cd tools && npm ci && cd .. && node tools/build.mjs）。そのあと ios-app で：npm ci && npm run sync
//   web/ の組み立てた版をそのまま www/ に写し、Capacitor の部品（capacitor.js）を1行足すだけ。src/index.html の中身は web と同じ
//   本番の https://soramemo.jp を読み込むだけの形（server.url）にはしない（審査の 4.2・電波がないと何も出ないため）
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";

const HERE = new URL(".", import.meta.url).pathname, WEB = path.join(HERE, "../web"), OUT = path.join(HERE, "www");
// 入れないもの：サービスワーカー（アプリの中では使わない）・検索エンジン向け・独自ドメインの設定・公開ページの「空港のいま」と画像の置き場（アプリの画面からは使わない）
// 12/9 審査（3.1.1・2.1）：特定商取引法の表記（そらメモ＋の値段）もアプリに入れない。そらメモ＋はアプリで売らない
const SKIP = new Set(["sw.js", "robots.txt", "sitemap.xml", "CNAME", "og", "tokushoho.html"]);
const skip = (rel) => SKIP.has(rel) || /^now(-[a-z]{3})?\.html$/.test(rel);

if (!fs.existsSync(path.join(WEB, "index.html"))) throw new Error("web/index.html がありません。先に node tools/build.mjs を流してください");
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
for (const ent of fs.readdirSync(WEB, { withFileTypes: true })) {
  if (skip(ent.name)) continue;
  fs.cpSync(path.join(WEB, ent.name), path.join(OUT, ent.name), { recursive: true });
}
// Capacitor の部品（registerPlugin）。config.js より前に読む
const core = path.join(HERE, "node_modules/@capacitor/core/dist/capacitor.js");
if (!fs.existsSync(core)) throw new Error("@capacitor/core がありません。ios-app で npm ci を流してください");
fs.copyFileSync(core, path.join(OUT, "capacitor.js"));
let html = fs.readFileSync(path.join(OUT, "index.html"), "utf8");
const tag = '<script src="config.js"></script>';
if (!html.includes(tag)) throw new Error("config.js の読み込みが見つからない");
html = html.replace(tag, '<script src="capacitor.js"></script>' + tag);
// ホーム画面に追加する案内（manifest）はアプリでは要らない
html = html.replace(/<link rel="manifest"[^>]*>/, "");
// Safari の「App Store で開く」の帯（12/22）もアプリでは要らない
html = html.replace(/<meta name="apple-itunes-app"[^>]*>/, "");
// 12/4 store-ready：外の CDN（cdn.jsdelivr.net）から読む部品を、アプリの中に入れる（電波がなくても開ける・審査の 2.5.2 で「あとから読み込むコード」と見られないため）
//   中身は npm の同じ版（package.json の devDependencies。jsDelivr の /npm/ は npm のファイルをそのまま配っている）。web の方は今のまま CDN から読む
//   マイクの文字起こし（@huggingface/transformers）は重い（モデルも別に取る）ので CDN のまま。報告 docs/pm/report-store-ready.md
const VENDOR = [
  ["https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.117.2/dist/umd/supabase.js", "@supabase/supabase-js/dist/umd/supabase.js", "supabase.js"],
  ["https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.min.js", "three/build/three.module.min.js", "three.module.min.js"],
  ["https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/meshopt_decoder.module.js", "three/examples/jsm/libs/meshopt_decoder.module.js", "meshopt_decoder.module.js"],
  ["https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js", "leaflet/dist/leaflet.js", "leaflet/leaflet.js"],
  ["https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css", "leaflet/dist/leaflet.css", "leaflet/leaflet.css"],
  ["https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/dist/maplibre-gl.js", "maplibre-gl/dist/maplibre-gl.js", "maplibre-gl.js"],
  ["https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/dist/maplibre-gl.css", "maplibre-gl/dist/maplibre-gl.css", "maplibre-gl.css"],
  ["https://cdn.jsdelivr.net/npm/@maplibre/maplibre-gl-leaflet@0.1.4/leaflet-maplibre-gl.js", "@maplibre/maplibre-gl-leaflet/leaflet-maplibre-gl.js", "leaflet-maplibre-gl.js"],
  ["https://cdn.jsdelivr.net/npm/@zxing/library@0.21.3/umd/index.min.js", "@zxing/library/umd/index.min.js", "zxing.min.js"],
];
const NM = path.join(HERE, "node_modules"), VOUT = path.join(OUT, "vendor");
const inlineHash = (h) => new Map([...h.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => [m[1], `'sha256-${createHash("sha256").update(m[1], "utf8").digest("base64")}'`]));
const before = [...inlineHash(html).values()];
// 12/16 審査（2.5.19・2.3.1 隠し機能）：アプリには、出していない機能の入口と文を入れない
//   ・エアライン経営：KEIEI_VISIBLE = false のまま。e2e テスト用の window.__SORAMEMO_TEST_KEIEI はアプリの中では見ない（src/index.html の keieiShown）
//   ・そらメモ＋のマイページの欄（いつも hidden。値段と申し込みの文がある）：中身を外し、スクリプトが触る id だけ残す
const PLUS_SEC = /<section class="mp-sec" data-mp-sec="acct" aria-labelledby="mpPlus" hidden>[\s\S]*?<\/section>/;
if (!PLUS_SEC.test(html)) throw new Error("そらメモ＋の欄が見つからない（build_www.mjs をそろえる）");
html = html.replace(PLUS_SEC, '<section class="mp-sec" data-mp-sec="acct" aria-labelledby="mpPlus" hidden><h4 id="mpPlus"></h4><small id="plusInfo"></small><button id="plusBtn" hidden></button><button id="plusBtnYear" hidden></button></section>');
//   ・アカウント削除の注意の「そらメモ＋に加入中なら解約されます。」（アプリでは売っていないプランの名前を出さない）
const PLUS_DEL = "そらメモ＋に加入中なら解約されます。";
if (html.split(PLUS_DEL).length !== 2) throw new Error("アカウント削除の注意の文が見つからない（build_www.mjs をそろえる）");
html = html.replace(PLUS_DEL, "");
for (const [url, from, to] of VENDOR) {
  const src = path.join(NM, from);
  if (!fs.existsSync(src)) throw new Error(`${from} がありません。ios-app で npm ci を流してください`);
  if (!html.includes(url)) throw new Error(`index.html に ${url} が見つからない（版を上げたら build_www.mjs と package.json もそろえる）`);
  fs.mkdirSync(path.dirname(path.join(VOUT, to)), { recursive: true });
  fs.copyFileSync(src, path.join(VOUT, to));
  html = html.split(url).join("./vendor/" + to);   // import() は「./」で始めないと読めない
}
// leaflet の絵（印の形・重ねの切り替え）は leaflet.css から相対で読む
fs.cpSync(path.join(NM, "leaflet/dist/images"), path.join(VOUT, "leaflet/images"), { recursive: true });
// 中に入れた部品の使用許諾の文（どれも MIT・BSD・ISC・Apache-2.0。文を一緒に配る）
// 羽田の3D の物理の部品（Rapier・12/5 a3-real）は web/vendor に入っていて、上の web の写しでそのまま入る。使用許諾の文も web/vendor/rapier3d-compat-LICENSE.txt に一緒にある
const LIC = ["@supabase/supabase-js", "three", "leaflet", "maplibre-gl", "@maplibre/maplibre-gl-leaflet", "@zxing/library", "@dimforge/rapier3d-compat"].map((n) => {
  const d = path.join(NM, n), f = fs.readdirSync(d).find((x) => /^licen[cs]e/i.test(x));
  const v = JSON.parse(fs.readFileSync(path.join(d, "package.json"), "utf8")).version;
  return `===== ${n}@${v} =====\n` + (f ? fs.readFileSync(path.join(d, f), "utf8") : `license: ${JSON.parse(fs.readFileSync(path.join(d, "package.json"), "utf8")).license}\n`);
}).join("\n");
fs.writeFileSync(path.join(VOUT, "LICENSES.txt"), LIC);
// 書き換えた内側の script の安全の印（CSP の sha256）を付け直す
const after = [...inlineHash(html).values()];
if (before.length !== after.length) throw new Error("内側の script の数が変わった");
before.forEach((b, i) => { if (b !== after[i]) html = html.split(b).join(after[i]); });
fs.writeFileSync(path.join(OUT, "index.html"), html);
const size = (d) => fs.readdirSync(d, { withFileTypes: true }).reduce((s, e) => s + (e.isDirectory() ? size(path.join(d, e.name)) : fs.statSync(path.join(d, e.name)).size), 0);
console.log(`www/ を作りました（${Math.round(size(OUT) / 1024)}KB）`);
