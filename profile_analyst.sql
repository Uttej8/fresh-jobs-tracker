-- Adds the "Data & Business Analyst" profile. Run once in Supabase -> SQL Editor. Safe to re-run.
-- Unclear locations are ON (Remote / Hybrid jobs included) and the age limit is 21 days, like your first profile.
with p as (
  insert into profiles (name, active, include_unclear_location, max_age_days)
  select 'Data & Business Analyst', true, true, 21
  where not exists (select 1 from profiles where name = 'Data & Business Analyst')
  returning id
)
insert into profile_titles (profile_id, title)
select p.id, t from p, unnest(array[
  'Data Analyst','Business Analyst','Business Intelligence Analyst','BI Analyst','Data Marketing Analyst',
  'Marketing Analyst','Analytics Analyst','Reporting Analyst','Insights Analyst','Business Systems Analyst',
  'Analyst'    -- plain "Analyst": broad, also catches financial/security/risk analysts
]) as t;

select pr.name, count(*) as titles from profiles pr join profile_titles t on t.profile_id = pr.id group by pr.name;
-- If plain "Analyst" brings too much noise, switch just that one title off (no code change, applies next run):
--   update profile_titles set enabled = false where title = 'Analyst';
