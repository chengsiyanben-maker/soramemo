// 特別塗装機の一覧：登録記号がデータベースに入る形・出典が https・重複なし
import { assertEquals } from "jsr:@std/assert@1";
import { LIVERIES, liveryMap } from "../functions/_shared/liveries.ts";

Deno.test("特別塗装機の一覧は、登録記号の形・出典・重複がそろっている（海外の機体も）", () => {
  const re = /^[A-Z0-9]{1,3}-?[A-Z0-9]{2,6}$/;   // supabase/migrations の livery_sightings_reg_check と同じ
  for (const l of LIVERIES) {
    assertEquals(re.test(l.reg) && l.reg.length <= 10, true, l.reg);
    assertEquals(l.src.startsWith("https://"), true, l.reg);
    assertEquals(l.name.length > 0 && l.name.length <= 80 && l.airline.length <= 40, true, l.reg);
  }
  assertEquals(new Set(LIVERIES.map((l) => l.reg)).size, LIVERIES.length);
  assertEquals(liveryMap(new Date("2026-10-15")).has("9V-OJJ"), true);
  assertEquals(liveryMap(new Date("2027-05-01")).has("JA339J"), false);   // 期間が過ぎたものは外れる
});

Deno.test("まだ始まっていない塗装（from）は出さず、終わる日のあるアライアンス塗装は外れる。スカイチームの名前", () => {
  const m = liveryMap(new Date("2026-10-26"));
  assertEquals(m.has("JA56AN"), false);   // ポケモンジェット 青：12/12 に就航
  assertEquals(liveryMap(new Date("2026-12-23")).get("JA56AN")?.name, "ポケモンジェット 青");
  assertEquals(m.has("JA609A"), true);
  assertEquals(m.has("HL7730"), false);   // 11/16 FR24 の出典しかなかったので外した
  assertEquals(m.get("VN-A897")?.name.startsWith("スカイチーム塗装"), true);
  assertEquals(m.get("N375HA")?.name.startsWith("ワンワールド塗装"), true);
  assertEquals(m.has("JA711A") || m.has("JA712A") || m.has("JA51AN"), false);   // ANA 公式の表（2026-03-31）にない
  assertEquals(m.has("JA731A") || m.has("9V-SRI") || m.has("JA604J"), false);   // 退役・塗り替えで消したもの
});

Deno.test("2026-11 に足した塗装：GREEN×EXPO は就航日（11/7）まで出さない、J-AIR 30周年は 2027/3/31 まで", () => {
  const m = liveryMap(new Date("2026-11-03"));
  assertEquals(m.has("JA344J"), false);   // 11/7 に就航
  assertEquals(liveryMap(new Date("2026-11-08")).has("JA344J"), true);
  assertEquals(m.get("JA228J")?.name, "J-AIR 創立30周年記念機");
  assertEquals(liveryMap(new Date("2027-04-01")).has("JA228J"), false);
});

Deno.test("11/16 出典の差し替え：Flightradar24 の出典は1つもない。確かめた機体だけ残り、エバー・BA は報道の登録記号", () => {
  for (const l of LIVERIES) assertEquals(/(flightradar24|fr24)\./i.test(l.src), false, l.reg);
  const m = liveryMap(new Date("2026-11-16"));
  for (const r of ["B-17812", "B-16715", "B-16206", "VT-ALJ", "VT-ANU", "C-GHLM"]) assertEquals(m.get(r)?.name.startsWith("スターアライアンス塗装"), true, r);
  assertEquals(m.get("G-YMMR")?.name.startsWith("ワンワールド塗装"), true);
  for (const r of ["B-16701", "A7-BAA", "N76021", "9V-SWI"]) assertEquals(m.has(r), false, r);   // G-YMMU は 12/3、B-KPL は 12/4 に足した（下）
  assertEquals(m.get("N91007")?.src.includes("simpleflying.com"), true);
});

Deno.test("11/23 アメリカン航空のワンワールド塗装（777-200ER）：N791AN・N796AN は海外の会社のアライアンス塗装として出る", () => {
  const m = liveryMap(new Date("2026-11-22"));
  for (const r of ["N791AN", "N796AN"]) {
    assertEquals(m.get(r)?.name, "ワンワールド塗装（777-200ER）", r);
    assertEquals(m.get(r)?.airline, "アメリカン航空", r);
    assertEquals(m.get(r)?.kind, "alliance", r);
  }
  for (const r of ["N837NN", "N919NN", "N973AN"]) assertEquals(m.has(r), false, r);   // 737-800 は日本に来ないので入れていない
});

Deno.test("12/3 BA のワンワールド塗装（777-200ER）：G-YMMR に G-YMMU・G-YMME を足す。G-YMMT は FR24 で見ただけなので入れない", () => {
  const m = liveryMap(new Date("2026-12-03"));
  for (const r of ["G-YMMR", "G-YMMU", "G-YMME"]) {
    assertEquals(m.get(r)?.name, "ワンワールド塗装（777-200ER）", r);
    assertEquals(m.get(r)?.airline, "ブリティッシュ・エアウェイズ", r);
    assertEquals(m.get(r)?.kind, "alliance", r);
  }
  assertEquals(m.get("G-YMMU")?.src.includes("airhistory.net"), true);
  assertEquals(m.has("G-YMMT"), false);
});

Deno.test("12/4 本人「すべて入れて」：確かめきれなかった候補と日本に来ない機体も一覧に入る", () => {
  const m = liveryMap(new Date("2026-12-04"));
  for (const r of ["JA871A", "JA868J", "LX-VCM", "JA81YA", "N227HA", "N78285", "B-18055"]) assertEquals(m.get(r)?.kind ?? "special", "special", r);
  for (const r of ["B-18311", "B-KPL", "JA880A", "EI-EIB"]) assertEquals(m.get(r)?.kind, "alliance", r);
  assertEquals(m.get("B-18311")?.name, "スカイチーム塗装（A330-300）");
  assertEquals(m.get("B-KPL")?.name, "ワンワールド塗装（777-300ER）");
});

Deno.test("12/20 カタール航空のワンワールド塗装（A350-900）：A7-ALZ は海外の会社のアライアンス塗装として出る", () => {
  const l = liveryMap(new Date("2026-12-20")).get("A7-ALZ");
  assertEquals(l?.name, "ワンワールド塗装（A350-900）");
  assertEquals(l?.kind, "alliance");
});
