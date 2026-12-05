// 定期の手入れ 12/5（移行なし。テストだけ）：ストアの審査の前の「表の守り」の見張り
//   全部の移行を流した最後の形で、次を確かめる。新しい表や関数で忘れたら、ここで落ちて気づける。
//   1. 退会：利用者の id を持つ列（uuid で user・uid・owner・friend・seller・buyer・investor・leader・target・op_id など）は、
//      どれも auth.users を on delete cascade か set null で参照している（Apple の審査の「アカウントの削除」。delete-account は
//      auth.users を消すだけで、各表は連鎖で消える作り）。ops の運営の列（admin_id・updated_by）だけは例外の一覧
//   2. 連鎖で消える表を、no action / restrict で参照している外部キーがない（あると退会が途中で止まる）
//   3. public・co3 の表は、どれも RLS が有効
//   4. anon はどの表にも insert・update・delete できない（書くのは関数か authenticated の RLS 越し）
//   5. security definer の関数は、どれも search_path を決めている
//   6. public（だれでも）が実行できる security definer の関数は、わかっている一覧だけ（ops・co3 は API から見えない）
//   7. 列・式・条件・演算子がまったく同じ索引が2つない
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
const USER_SCHEMAS = `('public', 'co3', 'ops')`;

// 1. 利用者の id を持つ列
const USER_COL = `(user|uid|owner|friend|seller|buyer|investor|leader|target|member|partner|author|player|admin_id|_by$|^op_id$)`;
const EXCEPT = ['ops.admin_actions.admin_id', 'ops.airport_notices.updated_by', 'ops.flags.updated_by'];   // 運営（本人）の操作の記録。利用者の記録ではない
const cols = await q(`
select n.nspname || '.' || c.relname || '.' || a.attname col,
       (select string_agg(k.confdeltype::text, '') from pg_constraint k
         where k.contype = 'f' and k.conrelid = c.oid and a.attnum = any (k.conkey) and k.confrelid = 'auth.users'::regclass) del
  from pg_attribute a join pg_class c on c.oid = a.attrelid join pg_namespace n on n.oid = c.relnamespace
 where c.relkind in ('r', 'p') and a.attnum > 0 and not a.attisdropped and a.atttypid = 'uuid'::regtype
   and n.nspname in ${USER_SCHEMAS} and a.attname ~ '${USER_COL}'`);
check('利用者の id の列が見つかる（45個より多い）', cols.length > 45, cols.length);
const noFk = cols.filter((r) => !r.del && !EXCEPT.includes(r.col)).map((r) => r.col);
check('利用者の id の列は、どれも auth.users への外部キーがある（退会で残らない）', noFk.length === 0, noFk);
const badDel = cols.filter((r) => r.del && !/^[cn]+$/.test(r.del)).map((r) => [r.col, r.del]);
check('その外部キーは、どれも on delete cascade か set null（退会を止めない）', badDel.length === 0, badDel);
const exGone = EXCEPT.filter((e) => !cols.some((r) => r.col === e));
check('例外の一覧の列がまだある（なくなったら一覧から外す）', exGone.length === 0, exGone);
const allFk = await q(`select c.conrelid::regclass::text t, c.confdeltype d from pg_constraint c where c.contype = 'f' and c.confrelid = 'auth.users'::regclass`);
const badAll = allFk.filter((r) => !'cn'.includes(r.d));
check('auth.users を参照する外部キーは、どれも cascade か set null', badAll.length === 0, badAll);

// 2. 連鎖で消える表を止める外部キー（何段でも）
const block = await q(`
with recursive gone(rel) as (
  select c.conrelid from pg_constraint c where c.contype = 'f' and c.confrelid = 'auth.users'::regclass and c.confdeltype = 'c'
  union
  select c.conrelid from pg_constraint c join gone g on c.confrelid = g.rel where c.contype = 'f' and c.confdeltype = 'c'
)
select c.conrelid::regclass::text t, c.conname, c.confrelid::regclass::text ref
  from pg_constraint c join gone g on c.confrelid = g.rel where c.contype = 'f' and c.confdeltype in ('a', 'r')`);
check('連鎖で消える表を no action・restrict で参照する外部キーがない', block.length === 0, block);

// 3. RLS
const noRls = await q(`select n.nspname || '.' || c.relname t from pg_class c join pg_namespace n on n.oid = c.relnamespace
 where c.relkind in ('r', 'p') and n.nspname in ('public', 'co3') and not c.relrowsecurity`);
check('public・co3 の表は、どれも RLS が有効', noRls.length === 0, noRls.map((r) => r.t));
const opsApi = await q(`select r from unnest(array['anon', 'authenticated']) r where has_schema_privilege(r, 'ops', 'usage') or has_schema_privilege(r, 'co3', 'usage')`);
check('ops・co3 は anon・authenticated から見えない（RLS のない ops.flags・ops.rate_limits が届かない）', opsApi.length === 0, opsApi);

// 4. anon の書く権限
const anonW = await q(`select n.nspname || '.' || c.relname t from pg_class c join pg_namespace n on n.oid = c.relnamespace
 where c.relkind in ('r', 'p', 'v', 'm') and n.nspname in ${USER_SCHEMAS}
   and (has_table_privilege('anon', c.oid, 'insert') or has_table_privilege('anon', c.oid, 'update') or has_table_privilege('anon', c.oid, 'delete'))`);
check('anon はどの表にも insert・update・delete できない', anonW.length === 0, anonW.map((r) => r.t));

// 5. search_path
const noPath = await q(`select n.nspname || '.' || p.proname f from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where p.prosecdef and n.nspname in ${USER_SCHEMAS}
   and not exists (select 1 from unnest(p.proconfig) x where x like 'search_path=%')`);
check('security definer の関数は、どれも search_path を決めている', noPath.length === 0, noPath.map((r) => r.f));

// 6. だれでも実行できる security definer
const PUBLIC_OK = ['public.app_status', 'public.co_size', 'public.taxi_in_min'];   // 運用の札・空港の大きさ・地上走行の分。利用者のデータを返さない
const pub = (await q(`select n.nspname || '.' || p.proname f from pg_proc p join pg_namespace n on n.oid = p.pronamespace
 where p.prosecdef and n.nspname = 'public' and has_function_privilege('public', p.oid, 'execute') order by 1`)).map((r) => r.f);
const pubNew = pub.filter((f) => !PUBLIC_OK.includes(f));
check('public（だれでも）が実行できる security definer の関数は、わかっている3つだけ', pubNew.length === 0, pubNew);

// 7. 重複した索引
const dup = await q(`select a.indrelid::regclass::text t, a.indexrelid::regclass::text i1, b.indexrelid::regclass::text i2
  from pg_index a join pg_index b on a.indrelid = b.indrelid and a.indexrelid < b.indexrelid
   and a.indkey::text = b.indkey::text and a.indclass::text = b.indclass::text
   and coalesce(pg_get_expr(a.indexprs, a.indrelid), '') = coalesce(pg_get_expr(b.indexprs, b.indrelid), '')
   and coalesce(pg_get_expr(a.indpred, a.indrelid), '') = coalesce(pg_get_expr(b.indpred, b.indrelid), '')
  join pg_class c on c.oid = a.indrelid join pg_namespace n on n.oid = c.relnamespace where n.nspname in ${USER_SCHEMAS}`);
check('列・式・条件がまったく同じ索引が2つない', dup.length === 0, dup);

console.log(bad ? `NG ${bad}` : 't160 すべて OK');
process.exit(bad ? 1 : 0);
