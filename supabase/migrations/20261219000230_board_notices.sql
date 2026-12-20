-- 出発案内のような運航情報（12/14 本人が「1〜3すべて」を選択。羽田の出発案内板の写真から）
--   1. 便ごとの航空会社のお知らせの文（ODPT の odpt:flightInformationText。「飛行機の到着遅れのため」「新千歳空港 雪のため引き返すことがあります」など）を
--      flight_schedule.dep_note・arr_note に残し（odpt-status が5分ごとに書く。60文字まで）、案内板 airport_board の next_dep・next_arr の各便に note として返す
--      時刻表の続き airport_board_more（移行228）の各便にも同じ note・gate_prev を返す
--   2. 搭乗口の変更：前の搭乗口を flight_schedule.dep_gate_prev に残す（どちらも値があって変わったときだけ。元の番号に戻ったら消す）。
--      next_dep の各便に gate_prev として返す（まだ出発していない便だけ）。アプリは「搭乗口は8番に変更」と出す
--   3. 条件付き運航のお知らせ：flight_alerts.kind に conditional を足す（odpt-status が作る。「この便に乗る」の人にだけ通知する。決めるのは alert_merge.ts）。
--      雪の日は一度にたくさん出るので、急増の見張り（ops.alert_watchdog）には数えない
--   ※ 緊急のコードの PR（#356・emergency）も同じ制約を作り直す。後から入るほうが両方（conditional・emergency）を入れること。ここでは emergency も入れておく
-- 表の RLS・権限は変えない。airport_board は返す項目が増えるだけ（今の画面はそのまま動く）。apply_flight_status は service_role だけ
-- 影響：チェックイン（空港の案内板・お知らせ・乗る便の通知）。経営は使わない
set lock_timeout = '5s';

alter table public.flight_schedule add column if not exists dep_note text check (dep_note is null or length(dep_note) <= 120);
alter table public.flight_schedule add column if not exists arr_note text check (arr_note is null or length(arr_note) <= 120);
alter table public.flight_schedule add column if not exists dep_gate_prev text check (dep_gate_prev is null or length(dep_gate_prev) <= 8);
comment on column public.flight_schedule.dep_note is '出発の航空会社のお知らせの文（ODPT。理由・条件付き運航など。60文字まで）';
comment on column public.flight_schedule.arr_note is '到着の航空会社のお知らせの文（ODPT。60文字まで）';
comment on column public.flight_schedule.dep_gate_prev is '変わる前の出発の搭乗口（搭乗口の変更を出すため）';

-- 1・2. 運航情報を便に残す（前の移行186と同じ。dep_note・arr_note・dep_gate_prev を足すだけ）
create or replace function public.apply_flight_status(p jsonb) returns int
language sql security definer set search_path = public as $$
  with u as (
    select (x->>'id')::bigint id, x,
           (x->>'atd')::timestamptz as atd_in, (x->>'ata')::timestamptz as ata_in,
           now() + interval '1 minute' as lim
    from jsonb_array_elements(case when jsonb_typeof(p) = 'array' then p else '[]'::jsonb end) x
  ), done as (
    update public.flight_schedule s set
      dep_status = case when u.x ? 'dep_status' then u.x->>'dep_status' else s.dep_status end,
      etd = coalesce(case when u.x ? 'etd' then (u.x->>'etd')::timestamptz else s.etd end,
                     case when u.atd_in > u.lim then u.atd_in end),
      atd = coalesce(case when u.atd_in <= u.lim then u.atd_in end, case when s.atd <= u.lim then s.atd end),
      dep_gate = case when u.x ? 'dep_gate' then u.x->>'dep_gate' else s.dep_gate end,
      -- 前の搭乗口：新しい搭乗口と今の搭乗口のどちらにも値があって違えば今の搭乗口、新しい搭乗口が前の搭乗口に戻ったら消す
      dep_gate_prev = case
        when u.x->>'dep_gate' is not null and s.dep_gate is not null and u.x->>'dep_gate' <> s.dep_gate then s.dep_gate
        when u.x->>'dep_gate' is not null and u.x->>'dep_gate' = s.dep_gate_prev then null
        else s.dep_gate_prev end,
      dep_note = case when u.x ? 'dep_note' then left(u.x->>'dep_note', 120) else s.dep_note end,
      arr_status = case when u.x ? 'arr_status' then u.x->>'arr_status' else s.arr_status end,
      eta = coalesce(case when u.x ? 'eta' then (u.x->>'eta')::timestamptz else s.eta end,
                     case when u.ata_in > u.lim then u.ata_in end),
      ata = coalesce(case when u.ata_in <= u.lim then u.ata_in end, case when s.ata <= u.lim then s.ata end),
      arr_gate = case when u.x ? 'arr_gate' then u.x->>'arr_gate' else s.arr_gate end,
      arr_note = case when u.x ? 'arr_note' then left(u.x->>'arr_note', 120) else s.arr_note end,
      status_at = now()
    from u where s.id = u.id returning 1
  ) select count(*)::int from done
$$;
revoke all on function public.apply_flight_status(jsonb) from public, anon, authenticated;
alter function public.apply_flight_status(jsonb) set lock_timeout = '10s';

-- 1・2. 案内板（前の移行217と同じ。next_arr・next_dep の各便に note、next_dep に gate_prev を足すだけ）
create or replace function public.airport_board(p_iata text, p_kind text default 'all') returns jsonb
language sql stable security definer set search_path = public as $$
  with today as (select (now() at time zone 'Asia/Tokyo')::date as day, ((now() at time zone 'Asia/Tokyo')::date::timestamp at time zone 'Asia/Tokyo') as t0),
  s as (
    select f.flight, f.dep, f.arr, f.std, f.sta, f.etd, f.eta, f.atd, f.ata, f.aircraft, f.dep_status, f.arr_status, f.dep_gate, f.arr_gate, f.dep_note, f.arr_note, f.dep_gate_prev,
      case when coalesce((w.state ->> 'takeoff_est')::boolean, true) = false then public.inferred_time(w.state, 'takeoff_at') end as atd_inf,
      case when w.state ->> 'landed_iata' = f.arr then public.inferred_time(w.state, 'landed_at') end as ata_inf,
      case when w.state ->> 'phase' = 'air' then public.inferred_time(w.state, 'eta') end as eta_inf,
      coalesce(f.dep_status ~* 'cancel' or f.arr_status ~* 'cancel', false) as cancelled,
      not exists (select 1 from public.airports a where a.iata = case when f.dep = p_iata then f.arr else f.dep end) as intl
    from today, public.flight_schedule f left join public.flight_watch w on w.schedule_id = f.id
    -- 今日の0時の20時間前から：今日着く長い国際線（前の日に出た便）と、いま飛んでいる便（到着の定刻が6時間前より後）が入る幅
    where (f.arr = p_iata or f.dep = p_iata) and f.std > today.t0 - interval '20 hours' and f.std < now() + interval '6 hours'
  ), tx as (select public.taxi_out_min(p_iata) as m),
  dp as (
    -- 離陸の時刻：機体の位置で見つけた離陸、なければ出発（実際・見込み・定刻）＋地上走行
    select s.*, coalesce(atd_inf, coalesce(atd, etd, std) + make_interval(secs => tx.m * 60)) as tko, atd_inf is not null as tko_actual, tx.m as taxi
    from s, tx where dep = p_iata
  ), ar as (
    select s.*, coalesce(ata, ata_inf, eta, eta_inf, sta) as t from s where arr = p_iata
  ), u as (
    -- この空港から見た1便（到着なら到着の時刻、出発なら出発の時刻）
    select flight, case when arr = p_iata then 'arr' else 'dep' end as dir, case when arr = p_iata then dep else arr end as other,
           case when arr = p_iata then eta else etd end as t_est, case when arr = p_iata then ata else atd end as t_act, intl, aircraft,
           case when arr = p_iata then sta else std end as t_sched,
           case when arr = p_iata then coalesce(ata, eta) else coalesce(atd, etd) end as t_off,
           cancelled
    from s
  ), d as (
    select (t_sched at time zone 'Asia/Tokyo')::date as day, extract(hour from t_sched at time zone 'Asia/Tokyo')::int as h,
           not cancelled and t_off is not null and t_off - t_sched >= interval '15 minutes' as late, cancelled, flight, dir, other, t_sched, t_est, t_act, intl, aircraft
    from u
  ),
  -- 前の7日のうち、まとめ（airport_hour_bad）がまだない日
  miss as (
    select g::date as day from today, generate_series(today.day - 7, today.day - 1, interval '1 day') g
    where not exists (select 1 from public.airport_hour_bad_done x where x.day = g::date)
  ),
  -- まとめがない日だけ、前と同じく便の表から数える（ない日がなければ読まない）
  miss_rows as (
    select extract(hour from t_sched at time zone 'Asia/Tokyo')::int as h, count(*)::int as bad
    from (
      select case when f.arr = p_iata then f.sta else f.std end as t_sched,
             case when f.arr = p_iata then coalesce(f.ata, f.eta) else coalesce(f.atd, f.etd) end as t_off,
             coalesce(f.dep_status ~* 'cancel' or f.arr_status ~* 'cancel', false) as cancelled
      from today, public.flight_schedule f
      where exists (select 1 from miss) and (f.arr = p_iata or f.dep = p_iata)
        and f.std > now() - interval '8 days 6 hours' and f.std < today.t0 + interval '6 hours'
    ) z
    where (t_sched at time zone 'Asia/Tokyo')::date in (select day from miss)
      and (cancelled or (t_off is not null and t_off - t_sched >= interval '15 minutes'))
    group by 1
  ),
  ref7 as (
    select h, sum(bad)::int as bad7 from (
      select b.h::int as h, b.bad from public.airport_hour_bad b, today
      where b.iata = p_iata and b.day between today.day - 7 and today.day - 1 and b.day not in (select day from miss)
      union all select h, bad from miss_rows
    ) r group by h
  )
  select jsonb_build_object(
    'iata', p_iata, 'now', now(),
    -- 今日（日本時間）の15分以上の遅れと欠航の便（移行 195）。'hours' の late・cancel と同じ数え方なので、合計は hours と合う
    'bad', coalesce((select jsonb_agg(jsonb_build_object('dir', d.dir, 'flight', d.flight, 'other', d.other, 'sched', d.t_sched, 'est', d.t_est, 'actual', d.t_act,
               'late', case when d.cancelled then null else round(extract(epoch from (coalesce(d.t_act, d.t_est) - d.t_sched)) / 60) end,
               'cancelled', d.cancelled, 'intl', d.intl, 'aircraft', d.aircraft) order by d.t_sched)
      from d, today where d.day = today.day and (d.late or d.cancelled)), '[]'::jsonb),
    -- これから着く便：今より先の便を3時間先まで12便＋過ぎた便を20分前まで2便（11/24 見直し B の1番）
    'next_arr', coalesce((select jsonb_agg(x order by x ->> 't') from (
      (select jsonb_build_object('flight', flight, 'other', dep, 'sched', sta, 'est', eta, 'actual', ata, 'inferred', ata_inf, 'predicted', eta_inf,
               'aircraft', aircraft, 'intl', intl, 't', t, 'gate', arr_gate, 'note', arr_note) as x
       from ar where not cancelled and (p_kind = 'all' or (p_kind = 'intl') = intl)
         and t >= now() and t <= now() + interval '3 hours' and sta > now() - interval '6 hours'
       order by t limit 12)
      union all
      (select jsonb_build_object('flight', flight, 'other', dep, 'sched', sta, 'est', eta, 'actual', ata, 'inferred', ata_inf, 'predicted', eta_inf,
               'aircraft', aircraft, 'intl', intl, 't', t, 'gate', arr_gate, 'note', arr_note) as x
       from ar where not cancelled and (p_kind = 'all' or (p_kind = 'intl') = intl)
         and t >= now() - interval '20 minutes' and t < now() and sta > now() - interval '6 hours'
       order by t desc limit 2)) q), '[]'::jsonb),
    'next_dep', coalesce((select jsonb_agg(x order by x ->> 'takeoff') from (
      (select jsonb_build_object('flight', flight, 'other', arr, 'sched', std, 'est', etd, 'actual', atd, 'inferred', atd_inf,
               'aircraft', aircraft, 'intl', intl, 't', coalesce(atd, atd_inf, etd, std), 'gate', dep_gate,
               'boarding', atd is null and coalesce(dep_status ~* '(boarding|finalcall|gateclose)', false),
               'note', dep_note, 'gate_prev', case when atd is null then dep_gate_prev end,
               'takeoff', tko, 'takeoff_src', case when tko_actual then 'actual' else 'calc' end, 'taxi', round(taxi::numeric)) as x
       from dp where not cancelled and (p_kind = 'all' or (p_kind = 'intl') = intl)
         and tko >= now() and tko <= now() + interval '3 hours' and std > now() - interval '6 hours'
       order by tko limit 12)
      union all
      (select jsonb_build_object('flight', flight, 'other', arr, 'sched', std, 'est', etd, 'actual', atd, 'inferred', atd_inf,
               'aircraft', aircraft, 'intl', intl, 't', coalesce(atd, atd_inf, etd, std), 'gate', dep_gate,
               'boarding', atd is null and coalesce(dep_status ~* '(boarding|finalcall|gateclose)', false),
               'note', dep_note, 'gate_prev', case when atd is null then dep_gate_prev end,
               'takeoff', tko, 'takeoff_src', case when tko_actual then 'actual' else 'calc' end, 'taxi', round(taxi::numeric)) as x
       from dp where not cancelled and (p_kind = 'all' or (p_kind = 'intl') = intl)
         and tko >= now() - interval '20 minutes' and tko < now() and std > now() - interval '6 hours'
       order by tko desc limit 2)) q), '[]'::jsonb),
    -- 今日（日本時間）の定刻の出発・到着の便の数（欠航も入れる・p_kind で絞る。12/4 #317 の頭の「今日 出発 ○便」）。
    -- s は6時間先までしか読まないので、今日の終わりまでを別に数える（索引 flight_schedule_dep_std・arr_std）
    'dep_today', (select count(*)::int from today, public.flight_schedule f
       where f.dep = p_iata and f.std >= today.t0 and f.std < today.t0 + interval '1 day'
         and (p_kind = 'all' or (p_kind = 'intl') = not exists (select 1 from public.airports a where a.iata = f.arr))),
    'arr_today', (select count(*)::int from today, public.flight_schedule f
       where f.arr = p_iata and f.sta >= today.t0 and f.sta < today.t0 + interval '1 day'
         and f.std > today.t0 - interval '2 days' and f.std < today.t0 + interval '1 day'
         and (p_kind = 'all' or (p_kind = 'intl') = not exists (select 1 from public.airports a where a.iata = f.dep))),
    -- 1時間ごとの数。ref（前の7日の平均）はまとめの表から（まとめがない日だけ便の表から）
    'hours', (select jsonb_agg(jsonb_build_object('h', g.h, 'flights', coalesce(c.flights, 0), 'late', coalesce(c.late, 0), 'cancel', coalesce(c.cancel, 0),
        'ref', round(coalesce(r.bad7, 0) / 7.0, 1)) order by g.h)
      from generate_series(0, 23) as g(h)
      left join (select d.h,
          count(*) filter (where d.day = today.day) as flights,
          count(*) filter (where d.day = today.day and d.late) as late,
          count(*) filter (where d.day = today.day and d.cancelled) as cancel
        from d, today group by d.h) c on c.h = g.h
      left join ref7 r on r.h = g.h)
  )
$$;

revoke all on function public.airport_board(text, text) from public;
grant execute on function public.airport_board(text, text) to anon, authenticated;

-- 1・2. 時刻表の続き（移行228 の airport_board_more。12/19）にも同じ note・gate_prev を足す（それ以外は移行228と同じ）
create or replace function public.airport_board_more(p_iata text, p_kind text default 'all', p_dir text default 'arr',
  p_after timestamptz default null, p_after_flight text default '', p_limit int default 20) returns jsonb
language sql stable security definer set search_path = public as $$
  with a as (select coalesce(p_after, now()) as t0, coalesce(p_after_flight, '') as f0, least(greatest(coalesce(p_limit, 20), 1), 40) as n),
  tx as (select public.taxi_out_min(p_iata) as m),
  s as (
    select f.flight, f.dep, f.arr, f.std, f.sta, f.etd, f.eta, f.atd, f.ata, f.aircraft, f.dep_status, f.dep_gate, f.arr_gate, f.dep_note, f.arr_note, f.dep_gate_prev,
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
          'takeoff', t, 'takeoff_src', case when tko_actual then 'actual' else 'calc' end, 'taxi', round(taxi::numeric), 'cancelled', cancelled,
          'note', dep_note, 'gate_prev', case when atd is null then dep_gate_prev end)
      else
        jsonb_build_object('flight', flight, 'other', dep, 'sched', sta, 'est', eta, 'actual', ata, 'inferred', ata_inf, 'predicted', eta_inf,
          'aircraft', aircraft, 'intl', intl, 't', t, 'gate', arr_gate, 'cancelled', cancelled, 'note', arr_note)
      end order by i) from num where i <= (select n from a)), '[]'::jsonb),
    'more', (select count(*) from num) > (select n from a)
  )
$$;
revoke all on function public.airport_board_more(text, text, text, timestamptz, text, int) from public;
grant execute on function public.airport_board_more(text, text, text, timestamptz, text, int) to anon, authenticated;

-- 3. 条件付き運航のお知らせ
alter table public.flight_alerts drop constraint if exists flight_alerts_kind_check;
alter table public.flight_alerts add constraint flight_alerts_kind_check
  check (kind in ('delay_dep','no_takeoff','delay_arr','divert','return','divert_landed','cancel','emergency','conditional'));

create or replace function ops.alert_watchdog() returns int
language plpgsql security definer set search_path = public, ops as $$
declare n int; by_kind text;
begin
  select coalesce(sum(c), 0)::int, string_agg(kind || ' ' || c, '、' order by c desc) into n, by_kind
    from (select kind, count(*) c from public.flight_alerts
           where created_at > now() - interval '1 hour' and (late is null or late >= 60) and kind <> 'conditional' group by kind) k;
  if n >= 20
     and not exists (select 1 from ops.client_errors where kind = 'alert_surge' and created_at > now() - interval '3 hours') then
    insert into ops.client_errors (session, platform, version, kind, message, detail)
    values ('server', 'server', 'alert_watchdog', 'alert_surge',
            left('遅れ・ダイバートのお知らせが直近1時間に急に増えています（誤報の可能性。種類ごと：' || coalesce(by_kind, '') || '）', 300),
            jsonb_build_object('since', now() - interval '1 hour'));
    return 1;
  end if;
  return 0;
end $$;
revoke all on function ops.alert_watchdog() from public, anon, authenticated;

reset lock_timeout;
