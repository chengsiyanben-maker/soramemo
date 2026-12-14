// iPhone アプリの通知（APNs・_shared/send_push.ts）：Web Push の中身を APNs の形にする・宛先の見分け（12/14）
import { assertEquals } from "jsr:@std/assert@1";
import { APNS_PREFIX, APNS_TOKEN_RE, apnsBody, apnsToken, isApns } from "../functions/_shared/apns.ts";

Deno.test("APNs の宛先と Web Push の宛先を見分ける", () => {
  const tok = "a".repeat(64);
  assertEquals(isApns(APNS_PREFIX + tok), true);
  assertEquals(apnsToken(APNS_PREFIX + tok), tok);
  assertEquals(isApns("https://web.push.apple.com/QWERTY"), false);   // Safari の Web Push は今までどおり
  assertEquals(isApns("https://fcm.googleapis.com/fcm/send/x"), false);
  assertEquals(APNS_TOKEN_RE.test(tok), true);
  assertEquals(APNS_TOKEN_RE.test("A".repeat(64)), false);   // 大文字はアプリで小文字にしてから送る
  assertEquals(APNS_TOKEN_RE.test("a".repeat(63)), false);
});

Deno.test("題・本文・tag・url を APNs の形にする", () => {
  const { body, collapse } = apnsBody(JSON.stringify({ title: "JL509 遅れ", body: "30分遅れ（推定）", tag: "fw-JL509", url: "./#ops-HND", renotify: true }));
  const o = JSON.parse(body);
  assertEquals(o.aps.alert, { title: "JL509 遅れ", body: "30分遅れ（推定）" });
  assertEquals(o.aps.sound, "default");
  assertEquals(o.aps["thread-id"], "fw-JL509");
  assertEquals(o.url, "./#ops-HND");
  assertEquals(collapse, "fw-JL509");
});

Deno.test("開く画面は sw.js と同じ決まり（ほかは #ops）・題がなければ そらメモ", () => {
  assertEquals(JSON.parse(apnsBody(JSON.stringify({ body: "x", url: "./#special-JA01XJ" })).body).url, "./#special-JA01XJ");
  assertEquals(JSON.parse(apnsBody(JSON.stringify({ body: "x", url: "https://evil.example/" })).body).url, "./#ops");
  const o = JSON.parse(apnsBody(JSON.stringify({ body: "x" })).body);
  assertEquals(o.aps.alert.title, "そらメモ");
  assertEquals(apnsBody(JSON.stringify({ body: "x" })).collapse, null);
  assertEquals(apnsBody(JSON.stringify({ body: "x", tag: "t".repeat(65) })).collapse, null);   // 64 バイトを超える tag は上書きに使わない
  assertEquals(JSON.parse(apnsBody("ただの文").body).aps.alert.body, "ただの文");
});
