// ダッシュボードのエディタに貼り付ける用の1ファイル版（checkin/index.ts と _shared/judge.ts を結合したもの）
// POST /functions/v1/checkin
// 端末は「位置・誤差・取得時刻」だけを送る。判定・記録・フライト成立はすべてここで行う。

// チェックイン判定（サーバー側）。DBやネットワークに触れない純粋な関数だけを置く。
// 数値は 2026年10月の羽田実地検証を反映している。

// extra：番外編（自衛隊・米軍の飛行場、滑空場）。民間空港より優先度が低く、これらとの間はフライトにしない
type Airport = { id: number; name: string; iata: string; lat: number; lon: number; radius_m: number; rare: boolean; extra?: boolean };
type Terminal = { id: string; airport_id: number; name: string; tag: string; lat: number; lon: number; stamp_m?: number };
type LastCheckin = { airport_id: number; terminal_id: string | null; at: number } | null;
type Position = { lat: number; lon: number; acc: number; ts: number };

const RULE = {
  maxAccuracyM: 1000,      // これより誤差が大きい位置は受け付けない
  maxPositionAgeMs: 5 * 60e3, // 端末で取得してから5分以上たった位置は古いとみなす
  maxQueuedAgeMs: 24 * 36e5,  // 電波がなく端末に保留したチェックインは、24時間以内なら受け付ける
  maxFutureSkewMs: 2 * 60e3,  // 端末時計の進みすぎの許容
  minIntervalMs: 20e3,     // 同じ利用者の連続チェックインの最短間隔
  sameSpotMin: 30,         // 同じ空港・同じターミナルへの再チェックインを無視する分数
  flightMaxGapH: 24,       // 出発から到着までの最大時間
  flightMaxKmh: 1000,      // これより速い移動はフライトとして認めない
  termRadiusM: 800,        // ターミナルから800m以内も空港の範囲とする
  termStampM: 400,         // ターミナルの印はそのターミナルから400m以内のときだけ
};

function km(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const R = 6371, r = Math.PI / 180;
  const dl = (b.lat - a.lat) * r, dn = (b.lon - a.lon) * r;
  const h = Math.sin(dl / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dn / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

type Place = { airport: Airport; terminal: Terminal | null; within: boolean; distKm: number };

// 民間空港の範囲内なら民間空港。そうでなければ、範囲内の番外編の飛行場。どちらでもなければ、いちばん近い民間空港（範囲外の案内用）
function locate(p: { lat: number; lon: number }, airports: Airport[], terminals: Terminal[]): Place {
  const civil = airports.filter((a) => !a.extra), extra = airports.filter((a) => a.extra);
  const c = locateIn(p, civil.length ? civil : airports, terminals);
  if (c.within || !extra.length) return c;
  let eb = extra[0], ed = Infinity;
  for (const a of extra) { const k = km(p, a); if (k < ed) { ed = k; eb = a; } }
  if (ed * 1000 <= eb.radius_m) return { airport: eb, terminal: null, within: true, distKm: ed };
  return c;
}
function locateIn(p: { lat: number; lon: number }, airports: Airport[], terminals: Terminal[]): Place {
  let best = airports[0], d = Infinity;
  for (const a of airports) { const k = km(p, a); if (k < d) { d = k; best = a; } }
  const byId = new Map(airports.map((a) => [a.id, a]));
  for (const t of terminals) { const k = km(p, t); if (k < d) { d = k; best = byId.get(t.airport_id)!; } }
  let term: Terminal | null = null, tk = Infinity;
  for (const t of terminals) { if (t.airport_id !== best.id) continue; const k = km(p, t); if (k < tk) { tk = k; term = t; } }
  const airportKm = km(p, best);
  const within = airportKm * 1000 <= best.radius_m || (term !== null && tk * 1000 <= RULE.termRadiusM);
  return { airport: best, terminal: term && tk * 1000 <= (term.stamp_m ?? RULE.termStampM) ? term : null, within, distKm: Math.min(d, airportKm) };
}

type Decision =
  | { ok: false; reason: string; message: string; place?: Place }
  | {
    ok: true; at: number; place: Place; flags: string[];
    flight: { from: number; to: number; dep: number; arr: number; km: number } | null;
  };

// queued = 電波がなく端末に保留していたチェックイン。判定の時刻は端末が位置を取った時刻（p.ts）を使い、offline の印を付ける
function decide(p: Position, now: number, last: LastCheckin, airports: Airport[], terminals: Terminal[], queued = false): Decision {
  if (!(Number.isFinite(p.lat) && Number.isFinite(p.lon) && Math.abs(p.lat) <= 90 && Math.abs(p.lon) <= 180)) {
    return { ok: false, reason: "bad_position", message: "位置の形式が正しくありません。" };
  }
  if (!Number.isFinite(p.acc) || p.acc <= 0) return { ok: false, reason: "bad_accuracy", message: "位置の誤差が不明です。" };
  const maxAge = queued ? RULE.maxQueuedAgeMs : RULE.maxPositionAgeMs;
  if (!Number.isFinite(p.ts) || now - p.ts > maxAge || p.ts - now > RULE.maxFutureSkewMs) {
    return { ok: false, reason: "stale_position", message: queued ? "24時間以上前のスタンプは送れません。" : "古い位置は使えません。もう一度チェックインしてください。" };
  }
  const at = queued ? Math.min(p.ts, now) : now;
  if (queued && last && at <= last.at) {
    return { ok: false, reason: "out_of_order", message: "このスタンプより後の記録がすでにあるため、送れませんでした。" };
  }
  if (p.acc > RULE.maxAccuracyM) {
    return { ok: false, reason: "low_accuracy", message: `位置の精度が低すぎます（誤差 約${Math.round(p.acc)}m）。窓の近くか屋外でもう一度押してください。` };
  }
  if (last && at - last.at < RULE.minIntervalMs) {
    return { ok: false, reason: "too_soon", message: "少し時間をおいてからもう一度押してください。" };
  }
  const place = locate(p, airports, terminals);
  if (!place.within) {
    const rest = Math.max(0, place.distKm - place.airport.radius_m / 1000);
    return { ok: false, reason: "out_of_range", message: `${place.airport.name}の判定範囲の外です。あと約${rest.toFixed(1)}km近づいてください。`, place };
  }
  const tid = place.terminal ? place.terminal.id : null;
  if (last && last.airport_id === place.airport.id && last.terminal_id === tid && at - last.at < RULE.sameSpotMin * 60e3) {
    return { ok: false, reason: "already", message: "ここのスタンプは、もうもらっています。", place };
  }

  const flags: string[] = [];
  if (p.acc > 300) flags.push("low_accuracy");
  if (queued) flags.push("offline");
  let flight = null;
  if (last && last.airport_id !== place.airport.id) {
    const h = (at - last.at) / 36e5;
    const a = airports.find((x) => x.id === last.airport_id);
    if (a && h <= RULE.flightMaxGapH && !a.extra && !place.airport.extra) {
      const d = km(a, place.airport);
      if (h > 0 && d / h <= RULE.flightMaxKmh) flight = { from: a.id, to: place.airport.id, dep: last.at, arr: at, km: d };
      else flags.push("impossible_speed"); // 旅客機でも不可能な速さ。フライトにせず、目視確認の対象にする
    }
  }
  return { ok: true, at, place, flags, flight };
}

import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import { weather, wxCode } from "../_shared/airport_now.ts";
import { OPS_AIRPORTS } from "../_shared/ops_core.js";
import { type CheckinWx, pickWx, WX_NONE } from "../_shared/checkin_wx.ts";
import { readShared } from "../_shared/edge_cache.ts";
import { againBody, type CheckinRow, type FlightRow, isUniqueViolation, parseCid } from "../_shared/idem.ts";
import { roundPos } from "../_shared/pos.ts";

const URL = Deno.env.get("SUPABASE_URL")!;
const SERVICE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const admin = createClient(URL, SERVICE_KEY, { auth: { persistSession: false } });

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { ...CORS, "Content-Type": "application/json" } });

// 非常停止（運営画面で切り替え）。30秒ごとに読み直す
let allowedCache: { v: boolean; until: number } | null = null;
async function checkinAllowed(): Promise<boolean> {
  if (allowedCache && Date.now() < allowedCache.until) return allowedCache.v;
  const { data, error } = await admin.rpc("checkin_allowed");
  const v = error ? true : data !== false;            // 読めないときは止めない（判定そのものは別に守られている）
  allowedCache = { v, until: Date.now() + 30_000 };
  return v;
}
// 記録は本処理を待たせない（失敗してもチェックインには影響させない）
// deno-lint-ignore no-explicit-any
const background = (p: PromiseLike<unknown>) => { const q = Promise.resolve(p).catch(() => {}); const rt = (globalThis as any).EdgeRuntime; if (rt?.waitUntil) rt.waitUntil(q); };

// チェックインしたときの空港の天気（気象通報）。同じ空港は10分使い回し、2.5秒で取れなければあきらめる。
// 配信元に取りに行くのは、データベースの中で決まらなかったときだけで、印を返したあとに回す（wxLater）
const wxCache = new Map<string, { at: number; v: { weather: string | null; wind_kt: number | null } }>();
async function wxAt(icao: string | null | undefined): Promise<{ weather: string | null; wind_kt: number | null }> {
  const none = { weather: null, wind_kt: null };
  if (!icao || !/^[A-Z]{4}$/.test(icao)) return none;
  const hit = wxCache.get(icao);
  if (hit && Date.now() - hit.at < 10 * 60_000) return hit.v;
  try {
    const r = await fetch(`https://aviationweather.gov/api/data/metar?ids=${icao}&format=json`, { headers: { "User-Agent": "soramemo (checkin)" }, signal: AbortSignal.timeout(2500) });
    if (!r.ok) return none;
    const m = (await r.json())[0];
    if (!m) return none;
    const w = weather(m);
    const v = { weather: wxCode(w.sky), wind_kt: w.wspd == null ? null : Math.min(200, Math.max(0, Math.round(w.wspd))) };
    wxCache.set(icao, { at: Date.now(), v });
    return v;
  } catch { return none; }
}

// 待たせない天気：記憶 → 置き場（edge_cache）→ 天気の記録（wx_obs）。データベースを1往復ずつ並べて読む（data/stamp-fast）
// 決まらなければ null（印を返したあとで wxLater が配信元から書き足す）
async function wxFast(icao: string | null | undefined): Promise<CheckinWx | null> {
  if (!icao || !/^[A-Z]{4}$/.test(icao)) return WX_NONE;
  const hit = wxCache.get(icao);
  if (hit && Date.now() - hit.at < 10 * 60_000) return hit.v;
  try {
    const [sh, ob] = await Promise.all([
      readShared(admin, [`now:wx:${icao}`]),
      admin.from("wx_obs").select("at, raw, wspd").eq("icao", icao)
        .gt("at", new Date(Date.now() - 2 * 3600_000).toISOString()).order("at", { ascending: false }).limit(1),
    ]);
    const v = pickWx(sh.get(`now:wx:${icao}`), ob.data?.[0]);
    if (v) wxCache.set(icao, { at: Date.now(), v });
    return v;
  } catch { return null; }
}
// 印を返したあとで、配信元から天気を取ってその印に書き足す（まだ空のときだけ）
function wxLater(icao: string, checkinId: number | string) {
  background((async () => {
    const v = await wxAt(icao);
    if (v.weather == null && v.wind_kt == null) return;
    await admin.from("checkins").update({ weather: v.weather, wind_kt: v.wind_kt }).eq("id", checkinId).is("weather", null).is("wind_kt", null);
  })());
}

// チェックインしたときの空港の運用（運用タブの14空港だけ）：運用の判定の記録（ops_log）の直近10分から。
// 実際の機体での判定を優先し、なければ風からの推定（決められたときだけ）。名前は画面と同じ（_shared/ops_core.js）
async function opsAt(iata: string | null | undefined): Promise<string | null> {
  // deno-lint-ignore no-explicit-any
  const def = iata ? (OPS_AIRPORTS as any)[iata] : null;
  if (!def) return null;
  try {
    const { data } = await admin.from("ops_log").select("est_mode, est_unsure, obs_mode").eq("iata", iata)
      .gt("at", new Date(Date.now() - 10 * 60_000).toISOString()).order("at", { ascending: false }).limit(1);
    const r = data?.[0]; if (!r) return null;
    const mode = r.obs_mode ?? (r.est_unsure ? null : r.est_mode);
    return mode && def.modes[mode] ? String(def.modes[mode].label).slice(0, 40) : null;
  } catch { return null; }
}

// 空港とターミナルはほぼ変わらないので、関数のインスタンスごとに一度だけ読む
let master: { airports: Airport[]; terminals: Terminal[] } | null = null;
async function loadMaster() {
  if (master) return master;
  const [a, t] = await Promise.all([
    admin.from("airports").select("id,name,iata,icao,lat,lon,radius_m,rare,game_target,extra_kind").or("game_target.eq.true,extra_kind.not.is.null"),
    admin.from("terminals").select("id,airport_id,name,tag,lat,lon,stamp_m"),
  ]);
  if (a.error || t.error) throw a.error ?? t.error;
  // 番外編（自衛隊・米軍の飛行場、滑空場、飛行場）は extra_kind で見分け、extra の印を付ける（民間空港より優先度が低く、フライトにしない）
  // deno-lint-ignore no-explicit-any
  const airports = (a.data as any[]).map((r) => ({ ...r, iata: r.iata ?? r.icao ?? "", extra: !r.game_target && !!r.extra_kind })) as Airport[];
  master = { airports, terminals: t.data as Terminal[] };
  return master;
}

// 同じ人・同じ client_id の印と、その印でできた便を読む（なければ null）
async function findByCid(userId: string, cid: string): Promise<{ ci: CheckinRow; flight: FlightRow } | null> {
  const { data: ci, error } = await admin.from("checkins")
    .select("id,airport_id,terminal_id,created_at,flags,weather,wind_kt,ops")
    .eq("user_id", userId).eq("client_id", cid).maybeSingle();
  if (error) throw error;
  if (!ci) return null;
  const { data: fl, error: fe } = await admin.from("flights")
    .select("id,from_airport,to_airport,dep_at,arr_at,distance_km")
    .eq("user_id", userId).eq("arr_checkin", ci.id).limit(1);
  if (fe) throw fe;
  return { ci: ci as CheckinRow, flight: (fl?.[0] ?? null) as FlightRow };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ ok: false, reason: "method", message: "POSTのみ" }, 405);

  // 利用者の確認（ログイン中のトークンが必要）
  const jwt = (req.headers.get("Authorization") ?? "").replace(/^Bearer\s+/i, "");
  const { data: u, error: ue } = await admin.auth.getUser(jwt);
  if (ue || !u?.user) return json({ ok: false, reason: "auth", message: "ログインしてください。" }, 401);
  const userId = u.user.id;

  // 非常停止・回数制限（1人1分に20回まで）・空港の表・前の印・送られた中身は、互いに待たないので同時に読む（data/stamp-fast）。
  // 判断の順番（止まっている → 回数 → 中身）は前と同じ。読むだけなので、断る場合に先に読んでいても記録は変わらない
  const t0 = Date.now();
  const bodyP = req.json().then((v) => ({ ok: true as const, v }), () => ({ ok: false as const, v: null }));
  const [allowed, rate, bodyR, masterR, lastR, prevR] = await Promise.all([
    checkinAllowed(),
    admin.rpc("rl_check", { p_key: "checkin:" + userId, p_limit: 20, p_window_sec: 60 }),
    bodyP,
    loadMaster().then((v) => ({ v, e: null }), (e) => ({ v: null, e })),
    admin.from("checkins").select("id,airport_id,terminal_id,created_at").eq("user_id", userId)
      .order("created_at", { ascending: false }).limit(1),
    // 送り直し（同じ client_id）なら1回目の印を読む（data/idem・移行200）。ID がなければ読まない
    bodyP.then((b) => {
      const cid = parseCid(b.v?.cid);
      return cid ? findByCid(userId, cid).catch(() => null) : null;   // 読めなければ前と同じ判定へ（一意の索引が二重を止める）
    }),
  ]);
  if (!allowed) {
    return json({ ok: false, reason: "paused", message: "ただいまスタンプの受付を一時停止しています。しばらくしてからもう一度お試しください。" }, 503);
  }
  if (rate.data === false) return json({ ok: false, reason: "rate", message: "短い時間に何度も押されています。少し待ってからもう一度押してください。" }, 429);

  if (!bodyR.ok) return json({ ok: false, reason: "bad_request", message: "送信内容を読めませんでした。" }, 400);
  const body: { lat?: number; lon?: number; acc?: number; ts?: number; queued?: boolean; cid?: string } = bodyR.v ?? {};
  const cid = parseCid(body.cid);
  // 同じ ID の印がもうある＝返事だけ届かなかった送り直し。判定をやり直さず、1回目の印を成功として返す
  if (prevR) {
    console.log(JSON.stringify({ ev: "checkin_again", total: Date.now() - t0 }));
    return json(againBody(prevR.ci, prevR.flight));
  }

  try {
    if (!masterR.v) throw masterR.e;
    const { airports, terminals } = masterR.v;
    const { data: lastRows, error: le } = lastR;
    if (le) throw le;
    const last = lastRows?.[0]
      ? { airport_id: lastRows[0].airport_id, terminal_id: lastRows[0].terminal_id, at: Date.parse(lastRows[0].created_at) }
      : null;

    const now = Date.now();
    const d = decide({ lat: Number(body.lat), lon: Number(body.lon), acc: Number(body.acc), ts: Number(body.ts) }, now, last, airports, terminals, body.queued === true);
    if (!d.ok) {
      // 判定ルールの見直し用に、断った理由を記録する（利用者IDと座標は残さず、最寄り空港・距離・誤差の目安だけ）
      if (["out_of_range", "low_accuracy", "stale_position", "too_soon", "already"].includes(d.reason)) {
        const acc = Number(body.acc);
        background(admin.rpc("log_rejection", {
          p_reason: d.reason, p_airport: d.place?.airport.id ?? null,
          p_dist_km: d.place ? Math.round(d.place.distKm * 10) / 10 : null,
          p_accuracy: Number.isFinite(acc) ? Math.min(99990, Math.round(acc / 10) * 10) : null, p_queued: body.queued === true,
        }));
      }
      return json({ ok: false, reason: d.reason, message: d.message,
        nearest: d.place ? { airport_id: d.place.airport.id, dist_km: d.place.distKm } : null });
    }

    // 初訪問かどうか（印の演出用）
    const [fa, ft, wx, ops] = await Promise.all([
      admin.from("checkins").select("id", { count: "exact", head: true }).eq("user_id", userId).eq("airport_id", d.place.airport.id),
      d.place.terminal
        ? admin.from("checkins").select("id", { count: "exact", head: true }).eq("user_id", userId).eq("terminal_id", d.place.terminal.id)
        : Promise.resolve({ count: 1 }),
      // deno-lint-ignore no-explicit-any
      wxFast((d.place.airport as any).icao),
      // deno-lint-ignore no-explicit-any
      opsAt((d.place.airport as any).iata),
    ]);

    const t1 = Date.now();
    const w = wx ?? WX_NONE;
    const { data: ci, error: ie } = await admin.from("checkins").insert({
      user_id: userId, airport_id: d.place.airport.id, terminal_id: d.place.terminal?.id ?? null,
      // 位置は小数3桁（約100m）に丸めて残す（判定は上の decide で丸める前の値でした）。精度はそのまま
      lat: roundPos(body.lat), lon: roundPos(body.lon), accuracy_m: body.acc, position_at: new Date(Number(body.ts)).toISOString(),
      created_at: new Date(d.at).toISOString(), flags: d.flags,
      weather: w.weather, wind_kt: w.wind_kt, ops, client_id: cid,
    }).select("id,created_at").single();
    if (ie) {
      // 同じ ID がほぼ同時に2回届き、もう一方が先に書いた：その印を成功として返す
      if (cid && isUniqueViolation(ie)) {
        const again = await findByCid(userId, cid);
        if (again) return json(againBody(again.ci, again.flight));
      }
      throw ie;
    }
    // データベースの中で天気が決まらなかったときだけ、返したあとで配信元から書き足す
    // deno-lint-ignore no-explicit-any
    if (wx == null) wxLater((d.place.airport as any).icao, ci.id);

    // 行事のボーナス（期間中、空港ごとに1回。経営の資金）とフライトの記録は、どちらも印のあとで互いに待たないので同時に。
    // ボーナスが失敗してもチェックインは成功のまま（前と同じ）。フライトの記録が失敗したら前と同じく 500
    const [bonusR, flightR] = await Promise.all([
      admin.rpc("grant_event_bonus", { p_uid: userId, p_airport: d.place.airport.id, p_at: ci.created_at }),
      d.flight
        ? admin.from("flights").insert({
          user_id: userId, from_airport: d.flight.from, to_airport: d.flight.to,
          dep_checkin: lastRows![0].id, arr_checkin: ci.id,
          dep_at: new Date(d.flight.dep).toISOString(), arr_at: ci.created_at, distance_km: d.flight.km, client_id: cid,
        }).select("id,from_airport,to_airport,dep_at,arr_at,distance_km").single()
        : Promise.resolve({ data: null, error: null }),
    ]);
    let bonus: unknown[] = [];
    if (bonusR.error) console.error("event bonus", bonusR.error.message); else if (Array.isArray(bonusR.data)) bonus = bonusR.data;
    if (flightR.error) throw flightR.error;
    const flight = flightR.data;
    // かかった時間（利用者IDと位置は書かない）。読む・判定まで／記録まで
    console.log(JSON.stringify({ ev: "checkin_ms", read: t1 - t0, total: Date.now() - t0, wx: wx == null ? "later" : "db", flight: !!d.flight }));

    return json({
      ok: true, at: ci.created_at,
      airport_id: d.place.airport.id, terminal_id: d.place.terminal?.id ?? null,
      first_airport: (fa.count ?? 0) === 0, first_terminal: (ft.count ?? 0) === 0,
      flight, flags: d.flags, weather: w.weather, wind_kt: w.wind_kt, ops, bonus,
    });
  } catch (e) {
    console.error(e);
    return json({ ok: false, reason: "server", message: "サーバーで問題が起きました。少し待ってからもう一度押してください。" }, 500);
  }
});
