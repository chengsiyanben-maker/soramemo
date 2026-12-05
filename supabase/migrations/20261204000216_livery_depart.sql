-- 海外の塗装機を「出発したとき」に知らせる見張り（データ担当・12/4 19時40分 PM の指示・本人「すべてOK」。PR #316 の続き）
--   文は見本どおり・出発地は案B（手の一覧＝_shared/livery_depart.ts の ORIGINS）。
--   1. livery_depart_watch：見張る便の行（日本時間の着く日・呼び出し符号ごとに1行）。ふだんの出発（推定）・次に探す時刻・引いた回数・結果。
--      行は消さない（1日60行ほど・1年で約2万行）。結果を PM が読むだけの SQL で見て、手の一覧を直すのに使う
--   2. livery_depart_budget：日本時間の日ごとに adsb.lol を引いた回数（1日200回で止める）
--   3. 関数（service_role だけ。裏の処理 livery-depart が呼ぶ）
--      livery_depart_cands(p_prefixes)：見張る会社の、日本に着く便のふだんの着く時刻（foreign_usual・前の60日に飛んだもの）
--      livery_depart_plan(p_rows)：見張りの行を入れる（同じ日・呼び出し符号はそのまま）
--      livery_depart_due(p_limit, p_cap)：探す時刻になった行を取り、引いた回数と次の時刻を進め、日の回数を数える（上限を超える分は取らない）
--      livery_depart_mark(…)：見つかった・知らせた・見つからなかったを書く
--   4. 5分ごとの呼び出し（cron。時間の上限 30秒）
-- RLS：1・2 とも有効にし、anon・authenticated には何も許さない（利用者の記録は入らないが、外に出す理由もない）。service_role だけ書く。
--      pm_reader には読むだけ（11/27 の決まりの形：grant select と読むだけのポリシー）
-- 影響：知らせ（裏の処理）だけ。チェックイン・経営の画面とロジックは変わらない。表の記録は消さない
set lock_timeout = '5s';

-- 1
create table if not exists public.livery_depart_watch (
  day          date not null,                                                  -- 日本時間の着く日
  callsign     text not null check (callsign ~ '^[A-Z]{3}[0-9]{1,4}[A-Z]?$'),
  dest         text not null check (dest ~ '^[A-Z]{3}$'),                      -- 日本の空港（ふだん着く所）
  origin       text not null check (origin ~ '^[A-Z]{3}$'),                    -- 出発地（手の一覧から。推定）
  usual_arr    timestamptz not null,                                           -- ふだんの着く時刻（foreign_usual の中央値）
  dep_est      timestamptz not null,                                           -- ふだんの出発（推定）
  next_at      timestamptz,                                                    -- 次に探す時刻（もう探さないときは null）
  tries        smallint not null default 0 check (tries between 0 and 3),
  last_try_at  timestamptz,
  found_reg    text check (found_reg ~ '^[A-Z0-9-]{2,10}$'),
  found_at     timestamptz,
  result       text check (result in ('notified', 'normal', 'near', 'ground', 'missed')),
  origin_named boolean,                                                        -- 知らせの文に出発地を入れたか（位置が出発地から飛べる範囲だった）
  created_at   timestamptz not null default now(),
  primary key (day, callsign)
);
comment on table public.livery_depart_watch is '海外の塗装機の出発の見張り（12/4）。日本時間の着く日・呼び出し符号ごとに1行。消さない。出発地は手の一覧（推定）';
-- 探す時刻になった行を引く（まだ探す行だけ）
create index if not exists livery_depart_watch_next on public.livery_depart_watch (next_at) where next_at is not null;

-- 2
create table if not exists public.livery_depart_budget (
  day   date primary key,                    -- 日本時間の日（引いた日）
  calls int not null default 0 check (calls >= 0)
);
comment on table public.livery_depart_budget is '海外の塗装機の出発の見張りで adsb.lol を引いた回数（日本時間の日ごと。1日200回で止める）';

alter table public.livery_depart_watch enable row level security;
alter table public.livery_depart_budget enable row level security;
revoke all on public.livery_depart_watch, public.livery_depart_budget from public, anon, authenticated;
grant all on public.livery_depart_watch, public.livery_depart_budget to service_role;

do $$
declare t text;
begin
  if not exists (select 1 from pg_roles where rolname = 'pm_reader') then return; end if;
  foreach t in array array['livery_depart_watch', 'livery_depart_budget'] loop
    execute format('grant select on public.%I to pm_reader', t);
    execute format('drop policy if exists pm_reader_read on public.%I', t);
    execute format('create policy pm_reader_read on public.%I for select to pm_reader using (true)', t);
  end loop;
end
$$;

-- 3
create or replace function public.livery_depart_cands(p_prefixes text[])
returns table (callsign text, iata text, dow smallint, mins smallint)
language sql stable set search_path = public as $$
  select u.callsign, u.iata, u.dow, u.mins
    from public.foreign_usual u
   where u.dep_here = 0
     and left(u.callsign, 3) = any (p_prefixes[1:20])
     and u.last_day >= (now() at time zone 'Asia/Tokyo')::date - 60
$$;

create or replace function public.livery_depart_plan(p_rows jsonb)
returns int
language plpgsql set search_path = public as $$
declare v_n int;
begin
  insert into public.livery_depart_watch (day, callsign, dest, origin, usual_arr, dep_est, next_at)
  select (r->>'day')::date, r->>'callsign', r->>'dest', r->>'origin',
         (r->>'usual_arr')::timestamptz, (r->>'dep_est')::timestamptz, (r->>'next_at')::timestamptz
    from jsonb_array_elements(coalesce(p_rows, '[]'::jsonb)) r
   limit 300
  on conflict (day, callsign) do nothing;
  get diagnostics v_n = row_count;
  return v_n;
end
$$;

-- 探す時刻になった行を取る。取った行は、引いた回数を1つ進め、次の時刻（15・30・60分後。_shared/livery_depart.ts の OFFSETS_MIN と同じ）を入れる。
-- ふだんの着く時刻を過ぎた行は探さない（next_at を消す）。日の回数が上限に届いていれば何も取らない。
-- 同時に2回呼ばれても同じ行を二重に取らない（skip locked）
create or replace function public.livery_depart_due(p_limit int default 10, p_cap int default 200)
returns table (day date, callsign text, dest text, origin text, usual_arr timestamptz, dep_est timestamptz, tries smallint)
language plpgsql set search_path = public as $$
#variable_conflict use_column
declare v_today date := (now() at time zone 'Asia/Tokyo')::date; v_left int; v_n int;
begin
  update public.livery_depart_watch w set next_at = null, result = coalesce(w.result, 'missed')
   where w.next_at is not null and w.usual_arr < now();
  insert into public.livery_depart_budget as b (day, calls) values (v_today, 0) on conflict on constraint livery_depart_budget_pkey do nothing;
  select greatest(0, least(coalesce(p_limit, 10), 30, coalesce(p_cap, 200) - b.calls)) into v_left
    from public.livery_depart_budget b where b.day = v_today for update;
  if v_left = 0 then return; end if;
  return query
  with pick as (
    select w.day, w.callsign from public.livery_depart_watch w
     where w.next_at is not null and w.next_at <= now()
     order by w.next_at
     limit v_left
     for update skip locked
  ), upd as (
    update public.livery_depart_watch w
       set tries = w.tries + 1, last_try_at = now(),
           next_at = case when w.tries + 1 < 3 then w.dep_est + make_interval(mins => (array[15, 30, 60])[w.tries + 2]) end
      from pick where w.day = pick.day and w.callsign = pick.callsign
    returning w.day, w.callsign, w.dest, w.origin, w.usual_arr, w.dep_est, w.tries
  )
  select * from upd;
  get diagnostics v_n = row_count;
  update public.livery_depart_budget b set calls = b.calls + v_n where b.day = v_today;
end
$$;

-- 結果を書く。p_result：notified（知らせた）・normal（普通の機体）・near（もう日本に近い）・ground（最後まで地上）・missed（最後まで見つからない）
create or replace function public.livery_depart_mark(p_day date, p_callsign text, p_result text, p_reg text default null, p_origin_named boolean default null)
returns void
language sql set search_path = public as $$
  update public.livery_depart_watch w
     set result = p_result, next_at = null,
         found_reg = coalesce(p_reg, w.found_reg),
         found_at = case when p_reg is not null then coalesce(w.found_at, now()) else w.found_at end,
         origin_named = coalesce(p_origin_named, w.origin_named)
   where w.day = p_day and w.callsign = p_callsign
     and p_result in ('notified', 'normal', 'near', 'ground', 'missed')
$$;

revoke all on function public.livery_depart_cands(text[]), public.livery_depart_plan(jsonb), public.livery_depart_due(int, int),
  public.livery_depart_mark(date, text, text, text, boolean) from public, anon, authenticated;
grant execute on function public.livery_depart_cands(text[]), public.livery_depart_plan(jsonb), public.livery_depart_due(int, int),
  public.livery_depart_mark(date, text, text, text, boolean) to service_role;

-- 4（5分ごと。呼ぶだけの仕事なので上限は短く。関数の中の待ちは net.http_get の timeout で切る）
do $outer$
begin
  if not exists (select 1 from pg_extension where extname = 'pg_cron') then return; end if;
  if exists (select 1 from cron.job where jobname = 'livery-depart') then perform cron.unschedule('livery-depart'); end if;
  execute $q$ select cron.schedule('livery-depart', '*/5 * * * *', $job$ set statement_timeout = '30s'; set lock_timeout = '5s';
    select net.http_get(url := 'https://bygwdoypfrccgfjjrorc.supabase.co/functions/v1/livery-depart', headers := '{"User-Agent": "soramemo (livery-depart)"}'::jsonb, timeout_milliseconds := 50000)
  $job$) $q$;
end
$outer$;
reset lock_timeout;
