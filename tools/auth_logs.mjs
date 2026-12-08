// Supabase のログインの記録から、コードを送る求め（/otp）を出す（12/8 本人に覚えのないコードが届いたため）
//   メールは先頭1文字と @ のあと、IP は前半だけ。環境変数 SUPABASE_ACCESS_TOKEN・REF
const { SUPABASE_ACCESS_TOKEN: tok, REF: ref } = process.env;
const end = new Date(), start = new Date(Date.now() - 12 * 3600e3);
const sql = process.env.PROBE ? "select * from logs limit 2" : "select timestamp, event_message from logs where source = 'auth' order by timestamp desc limit 1000";
const u = new URL(`https://api.supabase.com/v1/projects/${ref}/analytics/endpoints/logs`);
u.searchParams.set("sql", sql); u.searchParams.set("iso_timestamp_start", start.toISOString()); u.searchParams.set("iso_timestamp_end", end.toISOString());
const r = await fetch(u, { headers: { Authorization: `Bearer ${tok}` } });
if (!r.ok) { console.error("読めない", r.status, (await r.text()).slice(0, 300)); process.exit(1); }
const j = await r.json();
if (j.error) { console.error("エラー", JSON.stringify(j.error).slice(0, 300)); process.exit(1); }
const mask = (e) => String(e || "").replace(/^(.).*@/, "$1…@");
const ip = (a) => String(a || "").replace(/\.\d+\.\d+$/, ".x.x").replace(/(:[0-9a-f]*){4}$/i, ":…");
const ts = (t) => new Date(typeof t === "number" ? t / 1000 : t).toLocaleString("ja-JP", { timeZone: "Asia/Tokyo" });
if (process.env.PROBE) { for (const x of j.result || []) console.log("列", Object.keys(x).join(","), JSON.stringify(Object.fromEntries(Object.entries(x).map(([k, v]) => [k, typeof v === "string" ? v.slice(0, 40) : typeof v])))); process.exit(0); }
let n = 0; const kinds = {};
console.log("行の数", (j.result || []).length, "出どころ", [...new Set((j.result || []).map((x) => x.source_name))].join(","));
for (const row of j.result || []) {
  let m; try { m = JSON.parse(row.event_message); } catch { continue; }
  const path = m.path || "", act = m.action || m.msg || "";
  kinds[path || act] = (kinds[path || act] || 0) + 1;
  if (!/otp|verify|magiclink|mail|login|token/i.test(path + " " + act)) continue;
  n++;
  console.log([ts(row.timestamp), m.method || "", path, m.status || "", act, mask(m.actor_username || m.traits?.user_email || m.email), ip(m.remote_addr), String(m.referer || "").slice(0, 40), String(m.user_agent || "").slice(0, 50)].join(" | "));
}
console.log(`該当 ${n} 件。種類の数：`, JSON.stringify(kinds).slice(0, 800));
