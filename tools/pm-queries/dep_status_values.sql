-- ODPT の運航情報の「状況」（flight_schedule.dep_status・arr_status）にどんな値が来ているかを数える（読むだけ。12/4 #317 の「搭乗中」）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=dep_status_values.sql、params=days=3
--   返すもの：出発・到着ごとの状況の値と便の数、ゲートの入っている便の数。Boarding・FinalCall・GateClosed が出ていれば、案内板の「搭乗中」が出る
--   幅は前の days 日（日本時間）の定刻。索引 flight_schedule_std で読む
select 'dep' as dir, coalesce(f.dep_status, '（空）') as status, count(*) as flights,
       count(*) filter (where f.dep_gate is not null) as with_gate,
       count(distinct left(f.flight, 2)) as airlines
  from public.flight_schedule f
 where f.std >= now() - make_interval(days => :'days'::int) and f.std < now() + interval '1 day'
 group by 1, 2
union all
select 'arr', coalesce(f.arr_status, '（空）'), count(*), count(*) filter (where f.arr_gate is not null), count(distinct left(f.flight, 2))
  from public.flight_schedule f
 where f.std >= now() - make_interval(days => :'days'::int) and f.std < now() + interval '1 day'
 group by 1, 2
 order by 1, 3 desc
