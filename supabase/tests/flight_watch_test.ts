// ダイヤと機体の位置の照らし合わせ：離陸・着陸・遅れ・ダイバート・引き返し
import { assertEquals } from "jsr:@std/assert@1";
import { type Airport, blankWatch, callsignsFor, cruiseOf, hardToSee, landingFrom, predictEta, normCallsign, onRoute, type Sched, type Seen, step, type Watch } from "../functions/_shared/flight_watch.ts";

const APS = new Map<string, Airport>([
  ["HND", { iata: "HND", lat: 35.5497, lon: 139.787, name: "羽田" }],
  ["CTS", { iata: "CTS", lat: 42.7748, lon: 141.6904, name: "新千歳" }],
  ["HKD", { iata: "HKD", lat: 41.77, lon: 140.822, name: "函館" }],
]);
const T0 = Date.UTC(2026, 9, 26, 1, 0);   // 10:00 JST
const MIN = 60_000;
const S: Sched = { id: 1, flight: "JL509", dep: "HND", arr: "CTS", std: T0, sta: T0 + 95 * MIN };
const at = (lat: number, lon: number, alt: number, t: number, fpm = 0): Seen => ({ callsign: "JAL509", lat, lon, alt_ft: alt, ground: false, fpm, at: t });
function run(seq: [Seen | null, number][]) {
  let w: Watch = blankWatch(); const all: string[] = [];
  for (const [s, now] of seq) { const r = step(S, w, s, now, APS); w = r.watch; all.push(...r.alerts.map((a) => a.kind)); }
  return { w, all };
}

Deno.test("便名と呼び出し符号を結ぶ（先頭の0は無視、グループ会社の記号も候補に）", () => {
  assertEquals(callsignsFor("JL035"), ["JAL35", "JLJ35", "JTA35", "JAC35", "HAC35"]);
  assertEquals(callsignsFor("BC001"), ["SKY1"]);
  assertEquals(callsignsFor("6J91"), ["SNJ91"]);
  assertEquals(callsignsFor("XX123"), []);
  assertEquals(normCallsign("JAL0509 "), "JAL509");
});

Deno.test("定刻どおり：離陸と着陸を記録し、お知らせは出さない", () => {
  const { w, all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(39.5, 141.0, 37000, T0 + 50 * MIN), T0 + 50 * MIN],
    [at(42.72, 141.68, 1200, T0 + 88 * MIN, -700), T0 + 88 * MIN],
    [null, T0 + 95 * MIN],
  ]);
  assertEquals(w.phase, "landed"); assertEquals(w.landed_iata, "CTS"); assertEquals(w.takeoff_est, false);
  assertEquals(all, []);
});

Deno.test("出発が1時間以上遅れ・到着も1時間以上遅れ", () => {
  const { all } = run([
    [null, T0 - 10 * MIN],
    [null, T0 + 60 * MIN],
    [at(35.56, 139.80, 2000, T0 + 80 * MIN, 2500), T0 + 80 * MIN],
    [at(42.72, 141.68, 1200, T0 + 160 * MIN, -700), T0 + 160 * MIN],
    [null, T0 + 170 * MIN],
  ]);
  assertEquals(all, ["delay_dep", "delay_arr"]);
});

Deno.test("15分の遅れから出す（離陸が定刻の30分後＝地上走行15分を引いて15分の遅れ）・14分は出さない", () => {
  const go = (min: number) => run([[null, T0 - 10 * MIN], [at(35.56, 139.80, 2000, T0 + min * MIN, 2500), T0 + min * MIN]]).all;
  assertEquals(go(30), ["delay_dep"]);
  assertEquals(go(29), []);
});

Deno.test("「まだ飛行中」は15分から出し、遅れが30分ふえるごとに出し直す（同じ便の通知は上書き）", () => {
  let w: Watch = blankWatch(); const lates: number[] = [];
  const seq: [Seen | null, number][] = [[at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN]];
  for (let m = 105; m <= 160; m += 5) seq.push([at(41.0, 141.3, 20000, T0 + m * MIN), T0 + m * MIN]);
  for (const [s, now] of seq) { const r = step(S, w, s, now, APS); w = r.watch; lates.push(...r.alerts.filter((a) => a.kind === "delay_arr").map((a) => a.late!)); }
  assertEquals(lates, [15, 45]);   // 定刻 T0+95分 → 110分で15分、140分で45分（30分ふえた）。そのあいだは出さない
});

Deno.test("定刻から1時間15分たっても離陸を確認できない：いまは知らせない（共同運航便で誤るため）", () => {
  const { all } = run([[null, T0 - 10 * MIN], [null, T0 + 70 * MIN], [null, T0 + 76 * MIN], [null, T0 + 90 * MIN]]);
  assertEquals(all, []);
});

Deno.test("ダイバート：函館へ降りていき、そのまま着陸", () => {
  const { w, all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(41.80, 140.85, 3500, T0 + 85 * MIN, -800), T0 + 85 * MIN],
    [at(41.775, 140.83, 900, T0 + 90 * MIN, -700), T0 + 90 * MIN],
    [null, T0 + 96 * MIN],
  ]);
  assertEquals(all, ["divert", "divert_landed"]);
  assertEquals(w.landed_iata, "HKD");
});

Deno.test("引き返し：離陸から20分より後に、羽田へ降りてくる", () => {
  const { all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(35.58, 139.84, 3000, T0 + 25 * MIN, -500), T0 + 25 * MIN],   // 離陸直後の旋回は数えない
    [at(35.60, 139.85, 3000, T0 + 60 * MIN, -900), T0 + 60 * MIN],
  ]);
  assertEquals(all, ["return"]);
});

Deno.test("定刻を過ぎてから見張り始めた便（ダイヤを後から入れた）は、「離陸を確認できず」を出さない", () => {
  const { all } = run([[null, T0 + 80 * MIN], [null, T0 + 90 * MIN], [null, T0 + 120 * MIN]]);
  assertEquals(all, []);
});

Deno.test("プロペラ機・エンブラエル機は「離陸を確認できず」を出さない（ジェット機は出す）", () => {
  for (const t of ["Q4A", "Q84", "AT7", "ATR", "DH4", "E70", "E90", "E75"]) assertEquals(hardToSee(t), true, t);
  for (const t of ["738", "73H", "763", "32P", "359", "788", null, undefined]) assertEquals(hardToSee(t), false, String(t));
  const prop: Sched = { ...S, aircraft: "Q4A" }; let w: Watch = blankWatch(); const all: string[] = [];
  for (const now of [T0 - 10 * MIN, T0 + 76 * MIN, T0 + 90 * MIN]) { const r = step(prop, w, null, now, APS); w = r.watch; all.push(...r.alerts.map((a) => a.kind)); }
  assertEquals(all, []);
});

Deno.test("到着空港の手前で受信が切れた：降下中に見えなくなって10分たてば着陸とみなし、「まだ飛行中」は出さない", () => {
  const { w, all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(42.55, 141.62, 6000, T0 + 85 * MIN, -900), T0 + 85 * MIN],   // 新千歳の約25km手前・6,000ft で最後
    [null, T0 + 90 * MIN], [null, T0 + 96 * MIN], [null, T0 + 160 * MIN],
  ]);
  assertEquals(w.phase, "landed"); assertEquals(w.landed_iata, "CTS");
  assertEquals(all, []);
});

Deno.test("途中で見えなくなった便には「まだ飛行中」を出さない。今も見えていれば出す", () => {
  const lost = run([[at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN], [at(39.5, 141.0, 37000, T0 + 50 * MIN), T0 + 50 * MIN], [null, T0 + 160 * MIN]]);
  assertEquals(lost.all, []);
  const still = run([[at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN], [at(41.0, 141.3, 20000, T0 + 156 * MIN), T0 + 156 * MIN]]);
  assertEquals(still.all, ["delay_arr"]);
});

Deno.test("近い空港への進入はダイバートとしない（北九州へ降りる途中で山口宇部の近くを通る）", () => {
  const aps = new Map<string, Airport>([...APS, ["KKJ", { iata: "KKJ", lat: 33.8459, lon: 131.0349, name: "北九州" }], ["UBJ", { iata: "UBJ", lat: 33.93, lon: 131.2786, name: "山口宇部" }]]);
  const s: Sched = { id: 2, flight: "7G77", dep: "HND", arr: "KKJ", std: T0, sta: T0 + 110 * MIN };
  let w: Watch = blankWatch(); const all: string[] = [];
  for (const [p, now] of [[at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN], [at(33.92, 131.25, 3000, T0 + 100 * MIN, -800), T0 + 100 * MIN], [at(33.88, 131.10, 1500, T0 + 104 * MIN, -700), T0 + 104 * MIN]] as [Seen, number][]) {
    const r = step(s, w, p, now, aps); w = r.watch; all.push(...r.alerts.map((a) => a.kind));
  }
  assertEquals(all, []);
});

Deno.test("同じ番号の別の会社の便（JL552 と JTA552）：出発・到着を結ぶ帯の外の機体はその便とみなさない", () => {
  const aps = new Map<string, Airport>([...APS, ["AKJ", { iata: "AKJ", lat: 43.6708, lon: 142.4475, name: "旭川" }]]);
  const s: Sched = { id: 3, flight: "JL552", dep: "AKJ", arr: "HND", std: T0, sta: T0 + 100 * MIN };
  assertEquals(onRoute(s, { lat: 26.2, lon: 127.65 }, aps), false);   // 那覇の近く
  assertEquals(onRoute(s, { lat: 39.5, lon: 141.0 }, aps), true);     // 途中の東北
});

Deno.test("機種ごとの巡航速度：777 は速く、Q400・ATR は遅い（ICAO と ODPT の記号のどちらでも）", () => {
  assertEquals(cruiseOf("B77W").cruise > cruiseOf("B738").cruise, true);
  assertEquals(cruiseOf("738").cruise, cruiseOf("B738").cruise);
  assertEquals(cruiseOf("DH8D").cruise < cruiseOf("E190").cruise, true);
  assertEquals(cruiseOf("AT76").cruise < cruiseOf("DH8D").cruise, true);
  assertEquals(cruiseOf(null).cruise, 440);
});

Deno.test("到着予想：同じ位置でも、プロペラ機は遅く、巡航中は今の対地速度（追い風）を使う", () => {
  const itm = { iata: "ITM", lat: 34.7855, lon: 135.4382, name: "伊丹" }, now = Date.parse("2026-10-17T12:00:00Z");
  const p = { lat: 35.2, lon: 137.6, alt_ft: 22000, kt: null, at: now };   // 伊丹の東 約200km
  const jet = predictEta(p, itm, "B738"), prop = predictEta(p, itm, "DH8D");
  assertEquals(prop > jet, true);
  const min = (t: number) => Math.round((t - now) / 60000);
  assertEquals(min(jet) >= 20 && min(jet) <= 35, true);
  const tail = predictEta({ ...p, kt: 560 }, itm, "B738");   // 追い風で対地速度 560kt
  assertEquals(tail < jet, true);
  const odd = predictEta({ ...p, kt: 900 }, itm, "B738");    // おかしな速度は使わない
  assertEquals(odd, jet);
});

Deno.test("着陸して地上を走っているのが見えたら、着陸とみなす（最後に飛んでいた時刻）", () => {
  const ground = (t: number): Seen => ({ ...at(42.78, 141.69, 0, t), ground: true });
  const { w, all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(39.5, 141.0, 37000, T0 + 60 * MIN), T0 + 60 * MIN],
    [at(42.70, 141.68, 1200, T0 + 92 * MIN, -700), T0 + 92 * MIN],
    [ground(T0 + 96 * MIN), T0 + 96 * MIN],
    [ground(T0 + 120 * MIN), T0 + 120 * MIN],
  ]);
  assertEquals([w.phase, w.landed_iata, w.landed_at], ["landed", "CTS", T0 + 92 * MIN]);
  assertEquals(all, []);
});

Deno.test("到着の30分前ごろの到着予想を残す", () => {
  const { w } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(40.6, 141.3, 37000, T0 + 70 * MIN), T0 + 70 * MIN],
  ]);
  assertEquals(w.eta30 != null && Math.abs((w.eta30 ?? 0) - (T0 + 95 * MIN)) < 15 * MIN, true);
});

Deno.test("降りる途中で見えなくなった便：到着予想から15分たったら着いたとみなす（着陸の時刻は入れない）", () => {
  const { w, all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(41.6, 141.5, 16000, T0 + 80 * MIN, -1500), T0 + 80 * MIN],
    [null, T0 + 100 * MIN],
    [null, T0 + 130 * MIN],
  ]);
  assertEquals([w.phase, w.landed_iata, w.landed_at], ["landed", "CTS", null]);
  assertEquals(all, []);
});

Deno.test("空港の近く（120km以内・15,000ft以下）で見えなくなった便は、最後の位置から着陸の時刻を推定する", () => {
  // 新千歳の南 約80km・9,000ft で見えなくなった
  const { w, all } = run([
    [at(35.56, 139.80, 2000, T0 + 18 * MIN, 2500), T0 + 18 * MIN],
    [at(42.05, 141.62, 9000, T0 + 85 * MIN, -1500), T0 + 85 * MIN],
    [null, T0 + 100 * MIN],
    [null, T0 + 130 * MIN],
  ]);
  assertEquals([w.phase, w.landed_iata], ["landed", "CTS"]);
  // 残り約43海里を進入の速度（220kt）で約12分＋着陸の4分 → 最後に見てから15分前後
  const after = ((w.landed_at ?? 0) - (T0 + 85 * MIN)) / MIN;
  assertEquals(after > 12 && after < 19, true);
  assertEquals(all, []);
});

Deno.test("着陸の時刻の推定は、最後に見た時刻より前にならない", () => {
  const ap = APS.get("CTS")!;
  const t = landingFrom({ lat: ap.lat, lon: ap.lon, alt_ft: 0, at: T0 }, ap, "B738");
  assertEquals(t >= T0, true);
});

Deno.test("寄り道：滑走路の使い方ごとの値があれば、いまの使い方の値を使う（分からなければ空港全体）", async () => {
  const { setCalib, setModeCalib, arrExtra } = await import("../functions/_shared/flight_watch.ts");
  setCalib([{ iata: "HND", taxi: 8, extra: 4 }]);
  setModeCalib([{ iata: "HND", mode: "south", extra: 15 }, { iata: "HND", mode: "north", extra: 3 }], [{ iata: "HND", mode: "south" }]);
  assertEquals(arrExtra("HND", 120), 15);
  assertEquals(arrExtra("HND", 30), 7.5);   // 近いほど小さくするのは同じ
  setModeCalib(null, [{ iata: "HND", mode: "north" }]);
  assertEquals(arrExtra("HND", 120), 3);
  setModeCalib(null, [{ iata: "HND", mode: "city" }]);   // まだ学んでいない使い方
  assertEquals(arrExtra("HND", 120), 4);
  setModeCalib(null, []);   // 使い方が分からない
  assertEquals(arrExtra("HND", 120), 4);
  setModeCalib([], []); setCalib([]);
});

// ── 緊急のコード（12/10 本人「通知に出せるようにして」・仙台へ降りた JL562 から） ──
import { emergCode } from "../functions/_shared/flight_watch.ts";
const APS2 = new Map<string, Airport>([...APS, ["SDJ", { iata: "SDJ", lat: 38.1397, lon: 140.917, name: "仙台" }], ["MMB", { iata: "MMB", lat: 43.8806, lon: 144.164, name: "女満別" }]]);
const S2: Sched = { id: 2, flight: "JL562", dep: "MMB", arr: "HND", std: T0, sta: T0 + 120 * MIN };
const sq = (lat: number, lon: number, alt: number, t: number, squawk: string | null, fpm = -1500): Seen => ({ callsign: "JAL562", lat, lon, alt_ft: alt, ground: false, fpm, squawk, at: t });
function run2(seq: [Seen | null, number][]) {
  let w: Watch = blankWatch(); const alerts: { kind: string; message: string }[] = [];
  for (const [s, now] of seq) { const r = step(S2, w, s, now, APS2); w = r.watch; alerts.push(...r.alerts); }
  return { w, alerts };
}

Deno.test("緊急のコード：スコークと ADS-B の emergency の欄から読む（ふつうのスコークは null）", () => {
  assertEquals([emergCode({ squawk: "7700" }), emergCode({ squawk: "7600" }), emergCode({ squawk: "7500" }), emergCode({ squawk: "1200" }), emergCode({})], ["7700", "7600", "7500", null, null]);
  assertEquals([emergCode({ emergency: "general" }), emergCode({ emergency: "nordo" }), emergCode({ emergency: "unlawful" }), emergCode({ emergency: "none" })], ["7700", "7600", "7500", null]);
});

Deno.test("緊急のコード：1回だけは出さず、50秒以上あけて2回見たら1回だけ知らせる", () => {
  const { w, alerts } = run2([
    [sq(43.85, 144.2, 3000, T0 + 15 * MIN, null, 2500), T0 + 15 * MIN],
    [sq(40.5, 141.8, 30000, T0 + 50 * MIN, "7700"), T0 + 50 * MIN],
    [sq(40.3, 141.7, 28000, T0 + 50 * MIN + 30_000, "7700"), T0 + 50 * MIN + 30_000],   // 30秒：まだ
    [sq(40.0, 141.6, 25000, T0 + 51 * MIN, "7700"), T0 + 51 * MIN],                       // 60秒：確かめた
    [sq(39.5, 141.4, 20000, T0 + 53 * MIN, "7700"), T0 + 53 * MIN],
  ]);
  assertEquals(alerts.map((a) => a.kind), ["emergency"]);
  assertEquals(alerts[0].message, "JL562（女満別→羽田）は、緊急事態を示すコード（スコーク7700）を出しています（10:50ごろから・推定）");
  assertEquals(w.emerg, "7700");
});

Deno.test("緊急のコード：読み違いの1回（すぐ消えた）は知らせない・7500 は記録だけでお知らせにしない", () => {
  const a = run2([[sq(40.5, 141.8, 30000, T0 + 50 * MIN, "7700"), T0 + 50 * MIN], [sq(40.0, 141.6, 30000, T0 + 51 * MIN, "2001"), T0 + 51 * MIN], [sq(39.8, 141.5, 30000, T0 + 52 * MIN, "7700"), T0 + 52 * MIN]]);
  assertEquals(a.alerts, []);
  const b = run2([[sq(40.5, 141.8, 30000, T0 + 50 * MIN, "7500"), T0 + 50 * MIN], [sq(40.0, 141.6, 30000, T0 + 51 * MIN, "7500"), T0 + 51 * MIN]]);
  assertEquals([b.alerts, b.w.emerg], [[], "7500"]);
});

Deno.test("緊急のコード：無線の故障（7600）のあと緊急（7700）になったら出し直す", () => {
  const { alerts } = run2([
    [sq(40.5, 141.8, 30000, T0 + 50 * MIN, "7600"), T0 + 50 * MIN], [sq(40.3, 141.7, 30000, T0 + 51 * MIN, "7600"), T0 + 51 * MIN],
    [sq(40.0, 141.6, 25000, T0 + 53 * MIN, "7700"), T0 + 53 * MIN], [sq(39.8, 141.5, 22000, T0 + 54 * MIN, "7700"), T0 + 54 * MIN],
  ]);
  assertEquals(alerts.map((a) => a.message.match(/スコーク(\d+)/)![1]), ["7600", "7700"]);
});

Deno.test("緊急のコードを出した便が、仙台の近くで低く見えなくなった：仙台へ降りたとみなす（ダイバート）", () => {
  const { w, alerts } = run2([
    [sq(40.5, 141.8, 30000, T0 + 50 * MIN, "7700"), T0 + 50 * MIN], [sq(40.0, 141.6, 25000, T0 + 51 * MIN, "7700"), T0 + 51 * MIN],
    [sq(38.3, 141.0, 6000, T0 + 68 * MIN, "7700"), T0 + 68 * MIN],   // 仙台の北 約20km・6,000ft で見えなくなる
    [null, T0 + 75 * MIN], [null, T0 + 79 * MIN],
  ]);
  assertEquals(alerts.map((a) => a.kind), ["emergency", "divert_landed"]);
  assertEquals([w.phase, w.landed_iata], ["landed", "SDJ"]);
});

Deno.test("緊急のコードがない便は、ほかの空港の近くで見えなくなってもダイバートとみなさない（今までどおり）", () => {
  const { w, alerts } = run2([[sq(43.85, 144.2, 3000, T0 + 15 * MIN, null, 2500), T0 + 15 * MIN], [sq(38.3, 141.0, 6000, T0 + 68 * MIN, null), T0 + 68 * MIN], [null, T0 + 80 * MIN]]);
  assertEquals([alerts, w.phase], [[], "air"]);
});
