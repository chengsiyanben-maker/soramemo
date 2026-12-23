import { assertEquals } from "jsr:@std/assert@1";
import { jobGate } from "../functions/_shared/job_gate.ts";
import { clientIp } from "../functions/_shared/client_ip.ts";

const KEY = "a".repeat(64), OTHER = "b".repeat(64);
const req = (key?: string) => new Request("https://example.com/", key == null ? {} : { headers: { "x-job-key": key } });
const db = (fail = false) => {
  const calls: unknown[] = [];
  return { calls, rpc: (_fn: string, a: Record<string, unknown>) => { calls.push(a.p_key); return Promise.resolve(fail ? { data: null, error: "x" } : { data: a.p_key === KEY, error: null }); } };
};

Deno.test("合言葉がない・形が違うときは、データベースに聞かずに断る", async () => {
  const d = db();
  assertEquals((await jobGate(req(), d))?.status, 403);
  assertEquals((await jobGate(req("x"), d))?.status, 403);
  assertEquals(d.calls.length, 0);
});

Deno.test("違う合言葉・確かめられないときは断る", async () => {
  assertEquals((await jobGate(req(OTHER), db()))?.status, 403);
  assertEquals((await jobGate(req(KEY), db(true)))?.status, 403);
});

Deno.test("合っていれば通し、2回目からは聞かない", async () => {
  const d = db();
  assertEquals(await jobGate(req(KEY), d), null);
  assertEquals(await jobGate(req(KEY), d), null);
  assertEquals(d.calls.length, 1);
});

Deno.test("定期の仕事が呼ぶ関数は、どれも入口で確かめている", async () => {
  const dir = new URL("../functions/", import.meta.url), sql = new URL("../migrations/", import.meta.url), called = new Set<string>();
  for (const f of Deno.readDirSync(sql)) for (const m of Deno.readTextFileSync(new URL(f.name, sql)).matchAll(/url := 'https:[^']*\/functions\/v1\/([a-z0-9-]+)/g)) called.add(m[1]);
  called.delete("verify-flights");   // こちらは CRON_SECRET で守っている
  assertEquals(called.size >= 14, true);
  for (const n of called) assertEquals([n, (await Deno.readTextFile(new URL(`${n}/index.ts`, dir))).includes("await jobGate(req, admin)")], [n, true]);
});

Deno.test("接続元：書き足せない cf-connecting-ip を先に見る", () => {
  assertEquals(clientIp(new Headers({ "cf-connecting-ip": "192.0.2.1", "x-forwarded-for": "198.51.100.9, 192.0.2.1" })), "192.0.2.1");
  assertEquals(clientIp(new Headers({ "x-forwarded-for": "198.51.100.9, 192.0.2.1" })), "198.51.100.9");
  assertEquals(clientIp(new Headers()), "unknown");
});
