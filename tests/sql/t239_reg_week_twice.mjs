// 機体の1週間 reg_week（移行239）：同じ便を2行で返さない
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create role pm_reader nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select '{}'::jsonb $$;
grant usage on schema public, auth to anon, authenticated, service_role;`);
for (const f of fs.readdirSync(dir).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const day = (await db.query(`select ((now() at time zone 'Asia/Tokyo')::date - 2)::text d`)).rows[0].d, T = t => t && `${day}T${t}:00+09:00`;
const fh = (no, dep, arr, std, sta, atd, ata, reg, src = 'odpt') => db.query(`insert into public.flight_history (svc_date, flight, dep, arr, std, sta, atd, ata, atd_src, ata_src, reg, type) values ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'B738')`, [day, no, dep, arr, T(std), T(sta), T(atd), T(ata), atd ? src : null, ata ? src : null, reg]);
const leg = (reg, cs, a, b, dep, arr) => db.query(`insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr) values ($1,$2,$3,'B738',$4,$5,$6,$7)`, [reg, cs, day, T(a), T(b), dep, arr]);
const wk = async r => { const d = (await db.query('select public.reg_week($1, 7) r', [r])).rows[0].r; return { ...d, legs: d.legs.sort((a, b) => (a.atd || a.std) < (b.atd || b.std) ? -1 : 1) }; };
// 1 ODPT の会社でない4社：毎日の記録（便名は0埋め）と位置の記録
for (const [al, cs, reg] of [['6J', 'SNJ', 'JA801X'], ['HD', 'ADO', 'JA605A'], ['7G', 'SFJ', 'JA24MC'], ['FW', 'IBX', 'JA12RJ']]) {
  await fh(al + '074', 'KOJ', 'HND', '10:20', '12:05', '10:44', '11:59', reg, 'adsb'); await leg(reg, cs + '74', '10:42', '12:06', 'KOJ', 'HND');
  await fh(al + '036', 'NGS', 'HND', '16:15', '18:00', null, '17:35', reg, 'adsb'); await leg(reg, cs + '36', '16:28', '17:34', null, null);
  const d = await wk(reg);
  check(`${al}：2便は2行・どちらも時刻表の便`, d.legs.length === 2 && d.summary.legs === 2 && d.legs.every(l => l.kind === 'odpt' && l.callsign && l.std), d);
  check(`${al}：出発の時刻がない便は、位置の記録で補う`, d.legs[1].atd && d.legs[1].atd_src === 'adsb' && d.legs[1].dep === 'NGS', d.legs[1]);
}
// 2 推しはかった空港が隣の空港
await fh('JL2439', 'ITM', 'KMI', '16:05', '17:10', '15:53', '16:57', 'JA211J'); await leg('JA211J', 'JAL2439', '16:06', '16:17', 'UKB', null);
await fh('JL2371', 'ITM', 'NGS', '07:10', '08:25', '07:13', '08:37', 'JA211J'); await leg('JA211J', 'JAL2371', '07:34', '08:22', 'ITM', 'HSG');
let d = await wk('JA211J'); check('隣の空港でも1行・空港は毎日の記録のほう', d.legs.length === 2 && d.legs.map(l => l.dep + l.arr).join() === 'ITMNGS,ITMKMI' && d.legs.every(l => l.kind === 'odpt'), d.legs);
// 3 結んではいけないもの
await fh('JL101', 'HND', 'ITM', '07:00', '08:05', '07:05', '08:00', 'JA999J'); await leg('JA300J', 'JAL101', '07:10', '08:00', 'HND', 'KIX');
d = await wk('JA300J'); check('ほかの機体の便で、空港も違えば結ばない', d.legs.length === 1 && d.legs[0].kind === 'nomatch', d.legs);
await fh('JL102', 'ITM', 'HND', '09:00', '10:05', '09:05', '10:00', 'JA301J'); await leg('JA301J', 'JAL102', '15:00', '16:00', 'ITM', 'HND');
d = await wk('JA301J'); check('時刻が4時間より離れていれば別の便', d.legs.length === 2, d.legs);
await leg('JA73NX', 'SKY301', '08:00', '09:50', 'HND', 'KOJ');
d = await wk('JA73NX'); check('毎日の記録のない会社は今までどおり', d.legs.length === 1 && d.legs[0].kind === 'no_odpt' && d.odpt === false, d);
const r = (await db.query(`select has_function_privilege('anon','public.reg_week(text,int)','execute') a, has_function_privilege('pm_reader','public.reg_week(text,int)','execute') p`)).rows[0];
check('権限は前と同じ', r.a && r.p, r);
console.log('NG の数', bad); process.exit(bad ? 1 : 0);
