// 開発用の証明書（Apple Development）のうち、GitHub の Mac が組み立てのたびに API で作ったものを消す（12/20 上限に達して組み立てが止まったため。本人がカードで了承）
//   配布用（Apple Distribution）と、名前に「Created via API」がない証明書（本人の Mac の Xcode が作ったもの）には触れない
//   鍵は ASC_KEY_ID・ASC_ISSUER_ID・ASC_KEY_P8
import { jwt, normalizeP8 } from "./asc_screenshots.mjs";
const API = "https://api.appstoreconnect.apple.com/v1";
const { ASC_KEY_ID: kid = "", ASC_ISSUER_ID: iss = "", ASC_KEY_P8: p8 = "" } = process.env;
const token = () => jwt(kid.trim(), iss.trim(), normalizeP8(p8));
async function call(method, url) {
  const r = await fetch(API + url, { method, headers: { Authorization: `Bearer ${token()}` } });
  const t = await r.text();
  if (!r.ok) throw new Error(`${method} ${url.split("?")[0]} → ${r.status} ${t.slice(0, 300)}`);
  return t ? JSON.parse(t) : null;
}
const main = async () => {
  if (!kid || !iss || !p8) throw new Error("鍵がまだ入っていない");
  const all = (await call("GET", "/certificates?limit=200&fields[certificates]=name,displayName,certificateType,expirationDate")).data;
  for (const c of all) console.log(`証明書 ${c.attributes.certificateType}・${c.attributes.displayName || ""}・${c.attributes.name || ""}・期限 ${String(c.attributes.expirationDate).slice(0, 10)}`);
  const dev = all.filter((c) => /DEVELOPMENT/.test(c.attributes.certificateType || "") && /Created via API/i.test(`${c.attributes.name} ${c.attributes.displayName}`));
  console.log(`消す：開発用で API が作ったもの ${dev.length} 件`);
  for (const c of dev) { await call("DELETE", `/certificates/${c.id}`); console.log(`消した ${c.attributes.displayName || c.id}`); }
};
main().catch((e) => { console.error(e.message); process.exit(1); });
