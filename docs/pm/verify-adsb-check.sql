-- 照合を全機の記録だけにする前後で、照合の結果がどう変わるかを見る（読むだけ・本人が SQL Editor に貼って流す）
--   利用者の便（flights）を読むので pm_reader では流せない。返すのは空港ごと・結果ごとの数だけ（だれの便かは出ない）
--   入れる前に1回、入れて1週間後にもう1回流して、2つを比べる（「運航データなし」が増えた空港がないか）
--   重さ：flights の前の30日だけ。一時ファイルなし
set local statement_timeout = '30s';
select t.iata as arr,
       count(*) as flights,
       count(*) filter (where f.status = 'verified' and f.verify_note like '%一致')            as by_track,     -- 全機の記録（前は OpenSky）で一致
       count(*) filter (where f.status = 'verified' and f.verify_note like '航空会社の運航情報%') as by_airline,   -- ODPT の実際の時刻で確認
       count(*) filter (where f.status = 'no_data')                                           as no_data,
       count(*) filter (where f.status in ('provisional', 'with_flight_no') and f.verify_attempts > 0) as unmatched_retry,
       count(*) filter (where f.status in ('provisional', 'with_flight_no') and f.verify_attempts = 0) as not_yet
  from public.flights f
  join public.airports t on t.id = f.to_airport
 where f.arr_at >= now() - interval '30 days'
 group by 1
 order by flights desc;
