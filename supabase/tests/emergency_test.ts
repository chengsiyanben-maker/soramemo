// 緊急のコードを出した機体の記録（emergency_events）に渡す行（12/10）
import { assertEquals } from "jsr:@std/assert@1";
import { emergencyRows, nearAirport, type PosRow } from "../functions/_shared/emergency.ts";

const APS = new Map([["SDJ", { lat: 38.1397, lon: 140.917 }], ["HND", { lat: 35.5497, lon: 139.787 }]]);
const P = (o: Partial<PosRow>): PosRow => ({ callsign: "JAL562", lat: 40, lon: 141, alt_ft: 30000, ground: false, seen_at: "2026-12-10T01:30:00Z", ...o });

Deno.test("緊急のコードの機体だけ（ダイヤにない便も）。記録中の機体はコードを消しても追う", () => {
  const rows = emergencyRows([P({ squawk: "7700", reg: "JA305J" }), P({ callsign: "ANA1", squawk: "2001" }), P({ callsign: "KAL703", emergency: "general" }), P({ callsign: "JAL999" })], new Set(["JAL999"]), APS);
  assertEquals(rows.map((r) => [r.callsign, r.code]), [["JAL562", "7700"], ["KAL703", "7700"], ["JAL999", null]]);
  assertEquals(rows[0].reg, "JA305J");
});

Deno.test("降りた空港：地上か2,000ft以下で、空港の8km以内だけ", () => {
  assertEquals(nearAirport({ lat: 38.14, lon: 140.92, alt_ft: null, ground: true }, APS), "SDJ");
  assertEquals(nearAirport({ lat: 38.16, lon: 140.93, alt_ft: 1500, ground: false }, APS), "SDJ");
  assertEquals(nearAirport({ lat: 38.16, lon: 140.93, alt_ft: 5000, ground: false }, APS), null);   // 上を通っただけ
  assertEquals(nearAirport({ lat: 38.4, lon: 141.2, alt_ft: 1000, ground: false }, APS), null);     // 遠い
});
