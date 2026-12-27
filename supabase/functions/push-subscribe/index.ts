// スマホへの通知（遅れ・ダイバートのお知らせ）の申し込み・取り消し。ログインは不要（ブラウザの購読と、選んだ空港だけを持つ）。
//   GET  /functions/v1/push-subscribe                         → { key: VAPID の公開鍵, apns: iPhone アプリへ送る鍵があるか }（鍵がまだなければ key は null・apns は false）
//   iPhone アプリ（12/14）：endpoint は "https://api.push.apple.com/3/device/<デバイストークン>"、keys は付けない（送るのは _shared/send_push.ts）
//   POST /functions/v1/push-subscribe  { endpoint, keys:{p256dh, auth}, airports:["HND", ...], flights:["JL509@2026-10-26", ...] }
//        → 申し込み（同じ endpoint は上書き）。flights は「この便に乗る」で選んだ便・先の便の予定（30便まで）
//        sp_airports:["HND", ...] を付けると、その空港に特別塗装機が着陸に向かってきたときも知らせる
//        sp_regs:["JA339J", ...] を付けると、その特別塗装機が新しい便で飛び始めたときに知らせる（どの空港でも。20機まで）
//        spot:{ iata:"HND", kinds:["special","big","foreign","reg","ops","dep"], lead:5, regs:["JA01XJ"], flights:["JL123@2026-10-21"] } を付けると、
//        撮影の知らせ（その空港に、選んだ種類の機体が着陸の lead 分前になったら。運用が変わったときも）。spot:null で撮影の知らせをやめる
//        ga:{ airports:["HND","NRT"], kinds:["plane","cluster","wind","cloud","ts"], quiet:true, gap:3 } を付けると、ゴーアラウンドの知らせ（推定）
//        quiet_night:true|false を付けると、夜の静かな時間（23〜7時）に特別塗装機・撮影・運用の変化の知らせを止めるかを変える（はじめは true＝止める）。
//        付けなければ前の設定のまま。乗る便・空港の遅れや欠航の知らせは止めない。ゴーアラウンドは ga.quiet のまま
//   POST /functions/v1/push-subscribe  { endpoint, remove:true }                              → 取り消し
import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import { FAM_KEYS } from "../_shared/spot_push.ts";
import { APNS_TOKEN_RE, apnsReady, apnsToken, isApns } from "../_shared/apns.ts";
import { clientIp } from "../_shared/client_ip.ts";

const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "authorization, apikey, content-type", "Access-Control-Allow-Methods": "GET, POST, OPTIONS" };
const J = { ...CORS, "Content-Type": "application/json" };
const res = (o: unknown, status = 200) => new Response(JSON.stringify(o), { status, headers: J });

const sha = async (t: string) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");

// 通知を送ってよい宛先（各ブラウザの配信サービス）だけ受け付ける
const PUSH_HOSTS = /^https:\/\/([a-z0-9-]+\.)*(fcm\.googleapis\.com|push\.services\.mozilla\.com|notify\.windows\.com|push\.apple\.com|web\.push\.apple\.com)\//;

// 撮影の知らせの設定を、決まった形だけに絞る
const KINDS = new Set(["special", "big", "foreign", "reg", "ops", "dep"]);
function spotOf(v: unknown) {
  const o = (v && typeof v === "object" ? v : {}) as Record<string, unknown>;
  const arr = (x: unknown, re: RegExp, max: number) => Array.isArray(x) ? [...new Set(x.filter((y) => typeof y === "string" && re.test(y)))].slice(0, max) as string[] : [];
  return {
    spot_iata: typeof o.iata === "string" && /^[A-Z]{3}$/.test(o.iata) ? o.iata : null,
    spot_kinds: Array.isArray(o.kinds) ? [...new Set(o.kinds.filter((k) => typeof k === "string" && KINDS.has(k)))] as string[] : [],
    spot_lead: o.lead === 3 || o.lead === 10 ? o.lead : 5,
    spot_regs: arr(o.regs, /^JA[0-9A-Z]{3,5}$/, 10),
    spot_flights: arr(o.flights, /^[A-Z0-9]{2}\d{1,4}[A-Z]?@\d{4}-\d{2}-\d{2}$/, 10),
    // 表示する機体と同じ選び方で知らせるとき：機種のまとまりと、1機ずつ選んだ特別塗装機の名前
    spot_fams: Array.isArray(o.fams) ? [...new Set(o.fams.filter((k) => typeof k === "string" && FAM_KEYS.includes(k)))] as string[] : [],
    spot_livs: Array.isArray(o.livs) ? [...new Set(o.livs.filter((k) => typeof k === "string" && k.trim().length > 0 && k.length <= 60))].slice(0, 30) as string[] : [],
  };
}

// ゴーアラウンドの知らせの設定
const GA_KINDS = new Set(["plane", "cluster", "wind", "cloud", "ts"]);
function gaOf(v: unknown) {
  const o = (v && typeof v === "object" ? v : {}) as Record<string, unknown>;
  return {
    ga_airports: Array.isArray(o.airports) ? [...new Set(o.airports.filter((x) => typeof x === "string" && /^[A-Z]{3}$/.test(x)))].slice(0, 14) as string[] : [],
    ga_kinds: Array.isArray(o.kinds) ? [...new Set(o.kinds.filter((k) => typeof k === "string" && GA_KINDS.has(k)))] as string[] : [],
    ga_quiet: o.quiet === true, ga_gap: o.gap === 0 ? 0 : 3,
  };
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
  if (req.method === "GET") return res({ key: Deno.env.get("VAPID_PUBLIC_KEY") || null, apns: apnsReady() });
  if (req.method !== "POST") return res({ error: "GET/POST only" }, 405);
  let b: { endpoint?: unknown; keys?: { p256dh?: unknown; auth?: unknown }; airports?: unknown; flights?: unknown; sp_airports?: unknown; sp_regs?: unknown; spot?: unknown; ga?: unknown; quiet_night?: unknown; remove?: unknown };
  try { b = await req.json(); } catch { return res({ error: "bad json" }, 400); }
  const endpoint = typeof b.endpoint === "string" ? b.endpoint : "";
  if (!PUSH_HOSTS.test(endpoint) || endpoint.length > 1000) return res({ error: "bad endpoint" }, 400);
  if (b.remove === true) {
    await admin.from("push_subs").delete().eq("endpoint", endpoint);
    return res({ ok: true, removed: true });
  }
  const apns = isApns(endpoint);
  if (apns && !APNS_TOKEN_RE.test(apnsToken(endpoint))) return res({ error: "bad endpoint" }, 400);
  // iPhone アプリの宛先には暗号の鍵がない（APNs が運ぶ）。空の文字で持つ
  const p256dh = apns ? "" : typeof b.keys?.p256dh === "string" ? b.keys.p256dh : "", auth = apns ? "" : typeof b.keys?.auth === "string" ? b.keys.auth : "";
  if (!apns && (!/^[A-Za-z0-9_-]{20,200}={0,2}$/.test(p256dh) || !/^[A-Za-z0-9_-]{8,100}={0,2}$/.test(auth))) return res({ error: "bad keys" }, 400);
  const airports = Array.isArray(b.airports) ? [...new Set(b.airports.filter((x) => typeof x === "string" && /^[A-Z]{3}$/.test(x)))].slice(0, 12) as string[] : [];
  const flights = Array.isArray(b.flights) ? [...new Set(b.flights.filter((x) => typeof x === "string" && /^[A-Z0-9]{2}\d{1,4}[A-Z]?@\d{4}-\d{2}-\d{2}$/.test(x)))].slice(0, 30) as string[] : [];
  const sp_airports = Array.isArray(b.sp_airports) ? [...new Set(b.sp_airports.filter((x) => typeof x === "string" && /^[A-Z]{3}$/.test(x)))].slice(0, 14) as string[] : [];
  const sp_regs = Array.isArray(b.sp_regs) ? [...new Set(b.sp_regs.filter((x) => typeof x === "string" && /^[A-Z0-9-]{2,10}$/.test(x)))].slice(0, 20) as string[] : [];
  const spot = spotOf(b.spot), hasSpot = !!spot.spot_iata && (spot.spot_kinds.length > 0 || spot.spot_flights.length > 0 || spot.spot_fams.length > 0 || spot.spot_livs.length > 0);
  const ga = gaOf(b.ga), hasGa = ga.ga_airports.length > 0 && ga.ga_kinds.length > 0;
  if (!airports.length && !flights.length && !sp_airports.length && !sp_regs.length && !hasSpot && !hasGa) {   // 何も選ばれていなければ取り消し
    await admin.from("push_subs").delete().eq("endpoint", endpoint);
    return res({ ok: true, removed: true });
  }
  // 申し込みの回数：同じ接続元は10分に60回、全体は10分に3,000回まで（取り消しは数えない）。数えられないときは通す
  const over = async (key: string, limit: number) => (await admin.rpc("rl_check", { p_key: key, p_limit: limit, p_window_sec: 600 })).data === false;
  const ip = clientIp(req.headers);   // 接続元が分からないときは、全体の上限だけ
  if (await over("push-sub:all", 3000) || (ip !== "unknown" && await over("push-sub:ip:" + (await sha(ip)).slice(0, 32), 60))) return res({ error: "too_many" }, 429);
  const row = { endpoint, p256dh, auth, airports, flights, sp_airports, sp_regs, ...(hasSpot ? spot : { spot_iata: null, spot_kinds: [] as string[], spot_lead: 5, spot_regs: [] as string[], spot_flights: [] as string[], spot_fams: [] as string[], spot_livs: [] as string[] }), ...(hasGa ? ga : { ga_airports: [] as string[], ga_kinds: [] as string[], ga_quiet: false, ga_gap: 3 }) };
  // 夜の静かな時間：送られてきたときだけ書く（古い画面からの申し込みでは前の設定のまま。はじめての行は列のはじめの値 true）
  if (typeof b.quiet_night === "boolean") Object.assign(row, { quiet_night: b.quiet_night });
  const { error } = await admin.from("push_subs").upsert(row, { onConflict: "endpoint" });
  if (error) { console.error(error); return res({ error: "save failed" }, 500); }
  return res({ ok: true, airports, flights, sp_airports, sp_regs, spot: hasSpot ? spot : null, ga: hasGa ? ga : null, ...(typeof b.quiet_night === "boolean" ? { quiet_night: b.quiet_night } : {}) });
});
