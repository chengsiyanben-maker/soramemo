// 通知を1件送る（Web Push と iPhone アプリの APNs の両方。12/14 iPhone アプリの通知）
//   endpoint が APNS_PREFIX で始まる行は iPhone アプリの宛先（_shared/apns.ts で送る）。それ以外は今までどおり web-push
//   （setVapidDetails は呼ぶ側で済ませておく）。失敗したときは statusCode を持つ Error を投げる。404・410 なら呼ぶ側が行を消す
import webpush from "npm:web-push@3.6.7";
import { isApns, type SendOpts, sendApns } from "./apns.ts";

export type Sub = { endpoint: string; p256dh: string; auth: string };

export async function sendPush(s: Sub, payload: string, opts: SendOpts = {}) {
  if (isApns(s.endpoint)) return await sendApns(s.endpoint, payload, opts);
  // deno-lint-ignore no-explicit-any
  return await webpush.sendNotification({ endpoint: s.endpoint, keys: { p256dh: s.p256dh, auth: s.auth } }, payload, opts as any);
}
