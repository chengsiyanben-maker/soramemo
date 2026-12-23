// 回数制限に使う接続元。前に立つ Cloudflare が必ず書き直す cf-connecting-ip を先に見る。
// x-forwarded-for は送る側も書き足せるので、cf-connecting-ip がないときだけ使う。値は保存もログ出しもしない（数えるときはハッシュにする）
export function clientIp(h: Headers): string {
  return (h.get("cf-connecting-ip") ?? "").trim() || (h.get("x-forwarded-for") ?? "").split(",")[0].trim() || "unknown";
}
