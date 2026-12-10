-- Apple でサインイン（12/10 1.0.1・本人「Appleでサインインも1.0.1に」）
-- 1. apple_tokens：Apple から引き換えた refresh token。退会のときに Apple との連携を解く（revoke）ためだけに持つ
--    利用者からは読めも書けもしない（RLS を有効にして方針なし・権限も外す）。サーバーの関数（service_role）だけが使う
--    アカウントを消すと一緒に消える（on delete cascade）。delete-account は消す前に revoke する
create table if not exists public.apple_tokens (
  user_id uuid primary key references auth.users (id) on delete cascade,
  refresh_token text not null,
  updated_at timestamptz not null default now()
);
alter table public.apple_tokens enable row level security;
revoke all on public.apple_tokens from public, anon, authenticated;

-- 2. プライバシーポリシーの改定（Apple でサインインのとき Apple から受け取る情報を追記）。アプリの PRIVACY_VER と同じ日付
insert into public.terms_versions (kind, version, effective_on, url) values
  ('privacy', '2026-12-10', date '2026-12-10', 'https://soramemo.jp/privacy.html')
on conflict (kind, version) do nothing;
