// POST /functions/v1/pw-login  body: { email, password }
// iPhone のアプリの中でパスワードでログインするための入口（12/15 本人「パスワードも入れるか」「1.0で」）。
//   アプリの中ではロボット除け（Turnstile）が動かないので、Supabase の signInWithPassword を直に呼べない（CAPTCHA が要る）。
//   ここで service_role を付けて Supabase Auth の /token?grant_type=password を呼ぶ（管理者の呼び出しは CAPTCHA を求められない）。
//   返ってきたアクセス用・更新用の札をそのまま返し、アプリは setSession で入る。
//   ロボット除けの代わりに回数を絞る：同じメールに15分で8回・同じ接続元に15分で30回まで。
//   パスワードが違う・登録がない・パスワード未設定は、どれも同じ invalid_credentials で返す（登録の有無を漏らさない）。
import { CORS, json, rateOk } from "../_shared/plus.ts";

const URL_ = Deno.env.get("SUPABASE_URL")!;
const KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const sha = async (t: string) =>
  [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t)))].map((b) => b.toString(16).padStart(2, "0")).join("");

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return json({ error: "POSTのみ" }, 405);
  let body: { email?: unknown; password?: unknown } = {};
  try { body = await req.json(); } catch { /* 空のまま */ }
  const email = typeof body.email === "string" ? body.email.trim().toLowerCase() : "";
  const password = typeof body.password === "string" ? body.password : "";
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || email.length > 254 || !password || password.length > 72) return json({ error: "invalid_credentials" }, 400);
  const ip = (req.headers.get("x-forwarded-for") ?? "").split(",")[0].trim() || "unknown";
  if (!(await rateOk("pw-login:ip:" + (await sha(ip)).slice(0, 32), 30, 900))) return json({ error: "too_many" }, 429);
  if (!(await rateOk("pw-login:e:" + (await sha(email)).slice(0, 32), 8, 900))) return json({ error: "too_many" }, 429);
  try {
    const r = await fetch(`${URL_}/auth/v1/token?grant_type=password`, {
      method: "POST",
      headers: { apikey: KEY, Authorization: `Bearer ${KEY}`, "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    const d = await r.json().catch(() => ({}));
    if (r.ok && d.access_token && d.refresh_token) return json({ access_token: d.access_token, refresh_token: d.refresh_token });
    const code = String(d.error_code ?? d.code ?? d.error ?? "");
    if (r.status === 400 && /invalid_credentials|invalid_grant/.test(code)) return json({ error: "invalid_credentials" }, 400);
    if (r.status === 429) return json({ error: "too_many" }, 429);
    console.error("pw-login", r.status, code);
    return json({ error: "failed" }, 502);
  } catch (e) {
    console.error("pw-login", (e as { name?: string })?.name ?? "error");
    return json({ error: "failed" }, 500);
  }
});
