# 機体の1週間の関数 reg_week（data/reg-week・11/30 PM の指示）

本人が OK した機体の1週間（#290 案A）のために、チェックイン担当の checkin/reg-history が呼ぶ「ある機体の7日分の区間を返す関数」を作った。**移行214・テスト t153**。表は変えていない（関数を足すだけ）。

## 0. やる前の3行
- 変えるファイル：移行 214（関数 reg_week）・テスト t153・確かめの SQL tools/pm-queries/reg_week_fn.sql・この報告
- 手順：全機の記録（reg_legs）の区間を ODPT の便（flight_history、今日は flight_schedule）に結び、結べない区間と ODPT にない会社の区間は「推定」として1つの jsonb で返す
- 確かめ方：模擬のデータベースで結び方・推定・期間・権限・全部読みをテストし、UTC と日本時間で通す

## 1. 呼び方と返す形
`sb.rpc('reg_week', { p_reg: 'JA8089', p_days: 7 })`（p_days は1〜31。既定7＝今日と前の6日・日本時間）

```
{ reg, from, to, odpt,
  summary: { legs, air_min, late15, est },
  legs: [ { day, kind, flight, callsign, dep, arr, std, sta, atd, ata, atd_src, ata_src,
            dep_delay, arr_delay, cancelled, diverted_to, type, est, usual_arr, usual_n, usual_late } ] }
```
- 並び：日付の新しい順・その日の中は時刻の順（画面の「今日と前の2日は開く」はそのまま上から）
- kind：`odpt`＝ODPT の便に結んだ（定刻・実際・遅れあり）／`nomatch`＝ODPT の会社だが便に結べない（時刻は見えた時刻・画面は「ごろ」）／`no_odpt`＝ODPT にない会社（定刻と遅れは出さない。`usual_arr`「08:40」・`usual_late`「18」＝いつもより18分遅い、早いと負）
- est：時刻のどれかが機体の位置からの推定（atd_src・ata_src が adsb）か、kind が odpt 以外なら true（画面の「推定」の印）
- summary：legs＝欠航を除く区間の数・air_min＝出発〜到着の分の合計（画面の「飛んだ時間」）・late15＝到着が15分以上遅れた ODPT の便・est＝推定の区間
- 正しくない登録記号は `{ reg: null, error: 'bad_reg' }`
- 何も飛ばなかった日は legs にその日の行がないだけ（「飛んだ記録なし」は画面で）。地図の線と空港ごとの回数は legs の dep・arr から画面で数える

## 2. 結び方
- reg_legs の呼び出し符号を airline_codes で便名に直す（JAL103→JL103、SKY501→BC501）
- ODPT の会社（airline_codes.odpt）なら、同じ便名・前後1日・同じ区間（ダイバートなら行き先）・定刻（実際）と見えた最初の時刻が4時間以内の便のうち、いちばん近い1つに結ぶ
- 取り先：前の日までは毎日の記録 flight_history、毎日の記録がまだない日（今日・前の日の朝まで）は時刻表 flight_schedule（実際の時刻は ODPT の運航情報）
- 結べた便でも ODPT の実際の時刻がなければ見えた時刻で埋め、その時刻を adsb（推定）とする
- 登録記号つきの ODPT の便で全機の記録にないもの（受信の穴）も odpt として出す
- ODPT にない会社のいつもの時刻は foreign_usual（到着の空港の着陸の時刻・その曜日→曜日を問わない、の順）。11/16・11/17 の決定の形

## 3. 確かめた結果
- t153 22項目：UTC・日本時間とも NG 0（結ぶ・別の日の同じ便名に結ばない・nomatch・登録記号だけの便・今日の時刻表・no_odpt といつもより・期間7/1/31日・並び・まとめの数・正しくない登録記号・anon で呼べる・public には出さない・引数つきの計画で大きい表を全部読みしない）
- 既存の t151・t140・t48・t124 は UTC で NG 0。migrations check（番号の重なりなし）・check_secrets OK
- 権限：reg_history・flight_lookup と同じく anon・authenticated。PM が本番で確かめられるよう pm_reader にも実行を許した（返すのは機体の公開の運航の事実だけ）

## 4. 影響
チェックイン（機体の1週間の画面がこれを読む）。経営は関係しない。表・RLS は変えない。航路と機体の記録は消さない。

## 5. チェックイン担当への依頼（checkin/reg-history）
- 3つの入口から `sb.rpc('reg_week', { p_reg, p_days: 7 })`。行は上の1の形
- 行の出し方：kind が odpt なら「定刻（下に実際）・遅れのピル（arr_delay）」、nomatch なら時刻に「ごろ」と推定の印、no_odpt なら定刻と遅れを出さず `usual_late` があれば「いつもより ○分（推定）」
- 7日のまとめは summary をそのまま（飛んだ時間は air_min を「○時間○分」に）
- 出典：ODPT の便は「（運航情報 ○時○分・時刻表 ○月○日時点）」の決まり（11/16）、推定の行は「出典 adsb.lol（ODbL）」

## 6. 本人（PM）に決めてほしいこと
1. 反映：関数を足すだけなので PM の自動の反映でよいか
2. 反映のあと、PM が reg_week_fn.sql（params=reg=JA8089 など JAL・ANA・スカイマークの機体）を流し、推定の割合が多すぎないか見る。多ければ結ぶ幅（4時間）を見直す
3. 地図を実際の航跡で描くかは画面案のとおり「空港を結んだ線」で作った。航跡にするなら flight_tracks を返す口を別に作る
