# 報告：BA5 の G-YMMT とワンワールド塗装の知らせ（データ担当・12/3）

> 12/3 夜の続き：本人 OK で G-YMMU・G-YMME をコードの一覧に足した（G-YMMT は足さない）。出発したときの知らせの設計と文の見本は docs/pm/report-livery-depart.md。下の「足すときの SQL」は使わなくなったので消した。

ブランチ data/g-ymmt-livery（main 5446d2c7 から）。表・移行・RLS・コードは変えていない（移行・テストの番号は使っていない）。チェックイン・経営への影響なし。

## 結論
- **G-YMMT は、決まりの出典（公式・航空の報道・planespotters のニュース）ではワンワールド塗装と確かめられなかった。livery_extra には足していない**
  - BA の公式・報道で登録記号が出ているのは G-YMMR だけ（2022-12 の初号機。Simple Flying・Turning Left For Less の 2022-12-20 の記事）
  - G-YMMT のワンワールドの記録は、AirHistory.net（撮る人の写真の記録）の 2023-03-27 ガトウィックの1枚だけ。そのあとの 2023-04-08 ヒースロー・2023-04-27 グラン・カナリア・2024-02-11 ヒースローの写真には付いていない（付いていない＝ふつうの塗装、とまでは言えない）。AirHistory.net の 2025〜2026 の新しい写真（#979418）は検索では「G-YMMT・Oneworld」で出るが、開けず中身は読めなかった
  - planespotters・JetPhotos・Airliners.net・FlyerTalk の頁はこの回は開けなかった（Flightradar24 は使っていない）
- **ついでに見た BA のほかの 777-200ER：G-YMMU と G-YMME もワンワールド塗装の記録がある**（同じく AirHistory.net だけ。公式・報道は見つからず）
  - G-YMMU：2023-01-21「Newly painted oneworld livery」、2023-03-25・2025-01-11・2025-11-23（BA213 ボストン行き）もワンワールド。いちばん確か。11/16 の報告で本人が BA5 で見たと言っていた機体
  - G-YMME：2024-04-07 ガトウィック「recently been re-painted and now wears the Oneworld promotional livery」
  - つまり BA のワンワールド塗装の 777 は G-YMMR の1機ではなく、少なくとも3機（R・U・E）、たぶん T も
- 12/3 の BA5 で知らせが出なかったのは、**一覧（liveries.ts の ALLIANCE と livery_extra）に G-YMMT がないため**とみられる。知らせの関数は一覧に載った登録記号しか見ない（airport-traffic の recordLiveries → liveryMap）。ほかの理由（位置が 1,500km の手前で取れていなかったか）は本番の記録で確かめる（下の SQL）

## 作ったもの
1. 読むだけの SQL：tools/pm-queries/ba5_livery.sql（PM の読むだけの問い合わせで流せる。params=day=2026-12-03）
   - 1：その日と前の日の BAW5・BAW6 の機体（reg_legs）。BA5 が本当に G-YMMT だったか
   - 2：BAW5 の着陸（foreign_legs）と、日本のまわりの円で初めて見えてから着陸までの分（mins_seen）。**約100分（777 で 1,500km）より短ければ、一覧に載っていても早めの知らせは出ず、着陸の数分前の知らせだけになる**
   - 3：候補4機（G-YMMR・T・U・E）が前の60日に日本へ来た日と便（どのくらい来るか）
   - 4：livery_sightings に残った G- の塗装機（一覧に載った機体だけが残る）
   - 手元の本物の Postgres 16 に同じ列の表を作り、作り物の行で流して形を確かめた。`node tools/pm_query.mjs --check ba5_livery.sql` OK
2. 足すときの SQL（書く SQL・本人が決めてから SQL Editor で）：docs/pm/g-ymmt-livery-extra.sql（G-YMMU・G-YMME・G-YMMT の3行。足したい行だけ残す。on conflict do nothing）

## 本人に決めてほしいこと（PM のおすすめで可）
1. 出典の強さ：撮る人の写真の記録（AirHistory.net）を出典にしてよいか。前例は 11/23 のアメリカン航空（airportspotting.com＝撮る人向けの一覧）を本人の OK で使った
   - おすすめ：**G-YMMU・G-YMME は足す**（記録が複数・「塗り直した」と書いてある）。**G-YMMT は本人が自分の目で見た・撮ったなら足す**（11/16 の決まり「本人の目撃を出典に」）。Flightradar24 の画面で見ただけなら足さない
2. 足すなら docs/pm/g-ymmt-livery-extra.sql を SQL Editor で流す（コードの反映は要らない）。あとでコードの一覧（liveries.ts）にも移すかは次の回で
3. ba5_livery.sql を流して結果を貼る（2 の mins_seen が 100 分より短ければ、早めの知らせの距離の見直しを別に出す）

## 出典（読めたもの）
- Simple Flying「British Airways Applies Its 1st oneworld Livery Since The Boeing 747's Retirement」https://simpleflying.com/british-airways-1st-boeing-777-oneworld-livery/
- Turning Left For Less（2022-12-20）https://www.turningleftforless.com/news-heathrows-ceos-alternate-view-of-reality-bas-major-changes-for-2023-and-new-b777-livery/
- AirHistory.net G-YMMT の一覧 https://www.airhistory.net/registration/G-YMMT ・G-YMMU の一覧 https://www.airhistory.net/registration/G-YMMU ・G-YMMU #541112・#870575 ・G-YMME #674618 https://www.airhistory.net/photo/674618/G-YMME
