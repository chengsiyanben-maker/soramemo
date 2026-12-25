// 乗る便の人だけへの知らせ（搭乗口の変更・前の便の遅れ・特別塗装機の予定）を送る。odpt-status?fast=1 が毎分呼ぶ。中身を決めるのは trip_notes.ts
import webpush from "npm:web-push@3.6.7";
import type { SupabaseClient } from "npm:@supabase/supabase-js@2.117.2";
import { sendPush } from "./send_push.ts";
import { quietNow } from "./go_around.ts";
import { tidyPush } from "./push_text.ts";
import { GATE_AHEAD_H, gateNote, type Inbound, inboundNote, liveryNote, noForms, normNo, tripGkey, tripKey, type TripNote, type TripRow } from "./trip_notes.ts";

const MIN = 60_000, INBOUND_MAX = 30;   // 前の便を調べるのは1回に30便まで（出発が近い便から）
type Sub = { id: number; endpoint: string; p256dh: string; auth: string; flights: string[] | null };

export async function notifyTrips(admin: SupabaseClient, now = Date.now()): Promise<number> {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return 0;
  const { data: all } = await admin.from("push_subs").select("id, endpoint, p256dh, auth, flights").neq("flights", "{}").limit(5000);
  // 今日と明日の便だけ（日本時間）。先の日の予定は、近づくまで何も調べない
  const day = (t: number) => new Date(t + 9 * 3600_000).toISOString().slice(0, 10), near = new Set([day(now - 864e5), day(now), day(now + 864e5)]);
  const byKey = new Map<string, Sub[]>();
  for (const s of (all ?? []) as Sub[]) for (const f of new Set((s.flights ?? []).map((k) => { const [no, d] = k.split("@"); return `${normNo(no)}@${d}`; })))
    if (near.has(f.split("@")[1])) byKey.set(f, [...(byKey.get(f) ?? []), s]);
  if (!byKey.size) return 0;
  const nos = [...new Set([...byKey.keys()].flatMap((k) => noForms(k.split("@")[0])))];
  const rows: TripRow[] = [];
  for (let i = 0; i < nos.length; i += 300) {
    const { data } = await admin.from("flight_schedule").select("id, svc_date, flight, dep, arr, std, etd, atd, dep_status, dep_gate, dep_gate_prev")
      .in("flight", nos.slice(i, i + 300)).in("svc_date", [...near]).gte("std", new Date(now - 6 * 60 * MIN).toISOString()).lte("std", new Date(now + 36 * 60 * MIN).toISOString()).limit(1000);
    rows.push(...((data ?? []) as TripRow[]).filter((r) => byKey.has(tripKey(r))));
  }
  if (!rows.length) return 0;
  const { data: aps } = await admin.from("airports").select("iata, name").not("iata", "is", null);
  const nm = new Map(((aps ?? []) as { iata: string; name: string }[]).map((a) => [a.iata, String(a.name).replace(/国際空港$|空港$/, "").replace(/^.*（(.+)）$/, "$1")]));
  const names = (i: string) => nm.get(i) ?? i;

  const notes: { r: TripRow; n: TripNote }[] = [];
  const add = (r: TripRow, n: TripNote | null) => { if (n) notes.push({ r, n }); };
  const soon = rows.filter((r) => Date.parse(r.std) < now + GATE_AHEAD_H * 60 * MIN).sort((a, b) => Date.parse(a.std) - Date.parse(b.std));
  for (const r of soon) add(r, gateNote(r, now, names));
  // 前の便は3分に1回だけ調べる
  if (Math.floor(now / MIN) % 3 === 0) {
    const l = soon.filter((r) => !(r.atd && Date.parse(r.atd) <= now) && Date.parse(r.std) > now - 60 * MIN).slice(0, INBOUND_MAX);
    for (let i = 0; i < l.length; i += 5) await Promise.all(l.slice(i, i + 5).map(async (r) => {
      const { data } = await admin.rpc("inbound_aircraft", { p_flight: r.flight, p_dep: r.dep });
      add(r, inboundNote(r, data as Inbound, now, names));
    }));
  }
  // 特別塗装機の予定は急がないので、夜（23〜7時）は送らず朝に送る
  if (!quietNow(now)) {
    const { data: pl } = await admin.from("livery_plans").select("schedule_id, livery").in("schedule_id", rows.map((r) => r.id));
    const liv = new Map(((pl ?? []) as { schedule_id: number; livery: string }[]).map((p) => [p.schedule_id, p.livery]));
    for (const r of rows) add(r, liveryNote(r, liv.get(r.id) ?? "", now, names));
  }
  if (!notes.length) return 0;

  // 同じ人・同じ便・同じ種類は1件だけ
  const cand = new Map<string, { s: Sub; r: TripRow; n: TripNote }>();
  for (const { r, n } of notes) for (const s of byKey.get(tripKey(r)) ?? []) cand.set(`${s.id}|${tripGkey(r)}|${n.kind}`, { s, r, n });
  const { data: ok, error } = await admin.rpc("trip_push_claim", { p: [...cand.values()].map(({ s, r, n }) =>
    ({ sub_id: s.id, gkey: tripGkey(r), kind: n.kind, svc_date: r.svc_date, val: n.val, num: n.num, first: n.first })) });
  if (error) { console.error("trip_push_claim", error.message); return 0; }
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  let sent = 0; const gone = new Set<number>();
  for (const o of (ok ?? []) as { sub_id: number; gkey: string; kind: string }[]) {
    const c = cand.get(`${o.sub_id}|${o.gkey}|${o.kind}`); if (!c || gone.has(c.s.id)) continue;
    try {
      await sendPush(c.s, JSON.stringify(tidyPush({ title: c.n.title, body: c.n.body, tag: `tp-${o.kind}-${o.gkey}`, renotify: true, url: `./#ops-${c.r.dep}` })), { TTL: 3600, urgency: o.kind === "livery" ? "normal" : "high" });
      sent++;
    } catch (e) {
      const code = (e as { statusCode?: number }).statusCode;
      if (code === 404 || code === 410) { gone.add(c.s.id); await admin.from("push_subs").delete().eq("id", c.s.id); }   // 購読が切れている
      else console.error("trip push", String(e));
    }
  }
  return sent;
}
