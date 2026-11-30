-- 週の点検 その1：表の大きさ・行数の見込み・死んだ行・全部読みの回数・使われていない索引（11/30 定期の手入れ）
--   読むのは統計（pg_stat_*・pg_class）だけ。表の中身は読まない（行数は見込み）。小さい集まりの並べ替えだけなので軽い
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=weekly_tables.sql（変数なし）
--   「伸び」は統計を取り始めた時刻（db の行の note）からの数。前の週の結果と引き算して見る
--   列：kind・name・size_b（バイト）・rows_est（行数の見込み）・dead（死んだ行）・ins（足した行／索引は使った回数）・
--       upd_del（直した＋消した行）・seq（全部読みの回数）・seq_rows（全部読みで読んだ行）・note
with
db as (
  select 'db'::text as kind, current_database()::text as name,
         pg_database_size(current_database())::bigint as size_b,
         null::bigint as rows_est, null::bigint as dead, null::bigint as ins, null::bigint as upd_del,
         null::bigint as seq, null::bigint as seq_rows,
         ('stats_from=' || coalesce(to_char((select stats_reset from pg_stat_database where datname = current_database())
                                     at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'), '-'))::text as note
),
tbl as (
  select 'table'::text as kind, (s.schemaname || '.' || s.relname)::text as name,
         pg_total_relation_size(s.relid)::bigint as size_b,
         greatest(c.reltuples, 0)::bigint as rows_est,
         s.n_dead_tup::bigint as dead, s.n_tup_ins::bigint as ins, (s.n_tup_upd + s.n_tup_del)::bigint as upd_del,
         coalesce(s.seq_scan, 0)::bigint as seq, coalesce(s.seq_tup_read, 0)::bigint as seq_rows,
         ('idx=' || pg_indexes_size(s.relid) ||
          ' toast=' || coalesce(pg_total_relation_size(nullif(c.reltoastrelid, 0)), 0) ||
          ' vac=' || coalesce(to_char(greatest(s.last_autovacuum, s.last_vacuum) at time zone 'Asia/Tokyo', 'MM-DD HH24:MI'), '-'))::text as note
    from pg_stat_user_tables s
    join pg_class c on c.oid = s.relid
   where s.schemaname in ('public', 'ops', 'cron', 'storage', 'auth')
   order by pg_total_relation_size(s.relid) desc
   limit 60
),
-- 統計を取り始めてから1度も使われていない索引（主キー・一意は除く）
idx as (
  select 'unused_index'::text as kind, (s.schemaname || '.' || s.indexrelname)::text as name,
         pg_relation_size(s.indexrelid)::bigint as size_b,
         null::bigint as rows_est, null::bigint as dead, s.idx_scan::bigint as ins, null::bigint as upd_del,
         null::bigint as seq, null::bigint as seq_rows,
         ('on ' || s.relname)::text as note
    from pg_stat_user_indexes s
    join pg_index i on i.indexrelid = s.indexrelid
   where s.schemaname in ('public', 'ops') and s.idx_scan = 0 and not i.indisunique and not i.indisprimary
   order by pg_relation_size(s.indexrelid) desc
   limit 30
)
select * from db
union all select * from tbl
union all select * from idx
order by 1, 3 desc nulls last
