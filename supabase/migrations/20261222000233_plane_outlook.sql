-- 機体専用の画面の「この先の運用（予想）」：夜をまたいで、次の日の便までたどる（12/22 本人「この先の運用予想と今までの運用を出して」）
--   今の predict_rotation_v2 は同じ日の中だけ（次の便まで10時間未満）なので、夜に見ると「この先」が空になる。
--   足すもの：その日の最後の便のあと、同じ機体が次の日の最初にどの便で飛んだか（前の42日）を数え、そこから先は今の rot_predict（learn_hi）でたどる。
--   決め方
--     ・分母は「その便で飛んだ日ぜんぶ」。その日のうちに続きを飛んだ日・次の日に飛ばなかった日も分母に入れる（当たりやすく見せない）
--     ・重みは新しい日ほど重く（14日で半分）だけ。曜日と同じ機体の重みは掛けない（ばらばらな夜でも4割を超えて見えてしまうため）
--     ・3回以上・4割以上のときだけ出す（今の予想と同じしきい値）。型と時刻表で入れない便は外す（rot_type_ok・rot_tt_ok）
--     ・share は「ここまで全部当たる割合」（前の便の share を掛けたもの）。4割を下回ったらそこで止める。先の便ほど自然に低くなる
--     ・予想していた最初の便の時刻を2時間過ぎても、その機体が見えないときは、つながりが切れたとみて出さない（missed に便を返す）
--   返す形は predict_rotation_v2 と同じ形に、next[] へ day（日本時間の日）・seen_of（分母）・night（夜をまたいだ最初の便）を足したもの
--   表・索引・RLS・毎晩の処理は変えない（関数を足すだけ・読むだけ）。影響はチェックイン（機体の画面）だけ、経営は関係しない
set lock_timeout = '5s';

create or replace function public.rot_overnight(p_reg text, p_day date, p_cs text, p_arr text)
returns table (callsign text, dep text, arr text, tod time, seen int, seen_of int, share numeric)
language sql stable security definer set search_path = public as $$
  with rt as (
    select mode() within group (order by type) as t from public.reg_legs
     where reg = p_reg and day between p_day - 42 and p_day and type is not null
  ), was as (
    -- p_cs で飛んだ日ごとに1行。その日のうちに続きがあれば nx は null（分母にだけ入る）
    select l.reg, l.day, nx.callsign as cs, nx.dep, nx.arr, (nx.first_at at time zone 'Asia/Tokyo')::time as tod,
           power(0.5, (p_day - l.day) / 14.0) as w
      from public.reg_legs l
      left join lateral (
        select n.* from public.reg_legs n
         where n.reg = l.reg and n.day = l.day + 1
           and not exists (select 1 from public.reg_legs s where s.reg = l.reg and s.day = l.day and (s.first_at, s.callsign) > (l.first_at, l.callsign))
         order by n.first_at, n.callsign limit 1
      ) nx on nx.dep is null or l.arr is null or nx.dep = l.arr
     where l.callsign = p_cs and l.day >= p_day - 42 and l.day < p_day
  ), fit as (
    -- この機体の型・その日の時刻表では飛べない便は、分母からも外す
    select w.* from was w, rt
     where w.cs is null or (public.rot_type_ok(p_day + 1, w.cs, rt.t) and public.rot_tt_ok(p_day + 1, w.cs, p_arr)
                            and (p_arr is null or w.dep is null or w.dep = p_arr))
  )
  select f.cs, mode() within group (order by f.dep), mode() within group (order by f.arr),
         percentile_disc(0.5) within group (order by f.tod), count(*)::int,
         (select count(*)::int from fit), sum(f.w) / nullif((select sum(w) from fit), 0)
    from fit f where f.cs is not null
   group by f.cs order by 7 desc, 1 limit 1
$$;
revoke all on function public.rot_overnight(text, date, text, text) from public, anon, authenticated;

-- 本体：p_day の p_cs のあと、その日の残りと次の日の便（合わせて8便まで）。p_day より前の記録（次の日の分は p_day まで）だけを使う
create or replace function public.rot_outlook(p_reg text, p_day date, p_cs text, p_arr text, p_tod time)
returns jsonb language plpgsql stable security definer set search_path = public as $$
declare
  steps jsonb := '[]'::jsonb; part jsonb; s jsonb; d date := p_day; cs text := p_cs; a text := p_arr; t time := p_tod;
  cum numeric := 1; seen text[] := array[p_cs]; nights int := 0; added int; o record;
begin
  loop
    -- その日のうち（rot_predict は1回4便までなので、続きがあればもう1回）
    loop
      part := public.rot_predict('learn_hi', p_reg, d, cs, a, t, 4); added := 0;
      for s in select x from jsonb_array_elements(part) with ordinality e(x, i) order by i loop
        exit when jsonb_array_length(steps) >= 8 or (s ->> 'callsign') = any(seen) or (s ->> 'time')::time <= t;
        exit when cum * coalesce((s ->> 'share')::numeric, 1) < 0.4;
        cum := cum * coalesce((s ->> 'share')::numeric, 1);
        steps := steps || (s || jsonb_build_object('day', d, 'share', round(cum, 2)));
        cs := s ->> 'callsign'; a := s ->> 'arr'; t := (s ->> 'time')::time; seen := seen || cs; added := added + 1;
      end loop;
      exit when added < 4 or jsonb_array_length(steps) >= 8;
    end loop;
    exit when nights >= 1 or jsonb_array_length(steps) >= 8;
    select * into o from public.rot_overnight(p_reg, d, cs, a);
    exit when o.callsign is null or o.seen < 3 or o.share < 0.4 or cum * o.share < 0.4;
    cum := cum * o.share; d := d + 1; nights := nights + 1;
    steps := steps || jsonb_build_object('callsign', o.callsign, 'dep', coalesce(o.dep, a), 'arr', o.arr, 'time', to_char(o.tod, 'HH24:MI'),
      'seen', o.seen, 'seen_of', o.seen_of, 'share', round(cum, 2), 'src', 'night', 'night', true, 'day', d);
    cs := o.callsign; a := o.arr; t := o.tod; seen := array[cs];   -- 日が変われば、同じ便名がまた出てよい
  end loop;
  return steps;
end $$;
revoke all on function public.rot_outlook(text, date, text, text, time) from public, anon, authenticated;

-- 画面向け
create or replace function public.plane_outlook(p_reg text) returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare cur record; v_dep text; v_arr text; nx jsonb; f jsonb; t0 timestamptz;
begin
  if p_reg is null or p_reg !~ '^[A-Z0-9-]{2,10}$' then return null; end if;
  select day, callsign, dep, arr, first_at, last_at, type into cur from public.reg_legs
   where reg = p_reg and day >= (now() at time zone 'Asia/Tokyo')::date - 1 order by last_at desc limit 1;
  if cur is null then return jsonb_build_object('reg', p_reg, 'known', null, 'next', '[]'::jsonb, 'src', 'reg', 'method', 'learn_out', 'estimate', true); end if;
  -- 今日の便の空港は夜に入るので、空いていれば同じ便名の前の42日でいちばん多い空港を使う
  select mode() within group (order by l.dep), mode() within group (order by l.arr) into v_dep, v_arr
    from public.reg_legs l where l.callsign = cur.callsign and l.day >= cur.day - 42 and l.day < cur.day;
  v_dep := coalesce(cur.dep, v_dep); v_arr := coalesce(cur.arr, v_arr);
  nx := public.rot_outlook(p_reg, cur.day, cur.callsign, v_arr, (cur.first_at at time zone 'Asia/Tokyo')::time);
  f := nx -> 0;
  if f is not null then
    t0 := ((f ->> 'day')::date + (f ->> 'time')::time) at time zone 'Asia/Tokyo';
    if t0 < now() - interval '2 hours' then nx := '[]'::jsonb; else f := null; end if;
  end if;
  return jsonb_build_object('reg', p_reg, 'src', 'reg', 'method', 'learn_out', 'estimate', true, 'type', cur.type,
    'known', jsonb_build_object('callsign', cur.callsign, 'dep', v_dep, 'arr', v_arr, 'first', cur.first_at, 'last', cur.last_at),
    'missed', f, 'next', nx);
end $$;
revoke all on function public.plane_outlook(text) from public;
grant execute on function public.plane_outlook(text) to anon, authenticated;

reset lock_timeout;
