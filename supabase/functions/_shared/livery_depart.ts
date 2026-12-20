// 海外の塗装機を「出発したとき」に知らせる中身（12/4 本人「すべてOK」：文は見本どおり・出発地は案B＝手の一覧）。
// 取得・送信とは分けて、テストしやすくしている（livery-depart が使う）。
//   1. 見張る便：一覧の会社（下の ORIGINS）の、日本の空港に着く便（foreign_usual の dep_here=0）。
//   2. ふだんの出発 ≒ いつもの着陸 −（大圏の距離 ÷ 時速850km × 1.1 ＋ 25分）。出発地は手の一覧から（記録にないため）。
//   3. ふだんの出発の 15・30・60分後に adsb.lol の /v2/callsign で探す。見つかったら残りは引かない。1日200回で止める（表の関数で数える）。
//   4. 見つかった機体が一覧の海外の塗装機で、飛んでいて、行き先まで1,500km より遠ければ1回知らせる
//      （1,500km 以内なら、今の「日本のまわりで見えたとき」の知らせに任せる）。
// 出発地の名前は、見つかった位置が出発地から飛べる範囲にあるときだけ文に入れる（手の一覧が実際と違う便で、まちがった出発地を書かないため）。
import { kmBetween } from "./foreign_now.ts";
import { worldAirport } from "./world_airports.ts";
import { liveryTag } from "./livery_note.ts";
import { isForeignReg, wantsLiveryPush } from "./livery_extra.ts";
import { flightOfCallsign, normCallsign } from "./flight_watch.ts";

// 出発地の手の一覧（案B）。キーは呼び出し符号の頭3字（会社のふだんの出発地）か、呼び出し符号そのもの（便ごとの直し。こちらが先）。
//   name：知らせの文に出す名前。会社の拠点の空港で、日本への便がほとんどそこから出るものだけを入れる。
//   便ごとに出発地が違う会社（ユナイテッドなど）は、便ごとの行が入るまで見張らない。
//   直すときは PR で（本人や PM が足してよい）。出典は各社の公開の時刻表（事実の記録として）
export type Origin = { iata: string; name: string };
export const ORIGINS: Record<string, Origin> = {
  BAW: { iata: "LHR", name: "ロンドン・ヒースロー" },     // ブリティッシュ・エアウェイズ（BA5・BA7）
  EVA: { iata: "TPE", name: "台北・桃園" },               // エバー航空
  THA: { iata: "BKK", name: "バンコク・スワンナプーム" }, // タイ国際航空
  AIC: { iata: "DEL", name: "デリー" },                   // エア・インディア
  ACA: { iata: "YVR", name: "バンクーバー" },             // エア・カナダ
  HVN: { iata: "HAN", name: "ハノイ" },                   // ベトナム航空
  AAL: { iata: "DFW", name: "ダラス・フォートワース" },   // アメリカン航空
  // 12/20 本人「ドーハ、ドバイ、フランクフルトは足して」
  QTR: { iata: "DOH", name: "ドーハ" },                   // カタール航空（日本への便はすべてドーハ発）
  UAE: { iata: "DXB", name: "ドバイ" },                   // エミレーツ航空（日本への便はすべてドバイ発）
  DLH: { iata: "FRA", name: "フランクフルト" },           // ルフトハンザ（LH716 など）
  DLH714: { iata: "MUC", name: "ミュンヘン" },            // ルフトハンザ LH714 はミュンヘン発（便ごとの直し）
};

// 会社の名前（知らせの文の頭。一覧の airline と同じ書き方）
const AIRLINE_JA: Record<string, string> = {
  BAW: "ブリティッシュ・エアウェイズ", EVA: "エバー航空", THA: "タイ国際航空", AIC: "エア・インディア", ACA: "エア・カナダ",
  HVN: "ベトナム航空", AAL: "アメリカン航空", UAL: "ユナイテッド航空", QTR: "カタール航空", UAE: "エミレーツ航空", DLH: "ルフトハンザ",
};

export const OFFSETS_MIN = [15, 30, 60];   // ふだんの出発の何分後に探すか（引いた回数 0・1・2 のとき）
export const DAILY_CAP = 200;              // 1日に adsb.lol を引く上限（日本時間の日ごと）
export const NEAR_KM = 1500;               // 行き先までこれより近ければ、今の「日本のまわりで見えたとき」の知らせに任せる

export function originOf(callsign: string): Origin | null {
  const cs = normCallsign(callsign);
  return ORIGINS[cs] ?? ORIGINS[cs.slice(0, 3)] ?? null;
}
// 見張る会社（頭3字）。foreign_usual から候補を取るときに使う
export const watchPrefixes = () => [...new Set(Object.keys(ORIGINS).map((k) => k.slice(0, 3)))];

// 飛ぶ時間の見込み（分）：大圏の距離 ÷ 時速850km × 1.1 ＋ 25分（地上の走行と上り下り）
export function blockMin(km: number): number {
  return Math.round(km / 850 * 60 * 1.1 + 25);
}

export type UsualRow = { callsign: string; iata: string; dow: number; mins: number };
export type Plan = { day: string; callsign: string; dest: string; origin: string; usual_arr: string; dep_est: string; next_at: string };

const D = 86400_000, J = 9 * 3600_000;
const jstDay = (ms: number) => new Date(ms + J).toISOString().slice(0, 10);
// 日本時間の日と分 → その時刻（ms）
const atJst = (day: string, mins: number) => Date.parse(day + "T00:00:00Z") - J + mins * 60_000;

// その日（日本時間の着く日）とその次の日に着く便の見張りの行を作る。
//   曜日ごとの行（dow 0〜6）があればそれ、なければ曜日を問わない行（-1）を使う。出発地が一覧にない便・位置の分からない空港は作らない。
//   すでに最後に探す時刻（出発＋60分）を過ぎた便は作らない
export function planWatch(rows: UsualRow[], dest: Map<string, { lat: number; lon: number }>, now = Date.now()): Plan[] {
  const out = new Map<string, Plan>();
  for (const k of [0, 1]) {
    const day = jstDay(now + k * D), dow = new Date(Date.parse(day + "T00:00:00Z")).getUTCDay();
    const byCs = new Map<string, UsualRow>();
    for (const r of rows) {
      if (r.dow !== dow && r.dow !== -1) continue;
      const cs = normCallsign(r.callsign), prev = byCs.get(cs);
      if (!prev || (prev.dow === -1 && r.dow === dow)) byCs.set(cs, { ...r, callsign: cs });
    }
    for (const r of byCs.values()) {
      const o = originOf(r.callsign), from = o ? worldAirport(o.iata) : null, to = dest.get(r.iata);
      if (!o || !from || !to) continue;
      const arr = atJst(day, r.mins), dep = arr - blockMin(kmBetween(from, to)) * 60_000;
      const last = dep + OFFSETS_MIN[OFFSETS_MIN.length - 1] * 60_000;
      if (last < now) continue;
      const key = `${day}|${r.callsign}`;
      if (out.has(key)) continue;
      out.set(key, { day, callsign: r.callsign, dest: r.iata, origin: o.iata, usual_arr: new Date(arr).toISOString(),
        dep_est: new Date(dep).toISOString(), next_at: new Date(dep + OFFSETS_MIN[0] * 60_000).toISOString() });
    }
  }
  return [...out.values()];
}

// 次に探す時刻（引いた回数のあと）。もう探さないときは null
export function nextAt(depEstMs: number, tries: number): string | null {
  return tries < OFFSETS_MIN.length ? new Date(depEstMs + OFFSETS_MIN[tries] * 60_000).toISOString() : null;
}

export type Found = { reg: string | null; lat: number; lon: number; alt_ft: number | null; ground: boolean; kt: number | null };
export type Liv = { reg: string; name: string; airline: string; kind?: string | null };

// adsb.lol の /v2/callsign の答えから、その呼び出し符号の機体を1機（位置のあるもの）
// deno-lint-ignore no-explicit-any
export function pickFound(j: any, callsign: string): Found | null {
  const cs = normCallsign(callsign);
  for (const a of (j?.ac ?? []) as Record<string, unknown>[]) {
    if (typeof a?.lat !== "number" || typeof a?.lon !== "number" || typeof a?.flight !== "string") continue;
    if (normCallsign(a.flight) !== cs) continue;
    return { reg: typeof a.r === "string" && /^[A-Z0-9-]{2,10}$/.test(a.r) ? a.r : null, lat: a.lat, lon: a.lon,
      alt_ft: typeof a.alt_baro === "number" ? Math.round(a.alt_baro) : null, ground: a.alt_baro === "ground",
      kt: typeof a.gs === "number" ? Math.round(a.gs) : null };
  }
  return null;
}

export type Decision =
  | { act: "wait" }                                   // まだ見つからない（次の回にもう一度）
  | { act: "done"; why: "normal" | "near" | "ground" } // 見つかったが知らせない（普通の機体・もう日本に近い・まだ地上）
  | { act: "notify"; livery: Liv; originNamed: boolean; km: number };

// 見つかった機体で知らせるかを決める。
//   地上にいる機体は、最後の回（60分後）までは待つ（出発が遅れている）。最後の回でも地上なら知らせない
export function decide(f: Found | null, row: { origin: string; dest: string; dep_est: string }, livs: Map<string, Liv>,
  dest: { lat: number; lon: number }, now = Date.now(), lastTry = false): Decision {
  if (!f) return { act: "wait" };
  const l = f.reg ? livs.get(f.reg) : undefined;
  if (!l || !isForeignReg(l.reg) || !wantsLiveryPush(l)) return { act: "done", why: "normal" };
  if (f.ground || (typeof f.alt_ft === "number" && f.alt_ft < 1000)) return lastTry ? { act: "done", why: "ground" } : { act: "wait" };
  const km = kmBetween(f, dest);
  if (km <= NEAR_KM) return { act: "done", why: "near" };
  // 出発地の名前を入れるか：出発地からの距離が、ふだんの出発から今までに飛べる距離（時速950km）＋300km 以内
  const from = worldAirport(row.origin);
  const mins = Math.max(0, (now - Date.parse(row.dep_est)) / 60_000);
  const originNamed = !!from && kmBetween(f, from) <= mins / 60 * 950 + 300;
  return { act: "notify", livery: l, originNamed, km };
}

// 「11時ごろ」「13時半ごろ」の形（日本時間・30分刻みに丸める）
export function aboutTime(ms: number): string {
  const t = new Date(Math.round((ms + J) / 1800_000) * 1800_000);
  const h = t.getUTCHours(), half = t.getUTCMinutes() === 30;
  return `${h}時${half ? "半" : ""}ごろ`;
}

// 知らせの中身（12/4 本人 OK の見本どおり）
//   「ブリティッシュ・エアウェイズ BA5 はワンワールド塗装（G-YMMU）でロンドン・ヒースローを出発しました。羽田に着くのは11時ごろの見込みです（推定）。」
//   出発地が分からないときは「…（G-YMMU）で出発しました。…」
export function departMessage(o: { callsign: string; livery: Liv; originName: string | null; dest: string; destName: string; etaMs: number }) {
  const pre = normCallsign(o.callsign).slice(0, 3);
  const airline = AIRLINE_JA[pre] ?? o.livery.airline;
  const flight = flightOfCallsign(o.callsign) ?? normCallsign(o.callsign);
  const from = o.originName ? `${o.originName}を` : "";
  // 本文では名前の終わりの（機種）を外す（見本：「ワンワールド塗装（G-YMMU）」。題には機種を残す）
  const short = o.livery.name.replace(/（[^（）]*）$/, "") || o.livery.name;
  return {
    title: `★${o.livery.name}`,
    body: `${airline} ${flight} は${short}（${o.livery.reg}）で${from}出発しました。${o.destName}に着くのは${aboutTime(o.etaMs)}の見込みです（推定）。`,
    tag: liveryTag({ callsign: o.callsign, reg: o.livery.reg }),
    renotify: true,
    url: `./#ops-${o.dest}`,
  };
}

// 二重にしない：出発で送った便は livery_notified に「D:呼び出し符号」を残す。
//   日本のまわりで見えたときの知らせ（notifyInbound）は、これが20時間以内にあれば送らない（13時間以上飛ぶ便で2回目を出さない）
export const DEPART_MARK_HOURS = 20;
export const departKey = (callsign: string) => `D:${normCallsign(callsign)}`;
export function departedRecently(marks: { reg: string; iata: string; notified_at: string }[], callsign: string, now = Date.now()): boolean {
  const k = departKey(callsign), since = now - DEPART_MARK_HOURS * 3600_000;
  return marks.some((m) => m.iata === k && Date.parse(m.notified_at) > since);
}
