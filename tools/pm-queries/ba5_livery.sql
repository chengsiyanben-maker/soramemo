-- BA5（ロンドン→羽田）の塗装機の知らせが出なかった理由を確かめる（データ担当・data/g-ymmt-livery・12/3）
--   変数：day＝日本時間の日付（例 2026-12-03）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=ba5_livery.sql、params=day=2026-12-03
--   見る所（sec ごと）：
--     1 その日と前の日の BAW5 の機体（reg_legs）。first_at が日本のまわりの円で初めて見えた時刻
--     2 BAW5 の着陸（foreign_legs）と、その便の区間で初めて見えてから着陸までの分（mins_seen。dep の列は結んだ区間の登録記号）。約100分（＝1,500km）より短ければ、
--       一覧に載っていても早めの知らせは間に合わず、着陸の数分前の知らせだけになる
--     3 BA のワンワールド塗装の候補4機（G-YMMR・G-YMMT・G-YMMU・G-YMME）が前の60日に日本へ来た日と便
--     4 livery_sightings に残った塗装機（一覧に載っている機体だけが残る。G-YMMR が本番の一覧に入ったのは 11/19 の反映（#131）なので、
--       11/3・11/13 の G-YMMR は残っていなくてよい。11/19 より後に来ていなければ空のまま）
with p as (select :'day'::date as d),
s1 as (
  select '1' as sec, r.day::text as day, r.reg, r.callsign, r.dep, r.arr,
         to_char(r.first_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI') as t1,
         to_char(r.last_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI') as t2, null::text as mins_seen
    from public.reg_legs r, p
   where r.callsign in ('BAW5', 'BAW6') and r.day between p.d - 1 and p.d
),
s2 as (
  -- 着陸に結ぶのは「同じ呼び出し符号で、着陸の前に見え始め、最後に見えたのが着陸の前後30分の区間」の1つだけ（12/3 直し：
  --   前は前の日の BAW5 の区間まで混ぜて min を取ったので、1,574 分のような大きすぎる数が出た）
  select '2' as sec, f.day::text, f.reg, f.callsign, r.reg as dep, f.iata as arr,
         to_char(r.first_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI') as t1,
         to_char(f.at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI') as t2,
         round(extract(epoch from (f.at - r.first_at)) / 60)::text as mins_seen
    from public.foreign_legs f
    cross join p
    left join lateral (
      select r.reg, r.first_at from public.reg_legs r
       where r.callsign = f.callsign and r.day between f.day - 1 and f.day
         and r.first_at <= f.at and r.last_at between f.at - interval '30 minutes' and f.at + interval '30 minutes'
         and (f.reg is null or r.reg = f.reg)
       order by abs(extract(epoch from (r.last_at - f.at))) limit 1
    ) r on true
   where f.callsign = 'BAW5' and f.dep_here = 0 and f.day between p.d - 1 and p.d
),
s3 as (
  select '3' as sec, r.day::text, r.reg, r.callsign, r.dep, r.arr,
         to_char(r.first_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'),
         to_char(r.last_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'), null::text
    from public.reg_legs r, p
   where r.reg in ('G-YMMR', 'G-YMMT', 'G-YMMU', 'G-YMME') and r.day between p.d - 60 and p.d
),
s4 as (
  select '4' as sec, null::text, l.reg, l.callsign, null::text, l.iata,
         to_char(l.seen_at at time zone 'Asia/Tokyo', 'YYYY-MM-DD HH24:MI'), l.name, null::text
    from public.livery_sightings l
   where l.reg like 'G-%'
)
select * from s1
union all select * from s2
union all select * from s3
union all select * from s4
order by 1, 2, 7
