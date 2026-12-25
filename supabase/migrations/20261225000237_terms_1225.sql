-- 利用規約とプライバシーポリシーの改定（そらメモ＋を iPhone のアプリの App Store で売るため）。アプリの TERMS_VER・PRIVACY_VER と同じ日付
insert into public.terms_versions (kind, version, effective_on, url) values
  ('terms',   '2026-12-25', date '2026-12-25', 'https://soramemo.jp/terms.html'),
  ('privacy', '2026-12-25', date '2026-12-25', 'https://soramemo.jp/privacy.html')
on conflict (kind, version) do nothing;
