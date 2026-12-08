// 12/8 審査中の改良の2：使われ方とエラーで iPhone のアプリ（Origin capacitor://localhost）とブラウザを分ける（移行220）
import { PGlite } from '@electric-sql/pglite';
import fs from 'fs';
const dir = new URL('../../supabase/migrations/', import.meta.url).pathname;
const db = new PGlite();
await db.exec(`create role anon nologin; create role authenticated nologin; create role service_role nologin; create schema auth;
create table auth.users (id uuid primary key, email text, created_at timestamptz default now());
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.jwt() returns jsonb language sql stable as $$ select jsonb_build_object('sub', current_setting('request.jwt.claim.sub', true), 'aal', 'aal2') $$;
grant usage on schema public, auth to anon, authenticated, service_role; grant execute on function auth.uid(), auth.jwt() to anon, authenticated, service_role;`);
for (const f of fs.readdirSync(dir).filter((f) => f.endsWith('.sql')).sort()) await db.exec(fs.readFileSync(dir + f, 'utf8'));
let bad = 0; const check = (label, ok, v) => { console.log((ok ? 'OK ' : 'NG ') + label, ok ? '' : JSON.stringify(v)); if (!ok) bad++; };
const q = async (sql) => (await db.query(sql)).rows;
// PostgREST と同じく、リクエストの見出しを request.headers に入れて anon で呼ぶ
const call = async (headers, sql) => {
  try { await db.exec(`set role anon; select set_config('request.headers', '${headers === null ? '' : JSON.stringify(headers)}', false);`); await db.query(sql); return 'ok'; }
  catch (e) { return 'ERROR: ' + e.message.split('\n')[0]; } finally { await db.exec(`reset role; select set_config('request.headers', '', false);`); }
};
const ev = `'[{"e":"open","p":"x"}]'::jsonb`;
check('アプリからの使われ方', await call({ origin: 'capacitor://localhost' }, `select public.log_events('appsess0001', 'ios', '2026.10', ${ev})`) === 'ok');
check('ブラウザからの使われ方', await call({ origin: 'https://soramemo.jp' }, `select public.log_events('websess0001', 'ios', '2026.10', ${ev})`) === 'ok');
check('見出しなし（cron などの中から）', await call(null, `select public.log_events('nohdsess001', 'android', '2026.10', ${ev})`) === 'ok');
check('アプリからのエラー', await call({ origin: 'capacitor://localhost' }, `select public.log_error('appsess0001', 'ios', '2026.10', 'js', 'x', null)`) === 'ok');
check('ブラウザからのエラー', await call({ origin: 'https://soramemo.jp' }, `select public.log_error('websess0001', 'ios', '2026.10', 'js', 'x', null)`) === 'ok');
const ue = Object.fromEntries((await q(`select session, platform from ops.usage_events`)).map((r) => [r.session, r.platform]));
const ce = Object.fromEntries((await q(`select session, platform from ops.client_errors`)).map((r) => [r.session, r.platform]));
check('使われ方：アプリは ios_app', ue.appsess0001 === 'ios_app', ue);
check('使われ方：ブラウザは送った値のまま', ue.websess0001 === 'ios', ue);
check('使われ方：見出しなしは送った値のまま', ue.nohdsess001 === 'android', ue);
check('エラー：アプリは ios_app', ce.appsess0001 === 'ios_app', ce);
check('エラー：ブラウザは送った値のまま', ce.websess0001 === 'ios', ce);
check('anon は ops.req_platform を直接呼べない', (await call({}, `select ops.req_platform('x')`)).startsWith('ERROR'));
check('anon は ops.usage_events を読めない', (await call({}, `select count(*) from ops.usage_events`)).startsWith('ERROR'));
check('anon は ops.client_errors に書けない', (await call({}, `insert into ops.client_errors (session, kind, message) values ('a','b','c')`)).startsWith('ERROR'));
if (bad) { console.log(`NG ${bad}`); process.exit(1); }
console.log('OK all');
