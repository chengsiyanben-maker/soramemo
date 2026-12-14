// 緊急のコードの記録（移行223・12/10）：live_positions の列・emergency_events の書き足し・降りた空港・便との結び付け・お知らせの種類・権限
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const files = fs.readdirSync(dir).sort();
for (const f of files) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const mig = fs.readFileSync(dir + files.find((f) => f.endsWith('_emergency_watch.sql')), 'utf8');

// 1. live_positions の列
await db.exec(`insert into public.live_positions (callsign, lat, lon, seen_at) values ('ANA1', 35.5, 139.8, now())`);
await db.exec(`insert into public.live_positions (callsign, lat, lon, seen_at, squawk, emergency) values ('JAL562', 40, 141, now(), '7700', 'general')`);
let e = ''; try { await db.exec(`update public.live_positions set squawk = '9999' where callsign = 'ANA1'`); } catch (x) { e = x.message; }
check('squawk・emergency の列（前の列だけの書き込みもそのまま・8 と 9 は断る）', /check/i.test(e) && (await db.query(`select count(*)::int n from public.live_positions`)).rows[0].n === 2, e);

// 2. 書き足し
const touch = (rows) => db.query(`select public.emergency_events_touch($1::jsonb) n`, [JSON.stringify(rows)]).then((r) => r.rows[0].n);
const R = (o) => ({ callsign: 'JAL562', reg: 'JA305J', hex: '84abcd', type: 'B738', code: '7700', at: '2026-12-10T01:20:00Z', lat: 40.5, lon: 141.8, alt: 30000, ground: false, near_iata: null, ...o });
await touch([R({}), R({ callsign: 'ANA1', code: null })]);   // ANA1 は記録がないので足さない
await touch([R({ at: '2026-12-10T01:21:00Z', code: '7600', lat: 40.0 })]);
await touch([R({ at: '2026-12-10T01:40:00Z', code: null, lat: 38.16, lon: 140.93, alt: 1500, near_iata: 'SDJ' })]);   // コードを消したあとも追う
await touch([R({ at: '2026-12-10T01:45:00Z', code: null, lat: 38.14, lon: 140.92, alt: null, ground: true, near_iata: 'SDJ' })]);
let ev = (await db.query(`select * from public.emergency_events`)).rows;
check('1つの記録にまとめる（コード・回数・最初と最後）', ev.length === 1 && JSON.stringify(ev[0].codes) === '["7700","7600"]' && ev[0].hits === 2 && ev[0].day.toISOString().slice(0, 10) === '2026-12-10'
  && ev[0].first_alt === 30000 && ev[0].code_last_at.toISOString() === '2026-12-10T01:21:00.000Z' && ev[0].last_at.toISOString() === '2026-12-10T01:45:00.000Z', ev);
check('低く見た空港と、地上に見た空港（降りた空港）', ev[0].low_iata === 'SDJ' && ev[0].landed_iata === 'SDJ' && ev[0].landed_at.toISOString() === '2026-12-10T01:45:00.000Z', ev[0]);
await touch([R({ at: '2026-12-10T09:00:00Z' })]);
check('3時間より後に同じ呼び出し符号でまたコード：別の記録', (await db.query(`select count(*)::int n from public.emergency_events`)).rows[0].n === 2);
await touch([R({ callsign: 'bad!', at: '2026-12-10T01:00:00Z' }), R({ callsign: 'KAL1', code: '1234' })]);
check('形の悪い呼び出し符号・緊急でないコードは足さない', (await db.query(`select count(*)::int n from public.emergency_events`)).rows[0].n === 2);

// 3. 便との結び付け（6時間以内の記録）
await db.exec(`update public.emergency_events set last_at = now() - interval '10 minutes' where first_at = '2026-12-10T09:00:00Z'`);
const n = (await db.query(`select public.emergency_events_link($1::jsonb) n`, [JSON.stringify([{ callsign: 'JAL562', schedule_id: 616274, flight: 'JL562', dep: 'MMB', arr: 'HND', landed_iata: 'SDJ', landed_at: new Date().toISOString() }])])).rows[0].n;
ev = (await db.query(`select * from public.emergency_events where flight is not null`)).rows;
check('便名と降りた空港を書く（新しい方の記録だけ）', n === 1 && ev.length === 1 && ev[0].dep === 'MMB' && ev[0].landed_iata === 'SDJ' && ev[0].schedule_id === 616274, ev);

// 4. お知らせの種類
await db.exec(`insert into public.flight_schedule (svc_date, flight, dep, arr, std, sta, source) values ('2026-12-10', 'JL562', 'MMB', 'HND', '2026-12-10T00:25Z', '2026-12-10T02:25Z', 'test')`);
const sid = (await db.query(`select id from public.flight_schedule where flight = 'JL562'`)).rows[0].id;
await db.query(`select * from public.flight_alerts_put($1::jsonb)`, [JSON.stringify([{ schedule_id: sid, kind: 'emergency', flight: 'JL562', dep: 'MMB', arr: 'HND', iata: ['MMB', 'HND'], message: '緊急' }])]);
const pub = (await db.query(`select public.flight_alerts('HND') j`)).rows[0].j;
check('お知らせの種類に emergency が入り、一覧に出る', pub.length === 1 && pub[0].kind === 'emergency', pub);

// 5. 権限
const den = [];
for (const role of ['anon', 'authenticated']) {
  await db.exec(`set role ${role}`);
  try { await db.query(`select 1 from public.emergency_events`); den.push(role + ':read'); } catch {}
  try { await db.query(`select public.emergency_events_touch('[]')`); den.push(role + ':touch'); } catch {}
  try { await db.query(`select public.emergency_events_link('[]')`); den.push(role + ':link'); } catch {}
  await db.exec('reset role');
}
check('利用者は記録を読めず、書く関数も呼べない', den.length === 0, den);
await db.exec('set role pm_reader');
let pm = ''; try { await db.query(`select count(*) from public.emergency_events`); await db.query(`select count(*) from public.flight_alerts`); await db.query(`select count(*) from public.flight_watch`); } catch (x) { pm = x.message; }
let pmw = ''; try { await db.exec(`delete from public.emergency_events`); } catch (x) { pmw = x.message; }
await db.exec('reset role');
check('pm_reader は読めるが書けない', pm === '' && /denied/i.test(pmw), { pm, pmw });
check('移行は消す文を持たない（制約の付け替え・ポリシーの付け直しだけ）', !/\b(delete from|truncate|drop table)\b/i.test(mig.replace(/--.*$/gm, '')), '');
if (bad) process.exit(1);
