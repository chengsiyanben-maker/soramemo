-- ランキングに出る名前（会社名・アライアンス名）に、禁止語の確認と、運営が名前を戻す仕組みを足す（12/9 審査対策・ガイドライン 1.2）
--   ・ほかの人に見える文字は、会社名（companies.name：全国・拠点・友だちのランキング）とアライアンス名（co3_alliances.name）だけ。表示名（user_profiles）は本人にしか見えない
--   ・禁止語は ops.ng_words（利用者からは読めない・足すのは運営が SQL で）。比べるときは両方を「そろえて」から部分一致で見る：
--       NFKC（全角英数→半角・半角カナ→全角）→ 小文字 → ひらがな→カタカナ → 空白・記号・長音を取る
--   ・弾くのは表の引き金（before insert / update of name）。版 1.0 のアプリが呼ぶ関数（co_rename・co3_ally_create・co3_ally_rename）は中身も形も変えない（t162）
--     エラーの文は 'invalid name: ng word'。版 1.0 は 'invalid name' を含むので「会社名は1〜20文字で入れてください。」と出る（1.0.1 で専用の文にする）
--   ・運営：admin_names(検索語) で名前を探し、admin_name_reset('company'|'alliance', id) で初めの名前に戻す（記録は ops.admin_actions）
--   ・いま入っている名前で禁止語に当たるものは、この移行で初めの名前に戻す
--   影響：チェックイン側の表・関数は変えない。経営側は引き金2つと運営の関数2つを足すだけ

create table if not exists ops.ng_words (
  word       text primary key check (char_length(btrim(word)) between 1 and 40),
  note       text,
  created_at timestamptz not null default now()
);
alter table ops.ng_words enable row level security;   -- ポリシーなし＝利用者からは見えない
revoke all on ops.ng_words from public, anon, authenticated;

-- 比べる前にそろえる（上の説明のとおり）
create or replace function ops.name_fold(p text) returns text
language sql immutable set search_path = '' as $$
  select regexp_replace(
           translate(lower(normalize(coalesce(p, ''), NFKC)),
             'ぁあぃいぅうぇえぉおかがきぎくぐけげこごさざしじすずせぜそぞただちぢっつづてでとどなにぬねのはばぱひびぴふぶぷへべぺほぼぽまみむめもゃやゅゆょよらりるれろゎわゐゑをんゔゕゖ',
             'ァアィイゥウェエォオカガキギクグケゲコゴサザシジスズセゼソゾタダチヂッツヅテデトドナニヌネノハバパヒビピフブプヘベペホボポマミムメモャヤュユョヨラリルレロヮワヰヱヲンヴヵヶ'),
           '[[:space:][:punct:]・･ー〜～＿　]', '', 'g')
$$;
revoke all on function ops.name_fold(text) from public, anon, authenticated;

create or replace function ops.name_ng(p text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from ops.ng_words w
                  where ops.name_fold(w.word) <> '' and position(ops.name_fold(w.word) in ops.name_fold(p)) > 0)
$$;
revoke all on function ops.name_ng(text) from public, anon, authenticated;

-- はじめの禁止語（性的な語・差別語・脅しのうち、空港や会社の名前の一部になりにくいもの。足すのは運営が SQL で）
insert into ops.ng_words (word, note) values
  ('ちんこ', '性的'), ('ちんぽ', '性的'), ('まんこ', '性的'), ('おまんこ', '性的'), ('せっくす', '性的'), ('ぽるの', '性的'),
  ('ふぇらちお', '性的'), ('おなにー', '性的'), ('れいぷ', '性的・暴力'), ('ごうかん', '性的・暴力'), ('強姦', '性的・暴力'), ('痴漢', '性的'),
  ('fuck', '罵倒'), ('bitch', '罵倒'), ('cunt', '罵倒'), ('whore', '性的'), ('porn', '性的'), ('penis', '性的'), ('pussy', '性的'),
  ('nigger', '差別'), ('nigga', '差別'), ('faggot', '差別'), ('ひとらー', '差別'), ('hitler', '差別'), ('nazi', '差別'),
  ('きちがい', '差別'), ('キチガイ', '差別'), ('気違い', '差別'), ('支那', '差別'), ('ちょうせんじん', '差別'),
  ('死ね', '脅し'), ('氏ね', '脅し'), ('殺す', '脅し'), ('ころす', '脅し'), ('kill you', '脅し'), ('爆破', '脅し')
on conflict (word) do nothing;

-- 名前を入れる・変えるときに弾く（会社・アライアンス）
create or replace function ops.name_guard() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if ops.name_ng(new.name) then raise exception 'invalid name: ng word'; end if;
  return new;
end $$;
revoke all on function ops.name_guard() from public, anon, authenticated;

drop trigger if exists companies_name_guard on public.companies;
create trigger companies_name_guard before insert or update of name on public.companies
  for each row execute function ops.name_guard();
drop trigger if exists co3_alliances_name_guard on public.co3_alliances;
create trigger co3_alliances_name_guard before insert or update of name on public.co3_alliances
  for each row execute function ops.name_guard();

-- いま入っている名前で当たるものは、初めの名前に戻す（アライアンスは名前が重ならないよう番号を付ける）
update public.companies set name = 'そらメモ航空' where ops.name_ng(name);
update public.co3_alliances set name = 'アライアンス' || id where ops.name_ng(name);

-- 運営：名前を探す（会社・アライアンス。p_q が空なら新しい順に）
create or replace function public.admin_names(p_q text default null, p_limit integer default 50) returns jsonb
language plpgsql stable security definer set search_path = public, ops set statement_timeout = '10s' as $$
declare lim integer := least(greatest(coalesce(p_limit, 50), 1), 200); q text := nullif(btrim(coalesce(p_q, '')), '');
begin
  if not is_admin() then raise exception 'admin only'; end if;
  return jsonb_build_object(
    'companies', coalesce((select jsonb_agg(jsonb_build_object('id', x.user_id, 'name', x.name, 'hidden', x.hide_rank, 'ng', ops.name_ng(x.name)))
                             from (select c.user_id, c.name, c.hide_rank from companies c
                                    where q is null or position(ops.name_fold(q) in ops.name_fold(c.name)) > 0
                                    order by c.created_at desc limit lim) x), '[]'::jsonb),
    'alliances', coalesce((select jsonb_agg(jsonb_build_object('id', x.id, 'name', x.name, 'ng', ops.name_ng(x.name)))
                             from (select a.id, a.name from co3_alliances a
                                    where q is null or position(ops.name_fold(q) in ops.name_fold(a.name)) > 0
                                    order by a.id desc limit lim) x), '[]'::jsonb));
end $$;
revoke all on function public.admin_names(text, integer) from public, anon;
grant execute on function public.admin_names(text, integer) to authenticated;

-- 運営：名前を初めの名前に戻す。p_kind は company（p_id＝利用者ID）か alliance（p_id＝アライアンスの番号）
create or replace function public.admin_name_reset(p_kind text, p_id text, p_note text default null) returns text
language plpgsql security definer set search_path = public, ops set statement_timeout = '10s' as $$
declare old text; nn text;
begin
  if not is_admin() then raise exception 'admin only'; end if;
  if p_kind = 'company' then
    select name into old from companies where user_id = p_id::uuid;
    if not found then raise exception 'not found'; end if;
    nn := 'そらメモ航空';
    update companies set name = nn where user_id = p_id::uuid;
  elsif p_kind = 'alliance' then
    select name into old from co3_alliances where id = p_id::bigint;
    if not found then raise exception 'not found'; end if;
    nn := 'アライアンス' || p_id::bigint;
    update co3_alliances set name = nn where id = p_id::bigint;
  else
    raise exception 'bad kind';
  end if;
  insert into ops.admin_actions (admin_id, action, target, detail)
  values (auth.uid(), 'name_reset', p_kind || ':' || p_id, jsonb_build_object('old', old, 'note', nullif(btrim(coalesce(p_note, '')), '')));
  return nn;
end $$;
revoke all on function public.admin_name_reset(text, text, text) from public, anon;
grant execute on function public.admin_name_reset(text, text, text) to authenticated;
