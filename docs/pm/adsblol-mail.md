# adsb.lol の作者への連絡（12/4 版・送るのは本人）

ストアの前の宿題の2（12/4 21時20分 PM）。11/6 の文の案（docs/pm/store-terms.md の「送る文の案」）を、今の使い方に合わせて書き直した。

## 送り方
- 送り先：info@adsb.lol（11/6 と同じ）。件名と本文は英語のまま送る（下に日本語の意味を付けた）
- 送るのは**旅そら（ryoairtrip@gmail.com）から本人**。データ担当は送らない
- 11/6 の連絡に返ってきたのは定型文だったので、今回は「11/6 に連絡した者の続き」として送る
- 送る前に本人が直す所は【 】の2か所だけ（当てはまらなければその文を消す）。署名は「Soramemo」にした（名前を入れるなら本人が足す）

## 本文（英語・このまま送れる）

件名：Soramemo (soramemo.jp) – production use of api.adsb.lol and app store release

> Hello,
>
> I wrote to you on November 6 about Soramemo (https://soramemo.jp/), a free airport check-in app for aviation fans in Japan, run by one person. We will publish the iPhone app on the App Store around December 25, 2026 (Android in January), so I would like to describe exactly how we use adsb.lol and ask whether it is OK with you.
>
> **How we call api.adsb.lol (server side only, never from users' phones)**
> 1. `/v2/lat/{lat}/lon/{lon}/dist/250` for four fixed areas around Japan. 3 requests every 30 seconds, about 8,640 requests per day. This number does not grow with the number of users.
> 2. `/v2/callsign/{callsign}` when a user opens the card of the flight they are on. Each callsign is cached for 45 seconds, so at most one request per flight per 45 seconds. Today this is a few hundred requests per day or less.
> 3. `/v2/callsign/{callsign}` to detect the departure of a few foreign special-livery aircraft that fly to Japan (15, 30 and 60 minutes after the usual departure time). About 180 requests per day, with a hard limit of 200 per day.
>
> All requests send the User-Agent `soramemo (<function name>; https://soramemo.jp/)`, and we stop and wait when we receive 429 with Retry-After. I applied for an ad-hoc API key on November 21. Could you tell me the status, and the correct HTTP header name for the key? (We currently plan to use `api-auth`.)
>
> **What we do with the data**
> - Show aircraft positions and recent tracks around airports inside our own app.
> - Keep our own derived records (registration, callsign, departure and arrival airport per flight) to confirm users' flights, count on-time flights and estimate aircraft rotations. We have just switched our nightly flight confirmation from OpenSky to these adsb.lol-derived records, so this adds no extra API calls.
> - Every screen that shows this data says "adsb.lol (ODbL)" with a link to https://adsb.lol, and the data-source section of our terms lists adsb.lol (ODbL).
> - We do not offer any public API, and we do not redistribute the data in bulk. Older track history inside the app requires login and is rate limited per user.
>
> 【The app is free. If we later add an optional paid supporter plan, we would like to sponsor adsb.lol.】
> 【We are also setting up a receiver in the Tokyo area and plan to feed adsb.lol.】
>
> If you would like us to lower the polling rate, change the endpoints, or change how we credit adsb.lol, please let me know and we will follow your request.
>
> Thank you very much for running adsb.lol.
>
> Soramemo
> ryoairtrip@gmail.com

## 日本語の意味（送らない）
- 11/6 に連絡した、日本の無料の空港チェックインアプリ（1人で運営）。iPhone 版を 12/25 ごろ App Store に出す（Android は1月）ので、使い方を正確に伝えて問題ないか聞きたい
- 問い合わせはサーバーからだけ（利用者の端末からは行かない）
  1. 日本のまわりの決まった4つの円（250海里）を、30秒ごとに3回（1日約8,640回）。利用者が増えても増えない
  2. 乗っている便のカードを開いたときに便名で1回。同じ便名は45秒覚えるので、1便あたり45秒に1回まで。今は1日数百回以下
  3. 日本に来る海外の特別塗装機の出発を、ふだんの出発の15・30・60分後に便名で確かめる。1日約180回・上限200回（PR #316。まだ本番に入っていない）
- 名乗り（User-Agent）を付け、429 の Retry-After を守っている。11/21 に adhoc の鍵を申し込んだので、状況と鍵のヘッダーの名前（今は api-auth の予定）を教えてほしい
- データは、アプリの中で位置と航跡を見せる・自分たちの便の記録（登録記号・便名・出発と到着）を作って、利用者の便の確認・定時の数・運用の予想に使う。毎晩の確認を OpenSky からこの記録に切り替えた（問い合わせは増えない）
- 出す所にはどこも「adsb.lol（ODbL）」とリンク、利用規約のデータの出典の節にも adsb.lol（ODbL）（web/terms.html 75行目。英語の「Contains information from adsb.lol…」の文はまだ入っていない）。外向けの API は作らない・まとめて配らない・古い航跡はログインと回数の上限つき
- 【 】1：アプリは無料。有料の応援プランを作ったら adsb.lol を sponsor したい（そらメモ＋をストアで売らないのは最初の版の決定。作る予定がなければこの文を消す）
- 【 】2：東京の近くで受信機を用意していて adsb.lol に送る予定（受信機担当の帳面。まだ送っていなければこの言い方のままでよい。やめたなら消す。細かい場所は書かない）
- 回数を減らす・使う口を変える・出典の書き方を変える、を言われたら従う

## 数の出どころ（データ担当の確かめ）
- 1：supabase/functions/airport-traffic/index.ts の REGIONS（EAST・WEST・NORTH・SOUTH、各250海里）と記録の処理（30秒ごとに3回：東・西は毎回、新千歳は毎分の前半、那覇は後半）→ 1分6回×1,440分＝8,640回
- 2：supabase/functions/flight-live/index.ts の /v2/callsign（45秒の覚え・Retry-After を守る・11/21 PR #149）。本番の回数は数えていない（ログの「adsb.lol」の行で数えられる）ので「数百回以下」は見込み。本人が Edge Functions のログで多いと分かったら、数を直してから送る
- 3：PR #316（_shared/livery_depart.ts の DAILY_CAP 200）。本番に入る前に送るなら「予定」の言い方（"We plan to …"）に直してもよい
- 鍵：_shared/adsblol.ts（12/5 から ADSBLOL_LOOKUP_KEY を便名の問い合わせ /v2/callsign だけに付ける・1日900回などの手前まで。ADSBLOL_KEY_HEADER の既定 api-auth は案内のページを開けず未確認のまま）
- 出典の文：画面の ADSB_A（どこでも押せるリンク・11/21 PR #150）
- 古い航跡のログインと回数の上限：移行190（PR #153）
- adsb.im（経路の routeset）は別の運営なので、この文には入れていない
