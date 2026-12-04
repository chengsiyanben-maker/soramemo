-- 海外の塗装機の出発の見張り（移行216）の結果を見る（読むだけ）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=livery_depart_watch.sql、params=days=7
--   返すもの：会社（頭3字）ごとの、見張った便・見つかった（普通の機体・塗装機）・最後まで見つからない・知らせた・出発地の名前を入れた数と、日ごとの引いた回数の最大
--   見る所：missed（見つからない）が多い会社は、手の一覧の出発地が実際と違う（出発の時刻がずれている）。便ごとの行を足すか、会社を外す
select left(w.callsign, 3) as prefix,
       count(*) as watched,
       count(*) filter (where w.result = 'normal') as normal,
       count(*) filter (where w.result = 'notified') as notified,
       count(*) filter (where w.result = 'near') as near,
       count(*) filter (where w.result = 'ground') as ground,
       count(*) filter (where w.result = 'missed') as missed,
       count(*) filter (where w.origin_named) as origin_named,
       round(avg(w.tries), 1) as avg_tries,
       (select max(b.calls) from public.livery_depart_budget b where b.day >= (now() at time zone 'Asia/Tokyo')::date - :'days'::int) as max_calls_per_day
  from public.livery_depart_watch w
 where w.day >= (now() at time zone 'Asia/Tokyo')::date - :'days'::int
 group by 1
 order by 2 desc
