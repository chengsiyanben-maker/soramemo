// iPhone のアプリの起動の静止画（LaunchScreen の Splash.png）を作る。絵は 12/24 本人の決定「機体が目の前を抜ける」
//   node tools/sky_launch.mjs            … Splash.png を書き出す（playwright の Chromium が要る）
//   node tools/sky_launch.mjs --svg      … 絵の SVG を標準出力へ（テスト t295 が使う）
//   形・色・傾きは SceneDelegate.swift の SkyLaunchView から読む（静止画から動く絵に替わるときに跳ばないよう、数は1か所にだけ書く）
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
const ROOT = new URL("../", import.meta.url), SRC = readFileSync(new URL("ios-app/ios/App/App/SceneDelegate.swift", ROOT), "utf8");
const cut = (a, b) => { const i = SRC.indexOf(a); if(i < 0) throw new Error("SceneDelegate.swift に見つからない：" + a); return SRC.slice(i, SRC.indexOf(b, i)); };
const COLOR = Object.fromEntries([...cut("let palette", "\n").matchAll(/"(\w+)": 0x([0-9A-F]{6})/g)].map((m) => [m[1], "#" + m[2]]));
const SHAPES = [...cut("let shapes", "\n    ]").matchAll(/\("(\w+)", "(\w+)", "([^"]+)"\)/g)].map((m) => m.slice(1));
const LETTERS = cut("let letters", "\n    ]").split("\n").slice(1).map((l) => [...l.matchAll(/"([^"]+)"/g)].map((m) => m[1]));
const ANGLE = +cut("let startAngle", "\n").match(/= (-?[\d.]+)/)[1];
if(SHAPES.length !== 6 || LETTERS.length !== 4) throw new Error("SceneDelegate.swift の形を読めない");
const many = (n, f) => Array.from({ length:n }, (_, i) => f(i)).join("");
const EXTRA = {
  fin: `<circle cx="-985" cy="-350" r="74" fill="none" stroke="${COLOR.paper}" stroke-width="26"/>`,
  body: many(24, (i) => `<rect x="${-860 + i * 47}" y="-116" width="21" height="33" rx="10" fill="${COLOR.ink}"/>`)
    + `<g transform="matrix(1 0 -.12 1 -12 36) scale(.83) translate(-207.5 -50)" fill="none" stroke="${COLOR.ink}" stroke-width="17">${LETTERS.map((g, i) => `<path transform="translate(${i * 105} 0)" d="${g.join("")}"/>`).join("")}</g>`
};
const PLANE = SHAPES.map(([n, c, d]) => `<path d="${d}" fill="${COLOR[c]}"/>${EXTRA[n] || ""}`).join("");
const LINES = many(7, (i) => `<rect x="${37 + (i - 1) * 190}" y="772" width="120" height="9" fill="${COLOR.gold}"/>`);
const SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 844 844" width="844" height="844" style="display:block"><rect width="844" height="844" fill="${COLOR.ink}"/>${LINES}<g transform="translate(422 424) rotate(${ANGLE * 180 / Math.PI})">${PLANE}</g></svg>`;
if(process.argv.includes("--svg")) console.log(SVG);
else {
  const { chromium } = createRequire(import.meta.url)("playwright");
  const b = await chromium.launch(), p = await b.newPage({ viewport:{ width:844, height:844 }, deviceScaleFactor:2732 / 844 });
  await p.setContent(`<style>*{margin:0}</style>${SVG}`);
  writeFileSync(new URL("ios-app/ios/App/App/Assets.xcassets/Splash.imageset/Splash.png", ROOT), await p.screenshot({ clip:{ x:0, y:0, width:844, height:844 } }));
  await b.close();
}
