-- プライバシーポリシーの改定（12/15 iPhone のアプリの通知：APNs のデバイストークンを保存することを追記・PR #363）。アプリの PRIVACY_VER と同じ日付
insert into public.terms_versions (kind, version, effective_on, url) values
  ('privacy', '2026-12-15', date '2026-12-15', 'https://soramemo.jp/privacy.html')
on conflict (kind, version) do nothing;
