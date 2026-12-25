// 航空会社の運航情報（ODPT。JAL・ANA グループの出発・到着）から、欠航・遅れ・ダイバート・引き返しを見つけてお知らせ（flight_alerts）と通知にし、
// 便ごとの実際の時刻・状態・搭乗口を予定の便（flight_schedule）に残す（フライトの記録の照合・便の候補に使う）。
//   GET /functions/v1/odpt-status         （pg_cron が5分ごとに呼ぶ。何度呼ばれても、ODPT に問い合わせるのは4分に1回）
//   GET /functions/v1/odpt-status?fast=1  （pg_cron が毎分呼ぶ。「この便に乗る」で選ばれた便の空港だけを見て、遅れをすぐ知らせる。ODPT への問い合わせは1回に6件まで・50秒に1回）
//   GET /functions/v1/odpt-status?diag=1  （運営の確認用：ODPT が返してくる項目の名前と状態の値の一覧だけを返す。便のデータは返さない）
//   GET /functions/v1/odpt-status?diag=2  （運営の確認用：お知らせの文のうち「運航」を含むもの（特別塗装機で飛ぶ便など）の言い回しの一覧）
// 特別塗装機で飛ぶ予定の便（お知らせの文に「〇〇で運航いたします」）は livery_plans に残し、その空港の特別塗装機の通知を申し込んでいる人へ、飛ぶ前に1回知らせる
// 条件付き運航（お知らせの文に「雪のため引き返すことがあります」など）は kind=conditional のお知らせにし、「この便に乗る」の人にだけ知らせる。文が消えたらお知らせも消す
// 便ごとのお知らせの文（理由など）は flight_schedule.dep_note・arr_note に残し、空港の案内板（airport_board）に出す（12/14）
// 機体の位置からの推定ではないので、お知らせに「推定」は付けず「航空会社の運航情報」と書く。
import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import { liveryPlans, odptStatus } from "../_shared/odpt_status.ts";
import { notifyFlights, sendSpPush } from "../_shared/alert_push.ts";
import { liveryTag, quietWindow } from "../_shared/livery_note.ts";
import { quietNow } from "../_shared/go_around.ts";
import { fastTargets } from "../_shared/odpt_fast.ts";
import { noForms, normNo } from "../_shared/trip_notes.ts";
import { notifyTrips } from "../_shared/trip_push.ts";
import { LIVERIES } from "../_shared/liveries.ts";
import { feedDates, putFeedDates } from "../_shared/odpt_date.ts";
import { jobGate } from "../_shared/job_gate.ts";

const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
const ODPT_KEY = Deno.env.get("ODPT_CONSUMER_KEY") ?? "";
const ODPT = "https://api.odpt.org/api/v4";
const OPERATORS = ["JAL", "ANA"];
const JSON_HEADERS = { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" };
const MIN = 60_000;

// 特別塗装機の予定の知らせ。tag は便名（飛んでいる・着陸に向かっている と同じ通知の書き換え）
const planMessage = (p: { flight: string; livery: string; dep: string; std: string }, dn: string, an: string, hm: (t: string) => string) => ({
  title: `★${p.livery}（予定）`, tag: liveryTag({ flight: p.flight }), renotify: true, url: `./#ops-${p.dep}`,
  body: `${p.livery}が、${hm(p.std)} ${dn}発の${p.flight}（${an}行き）で飛ぶ予定です（航空会社の運航情報）。`,
});

async function odpt(type: "Departure" | "Arrival", op: string, airport?: string): Promise<unknown[]> {
  if (!OPERATORS.includes(op)) return [];
  const u = new URL(`${ODPT}/odpt:FlightInformation${type}`);
  u.searchParams.set("odpt:operator", `odpt.Operator:${op}`);
  if (airport) u.searchParams.set(type === "Departure" ? "odpt:departureAirport" : "odpt:arrivalAirport", `odpt.Airport:${airport}`);
  u.searchParams.set("acl:consumerKey", ODPT_KEY);
  const r = await fetch(u, { headers: { "User-Agent": "soramemo (odpt-status)" }, signal: AbortSignal.timeout(20000) });
  if (!r.ok) throw new Error(`odpt ${op} ${airport ?? "all"} ${r.status}`);
  const j = await r.json();
  return Array.isArray(j) ? j : [];
}

// 会社ごとに全空港の便をまとめて取る。まとめて取れないときは、空港ごとに取る
async function fetchAll(type: "Departure" | "Arrival", airports: string[], errors: string[]) {
  const items: unknown[] = [];
  for (const op of OPERATORS) {
    try {
      let l = await odpt(type, op);
      if (!l.length) { l = []; for (const ap of airports) { try { l.push(...await odpt(type, op, ap)); } catch (e) { errors.push(String(e)); } } }
      items.push(...l);
    } catch (e) { errors.push(String(e)); }
  }
  return items;
}

// お知らせを入れる・書き直す（flight_alerts_put）。入った・書き直した便の schedule_id を返す
async function putAlerts(alerts: { schedule_id: number }[]) {
  if (!alerts.length) return { changed: [] as number[], error: null };
  const { data, error } = await admin.rpc("flight_alerts_put", { p: alerts.map((a) => ({ ...a, official: true })) });
  return { changed: [...new Set((data ?? []).map((r: { schedule_id: number }) => r.schedule_id))] as number[], error };
}

// 条件付き運航のお知らせ（conditional）のうち、今回の運航情報で文が消えた便のものを消す（雪がやんで条件が外れたなど）。
// 今回の運航情報に出てきた便（updates）で、条件付き運航のお知らせが出なかった便だけ。運航情報に出てこなかった便は消さない
async function clearConditional(alerts: { schedule_id: number; kind: string }[], updates: { id: number }[], errors: string[]) {
  const { data } = await admin.from("flight_alerts").select("schedule_id").eq("kind", "conditional").limit(2000);
  const seen = new Set(updates.map((u) => u.id)), still = new Set(alerts.filter((a) => a.kind === "conditional").map((a) => a.schedule_id));
  const gone = [...new Set((data ?? []).map((r) => Number(r.schedule_id)))].filter((id) => seen.has(id) && !still.has(id));
  for (let i = 0; i < gone.length; i += 200) {
    const { error } = await admin.from("flight_alerts").delete().eq("kind", "conditional").in("schedule_id", gone.slice(i, i + 200));
    if (error) errors.push("cond " + error.message);
  }
  return gone.length;
}

// 「この便に乗る」で選ばれた便だけを毎分見る（遅れが出たらすぐ知らせる）。選ばれた便がなければ ODPT に問い合わせない
async function fast() {
  const { data: run } = await admin.from("odpt_status_runs").update({ ran_at: new Date().toISOString() })
    .eq("id", 2).lt("ran_at", new Date(Date.now() - 50_000).toISOString()).select("id");
  if (!run?.length) return new Response(JSON.stringify({ skipped: "recent" }), { headers: JSON_HEADERS });
  const now = Date.now();
  // 乗る便の人だけへの知らせ（搭乗口の変更・前の便の遅れ・特別塗装機の予定）。失敗しても、遅れの知らせは続ける
  const trips = async () => { try { return await notifyTrips(admin); } catch (e) { console.error("trips", e); return 0; } };
  const { data: subs } = await admin.from("push_subs").select("flights").neq("flights", "{}").limit(5000);
  const keys = [...new Set(((subs ?? []) as { flights: string[] | null }[]).flatMap((s) => s.flights ?? []))].filter((k) => /^[A-Z0-9]{2}\d{1,4}[A-Z]?@\d{4}-\d{2}-\d{2}$/.test(k));
  if (!keys.length) return new Response(JSON.stringify({ fast: 0 }), { headers: JSON_HEADERS });
  // 時刻表の便名は NH061 のように0が付くことがある。画面からの申し込みは NH61
  const flights = [...new Set(keys.flatMap((k) => noForms(k.split("@")[0])))], dates = [...new Set(keys.map((k) => k.split("@")[1]))];
  const { data: rows } = await admin.from("flight_schedule").select("id, svc_date, flight, dep, arr, std, sta, source, atd, ata")
    .in("flight", flights).in("svc_date", dates).gte("std", new Date(now - 8 * 60 * MIN).toISOString()).lte("std", new Date(now + 4 * 60 * MIN).toISOString()).limit(500);
  const want = new Set(keys.map((k) => { const [no, d] = k.split("@"); return `${normNo(no)}@${d}`; }));
  const mine = (rows ?? []).filter((r) => want.has(`${normNo(r.flight)}@${r.svc_date}`) && !r.ata);
  const { calls, scheds } = fastTargets(mine, now, 6);
  if (!calls.length) return new Response(JSON.stringify({ fast: mine.length, calls: 0, trips: await trips() }), { headers: JSON_HEADERS });
  const errors: string[] = [], depItems: unknown[] = [], arrItems: unknown[] = [];
  await Promise.all(calls.map(async (c) => {
    try { (c.type === "Departure" ? depItems : arrItems).push(...await odpt(c.type, c.op, c.airport)); } catch (e) { errors.push(String(e)); }
  }));
  const { data: aps } = await admin.from("airports").select("iata, name").in("iata", [...new Set(scheds.flatMap((x) => [x.dep, x.arr]))]);
  const names = new Map((aps ?? []).map((a) => [a.iata, String(a.name).replace(/国際空港$|空港$/, "").replace(/^.*（(.+)）$/, "$1")]));
  const { alerts, updates } = odptStatus(depItems, arrItems, scheds, (i) => names.get(i) ?? i, Date.now());
  const cancelled = alerts.filter((a) => a.kind === "cancel").map((a) => a.schedule_id);
  if (cancelled.length) await admin.from("flight_alerts").delete().in("schedule_id", cancelled).in("kind", ["delay_dep", "delay_arr", "no_takeoff"]);
  if (updates.length) { const { error } = await admin.rpc("apply_flight_status", { p: updates }); if (error) errors.push("apply " + error.message); }
  await clearConditional(alerts, updates, errors);
  const { changed, error } = await putAlerts(alerts);
  if (error) errors.push("put " + error.message);
  const pushed = await notifyFlights(admin, changed);
  return new Response(JSON.stringify({ fast: mine.length, calls: calls.length, alerts: alerts.length, new: changed.length, pushed, trips: await trips(), errors: errors.slice(0, 3) }), { headers: JSON_HEADERS });
}

Deno.serve(async (req) => {
  const no = await jobGate(req, admin); if (no) return no;   // 定期の仕事だけ
  try {
    if (!ODPT_KEY) return new Response(JSON.stringify({ skipped: "no key" }), { headers: JSON_HEADERS });
    if (new URL(req.url).searchParams.get("diag") === "1") {
      // 運営の確認用：項目の名前と、状態の値（何種類あるか）だけ。羽田の分だけ見る
      const errors: string[] = [], keys = new Map<string, number>(), status = new Map<string, number>(), notes = new Set<string>();
      for (const type of ["Departure", "Arrival"] as const) for (const op of OPERATORS) {
        try { for (const x of await odpt(type, op, "HND") as Record<string, unknown>[]) {
          for (const k of Object.keys(x)) keys.set(`${type}:${k}`, (keys.get(`${type}:${k}`) ?? 0) + 1);
          const v = String(x["odpt:flightStatus"] ?? "（なし）"); status.set(`${type}:${v}`, (status.get(`${type}:${v}`) ?? 0) + 1);
          for (const k of ["odpt:flightInformationSummary", "odpt:flightInformationText"]) if (x[k] != null && notes.size < 12) notes.add(`${type}:${k}:${JSON.stringify(x[k]).slice(0, 160)}`);
        } } catch (e) { errors.push(String(e)); }
      }
      return new Response(JSON.stringify({ keys: Object.fromEntries(keys), status: Object.fromEntries(status), notes: [...notes], errors }), { headers: JSON_HEADERS });
    }
    if (new URL(req.url).searchParams.get("diag") === "2") {
      const errors: string[] = [], texts = new Map<string, number>();
      for (const x of await fetchAll("Departure", [], errors) as Record<string, unknown>[]) {
        const t = x["odpt:flightInformationText"] as Record<string, string> | string | undefined;
        const ja = typeof t === "string" ? t : t?.ja ?? "";
        if (/運航/.test(ja)) texts.set(ja.slice(0, 80), (texts.get(ja.slice(0, 80)) ?? 0) + 1);
      }
      return new Response(JSON.stringify({ texts: Object.fromEntries([...texts].slice(0, 40)), errors }), { headers: JSON_HEADERS });
    }
    if (new URL(req.url).searchParams.get("fast") === "1") return await fast();
    // 4分に1回だけ
    const { data: run } = await admin.from("odpt_status_runs").update({ ran_at: new Date().toISOString() })
      .eq("id", 1).lt("ran_at", new Date(Date.now() - 4 * MIN).toISOString()).select("id");
    if (!run?.length) return new Response(JSON.stringify({ skipped: "recent" }), { headers: JSON_HEADERS });

    // 見る便：定刻が6時間前から30時間後まで（遅れ・欠航は近い便、特別塗装機の予定は翌日の便まで）
    const now = Date.now();
    const { data: rows } = await admin.from("flight_schedule").select("id, svc_date, flight, dep, arr, std, sta")
      .gte("std", new Date(now - 6 * 60 * MIN).toISOString()).lte("std", new Date(now + 30 * 60 * MIN).toISOString()).limit(8000);
    const scheds = (rows ?? []).map((r) => ({ id: r.id, flight: r.flight, dep: r.dep, arr: r.arr, std: Date.parse(r.std), sta: Date.parse(r.sta), svc: r.svc_date }));
    if (!scheds.length) return new Response(JSON.stringify({ watching: 0 }), { headers: JSON_HEADERS });
    const { data: aps } = await admin.from("airports").select("iata, name").not("iata", "is", null);
    const names = new Map((aps ?? []).map((a) => [a.iata, String(a.name).replace(/国際空港$|空港$/, "").replace(/^.*（(.+)）$/, "$1")]));

    const errors: string[] = [];
    const depItems = await fetchAll("Departure", [...new Set(scheds.map((x) => x.dep))], errors);
    const arrItems = await fetchAll("Arrival", [...new Set(scheds.map((x) => x.arr))], errors);
    // ODPT のデータの時刻（dc:date）を種類・航空会社ごとに残す（画面で「○時○分 時点」と出すため。失敗しても続ける）
    const fdErr = await putFeedDates(admin, [...feedDates("FlightInformationDeparture", depItems, OPERATORS), ...feedDates("FlightInformationArrival", arrItems, OPERATORS)]);
    if (fdErr) errors.push(fdErr);
    const { alerts, updates } = odptStatus(depItems, arrItems, scheds, (i) => names.get(i) ?? i, Date.now());
    // 欠航の便に出ていた推定の遅れ・飛行中のお知らせは消す（別の機体と取り違えたもの）
    const cancelled = alerts.filter((a) => a.kind === "cancel").map((a) => a.schedule_id);
    if (cancelled.length) await admin.from("flight_alerts").delete().in("schedule_id", cancelled).in("kind", ["delay_dep", "delay_arr", "no_takeoff"]);
    // 便ごとの実際の時刻・状態・搭乗口を残す（一度入った実際の時刻は消さない）
    if (updates.length) { const { error } = await admin.rpc("apply_flight_status", { p: updates }); if (error) errors.push("apply " + error.message); }
    const condCleared = await clearConditional(alerts, updates, errors);
    // 同じ便・同じ種類のお知らせは1行（航空会社の運航情報は推定を上書きする。遅れが変わったら書き直す）。通知は1つの便につき1件にまとめる
    const { changed, error: putErr } = await putAlerts(alerts);
    if (putErr) throw putErr;
    const fresh = changed;
    const pushed = await notifyFlights(admin, changed);

    // 特別塗装機で飛ぶ予定の便：新しく見つかった便だけ、飛ぶ前に知らせる
    const plans = liveryPlans(depItems, scheds, LIVERIES.filter((l) => l.kind !== "alliance").map((l) => l.name));
    let planNew = 0;
    if (plans.length) {
      const { data: ins, error } = await admin.from("livery_plans").upsert(plans, { onConflict: "schedule_id", ignoreDuplicates: true }).select("schedule_id");
      if (error) errors.push("plans " + error.message);
      const added = new Set((ins ?? []).map((r) => r.schedule_id));
      const hm = (t: string) => { const d = new Date(Date.parse(t) + 9 * 3600_000); return `${d.getUTCHours()}:${String(d.getUTCMinutes()).padStart(2, "0")}`; };
      for (const p of plans) {
        if (!added.has(p.schedule_id) || Date.parse(p.std) < now) continue;
        planNew++;
        const dn = names.get(p.dep) ?? p.dep, an = names.get(p.arr) ?? p.arr;
        try {
          await sendSpPush(admin, [p.dep, p.arr], planMessage(p, dn, an, hm));
        } catch (e) { errors.push("plan push " + String(e)); }
      }
    }
    // 夜の静かな時間（23〜7時）に見つかった予定は、7時をすぎたら静かな時間を選んだ人へ1回だけ送る（まだ出発の前の便だけ。quiet_push_at で1回に）
    if (!quietNow(now)) {
      const w = quietWindow(now);
      const { data: late, error } = await admin.from("livery_plans").update({ quiet_push_at: new Date(now).toISOString() })
        .is("quiet_push_at", null).gte("created_at", w.from).lt("created_at", w.to).gt("std", new Date(now).toISOString())
        .select("schedule_id, flight, dep, arr, std, livery");
      if (error) errors.push("plans late " + error.message);
      const hm = (t: string) => { const d = new Date(Date.parse(t) + 9 * 3600_000); return `${d.getUTCHours()}:${String(d.getUTCMinutes()).padStart(2, "0")}`; };
      for (const p of late ?? []) {
        try { await sendSpPush(admin, [p.dep, p.arr], planMessage(p, names.get(p.dep) ?? p.dep, names.get(p.arr) ?? p.arr, hm), "quiet"); }
        catch (e) { errors.push("plan late push " + String(e)); }
      }
    }
    return new Response(JSON.stringify({ watching: scheds.length, dep: depItems.length, arr: arrItems.length, updated: updates.length, alerts: alerts.length, new: fresh.length, pushed, plans: plans.length, plan_new: planNew, cond_cleared: condCleared, errors: errors.slice(0, 3) }), { headers: JSON_HEADERS });
  } catch (e) {
    console.error(e);
    return new Response(JSON.stringify({ error: "failed" }), { status: 500, headers: JSON_HEADERS });
  }
});
