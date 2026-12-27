-- 先の便の予定と通知（12/25 本人が「先の便の予定と通知」を選択）
--   1. 「この便に乗る」の便を30便まで申し込めるようにする（前は5便まで。先の便をまとめて入れておけるように）
--   2. 乗る便の人だけへの知らせ（搭乗口の変更・前の便の遅れ・特別塗装機の予定）を、送ったか覚えておく表 trip_push_log と、送ってよいかを決める trip_push_claim
--      遅れ・欠航・ダイバートの知らせ（alert_push_log）とは別に持つ
--   RLS 有効・利用者からは読めない・書けない（service_role だけ）。購読を消すと一緒に消える。古い行は trip_push_claim が呼ばれたときに消す
-- 影響：チェックイン（乗る便の通知）。経営は使わない
set lock_timeout = '5s';

alter table public.push_subs drop constraint if exists push_subs_flights_check;
alter table public.push_subs add constraint push_subs_flights_check check (cardinality(flights) <= 30);

create table if not exists public.trip_push_log (
  sub_id    bigint not null references public.push_subs(id) on delete cascade,
  gkey      text not null check (length(gkey) between 3 and 40),        -- 便名@運航日@出発空港
  kind      text not null check (kind in ('gate', 'inbound', 'livery')),
  svc_date  date not null,
  val       text not null check (length(val) <= 60),                     -- gate：搭乗口・livery：塗装の名前・inbound：前の便
  num       int not null default 0,                                      -- inbound：遅れの見込み（分）
  sent_at   timestamptz not null default now(),
  primary key (sub_id, gkey, kind)
);
create index if not exists trip_push_log_date on public.trip_push_log (svc_date);
alter table public.trip_push_log enable row level security;
revoke all on public.trip_push_log from public, anon, authenticated;
grant select, insert, update, delete on public.trip_push_log to service_role;
comment on table public.trip_push_log is '乗る便の人への知らせ（搭乗口の変更・前の便の遅れ・特別塗装機の予定）を送った記録。同じ中身を二度送らないため';

-- 送ってよいものを決めて記録する。p は [{sub_id, gkey, kind, svc_date, val, num, first}]。送ってよいものだけを返す
--   はじめて：first が true のときだけ（搭乗口は、変わったことが分かっているときだけ true）
--   2回目から：搭乗口は前に知らせた番号と違うとき（元の番号に戻ったときも）、前の便の遅れは見込みが30分以上ふえたとき、特別塗装機は1回だけ
create or replace function public.trip_push_claim(p jsonb) returns table (sub_id bigint, gkey text, kind text)
language plpgsql security definer set search_path = public as $$
#variable_conflict use_column
begin
  delete from public.trip_push_log l where l.svc_date < (now() at time zone 'Asia/Tokyo')::date - 3;
  return query
  insert into public.trip_push_log as t (sub_id, gkey, kind, svc_date, val, num)
  select (x->>'sub_id')::bigint, x->>'gkey', x->>'kind', (x->>'svc_date')::date, left(x->>'val', 60), coalesce((x->>'num')::int, 0)
    from jsonb_array_elements(coalesce(p, '[]'::jsonb)) x
   where exists (select 1 from public.push_subs s where s.id = (x->>'sub_id')::bigint)
     and (coalesce((x->>'first')::boolean, false)
          or exists (select 1 from public.trip_push_log o where o.sub_id = (x->>'sub_id')::bigint and o.gkey = x->>'gkey' and o.kind = x->>'kind'))
  on conflict on constraint trip_push_log_pkey do update
     set val = excluded.val, num = excluded.num, sent_at = now()
   where (excluded.kind = 'gate' and excluded.val <> t.val)
      or (excluded.kind = 'inbound' and excluded.num >= t.num + 30)
  returning t.sub_id, t.gkey, t.kind;
end $$;
revoke all on function public.trip_push_claim(jsonb) from public, anon, authenticated;
grant execute on function public.trip_push_claim(jsonb) to service_role;
