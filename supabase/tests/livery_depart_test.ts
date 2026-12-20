// 海外の塗装機を「出発したとき」に知らせる（12/4 本人「すべてOK」。_shared/livery_depart.ts）
import { assert, assertEquals } from "jsr:@std/assert@1";
import { aboutTime, blockMin, decide, departedRecently, departKey, departMessage, nextAt, originOf, pickFound, planWatch, watchPrefixes } from "../functions/_shared/livery_depart.ts";

const JP = new Map([["HND", { lat: 35.5533, lon: 139.7811 }], ["NRT", { lat: 35.7720, lon: 140.3929 }]]);
const LIV = new Map([
  ["G-YMMU", { reg: "G-YMMU", name: "ワンワールド塗装（777-200ER）", airline: "ブリティッシュ・エアウェイズ", kind: "alliance" }],
  ["B-16722", { reg: "B-16722", name: "ハローキティジェット", airline: "エバー航空", kind: "special" }],
  ["JA861J", { reg: "JA861J", name: "ワンワールド塗装", airline: "JAL", kind: "alliance" }],
]);

Deno.test("出発地の手の一覧：会社の頭3字で引く・便ごとの行が先・一覧にない会社は見張らない", () => {
  assertEquals(originOf("BAW5")?.iata, "LHR");
  assertEquals(originOf("BAW005")?.iata, "LHR");   // 0 の付いた形もそろえる
  assertEquals(originOf("UAL837"), null);         // 出発地が便ごとに違う会社は入れていない
  assert(watchPrefixes().includes("BAW") && !watchPrefixes().includes("UAL"));
});

Deno.test("ふだんの出発：着く時刻 −（距離÷850km/h×1.1＋25分）・曜日の行が先・最後に探す時刻を過ぎた便は作らない", () => {
  // ロンドン→羽田 約9,580km → 約769分
  const b = blockMin(9580); assert(b > 740 && b < 800, String(b));
  const now = Date.parse("2026-12-03T19:30:00Z");   // 日本時間 12/4（金）4時半
  const rows = [
    { callsign: "BAW5", iata: "HND", dow: -1, mins: 18 * 60 },   // 曜日を問わない：18時
    { callsign: "BAW5", iata: "HND", dow: 5, mins: 17 * 60 + 30 }, // 金曜：17時半（こちらが先）
    { callsign: "UAL837", iata: "HND", dow: -1, mins: 15 * 60 },  // 一覧にない会社
    { callsign: "EVA198", iata: "XXX", dow: -1, mins: 12 * 60 },  // 位置の分からない空港
    { callsign: "EVA190", iata: "NRT", dow: -1, mins: 6 * 60 }, // 6時着＝出発は約2時45分。最後に探す3時45分ごろを過ぎている（今日の分は作らない）
  ];
  const p = planWatch(rows, JP, now);
  const today = p.filter((x) => x.day === "2026-12-04"), tomorrow = p.filter((x) => x.day === "2026-12-05");
  assertEquals(today.map((x) => x.callsign), ["BAW5"]);
  assertEquals(today[0].usual_arr, "2026-12-04T08:30:00.000Z");   // 金曜の行（17時半）
  assertEquals(today[0].origin, "LHR");
  assertEquals(Date.parse(today[0].next_at) - Date.parse(today[0].dep_est), 15 * 60_000);
  assert(Date.parse(today[0].usual_arr) - Date.parse(today[0].dep_est) > 12 * 3600_000);
  // 次の日（土曜）は曜日を問わない行（18時）・EVA190 も入る
  assertEquals(tomorrow.map((x) => x.callsign).sort(), ["BAW5", "EVA190"]);
  assertEquals(tomorrow.find((x) => x.callsign === "BAW5")!.usual_arr, "2026-12-05T09:00:00.000Z");
});

Deno.test("次に探す時刻：15・30・60分後、3回で終わり", () => {
  const dep = Date.parse("2026-12-03T20:00:00Z");
  assertEquals(nextAt(dep, 0), "2026-12-03T20:15:00.000Z");
  assertEquals(nextAt(dep, 2), "2026-12-03T21:00:00.000Z");
  assertEquals(nextAt(dep, 3), null);
});

Deno.test("adsb.lol の答えから機体を1つ：呼び出し符号が合い、位置のあるものだけ", () => {
  const j = { ac: [{ flight: "BAW7    ", lat: 1, lon: 2, r: "G-AAAA" }, { flight: "BAW5    ", lat: 52, lon: 10, r: "G-YMMU", alt_baro: 35000, gs: 480 }] };
  const f = pickFound(j, "BAW5");
  assertEquals(f?.reg, "G-YMMU"); assertEquals(f?.kt, 480); assertEquals(f?.ground, false);
  assertEquals(pickFound({ ac: [{ flight: "BAW5", r: "G-YMMU" }] }, "BAW5"), null);   // 位置なし
  assertEquals(pickFound({}, "BAW5"), null);
});

Deno.test("知らせるか：海外の塗装機・飛んでいる・日本まで1,500km より遠いときだけ。出発地の名前は位置が飛べる範囲のときだけ", () => {
  const row = { origin: "LHR", dest: "HND", dep_est: "2026-12-03T20:00:00Z" };
  const now = Date.parse("2026-12-03T20:30:00Z");
  const hnd = JP.get("HND")!;
  // ヒースローを出て30分（ロンドンの東 約400km）
  const air = { reg: "G-YMMU", lat: 52.0, lon: 5.0, alt_ft: 33000, ground: false, kt: 470 };
  const d = decide(air, row, LIV, hnd, now);
  assertEquals(d.act, "notify");
  if (d.act === "notify") { assertEquals(d.originNamed, true); assert(d.km > 8000); }
  // 手の一覧と違う所から出た便（例：位置がシンガポール）→ 知らせるが出発地の名前は入れない
  const elsewhere = decide({ ...air, lat: 1.36, lon: 103.99 }, row, LIV, hnd, now);
  assertEquals(elsewhere.act === "notify" && elsewhere.originNamed, false);
  // 普通の機体・国内の会社のアライアンス塗装 → 終わり（知らせない）
  assertEquals(decide({ ...air, reg: "G-ZZZZ" }, row, LIV, hnd, now), { act: "done", why: "normal" });
  assertEquals(decide({ ...air, reg: "JA861J" }, row, LIV, hnd, now), { act: "done", why: "normal" });
  // 地上：最後の回までは待つ・最後の回は終わり
  assertEquals(decide({ ...air, ground: true, alt_ft: null }, row, LIV, hnd, now), { act: "wait" });
  assertEquals(decide({ ...air, ground: true, alt_ft: null }, row, LIV, hnd, now, true), { act: "done", why: "ground" });
  // もう日本に近い（1,500km 以内）→ 今の「日本のまわりで見えたとき」の知らせに任せる
  assertEquals(decide({ ...air, lat: 34, lon: 132 }, row, LIV, hnd, now), { act: "done", why: "near" });
  // 見つからない → 次の回
  assertEquals(decide(null, row, LIV, hnd, now), { act: "wait" });
});

Deno.test("知らせの文（12/4 本人 OK の見本どおり）", () => {
  const eta = Date.parse("2026-12-04T02:05:00Z");   // 日本時間 11時05分 → 11時ごろ
  const m = departMessage({ callsign: "BAW5", livery: LIV.get("G-YMMU")!, originName: "ロンドン・ヒースロー", dest: "HND", destName: "羽田", etaMs: eta });
  assertEquals(m.title, "★ワンワールド塗装（777-200ER）");
  assertEquals(m.body, "ブリティッシュ・エアウェイズ BA5 はワンワールド塗装（G-YMMU）でロンドン・ヒースローを出発しました。羽田に着くのは11時ごろの見込みです（推定）。");
  assertEquals(m.url, "./#ops-HND");
  assertEquals(m.tag, "sp-BA5");
  const n = departMessage({ callsign: "BAW5", livery: LIV.get("G-YMMU")!, originName: null, dest: "HND", destName: "羽田", etaMs: eta });
  assert(n.body.includes("（G-YMMU）で出発しました。羽田に"));
  const e = departMessage({ callsign: "EVA198", livery: LIV.get("B-16722")!, originName: "台北・桃園", dest: "NRT", destName: "成田", etaMs: Date.parse("2026-12-04T04:20:00Z") });
  assertEquals(e.body, "エバー航空 BR198 はハローキティジェット（B-16722）で台北・桃園を出発しました。成田に着くのは13時半ごろの見込みです（推定）。");
  assertEquals(aboutTime(Date.parse("2026-12-04T14:50:00Z")), "0時ごろ");   // 23時50分 → 次の日の0時
});

Deno.test("二重にしない：D:呼び出し符号が20時間以内なら、日本のまわりの知らせは送らない", () => {
  const now = Date.parse("2026-12-04T10:00:00Z");
  assertEquals(departKey("BAW005"), "D:BAW5");
  const marks = [{ reg: "G-YMMU", iata: "D:BAW5", notified_at: "2026-12-03T20:30:00Z" }];   // 13時間半前
  assertEquals(departedRecently(marks, "BAW5", now), true);
  assertEquals(departedRecently(marks, "BAW7", now), false);
  assertEquals(departedRecently([{ ...marks[0], notified_at: "2026-12-03T13:00:00Z" }], "BAW5", now), false);   // 21時間前
});

Deno.test("12/20 カタール・エミレーツ・ルフトハンザも出発を見張る：ドーハ・ドバイ・フランクフルト", () => {
  for (const p of ["QTR", "UAE", "DLH"]) assert(watchPrefixes().includes(p), p);
  assertEquals(originOf("QTR812")?.iata, "DOH");
  assertEquals(originOf("UAE312")?.iata, "DXB");
  assertEquals(originOf("DLH716")?.iata, "FRA");
  assertEquals(originOf("DLH714")?.iata, "MUC");
});
