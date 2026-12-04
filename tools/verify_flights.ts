// 毎晩の照合（運航確認）。GitHub の定期実行から動かす。
//   deno run --node-modules-dir=none --allow-net --allow-env --allow-read tools/verify_flights.ts
// 必要な環境変数：SUPABASE_URL、SUPABASE_SERVICE_ROLE_KEY だけ
// 照合は全機の記録（reg_legs。adsb.lol・ODbL）で行う。12/4 に OpenSky をやめたので、OpenSky の鍵は要らない
import { createClient } from "npm:@supabase/supabase-js@2.117.2";
import { runVerification } from "../supabase/functions/_shared/verify_job.ts";
import { makeDeps } from "../supabase/functions/_shared/verify_io.ts";

const missing = ["SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"].filter((k) => !Deno.env.get(k));
if (missing.length) { console.error("設定が足りません：" + missing.join("・")); Deno.exit(1); }

const admin = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
const sum = await runVerification(makeDeps(admin));
console.log("照合の結果", JSON.stringify(sum));
// 1件も読めなかった（全部がエラー）ときは、失敗として知らせる
if (sum.checked > 0 && sum.errors === sum.checked) { console.error("全機の記録を読めませんでした"); Deno.exit(1); }
