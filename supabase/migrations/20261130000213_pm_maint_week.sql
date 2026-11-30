-- 週の点検を PM の読むだけの仕組み（pm_reader）で流せるようにする（11/30 定期の手入れ・maint/2026-11-30）
--   これまで週の点検（docs/pm/maint/weekly-check.sql）は本人が SQL Editor に貼る必要があり、結果が一度も届かなかった。
--   表の大きさ・死んだ行・索引の使われ方は pg_catalog の統計なので pm_reader のままで読める（tools/pm-queries/weekly_tables.sql）。
--   pm_reader が読めない3つ（毎日の処理 cron の記録・ファイル置き場の大きさ・遅い文）と、全機の航跡の1日の大きさだけを、
--   この関数で「数と時間だけ」にして返す。
--   ・返すもの：処理の名前・予定・回数・失敗の数・平均と最長のミリ秒・最後の状態・失敗の文の頭（ID とメールの形は伏せる）
--               バケットごとの数と大きさ（ファイルの名前・持ち主は返さない）
--               遅い文の上位10（select・with・insert・update・delete だけ。値は pg_stat_statements が $1 に置き換えた形）
--               全機の航跡（airport_tracks_all）の前の日の行数と大きさ（古い記録をファイル置き場へ移すときの見込み）
--   ・返さないもの：cron の命令の文（鍵が入りうる）・利用者の行・ファイルの中身
--   ・実行できるのは pm_reader だけ（public・anon・authenticated からは外す）。書く文はない
--   影響：チェックイン・経営とも画面とロジックは変わらない（新しい関数を1つ足すだけ。表・RLS・今の権限はそのまま）。

-- 失敗の文・文の形から、ID（uuid）・メール・長い数字の形を伏せる
create or replace function public.pm_mask(p text) returns text
language sql immutable
set search_path = pg_catalog
as $$
  select regexp_replace(
           regexp_replace(
             regexp_replace(coalesce(p, ''), '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', '<id>', 'gi'),
             '[^\s@''"(),]+@[^\s@''"(),]+', '<mail>', 'g'),
           '[0-9]{7,}', '<num>', 'g')
$$;

create or replace function public.pm_maint_week(p_days int default 8)
returns table (kind text, name text, size_b bigint, n bigint, bad bigint, avg_ms bigint, max_ms bigint, note text)
language plpgsql stable security definer
set search_path = pg_catalog, public
as $$
declare
  d int := least(greatest(coalesce(p_days, 8), 1), 31);
  yday date := (now() at time zone 'Asia/Tokyo')::date - 1;
begin
  -- 1 毎日の処理（pg_cron）。記録のない処理も回数0で出す
  if to_regclass('cron.job') is not null and to_regclass('cron.job_run_details') is not null then
    return query execute $q$
      select 'cron'::text,
             coalesce(j.jobname, 'job' || j.jobid)::text,
             null::bigint,
             count(r.runid)::bigint,
             count(r.runid) filter (where r.status <> 'succeeded')::bigint,
             round(avg(extract(epoch from (r.end_time - r.start_time))) * 1000)::bigint,
             round(max(extract(epoch from (r.end_time - r.start_time))) * 1000)::bigint,
             ('schedule=' || j.schedule || ' active=' || j.active ||
              coalesce(' from=' || to_char(min(r.start_time) at time zone 'Asia/Tokyo', 'MM-DD HH24:MI'), '') ||
              coalesce(' last=' || (array_agg(r.status order by r.start_time desc))[1], ' last=-') ||
              coalesce(' err=' || left(public.pm_mask((array_agg(r.return_message order by r.start_time desc)
                                         filter (where r.status <> 'succeeded'))[1]), 120), ''))::text
        from cron.job j
        left join cron.job_run_details r on r.jobid = j.jobid and r.start_time > now() - make_interval(days => $1)
       group by j.jobid, j.jobname, j.schedule, j.active
    $q$ using d;
  end if;

  -- 2 ファイル置き場（バケットごと。cold は古い記録の置き場）
  if to_regclass('storage.objects') is not null then
    return query execute $q$
      select 'storage'::text, o.bucket_id::text,
             coalesce(sum((o.metadata->>'size')::bigint), 0)::bigint,
             count(*)::bigint,
             null::bigint, null::bigint, null::bigint,
             ('week_b=' || coalesce(sum((o.metadata->>'size')::bigint) filter (where o.created_at > now() - make_interval(days => $1)), 0) ||
              ' week_n=' || count(*) filter (where o.created_at > now() - make_interval(days => $1)) ||
              coalesce(' newest=' || to_char(max(o.created_at) at time zone 'Asia/Tokyo', 'MM-DD HH24:MI'), ''))::text
        from storage.objects o
       group by o.bucket_id
    $q$ using d;
  end if;

  -- 3 遅い文の上位10（pg_stat_statements があるときだけ。設定や役割を変える文は出さない）
  if to_regclass('extensions.pg_stat_statements') is not null then
    begin
      return query execute $q$
        select 'stmt'::text,
               left(public.pm_mask(regexp_replace(s.query, '\s+', ' ', 'g')), 160)::text,
               null::bigint,
               s.calls::bigint,
               s.temp_blks_written::bigint,
               round(s.mean_exec_time)::bigint,
               round(s.max_exec_time)::bigint,
               ('total_ms=' || round(s.total_exec_time)::bigint || ' rows=' || s.rows)::text
          from extensions.pg_stat_statements s
         where s.dbid = (select oid from pg_database where datname = current_database())
           and s.query ~* '^\s*(select|with|insert|update|delete)\M'
           and s.query !~* '(password|secret|apikey|api_key|authorization|bearer)'
         order by s.total_exec_time desc
         limit 10
      $q$;
    exception when others then
      -- 版の違い（列の名前）や権限で読めないときは飛ばし、そのことだけ返す
      return query select 'stmt'::text, 'unavailable'::text, null::bigint, null::bigint, null::bigint, null::bigint, null::bigint,
                          left(sqlstate || ' ' || public.pm_mask(sqlerrm), 120)::text;
    end;
  end if;

  -- 4 全機の航跡の前の日（日本時間）の大きさ。day の BRIN 索引で引く。pts は圧縮のままの大きさ（TOAST を開かない）
  if to_regclass('public.airport_tracks_all') is not null then
    return query
      select 'cold_day'::text, 'airport_tracks_all'::text,
             (coalesce(sum(pg_column_size(t.pts)), 0) + count(*) * 64)::bigint,
             count(*)::bigint, null::bigint, null::bigint, null::bigint,
             ('day=' || yday || ' airports=' || count(distinct t.iata) || ' max_pts=' || coalesce(max(length(t.pts)), 0))::text
        from public.airport_tracks_all t
       where t.day = yday;
  end if;
end $$;

revoke all on function public.pm_maint_week(int) from public, anon, authenticated;
revoke all on function public.pm_mask(text) from public, anon, authenticated;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'pm_reader') then
    grant execute on function public.pm_maint_week(int) to pm_reader;
  end if;
end $$;
