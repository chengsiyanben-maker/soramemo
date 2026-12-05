# そらメモ iPhone のアプリ（Capacitor 8）

決定事項【11/18】作り方 A：今の web（src/index.html を組み立てた web/）を Capacitor で包み、位置・共有・外のリンクだけネイティブの部品。まず自分用（シミュレーターと自分の iPhone・無料）。

- 中身は web と同じ。web/ を www/ に写し、capacitor.js を1行足すだけ（build_www.mjs）
- 本番の https://soramemo.jp を読み込むだけの形（server.url）にはしない
- アプリの中だけで働く入れ物は src/index.html の `NATIVE`・`capPlugin`・`capGeoInstall`・`capShareInstall`・`capLinkInstall`（ブラウザでは何もしない）
- 12/4 から、外の CDN（cdn.jsdelivr.net）の部品（supabase-js・three.js・leaflet・maplibre・zxing）は npm の同じ版を www/vendor に入れて読む（電波がなくても開ける・審査の 2.5.2 対策）。版は package.json の devDependencies と src/index.html の URL をそろえる（ずれると build_www.mjs が止まる）。使用許諾の文は www/vendor/LICENSES.txt
- プライバシーの申告は ios/App/App/PrivacyInfo.xcprivacy（追跡なし）。iPhone だけ（iPad は出さない）
- アプリの中では使わないもの：サービスワーカー・Web Push（APNs ができるまで）・ロボット除け（Turnstile）
- 位置は「使用中のみ」。使う理由の文は ios/App/App/Info.plist

## Mac で動かす（ターミナルに1行ずつ貼る）

```
cd ~/dev/soramemo
```
```
git fetch origin && git switch main && git pull
```
```
node -v
```
（v22 より古ければ `brew install node@22 && brew link --overwrite --force node@22`）
```
cd ios-app && npm ci && npm run sync
```
```
npm run open
```
Xcode が開いたら：上の真ん中で「iPhone 17」などのシミュレーターを選んで ▶。

自分の iPhone で動かすとき：
1. iPhone を USB でつなぎ、Xcode の上の真ん中でその iPhone を選ぶ
2. 左の「App」→「Signing & Capabilities」→ Team が旅そらのチーム（757VRR7VZP）になっているか確かめる（はじめから入れてある。出ていなければ Xcode の 設定 → Accounts で旅そらの Apple ID にサインイン）。Bundle Identifier は `jp.soramemo.ios`（`jp.soramemo.app` は別のチームで登録済みなので使わない）
3. iPhone の 設定 → プライバシーとセキュリティ → デベロッパモード を ON（再起動する）
4. ▶ を押す。はじめは iPhone の 設定 → 一般 → VPNとデバイス管理 で自分の Apple ID を「信頼」
5. 有料の Apple Developer のチームなので、7日で開けなくなることはない（前の無料の Personal Team の形のときだけ7日）

web の直しを取り込むとき（web/ はブランチに入っている）：
```
cd ~/dev/soramemo && git pull && cd ios-app && npm run sync
```

## ストアに出す（TestFlight・審査）
1. `cd ~/dev/soramemo && git switch main && git pull && cd ios-app && npm ci && npm run sync`
2. `npm run open` → Xcode の左の「App」→「Signing & Capabilities」→ Team が旅そら（757VRR7VZP）・Bundle Identifier が `jp.soramemo.ios` か確かめる（どちらもはじめから入れてある）
   - はじめの1回だけ：App Store Connect の「マイ App」→ ＋「新規 App」→ プラットフォーム iOS・名前「そらメモ」・言語 日本語・バンドル ID `jp.soramemo.ios`・SKU（例 soramemo-ios）でアプリを作る
3. 「General」の Version（例 1.0.0）と Build（出すたびに1ずつ上げる）を確かめる
4. 上の真ん中の行き先を「Any iOS Device (arm64)」→ メニューの Product → Archive
5. できた一覧（Organizer）で「Distribute App」→「App Store Connect」→「Upload」
6. App Store Connect の TestFlight にビルドが出たら、試す人を足す。足りないものの一覧は docs/pm/report-store-ready.md
