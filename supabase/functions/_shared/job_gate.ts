// 定期の仕事（pg_cron）だけが呼ぶ関数の入口。見出し x-job-key をデータベースの合言葉（移行 job_key）と比べる
//   使い方：const no = await jobGate(req, admin); if (no) return no;
//   一度確かめた合言葉は、この入れ物が生きている間だけ覚える（仕事のたびにデータベースへ聞かない）
type Rpc = { rpc: (fn: string, args: Record<string, unknown>) => PromiseLike<{ data: unknown; error: unknown }> };

const known = new Set<string>();
export const KEY_RE = /^[0-9a-f]{64}$/;

export async function jobGate(req: Request, admin: Rpc): Promise<Response | null> {
  const given = req.headers.get("x-job-key") ?? "";
  const no = () => new Response(JSON.stringify({ error: "forbidden" }), { status: 403, headers: { "Content-Type": "application/json" } });
  if (!KEY_RE.test(given)) return no();
  if (known.has(given)) return null;
  const { data, error } = await admin.rpc("job_key_ok", { p_key: given });
  if (error) { console.error("job_gate: rpc failed"); return no(); }   // 確かめられないときは通さない
  if (data !== true) return no();
  known.add(given);
  return null;
}
