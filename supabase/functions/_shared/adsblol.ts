// adsb.lol・adsb.im に問い合わせるときの名乗りと鍵（11/21・12/5 に鍵の使い方を変えた）。
//   adsb.lol の返事（11/6）：鍵があると自分の枠になる（共有の IP は 429 になりやすい）・User-Agent で名乗る・Retry-After を守る。
//   12/5 本人 OK：届いた鍵（adhoc）の上限は 30秒20回・1分120回・1時間300回・1日1,000回。空港のまわりの取得（/v2/lat/lon/dist。
//   約360回/時）は収まらないので鍵なしのまま。鍵は便名の問い合わせ（/v2/callsign：乗る便・出発時の塗装機）だけに付ける。
//   鍵は Supabase の秘密の設定 ADSBLOL_LOOKUP_KEY に本人が入れる（コードに書かない）。なければ今までどおり鍵なしで動く。
//   前の名前 ADSBLOL_API_KEY は読まない（入っていたら警告だけ。全部の問い合わせに付くと上限をすぐ超えるため）。
//   上限の手前（30秒18・1分100・1時間280・1日900回）を超えたら、その回は鍵なしで問い合わせる（数えるのはデータベースの関数 adsblol_lookup_take）。
//   ヘッダーの名前は ADSBLOL_KEY_HEADER で変えられる（既定 "api-auth"）。鍵は api.adsb.lol にだけ付ける（adsb.im は別の運営なので付けない）。
export const CONTACT = "https://soramemo.jp/";

type Env = (k: string) => string | undefined;
const denoEnv: Env = (k) => { try { return Deno.env.get(k); } catch { return undefined; } };

// 例：soramemo (airport-traffic; https://soramemo.jp/)
export function userAgent(tag: string): string {
  return `soramemo (${tag}; ${CONTACT})`;
}

let warned = false;
function warnOldKey(env: Env) {
  if (warned || !(env("ADSBLOL_API_KEY") ?? "").trim()) return;
  warned = true;
  console.warn("ADSBLOL_API_KEY は使いません（便名の問い合わせの鍵は ADSBLOL_LOOKUP_KEY に入れてください）");
}

// api.adsb.lol 向けのヘッダー（名乗りだけ。空港のまわりの取得など、鍵を付けない問い合わせ）
export function adsbLolHeaders(tag: string, env: Env = denoEnv): Record<string, string> {
  warnOldKey(env);
  return { "User-Agent": userAgent(tag) };
}

// 便名の問い合わせの鍵（なければ空）
export function lookupKey(env: Env = denoEnv): string {
  return (env("ADSBLOL_LOOKUP_KEY") ?? "").trim();
}

// 上限の手前（adsb.lol の adhoc の上限より少し下）。データベースの adsblol_lookup_take と同じ値
export const LOOKUP_LIMITS = { "30s": 18, "1min": 100, "1h": 280, "1day": 900 } as const;

// 便名の問い合わせ（/v2/callsign）のヘッダー。鍵があり、take() が「まだ上限の手前」と答えたときだけ鍵を付ける。
//   take はデータベースで1回数える関数（失敗したら false＝鍵なし。上限を超えないほうに倒す）。鍵がなければ take は呼ばない。
export async function adsbLolLookupHeaders(tag: string, take: () => Promise<boolean>, env: Env = denoEnv): Promise<{ headers: Record<string, string>; keyed: boolean }> {
  const headers = adsbLolHeaders(tag, env);
  const key = lookupKey(env);
  if (!key) return { headers, keyed: false };
  let ok = false;
  try { ok = (await take()) === true; } catch { ok = false; }
  if (!ok) return { headers, keyed: false };
  const name = (env("ADSBLOL_KEY_HEADER") ?? "").trim();
  headers[/^[A-Za-z0-9-]{1,64}$/.test(name) ? name : "api-auth"] = key;
  return { headers, keyed: true };
}

// supabase の rpc で数える take（Edge Function から）
// deno-lint-ignore no-explicit-any
export function lookupTake(admin: { rpc: (fn: string, args?: any) => PromiseLike<{ data: unknown; error: unknown }> }): () => Promise<boolean> {
  return async () => {
    const { data, error } = await admin.rpc("adsblol_lookup_take");
    if (error) { console.log("adsblol_lookup_take", error); return false; }
    return data === true;
  };
}

// adsb.im（経路の routeset）向け：名乗りだけ
export function adsbImHeaders(tag: string): Record<string, string> {
  return { "Content-Type": "application/json", "User-Agent": userAgent(tag) };
}

// 429・420 を受けたあと、次に問い合わせてよい時刻（Retry-After の秒。なければ既定、長すぎるときは上限）
export function backoffUntil(now: number, retryAfter: string | null, defMs = 30_000, maxMs = 300_000): number {
  const s = Number(retryAfter);
  const ms = retryAfter != null && retryAfter.trim() !== "" && Number.isFinite(s) && s >= 0 ? s * 1000 : defMs;
  return now + Math.min(maxMs, Math.round(ms));
}
