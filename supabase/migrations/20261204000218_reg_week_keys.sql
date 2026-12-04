-- 機体の1週間 reg_week を速くする 2回目（12/4 PM から「本番で下がっていない・急ぎ」。data/reg-week-slow。表・列・索引・RLS は変えない）
--   本番（移行215 の後）：7日で 26ms〜9.2秒、31日で 9.2秒。手元で本番に近い量（毎日の記録 3000便×60日・全機の記録 88万行）にすると
--   移行215 の形は 31日 約300ms のうち約240ms が「毎日の記録を便名で探す」所だった。原因：
--     主キー (svc_date, flight, dep) の先頭が日付の「範囲」なので、flight = any(…) は索引の条件にならず、
--     期間の便ぜんぶ（31日で9万行）を表から読んでから、1行ずつ便名の一覧（数百）と比べていた（移行215 の t155 は小さいデータで索引に入って見えた）。
--   直し方（答えの決め方は変えない）：
--     全機の区間の「日の前後1日（期間の中だけ）×便名のありうる書き方」を鍵 keys にして、毎日の記録・時刻表を
--     主キー／一意の索引の先頭2列 (svc_date, flight) がどちらも「＝」の形で1つずつ引く（offset 0 で必ず索引で引く形にする）。
--     結ぶ相手は「同じ便名で、区間の日の前後1日」だけなので、鍵の外の便は前も使われていなかった（登録記号で読む分は今までどおり全部）。
--   手元の結果：31日 296ms → 25ms、7日 17ms → 5ms。答えは移行215 と同じ（作り物の60機×1・7・31日、t155 と t158 の作り物）。
--     時刻表の日に毎日の記録がまだないかは、not exists をやめて「その日の max を主キーの端で1行だけ見る」形に（not exists や limit 1 だと、表を全部読む形を選ぶことがあった。その日の行がない今日は特に重い。答えは同じ）。
--     あわせて、登録記号で読む所に h.reg is not null を足した（部分索引 flight_history_reg（where reg is not null）を計画が必ず使えるように。答えは同じ）。
--   影響：チェックイン（機体の1週間の画面が読む関数。返す形は同じ）。経営は関係しない。航路と機体の記録は消さない（関数だけ）。
set lock_timeout = '5s';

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
  -- 探す鍵：全機の区間の日の前後1日（期間の中だけ）×便名のありうる書き方。主キーの先頭2列 (svc_date, flight) がどちらも「＝」になる
  keys as materialized (
    select distinct dd.d, x
      from p, rl, generate_series(-1, 1) g, lateral (select rl.day + g as d) dd, unnest(public.flight_no_forms(rl.fn)) x
     where rl.odpt and rl.fn is not null and dd.d between p.d0 and p.d1
  ),
  -- ODPT の便：登録記号の索引で読む分と、鍵（区間の日の前後1日・便名の書き方）で引いて便名が合う分
  fh as (
    select h.svc_date as o_day, h.flight as o_flight, public.flight_no_norm(h.flight) as o_fn, h.dep as o_dep, h.arr as o_arr,
           h.std as o_std, h.sta as o_sta, h.atd as o_atd, h.ata as o_ata, h.atd_src as o_atd_src, h.ata_src as o_ata_src,
           h.dep_delay as o_dep_delay, h.arr_delay as o_arr_delay, h.cancelled as o_cancelled, h.diverted_to as o_div,
           h.type as o_type, h.reg as o_reg
      from p join public.flight_history h on h.reg = p.reg and h.svc_date between p.d0 and p.d1 and h.reg is not null  -- 部分索引 flight_history_reg を確実に使う
    union
    select h.*
      from keys k,
           lateral (select h.svc_date, h.flight, public.flight_no_norm(h.flight), h.dep, h.arr, h.std, h.sta, h.atd, h.ata, h.atd_src, h.ata_src,
                           h.dep_delay, h.arr_delay, h.cancelled, h.diverted_to, h.type, h.reg
                      from public.flight_history h
                     where h.svc_date = k.d and h.flight = k.x
                    offset 0) h
     where h.flight_no_norm in (select fn from want)
  ),
  -- 毎日の記録にまだない日は時刻表から（実際の時刻は ODPT の運航情報）
  fs as (
    select f.svc_date as o_day, f.flight as o_flight, public.flight_no_norm(f.flight) as o_fn, f.dep as o_dep, f.arr as o_arr,
           f.std as o_std, f.sta as o_sta, f.atd as o_atd, f.ata as o_ata,
           case when f.atd is not null then 'odpt' end as o_atd_src, case when f.ata is not null then 'odpt' end as o_ata_src,
           null::smallint as o_dep_delay, null::smallint as o_arr_delay,
           coalesce(f.dep_status ~* 'cancel' or f.arr_status ~* 'cancel', false) as o_cancelled, null::text as o_div,
           null::text as o_type, null::text as o_reg
      from keys k,
           lateral (select * from public.flight_schedule f0 where f0.svc_date = k.d and f0.flight = k.x offset 0) f
     where public.flight_no_norm(f.flight) in (select fn from want)
       and (select max(h.svc_date) from public.flight_history h where h.svc_date = f.svc_date) is null  -- 日ごとに主キーで1行だけ見る（max は索引の端を読む形になる。表を全部読む形にさせない）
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
