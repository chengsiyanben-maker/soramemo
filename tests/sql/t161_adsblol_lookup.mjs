// 12/5 PM の指示（本人 OK）：adsb.lol の鍵を便名の問い合わせだけに使う → 移行219 adsblol_lookup_take
//   1. 30秒18・1分100・1時間280・1日900回の手前まで true、どれかが上限なら false
//   2. false のときは何も足さない（鍵を付けなかった回は数えない）・true のときは4つの区切りに1ずつ
//   3. 呼べるのは service_role だけ（public・anon・authenticated は呼べない）・search_path を決めている
//   4. 表・RLS は変えない（ops.rate_limits は前のまま・新しい表なし）
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const FILE = '20261205000219_adsblol_lookup.sql';
const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
for (const f of files) if (f < FILE) await db.exec(fs.readFileSync(dir + f, 'utf8'));
const before = (await db.query(`select count(*)::int n from pg_class c join pg_namespace s on s.oid = c.relnamespace where c.relkind = 'r' and s.nspname in ('public', 'ops', 'co3')`)).rows[0].n;
await db.exec(fs.readFileSync(dir + FILE, 'utf8'));
// この移行の直後に数える（あとの移行で表が増えるのは、この移行のせいではない）
const afterOwn = (await db.query(`select count(*)::int n from pg_class c join pg_namespace s on s.oid = c.relnamespace where c.relkind = 'r' and s.nspname in ('public', 'ops', 'co3')`)).rows[0].n;
for (const f of files) if (f > FILE) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const q1 = async (sql) => Object.values((await db.query(sql)).rows[0] ?? {})[0];
const take = () => q1(`select public.adsblol_lookup_take()`);
const counts = async () => Object.fromEntries((await db.query(`select key, sum(n)::int n from ops.rate_limits where key like 'adsblol-lookup:%' group by key`)).rows.map((r) => [r.key, r.n]));
// 30秒の区切りをまたぐと数え直しになるので、区切りの初めの方で始める
const sec = Number(await q1(`select extract(epoch from now())::numeric % 30`));
if (sec > 20) await new Promise((r) => setTimeout(r, (31 - sec) * 1000));

// 1・2：30秒の上限
const r = []; for (let i = 0; i < 20; i++) r.push(await take());
check('30秒の区切りでは18回まで true、19回目から false', r.slice(0, 18).every((x) => x === true) && r.slice(18).every((x) => x === false), r);
const c1 = await counts();
check('false の回は数えない（4つの区切りとも18）', ['30', '60', '3600', '86400'].every((k) => c1['adsblol-lookup:' + k] === 18), c1);

// 1時間・1日・1分の上限（今の区切りの行を上限の値にして確かめる）
const reset = (k, n) => db.exec(`delete from ops.rate_limits where key like 'adsblol-lookup:%';
  insert into ops.rate_limits (key, bucket, n) values ('adsblol-lookup:${k}', to_timestamp(floor(extract(epoch from now()) / ${k}) * ${k}), ${n})`);
for (const [k, lim] of [['60', 100], ['3600', 280], ['86400', 900]]) {
  await reset(k, lim - 1);
  const a = await take(), b = await take();
  check(`${k}秒の区切りは ${lim} 回の手前まで（${lim}回目 true・${lim + 1}回目 false）`, a === true && b === false, [a, b]);
}
await reset('86400', 900);
const c2 = await counts();
check('1日の上限のあとは、30秒・1分の区切りも増えない', !c2['adsblol-lookup:30'] && !c2['adsblol-lookup:60'], c2);
await db.exec(`insert into ops.rate_limits (key, bucket, n) values ('adsblol-lookup:86400', to_timestamp(floor(extract(epoch from now()) / 86400) * 86400) - interval '1 day', 900)
  on conflict do nothing; delete from ops.rate_limits where key = 'adsblol-lookup:86400' and bucket = to_timestamp(floor(extract(epoch from now()) / 86400) * 86400)`);
check('前の日の区切りが上限でも、今日は true（日ごとに数え直す）', await take() === true, null);

// 3：権限
const priv = (await db.query(`select r, has_function_privilege(r, 'public.adsblol_lookup_take()', 'execute') ok from unnest(array['public', 'anon', 'authenticated', 'service_role']) r`)).rows;
check('呼べるのは service_role だけ', priv.every((p) => p.ok === (p.r === 'service_role')), priv);
const cfg = await q1(`select array_to_string(proconfig, ',') from pg_proc where proname = 'adsblol_lookup_take'`);
check('security definer で search_path を決めている', /search_path=/.test(cfg ?? '') && await q1(`select prosecdef from pg_proc where proname = 'adsblol_lookup_take'`) === true, cfg);
await db.exec(`set role anon`);
let denied = false; try { await take(); } catch { denied = true; }
await db.exec(`reset role`);
check('anon で呼ぶと断られる', denied, null);

// 4：表・RLS
check('新しい表を作っていない', afterOwn === before, [before, afterOwn]);
check('ops は anon・authenticated から見えないまま', await q1(`select has_schema_privilege('anon', 'ops', 'usage') or has_schema_privilege('authenticated', 'ops', 'usage')`) === false, null);

console.log(bad ? `NG ${bad}` : 't161 すべて OK');
process.exit(bad ? 1 : 0);
