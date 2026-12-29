# カレンダーから取り込む：出すときの準備（下書き・12/29）

版 1.0.1 には入れない。1.0.1 の審査が通ったあとの版に入れる。本人が画面を見て了承するまで、main に入れない。

## 審査メモ（英文）
`docs/store/listing-ja.json` の `reviewNotes` の「8. Features to note in this build」のいちばん上に足す。

```
- Calendar import (new): Flight tab > 前に乗った便を残す > カレンダーから取り込む. iOS asks for calendar access only when the user taps this button; there is no screen before the system prompt. Full access is needed to read existing events (iOS has no read-only option). Titles, locations and notes are read on the device to find flights and are never uploaded; the app never adds, edits or deletes events. If an event has only a flight number, the number and date are used to look up the route. The user reviews the list before importing. The app works fully without this access. To test: create an event titled "JL509 羽田→新千歳" on a recent date, then tap the button.
```

審査メモは4,000字までで、1.0.1 のメモ（PR #413）は3,990字ある。次の版では「7. In-App Purchase」を下の文に縮めて場所を空ける（1.0.1 の審査が済んでいることが前提）。

```
7. In-App Purchase
Soramemo Plus (そらメモ＋) is an auto-renewable subscription (1 month / 1 year), unchanged since 1.0.1. To find it: log in, open My Page (top right), tap そらメモ＋. Price, terms, Restore Purchases and Manage are on that screen. Login is required because the subscription is tied to the account.
```

## 出す日にすること
プライバシーポリシーの本文（「カレンダー」の段落）は入れてある。改定日は、main に入れる日が決まってからそろえる。1つでも抜けると、同意の記録がずれるか、反映の前のテストで止まる。

1. `web/privacy.html` の「改定日」の先頭に「（日付）（カレンダーからの取り込みを追記）」を足す
2. `src/index.html` の `PRIVACY_VER` を同じ日付にする（利用者にもう一度同意を聞く。`TERMS_VER` は変えない）
3. `terms_versions` に privacy の行を足す移行を作る（形は `20261225000237_terms_1225.sql`。番号は main とほかの PR を見て決める）
4. `tests/sql/t85_user_profiles.mjs` と `tests/e2e/t114.py` の privacy の日付を直す
5. `node tools/build.mjs` のあと、t85・t114・t300 を流す

App Store の「アプリのプライバシー」：予定の中身は端末の外に出さないので、カレンダーのための追加は要らない見込み。取り込んだ便の記録は、今の申告と同じ種類。出す前に申告の画面と見比べる。

## 実機で確かめること
- 許可の確認が出て、許可すると本物の予定から便が見つかる
- JAL・ANA のアプリ、Gmail、航空券の予約サイトが作った予定の題名を読める（公開情報では形を確かめられなかった）
- 許可しなかったとき、設定で許可したあとに、もう一度取り込める
