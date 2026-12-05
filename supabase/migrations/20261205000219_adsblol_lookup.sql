-- adsb.lol の鍵を「便名の問い合わせ」だけに使う（12/5 10時25分 PM の指示・本人 OK）
--   届いた鍵（adhoc）の上限：30秒20回・1分120回・1時間300回・1日1,000回。上限の手前（30秒18・1分100・1時間280・1日900回）まで鍵を付け、
--   超えたら Edge Function はその回を鍵なしで問い合わせる。adsblol_lookup_take() は、4つの区切りのどれも上限の手前なら全部に1足して true、
--   どれかが上限なら何も足さずに false（足してから断る形にしないので、鍵を付けなかった回は数えない）。
--   区切りは epoch で切る（1日は UTC の0時。adsb.lol の1日の区切りは分からないので、手前の 900 で余裕を取る）。
--   数えるのは前からある ops.rate_limits（移行12。古い区切りは毎日の掃除で消える：1日より前）。同時に呼ばれても数え違えないよう、取引の中だけの鍵（advisory lock）で順番に
-- 表・列・RLS は変えない（関数を1つ足すだけ）。呼べるのは service_role だけ（Edge Function の flight-live。#316 が入れば livery-depart も）。public・anon・authenticated からは外す
-- 影響：チェックイン（乗る便の flight-live の問い合わせに鍵が付くようになる。返す形は同じ）。経営は使わない
set lock_timeout = '5s';

create or replace function public.adsblol_lookup_take() returns boolean
language plpgsql security definer set search_path = ops, public as $$
declare
  w   int[] := array[30, 60, 3600, 86400];
  lim int[] := array[18, 100, 280, 900];
  i int; c int;
begin
  perform pg_advisory_xact_lock(hashtext('adsblol-lookup'));
  for i in 1 .. 4 loop
    select r.n into c from ops.rate_limits r
     where r.key = 'adsblol-lookup:' || w[i] and r.bucket = to_timestamp(floor(extract(epoch from now()) / w[i]) * w[i]);
    if coalesce(c, 0) >= lim[i] then return false; end if;
  end loop;
  for i in 1 .. 4 loop
    insert into ops.rate_limits (key, bucket, n) values ('adsblol-lookup:' || w[i], to_timestamp(floor(extract(epoch from now()) / w[i]) * w[i]), 1)
      on conflict (key, bucket) do update set n = ops.rate_limits.n + 1;
  end loop;
  return true;
end;
$$;
revoke all on function public.adsblol_lookup_take() from public, anon, authenticated;
do $$ begin
  if exists (select 1 from pg_roles where rolname = 'service_role') then
    grant execute on function public.adsblol_lookup_take() to service_role;
  end if;
end $$;
