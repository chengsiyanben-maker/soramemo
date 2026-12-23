// 海外の塗装機を「出発したとき」に知らせる（12/4 本人「すべてOK」。中身は _shared/livery_depart.ts、表は移行216）。
//   GET /functions/v1/livery-depart   （cron が5分ごとに呼ぶ。だれが呼んでも、探す時刻になった行と1日200回の上限の分しか引かない）
// 1回の呼び出しで：①見張りの行を作る（1時間に1回）②探す時刻になった行を最大10件、adsb.lol の /v2/callsign で探す（1秒あける・1件10秒まで）
//   ③一覧の海外の塗装機なら、行き先の空港を選んでいる人に1回知らせる（夜の静かな時間を選んだ人には送らない）。
// 出典：機体の位置は adsb.lol（ODbL）。出発地は手の一覧・時刻は推定で、航空会社の発表ではない
import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import webpush from "npm:web-push@3.6.7";
import { sendPush } from "../_shared/send_push.ts";
import { LIVERIES, liveryMap } from "../_shared/liveries.ts";
import { inboundEtaMin, mergeLiveries } from "../_shared/livery_extra.ts";
import { awake } from "../_shared/livery_note.ts";
import { tidyPush } from "../_shared/push_text.ts";
import { adsbLolLookupHeaders, backoffUntil, lookupTake } from "../_shared/adsblol.ts";
import { DAILY_CAP, decide, departKey, departMessage, type Liv, OFFSETS_MIN, originOf, pickFound, planWatch, watchPrefixes } from "../_shared/livery_depart.ts";
import { OPS_AIRPORTS } from "../_shared/ops_core.js";
import { jobGate } from "../_shared/job_gate.ts";

const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });

let JP: Map<string, { lat: number; lon: number; name: string }> | null = null;
async function japan() {
  if (JP) return JP;
  const { data } = await admin.from("airports").select("iata, lat, lon, name").not("iata", "is", null);
  JP = new Map((data ?? []).filter((a) => /^[A-Z]{3}$/.test(a.iata)).map((a) => [a.iata, { lat: a.lat, lon: a.lon, name: a.name }]));
  return JP;
}

let plannedAt = 0;
async function plan() {
  if (Date.now() - plannedAt < 55 * 60_000) return 0;
  const { data, error } = await admin.rpc("livery_depart_cands", { p_prefixes: watchPrefixes() });
  if (error) throw new Error("cands " + error.message);
  const rows = planWatch((data ?? []) as { callsign: string; iata: string; dow: number; mins: number }[], await japan());
  const { data: n, error: e2 } = await admin.rpc("livery_depart_plan", { p_rows: rows });
  if (e2) throw new Error("plan " + e2.message);
  plannedAt = Date.now();
  return n ?? 0;
}

let blockedUntil = 0;
const take = lookupTake(admin);   // 鍵（ADSBLOL_LOOKUP_KEY）は1日900回などの手前まで（移行219）。超えたら鍵なし
async function lookup(cs: string) {
  if (Date.now() < blockedUntil) throw new Error("adsb.lol backoff");
  const { headers } = await adsbLolLookupHeaders("livery-depart", take);
  const r = await fetch(`https://api.adsb.lol/v2/callsign/${encodeURIComponent(cs)}`, { headers, signal: AbortSignal.timeout(10000) });
  if (r.status === 429 || r.status === 420) { blockedUntil = backoffUntil(Date.now(), r.headers.get("retry-after")); await r.body?.cancel(); throw new Error("adsb.lol " + r.status); }
  if (!r.ok) { await r.body?.cancel(); throw new Error("adsb.lol " + r.status); }
  return await r.json();
}

async function liveries(): Promise<Map<string, Liv>> {
  const { data, error } = await admin.from("livery_extra").select("reg, name, airline, kind, src, from_day, until_day").limit(1000);
  return liveryMap(new Date(), error ? LIVERIES : mergeLiveries(LIVERIES, data)) as Map<string, Liv>;
}

async function send(livery: Liv, row: { callsign: string; dest: string; usual_arr: string }, m: ReturnType<typeof departMessage>) {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return 0;
  // 二重にしない：日本のまわりで見えたときの知らせ（airport-traffic の notifyInbound）は、この印が20時間以内にあれば送らない
  await admin.from("livery_notified").upsert({ reg: livery.reg, iata: departKey(row.callsign), notified_at: new Date().toISOString() });
  const { data: all } = await admin.from("push_subs").select("id, endpoint, p256dh, auth, quiet_night").contains("sp_airports", [row.dest]);
  const subs = awake(all ?? []);
  if (!subs.length) return 0;
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  const body = JSON.stringify(tidyPush(m));
  let sent = 0;
  for (const s of subs) {
    try { await sendPush(s, body, { TTL: 3600 }); sent++; }
    catch (e) { const code = (e as { statusCode?: number }).statusCode; if (code === 404 || code === 410) await admin.from("push_subs").delete().eq("id", s.id); }
  }
  return sent;
}

Deno.serve(async (req) => {
  const no = await jobGate(req, admin); if (no) return no;   // 定期の仕事だけ
  const out = { planned: 0, asked: 0, notified: 0, sent: 0, errors: 0 };
  try { out.planned = await plan(); } catch (e) { console.error("livery-depart plan", e); out.errors++; }
  const { data: due, error } = await admin.rpc("livery_depart_due", { p_limit: 10, p_cap: DAILY_CAP });
  if (error) { console.error("livery-depart due", error.message); return json({ ...out, error: "due" }, 500); }
  if (!due?.length) return json(out);
  const [livs, jp] = await Promise.all([liveries(), japan()]);
  const started = Date.now();
  for (const row of due as { day: string; callsign: string; dest: string; origin: string; usual_arr: string; dep_est: string; tries: number }[]) {
    if (Date.now() - started > 35_000) break;   // 呼び出しの時間（cron の50秒）に収める。残りは次の回（next_at は進んでいるので、その回は飛ばす）
    if (out.asked) await new Promise((r) => setTimeout(r, 1000));   // 続けて問い合わせるときは1秒あける
    let j;
    try { j = await lookup(row.callsign); out.asked++; } catch (e) { console.error("livery-depart lookup", row.callsign, String(e)); out.errors++; if (Date.now() < blockedUntil) break; continue; }
    const dest = jp.get(row.dest);
    if (!dest) { await admin.rpc("livery_depart_mark", { p_day: row.day, p_callsign: row.callsign, p_result: "missed" }); continue; }
    const now = Date.now(), last = row.tries >= OFFSETS_MIN.length;
    const f = pickFound(j, row.callsign), d = decide(f, row, livs, dest, now, last);
    if (d.act === "wait") { if (last) await admin.rpc("livery_depart_mark", { p_day: row.day, p_callsign: row.callsign, p_result: "missed" }); continue; }
    if (d.act === "done") { await admin.rpc("livery_depart_mark", { p_day: row.day, p_callsign: row.callsign, p_result: d.why, p_reg: f?.reg ?? null }); continue; }
    const usualJ = Math.floor(((Date.parse(row.usual_arr) + 9 * 3600_000) % 86400_000) / 60_000);
    const etaMs = now + inboundEtaMin(d.km, f?.kt, usualJ, now) * 60_000;
    // deno-lint-ignore no-explicit-any
    const destName = (OPS_AIRPORTS as any)[row.dest]?.name ?? dest.name ?? row.dest;
    const m = departMessage({ callsign: row.callsign, livery: d.livery, originName: d.originNamed ? originOf(row.callsign)?.name ?? null : null, dest: row.dest, destName, etaMs });
    out.notified++;
    try { out.sent += await send(d.livery, row, m); } catch (e) { console.error("livery-depart send", e); out.errors++; }
    await admin.rpc("livery_depart_mark", { p_day: row.day, p_callsign: row.callsign, p_result: "notified", p_reg: f?.reg ?? null, p_origin_named: d.originNamed });
  }
  console.log("livery-depart", JSON.stringify(out));
  return json(out);
});
