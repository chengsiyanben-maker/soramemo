-- 案内板の推定の便で、国内便が「海外」と出るのを直す（12/24 初めての人の点検。例：宮崎発の 6J56 が羽田の到着で「海外」）
--   原因：相手の空港を、その便のいちばん新しい実績だけから決めていた。その1回だけ相手が分からないと null になり、null は海外とみなしていた
--   直し：1. 相手の空港は、56日以内で分かっている、いちばん新しい実績から（機種は今までどおり、いちばん新しい実績から）
--         2. 一度も分からないとき、国内線の会社（スカイマーク・ソラシドエア・エア・ドゥ・スターフライヤー・IBEX・ORC・FDA）は国内線として返す
--   相手が分かる便が増えるので、JAL・ANA の時刻表と重なる共同運航の便も、これまでより多く除ける
-- 表・RLS・権限・返す形は変えない（airport_board_usual を置き換えるだけ）
set lock_timeout = '5s';

create or replace function public.airport_board_usual(p_iata text, p_kind text default 'all', p_dir text default 'arr',
  p_from timestamptz default null, p_to timestamptz default null) returns jsonb
language sql stable security definer set search_path = public as $$
  with w as (
    select coalesce(p_from, now() - interval '20 minutes') as f,
           least(coalesce(p_to, now() + interval '3 hours'), coalesce(p_from, now() - interval '20 minutes') + interval '24 hours') as t,
           (case when p_dir = 'dep' then 1 else 0 end)::smallint as dh,
           (now() at time zone 'Asia/Tokyo')::date as today
  ),
  days as (
    select g::date as day from w, generate_series((w.f at time zone 'Asia/Tokyo')::date, (w.t at time zone 'Asia/Tokyo')::date, interval '1 day') g
  ),
  -- 便と日ごとに1つ：その曜日の値を先に、なければ曜日を問わない値
  c as (
    select distinct on (u.callsign, days.day) u.callsign, days.day, u.mins, u.n, u.spread, u.dow
    from w, days, public.foreign_usual u
    where u.iata = p_iata and u.dep_here = w.dh and u.dow in (extract(dow from days.day)::int, -1) and u.last_day >= w.today - 14
    order by u.callsign, days.day, (u.dow = -1)
  ),
  x as (
    select c.*, (c.day::timestamp + make_interval(mins => c.mins)) at time zone 'Asia/Tokyo' as sched,
           a.iata as al, a.iata || substring(c.callsign from '^[A-Z]{3}0*([0-9]{1,4})') as flight
    from c join public.airline_codes a on a.icao = left(c.callsign, 3) and not a.odpt
  ),
  y as (
    select x.*, lg.other, ty.type,
           case when lg.other is null then x.al <> all (array['BC', '6J', 'HD', '7G', 'FW', 'OC', 'JH'])
                else not exists (select 1 from public.airports ap where ap.iata = lg.other) end as intl
    from x, w
    left join lateral (
      select l.other from public.foreign_legs l
      where l.callsign = x.callsign and l.iata = p_iata and l.dep_here = w.dh and l.at > now() - interval '56 days' and l.event is null
        and l.other is not null
      order by l.at desc limit 1
    ) lg on true
    left join lateral (
      select l.type from public.foreign_legs l
      where l.callsign = x.callsign and l.iata = p_iata and l.dep_here = w.dh and l.at > now() - interval '56 days' and l.event is null
      order by l.at desc limit 1
    ) ty on true
    where x.sched >= w.f and x.sched <= w.t
  ),
  z as (
    select y.*, d.at as actual, d.event
    from y, w
    left join lateral (
      select l.at, l.event from public.foreign_legs l
      where l.callsign = y.callsign and l.iata = p_iata and l.dep_here = w.dh
        and l.at between y.sched - interval '3 hours' and y.sched + interval '3 hours' and l.at <= now()
      order by abs(extract(epoch from l.at - y.sched)) limit 1
    ) d on true
    where (p_kind = 'all' or (p_kind = 'intl') = y.intl)
      -- 共同運航の会社（JAL・ANA の時刻表に JL・NH の便名で載る）だけ、同じ区間・同じころの便があれば重なりとして除く。
      -- いつもの時刻は離陸・着陸の時刻なので、出発は定刻（扉を閉める時刻）の0〜45分後、到着は定刻の30分前〜15分後を同じころとみる
      and not (y.al in ('HD', '6J', '7G', 'FW', 'JH', 'OC') and y.other is not null and exists (
        select 1 from public.flight_schedule f
        where case when p_dir = 'dep'
                then f.dep = p_iata and f.arr = y.other and f.std between y.sched - interval '45 minutes' and y.sched + interval '10 minutes'
                else f.arr = p_iata and f.dep = y.other and f.std between y.sched - interval '1 day' and y.sched + interval '30 minutes'
                     and f.sta between y.sched - interval '15 minutes' and y.sched + interval '30 minutes' end))
    order by y.sched, y.flight
    limit 150
  )
  select jsonb_build_object('iata', p_iata, 'dir', case when p_dir = 'dep' then 'dep' else 'arr' end,
    'flights', coalesce((select jsonb_agg(jsonb_build_object('flight', flight, 'other', other, 'sched', sched, 'actual', actual, 'event', event,
        'aircraft', type, 'intl', intl, 'usual', true, 'n', n, 'spread', spread, 'any_dow', dow = -1) order by sched, flight) from z), '[]'::jsonb))
$$;
revoke all on function public.airport_board_usual(text, text, text, timestamptz, timestamptz) from public;
grant execute on function public.airport_board_usual(text, text, text, timestamptz, timestamptz) to anon, authenticated;

reset lock_timeout;
