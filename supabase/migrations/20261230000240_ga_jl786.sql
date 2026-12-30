-- ゴーアラウンド（推定）の誤り：12/30 22:05 の JL786（成田→ホノルル、JA619J）は離陸した直後の上昇だったので、この1件だけ消す
-- （判定の直しは _shared/go_around.ts。いちばん低い点と同じ秒に入った上昇中の点を「降りてくるところ」と数えていた）
delete from public.ga_events
where iata = 'NRT' and flight = 'JL786' and reg = 'JA619J' and at >= '2026-12-30T13:05:00Z' and at < '2026-12-30T13:06:00Z';
