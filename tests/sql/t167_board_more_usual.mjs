// 空港の時刻表の「続きを見る」と、JAL・ANA 以外の会社の便（推定）（移行228・229・12/19）
//   1. airport_board_more：案内板と同じ並べ方（到着＝着く時刻、出発＝離陸の時刻）で、続きの便を返す。続けて呼ぶと重ならず抜けない
//   2. airport_board_more：欠航も入る・国内線／国際線の絞り込み・24時間より先は返さない・p_limit は40まで
//   3. airport_board_usual：いつもの時刻（その曜日を先に）・JAL・ANA は出さない・14日見ていない便は出さない・共同運航の重なりは出さない
//   4. airport_board_usual：今日の実績が前後3時間にあれば actual・相手の空港と機種はいちばん新しい実績から・海外の相手は intl
//   5. 権限（anon・authenticated が呼べる・public には許さない）・もう一度流しても同じ
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)?.slice(0, 600)); if (!ok) bad++; };
const q = async (sql) => (await db.query(sql)).rows;
const q1 = async (sql) => Object.values((await db.query(sql)).rows[0] ?? {})[0];
const more = files.find((f) => f.endsWith('_board_more.sql')), usual = files.find((f) => f.endsWith('_board_usual.sql'));
check('移行がある', !!more && !!usual, [more, usual]);
for (const f of files) await db.exec(fs.readFileSync(dir + f, 'utf8'));

// 作り物の時刻表（t157 と同じ作り方）
await db.exec(`
insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, aircraft, source)
select ((t at time zone 'Asia/Tokyo')::date), 'JL' || (100 + i), d, a, t, t + interval '95 minutes', case when i % 3 = 0 then '763' end, 'ODPT'
from (select i, now() - interval '2 days' + (i * interval '2 minutes 7 seconds') as t,
             (array['HND','ITM','CTS','FUK','OKA','HND','HND'])[1 + i % 7] as d,
             (array['ITM','HND','HND','HND','HND','CTS','ICN','FUK','OKA'])[1 + (i * 7) % 9] as a
      from generate_series(1, 3400) i) s where d <> a;
update public.flight_schedule set
  etd = case when id % 4 = 0 then std + ((id % 50) * interval '1 minute') end,
  eta = case when id % 5 <> 0 then sta + ((id % 40) * interval '1 minute') end,
  atd = case when std < now() - interval '30 minutes' and id % 6 <> 0 then std + ((id % 33) * interval '1 minute') end,
  ata = case when sta < now() - interval '10 minutes' and id % 7 <> 0 then sta + ((id % 29) * interval '1 minute') end,
  dep_status = case when id % 23 = 0 then 'Cancelled' when id % 5 = 1 then 'Boarding' end,
  dep_gate = case when id % 3 <> 0 then (id % 70)::text end, arr_gate = case when id % 4 <> 0 then (id % 60 + 1)::text end;
insert into public.eta_calib (iata, taxi_out, n_out) values ('HND', 17.5, 40) on conflict (iata) do update set taxi_out = excluded.taxi_out;`);

// 1・2
const page = async (ap, k, dir, after, fl, n) => JSON.parse(await q1(`select public.airport_board_more('${ap}', '${k}', '${dir}', ${after ? `'${after}'` : 'null'}, '${fl ?? ''}', ${n})::text`));
const tOf = (x, dir) => dir === 'dep' ? x.takeoff : x.t;
for (const dir of ['arr', 'dep']) {
  const b = JSON.parse(await q1(`select public.airport_board('HND', 'all')::text`));
  const first = (dir === 'dep' ? b.next_dep : b.next_arr).filter((x) => Date.parse(tOf(x, dir)) >= Date.now() - 1000);
  const last = first[first.length - 1];
  check(`${dir}: 案内板に12便ある（羽田は3時間で切れずに12便で切れる）`, first.length === 12, first.length);
  // 案内板の最後の便から続きを読む（同じ時刻の便も入るよう、便名は空で渡し、画面が重なりを除く）
  const all = []; let cur = { t: tOf(last, dir), fl: '' }, pages = 0, m;
  do { m = await page('HND', 'all', dir, cur.t, cur.fl, 20); all.push(...m.flights); const z = m.flights[m.flights.length - 1]; if (z) cur = { t: tOf(z, dir), fl: z.flight }; pages++; } while (m.more && pages < 50);
  const keys = all.map((x) => x.flight + '|' + x.sched);
  check(`${dir}: 続けて読むと重ならない`, new Set(keys).size === keys.length, keys.length - new Set(keys).size);
  const ts = all.map((x) => Date.parse(tOf(x, dir)));
  check(`${dir}: 時刻の順`, ts.every((t, i) => !i || t >= ts[i - 1]), null);
  check(`${dir}: 1ページは20便まで・最後のページで more は false`, m.more === false && m.flights.length <= 20 && pages > 2, [pages, m.more]);
  const one = await page('HND', 'all', dir, tOf(last, dir), '', 40);
  check(`${dir}: 1回の答えは、渡した時刻から24時間より先を返さない`, one.flights.every((x) => Date.parse(tOf(x, dir)) < Date.parse(tOf(last, dir)) + 24 * 3600e3), null);
  // 抜けがないか：表から直接、同じ時刻（到着は着く時刻）の便を数える
  const want = await q1(dir === 'arr'
    ? `select count(*)::int from public.flight_schedule where arr = 'HND' and sta > now() - interval '6 hours' and std > now() - interval '20 hours'
        and coalesce(ata, eta, sta) >= '${last.t}' and coalesce(ata, eta, sta) < '${last.t}'::timestamptz + interval '24 hours'`
    : `select count(*)::int from public.flight_schedule where dep = 'HND' and std > now() - interval '6 hours'
        and coalesce(atd, etd, std) + interval '17.5 minutes' >= '${last.takeoff}' and coalesce(atd, etd, std) + interval '17.5 minutes' < '${last.takeoff}'::timestamptz + interval '24 hours'`);
  const lastT = Date.parse(tOf(last, dir)), inWin = (x) => Date.parse(tOf(x, dir)) >= lastT && Date.parse(tOf(x, dir)) < lastT + 24 * 3600e3;
  const got = new Set([...first.filter(inWin), ...all.filter(inWin)].map((x) => x.flight + '|' + x.sched)).size;
  check(`${dir}: 抜けがない（表から数えた便の数と同じ）`, got === want, [got, want]);
  check(`${dir}: 欠航の便も入る`, all.some((x) => x.cancelled === true) && all.some((x) => x.cancelled === false), null);
  check(`${dir}: 1便の形が案内板と同じ（cancelled を足しただけ）`, JSON.stringify(Object.keys(first[0]).sort()) === JSON.stringify(Object.keys(all[0]).filter((k) => k !== 'cancelled').sort()),
    [Object.keys(first[0]), Object.keys(all[0])]);
}
const intl = await page('HND', 'intl', 'dep', null, '', 40), dom = await page('HND', 'dom', 'dep', null, '', 40);
check('国際線・国内線の絞り込み', intl.flights.length > 0 && intl.flights.every((x) => x.intl && x.other === 'ICN') && dom.flights.every((x) => !x.intl), [intl.flights.length]);
check('p_limit は40まで', (await page('HND', 'all', 'arr', null, '', 500)).flights.length === 40, null);
check('空港が違えば空', (await page('KIX', 'all', 'arr', null, '', 20)).flights.length === 0, null);

// 3・4：いつもの時刻（推定）
await db.exec(`
insert into public.foreign_usual (callsign, iata, dep_here, dow, mins, n, spread, last_day) values
  -- 今から1時間後に着くスカイマーク（曜日ごと）と、曜日を問わない値（こちらは使わない）
  ('SKY101', 'HND', 0, extract(dow from ((now() + interval '1 hour') at time zone 'Asia/Tokyo'))::int, ((extract(hour from (now() + interval '1 hour') at time zone 'Asia/Tokyo') * 60 + extract(minute from (now() + interval '1 hour') at time zone 'Asia/Tokyo')))::int, 6, 8, current_date - 1),
  ('SKY101', 'HND', 0, -1, ((extract(hour from (now() + interval '2 hours') at time zone 'Asia/Tokyo') * 60))::int % 1440, 20, 20, current_date - 1),
  -- 曜日を問わない値だけの大韓航空（2時間後）
  ('KAL703', 'HND', 0, -1, ((extract(hour from (now() + interval '2 hours') at time zone 'Asia/Tokyo') * 60 + extract(minute from (now() + interval '2 hours') at time zone 'Asia/Tokyo')))::int, 9, 12, current_date - 2),
  -- JAL（出さない）
  ('JAL123', 'HND', 0, -1, ((extract(hour from (now() + interval '1 hour') at time zone 'Asia/Tokyo') * 60))::int, 9, 5, current_date - 1),
  -- 20日見ていない便（出さない）
  ('APJ500', 'HND', 0, -1, ((extract(hour from (now() + interval '1 hour') at time zone 'Asia/Tokyo') * 60))::int, 9, 5, current_date - 20),
  -- エア・ドゥ：JAL・ANA の時刻表に同じ区間・同じころの便がある（共同運航）→ 出さない
  ('ADO11', 'HND', 0, -1, 0, 9, 5, current_date - 1),
  -- 出発のピーチ（30分前。今日の実績あり）
  ('APJ302', 'HND', 1, -1, ((extract(hour from (now() - interval '15 minutes') at time zone 'Asia/Tokyo') * 60 + extract(minute from (now() - interval '15 minutes') at time zone 'Asia/Tokyo')))::int, 7, 10, current_date - 1);
insert into public.foreign_legs (day, callsign, iata, dep_here, at, flight, airline, reg, type, other) values
  (current_date - 7, 'SKY101', 'HND', 0, now() - interval '7 days', 'BC101', 'BC', 'JA73AB', 'B738', 'CTS'),
  (current_date - 14, 'SKY101', 'HND', 0, now() - interval '14 days', 'BC101', 'BC', 'JA73AC', 'B737', 'KOJ'),
  (current_date - 7, 'KAL703', 'HND', 0, now() - interval '7 days', 'KE703', 'KE', 'HL8001', 'A333', null),
  (current_date, 'APJ302', 'HND', 1, now() - interval '5 minutes', 'MM302', 'MM', 'JA01VA', 'A320', 'KIX'),
  (current_date - 7, 'APJ302', 'HND', 1, now() - interval '7 days', 'MM302', 'MM', 'JA01VA', 'A320', 'KIX');`);
// エア・ドゥの「いつも」を、JAL・ANA の時刻表の羽田着の便（CTS 発）に合わせる
const ado = await q(`select sta, dep from public.flight_schedule where arr = 'HND' and dep = 'CTS' and sta > now() + interval '30 minutes' and sta < now() + interval '150 minutes' order by sta limit 1`);
await db.exec(`update public.foreign_usual set mins = ((extract(hour from '${new Date(ado[0].sta).toISOString()}'::timestamptz at time zone 'Asia/Tokyo') * 60 + extract(minute from '${new Date(ado[0].sta).toISOString()}'::timestamptz at time zone 'Asia/Tokyo') + 5))::int % 1440 where callsign = 'ADO11';
  insert into public.foreign_legs (day, callsign, iata, dep_here, at, flight, airline, other) values (current_date - 3, 'ADO11', 'HND', 0, now() - interval '3 days', 'HD11', 'HD', 'CTS');`);
const us = async (k, dir, from, to) => JSON.parse(await q1(`select public.airport_board_usual('HND', '${k}', '${dir}', ${from ? `'${from}'` : 'null'}, ${to ? `'${to}'` : 'null'})::text`)).flights;
const arr = await us('all', 'arr');
const fl = arr.map((x) => x.flight);
check('スカイマーク・大韓航空が出る（便名は会社の2字＋番号）', fl.includes('BC101') && fl.includes('KE703'), fl);
check('JAL・14日見ていない便・共同運航の重なりは出ない', !fl.some((f) => /^(JL|MM500|HD)/.test(f)), fl);
const sky = arr.find((x) => x.flight === 'BC101');
check('その曜日の値を先に使う（1時間後）', Math.abs(Date.parse(sky.sched) - (Date.now() + 3600e3)) < 120e3 && sky.any_dow === false && sky.n === 6, sky);
check('相手の空港と機種はいちばん新しい実績から', sky.other === 'CTS' && sky.aircraft === 'B738' && sky.intl === false && sky.usual === true, sky);
const ke = arr.find((x) => x.flight === 'KE703');
check('海外の相手は other なし・intl', ke.other === null && ke.intl === true && ke.any_dow === true, ke);
check('まだの便に actual はない', sky.actual === null, sky);
const dep = await us('all', 'dep');
const mm = dep.find((x) => x.flight === 'MM302');
check('今日の実績があれば actual', mm && mm.actual && Math.abs(Date.parse(mm.actual) - (Date.now() - 300e3)) < 60e3, mm);
check('国内線・国際線の絞り込み', (await us('intl', 'arr')).every((x) => x.intl) && (await us('dom', 'arr')).every((x) => !x.intl) && (await us('intl', 'arr')).some((x) => x.flight === 'KE703'), null);
const late = await us('all', 'arr', new Date(Date.now() + 90 * 60e3).toISOString(), new Date(Date.now() + 5 * 3600e3).toISOString());
check('範囲の外の便は出ない（90分より後だけ）', late.some((x) => x.flight === 'KE703') && !late.some((x) => x.flight === 'BC101' && !x.any_dow), late.map((x) => x.flight));   // 22:00〜22:30 に流すと、次の日の0時の BC101（曜日を問わない値）が正しく範囲に入る
const two = await us('all', 'arr', new Date(Date.now() - 3600e3).toISOString(), new Date(Date.now() + 30 * 3600e3).toISOString());
check('長くても24時間（次の日の同じ便は1回だけ）', two.filter((x) => x.flight === 'KE703').length <= 2 && two.every((x) => Date.parse(x.sched) <= Date.now() + 23 * 3600e3 + 60e3), two.map((x) => [x.flight, x.sched]));

// 4b（移行235・12/24）：国内便を「海外」にしない
const m1 = `((extract(hour from (now() + interval '1 hour') at time zone 'Asia/Tokyo') * 60 + extract(minute from (now() + interval '1 hour') at time zone 'Asia/Tokyo')))::int`;
await db.exec(`insert into public.foreign_usual (callsign, iata, dep_here, dow, mins, n, spread, last_day) values
  ('SNJ56', 'HND', 0, -1, ${m1}, 9, 12, current_date - 1), ('SKY304', 'HND', 0, -1, ${m1}, 9, 12, current_date - 1);
insert into public.foreign_legs (day, callsign, iata, dep_here, at, flight, airline, reg, type, other) values
  (current_date - 1, 'SNJ56', 'HND', 0, now() - interval '1 day', '6J56', '6J', 'JA803X', 'B738', null),
  (current_date - 8, 'SNJ56', 'HND', 0, now() - interval '8 days', '6J56', '6J', 'JA804X', 'B737', 'KMI'),
  (current_date - 1, 'SKY304', 'HND', 0, now() - interval '1 day', 'BC304', 'BC', 'JA73AB', 'B738', null);`);
const d4 = await us('all', 'arr'), s56 = d4.find((x) => x.flight === '6J56'), b304 = d4.find((x) => x.flight === 'BC304');
check('いちばん新しい実績で相手が分からなくても、前の実績の空港を使う（機種は新しい方）', s56 && s56.other === 'KMI' && s56.intl === false && s56.aircraft === 'B738', s56);
check('相手が一度も分からない国内線の会社は、国内線', b304 && b304.other === null && b304.intl === false, b304);
check('国内線の絞り込みに入り、国際線には入らない', (await us('dom', 'arr')).some((x) => x.flight === 'BC304') && !(await us('intl', 'arr')).some((x) => ['BC304', '6J56'].includes(x.flight)), null);

// 5
for (const fn of ['airport_board_more(text, text, text, timestamptz, text, int)', 'airport_board_usual(text, text, text, timestamptz, timestamptz)']) {
  const priv = await q(`select r, has_function_privilege(r, 'public.${fn}', 'execute') e from unnest(array['anon','authenticated']) r`);
  check(`${fn.split('(')[0]}：anon・authenticated が呼べる`, priv.every((x) => x.e === true), priv);
  check(`${fn.split('(')[0]}：public には許していない`, await q1(`select count(*)::int from information_schema.routine_privileges where routine_name = '${fn.split('(')[0]}' and grantee = 'PUBLIC'`) === 0, null);
  const p = await q(`select p.provolatile v, p.prosecdef s, array_to_string(p.proconfig, ',') c from pg_proc p where p.oid = 'public.${fn}'::regprocedure`);
  check(`${fn.split('(')[0]}：stable・security definer・search_path は public`, p[0].v === 's' && p[0].s === true && p[0].c === 'search_path=public', p);
}
await db.exec(`set role anon`);
const a1 = JSON.parse(await q1(`select public.airport_board_usual('HND')::text`)), a2 = JSON.parse(await q1(`select public.airport_board_more('HND')::text`));
await db.exec(`reset role`);
check('anon で呼べて、表は読めないまま', a1.flights.length > 0 && a2.flights.length > 0, null);
await db.exec(`set role anon`); let denied = false; try { await q(`select * from public.foreign_usual limit 1`); } catch (e) { denied = true; } await db.exec(`reset role`);
check('anon は foreign_usual を直接読めない', denied, null);
await db.exec(fs.readFileSync(dir + more, 'utf8')); await db.exec(fs.readFileSync(dir + usual, 'utf8')); await db.exec(fs.readFileSync(dir + files.find((f) => f.endsWith('_board_usual_domestic.sql')), 'utf8'));
check('もう一度流しても同じ（関数は1つずつ）', await q1(`select count(*)::int from pg_proc where proname in ('airport_board_more', 'airport_board_usual') and pronamespace = 'public'::regnamespace`) === 2, null);
check('移行のあと lock_timeout は元に戻る', (await q1(`show lock_timeout`)) === '0', null);

console.log(bad ? `NG ${bad}` : 'NG 0'); process.exit(bad ? 1 : 0);
