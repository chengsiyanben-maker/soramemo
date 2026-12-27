// 乗る便（「この便に乗る」・先の便の予定）の人だけへの知らせを決める。取得・送信とは分けて、テストしやすくしている（送るのは trip_push.ts）
//   gate    搭乗口が変わった（航空会社の運航情報）
//   inbound 前の便（同じ機体が飛んでくる便）が遅れていて、出発も遅れそう（推定）。航空会社がもう遅れを出していれば、そちらの通知に任せる
//   livery  特別塗装機で飛ぶ予定（航空会社の運航情報の文から）
// 前の便の遅れのしきい値は、12/18〜24 の記録（JAL・ANA の61便×7日）で決めた：つながりの割合が7割以上の便で、
//   前の便の実際の到着から20分以上の遅れと見込んだ33便のうち、32便が15分以上遅れて出た。割合が7割より低いと、同じ機体だったのは4割ほど
export type TripRow = { id: number; flight: string; svc_date: string; dep: string; arr: string; std: string; etd?: string | null; atd?: string | null;
  dep_status?: string | null; dep_gate?: string | null; dep_gate_prev?: string | null };
export type Inbound = { found?: boolean; std?: string; reg?: string | null; late?: number | null; arr_src?: string | null;
  inbound?: { flight: string; dep: string; arr: string; cancelled?: boolean; reg?: string | null; share?: number | string | null } | null } | null;
export type TripNote = { kind: "gate" | "inbound" | "livery"; val: string; num: number; first: boolean; title: string; body: string };

export const INBOUND_LATE = 20;    // 出発がこれだけ遅れそうなら知らせる（分）
export const INBOUND_SHARE = 0.7;  // 同じ機体が続けて飛ぶ割合が、これより低い便は知らせない
export const GATE_AHEAD_H = 4;     // 搭乗口と前の便は、出発の4時間前から見る
const MIN = 60_000;

// 先頭の0を除いた便名（NH061 → NH61）。画面は0なし、時刻表は0つきのことがある
export const normNo = (f: string) => f.replace(/^([A-Z0-9]{2})0+(\d)/, "$1$2");
// その便名の書き方の全部（NH61 → NH61・NH061・NH0061）。時刻表を引くときに使う
export function noForms(f: string): string[] {
  const m = /^([A-Z0-9]{2})0*(\d{1,4})([A-Z]?)$/.exec(f);
  return m ? [...new Set([m[2], m[2].padStart(3, "0"), m[2].padStart(4, "0")].map((n) => m[1] + n + m[3]))] : [f];
}
export const tripKey = (r: { flight: string; svc_date: string }) => `${normNo(r.flight)}@${r.svc_date}`;
export const tripGkey = (r: { flight: string; svc_date: string; dep: string }) => `${tripKey(r)}@${r.dep}`;
const cancelled = (r: TripRow) => /cancel/i.test(r.dep_status ?? "");
// もう出発したか。出発の前から「実際の時刻」に見込みが入ることがあるので、今より後の時刻は出発していない
const departed = (r: TripRow, now: number) => !!r.atd && Date.parse(r.atd) <= now + MIN;

export function gateNote(r: TripRow, now: number, names: (i: string) => string): TripNote | null {
  if (!r.dep_gate || departed(r, now) || cancelled(r)) return null;
  const prev = r.dep_gate_prev && r.dep_gate_prev !== r.dep_gate ? r.dep_gate_prev : null;
  return { kind: "gate", val: r.dep_gate, num: 0, first: !!prev, title: `${normNo(r.flight)} 搭乗口が${r.dep_gate}番に変わりました`,
    body: `${names(r.dep)}→${names(r.arr)}${prev ? `、${prev}番から${r.dep_gate}番へ` : ""}（航空会社の運航情報）` };
}

export function inboundNote(r: TripRow, d: Inbound, now: number, names: (i: string) => string): TripNote | null {
  const ib = d?.inbound;
  if (!d?.found || !ib || departed(r, now) || cancelled(r)) return null;
  if (d.std && Date.parse(d.std) !== Date.parse(r.std)) return null;                        // 同じ便名の別の日・別の区間
  if (Number(ib.share ?? 0) < INBOUND_SHARE) return null;
  if (d.reg && ib.reg && d.reg !== ib.reg) return null;                                      // 今日は別の機体と分かっている
  const no = normNo(ib.flight), way = `${names(ib.dep)}→${names(ib.arr)}`;
  if (ib.cancelled) return { kind: "inbound", val: ib.flight, num: 0, first: true, title: `${normNo(r.flight)} 前の便が欠航です`,
    body: `この便の機体が飛んでくるはずの ${no}（${way}）が欠航です。機体が変わるか、遅れることがあります（推定）` };
  // 前の便がまだ動いていない（定刻のまま）ときは見込みにしない
  if (!["actual", "est", "landed", "predicted"].includes(d.arr_src ?? "")) return null;
  const late = Math.round(Number(d.late ?? 0));
  if (late < INBOUND_LATE) return null;
  // 航空会社がもう15分以上の遅れを出していれば、遅れの通知（alert_push）が届いている
  const off = r.atd ?? r.etd;
  if (off && Date.parse(off) - Date.parse(r.std) >= 15 * MIN) return null;
  return { kind: "inbound", val: ib.flight, num: late, first: true, title: `${normNo(r.flight)} 約${late}分遅れそうです`,
    body: `この便の機体が飛んでくる ${no}（${way}）が遅れています。航空会社の発表はまだです（推定）` };
}

export function liveryNote(r: TripRow, livery: string, now: number, names: (i: string) => string): TripNote | null {
  if (!livery || Date.parse(r.std) < now || cancelled(r)) return null;
  const t = new Date(Date.parse(r.std) + 9 * 3600_000);
  return { kind: "livery", val: livery, num: 0, first: true, title: `★${livery}に乗れそうです`,
    body: `${t.getUTCMonth() + 1}/${t.getUTCDate()} の ${normNo(r.flight)}（${names(r.dep)}→${names(r.arr)}）は、${livery}で飛ぶ予定です（航空会社の運航情報）` };
}
