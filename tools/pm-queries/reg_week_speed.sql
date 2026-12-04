-- 機体の1週間 reg_week の速さを本番で測る（定期の手入れ 12/3・maint/2026-12-03・移行215 の前後で1回ずつ）
--   変数：regs＝登録記号を + で区切る（例 regs=JA8089+JA602J+JA73NX。5つまで・全体で40字まで。カンマは pm_query.mjs の変数の決まりで断られる）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=reg_week_speed.sql、params=regs=JA8089+JA602J+JA73NX
--   返すもの：登録記号・日数（1・7・31）・区間の数・推定の区間の数・かかったミリ秒（画面と同じ関数を呼んだ時間。答えの中身は返さない）
--   見る所：7日が 50ms を超えていれば移行215 で下がるはず（手元の作り物のデータでは 7日 36〜74ms → 11〜19ms）
select x.reg, x.n as days,
       jsonb_array_length(coalesce(b.r -> 'legs', '[]'::jsonb)) as legs,
       (b.r -> 'summary' ->> 'est')::int as est,
       round(extract(epoch from (c.t1 - a.t0)) * 1000, 1) as ms
  from (select upper(btrim(r)) as reg, n
          from unnest((string_to_array(:'regs', '+'))[1:5]) r, unnest(array[1, 7, 31]) n) x,
       lateral (select clock_timestamp() as t0) a,
       lateral (select public.reg_week(x.reg, x.n) as r where a.t0 is not null) b,
       lateral (select clock_timestamp() as t1 where b.r is not null) c
 order by x.reg, x.n
