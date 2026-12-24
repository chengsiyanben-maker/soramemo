# そらメモ＋を App Store のサブスクリプションで売る（12/24 ON・版 1.0.1）

## 決まっていること（本人）
- 月500円・年4,800円の定期購入だけ。年額に1週間の無料体験（12/24）
- 課金は稼ぎ・ランキングに効かせない。バックアップは有料にしない。App Store の 1.0 で無料だったものは取り上げない
- 売るのは iPhone のアプリの中だけ（`PLUS_WEB = false`。ウェブは今までどおりで、案内も鍵も出さない）

## 出す手順
1. 本人：App Store Connect の「ビジネス」で「有料アプリ」の契約・銀行口座・税金を「有効」にする（有効になるまで値段が読み込めず、買えない）
2. `app-store.yml` の what=iap：商品・値段・無料体験・審査用の画像・サーバー通知の URL を docs/store/iap.json のとおりに登録する（what=iap-read で見るだけ）
3. what=testflight → 実機で、値段が出る・買える・復元できるを確かめる（TestFlight の購入にお金はかからない）
4. what=listing：版 1.0.1 に説明文・審査メモ・ビルドを入れる
5. 本人：版 1.0.1 のページの「App 内課金とサブスクリプション」で月額と年額を選び、「審査に提出」。はじめての商品は版と一緒でないと審査されない

スイッチ（`IAP_ON`・`PLUS_NEW`）はアプリのビルドの中に置き、サーバーからは変えない（審査 2.3.1）。
製品 ID を変えるときは、`src/index.html` の `IAP_IDS`・docs/store/iap.json・サーバーの `APPLE_IAP_PRODUCTS` をそろえる。

## 中身（どこに何があるか）
- iPhone の部品：`ios-app/ios/App/App/StorePlugin.swift`（StoreKit 2。products・purchase・current・restore・manage・start）
- 画面：`src/index.html` の「そらメモ＋を App Store のサブスクリプションで売る」（iapRender・iapAct・iapStart）
- サーバー：`supabase/functions/plus-apple`（買った記録の Apple の署名を確かめて書く）・`plus-apple-notify`（更新・解約・返金・支払いの猶予の通知）
- 署名の確かめ方：`supabase/functions/_shared/apple_iap.ts`（Apple Root CA - G3 の指紋で鎖を確かめる。鍵は要らない）。テスト：`supabase/tests/apple_iap_test.ts`
- 誰の購入か：買うときにログイン中の人の ID を appAccountToken として付ける。同じ購入をほかのアカウントには付けない
- ウェブで加入中の人の行は Apple の記録で上書きしない
- アカウント削除：App Store の購入はサーバーから止められないので、削除の説明で App Store での解約を案内する（IAP_ON のときだけ文が変わる）
