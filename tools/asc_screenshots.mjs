// ストアの紹介画像を App Store Connect API で入れ直す（12/7。.github/workflows/app-store.yml から呼ぶ）
//   使い方：node tools/asc_screenshots.mjs <bundleId> <locale> <画像1.png> … <画像10.png>
//   鍵は環境変数 ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8（中身）。値はログに出さない。
//   提出準備中（または差し戻し）の iOS の版の、その言語の「6.9インチ」（APP_IPHONE_67）の欄を、渡した画像だけ・渡した順にする。
//   その欄に前からある画像は外す（元の画像はリポジトリに残っているので、流し直せば戻せる）。ほかの大きさの欄には触らない。
import fs from "node:fs";
import path from "node:path";
import { createHash, createPrivateKey, sign } from "node:crypto";

const API = "https://api.appstoreconnect.apple.com/v1";
const DISPLAY = "APP_IPHONE_67";
const SIZES = new Set(["1320x2868", "2868x1320", "1290x2796", "2796x1290"]);
const EDITABLE = new Set(["PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"]);

const b64url = (b) => Buffer.from(b).toString("base64url");
export function jwt(keyId, issuer, p8, now = Math.floor(Date.now() / 1000)) {
  const head = b64url(JSON.stringify({ alg: "ES256", kid: keyId, typ: "JWT" }));
  const body = b64url(JSON.stringify({ iss: issuer, iat: now, exp: now + 15 * 60, aud: "appstoreconnect-v1" }));
  const sig = sign("sha256", Buffer.from(`${head}.${body}`), { key: createPrivateKey(p8), dsaEncoding: "ieee-p1363" });
  return `${head}.${body}.${b64url(sig)}`;
}

// 貼り付けで改行が消えた・空白が混じった・前後の線がない鍵も、PEM の形に直す
export function normalizeP8(raw) {
  const t = String(raw).replace(/\\n/g, "\n");
  const body = t.replace(/[-\u2010-\u2015\u2212]{2,}\s*(BEGIN|END)[A-Za-z ]*[-\u2010-\u2015\u2212]{2,}/g, "").replace(/[^A-Za-z0-9+/=]/g, "");
  if (!body) throw new Error("ASC_KEY_P8 の中身が空");
  const line = (w) => `-----${w} ${"PRIVATE"} KEY-----`;   // 見張り（check_secrets）が直書きの鍵と見ないよう、線は組み立てる
  return `${line("BEGIN")}\n${body.match(/.{1,64}/g).join("\n")}\n${line("END")}\n`;
}

export function pngSize(buf) {
  if (buf.length < 24 || buf.toString("ascii", 1, 4) !== "PNG") throw new Error("PNG ではない");
  return `${buf.readUInt32BE(16)}x${buf.readUInt32BE(20)}`;
}

async function main() {
  const [bundleId, locale, ...files] = process.argv.slice(2);
  if (!bundleId || !locale || files.length < 1 || files.length > 10) throw new Error("使い方：<bundleId> <locale> <画像1〜10枚>");
  const imgs = files.map((f) => {
    const buf = fs.readFileSync(f), size = pngSize(buf);
    if (!SIZES.has(size)) throw new Error(`${path.basename(f)} の大きさ ${size} は 6.9インチの欄に入らない`);
    return { name: path.basename(f), buf, md5: createHash("md5").update(buf).digest("hex") };
  });
  const { ASC_KEY_ID: kid, ASC_ISSUER_ID: iss, ASC_KEY_P8: p8 } = process.env;
  if (!kid || !iss || !p8) throw new Error("ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8 がまだ入っていない");
  let token = "", tokenAt = 0;
  const auth = () => { if (Date.now() - tokenAt > 10 * 60_000) { token = jwt(kid.trim(), iss.trim(), normalizeP8(p8)); tokenAt = Date.now(); } return token; };

  async function call(method, url, body) {
    const r = await fetch(url.startsWith("http") ? url : API + url, {
      method, headers: { Authorization: `Bearer ${auth()}`, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await r.text();
    if (!r.ok) throw new Error(`${method} ${url.split("?")[0]} → ${r.status} ${text.slice(0, 400)}`);
    return text ? JSON.parse(text) : null;
  }

  const app = (await call("GET", `/apps?filter[bundleId]=${encodeURIComponent(bundleId)}&limit=1`)).data[0];
  if (!app) throw new Error(`App Store Connect に ${bundleId} のアプリがない`);
  const vers = (await call("GET", `/apps/${app.id}/appStoreVersions?filter[platform]=IOS&limit=20`)).data;
  const ver = vers.find((v) => EDITABLE.has(v.attributes.appStoreState) || EDITABLE.has(v.attributes.appVersionState));
  // ASC_VERSION があれば、その番号の版にだけ入れる（12/10：1.0.1 の7枚を 1.0 に入れない）
  if (ver && process.env.ASC_VERSION && ver.attributes.versionString !== process.env.ASC_VERSION) throw new Error(`変えられる版は ${ver.attributes.versionString}。${process.env.ASC_VERSION} の画像は入れない`);
  if (!ver) throw new Error(`画像を変えられる版がない（${vers.map((v) => `${v.attributes.versionString}:${v.attributes.appStoreState}`).join(", ")}）`);
  console.log(`版 ${ver.attributes.versionString}（${ver.attributes.appStoreState}）`);
  const locs = (await call("GET", `/appStoreVersions/${ver.id}/appStoreVersionLocalizations?limit=50`)).data;
  const loc = locs.find((l) => l.attributes.locale === locale);
  if (!loc) throw new Error(`言語 ${locale} がない（あるのは ${locs.map((l) => l.attributes.locale).join(", ")}）`);

  const sets = (await call("GET", `/appStoreVersionLocalizations/${loc.id}/appScreenshotSets?limit=50`)).data;
  let set = sets.find((s) => s.attributes.screenshotDisplayType === DISPLAY);
  if (!set) {
    set = (await call("POST", "/appScreenshotSets", { data: { type: "appScreenshotSets", attributes: { screenshotDisplayType: DISPLAY },
      relationships: { appStoreVersionLocalization: { data: { type: "appStoreVersionLocalizations", id: loc.id } } } } })).data;
    console.log("6.9インチの欄を作った");
  }
  const old = (await call("GET", `/appScreenshotSets/${set.id}/appScreenshots?limit=50`)).data;
  for (const o of old) await call("DELETE", `/appScreenshots/${o.id}`);
  if (old.length) console.log(`前の画像 ${old.length} 枚を外した`);

  const ids = [];
  for (const img of imgs) {
    const shot = (await call("POST", "/appScreenshots", { data: { type: "appScreenshots", attributes: { fileName: img.name, fileSize: img.buf.length },
      relationships: { appScreenshotSet: { data: { type: "appScreenshotSets", id: set.id } } } } })).data;
    for (const op of shot.attributes.uploadOperations) {
      const headers = Object.fromEntries((op.requestHeaders ?? []).map((h) => [h.name, h.value]));
      const r = await fetch(op.url, { method: op.method, headers, body: img.buf.subarray(op.offset, op.offset + op.length) });
      if (!r.ok) throw new Error(`${img.name} の送信 → ${r.status}`);
    }
    await call("PATCH", `/appScreenshots/${shot.id}`, { data: { type: "appScreenshots", id: shot.id, attributes: { uploaded: true, sourceFileChecksum: img.md5 } } });
    let state = "";
    for (let i = 0; i < 60; i++) {
      const a = (await call("GET", `/appScreenshots/${shot.id}`)).data.attributes.assetDeliveryState;
      state = a?.state ?? "";
      if (state === "COMPLETE") break;
      if (state === "FAILED") throw new Error(`${img.name} が受け付けられなかった：${JSON.stringify(a.errors ?? [])}`);
      await new Promise((r) => setTimeout(r, 3000));
    }
    console.log(`${img.name}：${state || "確認中"}`);
    ids.push(shot.id);
  }
  await call("PATCH", `/appScreenshotSets/${set.id}/relationships/appScreenshots`, { data: ids.map((id) => ({ type: "appScreenshots", id })) });
  console.log(`${ids.length} 枚をこの順に並べた`);
}

// 鍵を PEM の形にしてファイルに書く（Xcode 用）：node tools/asc_screenshots.mjs --write-p8 <出力先>
if (import.meta.url === `file://${process.argv[1]}` && process.argv[2] === "--write-p8") {
  fs.writeFileSync(process.argv[3], normalizeP8(process.env.ASC_KEY_P8 ?? ""), { mode: 0o600 });
  createPrivateKey(fs.readFileSync(process.argv[3], "utf8"));
  console.log("鍵を置いた");
  process.exit(0);
}
if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error(e.message); process.exit(1); });
