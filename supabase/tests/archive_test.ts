import { assertEquals, assert } from "jsr:@std/assert@1";
import { buildHistory, decodePolyline, encodePolyline, jstYesterday, normFlight, thin, toHistory, type SchedRow, userTrack, userTrackFromPolyline } from "../functions/_shared/archive.ts";

const base = (o: Partial<SchedRow>): SchedRow => ({ svc_date: "2026-10-17", flight: "JL100", dep: "HND", arr: "ITM", std: "2026-10-17T00:00:00.000Z", sta: "2026-10-17T01:05:00.000Z",
  atd: null, ata: null, dep_status: null, arr_status: null, aircraft: "B767", source: "ODPT", state: null, ...o });

Deno.test("実績：航空会社の時刻を優先し、なければ機体の位置からの推定", () => {
  const a = toHistory(base({ atd: "2026-10-17T00:12:00.000Z", state: { takeoff_est: false, takeoff_at: Date.parse("2026-10-17T00:20:00Z"), landed_iata: "ITM", landed_at: Date.parse("2026-10-17T01:20:00Z"), reg: "JA8980", type: "B763", cs: "JAL100" } }));
  assertEquals([a.atd_src, a.dep_delay, a.ata_src, a.arr_delay, a.reg, a.type, a.callsign], ["odpt", 12, "adsb", 15, "JA8980", "B763", "JAL100"]);
});
Deno.test("実績：離陸の推定が不確かな便・ほかの空港に降りた便", () => {
  const a = toHistory(base({ state: { takeoff_est: true, takeoff_at: 1, landed_iata: "KIX", landed_at: Date.parse("2026-10-17T01:30:00Z") } }));
  assertEquals([a.atd, a.ata, a.diverted_to], [null, null, "KIX"]);
});
Deno.test("実績：ダイバートした便は、航空会社の「到着」があっても到着の遅れを数えない（12/10 JL562 が仙台へ降りたのに羽田着として届いた）", () => {
  const a = toHistory(base({ ata: "2026-10-17T01:58:00.000Z", state: { takeoff_est: false, takeoff_at: 1, landed_iata: "SDJ", landed_at: Date.parse("2026-10-17T01:50:00Z") } }));
  assertEquals([a.diverted_to, a.arr_delay], ["SDJ", null]);
});
Deno.test("実績：欠航は時刻と遅れを入れない", () => {
  const a = toHistory(base({ dep_status: "Cancelled", atd: "2026-10-17T00:10:00.000Z" }));
  assertEquals([a.cancelled, a.atd, a.dep_delay], [true, null, null]);
});
Deno.test("共同運航：同じ出発・到着・定刻の便は1つにまとめ、機体を見つけた便を残す", () => {
  const h = buildHistory([base({ flight: "NH3801" }), base({ flight: "HD15", state: { cs: "ADO15", reg: "JA01AN" } }), base({ flight: "JL200", std: "2026-10-17T02:00:00.000Z" })]);
  assertEquals(h.length, 2);
  const m = h.find((x) => x.flight === "HD15")!;
  assertEquals([m.also, m.reg], [["NH3801"], "JA01AN"]);
});
Deno.test("航跡：間引きと polyline の往復", () => {
  const pts = [{ lat: 35.55, lon: 139.78, alt: 0 }, { lat: 35.5501, lon: 139.7801, alt: 1 }, { lat: 35.6, lon: 139.9, alt: 40 }, { lat: 35.7, lon: 140.1, alt: 90 }];
  const t = thin(pts); assertEquals(t.length, 3);
  const d = decodePolyline(encodePolyline(t));
  assert(d.every((p, i) => Math.abs(p.lat - t[i].lat) < 1e-4 && Math.abs(p.lon - t[i].lon) < 1e-4));
});
Deno.test("前の日（日本時間）", () => {
  assertEquals(jstYesterday(Date.parse("2026-10-18T16:00:00Z")), "2026-10-18");   // 日本時間 19日 1:00 → 18日
  assertEquals(jstYesterday(Date.parse("2026-10-18T14:00:00Z")), "2026-10-17");
});

Deno.test("便名の0を取る・利用者の航跡は200点までに均等に間引く", () => {
  assertEquals([normFlight("NH059"), normFlight("jl509"), normFlight("HD0018"), normFlight("7G044"), normFlight("NH590")], ["NH59", "JL509", "HD18", "7G44", "NH590"]);
  const pts = Array.from({ length: 450 }, (_, i) => ({ lat: 35 + i / 1000, lon: 139 + i / 1000 }));
  const t = userTrack(pts)!;
  assertEquals(t.length, 200);
  assertEquals([t[0], t[199]], [[35, 139], [35.449, 139.449]]);
  assertEquals(userTrack(pts.slice(0, 1)), null);
});

Deno.test("毎晩の記録の航跡（polyline）から利用者のフライトの航跡を作る（11/20 さかのぼり）", () => {
  const pts = [{ lat: 35.5494, lon: 139.7798 }, { lat: 35.9, lon: 140.2 }, { lat: 42.7752, lon: 141.6923 }];
  const t = userTrackFromPolyline(encodePolyline(pts));
  assertEquals(t, [[35.5494, 139.7798], [35.9, 140.2], [42.7752, 141.6923]]);
  assertEquals(userTrackFromPolyline(""), null);
  assertEquals(userTrackFromPolyline(null), null);
  assertEquals(userTrackFromPolyline(encodePolyline([pts[0]])), null);   // 1点だけは線にならない
});
