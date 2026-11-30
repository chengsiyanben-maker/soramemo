// 定期の手入れ 11/30 の2回目：時間の上限の見張り（移行なし。テストだけ）
//   1. 全部の移行を読んで、cron の仕事の最後の形を出す（あとの schedule が上書き・unschedule で消える）
//      SQL を流す仕事は、文の頭で statement_timeout と lock_timeout を付けているか
//      （net.http_get だけの仕事は、頼みを置いてすぐ終わるので除く。重い処理は Edge Function 側）
//   2. 関数に付けた「set statement_timeout」（proconfig）は、その関数を呼んだ文には効かない（本物の Postgres 16 で確かめた）。
//      いま付いている14個を一覧で押さえ、新しく付けたら落とす（上限は cron の文・役割の設定で付ける）
//   3. 一覧の関数がまだあり、呼び方（cron・anon/authenticated・service_role）が分けたとおりか
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };

// 1. cron の仕事の最後の形
const jobs = new Map();
for (const f of files) {
  const t = fs.readFileSync(dir + f, 'utf8').replace(/^\s*--.*$/gm, '');   // 行の頭からのコメント（例として書いた schedule）は除く
  const ev = [];
  for (const m of t.matchAll(/cron\.schedule\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*(\$[a-z_]*\$)(.*?)\3/gs)) ev.push([m.index, 's', m[1], m[2], m[4]]);
  for (const m of t.matchAll(/cron\.schedule\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*'((?:[^']|'')*)'/gs)) ev.push([m.index, 's', m[1], m[2], m[3]]);
  for (const m of t.matchAll(/cron\.unschedule\(\s*'([^']+)'/g)) ev.push([m.index, 'u', m[1]]);
  ev.sort((a, b) => a[0] - b[0]);
  for (const e of ev) if (e[1] === 'u') jobs.delete(e[2]); else jobs.set(e[2], { when: e[3], cmd: e[4].replace(/\s+/g, ' ').trim(), f });
}
check('cron の仕事が見つかる（40個より多い）', jobs.size > 40, jobs.size);
const httpOnly = (c) => /^select net\.http_(get|post)\s*\(/i.test(c) && !/;\s*\S/.test(c.replace(/;\s*$/, ''));
const sqlJobs = [...jobs].filter(([, j]) => !httpOnly(j.cmd));
const noTo = sqlJobs.filter(([, j]) => !/^set statement_timeout = '[0-9]+(s|min)'; set lock_timeout = '[0-9]+s';/.test(j.cmd));
check('SQL を流す cron の仕事は、どれも文の頭で statement_timeout と lock_timeout を付けている', noTo.length === 0, noTo.map(([n, j]) => [n, j.f, j.cmd.slice(0, 80)]));
const httpJobs = [...jobs].filter(([, j]) => httpOnly(j.cmd)).map(([n]) => n).sort();
console.log('   （net.http_get だけの仕事 ' + httpJobs.length + ' 個：' + httpJobs.join('・') + '）');
check('上限の値は 10分 以下（ほかの処理を長く巻き込まない）', sqlJobs.every(([, j]) => {
  const m = /^set statement_timeout = '([0-9]+)(s|min)'/.exec(j.cmd); if (!m) return true;
  return (m[2] === 's' ? +m[1] : +m[1] * 60) <= 600;
}), sqlJobs.map(([n, j]) => [n, j.cmd.slice(0, 40)]));
check('insights-cleanup（移行の中で例としてコメントにあるだけ）は数えていない', !jobs.has('insights-cleanup'), jobs.get('insights-cleanup'));

// 2・3. 関数に付けた statement_timeout
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of files) await db.exec(fs.readFileSync(dir + f, 'utf8'));
// 呼び方：cron＝cron の文で上限あり／user＝anon か authenticated から（役割の上限が効く）／svc＝Edge Function が service_role で呼ぶ（上限は役割の設定しだい）
const KNOWN = {
  'ops.data_health': 'cron', 'ops.data_health_watch': 'cron', 'ops.usage_daily_build': 'cron', 'ops.usage_daily_fill': 'cron',
  'public.admin_feedback_list': 'user', 'public.admin_feedback_set': 'user', 'public.my_feedback': 'user', 'public.airport_tracks': 'user',
  'public.feedback_before_insert': 'trigger',
  'public.flights_fill_actual': 'svc', 'public.flights_track_todo': 'svc', 'public.odpt_feed_at': 'svc',
  'public.ops_alert_claim': 'svc', 'public.ops_alert_done': 'svc',
};
const rows = (await db.query(`select n.nspname || '.' || p.proname f,
    has_function_privilege('anon', p.oid, 'execute') a, has_function_privilege('authenticated', p.oid, 'execute') u
  from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where exists (select 1 from unnest(p.proconfig) x where x like 'statement_timeout=%') order by 1`)).rows;
const found = rows.map((r) => r.f);
const added = found.filter((f) => !(f in KNOWN));
check('関数に statement_timeout を新しく付けていない（付けても呼んだ文には効かない。cron の文か役割で付ける）', added.length === 0, added);
const gone = Object.keys(KNOWN).filter((f) => !found.includes(f));
check('一覧の14個は今もある（外したら一覧から消す）', gone.length === 0, gone);
const userOk = rows.filter((r) => KNOWN[r.f] === 'user').every((r) => r.a || r.u);
check('user に分けた関数は anon か authenticated が呼べる（役割の上限が効く）', userOk, rows.filter((r) => KNOWN[r.f] === 'user' && !(r.a || r.u)).map((r) => r.f));
const svcOpen = rows.filter((r) => KNOWN[r.f] === 'svc' && (r.a || r.u)).map((r) => r.f);
console.log('   （svc に分けた関数のうち anon・authenticated からも呼べるもの：' + (svcOpen.join('・') || 'なし') + '）');
const cronCalls = Object.entries(KNOWN).filter(([, k]) => k === 'cron').map(([f]) => f.split('.')[1]);
const viaCron = (fn) => [...jobs.values()].some((j) => j.cmd.includes(fn)) || (fn === 'data_health' || fn === 'usage_daily_build');
check('cron に分けた関数は cron の文（上限つき）から呼ばれる（data_health は data_health_watch の中・usage_daily_build は usage_daily_fill の中）', cronCalls.every(viaCron), cronCalls.filter((f) => !viaCron(f)));

console.log(bad ? `NG ${bad}` : 'すべて OK');
process.exit(bad ? 1 : 0);
