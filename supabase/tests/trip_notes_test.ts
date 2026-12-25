// 乗る便の人への知らせ（搭乗口の変更・前の便の遅れ・特別塗装機の予定）の決め方
import { assertEquals } from "jsr:@std/assert@1";
import { gateNote, inboundNote, liveryNote, noForms, normNo, tripGkey, type TripRow } from "../functions/_shared/trip_notes.ts";

const NOW = Date.parse("2026-12-26T00:00:00Z"), at = (m: number) => new Date(NOW + m * 60_000).toISOString();
const N = (i: string) => ({ HND: "羽田", CTS: "新千歳", FUK: "福岡" } as Record<string, string>)[i] ?? i;
const row = (x: Partial<TripRow> = {}): TripRow => ({ id: 1, flight: "NH061", svc_date: "2026-12-26", dep: "HND", arr: "CTS", std: at(120), ...x });
const ib = (x = {}, i = {}) => ({ found: true, std: at(120), reg: null, late: 25, arr_src: "predicted",
  inbound: { flight: "NH0244", dep: "FUK", arr: "HND", cancelled: false, reg: "JA801A", share: 0.95, ...i }, ...x });

Deno.test("便名の0：画面の NH61 と時刻表の NH061 を同じ便とみなす", () => {
  assertEquals([normNo("NH061"), normNo("JL0509"), normNo("JL509")], ["NH61", "JL509", "JL509"]);
  assertEquals(noForms("NH61"), ["NH61", "NH061", "NH0061"]);
  assertEquals(noForms("NU7"), ["NU7", "NU007", "NU0007"]);
  assertEquals(tripGkey(row()), "NH61@2026-12-26@HND");
});

Deno.test("搭乗口：変わったら知らせる。はじめて決まっただけなら first は false・出発した便と欠航の便は出さない", () => {
  const n = gateNote(row({ dep_gate: "8", dep_gate_prev: "12" }), NOW, N)!;
  assertEquals([n.first, n.val, n.title, n.body], [true, "8", "NH61 搭乗口が8番に変わりました", "羽田→新千歳、12番から8番へ（航空会社の運航情報）"]);
  assertEquals(gateNote(row({ dep_gate: "8" }), NOW, N)!.first, false);
  assertEquals(gateNote(row(), NOW, N), null);
  assertEquals(gateNote(row({ dep_gate: "8", dep_gate_prev: "12", atd: at(-5) }), NOW, N), null);
  assertEquals(gateNote(row({ dep_gate: "8", dep_gate_prev: "12", atd: at(125) }), NOW, N)?.first, true);   // 出発の前に入った見込みの時刻
  assertEquals(gateNote(row({ dep_gate: "8", dep_gate_prev: "12", dep_status: "odpt.FlightStatus:Cancelled" }), NOW, N), null);
});

Deno.test("前の便の遅れ：20分から・割合7割から・前の便が動いてから", () => {
  const n = inboundNote(row(), ib(), NOW, N)!;
  assertEquals([n.kind, n.num, n.title], ["inbound", 25, "NH61 約25分遅れそうです"]);
  assertEquals(n.body.includes("NH244（福岡→羽田）が遅れています") && n.body.includes("（推定）"), true);
  assertEquals(inboundNote(row(), ib({ late: 19 }), NOW, N), null);
  assertEquals(inboundNote(row(), ib({}, { share: 0.69 }), NOW, N), null);
  assertEquals(inboundNote(row(), ib({ arr_src: "sched" }), NOW, N), null);
  assertEquals(inboundNote(row(), ib({ reg: "JA802A" }), NOW, N), null);          // 別の機体に変わった
  assertEquals(inboundNote(row(), ib({ std: at(1560) }), NOW, N), null);          // 明日の同じ便名
  assertEquals(inboundNote(row(), null, NOW, N), null);
  assertEquals(inboundNote(row(), { found: true, inbound: null }, NOW, N), null);
});

Deno.test("前の便の遅れ：航空会社がもう遅れを出していれば任せる。欠航は知らせる", () => {
  assertEquals(inboundNote(row({ etd: at(140) }), ib(), NOW, N), null);
  assertEquals(inboundNote(row({ etd: at(125) }), ib(), NOW, N)?.num, 25);
  assertEquals(inboundNote(row({ atd: at(-1) }), ib(), NOW, N), null);
  assertEquals(inboundNote(row(), ib({ arr_src: "sched", late: 0 }, { cancelled: true }), NOW, N)?.title, "NH61 前の便が欠航です");
});

Deno.test("特別塗装機の予定：これから飛ぶ便だけ", () => {
  const n = liveryNote(row({ std: "2026-12-26T22:30:00Z" }), "ポケモンジェット", NOW, N)!;
  assertEquals([n.title, n.body], ["★ポケモンジェットに乗れそうです", "12/27 の NH61（羽田→新千歳）は、ポケモンジェットで飛ぶ予定です（航空会社の運航情報）"]);
  assertEquals(liveryNote(row(), "", NOW, N), null);
  assertEquals(liveryNote(row({ std: at(-10) }), "ポケモンジェット", NOW, N), null);
});
