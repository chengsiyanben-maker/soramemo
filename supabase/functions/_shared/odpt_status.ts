// 航空会社の運航情報（ODPT の FlightInformationDeparture / FlightInformationArrival。JAL・ANA グループ）から、
import { localTime, tzOf } from "./odpt_schedule.ts";
//   ・欠航・出発の大きな遅れ・到着の大きな遅れ・ダイバート・引き返しのお知らせ
//   ・便ごとの実際の時刻（出発・到着）・変更後の時刻・状態・搭乗口（予定の便 flight_schedule に残し、フライトの記録の照合などに使う）
// を作る。機体の位置からの推定（flight_watch.ts）と違い、航空会社が出している情報なので「推定」ではない。取得とは分けて、テストしやすくしている。
// 便は、予定の便の、同じ便名（先頭の0は無視）・同じ出発空港・同じ定刻の便に結ぶ（日付は予定の便から決まる）。結べない便は使わない。
import { flightNo, gateOf, infoText } from "./airport_now.ts";
import { condMessage, condOf } from "./flight_why.ts";

export type StatusSched = { id: number; flight: string; dep: string; arr: string; std: number; sta?: number };   // ミリ秒（UTC）
export type StatusAlert = { schedule_id: number; kind: "cancel" | "delay_dep" | "delay_arr" | "divert" | "return" | "conditional"; flight: string; dep: string; arr: string; iata: string[]; message: string; late?: number };
// 遅れのお知らせを出す境目（分）。「この便に乗る」の人へは15分から（空港ごとの通知は60分から。分けるのは alert_merge.ts）
export const STATUS_DELAY_MIN = 15;
export type StatusUpdate = {
  id: number;
  dep_status?: string | null; etd?: string | null; atd?: string | null; dep_gate?: string | null;
  arr_status?: string | null; eta?: string | null; ata?: string | null; arr_gate?: string | null;
  dep_note?: string | null; arr_note?: string | null;   // 航空会社のお知らせの文（60文字まで。案内板に出す。12/14）
};
// お知らせの文を切らずに（条件付き運航の見分けに使う。infoText は60文字で切る）
const fullText = (v: unknown): string => {
  if (typeof v === "string") return v;
  if (v && typeof v === "object") { const o = v as Record<string, unknown>; return String(o.ja ?? o["ja-JP"] ?? o.en ?? Object.values(o)[0] ?? ""); }
  return "";
};

const MIN = 60_000;
const last = (v: unknown) => { const s = String(Array.isArray(v) ? v[0] ?? "" : v ?? ""); const i = s.lastIndexOf(":"); return i >= 0 ? s.slice(i + 1) : s; };
const hhmm = (v: unknown): string | null => { const m = String(v ?? "").match(/^(\d{1,2}):(\d{2})/); return m ? `${m[1].padStart(2, "0")}:${m[2]}` : null; };
const hmText = (hm: string) => `${Number(hm.slice(0, 2))}:${hm.slice(3)}`;
const norm = (f: string) => flightNo(f)?.no ?? f;
const ap = (v: unknown) => last(v).slice(0, 3).toUpperCase();
const st = (v: unknown) => { const s = last(v); return s ? s.slice(0, 40) : null; };

// 定刻 base の日の "HH:MM"（日本時間）を、base にいちばん近い時刻（ミリ秒）にする（日付をまたぐ遅れにも対応）
// 同じ便名・同じ出発空港の予定の便のうち、定刻が "HH:MM" にいちばん近い便（差が20分以内）。
// 時刻表（予定の便）と運航情報で定刻が数分ずれることがある（例：JL333 の到着が時刻表では 21:05、運航情報では 21:10）
// 時刻は、その空港の現地時刻（海外の空港は、その国の時間帯で読む。国内は日本時間）
export function nearestSched(cands: StatusSched[], hm: string, key: "std" | "sta"): StatusSched | undefined {
  let best: StatusSched | undefined, bd = 20 * MIN + 1;
  for (const x of cands) { const t = x[key]; if (t == null) continue; const d = Math.abs(atNear(t, hm, tzOf(key === "std" ? x.dep : x.arr)) - t); if (d < bd) { bd = d; best = x; } }
  return best;
}
export function atNear(base: number, hm: string, tz = "Asia/Tokyo"): number {
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(base));   // その空港の日付（YYYY-MM-DD）
  const t = localTime(day, hm.slice(0, 5), tz).getTime();
  return [t - 864e5, t, t + 864e5].sort((a, b) => Math.abs(a - base) - Math.abs(b - base))[0];
}

// 「実際の時刻」の欄に、まだ来ていない時刻が入っていたら（JAL は出発の前から見込みの時刻をこの欄に入れることがある。11/18 JL661）、
// 実際の時刻にせず見込みの時刻として扱う。取り込んだ時刻 now より、この幅を超えて先なら見込み（時計のずれの分だけ許す）
export const FUTURE_ACTUAL_SLACK = 60_000;
// 実際の時刻（"HH:MM"）が now より先なら、見込みに回す：[実際, 見込み] を返す（見込みの欄に値があればそちらを使う）
export function splitActual(base: number, actual: string | null, est: string | null, tz: string, now: number): [string | null, string | null] {
  if (!actual || atNear(base, actual, tz) <= now + FUTURE_ACTUAL_SLACK) return [actual, est];
  return [null, est ?? actual];
}

// now：取り込んだ時刻（ミリ秒）。テストでは決めた時刻を渡す
// deno-lint-ignore no-explicit-any
export function odptStatus(depItems: any[], arrItems: any[], scheds: StatusSched[], names: (iata: string) => string, now = Date.now()) {
  const byKey = new Map<string, StatusSched[]>();
  for (const s of scheds) { const k = `${norm(s.flight)}|${s.dep}`; byKey.set(k, [...(byKey.get(k) ?? []), s]); }
  const alerts = new Map<string, StatusAlert>(), updates = new Map<number, StatusUpdate>();
  const route = (s: StatusSched) => `${s.flight}（${names(s.dep)}→${names(s.arr)}）`;
  let note: string | null = null;   // いま見ている便の、航空会社のお知らせの文（理由）
  const add = (s: StatusSched, kind: StatusAlert["kind"], message: string, iata = [s.dep, s.arr], late?: number) =>
    alerts.set(`${s.id}|${kind}`, { schedule_id: s.id, kind, flight: s.flight, dep: s.dep, arr: s.arr, iata, ...(late != null ? { late } : {}),
      message: (note ? message.replace(/（航空会社の運航情報）$|・航空会社の運航情報）$/, (m) => m.slice(0, -1) + `。${note}）`) : message).slice(0, 300) });
  const upd = (s: StatusSched, u: Omit<StatusUpdate, "id">) => updates.set(s.id, { ...(updates.get(s.id) ?? { id: s.id }), ...u });
  const iso = (base: number, hm: string | null, tz: string) => hm ? new Date(atNear(base, hm, tz)).toISOString() : null;

  // 出発
  for (const it of Array.isArray(depItems) ? depItems : []) {
    const fn = flightNo(it?.["odpt:flightNumber"]), dep = ap(it?.["odpt:departureAirport"]), std = hhmm(it?.["odpt:scheduledDepartureTime"]);
    if (!fn || !std || !/^[A-Z]{3}$/.test(dep)) continue;
    const s = nearestSched(byKey.get(`${fn.no}|${dep}`) ?? [], std, "std");
    if (!s) continue;
    note = infoText(it["odpt:flightInformationText"], it["odpt:flightInformationSummary"]);
    const status = st(it["odpt:flightStatus"]), tzD = tzOf(s.dep);
    const [actual, est] = splitActual(s.std, hhmm(it["odpt:actualDepartureTime"]), hhmm(it["odpt:estimatedDepartureTime"]), tzD, now);
    upd(s, { dep_status: status, atd: iso(s.std, actual, tzD), etd: iso(s.std, est, tzD), dep_gate: gateOf(it["odpt:departureGate"]), dep_note: note });
    const sl = (status ?? "").toLowerCase();
    if (/cancel/.test(sl)) { add(s, "cancel", `${route(s)}は、欠航です（航空会社の運航情報）`); continue; }
    if (/return/.test(sl)) add(s, "return", `${route(s)}は、${names(s.dep)}へ引き返しました（航空会社の運航情報）`);
    // 条件付き運航（「雪のため引き返すことがあります」など。まだ引き返していない・ダイバートしていない便だけ）
    const cond = /return|divert/.test(sl) ? null : condOf(fullText(it["odpt:flightInformationText"]) || fullText(it["odpt:flightInformationSummary"]));
    if (cond) add(s, "conditional", condMessage(route(s), cond, names(s.dep)));
    const t = actual ?? est;
    if (!t) continue;
    const late = Math.round((atNear(s.std, t, tzD) - atNear(s.std, std, tzD)) / MIN);   // 運航情報の定刻から
    if (late >= STATUS_DELAY_MIN) add(s, "delay_dep", `${route(s)}は、出発が約${late}分遅れ${actual ? "ました" : "る見込みです"}（定刻 ${hmText(std)} → ${actual ? "出発" : "変更後"} ${hmText(t)}・航空会社の運航情報）`, undefined, late);
  }
  // 到着（相手の空港は「出発空港」の項目）
  for (const it of Array.isArray(arrItems) ? arrItems : []) {
    const fn = flightNo(it?.["odpt:flightNumber"]), dep = ap(it?.["odpt:departureAirport"] ?? it?.["odpt:originAirport"]);
    const sta = hhmm(it?.["odpt:scheduledArrivalTime"]);
    if (!fn || !sta || !/^[A-Z]{3}$/.test(dep)) continue;
    const s = nearestSched(byKey.get(`${fn.no}|${dep}`) ?? [], sta, "sta");
    if (!s || s.sta == null) continue;
    note = infoText(it["odpt:flightInformationText"], it["odpt:flightInformationSummary"]);
    const status = st(it["odpt:flightStatus"]), tzA = tzOf(s.arr);
    const [actual, est] = splitActual(s.sta, hhmm(it["odpt:actualArrivalTime"]), hhmm(it["odpt:estimatedArrivalTime"]), tzA, now);
    upd(s, { arr_status: status, ata: iso(s.sta, actual, tzA), eta: iso(s.sta, est, tzA), arr_gate: gateOf(it["odpt:arrivalGate"]), arr_note: note });
    const sl = (status ?? "").toLowerCase();
    if (/cancel/.test(sl)) { add(s, "cancel", `${route(s)}は、欠航です（航空会社の運航情報）`); continue; }
    // 条件付き運航：出発の情報で見つからなかった便だけ（同じ便の文は出発・到着でほぼ同じ）
    const cond = /return|divert|arrived|landed/.test(sl) || alerts.has(`${s.id}|conditional`) ? null
      : condOf(fullText(it["odpt:flightInformationText"]) || fullText(it["odpt:flightInformationSummary"]));
    if (cond) add(s, "conditional", condMessage(route(s), cond, names(s.dep)));
    if (/divert/.test(sl)) add(s, "divert", `${route(s)}は、${names(s.arr)}以外の空港へ向かいました（ダイバート・航空会社の運航情報）`, [s.arr, s.dep]);
    if (/return/.test(sl)) add(s, "return", `${route(s)}は、${names(s.dep)}へ引き返しました（航空会社の運航情報）`);
    const t = actual ?? est;
    if (!t) continue;
    const late = Math.round((atNear(s.sta, t, tzA) - atNear(s.sta, sta, tzA)) / MIN);
    if (late >= STATUS_DELAY_MIN) add(s, "delay_arr", `${route(s)}は、到着が約${late}分遅れ${actual ? "ました" : "る見込みです"}（定刻 ${hmText(sta)} → ${actual ? "到着" : "変更後"} ${hmText(t)}・航空会社の運航情報）`, [s.arr, s.dep], late);
  }
  return { alerts: [...alerts.values()], updates: [...updates.values()] };
}

// deno-lint-ignore no-explicit-any
export function statusAlerts(items: any[], scheds: StatusSched[], names: (iata: string) => string, now = Date.now()): StatusAlert[] {
  return odptStatus(items, [], scheds, names, now).alerts;
}

// ---- 特別塗装機で飛ぶ予定の便 ----
// 航空会社のお知らせの文に「JAL Jubilee Expressで運航いたします。」のように書かれた便を、飛ぶ前に見つける。
// 特別塗装機の一覧（liveries.ts）の名前が文に入っていればその名前、入っていなくても「〇〇ジェット」「〇〇塗装」などで運航すると書いてあれば、その〇〇を使う
export type LiveryPlan = { schedule_id: number; flight: string; dep: string; arr: string; std: string; livery: string; note: string };
const PLAN_WORD = /(ジェット|塗装|Express|ジンベエ|HONU|ポケモン|ピカチュウ|イーブイ|ロコン|ナッシー|Jubilee|JET)/i;
export function liveryOf(text: string, names: string[]): string | null {
  const t = text.replace(/\s+/g, " ");
  // 一覧の名前（長いものから。「ポケモンジェット 緑」より先に「ポケモンジェット」に当たらないように）
  for (const n of [...names].sort((a, b) => b.length - a.length)) if (n.length >= 4 && t.includes(n)) return n;
  const m = t.match(/[「『]?([^「」『』。、]{2,40}?)[」』]?\s*(?:で|にて)運航(?:いた)?(?:します|致します|いたします|予定)/);
  return m && PLAN_WORD.test(m[1]) ? m[1].trim() : null;
}
// deno-lint-ignore no-explicit-any
export function liveryPlans(depItems: any[], scheds: StatusSched[], names: string[]): LiveryPlan[] {
  const byKey = new Map<string, StatusSched[]>();
  for (const s of scheds) { const k = `${norm(s.flight)}|${s.dep}`; byKey.set(k, [...(byKey.get(k) ?? []), s]); }
  const out = new Map<number, LiveryPlan>();
  for (const it of Array.isArray(depItems) ? depItems : []) {
    const text = infoText(it?.["odpt:flightInformationText"]) ?? "";
    if (!text) continue;
    const livery = liveryOf(text, names);
    if (!livery) continue;
    const fn = flightNo(it?.["odpt:flightNumber"]), dep = ap(it?.["odpt:departureAirport"]), std = hhmm(it?.["odpt:scheduledDepartureTime"]);
    if (!fn || !std) continue;
    const s = nearestSched(byKey.get(`${fn.no}|${dep}`) ?? [], std, "std");
    if (!s) continue;
    if (/cancel/i.test(last(it["odpt:flightStatus"]))) continue;
    out.set(s.id, { schedule_id: s.id, flight: s.flight, dep: s.dep, arr: s.arr, std: new Date(s.std).toISOString(), livery: livery.slice(0, 60), note: text.slice(0, 120) });
  }
  return [...out.values()];
}
