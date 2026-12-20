-- 空港の時刻表の「続きを見る」（12/19 本人「もっと先の便まで見られるように」）
--   案内板 airport_board の next_arr・next_dep は「3時間先まで・12便」なので、羽田のような大きな空港では30分ほど先で切れる。
--   夜遅くは便がなく「ありません」だけになり、翌朝の便も出ない。
--   そこで、その続き（ある時刻より後の便）を、同じ並べ方（到着＝着く時刻、出発＝離陸の時刻）で、何便かずつ返す関数を足す。
--   1便の形は airport_board の next_arr・next_dep と同じ（それに cancelled を足す。欠航の便も入れる）
--   p_after・p_after_flight：ここより後（時刻が同じなら便名が後）の便から。p_after が空なら今から
--   範囲は p_after から24時間（flight_schedule には今日と明日の分がある）。p_limit は 1〜40（既定 20）
--   答え：{ flights: [...], more: 続きがあるか }
-- airport_board は変えない（別の PR #360 が作り直しているので重ならないように別の関数にする）。表・RLS も変えない
-- 関数は anon・authenticated が呼べる（security definer・公開の便の事実だけ。airport_board と同じ）
-- 影響：運用タブの案内板の時刻表だけ。経営は使わない
set lock_timeout = '5s';

create or replace function public.airport_board_more(p_iata text, p_kind text default 'all', p_dir text default 'arr',
  p_after timestamptz default null, p_after_flight text default '', p_limit int default 20) returns jsonb
language sql stable security definer set search_path = public as $$
  with a as (select coalesce(p_after, now()) as t0, coalesce(p_after_flight, '') as f0, least(greatest(coalesce(p_limit, 20), 1), 40) as n),
  tx as (select public.taxi_out_min(p_iata) as m),
  s as (
    select f.flight, f.dep, f.arr, f.std, f.sta, f.etd, f.eta, f.atd, f.ata, f.aircraft, f.dep_status, f.dep_gate, f.arr_gate,
      case when coalesce((w.state ->> 'takeoff_est')::boolean, true) = false then public.inferred_time(w.state, 'takeoff_at') end as atd_inf,
      case when w.state ->> 'landed_iata' = f.arr then public.inferred_time(w.state, 'landed_at') end as ata_inf,
      case when w.state ->> 'phase' = 'air' then public.inferred_time(w.state, 'eta') end as eta_inf,
      coalesce(f.dep_status ~* 'cancel' or f.arr_status ~* 'cancel', false) as cancelled,
      not exists (select 1 from public.airports x where x.iata = case when p_dir = 'dep' then f.arr else f.dep end) as intl
    from a, public.flight_schedule f left join public.flight_watch w on w.schedule_id = f.id
    where (case when p_dir = 'dep' then f.dep = p_iata else f.arr = p_iata end)
      and f.std > a.t0 - interval '20 hours' and f.std < a.t0 + interval '24 hours'
  ),
  r as (
    select s.*,
      case when p_dir = 'dep' then coalesce(atd_inf, coalesce(atd, etd, std) + make_interval(secs => tx.m * 60))
           else coalesce(ata, ata_inf, eta, eta_inf, sta) end as t,
      atd_inf is not null as tko_actual, tx.m as taxi
    from s, tx
    where (p_kind = 'all' or (p_kind = 'intl') = intl)
      and (case when p_dir = 'dep' then std else sta end) > now() - interval '6 hours'
  ),
  pick as (
    select r.* from r, a
    where (r.t > a.t0 or (r.t = a.t0 and r.flight > a.f0)) and r.t < a.t0 + interval '24 hours'
    order by r.t, r.flight limit (select n + 1 from a)
  ),
  num as (select pick.*, row_number() over (order by t, flight) as i from pick)
  select jsonb_build_object(
    'iata', p_iata, 'dir', case when p_dir = 'dep' then 'dep' else 'arr' end,
    'flights', coalesce((select jsonb_agg(case when p_dir = 'dep' then
        jsonb_build_object('flight', flight, 'other', arr, 'sched', std, 'est', etd, 'actual', atd, 'inferred', atd_inf,
          'aircraft', aircraft, 'intl', intl, 't', coalesce(atd, atd_inf, etd, std), 'gate', dep_gate,
          'boarding', atd is null and coalesce(dep_status ~* '(boarding|finalcall|gateclose)', false),
          'takeoff', t, 'takeoff_src', case when tko_actual then 'actual' else 'calc' end, 'taxi', round(taxi::numeric), 'cancelled', cancelled)
      else
        jsonb_build_object('flight', flight, 'other', dep, 'sched', sta, 'est', eta, 'actual', ata, 'inferred', ata_inf, 'predicted', eta_inf,
          'aircraft', aircraft, 'intl', intl, 't', t, 'gate', arr_gate, 'cancelled', cancelled)
      end order by i) from num where i <= (select n from a)), '[]'::jsonb),
    'more', (select count(*) from num) > (select n from a)
  )
$$;
revoke all on function public.airport_board_more(text, text, text, timestamptz, text, int) from public;
grant execute on function public.airport_board_more(text, text, text, timestamptz, text, int) to anon, authenticated;

reset lock_timeout;
