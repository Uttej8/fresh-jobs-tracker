-- Reliable hourly trigger for the collector, run from Supabase instead of GitHub's best-effort timer.
-- Do the steps IN ORDER. Never paste the token into chat or into a file in the repo.
--
-- STEP A (GitHub): github.com -> your profile picture -> Settings -> Developer settings -> Personal access tokens ->
--   Fine-grained tokens -> Generate new token. Name: supabase-trigger. Expiration: 1 year (set a reminder).
--   Repository access: Only select repositories -> fresh-jobs-tracker.
--   Permissions -> Repository permissions -> Actions: Read and write. Generate and copy the token (github_pat_...).
-- STEP B (Supabase): Database -> Extensions -> enable "pg_cron" and "pg_net".
-- STEP C (here): replace PASTE_TOKEN_HERE below with the token, then run block 1 ONCE.
-- STEP D: run block 2 (the schedule).  Then run block 3 a few minutes after the first slot to verify.

-- block 1: store the token encrypted in Supabase Vault
select vault.create_secret('PASTE_TOKEN_HERE', 'github_token', 'Token that starts the collector workflow');

-- block 2: 12:10-19:10 UTC, Monday-Friday = 5:40 PM to 12:40 AM IST (UTC is the pg_cron default)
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

-- block 3: verify. status_code 204 means GitHub accepted the trigger (a run appears under Actions as "workflow_dispatch").
-- select created, status_code, content from net._http_response order by created desc limit 5;
-- select start_time, status, return_message from cron.job_run_details order by start_time desc limit 5;

-- To remove the schedule later:  select cron.unschedule('trigger-collector');
