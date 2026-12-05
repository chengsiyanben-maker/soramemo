// 海外の塗装機を「出発したとき」に知らせる見張り（移行216・12/4）
//   1. 表2つは RLS 有効・anon/authenticated は読めない書けない・pm_reader は読むだけ・service_role は書ける
//   2. 関数4つは service_role だけ（anon/authenticated は呼べない）
//   3. 候補：見張る会社の、日本に着く便（dep_here=0）で、前の60日に飛んだものだけ
//   4. 行を入れる：同じ日・呼び出し符号は2回目に入らない（前の行のまま）
//   5. 探す時刻：時刻になった行だけ取り、回数を進め、次の時刻は出発の 30・60分後、3回で終わり。取った回数を日ごとに数える
//   6. 上限：1日の回数が上限に届いたら取らない（残りの分だけ取る）
//   7. ふだんの着く時刻を過ぎた行は探さず missed にする
//   8. 結果を書く：notified で登録記号・時刻・出発地の名前を入れたかを残し、次の時刻を消す。知らない結果の名前は書かない
//   9. 行は消えない（結果を書いても残る）
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)?.slice(0, 400)); if (!ok) bad++; };
check('移行がある', files.some((f) => f.endsWith('_livery_depart.sql')));
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select coalesce(nullif(current_setting('request.jwt.claims', true), '')::jsonb, '{}'::jsonb) $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of files) await db.exec(fs.readFileSync(dir + f, 'utf8'));
const q = async (s, p) => (await db.query(s, p)).rows;
const one = async (s, p) => (await q(s, p))[0];

// 1
for (const t of ['livery_depart_watch', 'livery_depart_budget']) {
  const r = await one(`select c.relrowsecurity rls,
      has_table_privilege('anon', 'public.${t}', 'select') a_sel, has_table_privilege('authenticated', 'public.${t}', 'select') u_sel,
      has_table_privilege('anon', 'public.${t}', 'insert') a_ins, has_table_privilege('authenticated', 'public.${t}', 'update') u_upd,
      has_table_privilege('pm_reader', 'public.${t}', 'select') p_sel, has_table_privilege('pm_reader', 'public.${t}', 'insert') p_ins,
      has_table_privilege('service_role', 'public.${t}', 'insert') s_ins
    from pg_class c where c.oid = 'public.${t}'::regclass`);
  check(`${t}：RLS 有効・anon/authenticated は何もできない・pm_reader は読むだけ・service_role は書ける`,
    r.rls && !r.a_sel && !r.u_sel && !r.a_ins && !r.u_upd && r.p_sel && !r.p_ins && r.s_ins, r);
  const pol = await q(`select policyname, roles::text r, cmd from pg_policies where tablename = $1`, [t]);
  check(`${t}：ポリシーは pm_reader の読むだけ1つ`, pol.length === 1 && pol[0].cmd === 'SELECT' && /pm_reader/.test(pol[0].r), pol);
}
// anon で実際に読もうとすると断られる
let denied = false;
try { await db.exec(`set role anon; select * from public.livery_depart_watch;`); } catch { denied = true; } finally { await db.exec('reset role'); }
check('anon で読むと断られる', denied);

// 2
const fns = ['livery_depart_cands(text[])', 'livery_depart_plan(jsonb)', 'livery_depart_due(int, int)', 'livery_depart_mark(date, text, text, text, boolean)'];
for (const f of fns) {
  const r = await one(`select has_function_privilege('anon', 'public.${f}', 'execute') a, has_function_privilege('authenticated', 'public.${f}', 'execute') u,
    has_function_privilege('service_role', 'public.${f}', 'execute') s`);
  check(`${f}：service_role だけ`, !r.a && !r.u && r.s, r);
}

// 3
await db.exec(`insert into public.foreign_usual (callsign, iata, dep_here, dow, mins, n, spread, last_day) values
  ('BAW5', 'HND', 0, -1, 1050, 20, 10, (now() at time zone 'Asia/Tokyo')::date - 1),
  ('BAW5', 'HND', 0, 5, 1060, 5, 10, (now() at time zone 'Asia/Tokyo')::date - 3),
  ('BAW6', 'HND', 1, -1, 120, 20, 10, (now() at time zone 'Asia/Tokyo')::date - 1),
  ('BAW7', 'HND', 0, -1, 400, 20, 10, (now() at time zone 'Asia/Tokyo')::date - 61),
  ('UAL837', 'HND', 0, -1, 900, 20, 10, (now() at time zone 'Asia/Tokyo')::date - 1)`);
const c = await q(`select callsign, dow from public.livery_depart_cands(array['BAW', 'EVA']) order by callsign, dow`);
check('候補：見張る会社の着く便・60日以内だけ（出る便・61日前・ほかの会社は入らない）', JSON.stringify(c) === JSON.stringify([{ callsign: 'BAW5', dow: -1 }, { callsign: 'BAW5', dow: 5 }]), c);

// 4
const row = (cs, minsAgo, arrInMin = 600) => ({ day: '2026-12-04', callsign: cs, dest: 'HND', origin: 'LHR',
  usual_arr: `now+${arrInMin}`, dep_est: `now-${minsAgo}` });
const plan = async (rows) => (await one(`select public.livery_depart_plan((
  select jsonb_agg(jsonb_build_object('day', r->>'day', 'callsign', r->>'callsign', 'dest', r->>'dest', 'origin', r->>'origin',
    'usual_arr', now() + make_interval(mins => (r->>'arr')::int), 'dep_est', now() - make_interval(mins => (r->>'ago')::int),
    'next_at', now() - make_interval(mins => (r->>'ago')::int) + interval '15 min'))
  from jsonb_array_elements($1::jsonb) r)) n`, [JSON.stringify(rows)])).n;
const R = [{ ...row('BAW5'), ago: 20, arr: 600 }, { ...row('EVA198'), ago: 5, arr: 600 }, { ...row('THA640'), ago: 25, arr: 600 }, { ...row('AIC306'), ago: 100, arr: -5 }];
check('行を入れる：4行', (await plan(R)) === 4);
check('同じ日・呼び出し符号の2回目は入らない', (await plan([{ ...row('BAW5'), ago: 0, arr: 900 }])) === 0);

// 5・7
let d = await q(`select callsign, tries from public.livery_depart_due(10, 200) order by callsign`);
const gaps = await q(`select callsign, tries, round(extract(epoch from next_at - dep_est) / 60)::int gap from public.livery_depart_watch where callsign in ('BAW5', 'THA640') order by callsign`);
check('探す時刻になった行だけ（BAW5・THA640。EVA198 はまだ・AIC306 は着く時刻を過ぎた）', d.map((x) => x.callsign).join() === 'BAW5,THA640', d);
check('回数が1になり、次は出発の30分後', d.every((x) => x.tries === 1) && gaps.every((x) => x.tries === 1 && x.gap === 30), [d, gaps]);
const ai = await one(`select result, next_at from public.livery_depart_watch where callsign = 'AIC306'`);
check('着く時刻を過ぎた行は missed・もう探さない', ai.result === 'missed' && ai.next_at === null, ai);
check('日の回数は2', (await one(`select calls from public.livery_depart_budget where day = (now() at time zone 'Asia/Tokyo')::date`)).calls === 2);
check('すぐもう一度呼んでも取らない（次の時刻がまだ）', (await q(`select * from public.livery_depart_due(10, 200)`)).length === 0);
// THA640 を進める（次の時刻が来たことにする）→ 2回目、次は60分後。そのあと3回目 → 次はなし
await db.exec(`update public.livery_depart_watch set next_at = now() - interval '1 min' where callsign = 'THA640'`);
d = await q(`select callsign, tries from public.livery_depart_due(10, 200)`);
const t2 = await one(`select tries, round(extract(epoch from next_at - dep_est) / 60) gap from public.livery_depart_watch where callsign = 'THA640'`);
check('2回目：次は出発の60分後', d.length === 1 && t2.tries === 2 && Number(t2.gap) === 60, [d, t2]);
await db.exec(`update public.livery_depart_watch set next_at = now() - interval '1 min' where callsign = 'THA640'`);
await q(`select * from public.livery_depart_due(10, 200)`);
const t3 = await one(`select tries, next_at from public.livery_depart_watch where callsign = 'THA640'`);
check('3回目のあとは次の時刻なし', t3.tries === 3 && t3.next_at === null, t3);

// 6
await db.exec(`update public.livery_depart_budget set calls = 199; update public.livery_depart_watch set next_at = now() - interval '1 min' where callsign in ('BAW5', 'EVA198')`);
d = await q(`select callsign from public.livery_depart_due(10, 200)`);
check('上限まで残り1回なら1行だけ取る', d.length === 1, d);
check('上限に届いたら取らない', (await q(`select * from public.livery_depart_due(10, 200)`)).length === 0);
check('日の回数は200で止まる', (await one(`select calls from public.livery_depart_budget`)).calls === 200);

// 8・9
await db.exec(`select public.livery_depart_mark('2026-12-04', 'BAW5', 'notified', 'G-YMMU', true)`);
const b = await one(`select result, found_reg, found_at is not null f, origin_named, next_at from public.livery_depart_watch where callsign = 'BAW5'`);
check('notified：登録記号・見つけた時刻・出発地の名前を入れたか・次の時刻なし', b.result === 'notified' && b.found_reg === 'G-YMMU' && b.f && b.origin_named === true && b.next_at === null, b);
await db.exec(`select public.livery_depart_mark('2026-12-04', 'EVA198', 'zzz', null, null)`);
check('知らない結果の名前は書かない', (await one(`select result from public.livery_depart_watch where callsign = 'EVA198'`)).result === null);
check('行は消えない（4行のまま）', (await one(`select count(*)::int n from public.livery_depart_watch`)).n === 4);

console.log(bad ? `NG ${bad}` : 'NG 0');
process.exit(bad ? 1 : 0);
