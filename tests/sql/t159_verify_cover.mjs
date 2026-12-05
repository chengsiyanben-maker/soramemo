// 照合を全機の記録だけにしたあとの、2つの読むだけの SQL（12/4 data/no-opensky）
//   1. tools/pm-queries/verify_cover.sql：日本の空港ごとの「着いた」と分かった便の1日あたりの数。0 の空港も出る
//   2. docs/pm/verify-adsb-check.sql：利用者の便の照合の結果を、着いた空港・結果ごとに数えるだけ（だれの便かは出ない）
//   どちらも書き込みをしない（行の数が変わらない）。pm_query の形の確かめ（select／with の1文）も通る
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
import { checkSql } from '../../tools/pm_query.mjs';
const db = new PGlite(); const root = new URL('../../', import.meta.url).pathname, dir = root + 'supabase/migrations/';
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const rows = async (sql, p) => (await db.query(sql, p)).rows;

// 全機の記録：前の14日に羽田へ28便（新千歳・伊丹から）、新千歳へ7便。今日の分と15日より前は数えない
const day = (n) => `(now() at time zone 'Asia/Tokyo')::date - ${n}`;
for (let i = 1; i <= 14; i++) {
  await db.exec(`insert into public.reg_legs (reg, callsign, day, first_at, last_at, dep, arr) values
    ('JA01A', 'JAL50${i % 10}', ${day(i)}, now(), now(), 'CTS', 'HND'),
    ('JA02A', 'ANA3${i}', ${day(i)}, now(), now(), 'ITM', 'HND')`);
  if (i % 2) await db.exec(`insert into public.reg_legs (reg, callsign, day, first_at, last_at, dep, arr) values ('JA03A', 'JAL51${i}', ${day(i)}, now(), now(), 'HND', 'CTS')`);
}
await db.exec(`insert into public.reg_legs (reg, callsign, day, first_at, last_at, dep, arr) values
  ('JA04A', 'JAL900', ${day(0)}, now(), now(), 'HND', 'OKA'), ('JA05A', 'JAL901', ${day(20)}, now(), now(), 'HND', 'OKA'),
  ('JA06A', 'JAL902', ${day(3)}, now(), now(), null, 'OKA')`);
const before = (await rows(`select (select count(*) from public.reg_legs)::int a, (select count(*) from public.airports)::int b`))[0];

const q1 = fs.readFileSync(root + 'tools/pm-queries/verify_cover.sql', 'utf8');
check('verify_cover.sql は pm_query の形の確かめを通る', checkSql(q1)?.ok === true, checkSql(q1)?.error);
const r1 = await rows(q1);
const by = Object.fromEntries(r1.map((r) => [r.iata, r]));
check('羽田は 28便÷14日＝2.0・出発空港2つ', by.HND && Number(by.HND.per_day) === 2 && Number(by.HND.deps) === 2, by.HND);
check('新千歳は 7便÷14日＝0.5', by.CTS && Number(by.CTS.per_day) === 0.5, by.CTS);
check('那覇は今日・15日より前・出発の分からない便を数えず 0', by.OKA && Number(by.OKA.per_day) === 0, by.OKA);
check('0 の空港が先に並ぶ', r1.length > 3 && Number(r1[0].per_day) === 0 && Number(r1[r1.length - 1].per_day) === 2, [r1[0], r1[r1.length - 1]]);
check('日本の空港だけ（ICAO が RJ・RO）', r1.every((r) => /^R[JO]/.test(r.icao)), r1.filter((r) => !/^R[JO]/.test(r.icao)).slice(0, 3));

// 利用者の便：羽田着に4便（全機の記録で一致・運航情報で確認・まだ・3回目待ち）、那覇着に1便（記録なし）
const ap = Object.fromEntries((await rows(`select iata, id from public.airports where iata in ('HND','CTS','OKA')`)).map((r) => [r.iata, r.id]));
await db.exec(`insert into auth.users (id) values ('00000000-0000-0000-0000-000000000001')`);
const fl = (to, status, note, att, ago = '2 days') => db.query(`insert into public.flights (user_id, from_airport, to_airport, dep_at, arr_at, distance_km, status, verify_note, verify_attempts)
  values ('00000000-0000-0000-0000-000000000001', $1, $2, now() - interval '${ago}' - interval '90 minutes', now() - interval '${ago}', 800, $3, $4, $5)`, [ap.CTS, to, status, note, att]);
await fl(ap.HND, 'verified', 'JAL501 便名一致', 1);
await fl(ap.HND, 'verified', '航空会社の運航情報で確認（JL501 08:10発・09:40着）', 1);
await fl(ap.HND, 'with_flight_no', null, 0);
await fl(ap.HND, 'provisional', '当てはまる便なし', 2);
await fl(ap.OKA, 'no_data', '到着記録なし', 1);
await fl(ap.OKA, 'no_data', '到着記録なし', 1, '40 days');
const q2 = fs.readFileSync(root + 'docs/pm/verify-adsb-check.sql', 'utf8');
await db.exec('begin');
const r2 = (await db.exec(q2)).at(-1).rows;
await db.exec('rollback');
const b2 = Object.fromEntries(r2.map((r) => [r.arr, r]));
const n = (r, k) => Number(r?.[k]);
check('羽田着：4便・全機の記録1・運航情報1・待ち1・まだ1', n(b2.HND, 'flights') === 4 && n(b2.HND, 'by_track') === 1 && n(b2.HND, 'by_airline') === 1
  && n(b2.HND, 'unmatched_retry') === 1 && n(b2.HND, 'not_yet') === 1 && n(b2.HND, 'no_data') === 0, b2.HND);
check('那覇着：30日より前の便は数えず、記録なし1', n(b2.OKA, 'flights') === 1 && n(b2.OKA, 'no_data') === 1, b2.OKA);
check('返す列に利用者・便名・時刻がない', r2.length && Object.keys(r2[0]).join(',') === 'arr,flights,by_track,by_airline,no_data,unmatched_retry,not_yet', Object.keys(r2[0] ?? {}));

const after = (await rows(`select (select count(*) from public.reg_legs)::int a, (select count(*) from public.airports)::int b, (select count(*) from public.flights)::int c`))[0];
check('読むだけ（行の数が変わらない）', after.a === before.a && after.b === before.b && after.c === 6, [before, after]);

console.log(bad ? `NG ${bad}` : 'すべて OK'); process.exit(bad ? 1 : 0);
