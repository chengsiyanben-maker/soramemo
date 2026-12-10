-- ある1日（日本時間）の、緊急のコード（7700・7600・7500）を出した機体と、ダイバート・引き返し・緊急のお知らせ（12/10・移行223）
--   変数：day＝日付（例 2026-12-10）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=emergency_day.sql、params=day=2026-12-10
--   src=event は機体の記録（ダイヤにない便も）、src=alert は便の見張りのお知らせ。hits が1のものは読み違いのことがある
with p as (select :'day'::date as d)
select 'event' as src, e.callsign as flight_or_cs, e.flight, e.reg, e.type, array_to_string(e.codes, ' ') as codes, e.hits,
       e.dep, e.arr, coalesce(e.landed_iata, e.low_iata) as landed_or_low, e.first_at as at, e.landed_at, e.last_at, null::text as message
  from public.emergency_events e, p where e.day = p.d
union all
select 'alert', a.flight, a.flight, null, null, a.kind, null, a.dep, a.arr, null, a.created_at, null, a.updated_at, a.message
  from public.flight_alerts a, p
 where a.kind in ('emergency', 'divert', 'divert_landed', 'return')
   and a.created_at >= (p.d::timestamp at time zone 'Asia/Tokyo') and a.created_at < ((p.d + 1)::timestamp at time zone 'Asia/Tokyo')
order by at
