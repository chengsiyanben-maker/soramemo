-- プライバシーポリシーの改定 2026-12-04（ログインの確認コード、iPhone のアプリの部品・通知・画像の保存を追記。privacy.html の改定日と同じ）
-- アプリの PRIVACY_VER を 2026-12-04 にするので、その版を同意できる版の一覧に足す（12/14 版 1.0 の出し直し）
insert into public.terms_versions (kind, version, effective_on, url) values
  ('privacy', '2026-12-04', date '2026-12-04', 'https://soramemo.jp/privacy.html')
on conflict (kind, version) do nothing;
