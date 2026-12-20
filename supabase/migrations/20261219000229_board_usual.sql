-- 空港の時刻表に JAL・ANA 以外の会社の便も出す（12/19 本人「空港の時刻表は、他の航空会社も見れるように」）
--   JAL・ANA 以外の会社（スカイマーク・ピーチ・海外の会社など）の時刻表は、使ってよい公開データがない（11/16 の調べ：ODPT の羽田国際線の
--   データはチャレンジ限定のライセンス、成田・関西などは ODPT にない。12/19 も ODPT の航空のデータは同じ10件）。
--   そこで、すでに毎晩作っている「いつもの時刻」（foreign_usual：前の8週に機体の位置で見えた離陸・着陸の時刻の中央値。
--   曜日ごとは3回以上、曜日を問わないものは5回以上、ばらつき60分以下）を、時刻表の「推定」の行として返す。
--   airport_board_usual(p_iata, p_kind, p_dir, p_from, p_to) → { flights: [...] }
--     ・その日の曜日の値、なければ曜日を問わない値。この14日に一度も見えていない便（運休・路線の終わり）は出さない
--     ・JAL・ANA グループ（airline_codes.odpt）と、会社の分からない呼び出し符号は出さない
--     ・相手の空港と機種は、その便のいちばん新しい実績（foreign_legs）から。相手が日本の空港のときだけ分かる（海外は null）
--     ・共同運航の会社（エア・ドゥ、ソラシドエアなど）の便は、JAL・ANA の時刻表に同じ区間・同じころの便があれば出さない（重なりを除く）
--     ・今日の実績（foreign_legs。3時間ごとに作る）が、いつもの時刻の前後3時間にあれば actual（離陸・着陸の時刻）と event を付ける
--     ・範囲は p_from〜p_to（既定は20分前〜3時間先、長くても24時間）。多くて150便
--   どれも推定。定刻・欠航・出発前の遅れは分からない（画面にそう書く）
-- 表・RLS は変えない（foreign_usual に空港で引く索引を1つ足すだけ）。関数は anon・authenticated が呼べる（security definer・便の事実だけ）
-- 影響：運用タブの案内板の時刻表だけ。経営は使わない
set lock_timeout = '5s';

create index if not exists foreign_usual_iata on public.foreign_usual (iata, dep_here, dow);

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
    select x.*, lg.other, lg.type,
           lg.other is null or not exists (select 1 from public.airports ap where ap.iata = lg.other) as intl
    from x, w
    left join lateral (
      select l.other, l.type from public.foreign_legs l
      where l.callsign = x.callsign and l.iata = p_iata and l.dep_here = w.dh and l.at > now() - interval '56 days' and l.event is null
      order by l.at desc limit 1
    ) lg on true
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
