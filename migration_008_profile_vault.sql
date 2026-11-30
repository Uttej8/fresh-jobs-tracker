-- Phase 7: expose the matching profile name(s) so the website can file applied jobs into a per-profile vault.
-- Run once in Supabase -> SQL Editor. Safe to re-run. (Includes the public-read lines from migration_005.)
drop view if exists latest_jobs;
create view latest_jobs with (security_invoker = true) as
with cut as (
  -- "last session" ended at 2:00 AM IST = 20:30 UTC. Anything detected after that is new this session.
  select (
    (date_trunc('day', now() at time zone 'utc') + interval '20 hours 30 minutes')
    - case when (now() at time zone 'utc')::time < time '20:30' then interval '1 day' else interval '0 day' end
  ) at time zone 'utc' as session_start
),
base as (
  select j.*,
         coalesce(j.posted_at, j.first_detected_at) as effective_at,
         (j.posted_at is not null) as has_posted_date,
         greatest(0, extract(epoch from (now() - coalesce(j.posted_at, j.first_detected_at))) / 3600.0) as age_hours
  from jobs j
  where j.status = 'active'
    -- Cross-source dedupe: hide a job if the SAME company+title+location is already active on a
    -- DIFFERENT source and was detected earlier. Same-source twins are kept (could be separate openings).
    and not exists (
      select 1 from jobs o
      where o.fingerprint = j.fingerprint and o.status = 'active' and o.source_id <> j.source_id
        and (o.first_detected_at, o.id) < (j.first_detected_at, j.id)
    )
)
select
  b.company, b.title, b.location, b.workplace_type, b.experience_level, b.employment_type,
  case when b.age_hours < 3   then 'last_3h'
       when b.age_hours < 24  then 'last_24h'
       when b.age_hours < 72  then 'last_3d'
       when b.age_hours < 168 then 'last_7d'
       else 'older' end as freshness,
  (case when b.has_posted_date then 'Posted ' else 'First seen ' end)
    || (case when b.age_hours < 1  then 'under 1h'
             when b.age_hours < 24 then floor(b.age_hours)::int::text || 'h'
             else floor(b.age_hours / 24)::int::text || 'd' end)
    || ' ago' as freshness_label,
  (b.first_detected_at > c.session_start) as new_this_session,
  (r.earlier_seen is not null) as possible_repost,   -- an older, now-closed twin exists: may be a re-listing
  b.posted_at, b.first_detected_at, b.application_url, b.source_id,
  b.location_confidence,
  coalesce(b.salary_text, 'Not listed') as salary,
  b.salary_min, b.salary_max, b.salary_currency, b.salary_period, b.salary_source,
  to_char(b.posted_at at time zone 'Asia/Kolkata', 'DD Mon YYYY, HH12:MI AM') || ' IST' as posted_ist,
  to_char(b.first_detected_at at time zone 'Asia/Kolkata', 'DD Mon YYYY, HH12:MI AM') || ' IST' as first_seen_ist,
  coalesce(cb.industry, 'Unknown') as industry,
  (select string_agg(p.name, ', ' order by p.name) from profiles p where p.id = any(b.profile_ids)) as profile_names
from base b
cross join cut c
left join company_boards cb on cb.source_id = b.source_id and cb.board_token = b.board_token
left join lateral (
  select min(o.first_detected_at) as earlier_seen
  from jobs o
  where o.fingerprint = b.fingerprint and o.id <> b.id and o.status = 'closed'
    and o.first_detected_at < b.first_detected_at
) r on true
order by b.first_detected_at desc, b.effective_at desc;




alter view latest_jobs set (security_invoker = false);
grant select on latest_jobs to anon;
