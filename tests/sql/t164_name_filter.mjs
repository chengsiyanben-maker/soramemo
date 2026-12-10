// ランキングに出る名前の禁止語（12/9 審査対策・1.2）：会社名・アライアンス名で弾く・ゆらぎ（全角・カタカナ・空白・記号）も弾く・ふつうの名前は通る・
//   いまの名前で当たるものは移行で戻す・運営だけが名前を探して戻せる・禁止語の表は利用者から見えない
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const db = new PGlite(); const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
const files = fs.readdirSync(dir).sort(), mine = files.findIndex((f) => f.includes('_name_filter.sql'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const A = '00000000-0000-0000-0000-00000000000a', B = '00000000-0000-0000-0000-00000000000b', ADM = '00000000-0000-0000-0000-0000000000ad';
// この移行の前までを流し、禁止語に当たる名前を先に入れておく（移行で戻るかを見る）
for (const f of files.slice(0, mine)) await db.exec(fs.readFileSync(dir + f, 'utf8'));
await db.exec(`update ops.flags set value = 'true' where key = 'game_released'`);
await db.exec(`insert into auth.users (id) values ('${A}'), ('${B}'), ('${ADM}'); insert into ops.admins values ('${ADM}');
  insert into companies (user_id, name) values ('${A}', '羽田エアライン'), ('${B}', 'ＦＵＣＫ航空');
  insert into co3_alliances (name, leader) values ('ち ん こ連合', '${B}');`);
for (const f of files.slice(mine)) await db.exec(fs.readFileSync(dir + f, 'utf8'));
const as = async (uid, sql) => { try { await db.exec(`set role authenticated; select set_config('request.jwt.claim.sub','${uid}',false);`); const r = await db.query(sql); return r.rows.length ? Object.values(r.rows[0])[0] : 'ok'; } catch (e) { return 'ERROR: ' + e.message.split('\n')[0]; } finally { await db.exec('reset role'); } };
const q1 = async (sql) => Object.values((await db.query(sql)).rows[0] ?? {})[0];

check('いまの会社名で当たるもの（全角）は初めの名前に戻る', await q1(`select name from companies where user_id = '${B}'`) === 'そらメモ航空', null);
check('いまのアライアンス名で当たるもの（空白入り）は番号付きの名前に戻る', /^アライアンス\d+$/.test(await q1(`select name from co3_alliances limit 1`)), null);
check('ふつうの会社名はそのまま', await q1(`select name from companies where user_id = '${A}'`) === '羽田エアライン', null);

const ren = async (n) => String(await as(A, `select public.co_rename('${n}')`));
for (const n of ['チンコ航空', 'ちんぽエア', 'Ｓｅｘｙまんこ', 'f.u.c.k air', 'しネ死ね航空', 'ﾁﾝｺ', 'NIGGER air'])
  check(`会社名「${n}」は弾く（'invalid name' を含むので版 1.0 でも文が出る）`, (await ren(n)).includes('invalid name: ng word'), await ren(n));
for (const n of ['羽田エアライン', 'しもまちエア', 'Sussex Air', 'グレープ航空', 'ロマンス航空', 'シネマ航空', 'フェラーリ航空', 'あほうどり'])
  check(`会社名「${n}」は通る`, !(await ren(n)).startsWith('ERROR'), await ren(n));
check('長さの確認は今までどおり', (await ren('あ'.repeat(21))).includes('invalid name'), null);

check('アライアンス名も表で弾く', String(await db.exec(`update co3_alliances set name = '殺す連合'`).catch((e) => e.message)).includes('ng word'), null);

check('禁止語の表は利用者から読めない', String(await as(A, `select count(*) from ops.ng_words`)).startsWith('ERROR'), null);
check('そろえる関数は利用者から呼べない', String(await as(A, `select ops.name_ng('x')`)).startsWith('ERROR'), null);
check('名前を探すのは運営だけ', String(await as(A, `select public.admin_names()`)).includes('admin only'), null);
check('名前を戻すのは運営だけ', String(await as(A, `select public.admin_name_reset('company', '${A}')`)).includes('admin only'), null);
await ren('羽田エアライン');
const ls = await as(ADM, `select public.admin_names('羽田')`);
check('運営は名前を探せる（ゆらぎもそろえて）', ls.companies.length === 1 && ls.companies[0].name === '羽田エアライン' && ls.companies[0].ng === false, ls);
check('運営は会社名を戻せる', (await as(ADM, `select public.admin_name_reset('company', '${A}', '通報')`)) === 'そらメモ航空'
  && await q1(`select name from companies where user_id = '${A}'`) === 'そらメモ航空', null);
check('戻した記録が残る（前の名前つき）', await q1(`select detail->>'old' from ops.admin_actions where action = 'name_reset' order by id desc limit 1`) === '羽田エアライン', null);
const aid = await q1(`select id from co3_alliances limit 1`);
check('運営はアライアンス名も戻せる', (await as(ADM, `select public.admin_name_reset('alliance', '${aid}')`)) === `アライアンス${aid}`, null);
check('種類のまちがいは断る', String(await as(ADM, `select public.admin_name_reset('user', '${A}')`)).includes('bad kind'), null);
if (bad) process.exit(1);
