# adsb.lol の鍵を「便名の問い合わせ」だけに使う（12/5 10時25分 PM の指示・本人 OK）

ブランチ data/adsblol-lookup（main a77fdae1 から）。**移行219（関数を1つ足すだけ・表と RLS は変えない）・テスト t161・deno の adsblol_test.ts**。

## 0. やる前の3行
- 変えるファイル：_shared/adsblol.ts（鍵は便名の問い合わせだけ・名前は ADSBLOL_LOOKUP_KEY）・flight-live/index.ts・移行219（回数を数える関数だけ。表は前からある ops.rate_limits）・supabase/tests/adsblol_test.ts・tests/sql/t161・この報告
- 手順：空港のまわりの取得は鍵なしのまま。便名の問い合わせは、30秒18・1分100・1時間280・1日900回の手前まで鍵を付け、超えたら鍵なしで問い合わせる
- 確かめ方：deno のテスト（鍵が付く窓口・付かない窓口・上限の手前）と SQL のテスト t161、t160 の表の守りも通す

## 1. 作ったもの
1. **_shared/adsblol.ts**
   - `adsbLolHeaders(tag)`：名乗りだけ（鍵を付けない）。空港のまわりの取得（airport-traffic の /v2/lat/lon/dist）はこれのまま
   - `adsbLolLookupHeaders(tag, take)`：便名の問い合わせ用。秘密の設定 **ADSBLOL_LOOKUP_KEY** があり、`take()`（データベースで1回数える）が「上限の手前」と答えたときだけ鍵を付ける。鍵がなければデータベースも呼ばない。数える関数が失敗したら鍵なし（上限を超えないほうに倒す）
   - **ADSBLOL_API_KEY は読まない**（入っていたらログに警告を1回だけ。全部の問い合わせに付くと上限をすぐ超えるため）
   - ヘッダー名は前と同じく ADSBLOL_KEY_HEADER（既定 api-auth）。adsb.im には付けない。429・Retry-After は今までどおり
2. **flight-live**（乗る便）：/v2/callsign を `adsbLolLookupHeaders("flight-live", take)` に。45秒の覚え・1秒あける・429 の待ちは前のまま。返す形は同じ
3. **移行219 adsblol_lookup_take()**：30秒・1分・1時間・1日（UTC の0時で区切る）の4つが、どれも上限の手前（18・100・280・900）なら全部に1足して true。どれかが上限なら何も足さずに false（鍵を付けなかった回は数えない）。数えるのは前からある ops.rate_limits（古い区切りは毎日の掃除で消える）。同時に呼ばれても数え違えないよう取引の中だけの鍵で順番に。呼べるのは service_role だけ・search_path を決めている
   - 上限の手前の値：adsb.lol の adhoc の上限（20・120・300・1,000）より少し下。adsb.lol の1日の区切りが分からないので 900 で余裕を取った
- 影響：チェックイン（乗る便の flight-live。返す形は同じで画面の直しは要らない）。経営は使わない。表・列・RLS は変えない

## 2. 確かめた結果
- deno：adsblol_test.ts 11本（空港のまわりには新しい名前でも前の名前でも鍵が付かない・鍵がなければ数えない・上限の手前なら付く・上限を超えた回は鍵なし・数える関数の失敗は鍵なし・ヘッダー名・値が移行と同じ・鍵の窓口は /v2/callsign だけ）。全部で 357 passed。deno check（flight-live・airport-traffic）通過
- t161（UTC・日本時間とも OK）：30秒で18回まで true・19回目から false／false の回は数えない／1分100・1時間280・1日900の手前／1日の上限のあとは30秒・1分も増えない／前の日が上限でも今日は true／service_role だけ呼べる・anon は断られる／新しい表なし
- t160（表の守り・#333）・t154・t151 OK、migrations check（208件）・check_secrets OK

## 3. 本人（PM）にしてほしいこと・決めてほしいこと
1. **鍵を入れる場所**：Supabase のダッシュボード → Edge Functions → Secrets（秘密の設定）に、名前 **ADSBLOL_LOOKUP_KEY**、値に届いた鍵。チャットや GitHub には貼らない。「回転」は押さない
   - adsb.lol の案内でヘッダー名が api-auth でなければ、同じ所に **ADSBLOL_KEY_HEADER**（ヘッダー名）も入れる
   - もし前に **ADSBLOL_API_KEY** を入れていたら、消してよい（もう読まない。残っているとログに警告が出るだけ）
2. 移行219 を入れてよいか（関数を足すだけ。入れる順は「移行219 → flight-live を出し直す → 鍵を入れる」。鍵を先に入れても、関数がなければ数える所で失敗して鍵なしで動くので壊れない）
3. 入れたあと、1日の数は SQL Editor で `select key, bucket, n from ops.rate_limits where key like 'adsblol-lookup:%' order by bucket desc limit 8;`（pm_reader は ops を読めない）

## 4. 塗装機の出発の知らせ（#316）とのつなぎ
- #316 の livery-depart は /v2/callsign を `adsbLolHeaders` で問い合わせているので、このままだと鍵なし。**この PR が先に入ったら、#316 を取り込み直して livery-depart を `adsbLolLookupHeaders("livery-depart", lookupTake(admin))` に替える**（データ担当が次の回にする）。livery-depart の1日200回の上限は今のまま。合わせても 900 の手前で止まる
- 長い目：受信機の鍵（tower の上限）か応援プランなら、空港のまわりの取得にも付けられる。受信機の担当に引き継ぐ
