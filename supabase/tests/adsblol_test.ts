import { assertEquals } from "jsr:@std/assert@1";
import { adsbImHeaders, adsbLolHeaders, adsbLolLookupHeaders, backoffUntil, LOOKUP_LIMITS, lookupTake, userAgent } from "../functions/_shared/adsblol.ts";

const env = (o: Record<string, string>) => (k: string) => o[k];

Deno.test("名乗りに連絡先（https://soramemo.jp/）が入る", () => {
  assertEquals(userAgent("airport-traffic"), "soramemo (airport-traffic; https://soramemo.jp/)");
});

Deno.test("空港のまわりの取得（adsbLolHeaders）には鍵を付けない：新しい名前も前の名前も", () => {
  assertEquals(adsbLolHeaders("flight-live", env({})), { "User-Agent": "soramemo (flight-live; https://soramemo.jp/)" });
  assertEquals(adsbLolHeaders("airport-traffic", env({ ADSBLOL_LOOKUP_KEY: "k1", ADSBLOL_API_KEY: "k2", ADSBLOL_KEY_HEADER: "X-Api-Key" })),
    { "User-Agent": "soramemo (airport-traffic; https://soramemo.jp/)" });
});

const counter = (answers: (boolean | Error)[]) => {
  let n = 0;
  const take = () => { const a = answers[n++] ?? true; return a instanceof Error ? Promise.reject(a) : Promise.resolve(a); };
  return { take, calls: () => n };
};

Deno.test("便名の問い合わせ：鍵がなければ名乗りだけで、数えない（データベースを呼ばない）", async () => {
  const c = counter([]);
  const r = await adsbLolLookupHeaders("flight-live", c.take, env({ ADSBLOL_API_KEY: "old" }));
  assertEquals(r, { headers: { "User-Agent": "soramemo (flight-live; https://soramemo.jp/)" }, keyed: false });
  assertEquals(c.calls(), 0);
  assertEquals((await adsbLolLookupHeaders("x", c.take, env({ ADSBLOL_LOOKUP_KEY: "   " }))).keyed, false);
  assertEquals(c.calls(), 0);
});

Deno.test("便名の問い合わせ：鍵があり上限の手前なら、既定のヘッダー名で鍵を付ける", async () => {
  const c = counter([true]);
  const r = await adsbLolLookupHeaders("flight-live", c.take, env({ ADSBLOL_LOOKUP_KEY: " k123 " }));
  assertEquals(r.keyed, true);
  assertEquals(r.headers["api-auth"], "k123");
  assertEquals(r.headers["User-Agent"], "soramemo (flight-live; https://soramemo.jp/)");
  assertEquals(c.calls(), 1);
});

Deno.test("便名の問い合わせ：上限（900回の手前など）を超えたら、その回は鍵なし", async () => {
  const c = counter([true, false, true]);
  const e = env({ ADSBLOL_LOOKUP_KEY: "k" });
  const got = [];
  for (let i = 0; i < 3; i++) got.push((await adsbLolLookupHeaders("livery-depart", c.take, e)).keyed);
  assertEquals(got, [true, false, true]);
  const off = await adsbLolLookupHeaders("x", counter([false]).take, e);
  assertEquals(Object.keys(off.headers), ["User-Agent"]);
});

Deno.test("便名の問い合わせ：数える関数が失敗したら鍵なし（上限を超えないほうに倒す）", async () => {
  const e = env({ ADSBLOL_LOOKUP_KEY: "k" });
  assertEquals((await adsbLolLookupHeaders("x", counter([new Error("db")]).take, e)).keyed, false);
  const rpcErr = lookupTake({ rpc: () => Promise.resolve({ data: null, error: { message: "x" } }) });
  assertEquals((await adsbLolLookupHeaders("x", rpcErr, e)).keyed, false);
  const rpcOk = lookupTake({ rpc: (fn: string) => Promise.resolve({ data: fn === "adsblol_lookup_take", error: null }) });
  assertEquals((await adsbLolLookupHeaders("x", rpcOk, e)).keyed, true);
});

Deno.test("ヘッダー名は秘密の設定で変えられる・おかしな名前は既定に戻す", async () => {
  assertEquals((await adsbLolLookupHeaders("x", counter([true]).take, env({ ADSBLOL_LOOKUP_KEY: "k", ADSBLOL_KEY_HEADER: "X-Api-Key" }))).headers["X-Api-Key"], "k");
  const h = (await adsbLolLookupHeaders("x", counter([true]).take, env({ ADSBLOL_LOOKUP_KEY: "k", ADSBLOL_KEY_HEADER: "bad header\n" }))).headers;
  assertEquals(h["api-auth"], "k");
  assertEquals(Object.keys(h).length, 2);
});

Deno.test("上限の手前の値は移行219 と同じ（adsb.lol の adhoc の上限 20・120・300・1000 より下）", () => {
  assertEquals(LOOKUP_LIMITS, { "30s": 18, "1min": 100, "1h": 280, "1day": 900 });
  const sql = Deno.readTextFileSync(new URL("../migrations/20261205000219_adsblol_lookup.sql", import.meta.url));
  assertEquals(/lim int\[\] := array\[18, 100, 280, 900\]/.test(sql), true);
});

Deno.test("鍵は便名の問い合わせ（/v2/callsign）にだけ：空港のまわりの取得は名乗りだけのまま", () => {
  const read = (p: string) => Deno.readTextFileSync(new URL(p, import.meta.url));
  const traffic = read("../functions/airport-traffic/index.ts"), live = read("../functions/flight-live/index.ts");
  assertEquals(/adsbLolLookupHeaders/.test(traffic), false);
  assertEquals(/v2\/lat\//.test(traffic) && /adsbLolHeaders\("airport-traffic"\)/.test(traffic), true);
  assertEquals(/adsbLolLookupHeaders\("flight-live", take\)/.test(live) && /v2\/callsign/.test(live), true);
  assertEquals(/adsbLolHeaders\(/.test(live), false);
  const dep = read("../functions/livery-depart/index.ts");
  assertEquals(/adsbLolLookupHeaders\("livery-depart", take\)/.test(dep) && /v2\/callsign/.test(dep) && !/adsbLolHeaders\(/.test(dep), true);
  assertEquals(/ADSBLOL_API_KEY/.test(read("../functions/_shared/adsblol.ts").replace(/^\s*\/\/.*$/gm, "").replace(/console\.warn\([^)]*\)/g, "")), true);   // 読むのは警告のためだけ
});

Deno.test("adsb.im には鍵を付けない", () => {
  assertEquals(adsbImHeaders("airport-foreign"), { "Content-Type": "application/json", "User-Agent": "soramemo (airport-foreign; https://soramemo.jp/)" });
});

Deno.test("Retry-After を守る（秒・なし・長すぎ）", () => {
  assertEquals(backoffUntil(1000, "10"), 11_000);
  assertEquals(backoffUntil(1000, null), 31_000);
  assertEquals(backoffUntil(1000, "abc"), 31_000);
  assertEquals(backoffUntil(1000, "99999"), 301_000);
  assertEquals(backoffUntil(1000, "0"), 1000);
});
