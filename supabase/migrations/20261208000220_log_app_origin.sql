-- 12/8 審査中の改良の2：使われ方（ops.usage_events）とエラー（ops.client_errors）で、iPhone のアプリとブラウザを分ける
--   アプリ 1.0 は web を中に入れて配っており、版（'2026.10'）も端末（'ios'）もブラウザの iPhone と同じ値を送ってくる。
--   アプリを直さずに分けるため、サーバーで送り元（Origin）を見る。Capacitor の iPhone のアプリは capacitor://localhost から送る。
--   そのときだけ端末を 'ios_app' にする（ほかは今のまま）。表は変えない（列を足さない）ので RLS も今のまま
--   （ops の表は anon・authenticated から読めない・書けない。書くのはこの2つの関数だけ）。
--   送り元は端末が名乗る値なので、ブラウザから偽れなくはないが、運営の数を分けるだけの用途なので構わない。

create or replace function ops.req_platform(p_platform text) returns text
language sql stable set search_path = ops, public as $$
  select case
    when coalesce(nullif(current_setting('request.headers', true), ''), '{}')::jsonb ->> 'origin' ilike 'capacitor://%' then 'ios_app'
    else left(p_platform, 12) end
$$;
revoke all on function ops.req_platform(text) from public, anon, authenticated;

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
  select p_session, ops.req_platform(p_platform), left(p_version, 16), e->>'e', left(e->>'p', 60)
    from jsonb_array_elements(p_events) as e
   where (e->>'e') ~ '^[a-z][a-z0-9_:.-]{0,39}$';
  get diagnostics n = row_count;
  return n;
end;
$$;

create or replace function public.log_error(p_session text, p_platform text, p_version text, p_kind text, p_message text, p_detail jsonb) returns void
language plpgsql security definer set search_path = ops, public as $$
begin
  if not coalesce((ops.flag('logging_enabled'))::boolean, true) then return; end if;
  if p_session !~ '^[a-z0-9]{8,32}$' or p_kind !~ '^[a-z_]{1,20}$' then raise exception 'bad input'; end if;
  if not ops.rl_take('er:' || p_session, 10, 3600) or not ops.rl_take('er:all', 600, 60) then return; end if;
  insert into ops.client_errors (session, platform, version, kind, message, detail)
  values (p_session, ops.req_platform(p_platform), left(p_version, 16), p_kind, left(coalesce(p_message, ''), 300),
          case when p_detail is null or length(p_detail::text) > 1000 then null else p_detail end);
end;
$$;

revoke all on function public.log_events(text, text, text, jsonb), public.log_error(text, text, text, text, text, jsonb) from public;
grant execute on function public.log_events(text, text, text, jsonb), public.log_error(text, text, text, text, text, jsonb) to anon, authenticated;
