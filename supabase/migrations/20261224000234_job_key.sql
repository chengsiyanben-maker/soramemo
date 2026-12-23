-- サーバーの定期の仕事と、記録の入口の守り（12/24 本人の依頼の点検から）
--   1. 定期の仕事（pg_cron）が呼ぶサーバーの関数に、合言葉を付ける。合言葉はこの場で作り、データベースの中だけに置く（リポジトリ・ログには出ない）
--      関数の側は _shared/job_gate.ts が見出し x-job-key を public.job_key_ok で確かめる
--      手で呼ぶとき（SQL Editor）：select net.http_get(url := '…/functions/v1/wx-archive?hours=48', headers := ops.job_headers('{}'), timeout_milliseconds := 60000)
--   2. 使われ方・エラーの記録：全体の上限を先に数え、1日の行数にも上限を付ける（表がふくらみ続けないように）
--   利用者の記録・画面・RLS は変えない。何度流しても同じ

create table if not exists ops.job_key (
  id  integer primary key default 1 check (id = 1),
  key text not null check (key ~ '^[0-9a-f]{64}$')
);
alter table ops.job_key enable row level security;
revoke all on ops.job_key from public, anon, authenticated;
insert into ops.job_key (id, key)
  values (1, replace(gen_random_uuid()::text, '-', '') || replace(gen_random_uuid()::text, '-', ''))
  on conflict (id) do nothing;

-- 定期の仕事が付ける見出し（前からある見出しに合言葉を足す）
create or replace function ops.job_headers(p jsonb) returns jsonb
language sql stable security definer set search_path = ops as $$
  select coalesce(p, '{}'::jsonb) || jsonb_build_object('x-job-key', (select key from ops.job_key where id = 1))
$$;
revoke all on function ops.job_headers(jsonb) from public, anon, authenticated;

-- 関数の側の確かめ（service_role だけが呼べる）
create or replace function public.job_key_ok(p_key text) returns boolean
language sql stable security definer set search_path = ops as $$
  select coalesce((select k.key = p_key from ops.job_key k where k.id = 1), false)
$$;
revoke all on function public.job_key_ok(text) from public, anon, authenticated;
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    grant execute on function public.job_key_ok(text) to service_role;
  end if;
end $$;

-- いまある仕事のうち、サーバーの関数を呼ぶものの見出しを差し替える（時刻・宛先・待つ長さはそのまま）
--   1つでも差し替えられない形があれば、ここで止める（関数の側が先に変わって、仕事だけが断られ続けることがないように）
do $outer$
declare
  j record;
  body text;
begin
  if to_regclass('cron.job') is null then return; end if;
  for j in execute $q$ select jobname, schedule, command from cron.job where command like '%/functions/v1/%' and command not like '%ops.job_headers(%' $q$ loop
    body := regexp_replace(j.command, 'headers\s*:=\s*(''[^'']*''::jsonb)', 'headers := ops.job_headers(\1)', 'g');
    if j.jobname is null or body not like '%ops.job_headers(%' then
      raise exception '定期の仕事 % の見出しを差し替えられない', coalesce(j.jobname, '（名前なし）');
    end if;
    execute format('select cron.schedule(%L, %L, %L)', j.jobname, j.schedule, body);
  end loop;
end
$outer$;

-- 行数で数える上限（1回に p_n 増やす）
create or replace function ops.rl_add(p_key text, p_n integer, p_limit integer, p_window_sec integer) returns boolean
language plpgsql security definer set search_path = ops, public as $$
declare b timestamptz := to_timestamp(floor(extract(epoch from now()) / p_window_sec) * p_window_sec); c integer;
begin
  select n into c from ops.rate_limits where key = p_key and bucket = b;
  if coalesce(c, 0) + p_n > p_limit then return false; end if;
  insert into ops.rate_limits (key, bucket, n) values (p_key, b, p_n)
    on conflict (key, bucket) do update set n = ops.rate_limits.n + p_n
    returning n into c;
  return c <= p_limit;
end;
$$;
revoke all on function ops.rl_add(text, integer, integer, integer) from public, anon, authenticated;

create or replace function public.log_error(p_session text, p_platform text, p_version text, p_kind text, p_message text, p_detail jsonb) returns void
language plpgsql security definer set search_path = ops, public as $$
begin
  if not coalesce((ops.flag('logging_enabled'))::boolean, true) then return; end if;
  if p_session !~ '^[a-z0-9]{8,32}$' or p_kind !~ '^[a-z_]{1,20}$' then raise exception 'bad input'; end if;
  -- 全体（1分600件・1日10万件）を先に、起動ごと（1時間10件）を後に数える
  if not ops.rl_take('er:all', 600, 60) or not ops.rl_add('er:day', 1, 100000, 86400) or not ops.rl_take('er:' || p_session, 10, 3600) then return; end if;
  insert into ops.client_errors (session, platform, version, kind, message, detail)
  values (p_session, ops.req_platform(p_platform), left(p_version, 16), p_kind, left(coalesce(p_message, ''), 300),
          case when p_detail is null or length(p_detail::text) > 1000 then null else p_detail end);
end;
$$;

create or replace function public.log_events(p_session text, p_platform text, p_version text, p_events jsonb) returns integer
language plpgsql security definer set search_path = ops, public as $$
declare n integer;
begin
  if not coalesce((ops.flag('logging_enabled'))::boolean, true) then return 0; end if;
  if p_session !~ '^[a-z0-9]{8,32}$' then raise exception 'bad session'; end if;
  if jsonb_typeof(p_events) <> 'array' or jsonb_array_length(p_events) = 0 or jsonb_array_length(p_events) > 50 then raise exception 'bad events'; end if;
  -- 全体（1分3,000回・1日100万行）を先に、起動ごと（1分6回）を後に数える（超えた分は黙って捨てる）
  if not ops.rl_take('ev:all', 3000, 60) or not ops.rl_add('ev:day', jsonb_array_length(p_events), 1000000, 86400) or not ops.rl_take('ev:' || p_session, 6, 60) then return 0; end if;
  insert into ops.usage_events (session, platform, version, event, prop)
  select p_session, ops.req_platform(p_platform), left(p_version, 16), e->>'e',
         case when e->>'e' in ('fcand_pick', 'zk_near') then null else left(e->>'p', 60) end
    from jsonb_array_elements(p_events) as e
   where (e->>'e') ~ '^[a-z][a-z0-9_:.-]{0,39}$';
  get diagnostics n = row_count;
  return n;
end;
$$;
