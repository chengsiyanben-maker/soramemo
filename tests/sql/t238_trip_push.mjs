// 先の便の予定と通知（移行238）：便は30便まで・送ってよいかの決まり・権限
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated; alter default privileges in schema public grant execute on functions to anon, authenticated;`);
for (const f of fs.readdirSync(dir).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0; const check = (l, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + l, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const q = async (s, a) => (await db.query(s, a)).rows;
const day = (await q(`select (now() at time zone 'Asia/Tokyo')::date::text d`))[0].d;
const sub = n => q(`insert into public.push_subs (endpoint, p256dh, auth, airports, flights) values ($1, 'k', 'a', '{}', (select array_agg('JL' || g || '@${day}') from generate_series(1, $2::int) g)) returning id`, ['https://push.example/' + n, n]);
const [{ id }] = await sub(30);
check('30便まで申し込める', id > 0);
check('31便は断る', await sub(31).then(() => false, () => true));
const claim = async o => (await q('select * from public.trip_push_claim($1::jsonb)', [JSON.stringify([].concat(o).map(x => ({ sub_id: id, gkey: `JL1@${day}@HND`, svc_date: day, num: 0, first: true, ...x })))])).length;
check('搭乗口：決まっただけなら送らない', await claim({ kind: 'gate', val: '12', first: false }) === 0);
check('搭乗口：変わったら送る', await claim({ kind: 'gate', val: '8' }) === 1);
check('搭乗口：同じ番号は二度送らない', await claim({ kind: 'gate', val: '8' }) === 0);
check('搭乗口：元に戻ったときも送る', await claim({ kind: 'gate', val: '12', first: false }) === 1);
check('前の便の遅れ：はじめて', await claim({ kind: 'inbound', val: 'JL2', num: 25 }) === 1);
check('前の便の遅れ：少しふえただけなら送らない', await claim({ kind: 'inbound', val: 'JL2', num: 50 }) === 0);
check('前の便の遅れ：30分以上ふえたら送る', await claim({ kind: 'inbound', val: 'JL2', num: 55 }) === 1);
check('特別塗装機は1回だけ', await claim({ kind: 'livery', val: 'A' }) === 1 && await claim({ kind: 'livery', val: 'B' }) === 0);
check('ない購読には書かない', await claim({ sub_id: 999999, kind: 'gate', val: '1' }) === 0);
await db.exec(`insert into public.trip_push_log (sub_id, gkey, kind, svc_date, val) values (${id}, 'OLD@x', 'gate', '${day}'::date - 5, '1')`); await claim({ kind: 'gate', val: '12' });
check('古い記録は消す', (await q(`select 1 from public.trip_push_log where gkey = 'OLD@x'`)).length === 0);
for (const r of ['anon', 'authenticated']) {
  check(r + '：表を読めない', !(await q(`select has_table_privilege('${r}', 'public.trip_push_log', 'select') p`))[0].p);
  check(r + '：関数を呼べない', !(await q(`select has_function_privilege('${r}', 'public.trip_push_claim(jsonb)', 'execute') p`))[0].p);
}
await db.exec(`delete from public.push_subs where id = ${id}`);
check('購読を消すと一緒に消える', (await q('select 1 from public.trip_push_log')).length === 0);
console.log(bad ? `NG ${bad}` : 'すべて OK'); process.exit(bad ? 1 : 0);
