# iPhone 版をストアに出す準備（12/4 PM の最優先・checkin/store-ready）

## 作ったもの
1. **ios-app を今の main で組み直した**：`node tools/build.mjs` → `node ios-app/build_www.mjs` → `npx cap sync ios` がこの環境で通る（プラグインは今まで通り3つ）。Mac の手順は ios-app/README.md を main 前提に直し、「ストアに出す（Archive → Upload）」の手順を足した
2. **外の CDN の部品をアプリの中に入れた**（build_www.mjs）：supabase-js・three.js（と meshopt）・leaflet（絵も）・maplibre・zxing を npm の同じ版で www/vendor に置き、URL を書き換え、書き換えた内側の script の CSP の sha256 も付け直す。使用許諾の文は vendor/LICENSES.txt。web の方は今のまま CDN。マイクの文字起こし（transformers）だけ CDN のまま（重い・モデルも別に取るため）
   - ねらい：電波がない所で開いても動く／審査 2.5.2（あとから読み込むコード）で止められにくくする
3. **Info.plist**：必要な機種を armv7 → arm64（今の Xcode でアップロードの確かめに落ちるため）。共有の「画像を保存」で落ちないよう写真の保存の理由の文（NSPhotoLibraryAddUsageDescription）を足した
4. **プライバシーの申告** ios/App/App/PrivacyInfo.xcprivacy を足し、Xcode の Resources に入れた（追跡なし・理由の要る API なし）
5. **iPhone だけにした**（TARGETED_DEVICE_FAMILY 1,2 → 1）。iPad も出すと iPad の写真と iPad での審査が要るため
6. **サポートのページ** web/support.html（問い合わせ先・よくある質問・アカウントの削除のしかた）。サイトマップにも足した。写真 docs/pm/shots-store-ready/support-*.png
7. **ODPT のデータの時刻**：
   - 出典の文（ODPT_CREDIT）の「○時○分時点」は、今まで運用タブを開いたときしか読んでいなかった。開いて8秒あとに1回読むようにした（フライトの記録・修行・ホームのいまの空港の出典にも入る。3分に1回まで）
   - 運用の「出典と注意」のシートにも時刻を小さく薄いグレーで（写真 ops-src-390.png・375.png）
   - 調べた結果、ほかの出典の文はどれも ODPT_CREDIT を使っていた（撮る人の画面も）
8. テスト t222（アプリの中身が CDN を使わずに部品を読める・CSP・ODPT の時刻）

src/index.html で変えた関数：odptAtLine（足した）・odptCredit・opsHubSrc・initServer（loadOdptAtSoon を1行）。CSS は dialog.ohsrc dd .odptat を1行。

## 確かめた結果
- t222 全部成功（CDN を全部止めても supabase-js・three r160・meshopt・leaflet・maplibre・zxing が読める・CSP の違反なし・odpt_feed_at を1回読む）
- 1月の公開に入れる予定だったもの（下の表）と関係のテスト：t157・t118・t119・t124・t208・t71・t126・t148・t114・t116・t213・t146・t196・t214・t31・t183・t24・t129・t136・t130・t212・t220・t221・t205 すべて成功
- Xcode でのビルドはこの環境ではできない（Linux）。PrivacyInfo の Xcode への登録は xcode の解析部品で読めることを確かめた。**本人の Mac で Archive が通るかの確かめが要る**

### 1月の公開に入れる予定だったものが今の main で動くか
| もの | 状態 | 確かめたテスト |
|---|---|---|
| 夜の画面（自動／いつも昼／いつも夜） | 動く | t157 |
| タブから選ぶ・ON／OFF・全部乗せ | 動く | t118・t119・t208 |
| 見方の設定（鉛筆のシート・表示の編集） | 動く | t71・t124・t126・t148 |
| 印の振動（設定で切れる） | 動く（iPhone は振動の仕組みがないので何もしない） | t208 |
| ログインなしで始める・デモで試す | 動く | t114・t116・t213 |
| アプリだけの画面（位置の説明など） | 動く | t146 |
| 不具合・意見を送る | 動く | t214 |
| 記録の書き出し・アカウントの削除 | 動く | t31・t183 |
| アプリの通知（APNs） | **まだ**（アプリでは「準備中」と出る） | ― |

## ストアに出すのに足りないもの一覧
| 項目 | 状態 | だれが |
|---|---|---|
| 位置・カメラ・マイク・写真の保存の理由の文 | そろった | ― |
| プライバシーの申告（PrivacyInfo） | 作った | ― |
| App Store Connect「データの扱い」の答え | 案は下 | 本人が入力 |
| アカウントの削除 | アプリの中にある（設定→アカウントを削除） | ― |
| ログインなしで試す道（審査用） | 「デモで試す」がある。審査のメモの案は下 | 本人が入力 |
| サポートの URL | https://soramemo.jp/support.html（このPR） | 反映後に入力 |
| プライバシーポリシーの URL | https://soramemo.jp/privacy.html | 下の直しを決めてから |
| 年齢区分 | **4+ に決定（12/5 本人）**（ほかの人が書いたものを見せる所・広告・課金なし）。表示名がほかの人に見えるランキングがあるなら 1.2 の通報・ブロックが要る | 本人が App Store Connect で 4+ を選ぶ |
| 写真（6.9 インチ 1320×2868 など） | デザイン担当の #326（design/store-shots）。6枚とも使う（12/5 本人）。S2 時刻表は機材名の切れを直したので撮り直し | デザイン担当 |
| 出す端末 | **iPhone だけ（iPad は出さない）に決定（12/5 本人）**。TARGETED_DEVICE_FAMILY = 1 にしてある | ― |
| アイコン（1024・透明なし） | そろっている | ― |
| 有料の Apple Developer 登録・個人か組織か | まだ（11/18 の決定で保留） | 本人 |
| 暗号の申告 | ITSAppUsesNonExemptEncryption=false で済み | ― |

### 「データの扱い」の答えの案（PrivacyInfo と同じ）
- 追跡：しない
- アカウントと結び付く：メールアドレス・利用者ID・正確な位置（印を押すときだけ）・おおよその位置（受信の協力の市区町村）・その他の利用者のコンテンツ（便の記録・修行・意見）。目的はどれも「アプリの機能」
- 結び付かない：製品の使われ方・その他の診断データ（使われ方とエラー。起動ごとの使い捨ての番号）。目的は「分析」

### 審査のメモの案
「ログインなしで、はじめの画面の『デモで試す』からすべての画面を試せます。デモでは空港にいなくても印を押せます。登録はメールに届く6けたのコードで行います。」

## 本人に決めてほしいこと
1. **iPhone だけで出す**（iPad は出さない）でよいか（PM のおすすめでよければこのまま）
2. **プライバシーポリシーの直し**（個人情報の扱いの文なので本人の OK が要る）：「ログイン用のリンク」→「確認コード」／「部品の配信に jsDelivr」に「iPhone のアプリでは部品をアプリの中に入れており、マイクの文字起こしを使うときだけ jsDelivr に通信します」を足す／「スマホへの通知」は iPhone のアプリでは準備中と書く。文の案を作ってよいか
3. **サポートのページの中身**（問い合わせ先 ryoairtrip@gmail.com を出す）でよいか
4. 昨日の振り返りの共有画像（ydayCard）の出典は「出典：公共交通オープンデータセンター」だけで時刻がない。毎晩まとめた数なので、時刻を足すなら「時刻表 ○月○日時点」でよいか

## 2回目（12/4 本人「すべてok プライバシーポリシーは治して」）
- 1〜4 はすべて本人 OK（iPhone だけ・サポートのページ・振り返りの共有画像の時刻）
- **プライバシーポリシー（web/privacy.html）を直した**：メールアドレスは「ログインと新規登録の確認コード（6けた）」／スマホへの通知に「iPhone のアプリでは準備中」／jsDelivr に「iPhone のアプリでは部品を中に入れ、通信はマイクの文字起こしのときだけ」／共有画像に「iPhone のアプリで『画像を保存』を選んだときは写真に保存（読み取らない）」／改定日 2026年12月4日。写真 docs/pm/shots-store-ready/privacy-390.png
- **振り返りの共有画像**（ydayCard）の出典を「出典：公共交通オープンデータセンター（時刻表 ○月○日時点）」に。足した関数 ydayOdptAt。t222 に確かめを足した（全部成功）
- **決めてほしいこと（1つ）**：同意の版（src/index.html の PRIVACY_VER = "2026-10-21"）は**上げていない**。上げると今の利用者全員に次に開いたとき同意をもう一度求める画面が出る。今回は集める情報を増やしていない書き足しなので、上げないのをおすすめ。上げるなら1行で直せる

## 3回目（12/5 10時50分 PM から・本人 OK）
- ①プライバシーポリシーの直し・②振り返りの共有画像の時刻は2回目で済み（本人 OK）
- ③**紺の時刻表の機材の列で長い機材名（「781/32G」など）が切れる**のを直した（デザイン担当の指摘・390／440 幅）
  - 機材の列を 34px → 40px（行き先の列から6px）。字の大きさ 12px はそのまま
  - 機材名を「/」のあとで折り返す（「781/」「32G」の2行）。1つの部分が列より長いときだけ字の途中で折る。「…」で切らない
  - 短い機材名（A359・B738）は1行のまま。長い機材名の行も高さ 54px 前後のまま（3つに分かれる「788/789/78G」だけ3行で少し高くなる）
  - 足した関数：ttEq（機材名を折り返せる形に）。変えた関数：boardTT（機材の列で ttEq を使う）。CSS：#v-ops .bdtt の列の幅と .c-eq・.c-eq .eqp
  - t223 を足した（390・440 の出発と到着で、全部の字が出る・列からはみ出さない・短いのは1行・行の高さ。18/18 成功）。t212・t220・t221・t222・t130・t133・t139・t148・t162・t209・t59・t24・t118・t124 も成功
  - 写真 docs/pm/shots-store-ready/eq-dep-390.png・eq-dep-440.png・eq-arr-390.png・eq-arr-440.png
- ④年齢区分 4+・iPhone だけ を上の一覧に書いた
- デザイン担当へ：直ったので S2（時刻表）を撮り直してよい（main に入る前に撮るなら、このブランチの web/ で）
- **決めてほしいこと**：前の回の「同意の版 PRIVACY_VER を上げない」（おすすめ）のまま。新しく決めてほしいことはなし

## 4回目（12/5 11時10分 PM から・急ぎ：Bundle ID）
- **Bundle ID を jp.soramemo.ios に**した（jp.soramemo.app は別のチームで登録済みで使えない）
  - ios-app/capacitor.config.json の appId
  - Xcode の PRODUCT_BUNDLE_IDENTIFIER（Debug と Release の両方）
  - Xcode の DEVELOPMENT_TEAM に旅そらのチーム **757VRR7VZP** を入れた（Debug と Release。秘密ではない）。Xcode を開くとはじめからこのチームで署名される
  - ios-app/README.md の手順：自分の iPhone で動かすときもストアに出すときも、Team は旅そら（757VRR7VZP）・Bundle Identifier は jp.soramemo.ios を確かめるだけ。App Store Connect で「新規 App」を作る手順（バンドル ID jp.soramemo.ios・SKU の例 soramemo-ios）を足した。前の無料の Personal Team の手順は外した
  - Info.plist は $(PRODUCT_BUNDLE_IDENTIFIER) のままなので変えていない。web/ と src/ は変えていない（変えた関数なし）
- 確かめた結果：t224 を足した（appId・Bundle ID 2つ・チーム ID 2つ・古い ID が残らない・README。8/8 成功）。build → build_www → `npx cap sync ios` が通り、同期された設定も jp.soramemo.ios。t222 も全部成功。Xcode での署名と Archive はこの環境（Linux）ではできないので、本人の Mac で確かめる
- 本人の Mac で：`git pull` のあと `cd ios-app && npm run sync && npm run open`。前に jp.soramemo.app で iPhone に入れたアプリは別のアプリとして残るので、要らなければ iPhone から消してよい（ログインしていれば記録はサーバーにある。デモの記録とログインしていない間のメモはその古いアプリの中だけなので消える）
- **決めてほしいこと**：新しくはなし（前の回の PRIVACY_VER は上げないまま）

## 5回目（12/5 11時25分 PM から・取り消し：Bundle ID は jp.soramemo.app のまま）
- 作ったもの：4回目の jp.soramemo.ios を **jp.soramemo.app に戻した**（旅そらのチームに「XC jp soramemo app」として登録済みだった）。上の4回目の「jp.soramemo.ios に」は取り消し
  - ios-app/capacitor.config.json の appId・Xcode の PRODUCT_BUNDLE_IDENTIFIER（Debug と Release）を jp.soramemo.app に
  - DEVELOPMENT_TEAM 757VRR7VZP はそのまま
  - ios-app/README.md：Bundle Identifier は jp.soramemo.app を確かめるだけ。App Store Connect の「新規 App」を作る手順は外し、「アプリ『そらメモ』（Apple ID 6843208033・jp.soramemo.app・旅行／ナビゲーション）は作成済み。新しく作らない」に
  - web/・src/ は変えていない（変えた関数なし）
- 確かめた結果：t224 を jp.soramemo.app に合わせた（jp.soramemo.ios が設定にも README にも残らないことも確かめる。9/9 成功）。build → build_www → `npx cap sync ios` が通り、同期された設定も jp.soramemo.app。t222 も全部成功。main（a77fdae1）は取り込み済み・ぶつかりなし
- 本人の Mac で：`git pull` のあと `cd ios-app && npm run sync && npm run open`。前に入れた jp.soramemo.app のアプリにそのまま上書きされる（4回目に書いた「古いアプリが別に残る」は起きない）
- **決めてほしいこと**：新しくはなし（前の回の PRIVACY_VER は上げないまま）
