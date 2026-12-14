// iPhone アプリの通知（APNs）を送るところ。web-push を読まない（テスト・push-subscribe から使う）。Web Push とまとめて送るのは send_push.ts
//   push_subs の endpoint が APNS_PREFIX で始まる行は、iPhone アプリ（Capacitor）の端末の宛先（デバイストークン）。
//   それ以外は今までどおりブラウザの Web Push（web-push で送る。setVapidDetails は呼ぶ側で済ませておく）。
//   失敗したときは web-push と同じく statusCode を持つ Error を投げる。404・410 なら呼ぶ側が行を消す
//   （APNs の「この宛先はもう使えない」は 410 にそろえる。鍵の設定まちがいなど端末のせいでない失敗は 410 にしない）
//   APNs の鍵（Apple Developer で作る .p8）：APNS_KEY_ID・APNS_PRIVATE_KEY（.p8 の中身そのまま）・APNS_TEAM_ID（なければ 757VRR7VZP）・APNS_TOPIC（なければ jp.soramemo.app）

export const APNS_PREFIX = "https://api.push.apple.com/3/device/";
const SANDBOX = "https://api.sandbox.push.apple.com/3/device/";
export const isApns = (endpoint: string) => endpoint.startsWith(APNS_PREFIX);
export const apnsToken = (endpoint: string) => endpoint.slice(APNS_PREFIX.length);
export const APNS_TOKEN_RE = /^[0-9a-f]{64,200}$/;

export type SendOpts = { TTL?: number; urgency?: string };

// 通知の中身（tidyPush 後の JSON 文字列：title・body・tag・url・renotify）を APNs の形にする
export function apnsBody(payload: string): { body: string; collapse: string | null } {
  let d: Record<string, unknown> = {};
  try { d = JSON.parse(payload); } catch { d = { body: payload }; }
  const str = (v: unknown) => (typeof v === "string" ? v : "");
  const tag = str(d.tag);
  const url = str(d.url);
  const aps: Record<string, unknown> = { alert: { title: str(d.title) || "そらメモ", body: str(d.body) }, sound: "default" };
  if (tag) aps["thread-id"] = tag.slice(0, 64);
  const o: Record<string, unknown> = { aps };
  // 押したときに開く画面（sw.js と同じ決まり：#ops… か #special-登録記号 だけ）
  o.url = url.startsWith("./#ops") || /^\.\/#special-[A-Z0-9-]{2,10}$/.test(url) ? url : "./#ops";
  // 同じ tag は上書き（apns-collapse-id は 64 バイトまで）
  const collapse = tag && new TextEncoder().encode(tag).length <= 64 ? tag : null;
  return { body: JSON.stringify(o), collapse };
}

// ---- APNs の鍵（JWT・ES256）。Apple の決まりで 20〜60 分ごとに作り直す。ここでは 40 分使い回す ----
let jwtCache: { token: string; at: number } | null = null;
const b64u = (b: Uint8Array | string) => {
  const bytes = typeof b === "string" ? new TextEncoder().encode(b) : b;
  let s = ""; for (const x of bytes) s += String.fromCharCode(x);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};
export const apnsReady = () => !!(Deno.env.get("APNS_KEY_ID") && Deno.env.get("APNS_PRIVATE_KEY"));

async function apnsJwt(): Promise<string> {
  const now = Math.floor(Date.now() / 1000);
  if (jwtCache && now - jwtCache.at < 40 * 60) return jwtCache.token;
  const kid = Deno.env.get("APNS_KEY_ID")!, team = Deno.env.get("APNS_TEAM_ID") || "757VRR7VZP";
  const pem = Deno.env.get("APNS_PRIVATE_KEY")!.replace(/\\n/g, "\n");
  const der = Uint8Array.from(atob(pem.replace(/-----[^-]+-----/g, "").replace(/\s+/g, "")), (c) => c.charCodeAt(0));
  const key = await crypto.subtle.importKey("pkcs8", der, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64u(JSON.stringify({ alg: "ES256", kid })), claim = b64u(JSON.stringify({ iss: team, iat: now }));
  const sig = new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, new TextEncoder().encode(`${head}.${claim}`)));
  jwtCache = { token: `${head}.${claim}.${b64u(sig)}`, at: now };
  return jwtCache.token;
}

const fail = (statusCode: number, msg: string) => Object.assign(new Error(msg), { statusCode });

export async function sendApns(endpoint: string, payload: string, opts: SendOpts) {
  if (!apnsReady()) throw fail(0, "APNs key not set");
  const token = apnsToken(endpoint);
  if (!APNS_TOKEN_RE.test(token)) throw fail(410, "bad device token");
  const { body, collapse } = apnsBody(payload);
  const headers: Record<string, string> = {
    authorization: `bearer ${await apnsJwt()}`,
    "apns-topic": Deno.env.get("APNS_TOPIC") || "jp.soramemo.app",
    "apns-push-type": "alert",
    "apns-priority": "10",
    "apns-expiration": String(Math.floor(Date.now() / 1000) + (opts.TTL ?? 3600)),
    "content-type": "application/json",
  };
  if (collapse) headers["apns-collapse-id"] = collapse;
  // TestFlight・App Store のアプリは本番の宛先。Xcode から直に入れた開発用のアプリの宛先だけは sandbox で受かる
  for (const base of [APNS_PREFIX, SANDBOX]) {
    const r = await fetch(base + token, { method: "POST", headers, body });
    if (r.ok) return;
    const reason = String(((await r.json().catch(() => ({}))) as { reason?: string }).reason || "");
    if (r.status === 400 && reason === "BadDeviceToken" && base === APNS_PREFIX) continue;   // 開発用の宛先かもしれない
    if (r.status === 403 && /ProviderToken/.test(reason)) jwtCache = null;                    // 鍵の作り直し（端末は消さない）
    const gone = r.status === 410 || (r.status === 400 && (reason === "BadDeviceToken" || reason === "DeviceTokenNotForTopic"));
    throw fail(gone ? 410 : r.status, `APNs ${r.status} ${reason}`);
  }
}
