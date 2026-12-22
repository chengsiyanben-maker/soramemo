// 開いた画面・使った機能の日ごとの回数（移行232・12/22）
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const files = fs.readdirSync(dir).filter(f => f.endsWith('.sql')).sort();
const mine = files.find(f => f.endsWith('_usage_features.sql'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)?.slice(0, 400)); if (!ok) bad++; };
check('移行がある', !!mine);
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select coalesce(nullif(current_setting('request.jwt.claims', true), '')::jsonb, '{}'::jsonb) $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;
-- pg_cron の代わり
create extension if not exists plpgsql; create schema cron;
create table cron.job (jobid serial primary key, jobname text unique, schedule text, command text);
create function cron.schedule(n text, s text, c text) returns bigint language sql as $$
  insert into cron.job (jobname, schedule, command) values (n, s, c) on conflict (jobname) do update set schedule = excluded.schedule, command = excluded.command returning jobid::bigint $$;
create function cron.unschedule(n text) returns boolean language sql as $$ delete from cron.job where jobname = n returning true $$;`);
// pg_extension に pg_cron がある環境のふり：移行は pg_extension を見るので、見えないときは cron の登録をあとで直接確かめる
for (const f of files) await db.exec(fs.readFileSync(dir + f, 'utf8'));

const J = (days, hm) => `((((now() at time zone 'Asia/Tokyo')::date - ${days})::timestamp + time '${hm}') at time zone 'Asia/Tokyo')`;
const U = '00000000-0000-0000-0000-0000000000a1', ADM = '00000000-0000-0000-0000-0000000000ad';
const q = async (s) => (await db.query(s)).rows;
await db.exec(`insert into auth.users (id, email) values ('${U}', 'u@x'), ('${ADM}', 'a@x'); insert into ops.admins values ('${ADM}');`);
const cols = (await q(`select string_agg(column_name, ',' order by ordinal_position) c from information_schema.columns where table_schema = 'ops' and table_name = 'usage_feature_daily'`))[0].c;
check('列は day・app・kind・key・n・sessions だけ（利用者ID・session・位置なし）', cols === 'day,app,kind,key,n,sessions', cols);

// 版 1.0 のアプリが送る便名・近い空港は保存しない
await db.query(`select public.log_events('oldapp000001', 'ios', '2026.10', '[{"e":"fcand_pick","p":"NH053"},{"e":"zk_near","p":"HND"},{"e":"share","p":"stamp"}]'::jsonb)`);
const kept = await q(`select event, prop from ops.usage_events order by event`);
check('便名と近い空港の中身を捨て、ほかはそのまま', JSON.stringify(kept) === JSON.stringify([{ event: 'fcand_pick', prop: null }, { event: 'share', prop: 'stamp' }, { event: 'zk_near', prop: null }]), kept);
await db.exec(`delete from ops.usage_events`);

const add = (t, s, p, e, prop) => db.query(`insert into ops.usage_events (created_at, session, platform, event, prop) values (${t}, $1, $2, $3, $4)`, [s, p, e, prop]);
await add(J(1, '00:00'), 's1aaaaaaaa', 'ios_app', 'open', 'rally'); await add(J(1, '10:00'), 's1aaaaaaaa', 'ios_app', 'screen', 'tab_home');
await add(J(1, '10:01'), 's1aaaaaaaa', 'ios_app', 'screen', 'tab_home'); await add(J(1, '10:02'), 's1aaaaaaaa', 'ios_app', 'share', 'stamp');
await add(J(1, '23:59:59'), 's2aaaaaaaa', 'ios', 'screen', 'tab_home'); await add(J(1, '12:00'), 's2aaaaaaaa', null, 'ops_ap', 'HND');
await add(J(0, '00:00'), 's3aaaaaaaa', 'ios_app', 'screen', 'gps'); await add(J(3, '09:00'), 's4aaaaaaaa', 'ios_app', 'screen', 'tab_home'); await add(J(3, '09:00'), 's4aaaaaaaa', 'ios_app', 'screen', '35.69,139.98');
const before = (await q(`select count(*)::int n from ops.usage_events`))[0].n;
const f1 = (await q(`select ops.usage_feature_fill(5) n`))[0].n; await q(`select ops.usage_feature_build((now() at time zone 'Asia/Tokyo')::date - 1)`);
check('毎晩の処理：2日＋古い5日', f1 === 7 && (await q(`select count(*)::int n from ops.usage_feature_runs`))[0].n === 7, f1);
check('元の表は減らない', (await q(`select count(*)::int n from ops.usage_events`))[0].n === before);
const rows = (await q(`select app, kind, key, n, sessions s from ops.usage_feature_daily where day = (now() at time zone 'Asia/Tokyo')::date - 1`)).map((r) => [r.app ? 'app' : 'web', r.kind, r.key, r.n, r.s].join('|')).sort();
check('アプリとブラウザ・画面と機能に分かれ、2回作っても二重にならない（きょうの0時は入らない）', JSON.stringify(rows) === JSON.stringify([
  'app|detail|share:stamp|1|1', 'app|feature|share|1|1', 'app|screen|tab_home|2|1', 'app|total||1|1', 'web|feature|ops_ap|1|1', 'web|screen|tab_home|1|1', 'web|total||0|1'].sort()), rows);
check('数や座標のような中身は画面の名前に数えない', (await q(`select count(*)::int n from ops.usage_feature_daily where key ~ '[0-9]{2}'`))[0].n === 0);
await db.exec(`insert into ops.usage_events (created_at, session, platform, event, prop) select ${J(2, '08:00')}, 'junk' || i, 'other', 'screen', 'x' || i from generate_series(1, 500) i`);
await q(`select ops.usage_feature_build((now() at time zone 'Asia/Tokyo')::date - 2)`);
check('でたらめな名前は種類ごとに300まで', (await q(`select count(*)::int n from ops.usage_feature_daily where day = (now() at time zone 'Asia/Tokyo')::date - 2 and kind = 'screen'`))[0].n === 300);

const asU = async (uid, aal, s) => { await db.exec(`select set_config('request.jwt.claim.sub', '${uid}', false); select set_config('request.jwt.claims', '${JSON.stringify({ sub: uid, aal })}', false);`); try { return (await db.query(s)).rows[0].r; } catch (x) { return x.message; } };
const out = await asU(ADM, 'aal2', `select public.admin_usage_features(1) r`), home = out.items.find((x) => x.kind === 'screen' && x.key === 'tab_home');
check('1日分：起動の数', out.days.length === 1 && out.days[0].app === 1 && out.days[0].web === 1 && out.days[0].made === true, out.days);
check('1日分：画面の回数と起動', home.app_n === 2 && home.app_s === 1 && home.web_n === 1 && home.app_prev === 0, home);
const o2 = await asU(ADM, 'aal2', `select public.admin_usage_features(2) r`);
check('前の同じ長さの期間（3・4日前）', o2.items.find((x) => x.kind === 'screen' && x.key === 'tab_home').app_prev === 1);
check('session の値は返さない', !/s[1-4]aaaaaaaa/.test(JSON.stringify(out)));
check('運営者でなければ断る', /admin only/.test(await asU(U, 'aal2', `select public.admin_usage_features(7) r`)));
check('2段階認証の前の運営者も断る', /admin only/.test(await asU(ADM, 'aal1', `select public.admin_usage_features(7) r`)));
const p = (await q(`select has_function_privilege('anon', 'public.admin_usage_features(integer)', 'execute') a, has_function_privilege('authenticated', 'public.admin_usage_features(integer)', 'execute') u,
  has_function_privilege('authenticated', 'ops.usage_feature_build(date)', 'execute') b, has_function_privilege('anon', 'ops.usage_feature_fill(integer)', 'execute') f, has_function_privilege('anon', 'public.log_events(text,text,text,jsonb)', 'execute') l,
  has_table_privilege('authenticated', 'ops.usage_feature_daily', 'select') t, (select relrowsecurity from pg_class where oid = 'ops.usage_feature_daily'::regclass) rls`))[0];
check('権限と RLS', !p.a && p.u && !p.b && !p.f && p.l && !p.t && p.rls, p);
check('毎晩の処理に上限2分・ロック待ち5秒', /cron\.schedule\('usage-feature-daily', '47 18 \* \* \*', \$job\$ set statement_timeout = '2min'; set lock_timeout = '5s';/.test(fs.readFileSync(dir + mine, 'utf8')));
console.log(bad ? `NG ${bad}` : 'すべて OK'); process.exit(bad ? 1 : 0);
