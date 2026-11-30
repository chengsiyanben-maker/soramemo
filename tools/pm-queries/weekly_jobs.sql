-- 週の点検 その2：毎日の処理（cron）の回数・失敗・時間、ファイル置き場の大きさ、遅い文の上位10、全機の航跡の前の日の大きさ
--   pm_reader が直接読めない所を、関数 pm_maint_week（移行213）が数と時間だけにして返す（命令の文・利用者の行・ファイルの中身は返さない）
--   流し方：Actions の「PM の読むだけの問い合わせ」で query=weekly_jobs.sql（変数なし。前の8日）
--   列：kind（cron・storage・stmt・cold_day）・name・size_b・n（回数／数／行）・bad（失敗／一時ファイルのブロック）・avg_ms・max_ms・note
select * from public.pm_maint_week(8)
order by case kind when 'cron' then 0 when 'storage' then 1 when 'cold_day' then 2 else 3 end,
         bad desc nulls last, max_ms desc nulls last, size_b desc nulls last
