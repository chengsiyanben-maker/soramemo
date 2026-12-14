// 出発の時刻表（チェックイン #317）のための案内板の足し（移行217・12/4）
//   作り物の時刻表（t133 と同じ作り方）にゲートと運航の状況を入れて、
//   1. 足した項目（next の gate・next_dep の boarding・dep_today・arr_today）を除けば、前（移行196）の答えと全部同じ
//   2. gate は flight_schedule の dep_gate（出発）・arr_gate（到着）
//   3. boarding は 状況が Boarding・FinalCall・GateClosed で、まだ出発していない便だけ true（出発済み・ほかの状況・空は false）
//   4. dep_today・arr_today は、今日（日本時間）の定刻の出発・到着の数（欠航も入れる・p_kind で絞る）を表から直接数えたものと同じ
//   5. 権限・形は前のまま（anon・authenticated が呼べる・public には許さない・関数は1つ）・もう一度流しても同じ
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
const mine = files.find((f) => f.endsWith('_board_dep_gate.sql'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)?.slice(0, 600)); if (!ok) bad++; };
const q = async (sql) => (await db.query(sql)).rows;
const q1 = async (sql) => Object.values((await db.query(sql)).rows[0] ?? {})[0];
check('移行がある', !!mine, mine);

for (const f of files) { if (f === mine) break; await db.exec(fs.readFileSync(dir + f, 'utf8')); }
const prev = await q1(`select pg_get_functiondef('public.airport_board(text, text)'::regprocedure)`);
await db.exec(prev.replace(/public\.airport_board\(/, 'public.airport_board_old('));
await db.exec(fs.readFileSync(dir + mine, 'utf8'));
for (const f of files.slice(files.indexOf(mine) + 1)) await db.exec(fs.readFileSync(dir + f, 'utf8'));

// 作り物の時刻表：5空港＋海外（ICN）、今から 8日7時間前〜約4日後（今日の終わりまでの便も入る）
await db.exec(`
insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, aircraft, source)
select ((t at time zone 'Asia/Tokyo')::date), 'JL' || (100 + i), d, a, t, t + interval '95 minutes', case when i % 3 = 0 then '763' end, 'ODPT'
from (select i, now() - interval '8 days 7 hours' + (i * interval '4 minutes 7 seconds') as t,
             (array['HND','ITM','CTS','FUK','OKA','HND','HND'])[1 + i % 7] as d,
             (array['ITM','HND','HND','HND','HND','CTS','ICN','FUK','OKA'])[1 + (i * 7) % 9] as a
      from generate_series(1, 4300) i) s where d <> a;
update public.flight_schedule set
  etd = case when id % 4 = 0 then std + ((id % 50) * interval '1 minute') end,
  eta = case when id % 5 <> 0 then sta + ((id % 40) * interval '1 minute') end,
  atd = case when std < now() - interval '30 minutes' and id % 6 <> 0 then std + ((id % 33) * interval '1 minute') end,
  ata = case when sta < now() - interval '10 minutes' and id % 7 <> 0 then sta + ((id % 29) * interval '1 minute') end,
  dep_status = case when id % 23 = 0 then 'Cancelled' when id % 11 = 0 then '遅延' when id % 5 = 1 then 'Boarding' when id % 5 = 2 then 'FinalCall'
                    when id % 5 = 3 then 'GateClosed' when id % 5 = 4 then 'OnTime' end,
  arr_status = case when id % 31 = 0 then 'cancelled' end,
  dep_gate = case when id % 3 <> 0 then (id % 70)::text end,
  arr_gate = case when id % 4 <> 0 then (id % 60 + 1)::text || 'A' end;
insert into public.flight_watch (schedule_id, state)
select id, case id % 3
  when 0 then jsonb_build_object('phase', 'air', 'takeoff_at', extract(epoch from std + interval '12 minutes') * 1000, 'takeoff_est', false, 'eta', extract(epoch from sta + interval '9 minutes') * 1000)
  when 1 then jsonb_build_object('phase', 'landed', 'takeoff_at', extract(epoch from std + interval '15 minutes') * 1000, 'takeoff_est', true,
                                 'landed_at', extract(epoch from sta + interval '4 minutes') * 1000, 'landed_iata', arr)
  else jsonb_build_object('phase', 'landed', 'landed_at', extract(epoch from sta) * 1000, 'landed_iata', 'XXX') end
from public.flight_schedule where id % 2 = 0;
insert into public.eta_calib (iata, taxi_out, n_out) values ('HND', 17.5, 40) on conflict (iata) do update set taxi_out = excluded.taxi_out;
analyze public.flight_schedule; analyze public.flight_watch;`);

const strip = (b) => { const { dep_today, arr_today, ...r } = b;
  return { ...r, next_arr: r.next_arr.map(({ gate, note, ...x }) => x), next_dep: r.next_dep.map(({ gate, boarding, note, gate_prev, ...x }) => x) }; };   // note・gate_prev は移行225（12/14）で足した
const pairs = [];
for (const ap of ['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX', 'ICN']) for (const k of ['all', 'intl', 'dom']) pairs.push([ap, k]);
await db.exec('begin');
let same = 0; const diff = []; const boards = {};
for (const [ap, k] of pairs) {
  const a = JSON.parse(await q1(`select public.airport_board_old('${ap}', '${k}')::text`));
  const b = JSON.parse(await q1(`select public.airport_board('${ap}', '${k}')::text`));
  boards[ap + k] = b;
  if (JSON.stringify(strip(b)) === JSON.stringify(a) && !('dep_today' in a) && !('gate' in (a.next_dep[0] ?? {}))) same++; else diff.push([ap, k]);
}
// 1
check('7空港 × 3通り（21通り）で、足した項目を除けば前と全部同じ答え', same === pairs.length, diff);
const H = boards.HNDall;
check('羽田の next_dep・next_arr に便がある（空ばかりで比べていない）', H.next_dep.length >= 5 && H.next_arr.length >= 5, [H.next_dep.length, H.next_arr.length]);

// 2・3
const rows = await q(`select flight, to_char(std at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') std, to_char(sta at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS') sta,
  dep, arr, dep_gate, arr_gate, dep_status, atd is not null gone from public.flight_schedule where dep = 'HND' or arr = 'HND'`);
const key = (fl, t) => fl + '|' + String(t).slice(0, 19);
const byDep = new Map(rows.filter((r) => r.dep === 'HND').map((r) => [key(r.flight, r.std), r]));
const byArr = new Map(rows.filter((r) => r.arr === 'HND').map((r) => [key(r.flight, r.sta), r]));
const isoUtc = (t) => new Date(t).toISOString().slice(0, 19);
const dg = H.next_dep.map((x) => [x, byDep.get(key(x.flight, isoUtc(x.sched)))]);
check('出発の gate は dep_gate（ないときは null）', dg.every(([x, r]) => r && (x.gate ?? null) === (r.dep_gate ?? null)), dg.find(([x, r]) => !r || (x.gate ?? null) !== (r.dep_gate ?? null)));
const ag = H.next_arr.map((x) => [x, byArr.get(key(x.flight, isoUtc(x.sched)))]);
check('到着の gate は arr_gate', ag.every(([x, r]) => r && (x.gate ?? null) === (r.arr_gate ?? null)), ag.find(([x, r]) => !r || (x.gate ?? null) !== (r.arr_gate ?? null)));
check('ゲートのある便とない便の両方で確かめた', dg.some(([x]) => x.gate) && dg.some(([x]) => !x.gate), null);
const want = (r) => !r.gone && /boarding|finalcall|gateclose/i.test(r.dep_status ?? '');
check('boarding は 搭乗・最終案内・ゲート締め切りで、まだ出発していない便だけ true', dg.every(([x, r]) => x.boarding === want(r)), dg.filter(([x, r]) => x.boarding !== want(r)).map(([x, r]) => [x.flight, x.boarding, r.dep_status, r.gone]));
const allDep = Object.values(boards).flatMap((b) => b.next_dep);
check('boarding の true と false の両方で確かめた（出発済みの Boarding も含む）', allDep.some((x) => x.boarding === true) && allDep.some((x) => x.boarding === false), null);
check('到着の便に boarding は付けない', Object.values(boards).every((b) => b.next_arr.every((x) => !('boarding' in x))), null);

// 4
const cnt = await q(`with t as (select ((now() at time zone 'Asia/Tokyo')::date::timestamp at time zone 'Asia/Tokyo') t0)
  select ap, k,
   (select count(*)::int from public.flight_schedule f, t where f.dep = ap and f.std >= t.t0 and f.std < t.t0 + interval '1 day'
      and (k = 'all' or (k = 'intl') = (f.arr = 'ICN'))) d,
   (select count(*)::int from public.flight_schedule f, t where f.arr = ap and f.sta >= t.t0 and f.sta < t.t0 + interval '1 day'
      and (k = 'all' or (k = 'intl') = (f.dep = 'ICN'))) a
  from unnest(array['HND','ITM','CTS','FUK','OKA','KIX','ICN']) ap, unnest(array['all','intl','dom']) k`);
const ng4 = cnt.filter((c) => boards[c.ap + c.k].dep_today !== c.d || boards[c.ap + c.k].arr_today !== c.a);
check('dep_today・arr_today は今日の定刻の出発・到着の数（21通り）', ng4.length === 0, ng4.map((c) => [c.ap, c.k, c.d, c.a, boards[c.ap + c.k].dep_today, boards[c.ap + c.k].arr_today]));
check('羽田の今日の数は 0 でない・国内線＋国際線＝全部', H.dep_today > 0 && H.arr_today > 0 && boards.HNDintl.dep_today + boards.HNDdom.dep_today === H.dep_today, [H.dep_today, H.arr_today]);
const canc = await q1(`select count(*)::int from public.flight_schedule, (select ((now() at time zone 'Asia/Tokyo')::date::timestamp at time zone 'Asia/Tokyo') t0) t
  where dep = 'HND' and std >= t.t0 and std < t.t0 + interval '1 day' and dep_status ~* 'cancel'`);
check('今日の出発の数には欠航も入っている（作り物に今日の欠航がある）', canc > 0, canc);
await db.exec('commit');

// 5
const priv = await q(`select r, has_function_privilege(r, 'public.airport_board(text, text)', 'execute') e from unnest(array['anon','authenticated']) r`);
check('anon・authenticated が呼べる（前と同じ）', priv.every((x) => x.e === true), priv);
check('public には許していない', await q1(`select count(*)::int from information_schema.routine_privileges where routine_name = 'airport_board' and grantee = 'PUBLIC'`) === 0, null);
const fn = await q(`select p.provolatile v, p.prosecdef s, array_to_string(p.proconfig, ',') c from pg_proc p where p.oid = 'public.airport_board(text, text)'::regprocedure`);
check('stable・security definer・search_path は public（前と同じ）', fn[0].v === 's' && fn[0].s === true && fn[0].c === 'search_path=public', fn);
check('関数は1つだけ', await q1(`select count(*)::int from pg_proc where proname = 'airport_board' and pronamespace = 'public'::regnamespace`) === 1, null);
const anonRes = await (async () => { await db.exec(`set role anon`); try { return JSON.parse(await q1(`select public.airport_board('HND')::text`)); } finally { await db.exec(`reset role`); } })();
check('anon で呼んでも dep_today と gate が返る', Number.isInteger(anonRes.dep_today) && anonRes.next_dep.every((x) => 'gate' in x && 'boarding' in x), Object.keys(anonRes));
await db.exec(fs.readFileSync(dir + mine, 'utf8'));
check('もう一度流しても同じ（関数は1つ・dep_today を返す）', await q1(`select count(*)::int from pg_proc where proname = 'airport_board' and pronamespace = 'public'::regnamespace`) === 1
  && Number.isInteger(JSON.parse(await q1(`select public.airport_board('HND')::text`)).dep_today), null);
check('移行のあと lock_timeout は元に戻る', (await q1(`show lock_timeout`)) === '0', await q1(`show lock_timeout`));

console.log(bad ? `NG ${bad}` : 'NG 0'); process.exit(bad ? 1 : 0);
