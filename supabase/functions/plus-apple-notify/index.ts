// POST /functions/v1/plus-apple-notify（App Store Server Notifications V2。JWTの確認は切って公開する）
// 更新・解約・返金・支払いの失敗を Apple が知らせてくる。署名を確かめてから subscriptions 表に反映する。
// App Store Connect の「App Store サーバー通知」に、本番とサンドボックスの両方でこの URL を入れる（docs/store/iap-setup.md）
import { appleRow, JwsError, keepsStripe, staleApple, verifyAppleJws, type AppleTx } from "../_shared/apple_iap.ts";
import { admin } from "../_shared/plus.ts";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("method", { status: 405 });
  let payload: { notificationType?: string; subtype?: string; data?: { signedTransactionInfo?: string; signedRenewalInfo?: string } };
  try {
    const b = await req.json();
    payload = await verifyAppleJws(String(b?.signedPayload ?? "")) as typeof payload;
  } catch (e) {
    console.error("通知の署名を確かめられません", e instanceof JwsError ? e.message : e);
    return new Response("bad signature", { status: 400 });
  }
  try {
    const sti = payload.data?.signedTransactionInfo;
    if (!sti) return new Response("ok");   // TEST の通知など、購入の記録がないもの
    const tx = await verifyAppleJws(sti) as AppleTx;
    let grace = 0;
    if (payload.data?.signedRenewalInfo) {
      const ri = await verifyAppleJws(payload.data.signedRenewalInfo) as { gracePeriodExpiresDate?: number };
      grace = ri.gracePeriodExpiresDate ?? 0;
    }
    // 誰の購入か：前に書いた同じ購入の行か、アプリが付けた appAccountToken（＝申し込んだときにログイン中だった人の ID）から探す
    //   行を先に見る：アカウントを作り直した人は、行が新しいアカウントに付いていて、appAccountToken は消えたアカウントのまま（plus-apple）
    let uid: string | null = null;
    if (tx.originalTransactionId) {
      const { data, error } = await admin.from("subscriptions").select("user_id").eq("provider", "apple").eq("provider_subscription", tx.originalTransactionId).limit(1);
      if (error) throw error;
      uid = data?.[0]?.user_id ?? null;
    }
    if (!uid && tx.appAccountToken && UUID.test(tx.appAccountToken)) uid = tx.appAccountToken.toLowerCase();
    if (!uid) { console.log("持ち主の分からない通知", payload.notificationType); return new Response("ok"); }
    const r = appleRow({ ...tx, appAccountToken: undefined }, uid, { graceUntil: grace });
    if ("reason" in r) { console.error("この通知は使えません", r.reason); return new Response("ok"); }
    const { data: cur } = await admin.from("subscriptions").select("provider, status, current_period_end, provider_subscription, updated_at").eq("user_id", uid).maybeSingle();
    if (keepsStripe(cur) || staleApple(cur, r.row, tx)) return new Response("ok");
    const { error } = await admin.from("subscriptions").upsert(r.row);
    if (error) {
      if (String(error.code) === "23503") return new Response("ok");   // アカウントを削除した人
      throw error;
    }
    return new Response("ok");
  } catch (e) {
    console.error(e);
    return new Response("error", { status: 500 });   // Apple があとで送り直してくれる
  }
});
