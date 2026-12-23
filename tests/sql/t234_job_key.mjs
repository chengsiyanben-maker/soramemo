// 定期の仕事の合言葉と、記録の入口の上限（移行 job_key）
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const files = fs.readdirSync(dir).filter(f => f.endsWith('.sql')).sort();
const mine = files.find(f => f.endsWith('_job_key.sql')), sql = fs.readFileSync(dir + mine, 'utf8');
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)?.slice(0, 400)); if (!ok) bad++; };
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select null::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select '{}'::jsonb $$;
grant usage on schema public, auth to anon, authenticated, service_role;
alter default privileges in schema public grant all on functions to anon, authenticated, service_role;
create schema cron;
create table cron.job (jobid serial primary key, jobname text unique, schedule text, command text);
create function cron.schedule(n text, s text, c text) returns bigint language sql as $$
  insert into cron.job (jobname, schedule, command) values (n, s, c) on conflict (jobname) do update set schedule = excluded.schedule, command = excluded.command returning jobid::bigint $$;
create function cron.unschedule(n text) returns boolean language sql as $$ delete from cron.job where jobname = n returning true $$;`);
for (const f of files) if (f !== mine) await db.exec(fs.readFileSync(dir + f, 'utf8'));

// 移行に書いてある、関数を呼ぶ仕事を全部（pg_cron のない環境では登録されないので、文から取り出す。同じ名前は後のものが勝つ）
const jobs = new Map();
for (const f of files) if (f !== mine) for (const m of fs.readFileSync(dir + f, 'utf8').matchAll(/cron\.schedule\('([^']+)',\s*'([^']+)',\s*\$job\$([\s\S]*?)\$job\$/g)) jobs.set(m[1], [m[2], m[3]]);
const fnJobs = [...jobs].filter(([, v]) => v[1].includes('/functions/v1/'));
check('関数を呼ぶ仕事が見つかる', fnJobs.length >= 14, fnJobs.map(j => j[0]));
await db.exec(`delete from cron.job`);
for (const [n, [s, c]] of fnJobs) await db.query(`select cron.schedule($1, $2, $3)`, [n, s, c]);
await db.exec(`select cron.schedule('other', '1 * * * *', 'select 1')`);

await db.exec(sql);
const key = (await db.query(`select key from ops.job_key`)).rows[0].key;
check('合言葉は64文字', /^[0-9a-f]{64}$/.test(key));
const after = (await db.query(`select * from cron.job order by jobname`)).rows;
check('どの仕事にも見出しが付き、時刻と宛先はそのまま', after.filter(j => j.jobname !== 'other').every(j => {
  const [s, c] = jobs.get(j.jobname); return j.schedule === s && j.command.replace(/ops\.job_headers\(('[^']*'::jsonb)\)/g, '$1') === c && j.command.includes('ops.job_headers('); }), after);
check('ほかの仕事は変えない・合言葉そのものは仕事の文に入らない', after.find(j => j.jobname === 'other').command === 'select 1' && !after.some(j => j.command.includes(key)));

// 付け直した文を、代わりの net.http_get で本当に流す
await db.exec(`create schema net; create table net.log (url text, headers jsonb);
create function net.http_get(url text, headers jsonb default '{}', timeout_milliseconds integer default 1) returns bigint language sql as $$ insert into net.log values (url, headers); select 1::bigint $$;`);
for (const j of after) if (j.jobname !== 'other') await db.exec(j.command);
const log = (await db.query(`select * from net.log`)).rows;
check('流すと、合言葉と元の見出しの両方が付く', log.length >= fnJobs.length && log.every(r => r.headers['x-job-key'] === key && /^soramemo/.test(r.headers['User-Agent'])), log[0]);
await db.exec(sql);
check('2回流しても同じ', (await db.query(`select key from ops.job_key`)).rows[0].key === key && JSON.stringify((await db.query(`select * from cron.job order by jobname`)).rows) === JSON.stringify(after));

const as = async (role, q) => { await db.exec(`set role ${role}`); try { return (await db.query(q)).rows[0].r; } catch (e) { return 'ERR ' + e.message; } finally { await db.exec('reset role'); } };
check('service_role は確かめられる', await as('service_role', `select public.job_key_ok('${key}') r`) === true && await as('service_role', `select public.job_key_ok('${'0'.repeat(64)}') r`) === false);
for (const r of ['anon', 'authenticated']) check(`${r} は確かめる関数も見出しも使えない`, /^ERR/.test(await as(r, `select public.job_key_ok('${key}') r`)) && /^ERR/.test(await as(r, `select ops.job_headers('{}') r`)));

await db.exec(`select cron.schedule('odd', '1 * * * *', $c$ select net.http_get('https://x/functions/v1/flight-watch') $c$)`);
let stopped = false; try { await db.exec(sql); } catch { stopped = true; }
check('差し替えられない形の仕事があれば止まる', stopped);

// 記録の上限
const ev = JSON.stringify([{ e: 'open', p: 'rally' }, { e: 'share', p: 'x' }]);
check('ふだんの記録は入る', await as('anon', `select public.log_events('abcdefgh1', 'ios', '1', '${ev}'::jsonb) r`) === 2);
check('1日の数え方は行数', (await db.query(`select n from ops.rate_limits where key = 'ev:day'`)).rows[0].n === 2);
await db.exec(`update ops.rate_limits set n = 999999 where key = 'ev:day'`);
check('1日の上限を超える分は捨て、起動ごとの行も作らない', await as('anon', `select public.log_events('abcdefgh2', 'ios', '1', '${ev}'::jsonb) r`) === 0 && (await db.query(`select count(*)::int n from ops.rate_limits where key = 'ev:abcdefgh2'`)).rows[0].n === 0);
await as('anon', `select public.log_error('abcdefgh1', 'ios', '1', 'js', 'm', null) r`);
check('エラーの記録も入る', (await db.query(`select count(*)::int n from ops.client_errors`)).rows[0].n === 1);
console.log(bad ? `NG ${bad}件` : '全部OK'); process.exit(bad ? 1 : 0);
