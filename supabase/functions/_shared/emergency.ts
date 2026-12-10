// 緊急のコード（スコーク 7700・7600・7500）を出した機体の記録（emergency_events）に渡す行を作る。取得・保存とは分けて、テストしやすくしている。
//   12/10 本人「仙台に緊急着陸があったらしい」「これからできるようにしよう」「通知に出せるようにして」。
//   ・緊急のコードを出している機体は、ダイヤにない便（海外の会社・自家用機・貨物）も含めて残す（active）
//   ・一度記録した機体は、コードを消したあとも3時間は位置を追い、地上に降りた空港を残す（follow）
//   ・降りた空港：地上にいる（ground）機体が空港の8km以内。低く（2,000ft以下）空港の8km以内にいたら、その空港と時刻を「低く見た」として残す
import { emergCode } from "./flight_watch.ts";

export type PosRow = { callsign: string; hex?: string | null; lat: number; lon: number; alt_ft: number | null; ground: boolean;
  type?: string | null; reg?: string | null; squawk?: string | null; emergency?: string | null; seen_at: string };
export type Ap = { lat: number; lon: number };
export type EmergRow = { callsign: string; reg: string | null; hex: string | null; type: string | null; code: string | null; squawk: string | null;
  at: string; lat: number; lon: number; alt: number | null; ground: boolean; near_iata: string | null };

function km(a: Ap, b: Ap) {
  const r = Math.PI / 180, dl = (b.lat - a.lat) * r, dn = (b.lon - a.lon) * r;
  const h = Math.sin(dl / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dn / 2) ** 2;
  return 2 * 6371 * Math.asin(Math.sqrt(h));
}
// いちばん近い空港（8km以内）。地上か、2,000ft以下のときだけ見る
export function nearAirport(p: { lat: number; lon: number; alt_ft: number | null; ground: boolean }, aps: Map<string, Ap>): string | null {
  if (!p.ground && (p.alt_ft == null || p.alt_ft > 2000)) return null;
  let best: string | null = null, bestD = 8;
  for (const [iata, a] of aps) { const d = km(p, a); if (d <= bestD) { best = iata; bestD = d; } }
  return best;
}
// rows：今回の機体の位置。follow：記録中（コードを消したあとも追う）の呼び出し符号
export function emergencyRows(rows: PosRow[], follow: Set<string>, aps: Map<string, Ap>): EmergRow[] {
  const out: EmergRow[] = [];
  for (const r of rows) {
    const code = emergCode(r);
    if (!code && !follow.has(r.callsign)) continue;
    out.push({ callsign: r.callsign, reg: r.reg ?? null, hex: r.hex ?? null, type: r.type ?? null, code, squawk: r.squawk ?? null,
      at: r.seen_at, lat: r.lat, lon: r.lon, alt: r.alt_ft, ground: r.ground, near_iata: nearAirport(r, aps) });
  }
  return out;
}
