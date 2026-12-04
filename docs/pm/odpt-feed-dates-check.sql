-- ODPT のデータの時刻（dc:date）が本番で入っているかを見る（読むだけ・本人が SQL Editor に貼って流す。12/4 data/no-opensky）
--   画面の出典「運航情報 ○時○分・時刻表 ○月○日時点」は、この表から関数 odpt_feed_at() が返す時刻で出る
--   見る所：① dc_date が空の行がないか（空だと画面に時刻が出ない）② 運航情報（FlightInformation…）の dc_date が数分〜数十分の古さか
--           ③ 時刻表（FlightSchedule…）の dc_date が数日の古さか ④ 最後の行の odpt_feed_at が2つとも入っているか
--   重さ：十数行の表を読むだけ
select feed, dc_date, fetched_at, n,
       date_trunc('minute', now() - dc_date) as dc_age,
       date_trunc('minute', now() - fetched_at) as fetched_age
  from public.odpt_feed_dates
 order by feed;
select public.odpt_feed_at() as odpt_feed_at;
