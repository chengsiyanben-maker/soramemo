-- 過去の便のまとめ取り込みを、過去1年分はだれでも使えるようにする（12/22 本人「すべて直そう、無料でいいよ」）
--   ・そらメモ＋でない人：過去1年（日本時間）の便だけなら取り込める。1年より前の行が1つでもあれば、これまでと同じ plus required
--     （画面を開いたまま日付が変わっても断らないよう、1日だけ余裕をみる）
--   ・便名（"no"。任意）を flight_no に入れる
--   ・同じ日・同じ区間で、便名がどちらかにないか同じ記録がもうあれば、その行は入れない（電波が切れて押し直しても二重にならない）。返す数は入れた数
--   ・引数・戻り値の型・500件まで・権限（anon は不可）は移行 007 と同じ
-- 影響：フライト（記録帳）だけ。印・稼ぎ・ランキングには入らない
set lock_timeout = '5s';

create or replace function public.import_manual_flights(p_rows jsonb) returns integer
language plpgsql security definer set search_path = public as $$
declare uid uuid := auth.uid(); n integer; since date := ((now() at time zone 'Asia/Tokyo')::date - interval '1 year')::date - 1;
begin
  if uid is null then raise exception 'not signed in'; end if;
  if jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) = 0 then raise exception 'no rows'; end if;
  if jsonb_array_length(p_rows) > 500 then raise exception 'too many rows'; end if;
  if not is_plus(uid) and exists (select 1 from jsonb_array_elements(p_rows) r where (r->>'date')::date < since) then raise exception 'plus required'; end if;
  insert into manual_flights (user_id, from_airport, to_airport, flown_on, airline, flight_no)
  select uid, x.f, x.t, x.d, x.al, x.no
    from (select (r->>'from')::integer f, (r->>'to')::integer t, (r->>'date')::date d, nullif(r->>'airline', '') al, nullif(r->>'no', '') no
            from jsonb_array_elements(p_rows) as r) x
   where not exists (select 1 from manual_flights m where m.user_id = uid and m.flown_on = x.d and m.from_airport = x.f and m.to_airport = x.t
                       and (m.flight_no is null or x.no is null or m.flight_no = x.no));
  get diagnostics n = row_count;
  return n;
end;
$$;

revoke all on function public.import_manual_flights(jsonb) from public, anon;
grant execute on function public.import_manual_flights(jsonb) to authenticated;
