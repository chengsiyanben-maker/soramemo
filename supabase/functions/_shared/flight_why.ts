// 航空会社のお知らせの文（odpt:flightInformationText）から「条件付き運航」（着く空港の天気などで、引き返す・ほかの空港へ向かうことがある）を見分ける。
// アプリの FLWHY（src/index.html の /*@FL_WHY_END@*/ の上）と同じ言葉の決まり。どちらかを変えたら、もう片方もそろえる（12/14 出発案内のような運航情報）
//   例：「新千歳空港 雪のため 引き返すことがあります」→ { why: "雪", kind: "return" }
//       「天候調査のため、条件付きで運航いたします」→ { why: "天候", kind: "cond" }

const WORDS: [RegExp, string][] = [[/降雪|積雪|除雪|大雪|雪/, "雪"], [/強風|横風|突風/, "強風"], [/視界不良|視程|霧/, "視界不良"], [/雷/, "雷"], [/台風/, "台風"], [/大雨|豪雨/, "大雨"],
  [/噴火|火山/, "火山の噴火"], [/(使用する|折り返しの?|前の)(飛行機|便|機材)の?到着遅れ|機材の到着遅れ/, "前の便の遅れ"], [/整備|点検|不具合/, "機材整備"],
  [/乗務員/, "乗務員の調整"], [/(飛行機|機材)の(手配|繰り)/, "機材の手配"], [/滑走路の?閉鎖/, "滑走路の閉鎖"], [/(空港|上空)の?混雑/, "空港の混雑"], [/急病/, "急病の方の対応"], [/悪天候|天候/, "天候"]];
const MAYBE = /(引き返|ダイバート|他の空港|ほかの空港|別の空港|着陸地を変更|行き先を変更)[^。]*(可能性|ことが(ござい)?ます|ことがあり|場合が|恐れ|おそれ|条件付)|条件付き(運航|で運航)/;
const sentences = (t: string) => t.replace(/\s+/g, " ").split(/[。．！]/).map((x) => x.trim()).filter(Boolean);

// 文から理由の言葉（「雪」など）。決まった言葉がなければ「〇〇のため」の〇〇
export function whyWord(t: string): string | null {
  for (const [re, w] of WORDS) if (re.test(t)) return w;
  const m = /([^\s。、，,「」（）()・]{2,12})のため/.exec(t);
  return m ? m[1].replace(/^(本日は?|現在|なお)/, "") : null;
}

export type Cond = { why: string | null; kind: "cond" | "return" | "divert" };
// 条件付き運航の文があれば、その理由と種類（引き返す・ほかの空港へ・どちらとも書いていない）。なければ null
export function condOf(text: string | null | undefined): Cond | null {
  const mb = sentences(String(text ?? "")).find((x) => MAYBE.test(x));
  if (!mb) return null;
  const div = /ダイバート|他の空港|ほかの空港|別の空港|着陸地|行き先/.test(mb);
  return { why: whyWord(mb), kind: div ? "divert" : /引き返/.test(mb) ? "return" : "cond" };
}

// お知らせの文（odpt_status.ts の add が後ろに「（航空会社の運航情報。原文）」を付ける）
export function condMessage(route: string, c: Cond, depName: string): string {
  const w = c.why ? `${c.why}のため、` : "";
  if (c.kind === "return") return `${route}は、${w}条件付き運航です。${depName}へ引き返すことがあります（航空会社の運航情報）`;
  if (c.kind === "divert") return `${route}は、${w}条件付き運航です。ほかの空港へ向かうことがあります（航空会社の運航情報）`;
  return `${route}は、${w}条件付き運航です（航空会社の運航情報）`;
}
