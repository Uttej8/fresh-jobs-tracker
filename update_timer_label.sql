-- Run once in Supabase -> SQL Editor AFTER you have updated collect.yml on GitHub.
-- Replaces the existing hourly timer so its runs are titled "Collect jobs (supabase-timer)".
select cron.unschedule('trigger-collector');
select cron.schedule('trigger-collector', '10 12-19 * * 1-5', $$
  select net.http_post(
    url := 'https://api.github.com/repos/Uttej8/fresh-jobs-tracker/actions/workflows/collect.yml/dispatches',
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'github_token'),
      'Accept', 'application/vnd.github+json',
      'X-GitHub-Api-Version', '2022-11-28',
      'User-Agent', 'supabase-pg-cron',
      'Content-Type', 'application/json'),
    body := jsonb_build_object('ref', 'main', 'inputs', jsonb_build_object('trigger', 'supabase-timer'))
  ) $$);
-- check it:  select jobid, jobname, schedule, active from cron.job;
