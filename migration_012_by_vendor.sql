-- Per-vendor numbers in the run history. Run once in Supabase -> SQL Editor, BEFORE uploading the new main.py.
alter table collection_runs add column if not exists by_source jsonb;

-- recent_runs (same view you use now) + two new columns at the end:
--   matching_by_vendor = jobs that match your profiles right now, per vendor (existing + new)
--   new_by_vendor      = brand-new jobs found in that run, per vendor
drop view if exists recent_runs;
create view recent_runs with (security_invoker = true) as
select to_char(r.started_at at time zone 'Asia/Kolkata', 'DD Mon YYYY, HH12:MI AM') || ' IST' as started_ist,
       r.duration_s, r.boards_ok, r.boards_failed, r.boards_skipped, r.boards_disabled,
       r.inserted, r.updated, r.closed, r.detail_fetches, r.error,
       (select string_agg(e.key || ' ' || coalesce(e.value->>'matched', '0'), ' | ' order by e.key)
          from jsonb_each(r.by_source) e) as matching_by_vendor,
       (select string_agg(e.key || ' +' || (e.value->>'inserted'), ' | ' order by e.key)
          from jsonb_each(r.by_source) e where coalesce((e.value->>'inserted')::int, 0) > 0) as new_by_vendor
from collection_runs r
where r.source_id = 'all'
order by r.started_at desc
limit 50;

-- One row per run per vendor, for a closer look
drop view if exists recent_runs_by_vendor;
create view recent_runs_by_vendor with (security_invoker = true) as
select to_char(r.started_at at time zone 'Asia/Kolkata', 'DD Mon, HH12:MI AM') || ' IST' as started_ist,
       e.key as vendor,
       coalesce((e.value->>'boards_ok')::int, 0) as boards_ok,
       coalesce((e.value->>'boards_failed')::int, 0) as boards_failed,
       coalesce((e.value->>'fetched')::int, 0) as postings_read,
       coalesce((e.value->>'matched')::int, 0) as matching_jobs,
       coalesce((e.value->>'inserted')::int, 0) as new_jobs,
       coalesce((e.value->>'updated')::int, 0) as updated,
       coalesce((e.value->>'closed')::int, 0) as closed
from collection_runs r, jsonb_each(r.by_source) e
where r.source_id = 'all'
order by r.started_at desc, e.key;
