-- BA のワンワールド塗装の 777-200ER を livery_extra に足す SQL（データ担当・12/3・report-g-ymmt.md）
-- **本人が決めてから** SQL Editor で流す（書く SQL。データ担当は流していない）。足したい行だけ残して流す
-- 表に足せば、次の機体の記録（30秒ごと）から運用タブ・空港のいま・特別塗装機の知らせに出る（コードの反映は要らない）
-- 出典は撮る人向けの写真の記録（AirHistory.net の写真の「Promotional Titles: Oneworld」）。公式・報道・planespotters のニュースでは確かめられていない
-- 同じ登録記号がもうあれば何もしない（on conflict do nothing）
insert into public.livery_extra (reg, name, airline, kind, src, note) values
  -- G-YMMU：2023-01-21 ヒースロー「Newly painted oneworld livery」、2023-03-25・2025-01-11・2025-11-23 もワンワールドの記録（いちばん確か）
  ('G-YMMU', 'ワンワールド塗装（777-200ER）', 'ブリティッシュ・エアウェイズ', 'alliance', 'https://www.airhistory.net/registration/G-YMMU', 'AirHistory.net 2023-01〜2025-11 の写真の記録。公式・報道は未確認'),
  -- G-YMME：2024-04-07 ガトウィック「recently been re-painted and now wears the Oneworld promotional livery」
  ('G-YMME', 'ワンワールド塗装（777-200ER）', 'ブリティッシュ・エアウェイズ', 'alliance', 'https://www.airhistory.net/photo/674618/G-YMME', 'AirHistory.net 2024-04 の写真の記録。公式・報道は未確認'),
  -- G-YMMT：ワンワールドの記録は 2023-03-27 ガトウィックの1枚だけ。その後の 2023-04・2024-02 の写真には付いていない（弱い）。本人が見た・撮ったなら足す
  ('G-YMMT', 'ワンワールド塗装（777-200ER）', 'ブリティッシュ・エアウェイズ', 'alliance', 'https://www.airhistory.net/registration/G-YMMT', 'AirHistory.net 2023-03 の写真の記録1枚＋本人の目撃（2026-12-03 BA5）。公式・報道は未確認')
on conflict (reg) do nothing;
