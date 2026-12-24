// POST /functions/v1/plus-apple { jws } → { plus, until }
// iPhone のアプリで App Store のサブスクリプションを買った（復元した）あと、アプリが購入の記録（Apple の署名つき JWS）を送ってくる。
// Apple の署名を確かめ、ログイン中の人の記録だと分かったら subscriptions 表に書く（is_plus がそのまま使える）
import { appleRow, JwsError, keepsStripe, staleApple, verifyAppleJws, type AppleTx } from "../_shared/apple_iap.ts";
import { admin, CORS, json, rateOk, userFrom } from "../_shared/plus.ts";

// そのアカウントが削除ずみか。確かめられないときは「ある」とみなす（ほかの人の購入を付けない）
async function accountGone(id: string): Promise<boolean> {
  try { const { data, error } = await admin.auth.admin.getUserById(id); return !data?.user && error?.status === 404; } catch { return false; }
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  const user = await userFrom(req);
  if (!user) return json({ error: "ログインしてください。" }, 401);
  if (!(await rateOk("plus-apple:" + user.id, 20, 600))) return json({ error: "短い時間に何度も操作されています。少し待ってから試してください。" }, 429);
  let jws = "";
  try { const b = await req.json(); jws = String(b?.jws ?? ""); } catch (_) { /* 下で断る */ }
  if (!jws || jws.length > 20000) return json({ error: "購入の記録がありません。" }, 400);
  let tx: AppleTx;
  try { tx = await verifyAppleJws(jws) as AppleTx; } catch (e) {
    console.error("購入の記録を確かめられません", e instanceof JwsError ? e.message : e);
    return json({ error: "購入の記録を確かめられませんでした。" }, 400);
  }
  let r = appleRow(tx, user.id);
  if ("reason" in r && r.reason === "account") {
    // 申し込んだアカウントがまだあれば、そちらで使ってもらう。削除ずみなら（App Store の支払いは続いているので）いまのアカウントに付ける
    if (!(await accountGone(tx.appAccountToken!))) return json({ error: "この購入は、申し込んだときのそらメモのアカウントで使えます。そのアカウントでログインしてください。" }, 409);
    r = appleRow({ ...tx, appAccountToken: undefined }, user.id);
  }
  if ("reason" in r) { console.error("この購入は使えません", r.reason); return json({ error: "この購入はそらメモ＋に使えません。" }, 400); }
  try {
    // 同じ購入（originalTransactionId）がほかの人に付いていたら書かない（Apple ID を共有している場合など）
    const { data: other } = await admin.from("subscriptions").select("user_id").eq("provider", "apple").eq("provider_subscription", r.row.provider_subscription).neq("user_id", user.id).limit(1);
    if (other && other.length) return json({ error: "この購入は、ほかのアカウントで使われています。" }, 409);
    const { data: cur } = await admin.from("subscriptions").select("provider, status, current_period_end, provider_subscription, updated_at").eq("user_id", user.id).maybeSingle();
    if (!keepsStripe(cur) && !staleApple(cur, r.row, tx)) {
      const { error } = await admin.from("subscriptions").upsert(r.row);
      if (error) throw error;
    }
    const { data } = await admin.from("subscriptions").select("status, current_period_end").eq("user_id", user.id).maybeSingle();
    const plus = !!data && ["active", "trialing"].includes(data.status) && (!data.current_period_end || Date.parse(data.current_period_end) > Date.now());
    return json({ plus, until: data?.current_period_end ?? null });
  } catch (e) {
    console.error(e);
    return json({ error: "保存できませんでした。少し待ってから「購入を復元」を押してください。" }, 500);
  }
});
