// iPhone のアプリの起動の絵「夜明けの空」（12/24 本人の決定）を作る。
//   node tools/sky_launch.mjs   （playwright の Chromium が要る。文字は web/fonts の明朝体）
//   Splash.png  … LaunchScreen の静止画（飛行機あり）
//   SkyBase.png … 起動してすぐ重ねる動く絵（SceneDelegate.swift の SkyLaunchView）の、飛行機のない下地
//   飛行機の場所・向き・形は SkyLaunchView と同じ数。片方を変えたら、もう片方もそろえる（ずれると、静止画から動く絵に替わるときに飛行機が跳ぶ）
//   座標は 844×844。縦長の画面では真ん中の幅 390 ほどが見える
import { createRequire } from "node:module";
import { readFileSync, mkdirSync } from "node:fs";
const { chromium } = createRequire(import.meta.url)("playwright");
const ROOT = new URL("../", import.meta.url), OUT = new URL("ios-app/ios/App/App/Assets.xcassets/", ROOT).pathname;
const START = [267.19, 405.34], ANGLE = -0.7370 * 180 / Math.PI, PLANE = "-31.62,-5.90 28.80,-5.90 2.56,21.31 -1.51,3.94";
const ROUTE = "M-40 800C60 700 152 540 207 470C317 330 477 270 637 250C717 240 800 236 900 236";
const faces = (readFileSync(new URL("web/index.html", ROOT), "utf8").match(/@font-face\{font-family:"Shippori Mincho"[^}]*\}/g) || []).join("")
  .replace(/url\(fonts\/([^)]+)\)/g, (_, f) => `url(data:font/woff2;base64,${readFileSync(new URL("web/fonts/" + f, ROOT)).toString("base64")})`);
const svg = (plane) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 844 844" width="844" height="844" style="display:block">
<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#14264F"/><stop offset=".42" stop-color="#4B6AA3"/><stop offset=".66" stop-color="#E9A98B"/><stop offset=".78" stop-color="#F8D9A8"/></linearGradient></defs>
<rect width="844" height="844" fill="url(#g)"/><circle cx="519" cy="652" r="30" fill="#FFF1CF"/>
<path d="M0 656C60 640 150 682 227 668C297 650 337 676 397 664S527 640 617 662S770 680 844 652V844H0Z" fill="#F3E3DA" opacity=".75"/>
<path d="M0 694C70 716 160 720 227 704C307 684 377 716 447 700S567 690 617 704S770 690 844 706V844H0Z" fill="#FBF3EC"/>
<path d="${ROUTE}" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="2.5" stroke-dasharray=".1 10" stroke-linecap="round"/>
${plane ? `<polygon points="${PLANE}" transform="translate(${START}) rotate(${ANGLE})" fill="#fff"/>` : ""}
<text x="422" y="448" text-anchor="middle" style="font:800 42px 'Shippori Mincho'" fill="#fff">そらメモ</text></svg>`;
const b = await chromium.launch(), p = await b.newPage({ viewport:{ width:844, height:844 }, deviceScaleFactor:2732 / 844 });
for (const [name, plane] of [["Splash", 1], ["SkyBase", 0]]) {
  await p.setContent(`<style>${faces}*{margin:0}</style>${svg(plane)}`); await p.evaluate(() => document.fonts.ready.then(() => document.fonts.load("800 42px 'Shippori Mincho'", "そらメモ")));
  mkdirSync(`${OUT}${name}.imageset`, { recursive:true });
  await p.screenshot({ path:`${OUT}${name}.imageset/${name}.png`, clip:{ x:0, y:0, width:844, height:844 } });
}
await b.close();
