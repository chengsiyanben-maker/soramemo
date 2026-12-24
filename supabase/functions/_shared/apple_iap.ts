// そらメモ＋の App Store のサブスクリプション
// Apple が署名した JWS（購入の記録・サーバー通知）を確かめて、subscriptions 表の1行にする部品。
//   確かめ方：JWS の頭の x5c（葉・中間・ルート）の鎖をたどり、ルートが Apple Root CA - G3 そのものか（SHA-256 の指紋）、
//   それぞれが一つ上の証明書で署名されているか、Apple の印（OID）があるかを見てから、葉の公開鍵で JWS の署名を確かめる。
//   鍵や Apple への問い合わせは要らない（App Store Connect で鍵を作らなくても動く）
import * as x509 from "npm:@peculiar/x509@1.14.0";

// Apple Root CA - G3 の SHA-256 の指紋（https://support.apple.com/en-eg/126047 の一覧と同じ）
export const APPLE_ROOT_G3_SHA256 = "63343abfb89a6a03ebb57e9b3f5fa7be7c4f5c756f3017b3a8c488c3653e9179";
const OID_LEAF = "1.2.840.113635.100.6.11.1";   // App Store の署名用の葉
const OID_INTER = "1.2.840.113635.100.6.2.1";   // Apple の中間（WWDR）

export const BUNDLE_ID = "jp.soramemo.app";
// 商品 ID（App Store Connect で作るもの）。値段・中身は 1.0 公開後に決める（本人 12/9）。変えるときはアプリの src/index.html の IAP_IDS もそろえる
const envProducts = (() => { try { return Deno.env.get("APPLE_IAP_PRODUCTS"); } catch { return undefined; } })();   // テスト（--allow-env なし）でも読み込めるように
export const PRODUCT_IDS = (envProducts || "jp.soramemo.app.plus.month,jp.soramemo.app.plus.year")
  .split(",").map((s) => s.trim()).filter(Boolean);

const b64uBytes = (s: string) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
const b64Bytes = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const hex = (b: ArrayBuffer) => [...new Uint8Array(b)].map((x) => x.toString(16).padStart(2, "0")).join("");

export class JwsError extends Error {}

// Apple の JWS を確かめて中身（payload）を返す。だめなら JwsError を投げる。
// rootSha256 はテストで作り物のルートを使うときだけ変える
export async function verifyAppleJws(jws: string, opt: { rootSha256?: string; now?: Date } = {}): Promise<Record<string, unknown>> {
  const parts = String(jws || "").split(".");
  if (parts.length !== 3) throw new JwsError("形がちがう");
  let head: { alg?: string; x5c?: string[] };
  try { head = JSON.parse(new TextDecoder().decode(b64uBytes(parts[0]))); } catch { throw new JwsError("頭が読めない"); }
  if (head.alg !== "ES256" || !Array.isArray(head.x5c) || head.x5c.length !== 3) throw new JwsError("頭がちがう");
  const [leaf, inter, root] = head.x5c.map((c) => new x509.X509Certificate(b64Bytes(c)));
  const fp = hex(await crypto.subtle.digest("SHA-256", root.rawData));
  if (fp !== (opt.rootSha256 ?? APPLE_ROOT_G3_SHA256)) throw new JwsError("ルートが Apple ではない");
  const date = opt.now ?? new Date();
  if (!(await inter.verify({ publicKey: root, date }))) throw new JwsError("中間の署名がちがう");
  if (!(await leaf.verify({ publicKey: inter, date }))) throw new JwsError("葉の署名がちがう");
  if (!leaf.getExtension(OID_LEAF) || !inter.getExtension(OID_INTER)) throw new JwsError("Apple の印がない");
  const key = await leaf.publicKey.export({ name: "ECDSA", namedCurve: "P-256" }, ["verify"]);
  const ok = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, key, b64uBytes(parts[2]), new TextEncoder().encode(parts[0] + "." + parts[1]));
  if (!ok) throw new JwsError("署名がちがう");
  try { return JSON.parse(new TextDecoder().decode(b64uBytes(parts[1]))); } catch { throw new JwsError("中身が読めない"); }
}

export type AppleTx = {
  transactionId?: string; originalTransactionId?: string; bundleId?: string; productId?: string;
  purchaseDate?: number; expiresDate?: number; revocationDate?: number; appAccountToken?: string; environment?: string; type?: string;
};

// 購入の記録を subscriptions 表の1行にする。おかしい記録は理由の文字列を返す（書き込まない）
//   graceUntil：支払いの猶予期間の終わり（サーバー通知の更新情報にあるとき）。そのあいだは加入中のままにする
export function appleRow(tx: AppleTx, userId: string, opt: { now?: number; graceUntil?: number } = {}):
  { row: Record<string, unknown> } | { reason: string } {
  if (tx.bundleId !== BUNDLE_ID) return { reason: "bundle" };
  if (!tx.productId || !PRODUCT_IDS.includes(tx.productId)) return { reason: "product" };
  if (!tx.originalTransactionId) return { reason: "no id" };
  if (tx.appAccountToken && tx.appAccountToken.toLowerCase() !== userId.toLowerCase()) return { reason: "account" };
  const now = opt.now ?? Date.now();
  const end = Math.max(tx.expiresDate ?? 0, opt.graceUntil ?? 0);
  const status = tx.revocationDate ? "canceled" : end > now ? "active" : "canceled";
  return {
    row: {
      user_id: userId,
      status,
      current_period_end: end ? new Date(end).toISOString() : null,
      provider: "apple",
      provider_customer: tx.environment ?? null,   // Apple には顧客 ID がないので、どちらの環境（Production / Sandbox）の購入かを残す
      provider_subscription: tx.originalTransactionId,
      updated_at: new Date(now).toISOString(),
    },
  };
}

// ウェブ（Stripe）で加入中の人の行は、Apple の記録で上書きしない（二重の加入は Apple の側で本人に解約してもらう）
export function keepsStripe(cur: { provider?: string; status?: string; current_period_end?: string | null } | null, now = Date.now()): boolean {
  return !!cur && cur.provider === "stripe" && ["active", "trialing", "past_due"].includes(cur.status ?? "")
    && (!cur.current_period_end || Date.parse(cur.current_period_end) > now);
}

// 前に書いた記録より古いものは書かない（通知は順番どおりに届くとは限らない。返金された購入の、返金前の記録を送り直して加入中に戻すこともできないように）
export function staleApple(cur: { provider?: string; provider_subscription?: string | null; status?: string; current_period_end?: string | null; updated_at?: string | null } | null,
  row: Record<string, unknown>, tx: AppleTx): boolean {
  if (!cur || cur.provider !== "apple" || cur.provider_subscription !== row.provider_subscription || !cur.current_period_end) return false;
  const curEnd = Date.parse(cur.current_period_end), at = Date.parse(cur.updated_at ?? "") || 0;
  if (cur.status === "canceled" && curEnd > at) return row.status === "active" && (tx.purchaseDate ?? 0) <= at;   // 期間の途中で返金・取り消しになった。そのあとに買い直したものだけ受け付ける
  return !!row.current_period_end && Date.parse(String(row.current_period_end)) < curEnd;
}
