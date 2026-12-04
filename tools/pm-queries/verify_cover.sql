-- 毎晩の照合を全機の記録（reg_legs）だけにしたあと（12/4 data/no-opensky）、どの空港なら照合できるかを見る（読むだけ）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=verify_cover.sql（変数なし）
--   返すもの：日本の空港（ICAO のあるもの）ごとの、前の14日に全機の記録で「着いた」と分かった便の1日あたりの数・出発空港の数
--   見る所：per_day が 0 の空港に着いた便は、照合で「運航データなし」になる（航空会社の運航情報で確かめられる JAL・ANA の便は別）
--   重さ：reg_legs を日付の索引（reg_legs_day）で14日分だけ読む。一時ファイルなし
with l as (
  select arr, count(*) as n, count(distinct dep) as deps
    from public.reg_legs
   where day between (now() at time zone 'Asia/Tokyo')::date - 14 and (now() at time zone 'Asia/Tokyo')::date - 1
     and arr is not null and dep is not null
   group by arr
)
select a.iata, a.icao, a.name,
       round(coalesce(l.n, 0)::numeric / 14, 1) as per_day,
       coalesce(l.deps, 0) as deps
  from public.airports a
  left join l on l.arr = a.iata
 where a.icao ~ '^RJ|^RO' and a.iata ~ '^[A-Z]{3}$'
 order by per_day, a.iata
