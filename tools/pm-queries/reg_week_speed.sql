-- 機体の1週間 reg_week の速さを本番で測る（定期の手入れ 12/3・maint/2026-12-03。12/4 data/reg-week-slow で測り方を直した）
--   変数：regs＝登録記号をカンマで区切る（例 regs=JA8089,JA602J,JA73NX。5つまで）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=reg_week_speed.sql、params=regs=JA8089,JA602J,JA73NX
--   返すもの：登録記号・日数（1・7・31）・回目（同じ呼び出しを2回。1回目はディスクから、2回目はメモリから読むことが多い）・
--             区間の数・推定の区間の数・かかったミリ秒（画面と同じ関数を1回呼んだ時間。答えの中身は返さない）
--   12/4 の直し：前の形は「始めの時刻」を最初の1回しか取らず、ミリ秒がそれまでの呼び出しの合計になっていた（後ろの機体ほど大きく見えた）。
--     いまは1つの式の中で「時刻・関数・時刻」の順に読むので、1回ずつの時間になる（offset 0 で1行につき1回だけ呼ぶ）
select x.reg, x.n as days, x.k as round,
       jsonb_array_length(coalesce(b.a -> 1 -> 'legs', '[]'::jsonb)) as legs,
       (b.a -> 1 -> 'summary' ->> 'est')::int as est,
       round(extract(epoch from ((b.a ->> 2)::timestamptz - (b.a ->> 0)::timestamptz)) * 1000, 1) as ms
  from (select upper(btrim(r)) as reg, n, k, o
          from unnest((string_to_array(:'regs', ','))[1:5]) with ordinality r(r, o), unnest(array[1, 7, 31]) n, generate_series(1, 2) k) x,
       lateral (select jsonb_build_array(clock_timestamp(), public.reg_week(x.reg, x.n), clock_timestamp()) as a where x.k > 0 offset 0) b
 order by x.o, x.n, x.k
