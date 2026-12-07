-- データベースの大きさの上位（読むだけ・12/7 PM）。表・索引・TOAST を合わせた大きさ
select n.nspname as schema, c.relname as name,
       pg_size_pretty(pg_total_relation_size(c.oid)) as total,
       pg_size_pretty(pg_relation_size(c.oid)) as heap,
       pg_size_pretty(pg_indexes_size(c.oid)) as idx,
       c.reltuples::bigint as rows_est,
       pg_total_relation_size(c.oid) as bytes
  from pg_class c join pg_namespace n on n.oid = c.relnamespace
 where c.relkind in ('r','m') and n.nspname not in ('pg_catalog','information_schema')
 order by pg_total_relation_size(c.oid) desc
 limit 25
