// 週の点検を pm_reader で流す（移行213・maint/2026-11-30）
//   1 関数の形と権限：作った人の権限で動く・search_path 固定・実行できるのは pm_reader だけ
//   2 cron・置き場・遅い文がないデータベースでも動く（全機の航跡の前の日の行だけ）
//   3 cron：回数・失敗・時間・記録のない処理も0で出る。命令の文は返さず、失敗の文の ID・メール・長い数字は伏せる
//   4 置き場：バケットごとの数と大きさ・この期間に足した分（ファイルの名前は返さない）
//   5 遅い文：select などだけ・設定や役割を変える文と、合言葉の言葉を含む文は出さない
//   6 pm_reader になって read only の取引で3本の問い合わせ（weekly_tables・weekly_jobs・cold_day_size）が流れる
//   7 作った人の権限で動く public の関数のうち、pm_reader が呼べて anon が呼べないものは pm_maint_week だけ
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
import { checkSql, MAX_ROWS } from '../../tools/pm_query.mjs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of fs.readdirSync(dir).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));

let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const asReader = async (sql) => {
  await db.exec('set role pm_reader');
  try {
    await db.exec('begin transaction isolation level repeatable read read only');
    try { return (await db.query(sql)).rows; } finally { await db.exec('rollback'); }
  } finally { await db.exec('reset role'); }
};

// 1. 形と権限
const fn = (await db.query(`select p.prosecdef, p.proconfig, p.provolatile
  from pg_proc p where p.oid = 'public.pm_maint_week(int)'::regprocedure`)).rows[0];
check('pm_maint_week：作った人の権限で動き、search_path を固定・stable', fn?.prosecdef && (fn.proconfig || []).some(c => /^search_path=pg_catalog, ?public$/.test(c)) && fn.provolatile === 's', fn);
const ex = (await db.query(`select r, has_function_privilege(r, 'public.pm_maint_week(int)', 'execute') can_week,
    has_function_privilege(r, 'public.pm_mask(text)', 'execute') can_mask
  from unnest(array['pm_reader', 'anon', 'authenticated']) r`)).rows;
const exm = Object.fromEntries(ex.map(x => [x.r, x]));
check('実行できるのは pm_reader だけ（anon・authenticated は不可）', exm.pm_reader.can_week && !exm.anon.can_week && !exm.authenticated.can_week, ex);
check('伏せる関数 pm_mask はだれにも直接は出さない', ex.every(x => !x.can_mask), ex);
const pub = (await db.query(`select exists (select 1 from aclexplode((select proacl from pg_proc where oid = 'public.pm_maint_week(int)'::regprocedure)) a where a.grantee = 0) p`)).rows[0].p;
check('public（だれでも）に実行の権限がない', pub === false, pub);

// 2. cron・置き場・遅い文がないとき
await db.exec(`insert into public.airport_tracks_all (iata, day, callsign, at, dep_here, pts) values
  ('HND', (now() at time zone 'Asia/Tokyo')::date - 1, 'JAL101', now() - interval '1 day', 1, repeat('a', 300)),
  ('HND', (now() at time zone 'Asia/Tokyo')::date - 1, 'ANA12',  now() - interval '1 day', 0, repeat('b', 900)),
  ('ITM', (now() at time zone 'Asia/Tokyo')::date - 1, 'JAL102', now() - interval '1 day', 0, 'cc'),
  ('HND', (now() at time zone 'Asia/Tokyo')::date - 3, 'JAL103', now() - interval '3 day', 1, 'dd')`);
let rows = await asReader(`select * from public.pm_maint_week(8)`);
check('cron・置き場・遅い文がなくても動き、全機の航跡の前の日の行だけ返す', rows.length === 1 && rows[0].kind === 'cold_day', rows);
const cd = rows[0];
check('cold_day：前の日の3行・2空港・最長の点の字数 900・大きさは点の大きさ＋行の分', Number(cd?.n) === 3 && /airports=2/.test(cd.note) && /max_pts=900/.test(cd.note) && Number(cd.size_b) >= 3 * 64, cd);

// 3〜5. 本物に似せた cron・置き場・遅い文を作る
await db.exec(`create schema cron;
create table cron.job (jobid serial primary key, jobname text, schedule text, command text, active boolean default true);
create table cron.job_run_details (runid serial primary key, jobid int, status text, return_message text, start_time timestamptz, end_time timestamptz);
insert into cron.job (jobname, schedule, command) values
  ('daily-archive', '50 19 * * *', $c$select net.http_post('https://x.supabase.co/functions/v1/daily-archive', headers := '{"Authorization":"Bearer sk_live_himitsu"}')$c$),
  ('rwy-learn', '10 19 * * *', 'select 1'),
  (null, '* * * * *', 'select 2');
insert into cron.job_run_details (jobid, status, return_message, start_time, end_time) values
  (1, 'succeeded', '1 row', now() - interval '2 days', now() - interval '2 days' + interval '2 seconds'),
  (1, 'succeeded', '1 row', now() - interval '1 days', now() - interval '1 days' + interval '4 seconds'),
  (1, 'failed', 'ERROR: duplicate key (user_id)=(00000000-0000-0000-0000-0000000000c1) taro@example.com tel 09012345678', now() - interval '3 hours', now() - interval '3 hours' + interval '30 seconds'),
  (2, 'succeeded', 'ok', now() - interval '20 days', now() - interval '20 days' + interval '1 second');
create schema storage;
create table storage.objects (id serial primary key, bucket_id text, name text, owner uuid, metadata jsonb, created_at timestamptz);
insert into storage.objects (bucket_id, name, metadata, created_at) values
  ('cold', 'tracks/2026-10-01/HND.json.gz', '{"size": 1000}', now() - interval '30 days'),
  ('cold', 'tracks/2026-11-28/HND.json.gz', '{"size": 2500}', now() - interval '2 days'),
  ('photos', 'u/00000000-0000-0000-0000-0000000000c1/a.jpg', '{"size": 700}', now() - interval '1 days');
create schema if not exists extensions;
create table extensions.pg_stat_statements (dbid oid, query text, calls bigint, temp_blks_written bigint, mean_exec_time float8, max_exec_time float8, total_exec_time float8, rows bigint);
insert into extensions.pg_stat_statements select (select oid from pg_database where datname = current_database()), q, c, t, m, x, tot, 1 from (values
  ('select * from public.airport_board($1, $2)', 5000, 0, 12.6, 900.0, 62500.0),
  ('  WITH a AS (select 1) select * from a', 10, 3, 1.0, 2.0, 10.0),
  ($$alter role pm_reader login password 'Abcdef123456'$$, 1, 0, 1.0, 1.0, 99999.0),
  ($$select set_config('request.jwt', 'Bearer abc', true)$$, 100, 0, 1.0, 1.0, 88888.0),
  ('vacuum public.track_points', 1, 0, 9.0, 9.0, 77777.0)
) v(q, c, t, m, x, tot);`);
rows = await asReader(`select * from public.pm_maint_week(8)`);
const by = (k) => rows.filter(r => r.kind === k);
const cr = Object.fromEntries(by('cron').map(r => [r.name, r]));
check('cron：3つの処理が出る（名前のない処理は job番号）', Object.keys(cr).sort().join(',') === 'daily-archive,job3,rwy-learn', Object.keys(cr));
const da = cr['daily-archive'];
check('cron：daily-archive は3回・失敗1・平均12秒・最長30秒・最後は failed', Number(da?.n) === 3 && Number(da.bad) === 1 && Number(da.avg_ms) === 12000 && Number(da.max_ms) === 30000 && /last=failed/.test(da.note) && /schedule=50 19 \* \* \*/.test(da.note), da);
check('cron：失敗の文の ID・メール・長い数字は伏せる', /err=ERROR: duplicate key \(user_id\)=\(<id>\) <mail> tel <num>/.test(da?.note) && !/c1|taro|0901/.test(da?.note), da?.note);
check('cron：期間（8日）の外の記録は数えず、記録のない処理も回数0で出る', Number(cr['rwy-learn']?.n) === 0 && /last=-/.test(cr['rwy-learn'].note) && Number(cr.job3?.n) === 0, [cr['rwy-learn'], cr.job3]);
check('cron：命令の文（鍵）は返さない', !JSON.stringify(rows).includes('himitsu') && !JSON.stringify(rows).includes('http_post'), null);
const st = Object.fromEntries(by('storage').map(r => [r.name, r]));
check('置き場：バケットごとの数と大きさ・この8日に足した分', Number(st.cold?.n) === 2 && Number(st.cold.size_b) === 3500 && /week_b=2500 week_n=1/.test(st.cold.note) && Number(st.photos?.n) === 1, st);
check('置き場：ファイルの名前・持ち主は返さない', !JSON.stringify(by('storage')).includes('tracks/') && !JSON.stringify(by('storage')).includes('0000000000c1'), by('storage'));
const sm = by('stmt');
check('遅い文：select・with だけが合計の時間の順に出る', sm.length === 2 && /airport_board/.test(sm[0].name) && Number(sm[0].n) === 5000 && Number(sm[0].avg_ms) === 13 && /total_ms=62500/.test(sm[0].note) && /^ ?WITH a AS/.test(sm[1].name), sm);
check('遅い文：役割・設定・掃除の文と、合言葉の言葉を含む文は出さない', !JSON.stringify(sm).match(/password|Abcdef|set_config|vacuum/i), sm);
const r1 = await asReader(`select * from public.pm_maint_week(1)`);
check('期間を1日にすると daily-archive は1回だけ', Number(r1.find(r => r.name === 'daily-archive')?.n) === 1, r1.filter(r => r.kind === 'cron'));
const r99 = await asReader(`select * from public.pm_maint_week(9999)`);
check('期間は31日まで（大きく頼んでも動き、20日前の rwy-learn は数える）', Number(r99.find(r => r.name === 'rwy-learn')?.n) === 1, r99.filter(r => r.kind === 'cron'));

// 遅い文の表の列が違う（古い版）・読めないときは飛ばして1行で知らせる
await db.exec(`alter table extensions.pg_stat_statements rename column mean_exec_time to mean_time`);
const r2 = await asReader(`select * from public.pm_maint_week(8)`);
const un = r2.filter(r => r.kind === 'stmt');
check('遅い文の表が読めないときは「unavailable」の1行だけ（ほかの行は出る）', un.length === 1 && un[0].name === 'unavailable' && r2.some(r => r.kind === 'cron') && r2.some(r => r.kind === 'cold_day'), un);
await db.exec(`alter table extensions.pg_stat_statements rename column mean_time to mean_exec_time`);

// 伏せる関数
const mk = (await db.query(`select public.pm_mask($1) a, public.pm_mask(null) b, public.pm_mask('JL123 便 0900') c`, ['id 0A1B2C3D-0000-0000-0000-00000000ABCD / mail a.b+c@example.co.jp / 1234567'])).rows[0];
check('pm_mask：ID・メール・7けた以上の数字を伏せ、便名や短い数字は残す・null は空', mk.a === 'id <id> / mail <mail> / <num>' && mk.b === '' && mk.c === 'JL123 便 0900', mk);

// 6. 3本の問い合わせを pm_reader で
const qdir = new URL('../../tools/pm-queries/', import.meta.url).pathname;
const runFile = async (name) => {
  const c = checkSql(fs.readFileSync(qdir + name, 'utf8'));
  if (!c.ok) return { why: c.why };
  try { return { rows: await asReader(`select * from (\n${c.sql}\n) pm_q limit ${MAX_ROWS + 1}`) }; } catch (e) { return { why: e.message }; }
};
const wt = await runFile('weekly_tables.sql');
check('weekly_tables：pm_reader で流れ、db の行1つ・表の行が大きい順', wt.rows && wt.rows.filter(r => r.kind === 'db').length === 1 && wt.rows.filter(r => r.kind === 'table').length >= 20
  && wt.rows.some(r => r.name === 'public.airport_tracks_all'), wt.why ?? wt.rows?.slice(0, 3));
check('weekly_tables：利用者の表も名前と大きさ・行数の見込みだけ（中身の列はない）', wt.rows && Object.keys(wt.rows[0]).join(',') === 'kind,name,size_b,rows_est,dead,ins,upd_del,seq,seq_rows,note', wt.rows && Object.keys(wt.rows[0]));
const wj = await runFile('weekly_jobs.sql');
check('weekly_jobs：pm_reader で流れ、cron・置き場・全機の航跡・遅い文が出る（cron が先）', wj.rows && wj.rows[0]?.kind === 'cron' && ['cron', 'storage', 'cold_day', 'stmt'].every(k => wj.rows.some(r => r.kind === k)), wj.why ?? wj.rows);
await db.exec(`insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr) values
  ('JA602J', 'JAL101', (now() at time zone 'Asia/Tokyo')::date - 1, 'B763', now() - interval '1 day', now() - interval '1 day' + interval '1 hour', 'HND', 'ITM'),
  ('JA602J', 'JAL104', (now() at time zone 'Asia/Tokyo')::date - 2, 'B763', now() - interval '2 day', now() - interval '2 day' + interval '1 hour', 'ITM', 'HND');
insert into public.flight_tracks (svc_date, flight, dep, pts) values ((now() at time zone 'Asia/Tokyo')::date - 1, 'JL0101', 'HND', repeat('p', 500));`);
const cs = await runFile('cold_day_size.sql');
const csm = Object.fromEntries((cs.rows || []).map(r => [r.tbl, r]));
check('cold_day_size：pm_reader で流れ、前の日の reg_legs 1行・flight_tracks 1行（最長の点 500）', Number(csm.reg_legs?.rows) === 1 && Number(csm.flight_tracks?.rows) === 1 && csm.flight_tracks.max_pts === 500 && 'flight_history' in csm, cs.why ?? cs.rows);
await db.exec('set enable_seqscan = off');
const plan = (await db.query(`explain ${checkSql(fs.readFileSync(qdir + 'cold_day_size.sql', 'utf8')).sql}`)).rows.map(r => r['QUERY PLAN']).join('\n');
await db.exec('reset enable_seqscan');
check('cold_day_size：大きい表（reg_legs・flight_history・flight_tracks）を全部読みしない', !/Seq Scan on (reg_legs|flight_history|flight_tracks)/.test(plan), plan);

// 7. pm_reader が呼べて anon が呼べない、作った人の権限で動く public の関数
const extra = (await db.query(`select p.oid::regprocedure::text f from pg_proc p
  where p.pronamespace = 'public'::regnamespace and p.prosecdef
    and has_function_privilege('pm_reader', p.oid, 'execute') and not has_function_privilege('anon', p.oid, 'execute') order by 1`)).rows.map(r => r.f);
check('作った人の権限で動く関数で、pm_reader だけが呼べるのは pm_maint_week だけ', JSON.stringify(extra) === '["pm_maint_week(integer)"]', extra);

console.log(bad ? `NG ${bad}` : 'すべて OK');
process.exit(bad ? 1 : 0);
