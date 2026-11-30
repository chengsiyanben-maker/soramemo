// 機体の1週間 reg_week（移行214・data/reg-week）
//   1 ODPT の便に結ぶ：同じ便名・区間・時刻が近い便の定刻・実際・遅れ。結べた便は推定でない
//   2 結べない区間（ODPT の会社）は nomatch・推定。前の日の時刻表には結ばない（毎日の記録がある日は記録だけ）
//   3 登録記号つきの ODPT の便で全機の記録にないものも出す（実際の時刻が adsb なら推定）
//   4 今日は時刻表に結び、到着がまだ ODPT にないときは見えた時刻（adsb・推定）
//   5 ODPT にない会社は no_odpt：定刻・遅れなし・いつもの着陸の時刻と「いつもより ○分」
//   6 期間（7日・1日・31日まで）・並び順・まとめの数・正しくない登録記号
//   7 権限（anon・authenticated・pm_reader が呼べ、public には出さない）・大きい表を全部読みしない
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of fs.readdirSync(dir).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));

let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
// 日本時間の「今日から n 日前」の日付と時刻（流す所の時間帯によらない）
const D = (n) => `((now() at time zone 'Asia/Tokyo')::date - ${n})`;
const T = (n, hm) => `((${D(n)} + time '${hm}') at time zone 'Asia/Tokyo')`;

await db.exec(`
insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr) values
  ('JA8089', 'JAL103', ${D(1)}, 'B763', ${T(1, '08:05')}, ${T(1, '09:10')}, 'HND', 'ITM'),
  ('JA8089', 'JAL110', ${D(1)}, 'B763', ${T(1, '18:00')}, ${T(1, '19:10')}, 'ITM', 'HND'),
  ('JA8089', 'JAL107', ${D(0)}, 'B763', ${T(0, '07:31')}, ${T(0, '09:02')}, 'HND', 'CTS'),
  ('JA8089', 'JAL999', ${D(8)}, 'B763', ${T(8, '10:00')}, ${T(8, '11:00')}, 'HND', 'ITM'),
  ('JA73NX', 'SKY501', ${D(1)}, 'B738', ${T(1, '07:00')}, ${T(1, '08:58')}, 'HND', 'FUK'),
  ('JA73NX', 'SKY502', ${D(1)}, 'B738', ${T(1, '10:00')}, ${T(1, '11:30')}, 'FUK', 'HND');
insert into public.flight_history (svc_date, flight, dep, arr, std, sta, atd, ata, atd_src, ata_src, dep_delay, arr_delay, reg, type) values
  (${D(1)}, 'JL0103', 'HND', 'ITM', ${T(1, '08:00')}, ${T(1, '09:05')}, ${T(1, '08:04')}, ${T(1, '09:22')}, 'odpt', 'odpt', 4, 17, null, null),
  (${D(3)}, 'JL0103', 'HND', 'ITM', ${T(3, '08:00')}, ${T(3, '09:05')}, ${T(3, '08:00')}, ${T(3, '09:00')}, 'odpt', 'odpt', 0, -5, 'JA8090', null),
  (${D(2)}, 'JL0105', 'HND', 'FUK', ${T(2, '09:00')}, ${T(2, '11:00')}, ${T(2, '09:10')}, ${T(2, '11:05')}, 'adsb', 'odpt', 10, 5, 'JA8089', 'B763'),
  (${D(1)}, 'JL0123', 'HND', 'ITM', ${T(1, '12:00')}, ${T(1, '13:05')}, null, null, null, null, null, null, 'JA602J', null);
insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, source, atd) values
  (${D(1)}, 'JL110', 'ITM', 'HND', ${T(1, '18:00')}, ${T(1, '19:05')}, 'test', null),
  (${D(0)}, 'JL107', 'HND', 'CTS', ${T(0, '07:25')}, ${T(0, '09:00')}, 'test', ${T(0, '07:28')});
insert into public.foreign_usual (callsign, iata, dep_here, dow, mins, n, spread, last_day) values
  ('SKY501', 'FUK', 0, -1, 520, 20, 5, ${D(2)});
`);
const call = async (reg, days) => (await db.query(`select public.reg_week($1, $2) r`, [reg, days ?? 7])).rows[0].r;
const W = await call('ja8089');
const day = (n) => (n === 0 ? (W.to) : null);
const L = W.legs || [];
const f = (fl) => L.find(x => x.flight === fl);
const today = (await db.query(`select ${D(0)}::text d, ${D(1)}::text y, ${D(2)}::text y2, ${D(6)}::text d6`)).rows[0];

// 1
const a = f('JL0103');
check('JL103：ODPT の便に結ぶ（定刻 8:00・実際 8:04／9:22・到着 17分遅れ・推定でない）', a && a.kind === 'odpt' && a.callsign === 'JAL103' && a.arr_delay === 17 && a.dep_delay === 4 && a.atd_src === 'odpt' && a.ata_src === 'odpt' && a.est === false && a.day === today.y && a.std && a.type === 'B763', a);
check('JL103：別の日・別の機体の同じ便名には結ばない（3日前の行は出ない）', L.filter(x => x.flight === 'JL0103').length === 1, L.filter(x => x.flight === 'JL0103'));
// 2
const b = f('JL110');
check('JL110：記録にない便は nomatch・推定・定刻なし・時刻は見えた時刻（adsb）', b && b.kind === 'nomatch' && b.est === true && b.std === null && b.atd_src === 'adsb' && b.ata_src === 'adsb' && b.arr_delay === null, b);
// 3
const c = f('JL0105');
check('JL105：登録記号つきの ODPT の便で全機の記録にないものも出す（出発が adsb なので推定）', c && c.kind === 'odpt' && c.callsign === null && c.est === true && c.atd_src === 'adsb' && c.arr_delay === 5 && c.day === today.y2, c);
check('ほかの機体（JA602J）の便は出さない', !f('JL0123'), f('JL0123'));
// 4
const d = f('JL107');
check('今日の JL107：時刻表に結ぶ（定刻 7:25・出発 7:28 は ODPT・3分遅れ）。到着は見えた時刻で推定', d && d.kind === 'odpt' && d.day === today.d && d.dep_delay === 3 && d.atd_src === 'odpt' && d.ata_src === 'adsb' && d.est === true, d);
// 6
check('期間は今日と前の6日（8日前の区間は出ない）・from／to', !L.some(x => x.callsign === 'JAL999') && W.from === today.d6 && W.to === today.d && W.reg === 'JA8089', { from: W.from, to: W.to });
const order = L.map(x => x.day + ' ' + (x.atd || x.std));
check('並びは日付の新しい順・その日の中は時刻の順', JSON.stringify(order) === JSON.stringify([...order].sort((p, q) => p.slice(0, 10) === q.slice(0, 10) ? 0 : (p < q ? 1 : -1)))
  && L[0].flight === 'JL107' && L[1].flight === 'JL0103' && L[2].flight === 'JL110' && L[3].flight === 'JL0105', L.map(x => [x.day, x.flight]));
check('まとめ：区間4・15分以上の遅れ1・推定3・飛んだ時間（分）', W.summary.legs === 4 && W.summary.late15 === 1 && W.summary.est === 3 && W.summary.air_min === 78 + 70 + 94 + 115 && W.odpt === true, W.summary);
const one = await call('JA8089', 1);
check('1日にすると今日だけ', one.legs.length === 1 && one.legs[0].flight === 'JL107', one.legs.map(x => x.flight));
const many = await call('JA8089', 9999);
check('31日まで（大きく頼むと8日前の区間も出る）', many.legs.some(x => x.callsign === 'JAL999') && many.from === (await db.query(`select ${D(30)}::text d`)).rows[0].d, many.from);
// 5
const S = await call('JA73NX');
const s1 = S.legs.find(x => x.callsign === 'SKY501'), s2 = S.legs.find(x => x.callsign === 'SKY502');
check('スカイマーク（ODPT にない会社）：no_odpt・便名 BC501・定刻と遅れなし・推定', s1 && s1.kind === 'no_odpt' && s1.flight === 'BC501' && s1.std === null && s1.arr_delay === null && s1.est === true, s1);
check('いつもの着陸 08:40（20回分）・今回 8:58 なので「いつもより 18分」', s1?.usual_arr === '08:40' && s1.usual_n === 20 && s1.usual_late === 18, s1);
check('いつもの時刻がない区間は usual_* が null', s2 && s2.usual_arr === null && s2.usual_late === null, s2);
check('ODPT の便がない機体は odpt=false・遅れの数は0', S.odpt === false && S.summary.late15 === 0 && S.summary.est === 2, S.summary);
const E = await call('JA0000');
check('記録のない機体は空の一覧', E.legs.length === 0 && E.summary.legs === 0, E);
const B = await call("JA8089'; drop table x; --");
check('正しくない登録記号は bad_reg（何も読まない）', B.error === 'bad_reg' && !B.legs, B);
const N = await call(null);
check('null も bad_reg', N.error === 'bad_reg', N);

// 7
const ex = (await db.query(`select r, has_function_privilege(r, 'public.reg_week(text, int)', 'execute') ok from unnest(array['anon', 'authenticated', 'pm_reader']) r`)).rows;
check('anon・authenticated・pm_reader が呼べる', ex.every(x => x.ok), ex);
const pub = (await db.query(`select exists (select 1 from aclexplode((select proacl from pg_proc where oid = 'public.reg_week(text, int)'::regprocedure)) a where a.grantee = 0) p`)).rows[0].p;
check('public（だれでも）には出さない', pub === false, pub);
const sd = (await db.query(`select prosecdef, proconfig from pg_proc where oid = 'public.reg_week(text, int)'::regprocedure`)).rows[0];
check('作った人の権限で動き、search_path を固定', sd.prosecdef && (sd.proconfig || []).some(x => x === 'search_path=public'), sd);
await db.exec('set role anon');
let anonOk = null; try { anonOk = (await db.query(`select public.reg_week('JA8089') r`)).rows[0].r.legs.length; } catch (e) { anonOk = e.message; }
await db.exec('reset role');
check('anon で呼んでも同じ（表の権限なしで読める）', anonOk === 4, anonOk);
// 大きい表の全部読み：関数の中身を引数つきの共通の計画（関数の中と同じ形）にして、全部読みを止めたときの計画を見る
const src = fs.readFileSync(dir + '20261130000214_reg_week.sql', 'utf8');
const body = src.split('as $$')[1].split('$$;')[0].replaceAll('p_reg', '$1::text').replaceAll('p_days', '$2::int');
await db.exec(`set enable_seqscan = off; set plan_cache_mode = force_generic_plan; prepare rw(text, int) as ${body}`);
const seqs = [];
for (const [reg, n] of [['JA8089', 7], ['JA73NX', 7], ['JA8089', 31]]) {
  const plan = (await db.query(`explain execute rw('${reg}', ${n})`)).rows.map(r => r['QUERY PLAN']).join('\n');
  for (const m of plan.matchAll(/Seq Scan on (\w+)/g)) if (m[1] !== 'airline_codes') seqs.push(reg + ':' + m[1]);
}
const same = JSON.stringify((await db.query(`execute rw('JA8089', 7)`)).rows[0]) !== undefined;
await db.exec('deallocate rw; reset plan_cache_mode; reset enable_seqscan');
check('大きい表（reg_legs・flight_history・flight_schedule・foreign_usual）を全部読みしない', seqs.length === 0 && same, seqs);

console.log(bad ? `NG ${bad}` : 'すべて OK');
process.exit(bad ? 1 : 0);
