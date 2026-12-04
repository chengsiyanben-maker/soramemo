-- 定期の手入れ 12/3：機体の1週間 reg_week を速くする（maint/2026-12-03。表・列・索引・RLS は変えない）
--   測った形（手元の Postgres 16・作り物のデータ：毎日の記録 100万行＝400日×2500便、時刻表 3日、全機の記録 31日）：
--     7日 36〜74ms → 11〜19ms、31日 110〜210ms → 38〜52ms（約3倍）。答えは前と同じ（作り物の25機×1・7・31日と t155 で、区間の集まりとまとめの数が一致）
--   直したのは2か所だけ（答えの決め方は変えない）：
--     1 毎日の記録・時刻表を便名で探すとき、便名のありうる書き方（JL103 → JL103・JL0103）を先に並べ、
--       主キー (svc_date, flight, dep) の2番目の列でも絞る。前は期間の全部の便に便名の直し（正規表現）をかけていた。
--       今までの「直した便名が同じ」の条件も残すので、結ぶ便は前と変わらない。
--     2 突き合わせの元 od を1回だけ作る（as materialized）。前は全機の区間ごとに時刻表を読み直していた。
--   新しい索引は作らない（式の索引でも速くなるが、400日分で約30MB 増えるため。無料枠を食わない形を選んだ）。
--   影響：チェックイン（機体の1週間の画面が読む関数。返す形は同じ）。経営は関係しない。航路と機体の記録は消さない（関数だけ）。
set lock_timeout = '5s';

-- 便名のありうる書き方をすべて返す（flight_no_norm の逆。数字は1〜4けた、表の check と同じ）。正しくない形は空の配列
create or replace function public.flight_no_forms(p text) returns text[]
language sql immutable parallel safe as $$
  select coalesce(array_agg(m[1] || lpad(m[2], k, '0') || m[3] order by k), '{}')
    from regexp_match(public.flight_no_norm(btrim(p)), '^([A-Z0-9]{2})([0-9]{1,4})([A-Z]?)$') m,
         generate_series(1, 4) k
   where m is not null and k >= length(m[2])
$$;

create or replace function public.reg_week(p_reg text, p_days int default 7) returns jsonb
language sql stable security definer set search_path = public as $$
  with p as (
    select upper(btrim(p_reg)) as reg,
           (now() at time zone 'Asia/Tokyo')::date as d1,
           (now() at time zone 'Asia/Tokyo')::date - (least(greatest(coalesce(p_days, 7), 1), 31) - 1) as d0
     where upper(btrim(coalesce(p_reg, ''))) ~ '^[A-Z0-9-]{2,10}$'
  ),
  -- 全機の記録（主キー (reg, day, callsign) の先頭で読む）
  rl as (
    select r.day, r.callsign, r.dep, r.arr, r.type, r.first_at, r.last_at,
           coalesce(ac.odpt, false) as odpt,
           case when ac.iata is not null then public.flight_no_norm(ac.iata || substring(r.callsign from 4)) end as fn
      from p
      join public.reg_legs r on r.reg = p.reg and r.day between p.d0 and p.d1
      left join public.airline_codes ac on ac.icao = left(r.callsign, 3)
     order by r.first_at
     limit 300
  ),
  want as (select distinct fn from rl where odpt and fn is not null),
  -- ODPT の便：登録記号の索引で読む分と、その期間の日の中で便名が合う分
  fh as (
    select h.svc_date as o_day, h.flight as o_flight, public.flight_no_norm(h.flight) as o_fn, h.dep as o_dep, h.arr as o_arr,
           h.std as o_std, h.sta as o_sta, h.atd as o_atd, h.ata as o_ata, h.atd_src as o_atd_src, h.ata_src as o_ata_src,
           h.dep_delay as o_dep_delay, h.arr_delay as o_arr_delay, h.cancelled as o_cancelled, h.diverted_to as o_div,
           h.type as o_type, h.reg as o_reg
      from p join public.flight_history h on h.reg = p.reg and h.svc_date between p.d0 and p.d1
    union
    select h.svc_date, h.flight, public.flight_no_norm(h.flight), h.dep, h.arr, h.std, h.sta, h.atd, h.ata, h.atd_src, h.ata_src,
           h.dep_delay, h.arr_delay, h.cancelled, h.diverted_to, h.type, h.reg
      from p join public.flight_history h on h.svc_date between p.d0 and p.d1 and h.flight = any(array(select x from want, unnest(public.flight_no_forms(want.fn)) x))
     where exists (select 1 from want) and public.flight_no_norm(h.flight) in (select fn from want)
  ),
  -- 毎日の記録にまだない日は時刻表から（実際の時刻は ODPT の運航情報）
  fs as (
    select f.svc_date as o_day, f.flight as o_flight, public.flight_no_norm(f.flight) as o_fn, f.dep as o_dep, f.arr as o_arr,
           f.std as o_std, f.sta as o_sta, f.atd as o_atd, f.ata as o_ata,
           case when f.atd is not null then 'odpt' end as o_atd_src, case when f.ata is not null then 'odpt' end as o_ata_src,
           null::smallint as o_dep_delay, null::smallint as o_arr_delay,
           coalesce(f.dep_status ~* 'cancel' or f.arr_status ~* 'cancel', false) as o_cancelled, null::text as o_div,
           null::text as o_type, null::text as o_reg
      from p join public.flight_schedule f on f.svc_date between p.d0 and p.d1 and f.flight = any(array(select x from want, unnest(public.flight_no_forms(want.fn)) x))
     where exists (select 1 from want) and public.flight_no_norm(f.flight) in (select fn from want)
       and not exists (select 1 from public.flight_history h where h.svc_date = f.svc_date)
  ),
  od as materialized (select * from fh union all select * from fs),
  -- 全機の区間を ODPT の便に結ぶ（いちばん近い1つ）
  m as (
    select rl.*, o.*
      from rl
      left join lateral (
        select od.* from od
         where rl.odpt and od.o_fn = rl.fn and od.o_day between rl.day - 1 and rl.day + 1
           and (rl.dep is null or od.o_dep = rl.dep)
           and (rl.arr is null or od.o_arr = rl.arr or od.o_div = rl.arr)
           and abs(extract(epoch from (coalesce(od.o_atd, od.o_std) - rl.first_at))) < 4 * 3600
         order by abs(extract(epoch from (coalesce(od.o_atd, od.o_std) - rl.first_at)))
         limit 1
      ) o on true
  ),
  legs as (
    -- 1 全機の記録の区間
    select m.day,
           case when m.o_flight is not null then 'odpt' when m.odpt then 'nomatch' else 'no_odpt' end as kind,
           coalesce(m.o_flight, m.fn) as flight, m.callsign,
           coalesce(m.o_dep, m.dep) as dep, coalesce(m.o_div, m.o_arr, m.arr) as arr,
           case when m.o_flight is not null then m.o_std end as std, case when m.o_flight is not null then m.o_sta end as sta,
           coalesce(m.o_atd, m.first_at) as atd, coalesce(m.o_ata, m.last_at) as ata,
           case when m.o_atd is not null then coalesce(m.o_atd_src, 'odpt') else 'adsb' end as atd_src,
           case when m.o_ata is not null then coalesce(m.o_ata_src, 'odpt') else 'adsb' end as ata_src,
           case when m.o_flight is not null then coalesce(m.o_dep_delay, round(extract(epoch from (m.o_atd - m.o_std)) / 60)::int) end as dep_delay,
           case when m.o_flight is not null then coalesce(m.o_arr_delay, round(extract(epoch from (m.o_ata - m.o_sta)) / 60)::int) end as arr_delay,
           coalesce(m.o_cancelled, false) as cancelled, m.o_div as diverted_to, coalesce(m.type, m.o_type) as type,
           m.odpt, m.o_flight is not null as matched
      from m
    union all
    -- 2 登録記号つきの ODPT の便で、全機の記録に結ばれなかったもの（受信の穴など）
    select fh.o_day, 'odpt', fh.o_flight, null, fh.o_dep, coalesce(fh.o_div, fh.o_arr), fh.o_std, fh.o_sta, fh.o_atd, fh.o_ata,
           fh.o_atd_src, fh.o_ata_src,
           coalesce(fh.o_dep_delay, round(extract(epoch from (fh.o_atd - fh.o_std)) / 60)::int),
           coalesce(fh.o_arr_delay, round(extract(epoch from (fh.o_ata - fh.o_sta)) / 60)::int),
           fh.o_cancelled, fh.o_div, fh.o_type, true, true
      from fh, p
     where fh.o_reg = p.reg
       and not exists (select 1 from m where m.o_day = fh.o_day and m.o_flight = fh.o_flight and m.o_dep = fh.o_dep)
  ),
  -- ODPT にない会社の区間：到着の空港のいつもの着陸の時刻（その曜日 → 曜日を問わない、の順）
  fin as (
    select l.*,
           coalesce(l.atd_src = 'adsb' or l.ata_src = 'adsb' or l.kind <> 'odpt', false) as est,
           u.mins as u_mins, u.n as u_n
      from legs l
      left join lateral (
        select fu.mins, fu.n from public.foreign_usual fu
         where l.kind = 'no_odpt' and fu.callsign = l.callsign and fu.iata = l.arr and fu.dep_here = 0
           and fu.dow in (extract(dow from l.day)::int, -1)
         order by fu.dow desc limit 1
      ) u on true
  )
  select case when (select reg from p) is null then jsonb_build_object('reg', null, 'error', 'bad_reg') else
    jsonb_build_object(
      'reg', (select reg from p), 'from', (select d0 from p), 'to', (select d1 from p),
      'odpt', exists (select 1 from fin where kind = 'odpt'),
      'summary', jsonb_build_object(
        'legs', (select count(*) from fin where not cancelled),
        'air_min', coalesce((select sum(round(extract(epoch from (ata - atd)) / 60))::int from fin
                              where not cancelled and ata > atd and ata - atd < interval '20 hours'), 0),
        'late15', (select count(*) from fin where kind = 'odpt' and not cancelled and arr_delay >= 15),
        'est', (select count(*) from fin where est and not cancelled)),
      'legs', coalesce((select jsonb_agg(jsonb_build_object(
          'day', o.day, 'kind', o.kind, 'flight', o.flight, 'callsign', o.callsign, 'dep', o.dep, 'arr', o.arr,
          'std', o.std, 'sta', o.sta, 'atd', o.atd, 'ata', o.ata, 'atd_src', o.atd_src, 'ata_src', o.ata_src,
          'dep_delay', o.dep_delay, 'arr_delay', o.arr_delay, 'cancelled', o.cancelled, 'diverted_to', o.diverted_to,
          'type', o.type, 'est', o.est,
          'usual_arr', case when o.u_mins is not null then lpad((o.u_mins / 60)::text, 2, '0') || ':' || lpad((o.u_mins % 60)::text, 2, '0') end,
          'usual_n', o.u_n,
          'usual_late', case when o.u_mins is not null and o.ata is not null then
              ((((extract(hour from o.ata at time zone 'Asia/Tokyo') * 60 + extract(minute from o.ata at time zone 'Asia/Tokyo'))::int
                 - o.u_mins + 720) % 1440 + 1440) % 1440) - 720 end)
        order by o.day desc, coalesce(o.atd, o.std)) from fin o), '[]'::jsonb))
  end
$$;
revoke all on function public.reg_week(text, int) from public;
grant execute on function public.reg_week(text, int) to anon, authenticated;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'pm_reader') then
    grant execute on function public.reg_week(text, int) to pm_reader;
  end if;
end $$;

reset lock_timeout;
