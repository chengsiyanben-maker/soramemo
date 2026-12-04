// 12/4 PM から：機体の1週間 reg_week が本番で遅い（移行215 の後も 7日で最大9秒）→ 移行218（data/reg-week-slow）
//   1 答えが移行215 と同じ（便名の書き方が混ざった作り物・時刻表だけの日・結べない区間・ODPT にない会社・区間のない機体）
//   2 毎日の記録・時刻表は、鍵（区間の日の前後1日×便名の書き方）で主キーの先頭2列をどちらも「＝」にして引く。期間の便ぜんぶを読んで便名の一覧と比べない
//   3 権限は前と同じ・表・索引・RLS・時間の上限を変えない
//   4 PM の問い合わせ：1行目が「-- pm:explain」なら explain (analyze, buffers) で流す包み・本番の計画を見る2本（今の形と直す案）
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
import { checkSql, checkName, isExplain, wrapExplain, wrap } from '../../tools/pm_query.mjs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create role pm_reader nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const FILE = '20261204000218_reg_week_keys.sql';
const files = fs.readdirSync(dir).sort();
for (const f of files) if (f < FILE) await db.exec(fs.readFileSync(dir + f, 'utf8'));

let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };

// 前の形（移行215）を reg_week_215 として残す
const f215 = fs.readFileSync(dir + '20261203000215_reg_week_fast.sql', 'utf8');
const fn215 = f215.slice(f215.indexOf('create or replace function public.reg_week('), f215.indexOf('revoke all on function')).replace('public.reg_week(', 'public.reg_week_215(');
await db.exec(fn215);

// 作り物：毎日の記録は前の日まで25日（今日はない＝時刻表から）、生の便名は JL0103 と JL103 を混ぜる。共同運航・欠航・ダイバートも
await db.exec(`
insert into public.flight_history (svc_date, flight, dep, arr, std, sta, atd, ata, atd_src, ata_src, dep_delay, arr_delay, reg, type, also, cancelled, diverted_to)
select d, case when (n + extract(day from d)::int) % 2 = 0 then c || lpad(n::text, 4, '0') else c || n::text end,
       ap[1 + (n % 6)], ap[1 + ((n + 2) % 6)],
       (d + time '06:00' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', (d + time '07:30' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo',
       (d + time '06:05' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', (d + time '07:41' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo',
       case when n % 5 = 0 then 'adsb' else 'odpt' end, 'odpt', 5, 11 + n % 9,
       case when n % 3 = 0 then 'JA' || (800 + n % 6)::text || c end, 'B738',
       case when n % 4 = 0 then array['NH' || lpad((n + 3000)::text, 4, '0')] else '{}' end, n % 17 = 0,
       case when n % 29 = 0 then 'NGO' end
  from generate_series(1, 25) k, lateral (select (now() at time zone 'Asia/Tokyo')::date - k as d) dd,
       generate_series(1, 150) n, unnest(array['JL', 'NH']) c,
       (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a;
insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, source, atd, dep_status)
select d, case when n % 2 = 0 then c || lpad(n::text, 4, '0') else c || n::text end, ap[1 + (n % 6)], ap[1 + ((n + 2) % 6)],
       (d + time '06:00' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', (d + time '07:30' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo', 'test',
       case when n % 3 = 0 then (d + time '06:03' + (n * 7 % 900) * interval '1 minute') at time zone 'Asia/Tokyo' end,
       case when n % 13 = 0 then 'Cancelled' end
  from generate_series(0, 2) k, lateral (select (now() at time zone 'Asia/Tokyo')::date - k as d) dd,
       generate_series(1, 150) n, unnest(array['JL', 'NH']) c,
       (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a
on conflict do nothing;
insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr)
select 'JA' || (800 + n % 6)::text || c, case c when 'JL' then 'JAL' when 'NH' then 'ANA' else 'SKY' end || n::text, d, 'B738',
       (d + time '06:04' + (n * 7 % 900 + case when n % 7 = 0 then 300 when n % 11 = 0 then 1440 else 0 end) * interval '1 minute') at time zone 'Asia/Tokyo',
       (d + time '07:40' + (n * 7 % 900 + case when n % 7 = 0 then 300 when n % 11 = 0 then 1440 else 0 end) * interval '1 minute') at time zone 'Asia/Tokyo',
       case when n % 19 = 0 then null else ap[1 + (n % 6)] end, case when n % 29 = 0 then 'NGO' when n % 23 = 0 then null else ap[1 + ((n + 2) % 6)] end
  from generate_series(0, 31) k, lateral (select (now() at time zone 'Asia/Tokyo')::date - k as d) dd,
       generate_series(1, 150) n, unnest(array['JL', 'NH', 'BC']) c,
       (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a
 where n % 3 = 0 or c = 'BC' or n % 10 = 1
on conflict do nothing;
insert into public.foreign_usual (callsign, iata, dep_here, dow, mins, n, spread, last_day)
select 'SKY' || n::text, ap[1 + ((n + 2) % 6)], 0, -1, 460 + n % 30, 12, 5, (now() at time zone 'Asia/Tokyo')::date - 2
  from generate_series(1, 150) n, (select array['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX'] as ap) a
on conflict do nothing;
analyze;
`);

await db.exec(fs.readFileSync(dir + FILE, 'utf8'));
for (const f of files) if (f > FILE) await db.exec(fs.readFileSync(dir + f, 'utf8'));

// 1 移行215 と同じ答え
const canon = (j) => JSON.stringify({ ...j, legs: undefined }) + '|' + (j.legs || []).map(x => JSON.stringify(x)).sort().join('|');
let diff = [], legsN = 0, odptN = 0, schedN = 0;
const regs = [];
for (const c of ['JL', 'NH', 'BC']) for (let i = 0; i < 6; i++) regs.push('JA' + (800 + i) + c);
regs.push('JA0000', 'ja801nh', ' JA802JL ', "x'; --", '', null);
for (const r of regs) for (const n of [1, 2, 7, 31, 99, null]) {
  const a = (await db.query(`select public.reg_week_215($1, $2) r`, [r, n])).rows[0].r;
  const b = (await db.query(`select public.reg_week($1, $2) r`, [r, n])).rows[0].r;
  if (canon(a) !== canon(b)) diff.push(r + ':' + n);
  legsN += (b.legs || []).length; odptN += (b.legs || []).filter(x => x.kind === 'odpt').length;
  schedN += (b.legs || []).filter(x => x.kind === 'odpt' && x.day === (b.to)).length;
}
check(`移行215 と同じ答え（${regs.length}機×6通りの日数）`, diff.length === 0, diff);
check('比べた中に ODPT の便に結んだ区間・時刻表だけの今日の便がある（空の比べ合いでない）', legsN > 1000 && odptN > 300 && schedN > 10, { legsN, odptN, schedN });
const kinds = (await db.query(`select array_agg(distinct x->>'kind' order by x->>'kind') k from unnest(array['JA800JL', 'JA803NH', 'JA801BC']) r, jsonb_array_elements(public.reg_week(r, 31)->'legs') x`)).rows[0].k;
check('kind は odpt・nomatch・no_odpt の3つとも出る', JSON.stringify(kinds) === '["no_odpt","nomatch","odpt"]', kinds);
const none = (await db.query(`select public.reg_week('JA0000', 7) r`)).rows[0].r;
check('区間のない機体は legs が空・まとめは0', none.legs.length === 0 && none.summary.legs === 0 && none.odpt === false, none);

// 2 読み方
const src = fs.readFileSync(dir + FILE, 'utf8');
const body = src.split('as $$').find(s => s.includes('with p as')).split('$$;')[0];
check('鍵 keys は materialized で、区間の日の前後1日を期間の中だけに絞る', /\bkeys as materialized \(/.test(body) && /generate_series\(-1, 1\)/.test(body) && /dd\.d between p\.d0 and p\.d1/.test(body), null);
check('毎日の記録・時刻表は鍵で「svc_date = k.d and flight = k.x」・offset 0 で引く（2か所）', (body.match(/\.svc_date = k\.d and \w+\.flight = k\.x/g) || []).length === 2 && (body.match(/offset 0\)/g) || []).length === 2, null);
check('期間の便ぜんぶを便名の一覧と比べる形（flight = any(array(…))）は残っていない', !/flight = any\(/.test(body), null);
check('「直した便名が同じ」の条件は残す（結ぶ便を変えない）', /h\.flight_no_norm in \(select fn from want\)/.test(body) && /public\.flight_no_norm\(f\.flight\) in \(select fn from want\)/.test(body), null);
check('登録記号で読む所は h.reg is not null 付き（部分索引を使う）', /h\.reg = p\.reg and h\.svc_date between p\.d0 and p\.d1 and h\.reg is not null/.test(body), null);
const q = body.replaceAll('p_reg', '$1::text').replaceAll('p_days', '$2::int');
// 作り物の表は小さいので、索引より表を全部読むほうが安く見える。本番の大きさの形を見るため seqscan を止めて計画を見る（t155 と同じ）
await db.exec(`set enable_seqscan = off; set plan_cache_mode = force_generic_plan; prepare rw(text, int) as ${q}`);
const plan = (await db.query(`explain execute rw('JA800JL', 31)`)).rows.map(r => r['QUERY PLAN']).join('\n');
const aplan = (await db.query(`explain (analyze, costs off, timing off) execute rw('JA800JL', 31)`)).rows.map(r => r['QUERY PLAN']).join('\n');
await db.exec('deallocate rw; reset plan_cache_mode; reset enable_seqscan');
const seqs = [...plan.matchAll(/Seq Scan on (\w+)/g)].map(m => m[1]).filter(t => !['airline_codes', 'foreign_usual'].includes(t));
check('大きい表（毎日の記録・時刻表・全機の記録）を全部読みしない', seqs.length === 0, seqs);
check('毎日の記録は主キーで svc_date と flight の両方が「＝」の条件', /Index (Only )?Scan using flight_history_pkey on flight_history[^\n]*\n[^\n]*Index Cond: \(\(svc_date = k\.d\) AND \(flight = k\.x\)\)/.test(plan), plan.split('\n').filter(l => /Index Cond|Scan on flight_(history|schedule)/.test(l)));
check('今日の便が毎日の記録にあるかは、日付ごとに主キーの端を1行だけ見る（表を全部読む形にしない）', /Index (Only )?Scan (Backward )?using flight_history_pkey on flight_history[^\n]*\n[^\n]*Index Cond: \(+(svc_date IS NOT NULL\) AND \()?svc_date = f\.svc_date\)/.test(plan) && !/Anti Join/.test(plan.split('CTE m')[0]), plan.split('\n').filter(l => /SubPlan|InitPlan|Anti|svc_date = f/.test(l)));
check('時刻表は一意の索引で svc_date と flight の両方が「＝」の条件', /flight_schedule_svc_date_flight_dep_key on flight_schedule[^\n]*\n[^\n]*Index Cond: \(\(svc_date = k(_\d+)?\.d\) AND \(flight = k(_\d+)?\.x\)\)/.test(plan), plan.split('\n').filter(l => /Index Cond|Scan on flight_schedule/.test(l)));
check('登録記号で読む所は部分索引 flight_history_reg', /flight_history_reg/.test(plan), null);
check('便名の一覧を表の行ごとに比べる Filter（flight = ANY）がない', !/Filter: \(flight = ANY/.test(aplan), aplan.split('\n').filter(l => /Filter/.test(l)));

// 3 権限・索引・上限
const ex = (await db.query(`select r, has_function_privilege(r, 'public.reg_week(text, int)', 'execute') ok from unnest(array['anon', 'authenticated', 'pm_reader']) r`)).rows;
check('anon・authenticated・pm_reader が呼べる', ex.every(x => x.ok), ex);
const pub = (await db.query(`select exists (select 1 from aclexplode((select proacl from pg_proc where oid = 'public.reg_week(text, int)'::regprocedure)) a where a.grantee = 0) p`)).rows[0].p;
check('public（だれでも）には出さない', pub === false, pub);
const sd = (await db.query(`select prosecdef, proconfig, provolatile from pg_proc where oid = 'public.reg_week(text, int)'::regprocedure`)).rows[0];
check('作った人の権限で動き、search_path を固定・stable のまま', sd.prosecdef && (sd.proconfig || []).some(x => x === 'search_path=public') && sd.provolatile === 's', sd);
await db.exec('set role anon');
let anonOk = null; try { anonOk = (await db.query(`select public.reg_week('JA800JL') r`)).rows[0].r.legs.length; } catch (e) { anonOk = e.message; }
await db.exec('reset role');
check('anon で呼んでも読める', typeof anonOk === 'number' && anonOk > 0, anonOk);
check('移行218 は索引・表・RLS・時間の上限を変えない', !/create\s+(unique\s+)?index|alter\s+table|create\s+table|policy|statement_timeout/i.test(src.replace(/--[^\n]*/g, '')), null);

// 4 PM の問い合わせ（計画を見る）
const qdir = new URL('../../tools/pm-queries/', import.meta.url).pathname;
const qs = ['reg_week_explain.sql', 'reg_week_explain_new.sql'];
for (const name of qs) {
  const raw = fs.readFileSync(qdir + name, 'utf8'); const c = checkSql(raw);
  check(`${name}：確かめを通り、1行目が pm:explain`, c.ok && !checkName(name) && isExplain(raw), c.why);
}
const others = fs.readdirSync(qdir).filter(f => f.endsWith('.sql') && !qs.includes(f));
check('ほかの問い合わせは pm:explain でない（今までどおり CSV）', others.length > 3 && others.every(f => !isExplain(fs.readFileSync(qdir + f, 'utf8'))), others.filter(f => isExplain(fs.readFileSync(qdir + f, 'utf8'))));
check('isExplain：1行目だけを見る', isExplain('-- pm:explain\nselect 1') && isExplain('﻿-- pm:explain \r\nselect 1') && !isExplain('select 1\n-- pm:explain') && !isExplain('-- pm:explainx\nselect 1') && !isExplain(''), null);
const we = wrapExplain('select 1');
check('explain の包みも read only の取引・60秒・最後に rollback・CSV で出す', /begin transaction isolation level repeatable read read only;/.test(we) && /set local statement_timeout = '60s';/.test(we) && /explain \(analyze, buffers, settings, format text\)\nselect 1\n;\nrollback;/.test(we) && /^\\set ON_ERROR_STOP on\n\\pset format csv/.test(we) && !/copy/.test(we), we);
check('今までの包みは変えていない', /^\\set ON_ERROR_STOP on\nbegin transaction/.test(wrap('select 1')) && /copy \(select \* from \(/.test(wrap('select 1')), null);
const sub = (sql, vars) => sql.replace(/:'([a-z_]+)'/g, (_, k) => `'${vars[k]}'`);
const plans = {};
for (const name of qs) {
  const c = checkSql(fs.readFileSync(qdir + name, 'utf8'));
  await db.exec('set role pm_reader');
  try {
    await db.exec('begin transaction isolation level repeatable read read only');
    plans[name] = (await db.query(`explain (analyze, buffers, format text) ${sub(c.sql, { reg: 'JA800JL', days: '31' })}`)).rows.map(r => r['QUERY PLAN']).join('\n');
    await db.exec('rollback');
  } catch (e) { plans[name] = 'ERR ' + e.message; await db.exec('rollback').catch(() => {}); } finally { await db.exec('reset role'); }
}
check('2本とも pm_reader の read only の取引で計画が出る', qs.every(n => /Execution Time/.test(plans[n])), Object.fromEntries(qs.map(n => [n, plans[n].slice(0, 200)])));
check('直す案の計画には便名の一覧の Filter（flight = ANY）が出ない', !/flight = ANY/.test(plans['reg_week_explain_new.sql']), null);
const newBody = fs.readFileSync(qdir + 'reg_week_explain_new.sql', 'utf8').split('\n').filter(l => !l.startsWith('--')).join('\n').trim();
const migBody = body.trim().replaceAll('p_reg', "(:'reg')::text").replaceAll('p_days', "(:'days')::int");
check('reg_week_explain_new.sql の中身は移行218 の関数の中身と同じ', newBody === migBody, null);
const curBody = fs.readFileSync(qdir + 'reg_week_explain.sql', 'utf8').split('\n').filter(l => !l.startsWith('--')).join('\n').trim();
const b215 = f215.slice(f215.indexOf('create or replace function public.reg_week(')).split('as $$')[1].split('$$;')[0].trim().replaceAll('p_reg', "(:'reg')::text").replaceAll('p_days', "(:'days')::int");
check('reg_week_explain.sql の中身は移行215 の関数の中身と同じ', curBody === b215, null);

// 5 速さを測る問い合わせ（reg_week_speed.sql）：1回ずつの時間になる（前の形はそれまでの合計になっていた）
{
  const c = checkSql(fs.readFileSync(qdir + 'reg_week_speed.sql', 'utf8'));
  check('reg_week_speed.sql：確かめを通り、計画は出さない（CSV のまま）', c.ok && !isExplain(fs.readFileSync(qdir + 'reg_week_speed.sql', 'utf8')), c.why);
  await db.exec('set role pm_reader');
  const t0 = Date.now();
  const rows = (await db.query(`select * from (\n${sub(c.sql, { regs: 'JA800JL,JA803NH,ja801bc' })}\n) pm_q`)).rows;
  const wall = Date.now() - t0;
  await db.exec('reset role');
  const sum = rows.reduce((a, r) => a + Number(r.ms), 0);
  check('3機×3通り×2回 = 18行・渡した順', rows.length === 18 && rows[0].reg === 'JA800JL' && rows[17].reg === 'JA801BC' && rows[17].days === 31 && rows[17].round === 2, rows.map(r => [r.reg, r.days, r.round]));
  const legs31 = (await db.query(`select jsonb_array_length(public.reg_week('JA803NH', 31)->'legs') n`)).rows[0].n;
  check('区間の数は関数を直に呼んだのと同じ', rows.filter(r => r.reg === 'JA803NH' && r.days === 31).every(r => r.legs === legs31) && legs31 > 0, { legs31 });
  check('ミリ秒は1回ずつ（18行の合計が全体の時間を超えない＝前の呼び出しを足し込んでいない）', sum > 0 && sum <= wall * 1.05 + 5, { sum, wall });
  check('2回目も本当に呼んでいる（1回目の答えの使い回しでない）', /where x\.k > 0 offset 0\) b/.test(c.sql) && /jsonb_build_array\(clock_timestamp\(\), public\.reg_week\(x\.reg, x\.n\), clock_timestamp\(\)\)/.test(c.sql), null);
}

console.log(bad ? `NG ${bad}` : 'すべて OK');
process.exit(bad ? 1 : 0);
