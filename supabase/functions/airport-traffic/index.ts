// 空港の周りを今飛んでいる機体と、通ってきた線（羽田・成田・伊丹・関西・新千歳・福岡・那覇・中部・仙台・広島・松山・熊本・長崎・鹿児島）。
//   GET /functions/v1/airport-traffic?iata=HND
//   GET /functions/v1/airport-traffic?iata=RECORD   （記録用。14空港の線を足すだけ）
// 位置は adsb.lol（有志の受信機による ADS-B のオープンデータ）。実際より数秒〜十数秒遅れる。ログインは不要。
// OpenSky は Supabase のサーバーから届かないため使わない。
// 配信元に負担をかけないよう、adsb.lol に問い合わせるのは記録の処理（30秒ごとに3回）だけにする（11/7）。
// 見る人の呼び出しは、記録の処理が live_positions に残した位置（75秒以内）から作る。記録が止まっているときだけ adsb.lol に問い合わせる。
// 通ってきた線は、位置をデータベース（traffic_trails）に足していって作る（関数の呼び出しをまたいで残すため）。
import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import { acFromLive, groundFromAdsb, type LiveRow, planesFromAdsb, recordPlan, retryAfterMs, type Trails, updateTrails } from "../_shared/traffic.ts";
import { fetchMetars } from "../_shared/metar.ts";
import { OPS_AIRPORTS, observeOps, runwaysOf } from "../_shared/ops_core.js";
import { gaStep, guessRwy, quietNow, type Watch, wxRisk } from "../_shared/go_around.ts";
import { awake, liveryTag } from "../_shared/livery_note.ts";
import { type ArrWatch, arrStep } from "../_shared/rwy_learn.ts";
import { LIVERIES, type Livery, liveryMap } from "../_shared/liveries.ts";
import { type Dest, inboundEtaMin, inboundMessage, mergeLiveries, pickDest, type Seen, wantsInbound, wantsLiveryPush } from "../_shared/livery_extra.ts";
import { parseRoutes } from "../_shared/foreign_now.ts";
import { DEPART_MARK_HOURS, departedRecently } from "../_shared/livery_depart.ts";
import { notifyRegFly as notifyRegFlyWith, wantsRegFly } from "../_shared/livery_push.ts";
import { normCallsign } from "../_shared/flight_watch.ts";
import { emergencyRows, type PosRow } from "../_shared/emergency.ts";
import { applyRoutes, knownOf, lookupRoutes, type RouteSource } from "../_shared/flight_dest.ts";
import { depEtaMin, dueNow, etaMin, jstDate, opsChanged, spotDepMessage, spotDepReason, spotMessage, spotReason, type SpotDep, type SpotPlane, type SpotSub } from "../_shared/spot_push.ts";
import webpush from "npm:web-push@3.6.7";
import { readShared, writeShared } from "../_shared/edge_cache.ts";
import { adsbImHeaders, adsbLolHeaders } from "../_shared/adsblol.ts";
import { activeAirports, slimPlanes, viewPlan } from "../_shared/traffic_view.ts";
import { type Apt, type Cand, onClimbOut, onFinal, pickAirport, refinePhases, runwaysFor } from "../_shared/arr_dest.ts";
import { tidyPush } from "../_shared/push_text.ts";
import { type GRunway, groundStep, type GWatch } from "../_shared/ground_moves.ts";

const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });

const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "authorization, apikey, content-type", "Access-Control-Allow-Methods": "GET, OPTIONS" };
const JSON_HEADERS = { ...CORS, "Content-Type": "application/json" };
const TTL = 20_000;

// 空港の位置と、問い合わせる半径（海里。60海里＝約110km。房総半島の南や相模湾からの進入まで入る）
const AIRPORTS: Record<string, { at: [number, number]; nm: number }> = {
  HND: { at: [35.5533, 139.7811], nm: 60 },
  // ほかの空港：滑走路の向きの判定と、近づいてくる機体の表示（線は、地図を開いている人がいるあいだに伸びる）
  NRT: { at: [35.7772, 140.3823], nm: 40 },
  ITM: { at: [34.7856, 135.4380], nm: 40 },
  KIX: { at: [34.4336, 135.2336], nm: 40 },
  CTS: { at: [42.7752, 141.6923], nm: 40 },
  FUK: { at: [33.5861, 130.4493], nm: 40 },
  OKA: { at: [26.1933, 127.6394], nm: 40 },
  NGO: { at: [34.8584, 136.8054], nm: 40 },
  SDJ: { at: [38.1405, 140.9157], nm: 40 },
  HIJ: { at: [34.4360, 132.9194], nm: 40 },
  MYJ: { at: [33.8273, 132.6996], nm: 40 },
  KMJ: { at: [32.8373, 130.8551], nm: 40 },
  NGS: { at: [32.9170, 129.9134], nm: 40 },
  KOJ: { at: [31.8034, 130.7194], nm: 40 },
};

// 着陸・離陸の見分けで「ほかの空港のほうが近い機体」を除くための、近くの空港（神戸・札幌丘珠・横田・名古屋（小牧）・佐賀・北九州・岩国も含む）
const NEARBY: [number, number][] = [...Object.values(AIRPORTS).map((a) => a.at),
  [34.6328, 135.2239], [43.1161, 141.3800], [35.7485, 139.3485], [35.2550, 136.9244], [33.1497, 130.3022], [33.8459, 131.0349], [34.1440, 132.2356]];
// 着陸・離陸の見分けを絞るための空港（滑走路の向きつき。11/21 急ぎ：羽田行きを成田の「着陸」にしていた）。
//   14空港と、近くの空港（神戸 UKB・丘珠 OKD・佐賀 HSG・北九州 KKJ・岩国 IWK は滑走路の表あり。横田・小牧は表がないので位置だけ）
const EXTRA_APTS: Apt[] = [
  { iata: "UKB", at: [34.6328, 135.2239], rws: runwaysFor("UKB") }, { iata: "OKD", at: [43.1161, 141.3800], rws: runwaysFor("OKD") },
  { at: [35.7485, 139.3485], rws: [] }, { at: [35.2550, 136.9244], rws: [] },
  { iata: "HSG", at: [33.1497, 130.3022], rws: runwaysFor("HSG") }, { iata: "KKJ", at: [33.8459, 131.0349], rws: runwaysFor("KKJ") },
  { iata: "IWK", at: [34.1440, 132.2356], rws: runwaysFor("IWK") },
];
// 便名の行き先を引く口（_shared/flight_dest.ts）。時刻表は便名と出発の定刻の索引（flight_schedule_flight_std）で引き、いつもの時刻は livery_inbound_usual（主キーで引く）。
// どちらも1.5秒で打ち切る（見る人を待たせない。打ち切ったら形の判定だけ）
const ROUTES: RouteSource = {
  schedule: async (flights, from, to) => {
    if (!flights.length) return [];
    const { data, error } = await admin.from("flight_schedule").select("flight, dep, arr, std, sta").in("flight", flights.slice(0, 300))
      .gte("std", from).lte("std", to).limit(1000).abortSignal(AbortSignal.timeout(1500));
    if (error) throw new Error(error.message);
    return data ?? [];
  },
  usual: async (callsigns) => {
    const { data, error } = await admin.rpc("livery_inbound_usual", { p_callsigns: callsigns }).abortSignal(AbortSignal.timeout(1500));
    if (error) throw new Error(error.message);
    return (data ?? []) as { callsign: string; iata: string; mins: number }[];
  },
};
const APT_OF = (iata: string): Apt => ({ iata, at: AIRPORTS[iata].at, rws: runwaysFor(iata) });
const OTHERS_OF = (iata: string): Apt[] => [...Object.keys(AIRPORTS).filter((k) => k !== iata).map(APT_OF), ...EXTRA_APTS];

// データベースの線を読み、今回の位置を足して書き戻す。いなくなった機体と古い位置は消える
//   write=false（見る人の呼び出し）は読むだけ。線を書くのは記録の処理（30秒ごと）だけにする（11/21 見回り 7。書き込み2回ぶん速くなる）
async function syncTrails(iata: string, planes: { id: string; lat: number; lon: number }[], write = true): Promise<Trails> {
  const tr: Trails = new Map();
  try {
    const { data } = await admin.from("traffic_trails").select("hex, pts").eq("iata", iata);
    for (const r of data ?? []) if (Array.isArray(r.pts)) tr.set(String(r.hex), r.pts.map((q: number[]) => ({ t: q[0], p: [q[1], q[2]] as [number, number] })));
  } catch { /* 読めなくても位置は出す */ }
  const before = new Set(tr.keys());
  // deno-lint-ignore no-explicit-any
  updateTrails(tr, planes as any, Date.now());
  if (!write) return tr;
  const rows = [...tr.entries()].map(([hex, pts]) => ({ iata, hex, pts: pts.slice(-150).map((x) => [x.t, x.p[0], x.p[1]]), updated_at: new Date().toISOString() }));
  const gone = [...before].filter((h) => !tr.has(h));
  try {
    if (rows.length) await admin.from("traffic_trails").upsert(rows);
    if (gone.length) await admin.from("traffic_trails").delete().eq("iata", iata).in("hex", gone);
  } catch { /* 書けなくても位置は出す */ }
  return tr;
}

const cache = new Map<string, { at: number; body: string }>();

// 空港は、広い円（adsb.lol の上限の250海里）でまとめて問い合わせる（adsb.lol への問い合わせを減らす。1回の記録で3つまでしか答えてもらえない）
//   東：羽田・成田・中部・伊丹・関西・仙台（中心からいちばん遠い仙台が約205海里、仙台の40海里まで入る）
//   西：福岡・熊本・長崎・鹿児島・広島・松山（いちばん遠い広島が約120海里）。
//   北：新千歳を中心に250海里（北海道と東北の北）。南：那覇を中心に250海里（奄美・宮古・石垣まで）。
//   日本中の機体の位置は live_positions にも残し、便の見張り（flight-watch）が使う
const REGIONS: Record<string, { at: [number, number]; nm: number }> = {
  EAST: { at: [35.6, 138.0], nm: 250 }, WEST: { at: [33.2, 131.0], nm: 250 },
  NORTH: { at: [42.7752, 141.6923], nm: 250 }, SOUTH: { at: [26.1933, 127.6394], nm: 250 },
};
const REGION_OF: Record<string, string> = { HND: "EAST", NRT: "EAST", NGO: "EAST", ITM: "EAST", KIX: "EAST", SDJ: "EAST",
  FUK: "WEST", KMJ: "WEST", NGS: "WEST", KOJ: "WEST", HIJ: "WEST", MYJ: "WEST", CTS: "NORTH", OKA: "SOUTH" };
const regionCache = new Map<string, { at: number; j: { now?: number; ac?: unknown[] } }>();
async function fetchArea(iata: string, retry = false) {
  const key = REGION_OF[iata] ?? iata, area = REGIONS[key] ?? AIRPORTS[iata];
  const hit = regionCache.get(key);
  if (hit && Date.now() - hit.at < TTL) return hit.j;
  const get = () => fetch(`https://api.adsb.lol/v2/lat/${area.at[0]}/lon/${area.at[1]}/dist/${area.nm}`,
    { headers: adsbLolHeaders("airport-traffic"), signal: AbortSignal.timeout(area.nm > 100 ? 20000 : 10000) });   // 広い円は返事が大きいので長めに待つ
  let r = await get();
  // 記録の処理では、回数の上限（429・420）なら1回だけ待って取り直す（Retry-After があればそれ、最長5秒）
  if (retry && (r.status === 429 || r.status === 420)) {
    await r.body?.cancel();
    await new Promise((ok) => setTimeout(ok, retryAfterMs(r.headers.get("retry-after"))));
    r = await get();
    if (r.ok) console.log("adsb.lol retry ok", key);
  }
  if (!r.ok) { await r.body?.cancel(); throw new Error("adsb.lol " + r.status); }
  const j = await r.json();
  regionCache.set(key, { at: Date.now(), j });
  return j;
}

// 見る人の呼び出し用：記録の処理が残した位置（live_positions）から、空港の半径を囲む四角の中の機体を読む。
// 記録が止まっている（75秒以内の位置が日本中に1つもない）ときは null（adsb.lol に問い合わせる）
async function fromLive(iata: string): Promise<{ now?: number; ac?: unknown[] } | null> {
  const a = AIRPORTS[iata], dLat = a.nm / 60, dLon = a.nm / (60 * Math.cos(a.at[0] * Math.PI / 180)), now = Date.now();
  const since = new Date(now - 75_000).toISOString();
  const { data, error } = await admin.from("live_positions").select("callsign, hex, lat, lon, alt_ft, ground, fpm, kt, trk, type, reg, seen_at")
    .gt("seen_at", since).gte("lat", a.at[0] - dLat).lte("lat", a.at[0] + dLat).gte("lon", a.at[1] - dLon).lte("lon", a.at[1] + dLon).limit(2000);
  if (error) return null;
  if (!data?.length) {
    const { data: any1 } = await admin.from("live_positions").select("seen_at").gt("seen_at", since).limit(1);
    if (!any1?.length) return null;
  }
  const rows = (data ?? []) as LiveRow[];
  const newest = rows.reduce((m, r) => Math.max(m, Date.parse(r.seen_at) || 0), 0);
  return { now: newest || now, ac: acFromLive(rows, now) };
}

// took があれば、どこに時間がかかったかを入れる（見る人の呼び出しの Server-Timing 用。11/13 速さの見直し）
async function snapshot(iata: string, view = false, took?: string[]): Promise<string> {
  const t0 = performance.now(), mark = (k: string) => took?.push(`${k};dur=${Math.round(performance.now() - t0)}`);
  // 入れ物の記憶は見る人の呼び出しだけが使う（記録の処理は毎回作って線を書く。見る人は線を書かなくなったため。11/21）
  const hit = cache.get(iata);
  if (view && hit && Date.now() - hit.at < TTL) { mark("mem"); return hit.body; }
  // 見る人の呼び出しは、ほかの入れ物が20秒以内に作った答え（edge_cache、移行 164）をそのまま使う（11/13 全体の見回りの直し）。
  //   20秒〜60秒前の答えなら、待たせずにそれを返して裏で作り直す（11/21 見回り 7。答えの at で古さは分かる）
  if (view) {
    markSeen(iata);
    const sh = (await readShared(admin, [SHARED(iata)])).get(SHARED(iata));
    const plan = viewPlan(sh?.v ? sh.at : null, Date.now());
    mark(plan === "fresh" ? "shared" : plan === "stale" ? "shared-stale" : "shared-miss");
    if (plan !== "build" && sh?.v) {
      const body = JSON.stringify(sh.v);
      if (plan === "fresh") cache.set(iata, { at: sh.at, body });
      else background(rebuild(iata));
      return body;
    }
    return await build(iata, true, mark);
  }
  return await build(iata, false, mark);
}
// 見る人がいたしるし（置き場の 'trafficseen:HND'）。記録の処理は、これが3分以内の空港だけ置き場の答えを新しくする。
//   入れ物ごとに1分に1回まで・裏で書く（見る人を待たせない）
const SEEN = (iata: string) => `trafficseen:${iata}`, SEEN_AT = new Map<string, number>();
function markSeen(iata: string) {
  const now = Date.now();
  if (now - (SEEN_AT.get(iata) ?? 0) < 60_000) return;
  SEEN_AT.set(iata, now);
  background(writeShared(admin, SEEN(iata), 1, now));
}
// 裏で作り直す（同じ入れ物で同じ空港を2つ同時に作らない）
const REBUILDING = new Set<string>();
async function rebuild(iata: string) {
  if (REBUILDING.has(iata)) return;
  REBUILDING.add(iata);
  try { await build(iata, true, () => {}); } catch (e) { console.error("traffic rebuild", e); } finally { REBUILDING.delete(iata); }
}
// deno-lint-ignore no-explicit-any
const background = (p: Promise<unknown>) => { const q = p.catch(() => {}); const rt = (globalThis as any).EdgeRuntime; if (rt?.waitUntil) rt.waitUntil(q); };
async function build(iata: string, view: boolean, mark: (k: string) => void): Promise<string> {
  const a = AIRPORTS[iata];
  const live = view ? await fromLive(iata).catch(() => null) : null;
  if (view) mark("live");
  const j = live ?? await fetchArea(iata, !view);
  if (!live) mark("adsb");
  // まとめて取った円から、この空港の半径の中だけを使う
  // 着陸・離陸の見分けは、滑走路の向き・最終進入の範囲・高さで絞る（ほかの空港へ降りる機体を「着陸」にしない。11/21）
  // 便名の行き先が分かる機体は、それで決める（形の判定より先。11/21 本人「便の名前から行き先を判別して」）。問い合わせは着陸・離陸の機体の分を1回に束ねる
  //   記録の処理では、羽田・成田は学習用に 60海里まで見る（LEARN_NM。11/25 成田も羽田と同じ細かさに）。画面に出す機体は今までどおり a.nm まで
  const rnm = view ? a.nm : Math.max(a.nm, LEARN_NM[iata] ?? 0);
  const raw = planesFromAdsb(j?.ac, a.at, 14000, NEARBY.filter((o) => o !== a.at)).filter((p) => p.dist_km <= rnm * 1.852);
  const routes = await lookupRoutes(ROUTES, raw.filter((p) => p.phase !== "other").map((p) => p.callsign));
  if (view) mark("routes");
  const wide = applyRoutes(raw, refinePhases(raw, APT_OF(iata), OTHERS_OF(iata)), iata, runwaysFor(iata), routes);
  if (!view && LEARN_NM[iata]) LEARN_PLANES.set(iata, { at: Date.now(), planes: wide });
  const planes = rnm === a.nm ? wide : wide.filter((p) => p.dist_km <= a.nm * 1.852);
  const tr = await syncTrails(iata, planes, !view || !live);   // 記録が止まっていて adsb.lol に聞いたときは、今までどおり見る人の呼び出しでも線を書く
  mark("trails");
  // 線は画面が使う着陸・離陸の機体だけに付ける（ほかは空の配列。形は同じ）。11/21 見回り 7
  const body = JSON.stringify({
    iata, at: new Date(typeof j?.now === "number" ? j.now : Date.now()).toISOString(), source: "adsb.lol",
    planes: slimPlanes(planes, tr),
    // 地上の機体（空港の中心から5km 以内。3D の駐機場・誘導路・滑走路の上の機体。11/22）。地図と数のカードは planes だけを使う
    ground: groundFromAdsb(j?.ac, a.at, 5),
  });
  cache.set(iata, { at: Date.now(), body });
  // 見る人の呼び出しで作った答えは置き場に入れる。記録の処理の答えは、見ている人がいる空港だけ（Deno.serve の RECORD の最後）
  if (view) { await writeShared(admin, SHARED(iata), JSON.parse(body)); mark("put"); }
  return body;
}
const SHARED = (iata: string) => `traffic:${iata}`;
const STALE_MAX = 5 * 60_000;   // 作れないときに代わりに出す答えの古さの上限

// 今回取った円の機体（便名のあるもの）の位置を live_positions に残す
async function recordPositions(bodies: Map<string, string>, slot: number) {
  const keys = new Set([...bodies.keys()].map((k) => REGION_OF[k] ?? k)), rows = new Map<string, Record<string, unknown>>(), track = new Map<string, Record<string, unknown>>();
  const legCs = new Set<string>();   // 便の記録に残す機体（この回に便の記録を残す円の機体）
  for (const k of keys) {
    const c = regionCache.get(k); if (!c || Date.now() - c.at > TTL) continue;
    const t = typeof c.j.now === "number" ? c.j.now : Date.now(), plan = recordPlan(k, slot);
    for (const a of (c.j.ac ?? []) as Record<string, unknown>[]) {
      if (typeof a.flight !== "string" || !a.flight.trim() || typeof a.lat !== "number" || typeof a.lon !== "number") continue;
      const cs = normCallsign(a.flight).slice(0, 10), at = t - (typeof a.seen_pos === "number" ? a.seen_pos * 1000 : 0);
      rows.set(cs, { callsign: cs, hex: typeof a.hex === "string" ? a.hex : null, lat: a.lat, lon: a.lon,
        alt_ft: typeof a.alt_baro === "number" ? Math.round(a.alt_baro) : null, ground: a.alt_baro === "ground",
        fpm: typeof a.baro_rate === "number" ? Math.round(a.baro_rate) : typeof a.geom_rate === "number" ? Math.round(a.geom_rate) : null,
        kt: typeof a.gs === "number" ? Math.round(a.gs) : null, trk: typeof a.track === "number" ? Math.round(a.track) % 360 : null,
        type: typeof a.t === "string" ? a.t.slice(0, 8) : null,
        reg: typeof a.r === "string" && /^[A-Z0-9-]{2,10}$/.test(a.r) ? a.r : null,
        // 緊急のコード（12/10）：スコークは4桁の数字だけ、emergency は none 以外だけ残す
        squawk: typeof a.squawk === "string" && /^[0-7]{4}$/.test(a.squawk) ? a.squawk : null,
        emergency: typeof a.emergency === "string" && /^[a-z]{2,12}$/.test(a.emergency) && a.emergency !== "none" ? a.emergency : null,
        seen_at: new Date(at).toISOString() });
      if (plan.legs) legCs.add(cs);
      // 航跡の点（毎日の記録用）：上昇・降下中（15,000ft 未満）の機体を、1分に1回だけ残す（36時間で消す）
      if (plan.track && typeof a.alt_baro === "number" && a.alt_baro < 15000)
        track.set(cs, { callsign: cs, t: new Date(at).toISOString(), lat: Math.round(a.lat * 1e4) / 1e4, lon: Math.round(a.lon * 1e4) / 1e4, alt: Math.round(a.alt_baro / 100) });
    }
  }
  const all = [...rows.values()];
  for (let i = 0; i < all.length; i += 500) {
    let { error } = await admin.from("live_positions").upsert(all.slice(i, i + 500));
    // 移行 156（trk の列）・223（squawk・emergency の列）より先に関数が入ったときも、位置は残す
    if (error && /squawk|emergency/.test(error.message)) ({ error } = await admin.from("live_positions").upsert(all.slice(i, i + 500).map(({ squawk: _s, emergency: _e, ...x }) => x)));
    if (error && /trk/.test(error.message)) ({ error } = await admin.from("live_positions").upsert(all.slice(i, i + 500).map(({ trk: _t, squawk: _s, emergency: _e, ...x }) => x)));
    if (error) throw error;
  }
  // 機体（登録記号）ごとの便の記録：円ごとに2分に1回（航空会社の便だけ。自家用機などは残さない）
  if (legCs.size) {
    const legs = all.filter((r) => legCs.has(String(r.callsign)) && typeof r.reg === "string" && /^[A-Z]{3}\d{1,4}[A-Z]?$/.test(String(r.callsign)))
      .map((r) => ({ reg: r.reg, cs: r.callsign, type: r.type, at: r.seen_at }));
    for (let i = 0; i < legs.length; i += 1000) { const { error } = await admin.rpc("reg_legs_touch", { p_rows: legs.slice(i, i + 1000) }); if (error) { console.error("reg_legs", error.message); break; } }
  }
  await recordEmergencies(all);
  const tp = [...track.values()];
  for (let i = 0; i < tp.length; i += 500) { const { error } = await admin.from("track_points").insert(tp.slice(i, i + 500)); if (error) { console.error("track_points", error.message); break; } }
  return all.length;
}

// 緊急のコード（7700・7600・7500）を出した機体を emergency_events に残す（12/10）。記録中の機体は、コードを消したあとも3時間は位置を追う。
// 失敗しても位置の記録は止めない
async function recordEmergencies(all: Record<string, unknown>[]) {
  try {
    const { data: open, error: e1 } = await admin.from("emergency_events").select("callsign")
      .gt("last_at", new Date(Date.now() - 3 * 3600_000).toISOString()).is("landed_iata", null).limit(200);
    if (e1) return;   // 移行 223 の前
    const rows = emergencyRows(all as unknown as PosRow[], new Set((open ?? []).map((r) => r.callsign)), await japanAirports());
    if (!rows.length) return;
    const { error } = await admin.rpc("emergency_events_touch", { p_rows: rows });
    if (error) console.error("emergency_events_touch", error.message);
  } catch (e) { console.error("emergency", String(e)); }
}

// 特別塗装機の一覧：コードの一覧（liveries.ts）に、表 livery_extra（運営が Table Editor で足す。移行184）を合わせる。5分ためる。
// 表が読めないとき（移行の前など）はコードの一覧だけ
let livCache: { at: number; list: Livery[] } | null = null;
async function allLiveries(): Promise<Livery[]> {
  if (livCache && Date.now() - livCache.at < 5 * 60_000) return livCache.list;
  const { data, error } = await admin.from("livery_extra").select("reg, name, airline, kind, src, from_day, until_day").limit(1000);
  const list = error ? LIVERIES : mergeLiveries(LIVERIES, data);
  livCache = { at: Date.now(), list };
  return list;
}
// 日本の空港の位置と名前（行き先の推定と知らせの文に使う）
let JP: Map<string, { lat: number; lon: number; name: string }> | null = null;
async function japanAirports() {
  if (JP) return JP;
  const { data } = await admin.from("airports").select("iata, lat, lon, name").not("iata", "is", null);
  JP = new Map((data ?? []).filter((a) => /^[A-Z]{3}$/.test(a.iata)).map((a) => [a.iata, { lat: a.lat, lon: a.lon, name: a.name }]));
  return JP;
}

// 特別塗装機を livery_sightings に残す（今回取った円の機体から。運用タブの空港の着陸・離陸中なら、その空港も）
async function recordLiveries(bodies: Map<string, string>) {
  const L = liveryMap(new Date(), await allLiveries()), seen = new Map<string, Record<string, unknown>>(), motion = new Map<string, { kt: number | null; trk: number | null }>();
  // 空港ごとの機体（着陸・離陸の見分けが付いたもの）。1機が2つ以上の空港で着陸（離陸）になったときは、1つに決める（11/21 急ぎ）。
  //   前は空港を順に回して上書きしていたので、羽田へ降りる機体が後の成田で上書きされ「成田に着陸に向かっています」と送っていた
  const near = await nearAirports(bodies, L);
  const keys = new Set([...bodies.keys()].map((k) => REGION_OF[k] ?? k));
  for (const k of keys) {
    const c = regionCache.get(k); if (!c || Date.now() - c.at > TTL) continue;
    for (const a of (c.j.ac ?? []) as Record<string, unknown>[]) {
      const reg = typeof a.r === "string" ? a.r : null, l = reg ? L.get(reg) : undefined;
      if (!l || typeof a.lat !== "number" || typeof a.lon !== "number") continue;
      const n = near.get(l.reg);
      seen.set(l.reg, { reg: l.reg, name: l.name, airline: l.airline, src: l.src, kind: l.kind ?? "special", lat: a.lat, lon: a.lon,
        alt_ft: typeof a.alt_baro === "number" ? Math.round(a.alt_baro) : a.alt_baro === "ground" ? 0 : null,
        callsign: typeof a.flight === "string" ? a.flight.trim().slice(0, 10) || null : null,
        iata: n?.iata ?? null, phase: n?.phase ?? null, seen_at: new Date().toISOString() });
      motion.set(l.reg, { kt: typeof a.gs === "number" ? Math.round(a.gs) : null, trk: typeof a.track === "number" ? Math.round(a.track) % 360 : null });
    }
  }
  if (seen.size) { const { error } = await admin.from("livery_sightings").upsert([...seen.values()]); if (error) throw error; }
  // 着陸に向かってきた特別塗装機は、その空港を選んでいる人に知らせる（同じ機体・空港は6時間に1回）。
  // アライアンス塗装は、国内の会社のものは毎日飛んでいるので知らせない。海外の会社のものは知らせる（11/16 案3-A）
  // deno-lint-ignore no-explicit-any
  for (const v of seen.values()) if (v.iata && v.phase === "arr" && wantsLiveryPush(v as any)) { try { await notifyLivery(v); } catch (e) { console.error("livery push", e); } }
  // 海外の会社の塗装機は、日本のまわりで見えた時点で行き先と着く見込みを1回知らせる（11/16 案2-A。空港の近くの知らせとは同じ記録で二重にしない）
  // deno-lint-ignore no-explicit-any
  try { await notifyInbound([...seen.values()].map((v) => ({ ...v, ...motion.get(String(v.reg)) }) as any)); } catch (e) { console.error("livery inbound", e); }
  // 機体を選んでいる人には、その機体が新しい便（便名）で飛んでいるのを見つけたときに知らせる（1便に1回）
  // deno-lint-ignore no-explicit-any
  for (const v of seen.values()) if (wantsRegFly(v as any)) { try { await notifyRegFly(v); } catch (e) { console.error("livery reg push", e); } }
  return seen.size;
}

// 特別塗装機ごとに、着陸（離陸）に向かっている空港を1つに決める。決められない機体は入れない（知らせない）
type BodyPlane = { reg?: string; phase?: string; lat: number; lon: number; alt_ft: number | null; hdg: number | null; dist_km: number; callsign?: string | null };
async function nearAirports(bodies: Map<string, string>, L: Map<string, unknown>) {
  const cands = new Map<string, { arr: Cand[]; dep: Cand[]; cs: string | null }>();
  for (const [iata, body] of bodies) for (const p of (JSON.parse(body).planes ?? []) as BodyPlane[]) {
    if (!p.reg || (p.phase !== "arr" && p.phase !== "dep") || !L.has(p.reg)) continue;
    const c = cands.get(p.reg) ?? { arr: [], dep: [], cs: null };
    const rws = runwaysFor(iata), aligned = !!(p.phase === "arr" ? onFinal(p, rws) : onClimbOut(p, rws));
    c[p.phase].push({ iata, dist_km: p.dist_km, aligned });
    c.cs ??= p.callsign ?? null;
    cands.set(p.reg, c);
  }
  // 便名の行き先・出発地（_shared/flight_dest.ts。時刻表→いつもの時刻）。便名が分かる機体はいつも先に使う（11/21 本人の決め。前は決めにくい機体だけ引いていた）。
  // 運用タブの答えを作るときに引いた分は入れ物の記憶にあるので、ここで新しく問い合わせることはほとんどない
  const routes = await lookupRoutes(ROUTES, [...cands.values()].map((c) => c.cs));
  const near = new Map<string, { iata: string; phase: string }>();
  for (const [reg, c] of cands) {
    const f = knownOf(routes, c.cs);
    const arr = pickAirport(c.arr, f.arr), dep = arr ? null : pickAirport(c.dep, f.dep);
    if (arr) near.set(reg, { iata: arr, phase: "arr" });
    else if (dep) near.set(reg, { iata: dep, phase: "dep" });
  }
  return near;
}

// deno-lint-ignore no-explicit-any
async function notifyRegFly(v: any) {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return;
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  await notifyRegFlyWith(v, {
    notifiedSince: async (reg, key, since) => { const { data } = await admin.from("livery_notified").select("reg").eq("reg", reg).eq("iata", key).gt("notified_at", since); return !!data?.length; },
    markNotified: async (reg, key, at) => { await admin.from("livery_notified").upsert({ reg, iata: key, notified_at: at }); },
    subsFor: async (reg) => { const { data } = await admin.from("push_subs").select("id, endpoint, p256dh, auth, quiet_night").contains("sp_regs", [reg]); return data ?? []; },
    send: async (s, payload) => { try { await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, payload, { TTL: 900 }); return null; } catch (e) { return (e as { statusCode?: number }).statusCode ?? 0; } },
    drop: async (id) => { await admin.from("push_subs").delete().eq("id", id); },
  });
}

// deno-lint-ignore no-explicit-any
async function notifyLivery(v: any) {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return;
  const since = new Date(Date.now() - 6 * 3600_000).toISOString();
  const { data: done } = await admin.from("livery_notified").select("reg").eq("reg", v.reg).eq("iata", v.iata).gt("notified_at", since);
  if (done?.length) return;
  await admin.from("livery_notified").upsert({ reg: v.reg, iata: v.iata, notified_at: new Date().toISOString() });
  const { data: all } = await admin.from("push_subs").select("id, endpoint, p256dh, auth, spot_iata, spot_kinds, quiet_night").contains("sp_airports", [v.iata]);
  // 撮影の知らせで同じ空港の特別塗装機を選んでいる人には、そちら（着陸の数分前）で知らせるので、ここでは送らない
  // （撮影の知らせはアライアンス塗装を出さないので、アライアンス塗装のときは撮影の知らせを選んでいる人にもここで送る）
  // 夜の静かな時間（23〜7時）を選んだ人には送らない（livery_note.ts）
  const subs = awake((all ?? []).filter((s) => !(v.kind !== "alliance" && s.spot_iata === v.iata && (s.spot_kinds ?? []).includes("special"))));
  if (!subs.length) return;
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  // deno-lint-ignore no-explicit-any
  const name = (OPS_AIRPORTS as any)[v.iata]?.name ?? v.iata;
  const body = JSON.stringify(tidyPush({ title: `★${v.name}`, body: `${v.name}（${v.airline}${v.callsign ? "・" + v.callsign : ""}）が${name}に着陸に向かっています（推定）。`, tag: liveryTag({ callsign: v.callsign, reg: v.reg }), renotify: true, url: `./#ops-${v.iata}` }));
  for (const s of subs) {
    try { await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, body, { TTL: 900 }); }
    catch (e) { const code = (e as { statusCode?: number }).statusCode; if (code === 404 || code === 410) await admin.from("push_subs").delete().eq("id", s.id); }
  }
}

// 海外の塗装機の早めの知らせ（案2-A）。行き先は、①時刻表の便の到着の空港（flight_dest.ts）②ふだん着く空港（foreign_usual、外への問い合わせなし）③なければ経路のデータ（adsb.im の routeset、1回にまとめて1つ）。
// 同じ便（機体・便名）は12時間に1回だけ調べる（行き先が分からなかったときは15分後にもう一度）。知らせたら livery_notified の（機体・空港）にも入れるので、
// 着陸の数分前の知らせ（notifyLivery、6時間に1回）とは二重にならない
const ROUTESET = "https://adsb.im/api/0/routeset";
async function notifyInbound(list: Seen[]) {
  const want = list.filter(wantsInbound);
  if (!want.length) return 0;
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return 0;
  const now = Date.now(), cs = (v: Seen) => normCallsign(v.callsign!);
  // 出発したときの知らせ（livery-depart、12/4）で送った便（D:呼び出し符号）は20時間、ここでは送らない。I: は今までどおり12時間
  const { data: marks } = await admin.from("livery_notified").select("reg, iata, notified_at").in("reg", want.map((v) => v.reg))
    .gt("notified_at", new Date(now - DEPART_MARK_HOURS * 3600_000).toISOString());
  const done = (v: Seen) => departedRecently(marks ?? [], cs(v), now) || (marks ?? []).some((m) => m.reg === v.reg && Date.parse(m.notified_at) > now - 12 * 3600_000 &&
    (m.iata === `I:${cs(v)}` || (m.iata === `Q:${cs(v)}` && Date.parse(m.notified_at) > now - 15 * 60_000)));
  const todo = want.filter((v) => !done(v));
  if (!todo.length) return 0;
  const airports = await japanAirports();
  const cands = new Map<string, Dest[]>();
  // ①時刻表に載っている便（日本の会社の国際線など）は、その到着の空港だけを候補にする（_shared/flight_dest.ts。11/21 便名で行き先を決める）
  const sched = await lookupRoutes(ROUTES, todo.map(cs), now, false);
  for (const [k, r] of sched) cands.set(k, [{ iata: r.arr }]);
  const rest = todo.filter((v) => !cands.has(cs(v)));
  const { data: usual } = rest.length ? await admin.rpc("livery_inbound_usual", { p_callsigns: rest.map(cs) }) : { data: [] };
  for (const u of (usual ?? []) as { callsign: string; iata: string; mins: number }[]) cands.set(u.callsign, [...(cands.get(u.callsign) ?? []), { iata: u.iata, mins: u.mins }]);
  const ask = todo.filter((v) => !cands.has(cs(v)));
  if (ask.length) {
    try {
      const r = await fetch(ROUTESET, { method: "POST", headers: adsbImHeaders("airport-traffic livery"),
        body: JSON.stringify({ planes: ask.map((v) => ({ callsign: cs(v), lat: v.lat, lng: v.lon })) }), signal: AbortSignal.timeout(8000) });
      if (r.ok) for (const [k, rt] of parseRoutes(await r.json(), ask.map(cs))) cands.set(k, [{ iata: rt.arr }]);
    } catch (e) { console.error("livery routeset", e); }
  }
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  let sent = 0;
  for (const v of todo) {
    const dest = pickDest(v, cands.get(cs(v)) ?? [], airports);
    await admin.from("livery_notified").upsert({ reg: v.reg, iata: `${dest ? "I" : "Q"}:${cs(v)}`, notified_at: new Date(now).toISOString() });
    if (!dest) continue;
    const since = new Date(now - 6 * 3600_000).toISOString();
    const { data: dup } = await admin.from("livery_notified").select("reg").eq("reg", v.reg).eq("iata", dest.iata).gt("notified_at", since);
    if (dup?.length) continue;
    await admin.from("livery_notified").upsert({ reg: v.reg, iata: dest.iata, notified_at: new Date(now).toISOString() });
    const { data: all } = await admin.from("push_subs").select("id, endpoint, p256dh, auth, quiet_night").contains("sp_airports", [dest.iata]);
    const subs = awake(all ?? [], now);
    if (!subs.length) continue;
    // deno-lint-ignore no-explicit-any
    const name = (OPS_AIRPORTS as any)[dest.iata]?.name ?? airports.get(dest.iata)?.name ?? dest.iata;
    const m = inboundMessage(v, dest, name, inboundEtaMin(dest.km, v.kt, dest.mins, now), now);
    for (const s of subs) if (await sendOne(s, m, 3600)) sent++;
  }
  return sent;
}

// ---- 撮影の知らせ（いつもの空港に、選んだ種類の機体が着陸の数分前になったら。同じ機体は1日1回） ----
const OPS_GAP = 60 * 60_000;   // 運用の知らせの間（前の知らせから）
const SPOT_COLS = "id, endpoint, p256dh, auth, spot_iata, spot_kinds, spot_lead, spot_regs, spot_flights, spot_fams, spot_livs, quiet_night";
async function sendOne(s: { id: number; endpoint: string; p256dh: string; auth: string }, payload: Record<string, string | boolean>, ttl = 900) {
  try { await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, JSON.stringify(tidyPush(payload)), { TTL: ttl }); return true; }
  catch (e) { const code = (e as { statusCode?: number }).statusCode; if (code === 404 || code === 410) await admin.from("push_subs").delete().eq("id", s.id); return false; }
}
// 知らせた記録を先に入れ、入ったとき（はじめてのとき）だけ送る
async function firstTime(sub_id: number, key: string) {
  const { data, error } = await admin.from("spot_notified").upsert({ sub_id, key }, { onConflict: "sub_id,key", ignoreDuplicates: true }).select("key");
  return !error && !!data?.length;
}
async function notifySpot(bodies: Map<string, string>) {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return 0;
  const { data: all } = await admin.from("push_subs").select(SPOT_COLS).not("spot_iata", "is", null);
  const subs = awake(all ?? []);   // 夜の静かな時間を選んだ人には送らない
  if (!subs.length) return 0;
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  const L = liveryMap(new Date(), await allLiveries()), planesOf = new Map<string, SpotPlane[]>(), today = jstDate();
  let sent = 0;
  for (const s of subs as (SpotSub & { endpoint: string; p256dh: string; auth: string })[]) {
    const iata = s.spot_iata!, body = bodies.get(iata); if (!body) continue;
    if (!planesOf.has(iata)) planesOf.set(iata, (JSON.parse(body).planes ?? []) as SpotPlane[]);
    for (const p of planesOf.get(iata)!) {
      const r = spotReason(p, s, p.reg ? L.get(p.reg) : undefined); if (!r) continue;
      const eta = etaMin(p); if (!dueNow(eta, s.spot_lead)) continue;
      if (!(await firstTime(s.id, `${normCallsign(p.callsign!)}@${today}`))) continue;
      // deno-lint-ignore no-explicit-any
      const name = (OPS_AIRPORTS as any)[iata]?.name ?? iata, m = spotMessage(p, r, name, eta);
      if (await sendOne(s, { ...m, tag: `spot-${normCallsign(p.callsign!)}`, url: `./#ops-${iata}` })) sent++;
    }
  }
  return sent;
}
// 離陸の知らせ：「離陸も知らせる」を選んだ人と、離陸する便を選んだ人に、離陸の数分前（出発の時刻＋地上走行からの推定）。同じ便は1日1回
async function notifySpotDep() {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv) return 0;
  const { data: subs } = await admin.from("push_subs").select(SPOT_COLS).not("spot_iata", "is", null);
  const want = awake((subs ?? []) as (SpotSub & { endpoint: string; p256dh: string; auth: string; quiet_night?: boolean | null })[])
    .filter((s) => (s.spot_kinds ?? []).includes("dep") || (s.spot_flights ?? []).length > 0);
  if (!want.length) return 0;
  const { data: deps, error } = await admin.rpc("spot_departures", { p_iatas: [...new Set(want.map((s) => s.spot_iata!))] });
  if (error || !Array.isArray(deps) || !deps.length) return 0;
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  let sent = 0;
  for (const s of want) for (const f of deps as SpotDep[]) {
    const r = spotDepReason(f, s); if (!r) continue;
    const eta = depEtaMin(f); if (!dueNow(eta, s.spot_lead)) continue;
    if (!(await firstTime(s.id, `${f.flight}@dep@${f.svc_date}`))) continue;
    // deno-lint-ignore no-explicit-any
    const name = (OPS_AIRPORTS as any)[f.dep]?.name ?? f.dep, m = spotDepMessage(f, r, name, eta);
    if (await sendOne(s, { ...m, tag: `spotdep-${f.flight}`, url: `./#ops-${f.dep}` })) sent++;
  }
  return sent;
}
// 運用が変わったら、「運用が変わったとき」を選んでいる人に知らせる（ops_log の新しい4回から）。
// その空港の運用の知らせは、前の知らせから60分たつまで送らない（北⇔南の行き来や時をまたいでも続けて届かない。11/25 見直し2回目の4番）
async function notifyOpsChange(iatas: string[]) {
  const pub = Deno.env.get("VAPID_PUBLIC_KEY"), priv = Deno.env.get("VAPID_PRIVATE_KEY");
  if (!pub || !priv || !iatas.length) return 0;
  const { data: all } = await admin.from("push_subs").select(SPOT_COLS).in("spot_iata", iatas).contains("spot_kinds", ["ops"]);
  const subs = awake(all ?? []);   // 夜の静かな時間を選んだ人には送らない
  if (!subs.length) return 0;
  webpush.setVapidDetails(Deno.env.get("VAPID_SUBJECT") || "https://soramemo.jp", pub, priv);
  let sent = 0;
  for (const iata of new Set(subs.map((s) => s.spot_iata as string))) {
    const { data: rows } = await admin.from("ops_log").select("obs_mode, obs_mixed").eq("iata", iata).order("at", { ascending: false }).limit(4);
    const ch = opsChanged(rows ?? []); if (!ch) continue;
    // deno-lint-ignore no-explicit-any
    const def = (OPS_AIRPORTS as any)[iata], label = (k: string) => def?.modes?.[k]?.label ?? k;
    const mine = subs.filter((x) => x.spot_iata === iata), now = Date.now();
    const { data: recent } = await admin.from("spot_notified").select("sub_id").in("sub_id", mine.map((x) => x.id))
      .like("key", `ops-${iata}%`).gt("notified_at", new Date(now - OPS_GAP).toISOString());
    const quiet = new Set((recent ?? []).map((r) => r.sub_id));
    const minute = new Date(now + 9 * 3600_000).toISOString().slice(0, 16);
    for (const s of mine) {
      if (quiet.has(s.id)) continue;
      if (!(await firstTime(s.id, `ops-${iata}@${minute}`))) continue;
      if (await sendOne(s, { title: `${def?.name ?? iata}の運用が変わりました`, body: `${label(ch.from)} → ${label(ch.to)}（実際の機体の動きからの推定）。`, tag: `ops-${iata}`, url: `./#ops-${iata}` })) sent++;
    }
  }
  return sent;
}


// ---- 着陸する滑走路の学習用の記録（羽田・成田）：来た方面と途中のルート、着陸した滑走路を残す（運営の分析用） ----
const LEARN_APS = ["HND", "NRT"];
// 学習に使う半径（海里）。羽田は画面と同じ 60、成田は画面は 40 のまま学習だけ 60（11/25 PM の指示「成田も羽田と同じ細かさで」）。
//   どちらも東の円（250海里）の中なので、adsb.lol に問い合わせる回数は変わらない
const LEARN_NM: Record<string, number> = { HND: 60, NRT: 60 };
// deno-lint-ignore no-explicit-any
const LEARN_PLANES = new Map<string, { at: number; planes: any[] }>();   // 記録の処理の今回の回で作った、学習用の広い機体の一覧
async function learnRunways(bodies: Map<string, string>) {
  const aps = LEARN_APS.filter((k) => bodies.has(k)); if (!aps.length) return 0;
  const { data: rows } = await admin.from("arr_watch").select("*").in("iata", aps).gt("updated_at", new Date(Date.now() - 10 * 60_000).toISOString());
  const now = Date.now(); let n = 0;
  for (const iata of aps) {
    // deno-lint-ignore no-explicit-any
    const def = (OPS_AIRPORTS as any)[iata]; if (!def) continue;
    const w = new Map<string, ArrWatch>(); for (const r of (rows ?? []) as ArrWatch[]) if (r.iata === iata) w.set(r.hex, r);
    const wide = LEARN_PLANES.get(iata), planes = wide && now - wide.at < 60_000 ? wide.planes : JSON.parse(bodies.get(iata)!).planes ?? [];
    const r = arrStep(iata, def.center, runwaysOf(def), planes, w, now);
    if (r.upserts.length) await admin.from("arr_watch").upsert(r.upserts);
    if (r.samples.length) { const { error } = await admin.from("rwy_samples").insert(r.samples); if (error) console.error("rwy_samples", error.message); else n += r.samples.length; }
    if (r.deletes.length) await admin.from("arr_watch").delete().eq("iata", iata).in("hex", r.deletes);
  }
  return n;
}

// ---- 羽田・成田の地上の動き（移行199）：着陸 → スポットで止まる、動き出す → 離陸。地上を走った時間とスポットの位置を残す ----
async function recordGround(bodies: Map<string, string>) {
  const aps = LEARN_APS.filter((k) => bodies.has(k)); if (!aps.length) return 0;
  const { data: rows, error } = await admin.from("ground_watch").select("*").in("iata", aps);
  if (error) throw new Error("ground_watch " + error.message);
  const now = Date.now(); let n = 0;
  for (const iata of aps) {
    // deno-lint-ignore no-explicit-any
    const def = (OPS_AIRPORTS as any)[iata]; if (!def) continue;
    const rw = runwaysOf(def), w = new Map<string, GWatch>();
    for (const r of (rows ?? []) as GWatch[]) if (r.iata === iata) w.set(r.hex, r);
    const r = groundStep(iata, Object.values(rw) as GRunway[], rw, JSON.parse(bodies.get(iata)!).ground ?? [], w, now);
    if (r.upserts.length) { const { error: e } = await admin.from("ground_watch").upsert(r.upserts); if (e) console.error("ground_watch", e.message); }
    if (r.moves.length) { const { error: e } = await admin.from("ground_moves").insert(r.moves); if (e) console.error("ground_moves", e.message); else n += r.moves.length; }
    if (r.deletes.length) await admin.from("ground_watch").delete().eq("iata", iata).in("hex", r.deletes);
  }
  return n;
}

// ---- ゴーアラウンド（推定）：着陸に向かう機体の高さの動きを見張り、降りてから上がった機体を残して、選んだ空港の人に知らせる ----
const LAST_WX = new Map<string, Record<string, unknown>>();   // 空港ごとの直近の気象通報（ゴーアラウンドを残すときに添える）
const GA_COLS = "id, endpoint, p256dh, auth, ga_airports, ga_kinds, ga_quiet, ga_gap";
// deno-lint-ignore no-explicit-any
const apName = (iata: string) => (OPS_AIRPORTS as any)[iata]?.name ?? iata;
async function gaSubs(iata: string, kind: string) {
  const { data } = await admin.from("push_subs").select(GA_COLS).contains("ga_airports", [iata]).contains("ga_kinds", [kind]);
  return (data ?? []).filter((s) => !(s.ga_quiet && quietNow()));
}
async function trackGoArounds(bodies: Map<string, string>) {
  const since = new Date(Date.now() - 10 * 60_000).toISOString();
  const { data: rows } = await admin.from("ga_watch").select("*").in("iata", [...bodies.keys()]).gt("updated_at", since);
  const byAp = new Map<string, Map<string, Watch>>();
  for (const r of (rows ?? []) as Watch[]) { if (!byAp.has(r.iata)) byAp.set(r.iata, new Map()); byAp.get(r.iata)!.set(r.hex, r); }
  const now = Date.now(); let found = 0;
  for (const [iata, body] of bodies) {
    // deno-lint-ignore no-explicit-any
    const def = (OPS_AIRPORTS as any)[iata]; if (!def) continue;
    const planes = JSON.parse(body).planes ?? [], r = gaStep(iata, planes, byAp.get(iata) ?? new Map(), now);
    if (r.upserts.length) await admin.from("ga_watch").upsert(r.upserts);
    if (r.deletes.length) await admin.from("ga_watch").delete().eq("iata", iata).in("hex", r.deletes);
    // もう一度進入して低く降りた（着陸したとみられる）：40分以内のゴーアラウンドの機体が、空港の近くで 300ft 以下に
    for (const p of planes) if (p.phase === "arr" && p.alt_ft != null && p.alt_ft <= 300 && p.dist_km <= 5)
      await admin.from("ga_events").update({ again_at: new Date(now).toISOString() }).eq("iata", iata).eq("hex", p.id).is("again_at", null).gt("at", new Date(now - 40 * 60_000).toISOString()).lt("at", new Date(now - 2 * 60_000).toISOString());
    for (const e of r.events) {
      if (!LAST_WX.get(iata)) { try { const m = (await fetchMetars([def.icao])).get(def.icao); if (m) LAST_WX.set(iata, { time: m.time, wdir: m.wdir, wspd: m.wspd, wgst: m.wgst, vis_m: m.vis_m, raw: m.raw }); } catch { /* 天気なしで残す */ } }
      const rwy = guessRwy(e.low_lat, e.low_lon, e.low_hdg, runwaysOf(def));
      const { low_lat: _a, low_lon: _b, low_hdg: _c, ...rest } = e;
      const { data: ins, error } = await admin.from("ga_events").insert({ ...rest, rwy, wx: LAST_WX.get(iata) ?? null }).select("id").single();
      if (error || !ins) { console.error("ga insert", error?.message); continue; }
      found++;
      const w = LAST_WX.get(iata) as { wdir?: number; wspd?: number; wgst?: number } | undefined;
      const wind = w && w.wspd != null ? `。いまの風 ${w.wdir == null ? "風向き不定" : DIR16[Math.round(w.wdir / 22.5) % 16]} ${w.wspd}kt${w.wgst ? `・突風 ${w.wgst}kt` : ""}` : "";
      const name = e.flight ?? e.callsign ?? "機体";
      for (const s of await gaSubs(iata, "plane")) {
        if (!(await firstTime(s.id, `ga-${ins.id}`))) continue;
        await sendOne(s, { title: `${apName(iata)}で ${name} がゴーアラウンドしたようです`, body: `${rwy ? rwy + " に" : ""}降りる手前で上昇に移りました（機体の位置からの推定）${wind}。`, tag: `ga-${ins.id}`, url: `./#ops-${iata}/ga/${ins.id}` });
      }
      // 続いたとき：1時間に2機以上
      const { count } = await admin.from("ga_events").select("id", { count: "exact", head: true }).eq("iata", iata).gt("at", new Date(now - 3600_000).toISOString());
      if ((count ?? 0) >= 2) {
        const hour = new Date(now + 9 * 3600_000).toISOString().slice(0, 13);
        for (const s of await gaSubs(iata, "cluster")) {
          if (!(await firstTime(s.id, `gac-${iata}@${hour}`))) continue;
          await sendOne(s, { title: `${apName(iata)}でゴーアラウンドが続いています`, body: `この1時間に ${count}機（機体の位置からの推定）${wind}。`, tag: `gac-${iata}`, url: `./#ops-${iata}/ga` });
        }
      }
    }
  }
  return found;
}
const DIR16 = ["北", "北北東", "北東", "東北東", "東", "東南東", "南東", "南南東", "南", "南南西", "南西", "西南西", "西", "西北西", "北西", "北北西"];
const GA_KIND_JA: Record<string, string> = { wind: "強い横風・突風", cloud: "低い雲・見通しの悪さ", ts: "雷・ウインドシア" };
// ゴーアラウンドが起きやすい天気（気象通報からの目安）を、選んだ人に知らせる。同じ空港・種類は3時間に1回（または通報ごと）
// deno-lint-ignore no-explicit-any
async function notifyGaWeather(def: any, m: any, mode: string | null) {
  const arr = (def.modes?.[mode ?? ""]?.arr ?? []) as string[], rw = runwaysOf(def);
  const risk = wxRisk(m ? { ...m, raw: m.raw } : null, arr.map((id) => rw[id]?.hdg).filter((h): h is number => typeof h === "number"));
  if (risk.level < 2) return 0;
  let sent = 0;
  for (const kind of risk.kinds) for (const s of await gaSubs(def.iata, kind)) {
    const key = s.ga_gap === 0 ? `gaw-${def.iata}-${kind}@${m.time}` : `gaw-${def.iata}-${kind}@${Math.floor(Date.now() / (3 * 3600_000))}`;
    if (!(await firstTime(s.id, key.slice(0, 60)))) continue;
    if (await sendOne(s, { title: `${def.name}は、ゴーアラウンドが起きやすい天気です`, body: `${risk.reasons.join("・")}（気象通報からの目安。${GA_KIND_JA[kind] ?? ""}）。`, tag: `gaw-${def.iata}`, url: `./#ops-${def.iata}/gawx` })) sent++;
  }
  return sent;
}

// 運用の判定を ops_log に残す（気象通報は14空港を1回でまとめて取る）
// deno-lint-ignore no-explicit-any
async function logOps(bodies: Map<string, string>) {
  const defs = Object.values(OPS_AIRPORTS) as any[];
  const wx = await fetchMetars(defs.map((d) => d.icao));
  const rows = [];
  for (const d of defs) {
    const body = bodies.get(d.iata); if (!body) continue;
    const planes = (JSON.parse(body).planes ?? []) as any[];
    const m = wx.get(d.icao) ?? null, est = d.estimate(m), obs = observeOps(planes, d) as any;
    if (m) LAST_WX.set(d.iata, { time: m.time, wdir: m.wdir, wspd: m.wspd, wgst: m.wgst, vis_m: m.vis_m, raw: m.raw });
    try { await notifyGaWeather(d, m, obs && !obs.mixed && obs.mode ? obs.mode : est.unsure ? null : est.mode); } catch (e) { console.error("ga weather", e); }
    rows.push({
      iata: d.iata, wdir: m?.wdir ?? null, wspd: m?.wspd ?? null, metar_at: m?.time ?? null,
      est_mode: est.mode, est_unsure: !!est.unsure,
      obs_mode: obs && !obs.mixed ? obs.mode : null, obs_mixed: !!(obs && obs.mixed),
      obs_arr: obs && !obs.mixed ? Object.values(obs.n ?? {}).reduce((a: number, b) => a + (b as number), 0) : 0,
      obs_dep: obs && !obs.mixed ? obs.dep ?? 0 : 0,
      planes: planes.filter((p) => p.phase === "arr" || p.phase === "dep").length,
    });
  }
  if (rows.length) { const { error } = await admin.from("ops_log").insert(rows); if (error) throw error; }
  return rows.length;
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
  if (req.method !== "GET") return new Response(JSON.stringify({ error: "GET only" }), { status: 405, headers: JSON_HEADERS });
  const iata = (new URL(req.url).searchParams.get("iata") || "").toUpperCase();
  // 記録用（pg_cron が30秒ごとに呼ぶ）：東・西の円の12空港は毎回、新千歳は毎分の前半、那覇は後半に線を足す
  if (iata === "RECORD") {
    const started = Date.now(), slot = Math.floor(started / 30_000), first = slot % 2 === 0;   // first：毎分の前半の回
    // 問い合わせは1回に3つまで：東の円・西の円と、新千歳か那覇
    const list = [...Object.keys(REGION_OF).filter((k) => k !== "CTS" && k !== "OKA"), first ? "CTS" : "OKA"];
    const done: Record<string, string> = {}, bodies = new Map<string, string>();
    // adsb.lol は同時にたくさん問い合わせると断る（429・420）ので、3秒ずつあけて1つずつ
    for (const [i, k] of list.entries()) {
      const key = REGION_OF[k] ?? k, cached = regionCache.get(key);
      if (i && !(cached && Date.now() - cached.at < TTL)) await new Promise((r) => setTimeout(r, 3000));
      try { bodies.set(k, await snapshot(k)); done[k] = "ok"; } catch (e) { done[k] = e instanceof Error ? e.message.slice(0, 40) : "error"; }
    }
    // 日本中の機体の最新の位置を残す（便の見張り用）
    try { await recordPositions(bodies, slot); } catch (e) { console.error("positions", e); }
    // だれかが見ている空港（見る人のしるしが3分以内）だけ、置き場の答えを今回のものにする。見る人が待たずに新しい答えを読める（11/21 見回り 7）
    let shared = 0;
    try {
      const ks = [...bodies.keys()], sh = await readShared(admin, ks.map(SEEN));
      for (const k of activeAirports(sh, SEEN, ks, Date.now())) { await writeShared(admin, SHARED(k), JSON.parse(bodies.get(k)!)); shared++; }
    } catch (e) { console.error("traffic shared", e); }
    // 特別塗装機：今回取った円の中に、一覧の登録記号の機体がいれば残す
    let liveries = 0;
    try { liveries = await recordLiveries(bodies); } catch (e) { console.error("livery", e); }
    // 5分ごと（毎時0・5・10…分）に、運用の判定を記録する（画面と同じ判定の仕方。_shared/ops_core.js）
    let logged = 0;
    // 前半は那覇以外の13空港、後半は那覇（那覇は後半にしか機体を取らないため）
    if (new Date().getUTCMinutes() % 5 === 0) {
      const only = first ? null : ["OKA"];
      try { logged = await logOps(only ? new Map([...bodies].filter(([k]) => only.includes(k))) : bodies); } catch (e) { console.error("ops_log", e); }
    }
    // ゴーアラウンド（推定）を見張る
    let ga = 0;
    try { ga = await trackGoArounds(bodies); } catch (e) { console.error("go-around", e); }
    // 着陸する滑走路の学習用の記録（羽田・成田）
    let learned = 0;
    try { learned = await learnRunways(bodies); } catch (e) { console.error("rwy learn", e); }
    // 羽田・成田の地上の動き（移行199 の前は ground_watch が読めず、ここで止まるだけ）
    let ground = 0;
    try { ground = await recordGround(bodies); } catch (e) { console.error("ground", e); }
    // 撮影の知らせ（着陸の数分前）と、運用の変化の知らせ（運用を記録したあと）
    let spot = 0;
    try { spot = await notifySpot(bodies); } catch (e) { console.error("spot push", e); }
    try { spot += await notifySpotDep(); } catch (e) { console.error("spot dep push", e); }
    if (logged) { try { spot += await notifyOpsChange([...bodies.keys()]); } catch (e) { console.error("ops push", e); } }
    // 知らせた記録は2日で消す（30分に1回）
    if (new Date().getUTCMinutes() % 30 === 0 && first) { try { await admin.from("spot_notified").delete().lt("notified_at", new Date(Date.now() - 2 * 864e5).toISOString()); } catch { /* 次の回に */ } }
    return new Response(JSON.stringify({ recorded: done, logged, liveries, spot, ga, learned, ground, shared }), { headers: JSON_HEADERS });
  }
  if (!AIRPORTS[iata]) return new Response(JSON.stringify({ error: "unsupported airport" }), { status: 404, headers: JSON_HEADERS });
  try {
    // 例：Server-Timing: shared;dur=8（置き場の答えを使った）／shared-stale;dur=8（20〜60秒前の答えを返し、裏で作り直す）／shared-miss;dur=8, live;dur=35, trails;dur=50, put;dur=60（作った。始めからの時間）。記録が止まっていて adsb.lol に聞いたときは adsb が出る
    const took: string[] = [], body = await snapshot(iata, true, took);
    return new Response(body, { headers: { ...JSON_HEADERS, "Cache-Control": "max-age=10", "Server-Timing": took.join(", "), "Access-Control-Expose-Headers": "Server-Timing" } });
  } catch (e) {
    console.error(e);
    const hit = cache.get(iata);
    if (hit) return new Response(hit.body, { headers: { ...JSON_HEADERS, "X-Stale": "1" } });
    // この入れ物に記憶がなくても、置き場に5分以内の答えがあればそれを出す
    const sh = (await readShared(admin, [SHARED(iata)])).get(SHARED(iata));
    if (sh?.v && Date.now() - sh.at < STALE_MAX) return new Response(JSON.stringify(sh.v), { headers: { ...JSON_HEADERS, "X-Stale": "1" } });
    const why = e instanceof Error ? (e.name === "TimeoutError" ? "timeout" : e.message.slice(0, 60)) : "error";
    return new Response(JSON.stringify({ error: "unavailable", why }), { status: 503, headers: JSON_HEADERS });
  }
});
