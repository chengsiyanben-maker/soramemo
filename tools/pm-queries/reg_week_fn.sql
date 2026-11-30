-- 機体の1週間の関数 reg_week（移行214・data/reg-week）を本番で確かめる。画面が受け取るのと同じ jsonb を1行で返す
--   変数：reg＝登録記号（例 JA8089）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=reg_week_fn.sql、params=reg=JA8089（移行214 のあと）
--   見る所：summary の legs・est（推定の区間が多すぎないか）・legs の kind（odpt／nomatch／no_odpt）の割合
select public.reg_week(:'reg'::text, 7) as r
