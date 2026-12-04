// 定期の手入れ 12/3：機体の1週間 reg_week を速くした形（移行215・maint/2026-12-03）
//   1 flight_no_forms：便名のありうる書き方をすべて返す（どれも直すと元の便名・数字は4けたまで・正しくない形は空）
//   2 答えが前（移行214）と同じ：生の便名に JL0103・JL103 の両方が混ざった作り物のデータで、機体×期間ごとに区間の集まりとまとめを比べる
//   3 毎日の記録・時刻表は主キーの2番目の列（flight）でも絞る・突き合わせの元は1回だけ作る（materialized）
//   4 権限は前と同じ（anon・authenticated・pm_reader が呼べ、public には出さない）・新しい索引を作らない・関数に時間の上限を付けない
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create role pm_reader nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const FILE = '20261203000215_reg_week_fast.sql';
const files = fs.readdirSync(dir).sort();
for (const f of files) if (f < FILE) await db.exec(fs.readFileSync(dir + f, 'utf8'));

let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };

// 前の形（移行214）を reg_week_old として残しておく
const old = fs.readFileSync(dir + '20261130000214_reg_week.sql', 'utf8');
const oldFn = old.slice(old.indexOf('create or replace function public.reg_week('), old.indexOf('revoke all on function')).replace('public.reg_week(', 'public.reg_week_old(');
await db.exec(oldFn);

// 作り物のデータ：20日×2社×120便。生の便名は4けたの形（JL0103）とそのままの形（JL103）を混ぜる
await db.exec(`
insert into public.flight_history (svc_date, flight, dep, arr, std, sta, atd, ata, atd_src, ata_src, dep_delay, arr_delay, reg, type, also, cancelled)
select d, case when (n + extract(day from d)::int) % 2 = 0 then c || lpad(n::text, 4, '0') else c || n::text end,
       ap[1 + (n % 6)], ap[1 + ((n + 2) % 6)],
       (d + time '06:00' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', (d + time '07:30' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo',
       (d + time '06:05' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', (d + time '07:41' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo',
       case when n % 5 = 0 then 'adsb' else 'odpt' end, 'odpt', 5, 11 + n % 9,
       case when n % 3 = 0 then 'JA' || (800 + n % 6)::text || c end, 'B738',
       case when n % 4 = 0 then array['NH' || lpad((n + 3000)::text, 4, '0')] else '{}' end, n % 17 = 0
  from generate_series(1, 19) k, lateral (select (now() at time zone 'Asia/Tokyo')::date - k as d) dd,
       generate_series(1, 120) n, unnest(array['JL', 'NH']) c,
       (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a;
insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, source, atd)
select d, case when n % 2 = 0 then c || lpad(n::text, 4, '0') else c || n::text end, ap[1 + (n % 6)], ap[1 + ((n + 2) % 6)],
       (d + time '06:00' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', (d + time '07:30' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', 'test',
       case when n % 3 = 0 then (d + time '06:03' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo' end
  from generate_series(0, 1) k, lateral (select (now() at time zone 'Asia/Tokyo')::date - k as d) dd,
       generate_series(1, 120) n, unnest(array['JL', 'NH']) c,
       (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a
on conflict do nothing;
-- 全機の記録：ODPT の会社（JAL・ANA）と ODPT にない会社（SKY）。時刻は便の定刻の近く、ずれたものも混ぜる
insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr)
select 'JA' || (800 + n % 6)::text || c, case c when 'JL' then 'JAL' when 'NH' then 'ANA' else 'SKY' end || n::text, d, 'B738',
       (d + time '06:04' + (n * 7 % 900 + case when n % 7 = 0 then 300 else 0 end) * interval '1 minute') at time zone 'Asia/Tokyo',
       (d + time '07:40' + (n * 7 % 900 + case when n % 7 = 0 then 300 else 0 end) * interval '1 minute') at time zone 'Asia/Tokyo',
       ap[1 + (n % 6)], case when n % 11 = 0 then null else ap[1 + ((n + 2) % 6)] end
  from generate_series(0, 20) k, lateral (select (now() at time zone 'Asia/Tokyo')::date - k as d) dd,
       generate_series(1, 120) n, unnest(array['JL', 'NH', 'BC']) c,
       (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a
 where n % 3 = 0 or c = 'BC'
on conflict do nothing;
insert into public.foreign_usual (callsign, iata, dep_here, dow, mins, n, spread, last_day)
select 'SKY' || n::text, ap[1 + ((n + 2) % 6)], 0, -1, 460 + n % 30, 12, 5, (now() at time zone 'Asia/Tokyo')::date - 2
  from generate_series(1, 120) n, (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a
on conflict do nothing;
`);

// 1 flight_no_forms は移行215 を流してから
await db.exec(fs.readFileSync(dir + FILE, 'utf8'));
for (const f of files) if (f > FILE) await db.exec(fs.readFileSync(dir + f, 'utf8'));
const forms = async (s) => (await db.query(`select public.flight_no_forms($1) f`, [s])).rows[0].f;
check('JL103 → JL103・JL0103', JSON.stringify(await forms('JL103')) === '["JL103","JL0103"]', await forms('JL103'));
check('jl0103（小文字・4けた）からも同じ', JSON.stringify(await forms(' jl0103 ')) === '["JL103","JL0103"]', await forms(' jl0103 '));
check('NH3 → 4つ（NH3・NH03・NH003・NH0003）', JSON.stringify(await forms('NH3')) === '["NH3","NH03","NH003","NH0003"]', await forms('NH3'));
check('7G1234（4けた）はそのまま1つ・JL12A（後ろの字）は3つ', JSON.stringify(await forms('7G1234')) === '["7G1234"]' && JSON.stringify(await forms('JL12A')) === '["JL12A","JL012A","JL0012A"]', [await forms('7G1234'), await forms('JL12A')]);
check('正しくない形と null は空', (await forms('bad')).length === 0 && (await forms(null)).length === 0 && (await forms('JL12345')).length === 0, [await forms('bad'), await forms(null), await forms('JL12345')]);
const rt = (await db.query(`select count(*)::int n, count(*) filter (where not (public.flight_no_norm(x) = public.flight_no_norm(s.f) and x ~ '^[A-Z0-9]{2}[0-9]{1,4}[A-Z]?$'))::int ng
  from (select distinct flight f from public.flight_history union select distinct flight from public.flight_schedule) s, unnest(public.flight_no_forms(s.f)) x`)).rows[0];
check('表のどの便名でも、並べた書き方はすべて直すと同じ便名で、表の check に合う', rt.n > 0 && rt.ng === 0, rt);
const cover = (await db.query(`select count(*)::int ng from (select distinct flight f from public.flight_history) s where not (s.f = any(public.flight_no_forms(public.flight_no_norm(s.f))))`)).rows[0].ng;
check('直した便名から並べた書き方に、元の生の便名がかならず入る（取りこぼさない）', cover === 0, cover);

// 2 前の形と同じ答え
const canon = (j) => JSON.stringify({ ...j, legs: undefined }) + '|' + (j.legs || []).map(x => JSON.stringify(x)).sort().join('|');
let diff = [], legsN = 0, odptN = 0;
const regs = [];
for (const c of ['JL', 'NH', 'BC']) for (let i = 0; i < 6; i++) regs.push('JA' + (800 + i) + c);
regs.push('JA0000', 'ja800jl', "x'; --", null);
for (const r of regs) for (const n of [1, 7, 31]) {
  const a = (await db.query(`select public.reg_week_old($1, $2) r`, [r, n])).rows[0].r;
  const b = (await db.query(`select public.reg_week($1, $2) r`, [r, n])).rows[0].r;
  if (canon(a) !== canon(b)) diff.push(r + ':' + n);
  legsN += (b.legs || []).length; odptN += (b.legs || []).filter(x => x.kind === 'odpt').length;
}
check(`前の形（移行214）と同じ答え（${regs.length}機×1・7・31日）`, diff.length === 0, diff);
check('比べた中に ODPT の便に結んだ区間・結べない区間・ODPT にない会社の区間がある（空の比べ合いでない）', legsN > 500 && odptN > 100, { legsN, odptN });
const kinds = (await db.query(`select array_agg(distinct x->>'kind' order by x->>'kind') k from unnest(array['JA800JL', 'JA803NH', 'JA801BC']) r, jsonb_array_elements(public.reg_week(r, 31)->'legs') x`)).rows[0].k;
check('kind は odpt・nomatch・no_odpt の3つとも出る', JSON.stringify(kinds) === '["no_odpt","nomatch","odpt"]', kinds);

// 3 読み方
const src = fs.readFileSync(dir + FILE, 'utf8');
const body = src.split('as $$').find(s => s.includes('with p as')).split('$$;')[0];
check('毎日の記録・時刻表は flight = any(便名の書き方) でも絞る（2か所）', (body.match(/\.flight = any\(array\(select x from want, unnest\(public\.flight_no_forms\(want\.fn\)\) x\)\)/g) || []).length === 2, null);
check('前の「直した便名が同じ」の条件も残す（結ぶ便を変えない）', (body.match(/public\.flight_no_norm\((h|f)\.flight\) in \(select fn from want\)/g) || []).length === 2, null);
check('突き合わせの元 od は materialized（区間ごとに読み直さない）', /\bod as materialized \(/.test(body), null);
const q = body.replaceAll('p_reg', '$1::text').replaceAll('p_days', '$2::int');
await db.exec(`set enable_seqscan = off; set plan_cache_mode = force_generic_plan; prepare rw2(text, int) as ${q}`);
const plan = (await db.query(`explain execute rw2('JA800JL', 7)`)).rows.map(r => r['QUERY PLAN']).join('\n');
await db.exec('deallocate rw2; reset plan_cache_mode; reset enable_seqscan');
const seqs = [...plan.matchAll(/Seq Scan on (\w+)/g)].map(m => m[1]).filter(t => t !== 'airline_codes');
check('大きい表を全部読みしない', seqs.length === 0, seqs);
const flightCond = /Index Cond:[^\n]*svc_date[^\n]*flight = ANY/.test(plan);
check('主キーの索引の条件に svc_date と flight の両方が入る', flightCond, plan.split('\n').filter(l => /Index Cond|Scan on flight_(history|schedule)/.test(l)));

// 4 権限・索引・上限
const ex = (await db.query(`select r, has_function_privilege(r, 'public.reg_week(text, int)', 'execute') ok from unnest(array['anon', 'authenticated', 'pm_reader']) r`)).rows;
check('anon・authenticated・pm_reader が呼べる', ex.every(x => x.ok), ex);
const pub = (await db.query(`select exists (select 1 from aclexplode((select proacl from pg_proc where oid = 'public.reg_week(text, int)'::regprocedure)) a where a.grantee = 0) p`)).rows[0].p;
check('public（だれでも）には出さない', pub === false, pub);
const sd = (await db.query(`select prosecdef, proconfig, provolatile from pg_proc where oid = 'public.reg_week(text, int)'::regprocedure`)).rows[0];
check('作った人の権限で動き、search_path を固定・stable のまま', sd.prosecdef && (sd.proconfig || []).some(x => x === 'search_path=public') && sd.provolatile === 's', sd);
const ff = (await db.query(`select provolatile, prosecdef, proconfig from pg_proc where oid = 'public.flight_no_forms(text)'::regprocedure`)).rows[0];
check('flight_no_forms は immutable・作った人の権限では動かない', ff.provolatile === 'i' && !ff.prosecdef && !ff.proconfig, ff);
await db.exec('set role anon');
let anonOk = null; try { anonOk = (await db.query(`select public.reg_week('JA800JL') r`)).rows[0].r.legs.length; } catch (e) { anonOk = e.message; }
await db.exec('reset role');
check('anon で呼んでも読める', typeof anonOk === 'number' && anonOk > 0, anonOk);
check('移行215 は索引・表・RLS・時間の上限を変えない', !/create\s+(unique\s+)?index|alter\s+table|create\s+table|policy|statement_timeout/i.test(src.replace(/--[^\n]*/g, '')), null);

console.log(bad ? `NG ${bad}` : 'すべて OK');
process.exit(bad ? 1 : 0);
