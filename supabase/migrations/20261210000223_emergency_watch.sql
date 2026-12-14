-- 緊急着陸・ダイバートを記録して知らせる（12/10 本人「仙台に緊急着陸があったらしい」「これからできるようにしよう」「通知に出せるようにして」）
--   きっかけ：12/10 女満別→羽田の JL562 が機内の発煙で仙台へ降りたが、そらメモの記録ではスコークが残っておらず、降りた空港も分からなかった
-- ・live_positions に squawk（4桁）と emergency（ADS-B の緊急の種類。none 以外）を足す（adsb.lol の値。機体の記録 airport-traffic が書く）
-- ・emergency_events：緊急のコード（7700 緊急・7600 無線の故障・7500 不法妨害）を出した機体の記録。ダイヤにない便も残す。消さない
--     書くのは airport-traffic（emergency_events_touch）と flight-watch（emergency_events_link：便名・降りた空港）だけ。利用者は読めない
-- ・flight_alerts の種類に emergency（緊急のコードを出している便。推定）を足す。7500 はお知らせにしない（関数の側で出さない）
-- ・pm_reader（読むだけ）で flight_alerts・flight_watch・emergency_events を読めるようにする（あとから「緊急着陸があったらしい」を調べるため。
--     どれも便と機体の事実だけで、利用者のデータは入らない）
-- 影響：チェックイン（お知らせの一覧と通知に「緊急」が出る）。経営は関係なし
set lock_timeout = '10s';

alter table public.live_positions add column if not exists squawk text check (squawk ~ '^[0-7]{4}$');
alter table public.live_positions add column if not exists emergency text check (emergency ~ '^[a-z]{2,12}$');

create table if not exists public.emergency_events (
  id            bigint generated always as identity primary key,
  day           date not null,                                   -- 最初に見た日（日本時間）
  callsign      text not null check (callsign ~ '^[A-Z0-9]{2,10}$'),
  reg           text check (reg ~ '^[A-Z0-9-]{2,10}$'),
  hex           text check (length(hex) <= 8),
  type          text check (length(type) <= 8),
  codes         text[] not null default '{}',                    -- 見たコード（7700・7600・7500）
  hits          int not null default 1,                          -- コードを見た回数（1回だけのものは読み違いのことがある）
  first_at      timestamptz not null,
  first_lat     real, first_lon real, first_alt int,             -- 最初にコードを見た位置・高度（フィート）
  code_last_at  timestamptz not null,                            -- 最後にコードを見た時刻
  last_at       timestamptz not null,                            -- 最後に見た時刻（コードを消したあとも3時間は追う）
  last_lat      real, last_lon real, last_alt int,
  low_iata      text check (low_iata ~ '^[A-Z]{3}$'), low_at timestamptz,         -- 空港の8km以内で2,000ft以下に見た空港（最後のもの）
  landed_iata   text check (landed_iata ~ '^[A-Z]{3}$'), landed_at timestamptz,   -- 降りた空港（地上に見た・便の見張りの推定）
  schedule_id   bigint,                                          -- ダイヤの便（flight-watch が結ぶ。行が消えても残すので外部キーにしない）
  flight        text check (length(flight) <= 8),
  dep           text check (dep ~ '^[A-Z]{3}$'),
  arr           text check (arr ~ '^[A-Z]{3}$'),
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index if not exists emergency_events_cs on public.emergency_events (callsign, last_at desc);
create index if not exists emergency_events_day on public.emergency_events (day);
alter table public.emergency_events enable row level security;
revoke all on public.emergency_events from public, anon, authenticated;
grant all on public.emergency_events to service_role;

-- airport-traffic から：[{callsign, reg, hex, type, code, squawk, at, lat, lon, alt, ground, near_iata}]
--   code があれば、同じ呼び出し符号の3時間以内の記録を書き足す（なければ新しく作る）。code がなければ、記録中のものの位置だけ書き足す
create or replace function public.emergency_events_touch(p_rows jsonb) returns int
language plpgsql security definer set search_path = public as $$
declare
  x jsonb; n int := 0; eid bigint; v_at timestamptz; code text; near text; cs text;
begin
  for x in select * from jsonb_array_elements(coalesce(p_rows, '[]'::jsonb)) limit 500 loop
    cs := x->>'callsign'; v_at := (x->>'at')::timestamptz; code := x->>'code'; near := x->>'near_iata';
    if cs is null or cs !~ '^[A-Z0-9]{2,10}$' or v_at is null or v_at > now() + interval '5 minutes' then continue; end if;
    if code is not null and code not in ('7700', '7600', '7500') then code := null; end if;
    if near is not null and near !~ '^[A-Z]{3}$' then near := null; end if;
    select id into eid from public.emergency_events where callsign = cs and last_at > v_at - interval '3 hours' order by first_at desc limit 1;
    if eid is null then
      if code is null then continue; end if;
      insert into public.emergency_events (day, callsign, reg, hex, type, codes, first_at, first_lat, first_lon, first_alt, code_last_at, last_at, last_lat, last_lon, last_alt)
      values ((v_at at time zone 'Asia/Tokyo')::date, cs, nullif(x->>'reg', ''), left(nullif(x->>'hex', ''), 8), left(nullif(x->>'type', ''), 8), array[code],
              v_at, (x->>'lat')::real, (x->>'lon')::real, (x->>'alt')::int, v_at, v_at, (x->>'lat')::real, (x->>'lon')::real, (x->>'alt')::int)
      returning id into eid;
    else
      update public.emergency_events e set
        codes = case when code is null or code = any(e.codes) then e.codes else e.codes || code end,
        hits = e.hits + case when code is null then 0 else 1 end,
        code_last_at = case when code is null then e.code_last_at else greatest(e.code_last_at, v_at) end,
        last_at = greatest(e.last_at, v_at),
        last_lat = case when v_at >= e.last_at then (x->>'lat')::real else e.last_lat end,
        last_lon = case when v_at >= e.last_at then (x->>'lon')::real else e.last_lon end,
        last_alt = case when v_at >= e.last_at then (x->>'alt')::int else e.last_alt end,
        reg = coalesce(e.reg, nullif(x->>'reg', '')), type = coalesce(e.type, left(nullif(x->>'type', ''), 8)),
        updated_at = now()
      where e.id = eid;
    end if;
    if near is not null then
      update public.emergency_events e set low_iata = near, low_at = v_at,
        landed_iata = case when e.landed_iata is null and coalesce((x->>'ground')::boolean, false) then near else e.landed_iata end,
        landed_at = case when e.landed_iata is null and coalesce((x->>'ground')::boolean, false) then v_at else e.landed_at end
      where e.id = eid;
    end if;
    n := n + 1;
  end loop;
  return n;
end $$;
revoke all on function public.emergency_events_touch(jsonb) from public, anon, authenticated;
grant execute on function public.emergency_events_touch(jsonb) to service_role;

-- flight-watch から：[{callsign, schedule_id, flight, dep, arr, landed_iata, landed_at}]。同じ呼び出し符号の6時間以内の記録に便名と降りた空港を書く
create or replace function public.emergency_events_link(p jsonb) returns int
language sql security definer set search_path = public as $$
  with r as (
    select x->>'callsign' cs, (x->>'schedule_id')::bigint sid, left(x->>'flight', 8) flight, x->>'dep' dep, x->>'arr' arr,
           case when x->>'landed_iata' ~ '^[A-Z]{3}$' then x->>'landed_iata' end landed_iata, (x->>'landed_at')::timestamptz landed_at
      from jsonb_array_elements(coalesce(p, '[]'::jsonb)) x
     where x->>'callsign' ~ '^[A-Z0-9]{2,10}$' and coalesce(x->>'dep', '') ~ '^[A-Z]{3}$' and coalesce(x->>'arr', '') ~ '^[A-Z]{3}$'
  ), up as (
    update public.emergency_events e set schedule_id = r.sid, flight = r.flight, dep = r.dep, arr = r.arr,
           landed_iata = coalesce(e.landed_iata, r.landed_iata), landed_at = case when e.landed_iata is null and r.landed_iata is not null then r.landed_at else e.landed_at end,
           updated_at = now()
      from r
     where e.id = (select id from public.emergency_events where callsign = r.cs and last_at > now() - interval '6 hours' order by first_at desc limit 1)
    returning 1
  ) select count(*)::int from up
$$;
revoke all on function public.emergency_events_link(jsonb) from public, anon, authenticated;
grant execute on function public.emergency_events_link(jsonb) to service_role;

alter table public.flight_alerts drop constraint if exists flight_alerts_kind_check;
alter table public.flight_alerts add constraint flight_alerts_kind_check check (kind in ('delay_dep','no_takeoff','delay_arr','divert','return','divert_landed','cancel','emergency'));

-- pm_reader（読むだけ）に足す（11/27 の決まりの形：grant select と読むだけのポリシー）
do $$
declare t text;
begin
  if not exists (select 1 from pg_roles where rolname = 'pm_reader') then return; end if;
  foreach t in array array['flight_alerts', 'flight_watch', 'emergency_events'] loop
    execute format('grant select on public.%I to pm_reader', t);
    execute format('drop policy if exists pm_reader_read on public.%I', t);
    execute format('create policy pm_reader_read on public.%I for select to pm_reader using (true)', t);
  end loop;
end $$;
