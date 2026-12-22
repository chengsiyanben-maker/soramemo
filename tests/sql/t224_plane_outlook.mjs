// 機体専用の画面の「この先の運用（予想）」plane_outlook（移行233）：夜をまたぐ・分母の数え方・しきい値・型・つながりが切れたとき・権限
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
const q = async (sql, a) => (await db.query(sql, a)).rows[0];
const T = `(now() at time zone 'Asia/Tokyo')::date`, at = (off, hm) => `((${T} - ${off}) + time '${hm}') at time zone 'Asia/Tokyo'`;
const rows = [], leg = (reg, cs, off, a, b, dep, arr, type) => rows.push(`('${reg}','${cs}',${T} - ${off},'${type}',${at(off, a)},${at(off, b)},${dep ? `'${dep}'` : 'null'},${arr ? `'${arr}'` : 'null'})`);
// 夜は CTS 泊：SKY9 で着いた機体が、次の日の SKY10 → SKY11 に入る（3機で回す）
for (let off = 1; off <= 24; off++) {
  const r = 'JA73N' + (off % 3), prev = 'JA73N' + ((off + 1) % 3);
  leg(prev, 'SKY10', off, '07:00', '08:30', 'CTS', 'HND', 'B738'); leg(prev, 'SKY11', off, '09:30', '11:00', 'HND', 'FUK', 'B738');
  leg(r, 'SKY9', off, '21:00', '22:30', 'HND', 'CTS', 'B738');
  // 行き先が割れる夜：次の日の最初の便が4つに分かれる（出さない）
  leg('JA70M' + (off % 4), 'SKY50', off, '21:00', '22:30', 'CTS', 'HND', 'B738');
  leg('JA70M' + ((off + 1) % 4), 'SKY6' + (off % 4), off, '08:00', '09:30', 'HND', 'KOJ', 'B738');
}
// ふだんは日中に続きを飛ぶ便（SKY20→SKY21）。夜のつながりとしては分母に入り、出ない
for (let off = 1; off <= 24; off++) { leg('JA71D1', 'SKY20', off, '10:00', '11:00', 'HND', 'FUK', 'B738'); leg('JA71D1', 'SKY21', off, '12:00', '13:00', 'FUK', 'HND', 'B738'); }
await db.exec(`insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr) values ${rows.join(',')}`);
for (let off = 0; off <= 24; off++) await db.query(`select public.rot_pairs_build(${T} - ${off})`);
const out = async (reg, off, cs, arr, tod) => (await q(`select public.rot_outlook('${reg}', ${T} - ${off}, '${cs}', '${arr}', '${tod}') as p`)).p;

const a = await out('JA73N0', 0, 'SKY9', 'CTS', '21:00');
check('夜をまたいで次の日の2便まで', a.map(x => x.callsign).join() === 'SKY10,SKY11' && a[0].night === true && a[0].src === 'night' && !a[1].night, a);
check('日は次の日・時刻は次の日の便の時刻', (await q(`select ('${a[0]?.day}'::date = ${T} + 1) as ok`)).ok && a[0].time === '07:00' && a[1].day === a[0].day, a);
check('分母（seen_of）は seen 以上・share は 0.4〜1', a[0].seen >= 3 && a[0].seen_of >= a[0].seen && a[0].share >= 0.4 && a[0].share <= 1, a[0]);
check('share は掛け合わせ（先の便ほど上がらない）', a[1].share <= a[0].share, a);
const b = await out('JA70M0', 0, 'SKY50', 'HND', '21:00');
check('次の日の便が割れるときは出さない', b.length === 0, b);
const o20 = await q(`select * from public.rot_overnight('JA71D1', ${T}, 'SKY20', 'FUK')`);
check('その日のうちに続きを飛ぶ便は、夜のつながりに出ない', !o20 || !o20.callsign, o20);
const c = await out('JA71D1', 0, 'SKY20', 'FUK', '10:00');
check('日中の続きは今の予想と同じ', c.length >= 1 && c[0].callsign === 'SKY21', c);
// 次の日に飛ばない日も分母に入る：SKY10 の前の晩を半分だけに
await db.exec(`insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr) select 'JA72H' || g, 'SKY9', ${T} - g, 'B738', ${T} - g + time '12:00', ${T} - g + time '13:30', 'HND', 'CTS' from generate_series(1, 20) g`);
const h = await q(`select * from public.rot_overnight('JA73N0', ${T}, 'SKY9', 'CTS')`);
check('飛ばなかった日も分母に入る（割合が下がる）', h.seen_of >= 40 && Number(h.share) < a[0].share, h);
await db.exec(`delete from public.reg_legs where reg like 'JA72H%'`);

// 画面向け：昨日の夜に着いた機体（空港は空のまま）
await db.exec(`delete from public.reg_legs where reg = 'JA73N9'`);
await db.exec(`insert into public.reg_legs (reg, callsign, day, type, first_at, last_at) values ('JA73N9', 'SKY9', ${T}, 'B738', now() - interval '2 minutes', now())`);
const p = (await q(`select public.plane_outlook('JA73N9') as p`)).p;
check('今日の便の空港は、同じ便名の記録で埋める', p.known.callsign === 'SKY9' && p.known.dep === 'HND' && p.known.arr === 'CTS', p.known);
check('返す形（src・method・estimate・next・missed）', p.src === 'reg' && p.method === 'learn_out' && p.estimate === true && Array.isArray(p.next) && 'missed' in p, p);
// 予想の便の時刻を2時間過ぎても見えない：昨日の SKY9 のあと、今日の SKY10（いまの3時間前）に入らなかった
await db.exec(`update public.reg_legs set first_at = first_at - (${at(0, '07:00')} - (now() - interval '3 hours')), last_at = last_at - (${at(0, '07:00')} - (now() - interval '3 hours')) where callsign in ('SKY10', 'SKY11')`);
await db.exec(`insert into public.reg_legs (reg, callsign, day, type, first_at, last_at, dep, arr) values ('JA73N8', 'SKY9', ${T} - 1, 'B738', ${at(1, '21:00')}, ${at(1, '22:30')}, 'HND', 'CTS')`);
const m = (await q(`select public.plane_outlook('JA73N8') as p`)).p, hr = (await q(`select extract(hour from now() at time zone 'Asia/Tokyo')::int as h`)).h;
if (hr >= 4) check('予想の便に入らないまま2時間過ぎたら出さない（missed に便）', m.next.length === 0 && m.missed && m.missed.callsign === 'SKY10', m);
const none = (await q(`select public.plane_outlook('JA00ZZ') as p`)).p;
check('記録のない機体は known が null・next は空', none.known === null && none.next.length === 0, none);
check('おかしな登録記号は null', (await q(`select public.plane_outlook('a;drop') as p`)).p === null);
const g = await q(`select has_function_privilege('anon', 'public.plane_outlook(text)', 'execute') as a, has_function_privilege('anon', 'public.rot_outlook(text,date,text,text,time)', 'execute') as b,
  has_function_privilege('authenticated', 'public.rot_overnight(text,date,text,text)', 'execute') as c, has_table_privilege('anon', 'public.reg_legs', 'select') as d`);
check('権限：呼べるのは画面向けだけ・表は読めない', g.a && !g.b && !g.c && !g.d, g);
console.log('NG の数', bad); process.exit(bad ? 1 : 0);
