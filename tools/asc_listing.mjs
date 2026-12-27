// ストアの掲載の中身を App Store Connect API で読む・入れる（12/7 本人「必要になるまですべてやって」）
//   node tools/asc_listing.mjs read                  … 今の中身を出す（連絡先などの個人の値は「入っているか」だけ）
//   node tools/asc_listing.mjs apply <listing.json>  … ファイルの値を入れる。空の欄だけ埋める（"force" に並べた項目は上書き）。
//     "version" があれば、その番号の版だけに入れる（なければ作る）。"whatsNew" は「この版の新機能」
//   鍵は ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8（asc_screenshots.mjs と同じ）。「審査に提出」はしない（本人が押す）
import fs from "node:fs";
import { jwt, normalizeP8 } from "./asc_screenshots.mjs";

const API = "https://api.appstoreconnect.apple.com/v1";
const EDITABLE = new Set(["PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"]);
const { ASC_KEY_ID: kid = "", ASC_ISSUER_ID: iss = "", ASC_KEY_P8: p8 = "" } = process.env;
let token = "", tokenAt = 0;
const auth = () => { if (Date.now() - tokenAt > 10 * 60_000) { token = jwt(kid.trim(), iss.trim(), normalizeP8(p8)); tokenAt = Date.now(); } return token; };
async function call(method, url, body) {
  const r = await fetch(url.startsWith("http") ? url : API + url, {
    method, headers: { Authorization: `Bearer ${auth()}`, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`${method} ${url.split("?")[0]} → ${r.status} ${text.slice(0, 600)}`);
  return text ? JSON.parse(text) : null;
}
const has = (v) => (v === null || v === undefined || v === "" ? "（空）" : "（入っている）");
const short = (v) => (v === null || v === undefined || v === "" ? "（空）" : String(v).length > 80 ? String(v).slice(0, 80) + "…" : String(v));

// want：入れたい版の番号（listing の "version"）。変えられる版がそれと違えば止める（1.0 に 1.0.1 の文を入れない）。
//   変えられる版がまだなければ、その番号で版を作る（前の版が公開されたあとだけ Apple が受け付ける）
async function load(bundleId, want) {
  const app = (await call("GET", `/apps?filter[bundleId]=${encodeURIComponent(bundleId)}&limit=1`)).data[0];
  if (!app) throw new Error(`${bundleId} のアプリがない`);
  const vers = (await call("GET", `/apps/${app.id}/appStoreVersions?filter[platform]=IOS&limit=20`)).data;
  let ver = vers.find((v) => EDITABLE.has(v.attributes.appStoreState) || EDITABLE.has(v.attributes.appVersionState));
  if (want && ver && ver.attributes.versionString !== want) throw new Error(`変えられる版は ${ver.attributes.versionString}。${want} の文は入れない（先にその版を出し終えてから）`);
  if (want && !ver && !vers.some((v) => v.attributes.versionString === want)) {
    ver = (await call("POST", "/appStoreVersions", { data: { type: "appStoreVersions", attributes: { platform: "IOS", versionString: want },
      relationships: { app: { data: { type: "apps", id: app.id } } } } })).data;
    console.log(`版 ${want} を作った`);
  }
  if (!ver) {
    for (const v of vers) console.log(`版 ${v.attributes.versionString}：${v.attributes.appStoreState}（${v.attributes.appVersionState ?? "-"}）作成 ${v.attributes.createdDate ?? "-"}`);
    throw new Error("変えられる版がない（上が各版の今の状態）");
  }
  const infos = (await call("GET", `/apps/${app.id}/appInfos?limit=10`)).data;
  const info = infos.find((i) => !["READY_FOR_DISTRIBUTION", "READY_FOR_SALE"].includes(i.attributes.appStoreState ?? i.attributes.state)) ?? infos[0];
  return { app, ver, info };
}

async function read(bundleId, locale) {
  let loaded;
  try { loaded = await load(bundleId); }
  catch (e) { if (String(e.message).startsWith("変えられる版がない")) { console.log("審査待ち・審査中などで変えられる版はない（読むだけなので正常終了）"); return; } throw e; }
  const { app, ver, info } = loaded;
  console.log(`アプリ ${app.attributes.name}・主な言語 ${app.attributes.primaryLocale}・版 ${ver.attributes.versionString}（${ver.attributes.appStoreState}）`);
  console.log(`著作権 ${short(ver.attributes.copyright)}・リリース ${ver.attributes.releaseType}`);
  const vl = (await call("GET", `/appStoreVersions/${ver.id}/appStoreVersionLocalizations?limit=50`)).data;
  for (const l of vl) {
    const a = l.attributes;
    console.log(`[版の文 ${a.locale}] 説明 ${short(a.description)} / キーワード ${short(a.keywords)} / サポート ${short(a.supportUrl)} / マーケティング ${short(a.marketingUrl)} / 宣伝文 ${short(a.promotionalText)} / 新機能 ${short(a.whatsNew)}`);
  }
  const il = (await call("GET", `/appInfos/${info.id}/appInfoLocalizations?limit=50`)).data;
  for (const l of il) {
    const a = l.attributes;
    console.log(`[アプリの文 ${a.locale}] 名前 ${short(a.name)} / サブタイトル ${short(a.subtitle)} / プライバシー ${short(a.privacyPolicyUrl)}`);
  }
  try {
    const c = await call("GET", `/appInfos/${info.id}?include=primaryCategory`);
    console.log(`カテゴリ ${c.data.relationships?.primaryCategory?.data?.id ?? "（空）"}`);
  } catch (e) { console.log("カテゴリ 読めない", e.message.slice(0, 120)); }
  try {
    const age = (await call("GET", `/appInfos/${info.id}/ageRatingDeclaration`)).data;
    console.log(`年齢区分の答え ${JSON.stringify(age.attributes)}`);
  } catch (e) { console.log("年齢区分 読めない", e.message.slice(0, 200)); }
  try {
    const rd = (await call("GET", `/appStoreVersions/${ver.id}/appStoreReviewDetail`)).data;
    const a = rd?.attributes ?? {};
    console.log(`審査の情報 名前${has(a.contactFirstName)}${has(a.contactLastName)} 電話${has(a.contactPhone)} メール${has(a.contactEmail)} デモ要る=${a.demoAccountRequired} メモ ${short(a.notes)}`);
  } catch (e) { console.log("審査の情報 まだない", e.message.slice(0, 120)); }
  try {
    const b = (await call("GET", `/appStoreVersions/${ver.id}/build`)).data;
    console.log(`版に付いたビルド ${b ? b.attributes.version : "（なし）"}`);
  } catch (e) { console.log("版に付いたビルド 読めない"); }
  const builds = (await call("GET", `/builds?filter[app]=${app.id}&sort=-uploadedDate&limit=5`)).data;
  for (const b of builds) console.log(`ビルド ${b.attributes.version}・${b.attributes.processingState}・暗号の申告 ${b.attributes.usesNonExemptEncryption}・${b.attributes.uploadedDate}`);
}

async function apply(bundleId, file) {
  const L = JSON.parse(fs.readFileSync(file, "utf8"));
  const force = new Set(L.force ?? []);
  const { app, ver, info } = await load(bundleId, L.version);
  const put = (cur, key) => L[key] !== undefined && (force.has(key) || cur === null || cur === undefined || cur === "");

  // 版の文（説明・キーワード・サポート URL・宣伝文）
  const vl = (await call("GET", `/appStoreVersions/${ver.id}/appStoreVersionLocalizations?limit=50`)).data.find((l) => l.attributes.locale === L.locale);
  if (!vl) throw new Error(`版の文に ${L.locale} がない`);
  const va = {};
  for (const k of ["description", "keywords", "supportUrl", "marketingUrl", "promotionalText", "whatsNew"]) if (put(vl.attributes[k], k)) va[k] = L[k];
  if (Object.keys(va).length) { await call("PATCH", `/appStoreVersionLocalizations/${vl.id}`, { data: { type: "appStoreVersionLocalizations", id: vl.id, attributes: va } }); console.log("版の文を入れた：", Object.keys(va).join("・")); }

  // ほかの言語の欄（"others"）。前の説明は消さず、まだない段落だけを後ろに足す。whatsNew は毎回入れる（ない言語があると審査に出せないため）
  for (const [loc, o] of Object.entries(L.others ?? {})) {
    const x = (await call("GET", `/appStoreVersions/${ver.id}/appStoreVersionLocalizations?limit=50`)).data.find((l) => l.attributes.locale === loc);
    if (!x) { console.log(`版の文に ${loc} はない`); continue; }
    const at = {}, d = x.attributes.description ?? "";
    if (o.whatsNew) at.whatsNew = o.whatsNew;
    if (o.descriptionAppend && !d.includes(o.descriptionAppend.split("\n")[0])) at.description = `${d.trimEnd()}\n\n${o.descriptionAppend}`;
    if (Object.keys(at).length) {
      const r = await call("PATCH", `/appStoreVersionLocalizations/${x.id}`, { data: { type: "appStoreVersionLocalizations", id: x.id, attributes: at } });
      console.log(`${loc} の版の文を入れた：${Object.keys(at).join("・")}\n----- ${loc} の説明（全文） -----\n${r?.data?.attributes?.description ?? at.description ?? d}\n-----`);
    }
  }

  // アプリの文（名前・サブタイトル・プライバシーポリシー）
  const il = (await call("GET", `/appInfos/${info.id}/appInfoLocalizations?limit=50`)).data.find((l) => l.attributes.locale === L.locale);
  if (il) {
    const ia = {};
    for (const k of ["name", "subtitle", "privacyPolicyUrl"]) if (put(il.attributes[k], k)) ia[k] = L[k];
    if (Object.keys(ia).length) { await call("PATCH", `/appInfoLocalizations/${il.id}`, { data: { type: "appInfoLocalizations", id: il.id, attributes: ia } }); console.log("アプリの文を入れた：", Object.keys(ia).join("・")); }
  }

  // 著作権
  const vattr = {};
  if (put(ver.attributes.copyright, "copyright")) vattr.copyright = L.copyright;
  if (Object.keys(vattr).length) { await call("PATCH", `/appStoreVersions/${ver.id}`, { data: { type: "appStoreVersions", id: ver.id, attributes: vattr } }); console.log("著作権を入れた"); }

  // 年齢区分（ファイルの ageRating の値をそのまま入れる。4+ になる答え）
  if (L.ageRating) {
    const age = (await call("GET", `/appInfos/${info.id}/ageRatingDeclaration`)).data;
    const attrs = Object.fromEntries(Object.entries(L.ageRating).filter(([k]) => k in age.attributes));
    await call("PATCH", `/ageRatingDeclarations/${age.id}`, { data: { type: "ageRatingDeclarations", id: age.id, attributes: attrs } });
    console.log("年齢区分の答えを入れた：", Object.keys(attrs).length, "項目");
  }

  // 審査のメモ（連絡先は本人が入れたものに触らない）
  if (L.reviewNotes !== undefined) {
    let rd = null;
    try { rd = (await call("GET", `/appStoreVersions/${ver.id}/appStoreReviewDetail`)).data; } catch { rd = null; }
    if (rd) {
      const ra = {};
      if (put(rd.attributes.notes, "reviewNotes")) ra.notes = L.reviewNotes;
      if (rd.attributes.demoAccountRequired !== false) ra.demoAccountRequired = false;
      if (Object.keys(ra).length) { await call("PATCH", `/appStoreReviewDetails/${rd.id}`, { data: { type: "appStoreReviewDetails", id: rd.id, attributes: ra } }); console.log("審査のメモを入れた"); }
    } else {
      await call("POST", "/appStoreReviewDetails", { data: { type: "appStoreReviewDetails", attributes: { notes: L.reviewNotes, demoAccountRequired: false },
        relationships: { appStoreVersion: { data: { type: "appStoreVersions", id: ver.id } } } } });
      console.log("審査のメモを入れた（新しく）");
    }
  }

  // ビルド（処理が済んだもの。指定がなければいちばん新しいもの）
  if (L.build) {
    const builds = (await call("GET", `/builds?filter[app]=${app.id}&filter[version]=${encodeURIComponent(L.build)}&limit=5`)).data;
    const b = builds[0];
    if (!b) console.log(`ビルド ${L.build} がまだ見つからない`);
    else if (b.attributes.processingState !== "VALID") console.log(`ビルド ${L.build} はまだ処理中（${b.attributes.processingState}）`);
    else {
      if (b.attributes.usesNonExemptEncryption === null) {
        try { await call("PATCH", `/builds/${b.id}`, { data: { type: "builds", id: b.id, attributes: { usesNonExemptEncryption: false } } }); console.log("暗号の申告：使っていない（免除）"); } catch (e) { console.log("暗号の申告は入れられなかった", e.message.slice(0, 160)); }
      }
      await call("PATCH", `/appStoreVersions/${ver.id}/relationships/build`, { data: { type: "builds", id: b.id } });
      console.log(`ビルド ${L.build} を版 ${ver.attributes.versionString} に付けた`);
    }
  }
}

// 審査に出す（本人の「出して」のあとだけ流す）。残っている提出（差し戻し・準備中）があれば使い、版を入れて submitted にする
async function submit(bundleId) {
  const { app, ver } = await load(bundleId);
  const b = (await call("GET", `/appStoreVersions/${ver.id}/build`)).data;
  if (!b) throw new Error("版にビルドが付いていない");
  console.log(`版 ${ver.attributes.versionString}（${ver.attributes.appStoreState}）・ビルド ${b.attributes.version}`);
  const subs = (await call("GET", `/apps/${app.id}/reviewSubmissions?filter[platform]=IOS&filter[state]=READY_FOR_REVIEW,UNRESOLVED_ISSUES&limit=10`)).data;
  let sub = subs[0];
  if (sub) console.log(`残っている提出を使う（${sub.attributes.state}）`);
  else {
    sub = (await call("POST", "/reviewSubmissions", { data: { type: "reviewSubmissions", attributes: { platform: "IOS" }, relationships: { app: { data: { type: "apps", id: app.id } } } } })).data;
    console.log("新しい提出を作った");
  }
  const items = (await call("GET", `/reviewSubmissions/${sub.id}/items?include=appStoreVersion&limit=20`)).data;
  if (!items.some((i) => i.relationships?.appStoreVersion?.data?.id === ver.id)) {
    await call("POST", "/reviewSubmissionItems", { data: { type: "reviewSubmissionItems", relationships: { reviewSubmission: { data: { type: "reviewSubmissions", id: sub.id } }, appStoreVersion: { data: { type: "appStoreVersions", id: ver.id } } } } });
    console.log("版を提出に入れた");
  }
  const r = (await call("PATCH", `/reviewSubmissions/${sub.id}`, { data: { type: "reviewSubmissions", id: sub.id, attributes: { submitted: true } } })).data;
  console.log(`審査に出した：${r.attributes.state}`);
}

const [cmd, file] = process.argv.slice(2);
const main = async () => {
  if (!kid || !iss || !p8) throw new Error("ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8 がまだ入っていない");
  if (cmd === "read") return read("jp.soramemo.app", "ja");
  if (cmd === "submit") return submit("jp.soramemo.app");
  if (cmd === "apply" && file) { await apply("jp.soramemo.app", file); return read("jp.soramemo.app", "ja"); }
  throw new Error("使い方：read / apply <listing.json>");
};
main().catch((e) => { console.error(e.message); process.exit(1); });
