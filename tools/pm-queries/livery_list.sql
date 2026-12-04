-- 特別塗装機の一覧の確かめ（読むだけ）：表 livery_extra の足し分と、livery_sightings の最後に見えた日時
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=livery_list.sql（変数なし）
select 'extra' as sec, e.reg, e.name, e.airline, e.kind, e.src, e.from_day::text as from_day, e.until_day::text as until_day, null::text as seen_at, null::text as iata
  from public.livery_extra e
union all
select 'seen', s.reg, s.name, s.airline, null, null, null, null, to_char(s.seen_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'), s.iata
  from public.livery_sightings s
 order by 1, 2
