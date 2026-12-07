# データ担当の帳面

（12/5 の2回目で adsb.lol の鍵（PR #334）を作った。12/5 の定期の回で表の守りの見張り（PR #333）を足し、#322・#324 が main に入ったことを書いた。12/4 夜の3回目でストアの前の宿題（PR #325）を足した。12/4 夜の2回目で reg_week の急ぎを足した。12/4 夜の回で「いま持っている仕事」を書き直した。12/3 の定期の回で書き直した。11/6〜12/3 の細かい記録は **docs/pm/board/data-old-1203.md**（全文の写し・消していない）。前の仕事の経緯はそちらを PR 番号で探す）

## いま持っている仕事
- **【12/5 10時25分 PM から・本人 OK】adsb.lol の鍵を便名の問い合わせだけに → 12/5 の2回目で作った（**12/5 11時46分 #334 が main に入った**）**：ブランチ data/adsblol-lookup（main a77fdae1 から）→ **PR #334（下書き）**。報告 docs/pm/report-adsblol-lookup.md。**移行219・t161**
  - _shared/adsblol.ts：adsbLolHeaders は名乗りだけ（空港のまわり）。adsbLolLookupHeaders(tag, take) が ADSBLOL_LOOKUP_KEY を付ける（take が true のときだけ・失敗は鍵なし）。lookupTake(admin) が rpc adsblol_lookup_take。ADSBLOL_API_KEY は読まず警告だけ
  - 移行219 adsblol_lookup_take()：30秒18・1分100・1時間280・1日900（UTC の日）の手前まで true。上限なら何も足さず false。ops.rate_limits で数える・service_role だけ。表・RLS は変えない
  - flight-live を替えた。#334 が入ったあと #316 に main を取り込み、livery-depart も adsbLolLookupHeaders("livery-depart", lookupTake(admin)) にした（f281dd22・deno 364 passed・t156・t160・t161 OK）
  - 確かめ：deno 357 passed・deno check・t161（UTC・日本時間）・t160・t154・t151・migrations check（208件）・check_secrets OK
  - 本人（PM）に：① Supabase の Edge Functions の Secrets に ADSBLOL_LOOKUP_KEY（ヘッダー名が api-auth でなければ ADSBLOL_KEY_HEADER も）② 移行219 を入れてよいか（順は 219 → flight-live → 鍵。鍵が先でも壊れない）③ 前に ADSBLOL_API_KEY を入れていたら消してよい
- **定期の手入れ 12/5（定期の回・PM の指示なし）**：ブランチ maint/2026-12-05（main a77fdae1 から）→ **PR #333（12/5 11時46分 main に入った）**。報告 docs/pm/maint/2026-12-05-report.md。**移行なし・テスト t160・読む SQL schema_guard.sql**
  - ストアの審査の前に、全部の移行を流した形で点検：退会（利用者の id の47列は cascade・set null で auth.users を参照・退会を止める外部キーなし）・public と co3 の RLS 全部有効・anon の書く権限なし・definer の search_path 全部あり・だれでも実行できる definer は app_status・co_size・taxi_in_min だけ・同じ索引なし。**直すものはなかった**
  - t160 はこの7つの見張り（わざと壊すと9項目落ちる。#316 の移行216 を重ねても OK）。schema_guard.sql は同じ点検を本番のカタログで（0行ならよい）
  - 気づいたこと：push_subs は端末ごとでアカウントに結びつかない（退会しても通知の設定が残る）→ チェックインへ依頼。経営の co3_events_user は一意の索引の先頭と同じで要らない → 経営へ依頼（消すので本人 OK のあと）
  - 本人（PM）に：① schema_guard.sql を審査の前に1回 ② t160 を入れてよいか ③ 経営への依頼を出してよいか
- **【12/4 21時20分 PM から・最優先】ストアの前の宿題 → 12/4 夜の3回目で作った（答え待ち）**：ブランチ data/no-opensky（main 1fcfa878 から）→ **PR #325（下書き）**。報告 docs/pm/report-store-prep.md。**移行なし・テスト t159**
  1. OpenSky をやめた：実際に問い合わせていたのは毎晩の照合（verify_io.ts の /flights/arrival）だけだった（track・traffic・daily-archive は説明の字だけ）。照合の取り先を全機の記録（verify_arrivals・移行180）だけにし、OPENSKY_*・VERIFY_SOURCE・fetchTrack・_shared/track.ts を外した。型 OpenSkyFlight → Arrival（照合の決まりは同じ）。GitHub の定期実行（verify-flights.yml）は鍵なしで今のまま 3:30。表・RLS は変えない
     - 読むだけの SQL：tools/pm-queries/verify_cover.sql（空港ごとの全機の記録の到着／日。0 の空港は「運航データなし」になりやすい）・docs/pm/verify-adsb-check.sql（SQL Editor。照合の結果を空港×結果で数える。入れる前と1週間後）
     - 確かめ：deno test 351 passed・deno check 通過・t159／t119／t130 OK・migrations check・check_secrets OK
  2. adsb.lol の作者への文：**docs/pm/adsblol-mail.md**（英語の本文＋日本語の意味＋数の出どころ）。4つの円 1日約8,640回・乗る便の便名 45秒の覚え・塗装機の出発 1日約180回（上限200）・鍵の状況とヘッダー名を聞く。【 】2か所（sponsor・受信機）は本人が決める。送るのは本人
  3. ODPT の dc:date：**サーバーも画面ももう出している**（odpt_feed_at（移行191）→ 画面の ODPT_CREDIT 33か所、airport-now の dc_date）。関数ごとには足さない。本番で dc_date が入っているかは docs/pm/odpt-feed-dates-check.sql（SQL Editor）。共有画像 ydayCard だけ時刻なし → チェックインへ依頼
  - **12/5 2時20分 公開 #332 で main に入った（#325 は閉じられた）**。その晩（日本時間 3:30）から照合は全機の記録だけ。t159 も main に
  - 本人（PM）に：② OPENSKY_* の Secrets と変数 VERIFY_SOURCE を消してよい（もう読まない） ③ メールの【 】を決めて送る ④ odpt-feed-dates-check.sql・verify_cover.sql の結果
- **【12/4 20時40分 PM から・急ぎ】reg_week が本番で遅い → 12/4 夜の2回目で作った（12/5 公開 #331 で main に入った・#324 は閉じた。本番の値は待ち）**：ブランチ data/reg-week-slow（main bc93404f から）→ **PR #324（下書き）**。報告 docs/pm/report-reg-week-slow.md。**移行218・t158**
  - **PM の数字は測り方の誤り**：reg_week_speed.sql は始めの時刻を1回しか取らず、ミリ秒が**それまでの呼び出しの合計**になっていた（JA8089 26ms は最初に流れた機体だから）。「登録記号ごとの固定の重さ」は影。本番は15回の合計 約9.2秒＝1回 平均 約0.6秒の見込み。測り方を直した（1つの式で「時刻・関数・時刻」・2回ずつ）
  - 本当の重さ：毎日の記録を便名で探す所。主キーの先頭が日付の範囲なので flight = any(…) が索引に入らず、期間の便ぜんぶ（31日で9万行）を便名の一覧と比べていた（移行215 の直しは小さいデータでしか効いていなかった）
  - 移行218：鍵（区間の日の前後1日×便名の書き方）で主キーの先頭2列を「＝」で引く（offset 0）・時刻表の日の確かめは max で主キーの端・登録記号の所に reg is not null。手元（毎日の記録 3000便×60日・全機の記録 88万行）で 31日 270〜300ms → 17〜25ms、7日 16〜20ms → 約5ms。答えは 215 と同じ（180通り・t158）
  - tools/pm_query.mjs：1行目が `-- pm:explain` なら explain (analyze, buffers, settings) で流す（read only・60秒）。問い合わせ reg_week_explain.sql（今の形）・reg_week_explain_new.sql（直す案。本番に関数がなくても中身の文で流せる）
  - 手元の本番に近い Postgres 16：/usr/lib/postgresql/16/bin で postgres の利用者として initdb・pg_ctl（scratchpad の上のフォルダは 755 に。ときどき 700 に戻る）。役割 anon・authenticated・service_role・pm_reader、auth.uid/jwt/role、cron.job と cron.schedule/unschedule の作り物を先に作れば、移行は psql で全部通る
  - 本人（PM）に：① reg_week_speed.sql（直した形・ブランチ data/reg-week-slow を選ぶ）で本当の時間 ② 遅い機体で reg_week_explain.sql と _new.sql を同じ変数で（Execution Time を比べる）③ 移行218 を入れてよいか ④ pm_query.mjs の pm:explain を足してよいか
- **【12/4 19時40分 PM から・本人「すべてOK」】の 1〜3 は 12/4 夜の回で作った（答え待ち）**
  1. **海外の塗装機を「出発したとき」に知らせる**：ブランチ data/g-ymmt-livery（main bc93404f を取り込んだ）→ **PR #316（下書き）**。報告 docs/pm/report-livery-depart.md の「12/4 夜の回」。**移行216・t156・deno の livery_depart_test.ts**
     - 表 livery_depart_watch（便ごとの見張り。消さない）・livery_depart_budget（日の回数。1日200回）。RLS 有効・service_role だけ書く・pm_reader 読むだけ（t151 の一覧に足した）。関数 livery_depart_cands・plan・due・mark（service_role だけ）。cron「livery-depart」5分ごと（statement_timeout 30s）
     - 新しい Edge Function livery-depart（config.toml に足した）：1時間に1回 foreign_usual から見張りの行を作り、出発の15・30・60分後に /v2/callsign。海外の塗装機で日本まで1,500km より遠ければ1回知らせる（文は見本どおり・30分刻み「11時ごろ」）。出発地の名前は見つかった位置が出発地から飛べる範囲のときだけ
     - 出発地の手の一覧（_shared/livery_depart.ts の ORIGINS）：BAW LHR・EVA TPE・THA BKK・AIC DEL・ACA YVR・HVN HAN・AAL DFW。UAL は便ごとに違うので入れていない
     - airport-traffic の notifyInbound：D:呼び出し符号 が20時間以内なら送らない（I: の12時間は今のまま）
     - 読むだけの SQL：livery_depart_watch.sql（params=days=7）。前の回の「区切り +」の直しは main の形（カンマ）に戻した
     - **deno が入った**：npm の deno@2.5.6 を手元（/tmp/claude-0/denoinst）に入れれば `deno test --allow-read supabase/tests/` が動く（362 passed）。`DENO_CERT=/root/.ccr/ca-bundle.crt` を付ける
  2. **出発の時刻表（#317）のための案内板の足し**（12/5 公開 #331 で main に入った）：ブランチ data/board-dep-gate（main bc93404f から）→ **PR #322（下書き）**。報告 docs/pm/report-board-dep-gate.md。**移行217・t157**。表・RLS は変えない
     - airport_board に next_dep[].gate・next_dep[].boarding・next_arr[].gate・dep_today・arr_today（今日の定刻の便数・欠航も入れる・p_kind に合わせる）
     - ODPT の搭乗の状況は**ある**（Boarding・FinalCall・GateClosed。空港ページの kindOf が10月から使っている）。本番で来ているかは dep_status_values.sql（params=days=3）で数える
     - 画面（checkin/dep-timetable）はもう gate・boarding・dep_today・arr_today を読む形なので、直しは要らない
  3. 移行215（reg_week_fast）：後の値は PM が測って帳面に書く。下がらなければ固定の重さの元（最初の絞り込み）を見る
  - 本人（PM）に：① 手の一覧の7社でよいか ② 移行217 を #317 と一緒に入れてよいか ③「今日 出発 ○便」に欠航を入れたままでよいか ④ 流す SQL：dep_status_values.sql（days=3）・入れて1週間後に livery_depart_watch.sql（days=7）
- **定期の手入れ 12/3（定期の回・PM の指示なし）**：ブランチ maint/2026-12-03（main 5446d2c7 から）→ **PR #319（下書き）**。報告 docs/pm/maint/2026-12-03-report.md。**移行215・テスト t155**
  - 機体の1週間 reg_week を約3倍速く（関数の作り直しだけ）：便名のありうる書き方を並べる flight_no_forms（JL103 → JL103・JL0103）で主キー (svc_date, flight, dep) の2番目の列でも絞る・突き合わせの元 od を materialized。7日 36〜74ms → 11〜19ms、31日 110〜210ms → 38〜52ms（手元の Postgres 16・flight_history 100万行の作り物）。答えは前と同じ（作り物の25機×3期間・t155 の22機×3期間）
  - 新しい索引なし（式の索引なら 7日 5〜8ms だが 400日で約30MB 増える）。flight_lookup（1日・約9ms）とほかの便名の引き方（日付と空港で先に絞る）は直さない
  - 確かめ：t155 21項目 UTC・日本時間 NG 0（わざと壊すと6項目落ちる）。t153・t154・t152・t140 も両方 NG 0。SQL のテスト全部 156本 UTC NG 0（t92 は並べると5分を超えるので1本で流し直した）。migrations check（205件）・check_secrets OK
  - 12/4：PM が reg_week_speed.sql を流したら「変数の形がちがう」で断られた。区切りを + にする直し（521be9fa・#316 は b0e857b5）を出したが、PM は pm_query.mjs の方で「カンマを許す・80字まで」に直した（90ad0d02）。**main の SQL はカンマのままで正しい。+ の直しは使わない**
  - **12/4 公開 #321 で main に入った（移行215・t155・#316 の塗装機の一覧と SQL も一緒）。#319 は閉じられた**。反映の Actions は動いている途中だった
  - 本人（PM）に：入れた後の reg_week_speed.sql（params=regs=JA8089,JA602J,JA73NX など）の値・まだなら 11/30 の点検4本（role_timeouts・weekly_tables・cold_day_size・weekly_jobs）
- **前の仕事の残り（main に入ったもの）**：移行211（feedback #285）・212（pm_reader #291→#292）・213（点検 #301）・214（機体の1週間 #302）と t154（#304）は main に入った。どれも本番の結果待ち（下の「次にやること」）

## 守る決定
- 表を変えるときは移行と RLS をセット／本番への適用は本人の「反映して」のあと
- 航路と機体の記録は消さない／退会では本人の記録を消し、全機の記録は残す
- 外部データは規約の範囲を確かめてから。鍵は直書きしない
- あなたは本番のデータベースにつなげない。本番の数字が要るときは、本人が流す読むだけの SQL を書く
- 本人の決定：規約を改定するときは「terms_versions に1行足す → アプリの定数を変える」の順
- （データ担当の手順・本人の決定ではない）帳面が大きくなったら（約50KB を超えたら）、定期の回で古い記録を data-old-<日付>.md に写してから短く書き直す（12/3 から。消さない）

## 移行とテストの番号
- main の最新は **219**（adsblol_lookup・12/5 #334）。217・218 は 12/5 #331。テストは t157〜t161 が main にある（t160 は #333）
- 使っている番号：**216**（livery_depart・#316・t156）・**217**（board_dep_gate・#322・t157）・**218**（reg_week_keys・#324・t158）・t159（verify_cover・#325・移行なし）。t160（schema_guard・#333・移行なし）・**219**（adsblol_lookup・#334・t161）。次に新しく作るものは **220 以降・t162 以降**。217 が先に入れば #316 の 216 はそのまま（番号の抜けは移行の順に響かない）。ぶつかったら `node tools/migrations.mjs rebase`
- 反映の前に main に別の移行が先に入っていれば `node tools/migrations.mjs rebase`
- 前の番号の経緯（153〜214・閉じた PR の番号など）は data-old-1203.md の「移行とテストの番号」

## 次にやること
0a. #333・#334 は main に入った（本番への反映と鍵を入れるのは PM・本人）。#316 は鍵つきの形に直した。schema_guard.sql の結果で行が出たら移行（RLS とセット）で直す
0. ストアの前（〜12/10）：#325 の答え。verify_cover.sql で 0 の空港が多ければ、照合で「運航データなし」にせず「当てはまる便なし」（3回まで試す）にする案を出す。odpt-feed-dates-check.sql で dc_date が空なら取り込み（odpt_date.ts）を見直す。adsb.lol の返事が来たら回数・鍵のヘッダーを合わせる。そのあと塗装機（#316）と reg_week（#324）
1. PR #316（塗装機）：入れたら1週間後に livery_depart_watch.sql で missed の多い会社を見て、手の一覧に便ごとの行を足すか外す。ba5_livery.sql の結果で mins_seen を確かめる
1b. PR #322（案内板）：dep_status_values.sql の結果で Boarding などが来ているか・ゲートの入る割合を見る。来ていなければ #317 に「搭乗中は出ない」と伝える
2. reg_week（#324）：直した reg_week_speed.sql と explain 2本の結果を見る。218 で下がらない所が残れば（1回目と2回目の差＝ディスクの読み、全機の記録の読み）、そこを直す。式の索引（約30MB）は最後の案
3. 11/30 の点検（weekly_tables・cold_day_size・weekly_jobs・role_timeouts）の結果が来たら：死んだ行・使われていない索引（2週分で確かめてから）・時間のかかる cron・大きさの見込み・service_role の上限（11/30 の案A：値は weekly_jobs の最長の数倍・最大10分）
4. 機体の1週間（#302・main）：reg_week_fn.sql の結果で推定（nomatch）の割合を見て、結ぶ幅や便名の直し方を見直す
5. ほかの本番の結果待ち（どれも急がない。中身は data-old-1203.md の「次にやること」）：不具合・意見の報告（#285：本人の試し送り）・二重防止 idem-check（#240）・羽田成田の細かいデータ（#230）・印の速さ（#225）・運用予想 learn_hi の比べ直し（#85：12月中旬に42日そろったら rotation-eval-view.sql）・海外の便の見張り（#104 の foreign_watch のつなぎ）・時刻表 ANA_truncated（shugyo-timetable-check.sql）・管制の交信（#27 の案待ち）
6. それ以外は PM の指示を待つ（勝手に新しい機能は始めない）。指示のない回は下の「定期の仕事」

## ほかの担当への依頼
- チェックインへ（12/5・maint/2026-12-05 #333。急がない）：通知の登録（push_subs）は端末ごとでアカウントに結びつかないので、退会しても端末の通知の設定（空港・乗る便）が残り知らせも届く。退会が成功したら push-subscribe に `{ endpoint, remove: true }` を送ってほしい（プライバシーの申告では「通知の登録は端末ごと・アカウントに結びつかない」と書ける）
- 経営へ（12/5・同上。本人 OK のあと）：co3_events の索引 co3_events_user（user_id）は一意の co3_events_user_id_day_kind_key（user_id, day, kind）の先頭と同じで要らない。経営の移行で drop index（RLS は変わらない）
- チェックインへ（12/4・data/no-opensky #325。詳しくは report-store-prep.md）：(1) 「きのうの空港」の共有画像（ydayCard・src/index.html 16991行目あたり）の出典に、その日の日付か ODPT_AT の時刻を添える（ODPT の約束：データの時刻）(2) 急がない：15420行目のコードのコメント「（OpenSky。10〜20秒遅れ）」を「（adsb.lol）」に（画面には出ない）。照合は全機の記録だけになるが、flights の返す形は同じ
- チェックインへ（12/4・data/board-dep-gate #322。詳しくは report-board-dep-gate.md）：airport_board が next_dep[].gate・next_dep[].boarding・next_arr[].gate・dep_today・arr_today を返すようになる（未反映）。#317 の ttRow・boardTT はそのまま読める形なので直しは要らない。boarding は本番で ODPT が値を出しているときだけ true
- チェックインへ（11/30・data/reg-week #302。詳しくは report-reg-week.md の5）：機体の1週間の3つの入口から `sb.rpc('reg_week', { p_reg, p_days: 7 })`。kind odpt は定刻（下に実際）と遅れのピル、nomatch は「ごろ」と推定の印、no_odpt は定刻と遅れなしで usual_late があれば「いつもより ○分（推定）」。まとめは summary（air_min を「○時間○分」に）。出典は ODPT の時点の文と adsb.lol（ODbL）
- チェックインへ（11/27・data/feedback #285。詳しくは report-feedback.md の「影響」）：「不具合・意見を送る」の画面（マイページとエラーの画面。F1・F2）から、ログインしていれば `sb.from('feedback').insert({kind, body, app_version, screen, device, last_error, airport, session})`（返す行は読まない。読むなら列を名指し）、していなければ `functions/v1/feedback-submit` へ POST（同じ形）。kind は bug／request／airport_data、last_error は client_errors の kind（文は入れない）、session は log_events と同じ起動ごとの値。断られたときの札：too_many（10分おいて）・closed（受け付けを止めている）。位置は送らない。自分の送った分と状態は `sb.rpc('my_feedback')`
- チェックインへ（11/26・#266）：src/index.html の TERMS に MSJ-T 40.6966,141.3878／IWK-T 34.1588,132.2351（範囲を広げるだけ。図鑑の「ターミナル ○/○」とターミナルの印の一覧からは外す：stamp_m 0 か tag「ビル」）。judge.ts 51行目を `(term.stamp_m ?? RULE.termStampM) > 0 &&` にすると 0m ちょうどでも印が出ない（任意）
- チェックインへ（11/27・#267 が main に入った。急ぎ）：EXTRA_RAW などの半径を同じ値に（1001 2700・1006 2800・1021 1700・1022 1700・1015 2200・1029 2600・76 1100・89 1600・3017 900・3020 1100）
- チェックインへ（11/26・#270）：新しいログインの流れ（#237 案B）の段ごとの記録の名前を決めたら教えてほしい（使われ方の onboard に足す）
- チェックインへ（11/26・data/flight-no #247。詳しくは report-flight-no.md の4）：記録帳の flight_no は大文字・空白なしの形（JL123）で送る。過去の便は `sb.rpc("flight_lookup", { p_date, p_flight })`。rows が2つ以上なら区間を選んでもらう。src = schedule の行は登録記号なし。400日より前は空
- （済み）経営へ：co3-trouble-detect の時間の上限は経営の移行204（keiei/timeout）で入った（11/26 main）
- チェックインへ（11/26 空港の形・PR #243。本人が決めたら）：三沢・岩国のターミナルが判定の円の外。terminals に行を足すと決まったら、src/index.html の TERMS にも同じ行（MSJ-T 40.696583,141.387750／IWK-T 34.158808,132.235052・ターミナルの印は出さない）。滑走路の線は data/ap_shape/runway_lines.json（id は airports の id）
- デザインへ（11/26 同上）：印のカードの案A の滑走路の線は data/ap_shape/runway_lines.json の lines（0.15〜0.85。160 の箱なら ×160）。確かめ用のページ data/ap_shape/preview.html
- **チェックイン担当へ（11/26・data/idem #240。詳しくは report-idem.md）**：印を押したときに crypto.randomUUID() で cid を1つ作って保留の p に持たせ、sendCheckin の本文に cid を足す（flushQueue の送り直しでも同じ cid）。返事の again: true は成功として扱う（ハンコを取り消さない・初めての演出なし）。manual_flights・intl_flights の追加は upsert(row, { onConflict: "user_id,client_id", ignoreDuplicates: true }) に client_id を付けて。関数 checkin を先に出せば、画面が後でも壊れない
- チェックイン担当（checkin/stamp-fast）へ（11/25）：関数 checkin の名前・送る中身・戻り値は変えていない（PR #225）。画面側の待ち（位置の取得の最大12秒など）はそちらで。反映のあと、印の時間は Edge Functions の checkin のログ「checkin_ms」で見られる
- チェックインへ（11/25 夜の静かな時間・PR #216。PM から checkin.md に写してほしい）：知らせの設定に「夜は知らせない（23時〜7時）」の ON／OFF を1行（はじめ ON）。push-subscribe に `quiet_night: true|false` を付けて送る。文の例「特別塗装機・撮影・運用の知らせを、夜は止めます。乗る便の遅れは届きます」。ゴーアラウンドの「知らせない時間」は別のまま
- チェックインへ（11/24 ピン止めの保存・PR #206。PM から checkin.md に写してほしい）：ログインしているときは rpc('my_pins') で読み、変えたら rpc('my_pins_put', { p_pins, p_spot, p_rev }) で書く（返り値 {ok, rev} か {conflict, pins, spot, rev}）。localStorage はログインしていないときとデモの置き場のまま。はじめてログインしたとき端末にあってサーバーが null なら上げる。「アカウントへの保存は準備中」の文を外す（文はデザイン担当と）。運用の関数が失敗したときの「読み込めませんでした・もう一度」も引き続き要る
- 撮る人用へ（11/24・急がない）：spot_push.ts の題の「そらメモ：」と「（機体の位置からの推定）」は送る直前（tidyPush）でそろうので、そのままでよい。手を入れるときに元の文も「（推定）」にそろえてよい
- チェックインへ（11/21 空の道すじの上限・PR #153。PM から checkin.md に写してほしい）：loadArt の airport_tracks（rpcPost）と cold-tracks の fetch で、ログインしているときは Authorization: Bearer <session の access_token> を付ける（今は anon の鍵）。返り値が配列でないとき、error が login_required なら「8日より前の空の道すじはログインすると見られます」、rate_limited なら「たくさん読んだので、○分（retry_after_min）ほどあとでまた見られます」を小さく出す。未ログインとデモの日付は前の7日までにしてよい。データ側（移行190）と同時に反映する
- チェックインへ（11/20 朝一番の便・PR #146。PM から checkin.md に写してほしい）：inbound_aircraft が first_of_day（true／false）を返すようになった（移行189）。PR #128 の作りのまま読める。first_src（reg・history・null）と、reg のときだけ overnight（前の日に泊まった便：flight・dep・arr・arr_at・arr_src・reg）も返す。出すかは画面案しだい
- チェックインへ（11/20 実際の出発・到着・PR #136。PM から checkin.md に写してほしい）：flights の act_dep_at・act_arr_at・act_src（odpt・adsb・timetable・空）を select に足す。「空の上」は act_src があれば act_arr_at − act_dep_at、なければ今までどおり arr_at − dep_at。adsb・timetable を含むときは「推定を含む」の小さい注記。地図は track があればその線、なければ大圏の線（出典 adsb.lol・ODbL）。画面の形が変わるなら先にデザイン担当の画面案
- チェックイン（11/18・PR #126）：renderRide0 の `if(d.atd)` を「atd が今より後なら『出発の見込み 08:08』」にしてほしい（データ側で未来の atd は来なくなるが念のため）。前の便の行の ib.atd も同じ。朝一番の便の言い方は本人の答えのあと
- チェックインへ（11/17 いつもより遅い・PR #118。PM から checkin.md に写してほしい）：rpc('usual_late', { p_flight, p_land })（登録記号なら p_reg、空港を決めるなら p_arr）。乗る便のカードは flight-live の **land_pred**（eta_pred ではない）を p_land に渡す。返す形と画面の値の対応は docs/pm/report-usual-late-rpc.md の 2。eta が null なら U1n-v2、usual が null なら「いつもの時刻はまだありません」、event があれば札を出さずダイバート・引き返し。出典の1行は note・source をそのまま（時刻表にない便では ODPT を外す）
- 撮る人用へ（11/16 海外の塗装機・PR #102。PM から satsuei.md に写してほしい）：spot_push.ts 48行目の `livery.kind !== "alliance"` を、海外の会社のアライアンス塗装は通すように（`|| !/^JA/.test(livery.reg)`、または _shared/livery_extra.ts の wantsLiveryPush）。直ったらデータ担当が airport-traffic の notifyLivery の例外を戻す
- チェックインへ（11/16 同上）：特別塗装機の知らせの説明に「海外の会社の塗装機は日本のまわりで見えたときに行き先と着く見込み（推定）を1回」を足すか（デザイン担当の画面案のあと）。返す形は変えていない
- チェックインへ（11/16 見落としの片付け・PR #108。PM から checkin.md に写してほしい）：ODPT の便を出す所（空港ページ・運用タブの案内板など）に「ODPT のデータ ○時○分 時点」を出す。空港ページは airport-now の flights.dc_date、ほかは odpt_feed_dates を select（feed は FlightInformationDeparture:JAL・FlightInformationArrival:ANA・FlightSchedule:JAL など。いちばん新しい dc_date）。null なら出さない。画面案はデザイン担当から
- 経営へ（11/16 定期の手入れ・PR #103）：毎日の co3-trouble-detect（20261028000116）に時間の上限がない（166 の co_cron_timeout から漏れた）。経営の移行で `set statement_timeout = '3min'; set lock_timeout = '5s'; select public.co3_trouble_detect()` の形にしてほしい
- チェックインへ（11/15 海外の止まり具合の仕上げ・PR #93 の a33a975。PM から checkin.md に写してほしい）：rpc('world_airport_ops', { p_iata }) の返す形は { source, feed_at, note, notes: {faa, count}, airports: [{ iata, note, feed_at, faa: [{kind, label, reason, reason_ja, starts, ends, avg_delay, max_delay, trend, since}], flights, cancelled, late30 }] }。札とくわしくの言葉は label をそのまま（gdp は「到着の間引き中」）。わけは reason_ja を出し、reason（原文）を小さく添える。出典の文は空港ごとの note を出す（仁川などは FAA の字が出ない）。「○時○分 更新」は feed_at（null なら出さない）。くわしくは report-world-ops.md の 6
- デザインへ（11/15 同上）：feed_at・空港ごとの note・reason_ja・label を足した（W1〜W3 の依頼の分）。描き直しは要らない見込み
- デザインへ（11/14 海外の止まり具合・PR #93）：運用タブの海外の便の札・空港のお知らせの画面案。中身は world_airport_ops の返す形（report-world-ops.md の 1）。出典の文（note）を必ず出す
- チェックインへ（11/14 海外の止まり具合・PR #93）：画面案のあと rpc('world_airport_ops', { p_iata })。出すのは faa が空でないか cancelled・late30 が1以上の空港だけ、の案。乗る便の通知の本文に改行（\n）が入るようになる（sw.js の表示を確かめてほしい）
- チェックインへ（11/13 遅れの通知・PR #88）：renotify は PR #90 で済み。通知の説明の文（乗る便は15分から、空港ごとの遅れは主要空港の門限・0時前後の便だけ、欠航・ダイバート・引き返しはどの空港でも（11/14））が要るかはデザイン担当の画面案で
- 運用予想へ（11/13 learn_hi・PR #85）：predict_rotation_v2 は learn_hi で答える形になった（未反映）。返す形は同じ、'method' だけ 'learn_hi'。画面は今までどおり estimate・next[].src を使い、「予想・保証しない」の書き方は変えない。依頼 (2) の p_mode 引数は、learn_hi に決まったので作らず v2 の中身を替えた
- 運用予想へ（11/13 全体の見回り・PR #81）：(1) livery_board の同じ呼び出し4回を1回に (2) 定時・空の道すじ・ゴーアラウンドは選んだときだけ取る (3) 見方を変えても数分は持っている案内板・お知らせを使う (4) flight_alerts はログインしていない・デモでは呼ばない。案内板と海外の便はサーバー側で速くなる（返す形は同じ）
- チェックインへ（11/13 全体の見回り）：デモでも push-subscribe が呼ばれている。app_boot を作ると決まったら、開いた直後の app_status・airport_notices・current_events を1つの呼び出しに
- チェックインへ（11/13 速さの見直し・PR #79）：src/sw.js の networkFirst（アプリ本体）を、保存した版を先に出して裏で更新する形（または網を3秒だけ待つ）にする案。電波の弱い所で開くのが速くなる。PR #79 が入っても空港の今・metar の返す形は変わらない
- デザインへ（11/13 速さの見直し）：src/index.html の CSS（約333KB・本体の約4分の1）で使っていない決まりの洗い出し
- チェックインへ（11/11 ヘリポート・PR #74）：番外編に種類 heli の12か所ができた（未反映）。EXTRA_RAW に足す12行（3つ目は ICAO がなければ「ヘリポート」）は docs/pm/report-heliports.md の 6。札・色（XKIND・XCOL・--heli）はデザイン担当の画面案で。パタパタは ICAO のない10か所を滑空場・飛行場と同じ扱いに。本人が「印は押せない」（案B）に決めたら checkin 関数の airports の読み出しで heli を外す。出典「国土交通省『公共用ヘリポート一覧』を加工して作成」を出典の一覧に
- デザインへ（11/11 ヘリポート）：近くの空港の並びと番外編の図鑑で使う「ヘリポート」の札と色（昼・夜）
- チェックインへ（11/10 開港と滑走路の表・PR #59）：airport_facts ができた（未反映）。82行を select して手元に持ち、airport_id でつなぐ。年は「供用開始 1988年」と書く（「開港」とは書かない）。opened_year が null か行がない空港（成田・中部・関西・伊丹・千歳・番外編・羽田・三沢・岩国の年）は欄を出さない。滑走路は「A 3,000m×60m」、name が null なら記号なし、note があれば添える（福岡の C・D は奈多地区のヘリポート）。データ欄の下に「出典：国土交通省『空港一覧』を加工して作成」（source_ref の URL へのリンクにしてよい）。くわしくは docs/pm/report-airport-facts.md の 5
- チェックインへ（11/9 図鑑の表・PR #57）：airport_yomi ができた（未反映）。182行を1回 select して手元に持ち、索引は index_yomi を localeCompare(…, "ja") で並べる。探す欄はカタカナをひらがなにしてから、yomi の部分一致・index_yomi と alt_yomi の前方一致。見方の帯は id を今のまま（region＝地方別・map＝地図・chron＝行った順）にし、読むとき off.book から tiles・signs・region を外し、選んでいる見方の tiles・signs は region に、構成 casual と「隠しますか」の提案も合わせる案。くわしくは docs/pm/report-zukan-data.md の 3
- チェックインへ（11/8 表示の設定・PR #37）：user_view_prefs ができた（未反映）。読む＝select maybeSingle（行がない＝全部乗せ）、保存＝upsert({user_id, prefs, fmt})、ぶつかりを見るなら update … where rev = 前の値。提案は rpc('view_prefs_claim_suggest') が true のときだけ出す。「全部乗せに戻す」は行を消さず prefs = '{}' に（消すと提案がもう一度出る）。今ひな形を使っている人は、サーバーに行がなければ端末の見え方を1回だけ上げる案。くわしくは docs/pm/report-view-prefs.md
- チェックインへ（11/7 全体のデバッグ・PR #34）：(1) 運用の画面で metar を待つときに上限（例 8秒）を付け、超えたら「いまは読めません」に切り替えて、ほかは先に出す（11/6 のデモで「気象通報を読み込んでいます…」のまま止まった件）。`stale: true` なら「◯分前の通報」 (2) 長崎・鹿児島など1時間ごと・夜は発表のない空港の出し方 (3) 本人が決めたら、airport-traffic の地図から便名のない機体が消える
- 撮る人用・運用予想へ（11/7）：PR #34 が入ると reg_legs に南の円（那覇・宮古・石垣など）の機体が入り始める。予想の当たり率の比べ方が変わる可能性がある
- 撮る人用へ（11/6 撮影記録・PR #32）：photo_log と photo_candidates ができた（未反映）。候補は上の3件を出し、「ほかの機体」は最大20件。断る文は 'not recorded'（14空港の外）・'too old'（31日より前）・'future'・'login required'。登録記号のない便は返さないので、どれでもないときは手で入れる。仕様との違いは「36時間の境目で両方の元を見る」だけ
- 撮る人用へ（11/6 管制の見直し）：report-atc-review.md をまとめるとき、docs/pm/report-atc-data-review.md（PR #27）の中身を「データの節」として入れてほしい。案 A1 を入れるなら、画面に「同意を取り直す」案内（atc-ingest が 403 reconsent を返したとき）が要る
- チェックインへ（11/6 ストアの見直し）：ODPT のデータを出す所に dc:date を出す（ストアの前に）／地図の出典を全部の地図で地理院タイル一覧へのリンクにそろえ、「配色を変えて表示」を足す
- デザインへ（11/6 ストアの見直し）：アプリの中の「データの出典」の一覧の画面案（文はデータ担当が用意）
- 経営へ（11/6 定期の手入れ）：co-rank・co-size・co-sky と SQL で動く co3-* 15本に時間の上限がない。点検の結果で最長の時間が分かったらデータ担当が上限の案を出すので、経営の移行で `set statement_timeout = '…'; set lock_timeout = '5s'; select …` の形に直してほしい（co3-weather-cleanup も）。月の締め（co3-month-close・co3-season-close）は上限を長め（10分）にするか、失敗したら翌日もう一度動くようにするか決めてほしい
- 経営へ：co3_cs_pay_block で paid_amount に払った額を書き、退会の返金をそちらで計算するよう直す（空の行はいまの計算のまま）。t86 の1行の直しを確かめる。新聞で種類 partner の知らせが出るか確かめる
- 経営へ：tests/sql/t49_co3_seen.mjs の「乗った機体（JA731J）は見た機体の一覧から外れる」が main でも落ちる（11/6 日本時間2時ごろに流した。時刻で変わるテストかもしれない）。確かめてほしい
- 広告へ：登録数は admin_signups_daily（本番に入った）か docs/pm/signups-daily.sql で見られる
- 運用予想から（11/6・急がない。11/13 の本人の決定しだい）：(1) JAL・ANA の機体で画面に最初に出る predict_rotation（しきい値なし）と撮る人の一覧の spot_regs は rot_eval で採点されていない。11/13 の比べに入れるか本人が決めたら、predict_rotation を4つ目の方式として採点に足せるか見てほしい (2) learn_hi に決まったら、predict_rotation_v2 に方式を選ぶ引数（p_mode、既定 learn）を足してほしい (3) 当たり具合を画面に出すと決まったら、rot_eval をまとめて返すだけの読む関数（例：rot_eval_summary(p_days)。1〜4便先の当たり率と日数、方式は画面に使うもの1つ、anon にも実行を許す）を。くわしくは docs/pm/report-yosoku-inventory.md と report-yosoku-1113.md（PR #25）
- 運用予想から（11/8・急がない。11/13 の本人の決定のあと）：塗装ごとの運用予想（本人の依頼）で、1週間あとに「塗装機だけの当たり率」を数えたい。いまの毎晩の採点は前の日の300便をくじで選ぶので、特別塗装機は数便しか入らない。(1) 塗装機の便を必ず採点に入れ（くじとは別に上乗せ）、rot_eval で塗装機の分を分けて数えられるようにしてほしい（印の列か別の小さな表か。登録記号の一覧は liveries.ts にしかなく、livery_sightings は見えた国内の機体だけ）(2) 気づいたこと：rot_predict の「塗装機の予定の便」は、その機体が livery_sightings に一度でも見えて名前が入っているときだけ効く。くわしくは docs/pm/report-livery-predict.md（PR #36）
- 運用予想から（11/15・急がない。本人の決定しだい。PR #95 yosoku/rotation-view-a）：案A の画面は「12回中11回」の形だが、predict_rotation_v2（rot_predict）は便ごとに見た回数 seen と重みつきの割合 share しか返さないので、今は「11回見た」と出している。本人が「12回中11回」にすると決めたら、v2 の next[] に分母（前の便のあとを見た回数。重みなし）を足してほしい。あわせて predict_rotation（時刻表のある JAL・ANA）の seen・of は同じ曜日を2回と数えた点数なので、重みなしの回数も返せると画面の「5回以上」をそろえられる。くわしくは docs/pm/report-rotation-view-a.md の「本人に決めてほしいこと」1・2
- 運用予想から（11/26・急がない。PR #252 yosoku/gemini-small）：(1) 11/15 の分母の依頼は名前を `seen_of` に決めた。predict_rotation_v2（rot_predict）の next[] に、前の便のあとを見た回数（重みなし）を `seen_of` で足してくれれば、画面は自動で「12回中11回」になる（返さないうちは「11回見た」のまま）(2) 次の便が2つに割れる日（例 55%・40%）に2番目の候補も返せるか見てほしい（Gemini の「割れるときは2案」。画面は画面案のあと）。くわしくは docs/pm/yosoku-gemini-1126.md

## 定期の仕事（毎週月曜の昼の回。PM の指示が付いていない回はこれをする）
本人の依頼（11/6）：定期的にデータの整理と圧縮、処理の高速化をしてほしい
1. 見る：本人が SQL Editor で流す読むだけの SQL は docs/pm/maint/weekly-check.sql（11/6 に作った。今は maint/2026-11-06 にある。足りない項目があれば直す）。中身：表ごとの大きさ・行数の見込み・伸び、使われていない索引、死んだ行の多い表、pg_cron の各処理の所要時間と失敗（cron.job_run_details の前の7日）、pg_stat_statements があれば遅い文の上位10。重くしない（一時ファイルを使わない形）
2. 本人がその週の結果を docs/pm/maint/<日付>-result.csv に貼っていれば、それを読む。なければ前の週の結果と、リポジトリの移行・関数を読んで判断する
3. 直す案を3つまで選ぶ（効き目の大きい順）：
   - 整理：使われていない索引・重複した列や表・古い作りの残り
   - 圧縮：型を詰める・同じ値をまとめる・古い日を cold-archive に早めに移す（ファイル置き場に移して読めるようにする。**記録は消さない**。「航路と機体の記録は消さない」を守る）
   - 高速化：遅い関数・毎晩の処理の索引・まとめ表・一時ファイルを使わない書き方
4. ブランチ maint/<日付> に移行（RLS もセット）とテストを置く。main と本番には入れない
5. 報告は docs/pm/maint/<日付>-report.md：先週と比べた大きさ・遅い処理・直す案（効き目と危なさ）・本人に流してほしい SQL
6. Supabase の無料枠・今のプランの上限まで、あとどのくらいで届くかの見込みも毎回書く
- **【12/4 20時40分 PM から】移行215 の後の値（本番）：下がっていない**。7日で JA306J 4,414ms・JA602J 718ms・JA73NX 4,042ms・JA781A 9,192ms・JA8089 26ms（31日 JA306J 9,190ms）。0区間の JA781A が 9秒、JA8089 は 26ms。**登録記号ごとの固定の重さ**（日数によらない）が元。reg_week の最初の絞り込み（登録記号から全機の記録・reg_legs を探す所）を EXPLAIN で見る読むだけの SQL を tools/pm-queries に作って（PM が流す）、直す案を PR に。画面（機体の1週間）が数秒待つので急ぎ
  - → 12/4 夜の2回目で PR #324（移行218・t158）。上の「いま持っている仕事」の先頭

- **【12/4 21時20分 PM から・最優先・本人 OK：年内に iPhone 版をストアに出す（12/18ごろ審査）】ストアの前の宿題（〜12/10）**
  1. **OpenSky をやめる**：track・traffic・verify・daily-archive で OpenSky を使っている所を adsb.lol の記録（reg_legs・flight_history）に置き換える（verify_io の取り先の既定を adsb に。OpenSky の鍵が無くても全部動く形）。移行が要るなら RLS とセット。テスト
  2. **adsb.lol の作者への連絡**：11/7 の文の案を今の使い方（出発時の便名の問い合わせ 1日約180回を含む）に合わせて直し、docs/pm/adsblol-mail.md に。**送るのは本人**（旅そらの Gmail から）
  3. ODPT の dc:date：画面に出すための値（データの時刻）を、時刻表・便の情報を返す所で返しているか確かめ、無ければ足す（チェックインが表示する）
  - 塗装機の出発時の知らせ（#316）と reg_week の遅さはこのあと。どちらも審査に出す前に入れば入れる
  - → 12/4 夜の3回目で PR #325（OpenSky をやめた・連絡文・dc:date の確かめ）。上の「いま持っている仕事」の先頭

- **【12/4 22時 PM から・ストアの宿題のあと】塗装機の候補の確かめ（22時に本人「すべて入れて」で候補は公開 #329 に入れた。残りは登録記号の分からない2件と手つかずの会社）**（本人の指示「日本に就航してる会社すべて調べて入れて」。確定の11機は PM が公開 #328 で足した）。登録記号か現役が確かめられなかった候補を、公式・航空の報道で確かめて、確かめられたものを liveries.ts に（Flightradar24 は使わない）
  - 国内：JA11HC（HAC「北海道」・FlyTeam だけ）・JA872A／JA875A（ANA スター）・JA461A（Future Promise Prop）・JA245J（JAL×USJ 2）・JA08XJ（DREAM SHO JET）・トゥンクトゥンクJET 2号機（登録記号未発表）・JA01JC／JA02JC／JA05JC／JA06JC（JAC）・JA08VA（ピーチ 奄美）・JA03RK（JTA 憩うよ沖縄）
  - 海外：タイガーエア台湾の故宮コラボ A320neo（11/19〜・登録記号不明）・B-16331（エバー 郊遊機）・B-18007／B-18055（チャイナ）・N381HA（ハワイアン モアナ）・N531DN（デルタ Team USA）・LX-VCC（カーゴルックス 50周年）・B-HLU／B-KPL／B-KPD（キャセイ ワンワールド）
  - 外す見込み：アシアナのスター塗装（HL7732・HL8071）は12/16の合併で塗り替え（いま一覧にない）
  - 手つかず：韓国の LCC 各社・中国の大手3社・東南アジアの LCC・RAC・ORC・トキエア

- **【12/5 10時25分 PM から・本人 OK】adsb.lol の鍵を「便名の問い合わせ」だけに使う**
  - 届いた adhoc の鍵の上限：30秒20回・1分120回・1時間300回・1日1,000回（データ1GB/日）。いまの空港のまわりの取得（約360回/時・約8,600回/日）は収まらないので、**空港のまわりの取得（/v2/lat/lon/dist）は鍵なしのまま**
  - やること：_shared/adsblol.ts で、鍵を使うのを /v2/callsign（flight-live・出発時の塗装機の確かめ）だけにする。秘密の設定の名前は **ADSBLOL_LOOKUP_KEY**（ADSBLOL_API_KEY は全部に付くので、入れたら困る。読むのをやめるか、警告だけにする）。便名の問い合わせの1日の数を数えて、900回を超えたら鍵なしに戻す（上限の手前で止める）。429 と Retry-After は今までどおり
  - テスト（鍵が付く窓口・付かない窓口・900回の手前）。PR にして、本人が鍵を入れる場所（Supabase の Edge Functions の Secrets・名前）を報告に
  - 長い目：受信機の鍵（tower の上限）か応援プラン。受信機の担当ができたら引き継ぐ

- **【12/7 20時45分 PM から・急ぎ】Supabase の使用量**（本人は Pro に切り替える。それでも無駄は減らす）
  - いまの数字（12/7 夜・ダッシュボード）：データベース 0.641GB（無料枠 0.5GB）・送り出し（Egress）は 12/4〜の3日で 0.92GB（1か月にすると約9GB。前の期間は5GB を超えた）・ログ 0.636GB・Edge Function 呼び出し 20,801
  - やること：①何が送り出しを使っているか（PostgREST の大きな応答・Edge Function の応答・pooler・ログ）を読むだけの SQL と、本人がダッシュボードで見る場所で調べる ②大きい表の上位（pg_total_relation_size）と、圧縮で減らせる分の見積もり（消さない） ③送り出しを減らす案（キャッシュ・応答を小さく・取りに行く回数）を PR に。画面に関わるものはチェックイン担当への依頼に
  - **PM が測った大きさの上位（12/7 夜・pm_reader の db_size.sql）**：rwy_samples 200MB（表147・索引53・約29万行）・reg_legs 48MB・airport_tracks_all 38MB・cron.job_run_details 36MB・rot_pairs 36MB・ops_log 31MB・flight_history 29MB・flight_changes 25MB・flight_schedule 18MB・track_points 17MB・flight_watch 16MB・flight_tracks 15MB・wx_obs 14MB。**rwy_samples が全体の約3割**。cron.job_run_details（cron の実行記録・記録の決まりの外）は古い分を消してよい候補（消す前に本人に聞く）
