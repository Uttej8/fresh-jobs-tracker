# Job board site
1. Supabase -> SQL Editor: run supabase/migration_005_public_read.sql (run it AGAIN any time a later migration recreates latest_jobs).
2. Supabase -> Project Settings -> API: copy the Project URL and the Publishable key. Edit the two CONFIG lines in site/index.html.
   (The Publishable key is meant to be public. NEVER put the Secret key here.)
3. Vercel (vercel.com, log in with GitHub) -> Add New -> Project -> pick this repo -> set Root Directory to `site` -> Deploy.
4. Applied/Hidden marks live in your browser only (per device).
