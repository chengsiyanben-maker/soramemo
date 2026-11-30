-- 役割ごと・データベースごとの時間の上限（statement_timeout など）を見る（定期の手入れ 11/30 の2回目）
--   わけ：関数に付けた「set statement_timeout」（proconfig）は、その関数を呼んだ文には効かない（本物の Postgres 16 で確かめた）。
--         Edge Function が service_role で呼ぶ関数の上限は、役割（service_role・authenticator）かデータベースの設定で決まる。
--   変数なし。流し方：Actions の「PM の読むだけの問い合わせ」で query=role_timeouts.sql
--   返すもの：役割の名前・どこの設定か（role＝全部のデータベース／db＝このデータベースだけ）・上限の設定だけ（ほかの設定は出さない）
--   設定がない役割も1行出す（timeouts が空＝その役割には上限がなく、データベース全体の値になる）
with r as (
  select rolname from pg_catalog.pg_roles
   where rolname in ('anon', 'authenticated', 'service_role', 'authenticator', 'postgres', 'pm_reader', 'supabase_admin')
),
s as (
  select coalesce(ro.rolname, '(全員)') as role_name,
         case when d.setdatabase = 0 then 'role' else 'db' end as scope,
         x.cfg
    from pg_catalog.pg_db_role_setting d
    left join pg_catalog.pg_roles ro on ro.oid = d.setrole
    cross join lateral unnest(d.setconfig) as x(cfg)
   where (d.setdatabase = 0 or d.setdatabase = (select oid from pg_catalog.pg_database where datname = current_database()))
     and (d.setrole = 0 or ro.rolname in (select rolname from r))
     and split_part(x.cfg, '=', 1) in ('statement_timeout', 'lock_timeout', 'idle_in_transaction_session_timeout', 'idle_session_timeout', 'transaction_timeout')
)
select r.rolname as role_name, s.scope, coalesce(string_agg(s.cfg, ' ' order by s.cfg), '') as timeouts
  from r left join s on s.role_name = r.rolname
 group by r.rolname, s.scope
union all
select s.role_name, s.scope, string_agg(s.cfg, ' ' order by s.cfg)
  from s where s.role_name = '(全員)'
 group by s.role_name, s.scope
 order by 1, 2
