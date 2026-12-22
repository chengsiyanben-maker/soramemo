-- 開いた画面と使った機能の回数を、アプリとブラウザに分けて長く見られるようにする（12/22 本人の依頼）
--   元は今ある ops.usage_events だけ（利用者ID・IP・位置の列はない。session は起動ごとの使い捨ての値）。新しい種類の情報は集めない
--   作るもの：日ごとの回数の表 ops.usage_feature_daily、毎晩作る処理、運営者だけが読める関数 admin_usage_features
--   残すのは回数だけ。prop は小文字で始まる「画面や機能の名前」だけを数え、便名・空港コード（大文字）・数は入れない
--   あわせて：版 1.0 のアプリが送る fcand_pick（選んだ便名）と zk_near（いちばん近い空港）の prop を、保存する前に捨てる。
--             すでに入っている分も空にする（回数の行は残す）。プライバシーポリシーの「位置情報は含みません」にそろえるため

create table if not exists ops.usage_feature_daily (
  day      date not null,
  app      boolean not null,        -- true：iPhone のアプリ（ios_app）・false：ブラウザ
  kind     text not null,           -- total（起動）・screen（開いた画面）・feature（使った機能）・detail（機能の中の種類）
  key      text not null default '',
  n        integer not null,        -- 回数
  sessions integer not null,        -- その回数を出した起動の数
  primary key (day, app, kind, key)
);
create table if not exists ops.usage_feature_runs (
  day     date primary key,
  made_at timestamptz not null default now()
);
alter table ops.usage_feature_daily enable row level security;
alter table ops.usage_feature_runs  enable row level security;
revoke all on ops.usage_feature_daily, ops.usage_feature_runs from public, anon, authenticated;

-- 1日分（日本時間）を作り直す。元の表には触らない
create or replace function ops.usage_feature_build(p_day date) returns void
language plpgsql security definer set search_path = ops, public as $$
declare
  t0 timestamptz := (p_day::timestamp at time zone 'Asia/Tokyo');
  t1 timestamptz := ((p_day + 1)::timestamp at time zone 'Asia/Tokyo');
begin
  if p_day is null then return; end if;
  delete from ops.usage_feature_daily where day = p_day;
  insert into ops.usage_feature_daily (day, app, kind, key, n, sessions)
  with ev as (
    select coalesce(platform = 'ios_app', false) as app, session, event,
           case when prop ~ '^[a-z][a-z0-9_:.-]{0,39}$' then prop end as p
      from ops.usage_events where created_at >= t0 and created_at < t1
  ), c as (
    select app, 'total' as kind, '' as key, (count(*) filter (where event = 'open'))::int as n, count(distinct session)::int as s from ev group by app
    union all
    select app, 'screen', p, count(*)::int, count(distinct session)::int from ev where event = 'screen' and p is not null group by app, p
    union all
    select app, 'feature', event, count(*)::int, count(distinct session)::int from ev where event not in ('open', 'screen') group by app, event
    union all
    select app, 'detail', event || ':' || p, count(*)::int, count(distinct session)::int from ev where event not in ('open', 'screen') and p is not null group by app, event, p
  ), r as (
    -- だれでも送れる入口なので、でたらめな名前で表がふくらまないように、種類ごとに多い順の300まで
    select c.*, row_number() over (partition by app, kind order by s desc, n desc, key) as rn from c
  )
  select p_day, app, kind, key, n, s from r where rn <= 300;
  insert into ops.usage_feature_runs (day) values (p_day) on conflict (day) do update set made_at = now();
end $$;
revoke all on function ops.usage_feature_build(date) from public, anon, authenticated;

-- 毎晩：前の日と前の前の日を作り直し、まだの古い日を p_max 日ずつ（元が残っている179日前まで）
create or replace function ops.usage_feature_fill(p_max integer default 14) returns integer
language plpgsql security definer set search_path = ops, public as $$
declare
  today date := (now() at time zone 'Asia/Tokyo')::date;
  d date; done integer := 2;
begin
  perform ops.usage_feature_build(today - 1);
  perform ops.usage_feature_build(today - 2);
  for d in
    select g::date from generate_series(today - 3, today - 179, interval '-1 day') g
     where not exists (select 1 from ops.usage_feature_runs r where r.day = g::date)
     order by g desc limit greatest(coalesce(p_max, 0), 0)
  loop
    perform ops.usage_feature_build(d);
    done := done + 1;
  end loop;
  return done;
end $$;
revoke all on function ops.usage_feature_fill(integer) from public, anon, authenticated;

-- 運営者だけが読む。p_days 日分（前の日まで）と、その前の同じ長さの期間（増えたか減ったかを見るため）
create or replace function public.admin_usage_features(p_days integer default 30) returns jsonb
language plpgsql stable security definer set search_path = ops, public as $$
declare d integer := least(greatest(coalesce(p_days, 30), 1), 180);
        d1 date := (now() at time zone 'Asia/Tokyo')::date - 1;
        d0 date := d1 - (d - 1);
begin
  if not is_admin() then raise exception 'admin only'; end if;
  return jsonb_build_object(
    'from', d0, 'to', d1,
    'days', (select coalesce(jsonb_agg(x order by x.day), '[]'::jsonb) from (
      select g::date as day,
             coalesce((select sessions from ops.usage_feature_daily u where u.day = g::date and u.kind = 'total' and u.app), 0) as app,
             coalesce((select sessions from ops.usage_feature_daily u where u.day = g::date and u.kind = 'total' and not u.app), 0) as web,
             exists (select 1 from ops.usage_feature_runs r where r.day = g::date) as made
        from generate_series(d0, d1, interval '1 day') g) x),
    'items', (select coalesce(jsonb_agg(x order by x.kind, x.key), '[]'::jsonb) from (
      select kind, key,
             coalesce(sum(n)        filter (where day >= d0 and app), 0)     as app_n,
             coalesce(sum(sessions) filter (where day >= d0 and app), 0)     as app_s,
             coalesce(sum(n)        filter (where day >= d0 and not app), 0) as web_n,
             coalesce(sum(sessions) filter (where day >= d0 and not app), 0) as web_s,
             coalesce(sum(sessions) filter (where day <  d0 and app), 0)     as app_prev,
             coalesce(sum(sessions) filter (where day <  d0 and not app), 0) as web_prev
        from ops.usage_feature_daily where day between d0 - d and d1
       group by kind, key) x));
end $$;
revoke all on function public.admin_usage_features(integer) from public, anon;
grant execute on function public.admin_usage_features(integer) to authenticated;

-- 使われ方を受け取る入口：220 と同じ。便名・いちばん近い空港が入る2つの prop だけ捨てる
create or replace function public.log_events(p_session text, p_platform text, p_version text, p_events jsonb) returns integer
language plpgsql security definer set search_path = ops, public as $$
declare n integer;
begin
  if not coalesce((ops.flag('logging_enabled'))::boolean, true) then return 0; end if;
  if p_session !~ '^[a-z0-9]{8,32}$' then raise exception 'bad session'; end if;
  if jsonb_typeof(p_events) <> 'array' or jsonb_array_length(p_events) = 0 or jsonb_array_length(p_events) > 50 then raise exception 'bad events'; end if;
  -- 1つの起動から1分に6回まで、全体で1分に3,000回まで（超えた分は黙って捨てる）
  if not ops.rl_take('ev:' || p_session, 6, 60) or not ops.rl_take('ev:all', 3000, 60) then return 0; end if;
  insert into ops.usage_events (session, platform, version, event, prop)
  select p_session, ops.req_platform(p_platform), left(p_version, 16), e->>'e',
         case when e->>'e' in ('fcand_pick', 'zk_near') then null else left(e->>'p', 60) end
    from jsonb_array_elements(p_events) as e
   where (e->>'e') ~ '^[a-z][a-z0-9_:.-]{0,39}$';
  get diagnostics n = row_count;
  return n;
end;
$$;
revoke all on function public.log_events(text, text, text, jsonb) from public;
grant execute on function public.log_events(text, text, text, jsonb) to anon, authenticated;
update ops.usage_events set prop = null where event in ('fcand_pick', 'zk_near') and prop is not null;

-- プライバシーポリシーの改定（使われ方の記録の保管先と、日ごとの回数を残すことを追記）。アプリの PRIVACY_VER と同じ日付
insert into public.terms_versions (kind, version, effective_on, url) values
  ('privacy', '2026-12-22', date '2026-12-22', 'https://soramemo.jp/privacy.html')
on conflict (kind, version) do nothing;

-- 毎晩 3時47分（日本時間。usage-daily の10分あと）。上限2分・ロック待ち5秒
do $outer$
begin
  if not exists (select 1 from pg_extension where extname = 'pg_cron') then return; end if;
  if exists (select 1 from cron.job where jobname = 'usage-feature-daily') then perform cron.unschedule('usage-feature-daily'); end if;
  execute $q$ select cron.schedule('usage-feature-daily', '47 18 * * *', $job$ set statement_timeout = '2min'; set lock_timeout = '5s';
    select ops.usage_feature_fill(14) $job$) $q$;
end
$outer$;
