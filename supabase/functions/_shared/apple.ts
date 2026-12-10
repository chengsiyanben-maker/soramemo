// Apple でサインイン（12/10 1.0.1）の共通部品：client secret（ES256 の JWT）を作り、Apple の token の引き換えと取り消しをする
//   サーバーの秘密（supabase secrets）：APPLE_KEY_ID（Sign in with Apple を有効にした鍵の Key ID）・APPLE_PRIVATE_KEY（その .p8 の中身）
//   APPLE_TEAM_ID（757VRR7VZP）・APPLE_CLIENT_ID（jp.soramemo.app）は既定値あり
//   鍵がまだないときは APPLE_READY が false。引き換え・取り消しはせず、サインインそのものは Supabase だけで済む
const TEAM = Deno.env.get("APPLE_TEAM_ID") || "757VRR7VZP";
const CLIENT = Deno.env.get("APPLE_CLIENT_ID") || "jp.soramemo.app";
const KID = Deno.env.get("APPLE_KEY_ID") || "";
const P8 = Deno.env.get("APPLE_PRIVATE_KEY") || "";
export const APPLE_READY = !!(KID && P8);

const b64u = (b: Uint8Array | string) => {
  const bytes = typeof b === "string" ? new TextEncoder().encode(b) : b;
  let s = ""; for (const x of bytes) s += String.fromCharCode(x);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};
// .p8 の中身（改行が \n の文字や空白に崩れていても読む）→ PKCS8 のバイト列
export function p8Bytes(pem: string): Uint8Array {
  const body = pem.replace(/\\n/g, "\n").replace(/-----(BEGIN|END) PRIVATE KEY-----/g, "").replace(/\s+/g, "");
  return Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
}
export async function clientSecret(now = Math.floor(Date.now() / 1000)): Promise<string> {
  const key = await crypto.subtle.importKey("pkcs8", p8Bytes(P8), { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64u(JSON.stringify({ alg: "ES256", kid: KID, typ: "JWT" }));
  const body = b64u(JSON.stringify({ iss: TEAM, iat: now, exp: now + 300, aud: "https://appleid.apple.com", sub: CLIENT }));
  const sig = new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, new TextEncoder().encode(`${head}.${body}`)));
  return `${head}.${body}.${b64u(sig)}`;   // WebCrypto の ECDSA は r||s の64バイトで返すので、そのまま JWT に使える
}
// 使い捨ての authorization code → refresh token（返らなければ null）
export async function exchangeCode(code: string): Promise<string | null> {
  const r = await fetch("https://appleid.apple.com/auth/token", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id: CLIENT, client_secret: await clientSecret(), code, grant_type: "authorization_code" }),
  });
  if (!r.ok) { console.error("apple token", r.status); return null; }
  const j = await r.json().catch(() => ({}));
  return typeof j.refresh_token === "string" ? j.refresh_token : null;
}
// 連携を解く（退会のとき）。成功なら true
export async function revokeToken(token: string): Promise<boolean> {
  const r = await fetch("https://appleid.apple.com/auth/revoke", {
    method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id: CLIENT, client_secret: await clientSecret(), token, token_type_hint: "refresh_token" }),
  });
  if (!r.ok) console.error("apple revoke", r.status);
  return r.ok;
}
