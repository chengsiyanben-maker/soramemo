begin read only;
set statement_timeout = '60s';
\copy (select * from public.reg_legs where day between '2026-12-09' and '2026-12-10' and (arr='SDJ' or dep='MMB' or dep='SDJ') order by first_at) to 'out/legs.csv' csv header
\copy (select * from public.flight_schedule where svc_date='2026-12-10' and (dep='MMB' or arr='SDJ' or dep='SDJ') order by std) to 'out/sched.csv' csv header
\copy (select * from public.flight_changes where svc_date='2026-12-10' and (dep='MMB' or arr='SDJ' or dep='SDJ') order by at) to 'out/changes.csv' csv header
\copy (select * from public.flight_history where svc_date between '2026-12-09' and '2026-12-10' and (dep='MMB' or arr='SDJ' or diverted_to is not null) order by std) to 'out/hist.csv' csv header
\copy (select tp.* from public.track_points tp where tp.t > '2026-12-09T20:00:00Z' and tp.callsign in (select callsign from public.reg_legs where day='2026-12-10' and (arr='SDJ' or dep='MMB')) order by callsign, t) to 'out/track.csv' csv header
\copy (select table_name, column_name from information_schema.columns where table_schema='public' and table_name in ('ops_log','arr_watch','flight_tracks','track_points') order by table_name, ordinal_position) to 'out/cols.csv' csv header
\copy (select svc_date, flight, dep, length(pts) len, array_length(alts,1) n from public.flight_tracks where svc_date='2026-12-10' and dep='MMB') to 'out/ftracks.csv' csv header
rollback;
