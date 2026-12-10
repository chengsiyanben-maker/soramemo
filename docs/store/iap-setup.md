# そらメモ＋を App Store のサブスクリプションで売るとき（12/10 準備・まだ OFF）

いまは仕組みだけ入っていて、アプリの `IAP_ON` が `false` なので、アプリには何も出ず、App Store にも問い合わせない。
1.0.1 の審査メモ「アプリ内課金なし」はこのままで正しい。

## 決まっていること（本人 12/9）
- 課金は稼ぎ・ランキングに効かせない。バックアップは有料にしない
- 中身・値段は 1.0 公開後に話し合う（案：artifact 1BdgWMM7ga3TpmyxU2vG3J）
- 加入の記録はウェブ（Stripe）と同じ `subscriptions` 表。`plusOn()` で開く機能は、どちらで買っても同じ

## ON にする手順

### 1. App Store Connect（本人の作業・ブラウザ）
1. 「そらメモ」→ 左の「収益化」の「サブスクリプション」→ サブスクリプショングループを作る（名前の例：そらメモ＋）
2. グループの中に2つ作る（参照名は自由・**製品 ID はこのとおり**）
   - `jp.soramemo.app.plus.month`（期間 1か月）
   - `jp.soramemo.app.plus.year`（期間 1年）
3. それぞれ：値段（価格表）・表示名と説明（日本語）・審査用のスクリーンショット（アプリの そらメモ＋ の画面）・審査メモ を入れる
4. グループの「App Store のローカリゼーション」で、グループの表示名（例：そらメモ＋）を入れる
5. 「アプリ情報」→「App Store サーバー通知」で、本番とサンドボックスの両方の URL に
   `https://<プロジェクトの ref>.supabase.co/functions/v1/plus-apple-notify` を入れる（版は「バージョン 2」）
6. 「契約／税金／口座情報」で「有料 App」の契約が有効か確かめる（無効だと商品が読み込めない）
7. はじめてのサブスクリプションは、アプリの新しい版の審査と一緒に出す（版のページの「App 内課金とサブスクリプション」で2つを選ぶ）

製品 ID を変えるときは、アプリの `src/index.html` の `IAP_IDS` と、サーバーの秘密の値 `APPLE_IAP_PRODUCTS`（カンマ区切り）をそろえる。

### 2. アプリ（Claude がやる）
- `src/index.html` の `const IAP_ON = false;` を `true` にする
- 審査メモの「アプリ内課金なし」を、サブスクリプションの説明に書き換える（docs/store/listing-ja.json）
- 利用規約（web/terms.html）に自動更新の説明を足し、ストアの説明文の終わりに利用規約（EULA）とプライバシーポリシーのリンクを入れる
- そらメモ＋の値段の札（3.1.1 で 1.0.1 から隠したもの）を、アプリの中では App Store の値段で出す形に戻すかを決める

### 3. 確かめる（TestFlight）
- TestFlight の購入はサンドボックス（お金はかからない）。月額は数分で更新・期限切れになるので、更新と解約の通知が届くかも見られる
- 設定 → そらメモ＋ で：値段が出る → 買える → 「そらメモ＋が有効になりました」→ 年間まとめが開く → 別の端末で「購入を復元」

## 中身（どこに何があるか）
- iPhone の部品：`ios-app/ios/App/App/StorePlugin.swift`（StoreKit 2。products・purchase・current・restore・manage・start）
- 画面：`src/index.html` の「そらメモ＋を App Store のサブスクリプションで売る」（iapRender・iapAct・iapStart）
- サーバー：`supabase/functions/plus-apple`（買った記録の Apple の署名を確かめて書く）・`plus-apple-notify`（更新・解約・返金・支払いの猶予の通知）
- 署名の確かめ方：`supabase/functions/_shared/apple_iap.ts`（Apple Root CA - G3 の指紋で鎖を確かめる。鍵は要らない）。テスト：`supabase/tests/apple_iap_test.ts`
- 誰の購入か：買うときにログイン中の人の ID を appAccountToken として付ける。同じ購入をほかのアカウントには付けない
- ウェブで加入中の人の行は Apple の記録で上書きしない
- アカウント削除：App Store の購入はサーバーから止められないので、削除の説明で App Store での解約を案内する（IAP_ON のときだけ文が変わる）
