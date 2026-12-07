// 欠航・ダイバート・引き返しの理由の札（FLWHY・12/7 checkin/flight-reason）の単体テスト。ブラウザは使わない
//   node tests/kin/flwhy.test.mjs   （src/index.html の /*@FL_WHY@*/〜/*@FL_WHY_END@*/ だけを取り出して動かす）
//   文は 12/7 に本番の airport-now（ODPT）に出ていた本物の文と、テストの作り物（欠航の文）
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("../../src/index.html", import.meta.url), "utf8");
const m = src.match(/\/\*@FL_WHY@\*\/([\s\S]*?)\/\*@FL_WHY_END@\*\//);
if (!m) { console.log("NG  FL_WHY のかたまりが見つからない"); process.exit(1); }
const W = new Function(m[1] + "\nreturn FLWHY;")();
const fails = [];
const check = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); console.log((ok ? "OK  " : "NG  ") + name + (ok ? "" : "  " + JSON.stringify(got) + " ≠ " + JSON.stringify(want))); if (!ok) fails.push(name); };
const why = (t, k) => { const r = W.of(t, k); return r && r.why; };
// 本物の文（12/7 羽田）
check("視界不良で引き返す可能性（遅れの便でも出す）", W.of("視界不良のため東京(羽田)空港へ引き返す可能性がございます。", "late"), { why: "視界不良で引き返すことも", maybe: true, to: null, kind: "return" });
check("2文：遅れの理由ではなく、引き返しの文の理由（雷）", why("使用する飛行機の手配ができないため出発が遅れます。雷のため東京(羽田)空港へ引き返す可能性がございます。", "late"), "雷で引き返すことも");
check("「引き返すことがあります」", why("高松空港 視界不良のため引き返すことがあります。", "ok"), "視界不良で引き返すことも");
check("遅れだけの便には出さない（今の一覧の文のまま）", W.of("使用する飛行機の到着遅れのため出発が遅れます。", "late"), null);
check("理由と関係ない文には出さない", W.of("機種が変更になりました。ご都合のつくお客様は、空席のある早い便への変更を承ります。", "cancel"), null);
// 欠航・ダイバート（作り物）
check("雪のため欠航", why("降雪のため欠航となりました。", "cancel"), "雪のため");
check("強風", why("強風のため欠航が決定しました。", "cancel"), "強風のため");
check("機材整備（今のテストの文）", why("機材整備のため欠航", "cancel"), "機材整備のため");
check("決まった言葉にない理由は「〇〇のため」をそのまま", why("滑走路点灯装置故障のため欠航となりました。", "cancel"), "滑走路点灯装置故障のため");
check("ダイバート：理由と行き先", W.of("新千歳空港の積雪のため函館空港に着陸しました。", "divert"), { why: "雪のため", maybe: false, to: "函館", kind: null });
check("引き返し", why("天候不良のため羽田空港へ引き返しました。", "return"), "天候のため");
check("理由が書かれていない欠航は出さない", W.of("この便は欠航となりました。", "cancel"), null);
check("文がない", W.of(null, "cancel"), null);
check("ダイバートする可能性", W.of("天候調査中。強風のため他の空港へ着陸する可能性があります。", "late"), { why: "強風でほかの空港へ向かうことも", maybe: true, to: null, kind: "divert" });
check("条件付き運航", why("雪のため条件付き運航となります。", "ok"), "雪で条件付き運航");
if (fails.length) { console.log(`\nNG ${fails.length}件`); process.exit(1); }
console.log("\nすべて OK");
