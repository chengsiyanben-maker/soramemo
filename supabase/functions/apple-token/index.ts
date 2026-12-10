// POST /functions/v1/apple-token  body: { code: "Apple の authorization code" }
// Apple でサインインした直後にアプリが呼ぶ。code を Apple の refresh token に引き換えて apple_tokens に置く（退会のときの取り消し用）。
// ログインしている本人だけ・Apple の連携がある人だけ。鍵がまだないときは何もしないで ok を返す（サインインはこれがなくても済んでいる）
import { admin, CORS, json, rateOk, userFrom } from "../_shared/plus.ts";
import { APPLE_READY, exchangeCode } from "../_shared/apple.ts";

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ error: "POSTのみ" }, 405);
  const user = await userFrom(req);
  if (!user) return json({ error: "ログインしてください。" }, 401);
  if (!(user.identities ?? []).some((i) => i.provider === "apple")) return json({ error: "Apple の連携がありません。" }, 400);
  if (!(await rateOk("apple-token:" + user.id, 10, 3600))) return json({ error: "too_many" }, 429);
  let body: { code?: unknown } = {};
  try { body = await req.json(); } catch { /* 空のまま */ }
  const code = typeof body.code === "string" ? body.code : "";
  if (!/^[A-Za-z0-9._-]{10,500}$/.test(code)) return json({ error: "bad_code" }, 400);
  if (!APPLE_READY) return json({ ok: true, stored: false });
  try {
    const rt = await exchangeCode(code);
    if (!rt) return json({ ok: true, stored: false });
    const { error } = await admin.from("apple_tokens").upsert({ user_id: user.id, refresh_token: rt, updated_at: new Date().toISOString() });
    if (error) throw error;
    return json({ ok: true, stored: true });
  } catch (e) {
    console.error("apple-token", (e as { code?: string })?.code ?? "error");
    return json({ error: "failed" }, 500);
  }
});
