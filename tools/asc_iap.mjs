// そらメモ＋の商品（自動更新サブスクリプション）を App Store Connect API で読む・登録する（12/24 本人「課金機能をいれた申請をしたい」）
//   node tools/asc_iap.mjs read                … 今の登録を出すだけ
//   node tools/asc_iap.mjs apply <iap.json>    … ファイルのとおりに、ないものだけ作る（何度流してもよい。値段が違うときは直さず止める）
//   「審査に提出」はしない。はじめてのサブスクリプションは、版のページの「App 内課金とサブスクリプション」で本人が選んで一緒に出す
//   鍵は ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8（asc_screenshots.mjs と同じ）
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";
import { jwt, normalizeP8 } from "./asc_screenshots.mjs";

const API = "https://api.appstoreconnect.apple.com/v1", BUNDLE = "jp.soramemo.app";
const { ASC_KEY_ID: kid = "", ASC_ISSUER_ID: iss = "", ASC_KEY_P8: p8 = "" } = process.env;
let token = "", tokenAt = 0;
const auth = () => { if (Date.now() - tokenAt > 10 * 60_000) { token = jwt(kid.trim(), iss.trim(), normalizeP8(p8)); tokenAt = Date.now(); } return token; };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function call(method, url, body) {
  for (let i = 0; ; i++) {
    const r = await fetch(url.startsWith("http") ? url : API + url, {
      method, headers: { Authorization: `Bearer ${auth()}`, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await r.text();
    if (r.status === 429 && i < 5) { await wait(5000 * (i + 1)); continue; }   // 混んでいるときだけ、少し待って流し直す
    if (!r.ok) throw new Error(`${method} ${url.split("?")[0]} → ${r.status} ${text.slice(0, 600)}`);
    return text ? JSON.parse(text) : null;
  }
}
async function all(url) { const out = []; while (url) { const r = await call("GET", url); out.push(...r.data); url = r.links?.next; } return out; }
const make = async (type, attributes, relationships) => (await call("POST", `/${type}`, { data: { type, attributes,
  relationships: Object.fromEntries(Object.entries(relationships).map(([k, [t, id]]) => [k, { data: { type: t, id } }])) } })).data;
const getApp = async () => { const a = (await call("GET", `/apps?filter[bundleId]=${BUNDLE}&limit=1`)).data[0]; if (!a) throw new Error("アプリがない"); return a; };
const maybe = async (url) => { try { return (await call("GET", url)).data; } catch (e) { if (/→ 404/.test(e.message)) return null; throw e; } };

async function read() {
  const app = await getApp();
  console.log(`サーバー通知 本番 ${app.attributes.subscriptionStatusUrl ?? "（空）"}（${app.attributes.subscriptionStatusUrlVersion ?? "-"}）・サンドボックス ${app.attributes.subscriptionStatusUrlForSandbox ?? "（空）"}（${app.attributes.subscriptionStatusUrlVersionForSandbox ?? "-"}）`);
  for (const b of (await all(`/bundleIds?filter[identifier]=${BUNDLE}&limit=20`)).filter((x) => x.attributes.identifier === BUNDLE))
    console.log(`アプリの ID ${b.attributes.identifier}・使える機能 ${(await all(`/bundleIds/${b.id}/bundleIdCapabilities`)).map((c) => c.attributes.capabilityType).join("・")}`);
  const groups = await all(`/apps/${app.id}/subscriptionGroups?limit=50`);
  if (!groups.length) console.log("サブスクリプショングループ（なし）");
  for (const g of groups) {
    console.log(`グループ ${g.attributes.referenceName}`);
    for (const l of await all(`/subscriptionGroups/${g.id}/subscriptionGroupLocalizations?limit=50`)) console.log(`  [${l.attributes.locale}] ${l.attributes.name}・${l.attributes.state}`);
    for (const s of await all(`/subscriptionGroups/${g.id}/subscriptions?limit=50`)) {
      const a = s.attributes; console.log(`  ${a.productId}・${a.subscriptionPeriod}・${a.state}`);
      for (const l of await all(`/subscriptions/${s.id}/subscriptionLocalizations?limit=50`)) console.log(`    [${l.attributes.locale}] ${l.attributes.name}：${l.attributes.description}`);
      const pr = await call("GET", `/subscriptions/${s.id}/prices?filter[territory]=JPN&include=subscriptionPricePoint&limit=10`);
      console.log(`    日本の値段 ${(pr.included ?? []).map((x) => x.attributes.customerPrice).join("・") || "（なし）"}・値段のある国 ${(await all(`/subscriptions/${s.id}/prices?limit=200`)).length}`);
      console.log(`    無料体験の登録 ${(await all(`/subscriptions/${s.id}/introductoryOffers?limit=200`)).length} 件`);
      const av = await maybe(`/subscriptions/${s.id}/subscriptionAvailability`);
      const at = av ? (await all(`/subscriptionAvailabilities/${av.id}/availableTerritories?limit=200`)).map((x) => x.id) : [];
      console.log(`    売る国 ${av ? at.length : "（未設定）"}・日本 ${at.includes("JPN") ? "あり" : "なし"}`);
      const sh = await maybe(`/subscriptions/${s.id}/appStoreReviewScreenshot`); console.log(`    審査用の画像 ${sh ? sh.attributes.assetDeliveryState?.state ?? "あり" : "（なし）"}`);
    }
  }
}

async function screenshot(sub, file) {
  if (await maybe(`/subscriptions/${sub.id}/appStoreReviewScreenshot`)) return;
  const buf = fs.readFileSync(file);
  const s = await make("subscriptionAppStoreReviewScreenshots", { fileName: path.basename(file), fileSize: buf.length }, { subscription: ["subscriptions", sub.id] });
  for (const op of s.attributes.uploadOperations) {
    const r = await fetch(op.url, { method: op.method, headers: Object.fromEntries((op.requestHeaders ?? []).map((h) => [h.name, h.value])), body: buf.subarray(op.offset, op.offset + op.length) });
    if (!r.ok) throw new Error(`審査用の画像の送信 → ${r.status}`);
  }
  await call("PATCH", `/subscriptionAppStoreReviewScreenshots/${s.id}`, { data: { type: "subscriptionAppStoreReviewScreenshots", id: s.id, attributes: { uploaded: true, sourceFileChecksum: createHash("md5").update(buf).digest("hex") } } });
  console.log("    審査用の画像を入れた");
}

async function prices(sub, yen) {
  const cur = await call("GET", `/subscriptions/${sub.id}/prices?filter[territory]=JPN&include=subscriptionPricePoint&limit=10`);
  const now = (cur.included ?? []).map((x) => Number(x.attributes.customerPrice));
  if (now.length && !now.includes(yen)) throw new Error(`日本の値段が ${now.join("・")} 円になっている（${yen} 円のはず）。直さずに止める`);
  const jp = (await all(`/subscriptions/${sub.id}/pricePoints?filter[territory]=JPN&limit=200`)).find((p) => Number(p.attributes.customerPrice) === yen);
  if (!jp) throw new Error(`${yen} 円の値段が選べない`);
  const have = new Set((await all(`/subscriptions/${sub.id}/prices?include=territory&limit=200`)).map((p) => p.relationships?.territory?.data?.id));
  const eq = await all(`/subscriptionPricePoints/${jp.id}/equalizations?include=territory&limit=200`);   // ほかの国は、Apple が決める同じくらいの値段
  let n = 0;
  for (const [t, id] of [["JPN", jp.id], ...eq.map((p) => [p.relationships.territory.data.id, p.id])]) {
    if (have.has(t)) continue;
    await make("subscriptionPrices", { startDate: null, preserveCurrentPrice: false }, { subscription: ["subscriptions", sub.id], territory: ["territories", t], subscriptionPricePoint: ["subscriptionPricePoints", id] }); have.add(t); n++;
  }
  if (n) console.log(`    値段を入れた（${n} の国と地域。日本 ${yen} 円）`);
  return [...have];
}

async function apply(file) {
  const L = JSON.parse(fs.readFileSync(file, "utf8")), dir = path.dirname(file), app = await getApp();
  const url = L.notifyUrl;
  const want = { subscriptionStatusUrl: url, subscriptionStatusUrlVersion: "V2", subscriptionStatusUrlForSandbox: url, subscriptionStatusUrlVersionForSandbox: "V2" };
  if (url && Object.entries(want).some(([k, v]) => app.attributes[k] !== v)) {
    if (app.attributes.subscriptionStatusUrl && app.attributes.subscriptionStatusUrl !== url) throw new Error("サーバー通知にほかの URL が入っている。直さずに止める");
    await call("PATCH", `/apps/${app.id}`, { data: { type: "apps", id: app.id, attributes: want } }); console.log("サーバー通知の URL を入れた");
  }
  let g = (await all(`/apps/${app.id}/subscriptionGroups?limit=50`)).find((x) => x.attributes.referenceName === L.group.referenceName);
  if (!g) { g = await make("subscriptionGroups", { referenceName: L.group.referenceName }, { app: ["apps", app.id] }); console.log("グループを作った"); }
  if (!(await all(`/subscriptionGroups/${g.id}/subscriptionGroupLocalizations?limit=50`)).some((l) => l.attributes.locale === L.locale))
    await make("subscriptionGroupLocalizations", { locale: L.locale, name: L.group.name }, { subscriptionGroup: ["subscriptionGroups", g.id] });
  const subs = await all(`/subscriptionGroups/${g.id}/subscriptions?limit=50`), terr = (await all("/territories?limit=200")).map((t) => t.id);
  for (const p of L.products) {
    console.log(`  ${p.productId}`);
    let s = subs.find((x) => x.attributes.productId === p.productId);
    if (!s) { s = await make("subscriptions", { name: p.referenceName, productId: p.productId, subscriptionPeriod: p.period, familySharable: false, reviewNote: p.reviewNote, groupLevel: p.level }, { group: ["subscriptionGroups", g.id] }); console.log("    作った"); }
    if (!(await all(`/subscriptions/${s.id}/subscriptionLocalizations?limit=50`)).some((l) => l.attributes.locale === L.locale))
      await make("subscriptionLocalizations", { locale: L.locale, name: p.name, description: p.description }, { subscription: ["subscriptions", s.id] });
    if (!(await maybe(`/subscriptions/${s.id}/subscriptionAvailability`)))
      await call("POST", "/subscriptionAvailabilities", { data: { type: "subscriptionAvailabilities", attributes: { availableInNewTerritories: true },
        relationships: { subscription: { data: { type: "subscriptions", id: s.id } }, availableTerritories: { data: terr.map((id) => ({ type: "territories", id })) } } } });
    const have = await prices(s, p.yen);
    if (p.freeTrial) {
      const got = new Set((await all(`/subscriptions/${s.id}/introductoryOffers?include=territory&limit=200`)).map((o) => o.relationships?.territory?.data?.id));
      let n = 0;
      for (const t of have) { if (!t || got.has(t)) continue; await make("subscriptionIntroductoryOffers", { duration: p.freeTrial, offerMode: "FREE_TRIAL", numberOfPeriods: 1, startDate: null, endDate: null }, { subscription: ["subscriptions", s.id], territory: ["territories", t] }); n++; }
      if (n) console.log(`    無料体験を入れた（${n} の国と地域）`);
    }
    await screenshot(s, path.join(dir, L.screenshot));
  }
}

const [cmd, file] = process.argv.slice(2);
const main = async () => {
  if (!kid || !iss || !p8) throw new Error("ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8 がまだ入っていない");
  if (cmd === "read") return read();
  if (cmd === "apply" && file) { await apply(file); return read(); }
  throw new Error("使い方：read / apply <iap.json>");
};
main().catch((e) => { console.error(e.message); process.exit(1); });
