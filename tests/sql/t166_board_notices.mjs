// 出発案内のような運航情報（移行230・12/14）
//   1. 案内板 airport_board：足した項目（next の note・next_dep の gate_prev）を除けば前（移行217）と全部同じ。note は dep_note・arr_note、gate_prev はまだ出発していない便だけ
//   2. apply_flight_status：お知らせの文（dep_note・arr_note）を残す。搭乗口が変わったら前の搭乗口を dep_gate_prev に、元に戻ったら消す。空の搭乗口では変更にしない。
//      足した項目を除けば前（移行186）と同じ書き方（時刻・状態・搭乗口）
//   3. flight_alerts.kind に conditional（と emergency）が入る。知らない種類は断る
//   4. 急増の見張りは条件付き運航を数えない（25件あっても知らせない。ほかの種類は今までどおり）
//   5. 権限は前のまま（apply_flight_status は anon・authenticated が呼べない・airport_board は呼べる）・もう一度流しても同じ
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin bypassrls; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const files = fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
const mine = files.find((f) => f.endsWith('_board_notices.sql'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)?.slice(0, 600)); if (!ok) bad++; };
const q = async (sql) => (await db.query(sql)).rows;
const q1 = async (sql) => Object.values((await db.query(sql)).rows[0] ?? {})[0];
check('移行がある', !!mine, mine);

for (const f of files) { if (f === mine) break; await db.exec(fs.readFileSync(dir + f, 'utf8')); }
const prevBoard = await q1(`select pg_get_functiondef('public.airport_board(text, text)'::regprocedure)`);
await db.exec(prevBoard.replace(/public\.airport_board\(/, 'public.airport_board_old('));
const prevApply = await q1(`select pg_get_functiondef('public.apply_flight_status(jsonb)'::regprocedure)`);
await db.exec(prevApply.replace(/public\.apply_flight_status\(/, 'public.apply_flight_status_old('));
const prevMore = await q1(`select pg_get_functiondef('public.airport_board_more(text, text, text, timestamptz, text, int)'::regprocedure)`);
await db.exec(prevMore.replace(/public\.airport_board_more\(/, 'public.airport_board_more_old('));
await db.exec(fs.readFileSync(dir + mine, 'utf8'));
for (const f of files.slice(files.indexOf(mine) + 1)) await db.exec(fs.readFileSync(dir + f, 'utf8'));

// 作り物の時刻表（t157 と同じ作り方）に、お知らせの文と前の搭乗口を入れる
await db.exec(`
insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, aircraft, source)
select ((t at time zone 'Asia/Tokyo')::date), 'JL' || (100 + i), d, a, t, t + interval '95 minutes', case when i % 3 = 0 then '763' end, 'ODPT'
from (select i, now() - interval '2 days' + (i * interval '4 minutes 7 seconds') as t,
             (array['HND','ITM','CTS','FUK','OKA','HND','HND'])[1 + i % 7] as d,
             (array['ITM','HND','HND','HND','HND','CTS','ICN','FUK','OKA'])[1 + (i * 7) % 9] as a
      from generate_series(1, 1500) i) s where d <> a;
update public.flight_schedule set
  etd = case when id % 4 = 0 then std + ((id % 50) * interval '1 minute') end,
  atd = case when std < now() - interval '30 minutes' and id % 6 <> 0 then std + ((id % 33) * interval '1 minute') end,
  ata = case when sta < now() - interval '10 minutes' and id % 7 <> 0 then sta + ((id % 29) * interval '1 minute') end,
  dep_status = case when id % 23 = 0 then 'Cancelled' when id % 5 = 1 then 'Boarding' end,
  dep_gate = case when id % 3 <> 0 then (id % 70)::text end,
  arr_gate = case when id % 4 <> 0 then (id % 60 + 1)::text || 'A' end,
  dep_note = case when id % 2 = 0 then '飛行機の到着遅れのため ' || id end,
  arr_note = case when id % 3 = 0 then '到着 ' || id end,
  dep_gate_prev = case when id % 3 = 1 then 'P' || id end;
analyze public.flight_schedule;`);

// 1
const strip = (b) => ({ ...b, next_arr: b.next_arr.map(({ note, ...x }) => x), next_dep: b.next_dep.map(({ note, gate_prev, ...x }) => x) });
const pairs = [];
for (const ap of ['HND', 'ITM', 'CTS', 'FUK', 'OKA', 'KIX', 'ICN']) for (const k of ['all', 'intl', 'dom']) pairs.push([ap, k]);
let same = 0; const diff = []; const boards = {};
for (const [ap, k] of pairs) {
  const a = JSON.parse(await q1(`select public.airport_board_old('${ap}', '${k}')::text`));
  const b = JSON.parse(await q1(`select public.airport_board('${ap}', '${k}')::text`));
  boards[ap + k] = b;
  // now は呼んだ時刻なので外して比べる
  delete a.now; delete b.now;
  if (JSON.stringify(strip(b)) === JSON.stringify(a)) same++; else diff.push([ap, k]);
}
check('7空港 × 3通り（21通り）で、足した項目を除けば前と全部同じ答え', same === pairs.length, diff);
const H = boards.HNDall;
check('羽田の next_dep・next_arr に便がある', H.next_dep.length >= 5 && H.next_arr.length >= 5, [H.next_dep.length, H.next_arr.length]);
const rows = await q(`select flight, std, sta, dep, arr, dep_note, arr_note, dep_gate_prev, atd from public.flight_schedule where dep = 'HND' or arr = 'HND'`);
const at = (t) => new Date(t).toISOString();
const byDep = new Map(rows.filter((r) => r.dep === 'HND').map((r) => [r.flight + '|' + at(r.std), r]));
const byArr = new Map(rows.filter((r) => r.arr === 'HND').map((r) => [r.flight + '|' + at(r.sta), r]));
const ngD = H.next_dep.filter((x) => { const r = byDep.get(x.flight + '|' + at(x.sched)); return !r || x.note !== r.dep_note || x.gate_prev !== (r.atd ? null : r.dep_gate_prev); });
check('next_dep の note は dep_note、gate_prev はまだ出発していない便の dep_gate_prev', ngD.length === 0, ngD.slice(0, 3));
const ngA = H.next_arr.filter((x) => { const r = byArr.get(x.flight + '|' + at(x.sched)); return !r || x.note !== r.arr_note || 'gate_prev' in x; });
check('next_arr の note は arr_note（gate_prev は出さない）', ngA.length === 0, ngA.slice(0, 3));
check('作り物に、文のある便・前の搭乗口のある便が入っている', H.next_dep.some((x) => x.note) && H.next_dep.some((x) => x.gate_prev), H.next_dep.map((x) => [x.flight, x.note, x.gate_prev, x.actual]));

// 1b. 時刻表の続き（airport_board_more）も同じ
let sameM = 0; const diffM = []; let withNote = 0;
for (const [ap, k] of pairs) for (const dr of ['arr', 'dep']) {
  const a = JSON.parse(await q1(`select public.airport_board_more_old('${ap}', '${k}', '${dr}', now() + interval '1 hour', '', 40)::text`));
  const b = JSON.parse(await q1(`select public.airport_board_more('${ap}', '${k}', '${dr}', now() + interval '1 hour', '', 40)::text`));
  withNote += b.flights.filter((x) => x.note).length;
  const st = { ...b, flights: b.flights.map(({ note, gate_prev, ...x }) => x) };
  const okKeys = b.flights.every((x) => 'note' in x && (dr === 'dep') === ('gate_prev' in x));
  if (JSON.stringify(st) === JSON.stringify(a) && okKeys) sameM++; else diffM.push([ap, k, dr]);
}
check('続き（airport_board_more）も42通りで、note・gate_prev を除けば前と同じ', sameM === pairs.length * 2, diffM);
check('続きにも文のある便がある', withNote > 0, withNote);

// 2
await db.exec(`insert into public.flight_schedule (id, svc_date, flight, dep, arr, std, sta, source) overriding system value values
  (900001, current_date, 'JL9001', 'HND', 'CTS', now() + interval '2 hours', now() + interval '4 hours', 'ODPT'),
  (900002, current_date, 'JL9002', 'HND', 'CTS', now() + interval '2 hours', now() + interval '4 hours', 'ODPT')`).catch(async () => {
  await db.exec(`insert into public.flight_schedule (id, svc_date, flight, dep, arr, std, sta, source) values
  (900001, current_date, 'JL9001', 'HND', 'CTS', now() + interval '2 hours', now() + interval '4 hours', 'ODPT'),
  (900002, current_date, 'JL9002', 'HND', 'CTS', now() + interval '2 hours', now() + interval '4 hours', 'ODPT')`); });
const ap = async (x) => db.query(`select public.apply_flight_status($1::jsonb)`, [JSON.stringify([{ id: 900001, ...x }])]);
const st = async () => (await q(`select dep_gate, dep_gate_prev, dep_note, arr_note, dep_status from public.flight_schedule where id = 900001`))[0];
await ap({ dep_gate: '8', dep_note: '雪のため引き返すことがあります', dep_status: 'OnTime' });
let s = await st();
check('はじめの搭乗口は変更にしない・文が残る', s.dep_gate === '8' && s.dep_gate_prev === null && s.dep_note === '雪のため引き返すことがあります', s);
await ap({ dep_gate: '12' });
s = await st();
check('8 → 12：前の搭乗口 8 を残す（文は送られなければそのまま）', s.dep_gate === '12' && s.dep_gate_prev === '8' && s.dep_note === '雪のため引き返すことがあります', s);
await ap({ dep_gate: null, dep_note: null });
s = await st();
check('搭乗口が空になっても前の搭乗口は変えない・文は消える', s.dep_gate === null && s.dep_gate_prev === '8' && s.dep_note === null, s);
await ap({ dep_gate: '8' });
s = await st();
check('元の 8 に戻ったら前の搭乗口を消す', s.dep_gate === '8' && s.dep_gate_prev === null, s);
await ap({ arr_note: 'x'.repeat(200) });
s = await st();
check('長すぎる文は120文字に切る', s.arr_note.length === 120, s.arr_note.length);
// 前の書き方と同じ（時刻・状態・搭乗口）
const p2 = [{ id: 900002, dep_status: 'Delayed', etd: new Date(Date.now() + 3 * 3600e3).toISOString(), atd: new Date(Date.now() + 5 * 3600e3).toISOString(), dep_gate: '5A', arr_gate: '3', eta: null }];
await db.query(`select public.apply_flight_status_old($1::jsonb)`, [JSON.stringify(p2)]);
const o = (await q(`select dep_status, etd, atd, dep_gate, arr_gate, eta, ata from public.flight_schedule where id = 900002`))[0];
await db.exec(`update public.flight_schedule set dep_status = null, etd = null, atd = null, dep_gate = null, arr_gate = null where id = 900002`);
await db.query(`select public.apply_flight_status($1::jsonb)`, [JSON.stringify(p2)]);
const n = (await q(`select dep_status, etd, atd, dep_gate, arr_gate, eta, ata from public.flight_schedule where id = 900002`))[0];
check('時刻・状態・搭乗口の書き方は前と同じ', JSON.stringify(o) === JSON.stringify(n), [o, n]);

// 3
const ins = async (kind, i) => db.query(`insert into public.flight_alerts (schedule_id, kind, flight, dep, arr, iata, message) values ($1, $2, 'JL1', 'HND', 'CTS', '{HND,CTS}', 'm')`, [i, kind]);
let okKinds = true; for (const [i, k] of [[1, 'conditional'], [2, 'emergency'], [3, 'cancel']]) { try { await ins(k, i); } catch (e) { okKinds = false; console.log(e.message); } }
check('conditional・emergency・cancel が入る', okKinds, null);
let refused = false; try { await ins('foo', 4); } catch { refused = true; }
check('知らない種類は断る', refused, null);

// 4
await db.exec(`delete from public.flight_alerts`);
for (let i = 0; i < 25; i++) await ins('conditional', 10 + i);
check('条件付き運航が25件でも急増にしない', await q1(`select ops.alert_watchdog()`) === 0, null);
for (let i = 0; i < 20; i++) await ins('cancel', 100 + i);
check('ほかの種類が20件なら今までどおり急増にする', await q1(`select ops.alert_watchdog()`) === 1, null);

// 5
const priv = await q(`select r, has_function_privilege(r, 'public.apply_flight_status(jsonb)', 'execute') a, has_function_privilege(r, 'public.airport_board(text, text)', 'execute') b
  from unnest(array['anon','authenticated']) r`);
check('apply_flight_status は anon・authenticated が呼べない・airport_board は呼べる', priv.every((x) => x.a === false && x.b === true), priv);
check('anon・authenticated は flight_schedule の新しい列を書けない', await q1(`select count(*)::int from information_schema.column_privileges
  where table_name = 'flight_schedule' and column_name in ('dep_note','arr_note','dep_gate_prev') and grantee in ('anon','authenticated') and privilege_type in ('INSERT','UPDATE')`) === 0, null);
await db.exec(fs.readFileSync(dir + mine, 'utf8'));
check('もう一度流しても同じ（関数は1つずつ・note を返す）', await q1(`select count(*)::int from pg_proc where proname in ('airport_board', 'apply_flight_status') and pronamespace = 'public'::regnamespace`) === 2
  && JSON.parse(await q1(`select public.airport_board('HND')::text`)).next_dep.every((x) => 'note' in x), null);
check('移行のあと lock_timeout は元に戻る', (await q1(`show lock_timeout`)) === '0', await q1(`show lock_timeout`));

console.log(bad ? `NG ${bad}` : 'NG 0'); process.exit(bad ? 1 : 0);
