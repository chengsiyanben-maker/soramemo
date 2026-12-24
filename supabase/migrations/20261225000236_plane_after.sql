-- そらメモ＋「乗った機体のその後」（12/24 本人「そのごは１便まで無料でそれ以降は課金に使用」）
--   乗った便の機体（flight_history の登録記号）が、降りたあとに飛んだ便を reg_legs（機体の位置の記録）から数えて返す。
--   決め方
--     ・無料で見られるのは、機体の記録が付いた便のうち、いちばん新しい1便だけ（12/24 本人の選択。新しく乗ると入れ替わる）。前の便は そらメモ＋（is_plus）
--       どれがいちばん新しいかは、アプリの言い分ではなく、サーバーにある本人の flights で決める（便名がない便は、同じ日・同じ区間の手入力の便名で補う。画面の「1便にまとめる」と同じ）
--     ・「降りたあと」＝到着の時刻より後に見え始めた便。到着の時刻がなければ出発の1時間後、どちらもなければ次の日の0時（自分の乗った便を数えないため）
--     ・返すのは数えた結果と、最初の1便・いちばん新しい1便だけ（元の記録をまとめて配らない）
--   影響：関数を3つ足すだけ（読むだけ）。表・索引・RLS・今ある関数・無料の画面は変えない
set lock_timeout = '5s';

-- 便名・日・出発の空港 → 毎日の記録の1行（flight_facts と同じ選び方。欠航と登録記号のない便は返さない）
create or replace function public.plane_after_flight(p_f text, p_d date, p_a text)
returns table (reg text, type text, since timestamptz)
language sql stable security definer set search_path = public as $$
  select h.reg, h.type,
         coalesce(h.ata, h.atd + interval '1 hour', ((h.svc_date + 1)::timestamp at time zone 'Asia/Tokyo'))
    from public.flight_history h
   where h.svc_date = p_d and h.dep = p_a and h.reg is not null and not h.cancelled
     and (public.flight_no_norm(h.flight) = public.flight_no_norm(p_f)
          or exists (select 1 from unnest(h.also) o where public.flight_no_norm(o) = public.flight_no_norm(p_f)))
   order by (public.flight_no_norm(h.flight) = public.flight_no_norm(p_f)) desc limit 1
$$;
revoke all on function public.plane_after_flight(text, date, text) from public, anon, authenticated;

-- 本人の便のうち、機体の記録が付いたいちばん新しい1便
create or replace function public.plane_after_newest(p_uid uuid)
returns table (f text, d date, a text)
language sql stable security definer set search_path = public as $$
  select n.no, n.d, ap.iata
    from public.flights fl
    join public.airports ap on ap.id = fl.from_airport and ap.iata ~ '^[A-Z]{3}$'
    cross join lateral (
      select (fl.dep_at at time zone 'Asia/Tokyo')::date as d,
             upper(coalesce(nullif(fl.flight_no, ''), (
               select m.flight_no from public.manual_flights m
                where m.user_id = fl.user_id and m.from_airport = fl.from_airport and m.to_airport = fl.to_airport
                  and m.flown_on = (fl.dep_at at time zone 'Asia/Tokyo')::date and m.flight_no is not null order by m.id limit 1))) as no
    ) n
   where fl.user_id = p_uid and n.no is not null
     and exists (select 1 from public.plane_after_flight(n.no, n.d, ap.iata))
   order by fl.dep_at desc, fl.id desc limit 1
$$;
revoke all on function public.plane_after_newest(uuid) from public, anon, authenticated;

-- 画面向け：p = [{"f":"JL501","d":"2026-12-01","a":"HND"}, …]（40便まで）
--   返す形：{ plus, free:{f,d,a}|null, items:[{f,d,a,reg,type,since,legs,days,aps,top:[空港,回数],next:{…},last:{…}}] }
--   そらメモ＋でない人には、いちばん新しい1便だけを返す（free は、その便。まだなければ null）
create or replace function public.plane_after(p jsonb) returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare uid uuid := auth.uid(); v_plus boolean; k record; v_items jsonb;
begin
  if uid is null then raise exception 'not signed in'; end if;
  v_plus := public.is_plus(uid);
  select * into k from public.plane_after_newest(uid);
  with q as (
    select x ->> 'f' as f, (x ->> 'd')::date as d, x ->> 'a' as a, i
      from jsonb_array_elements(case when jsonb_typeof(p) = 'array' then p else '[]'::jsonb end) with ordinality as t(x, i)
     where i <= 40 and x ->> 'f' ~ '^[A-Z0-9]{2}[0-9]{1,4}[A-Z]?$' and x ->> 'd' ~ '^\d{4}-(0[1-9]|1[0-2])-([0-2]\d|3[01])$' and x ->> 'a' ~ '^[A-Z]{3}$'
  ), ok as (
    select q.*, h.reg, h.type, h.since from q cross join lateral public.plane_after_flight(q.f, q.d, q.a) h
     where v_plus or (q.d = k.d and q.a = k.a and public.flight_no_norm(q.f) = public.flight_no_norm(k.f))
  ), r as (
    select ok.*, s.*
      from ok cross join lateral (
        with l as (
          select g.callsign, g.dep, g.arr, g.day, g.first_at, g.last_at from public.reg_legs g
           where g.reg = ok.reg and g.day >= ok.d and g.first_at > ok.since
        )
        select (select count(*)::int from l) as legs, (select count(distinct day)::int from l) as days, (select count(distinct arr)::int from l) as aps,
               (select jsonb_build_array(arr, count(*)) from l where arr is not null group by arr order by count(*) desc, arr limit 1) as top,
               (select jsonb_build_object('callsign', callsign, 'dep', dep, 'arr', arr, 'first', first_at, 'last', last_at) from l order by first_at limit 1) as nx,
               -- 今日の便の空港は夜に入るので、空いていれば同じ便名の前の42日でいちばん多い空港を使う（plane_outlook と同じ）
               (select jsonb_build_object('callsign', z.callsign, 'first', z.first_at, 'last', z.last_at,
                         'dep', coalesce(z.dep, (select mode() within group (order by u.dep) from public.reg_legs u where u.callsign = z.callsign and u.day >= z.day - 42 and u.day < z.day)),
                         'arr', coalesce(z.arr, (select mode() within group (order by u.arr) from public.reg_legs u where u.callsign = z.callsign and u.day >= z.day - 42 and u.day < z.day)))
                  from (select * from l order by last_at desc limit 1) z) as la
      ) s
  )
  select coalesce(jsonb_agg(jsonb_build_object('f', f, 'd', d, 'a', a, 'reg', reg, 'type', type, 'since', since,
           'legs', legs, 'days', days, 'aps', aps, 'top', top, 'next', nx, 'last', la) order by i), '[]'::jsonb) into v_items from r;
  return jsonb_build_object('plus', v_plus, 'items', v_items,
    'free', case when k.f is null then null else jsonb_build_object('f', k.f, 'd', k.d, 'a', k.a) end);
end $$;
revoke all on function public.plane_after(jsonb) from public, anon;
grant execute on function public.plane_after(jsonb) to authenticated;

reset lock_timeout;
