-- 本番の「表の守り」の点検（定期の手入れ 12/5・ストアの審査の前）。t160 と同じことを本番の形で見る
--   わけ：テストは移行のファイルから作った形を見る。本番に画面（ダッシュボード）で作った表・権限があれば、ここでだけ分かる
--   変数なし。流し方：Actions の「PM の読むだけの問い合わせ」で query=schema_guard.sql
--   返すもの：問題のある所だけ1行ずつ（kind・名前・中身）。0行なら全部よい
--     no_rls        public・co3 の表で RLS が無効
--     anon_write    anon が insert・update・delete できる表
--     user_no_fk    利用者の id の列（uuid）で auth.users への外部キーがない（退会で残る）
--     user_fk_block auth.users への外部キーが cascade・set null でない（退会が止まる）
--     definer_path  definer の関数で search_path を決めていない
--     definer_pub   だれでも実行できる definer の関数（わかっている3つ以外）
--     dup_index     列・式・条件がまったく同じ索引
--   中身はカタログ（pg_catalog）だけを読む。利用者の表の行は読まない。重くない
with t as (
  select c.oid, n.nspname, c.relname, c.relkind, c.relrowsecurity
    from pg_catalog.pg_class c join pg_catalog.pg_namespace n on n.oid = c.relnamespace
   where n.nspname in ('public', 'co3', 'ops') and c.relkind in ('r', 'p', 'v', 'm')
),
ucol as (
  select t.nspname || '.' || t.relname || '.' || a.attname as col,
         (select string_agg(k.confdeltype::text, '') from pg_catalog.pg_constraint k
           where k.contype = 'f' and k.conrelid = t.oid and a.attnum = any (k.conkey) and k.confrelid = 'auth.users'::regclass) as del
    from t join pg_catalog.pg_attribute a on a.attrelid = t.oid
   where t.relkind in ('r', 'p') and a.attnum > 0 and not a.attisdropped and a.atttypid = 'uuid'::regtype
     and a.attname ~ '(user|uid|owner|friend|seller|buyer|investor|leader|target|member|partner|author|player|^op_id$)'
),
f as (
  select n.nspname || '.' || p.proname as fn, p.oid, p.proconfig
    from pg_catalog.pg_proc p join pg_catalog.pg_namespace n on n.oid = p.pronamespace
   where p.prosecdef and n.nspname in ('public', 'co3', 'ops')
)
select 'no_rls' as kind, nspname || '.' || relname as name, '' as detail
  from t where relkind in ('r', 'p') and nspname in ('public', 'co3') and not relrowsecurity
union all
select 'anon_write', nspname || '.' || relname,
       concat_ws(',', case when has_table_privilege('anon', oid, 'insert') then 'insert' end,
                      case when has_table_privilege('anon', oid, 'update') then 'update' end,
                      case when has_table_privilege('anon', oid, 'delete') then 'delete' end)
  from t where has_table_privilege('anon', oid, 'insert') or has_table_privilege('anon', oid, 'update') or has_table_privilege('anon', oid, 'delete')
union all
select 'user_no_fk', col, '' from ucol where del is null
union all
select 'user_fk_block', c.conrelid::regclass::text, c.conname || ' ' || c.confdeltype::text
  from pg_catalog.pg_constraint c where c.contype = 'f' and c.confrelid = 'auth.users'::regclass and c.confdeltype not in ('c', 'n')
union all
select 'definer_path', fn, '' from f where not exists (select 1 from unnest(f.proconfig) x where x like 'search_path=%')
union all
select 'definer_pub', fn, '' from f
 where fn like 'public.%' and fn not in ('public.app_status', 'public.co_size', 'public.taxi_in_min') and has_function_privilege('public', f.oid, 'execute')
union all
select 'dup_index', a.indrelid::regclass::text, a.indexrelid::regclass::text || ' = ' || b.indexrelid::regclass::text
  from pg_catalog.pg_index a join pg_catalog.pg_index b on a.indrelid = b.indrelid and a.indexrelid < b.indexrelid
   and a.indkey::text = b.indkey::text and a.indclass::text = b.indclass::text
   and coalesce(pg_get_expr(a.indexprs, a.indrelid), '') = coalesce(pg_get_expr(b.indexprs, b.indrelid), '')
   and coalesce(pg_get_expr(a.indpred, a.indrelid), '') = coalesce(pg_get_expr(b.indpred, b.indrelid), '')
 where a.indrelid in (select oid from t)
 order by 1, 2
