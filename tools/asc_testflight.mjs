// TestFlight の内部テストに、アカウントの持ち主（Account Holder）を入れる（12/8 本人の iPhone で「招待が必要」と出たため）
//   node tools/asc_testflight.mjs <bundleId>
//   内部テストのグループ「自分」（全部のビルドを見られる）がなければ作り、App Store Connect の利用者のうち ACCOUNT_HOLDER を入れる。
//   メールアドレスはログに出さない（先頭1文字と @ のあとだけ）。鍵は ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8
import { jwt, normalizeP8 } from "./asc_screenshots.mjs";
const API = "https://api.appstoreconnect.apple.com/v1";
const { ASC_KEY_ID: kid = "", ASC_ISSUER_ID: iss = "", ASC_KEY_P8: p8 = "" } = process.env;
const token = () => jwt(kid.trim(), iss.trim(), normalizeP8(p8));
async function call(method, url, body) {
  const r = await fetch(API + url, { method, headers: { Authorization: `Bearer ${token()}`, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
  const t = await r.text();
  if (!r.ok) throw new Error(`${method} ${url.split("?")[0]} → ${r.status} ${t.slice(0, 500)}`);
  return t ? JSON.parse(t) : null;
}
const mask = (e) => String(e).replace(/^(.).*@/, "$1…@");
const main = async () => {
  if (!kid || !iss || !p8) throw new Error("鍵がまだ入っていない");
  const bundleId = process.argv[2] || "jp.soramemo.app";
  const app = (await call("GET", `/apps?filter[bundleId]=${encodeURIComponent(bundleId)}&limit=1`)).data[0];
  const groups = (await call("GET", `/apps/${app.id}/betaGroups?limit=50`)).data;
  console.log("今のグループ：", groups.map((g) => `${g.attributes.name}（${g.attributes.isInternalGroup ? "内部" : "外部"}）`).join("、") || "なし");
  let g = groups.find((x) => x.attributes.isInternalGroup);
  if (!g) {
    g = (await call("POST", "/betaGroups", { data: { type: "betaGroups", attributes: { name: "自分", isInternalGroup: true, hasAccessToAllBuilds: true },
      relationships: { app: { data: { type: "apps", id: app.id } } } } })).data;
    console.log("内部テストのグループ「自分」を作った");
  }
  const users = (await call("GET", `/users?limit=50`)).data;
  const owner = users.find((u) => (u.attributes.roles || []).includes("ACCOUNT_HOLDER")) || users[0];
  if (!owner) throw new Error("利用者が見つからない");
  const email = owner.attributes.username;
  const inGroup = (await call("GET", `/betaGroups/${g.id}/betaTesters?limit=200`)).data;
  if (inGroup.some((t) => (t.attributes.email || "").toLowerCase() === email.toLowerCase())) { console.log(`${mask(email)} はもうグループにいる`); }
  else {
    await call("POST", "/betaTesters", { data: { type: "betaTesters", attributes: { email, firstName: owner.attributes.firstName || "", lastName: owner.attributes.lastName || "" },
      relationships: { betaGroups: { data: [{ type: "betaGroups", id: g.id }] } } } });
    console.log(`${mask(email)} を内部テストに入れた（招待のメールが届く）`);
  }
  const ga = (await call("GET", `/betaGroups/${g.id}`)).data.attributes;
  console.log(`グループ ${ga.name}：全部のビルド=${ga.hasAccessToAllBuilds}`);
};
main().catch((e) => { console.error(e.message); process.exit(1); });
