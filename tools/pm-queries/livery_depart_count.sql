-- 出発したときの確かめ（docs/pm/report-livery-depart.md の 2）で、1日に何回 adsb.lol を引くことになるかを見積もる（読むだけ）
--   変数：prefixes＝呼び出し符号の頭3字を + で区切る（海外の会社の塗装機を持つ会社。例 BAW+AAL+EVA+AIC+ACA+THA+HAL+HVN+UAL。40字まで。カンマは pm_query.mjs の変数の決まりで断られる）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=livery_depart_count.sql、params=prefixes=BAW+AAL+EVA+AIC+ACA+THA+HAL+HVN+UAL
--   返すもの：頭3字ごとの、前の14日に日本の空港へ着いた便（foreign_legs・dep_here=0）の1日あたりの数と、呼び出し符号の数
--   見る所：合計の per_day × 3（15・30・60分後）が 200 を大きく超えるなら、引く会社か回数を絞る
select left(f.callsign, 3) as prefix,
       round(count(*)::numeric / 14, 1) as per_day,
       count(distinct f.callsign) as callsigns
  from public.foreign_legs f
 where f.dep_here = 0
   and f.day between (now() at time zone 'Asia/Tokyo')::date - 14 and (now() at time zone 'Asia/Tokyo')::date - 1
   and left(f.callsign, 3) = any(string_to_array(upper(:'prefixes'), '+'))
 group by 1
 order by 2 desc
