-- 古い記録をファイル置き場へ移すときの、1日分の大きさの見込み（docs/pm/maint/cold-day-size.sql の pm_reader 版・11/30）
--   前の日（日本時間）の1日分を、表ごとに行数と大きさで出す。どれも日付の索引で引くので軽い。何も書き換えない
--   全機の航跡（airport_tracks_all）は pm_reader が読めないので weekly_jobs.sql の cold_day の行で見る
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=cold_day_size.sql（変数なし）
with d as (select ((now() at time zone 'Asia/Tokyo')::date - 1) as day)
select 'reg_legs' as tbl, count(*) as rows, coalesce(sum(pg_column_size(x.*)), 0)::bigint as size_b, null::int as max_pts
  from d, public.reg_legs x where x.day = d.day
union all
select 'flight_history', count(*), coalesce(sum(pg_column_size(x.*)), 0)::bigint, null
  from d, public.flight_history x where x.svc_date = d.day
union all
select 'flight_tracks', count(*), coalesce(sum(pg_column_size(x.pts)) + count(*) * 64, 0)::bigint, max(length(x.pts))
  from d, public.flight_tracks x where x.svc_date = d.day
