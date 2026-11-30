# Find Job

A personal job tracker. It reads public job boards of thousands of companies, keeps only the jobs that match your
profiles (US, recent, right titles), and shows them on a website with salary, freshness and a two-click "Did you apply?" flow.

```
Supabase timer (hourly, Mon-Fri) ──> GitHub Actions ──> collector/main.py ──> Supabase Postgres <── site/index.html (Vercel)
 GitHub's own cron = backup only          reads company job boards              jobs, profiles,        public page, read-only
```

## What is where
| Folder | Purpose |
|---|---|
| `collector/` | Python collector: one adapter per vendor in `collector/sources/`, filters in `filters.py`, salary reading in `salary.py`, the run in `main.py` |
| `site/` | The website: a single static `index.html` (no build step), deployed by Vercel with Root Directory `site` |
| `supabase/` | SQL: `schema.sql` (full schema), numbered `migration_*.sql` files, imports, `maintenance.sql` |
| `tests/` | Offline tests (`pip install pytest`, then `pytest tests`). They need no network |
| `.github/workflows/collect.yml` | The workflow that runs the collector |

## Vendors
| Vendor | Notes |
|---|---|
| Greenhouse, Lever, Ashby | Main sources (thousands of boards). Salary from vendor fields or posting text |
| SmartRecruiters | Full-time only (`SR_EMPLOYMENT`). Staffing firms are imported as blocked. Most boards sit in the slow lane |
| Workday | Reads newest postings first and stops at 30 days; detail call per new match. Run a pilot before enabling more |
| Workable | Adapter exists, no companies loaded |

## Schedule
- **Main trigger:** a Supabase `pg_cron` job starts the workflow 12:10-19:10 UTC, Monday-Friday (5:40 PM to 12:40 AM IST). See `supabase/migration_010_github_trigger.sql`.
- **Backup:** the GitHub cron in `collect.yml` (GitHub's timer is best-effort). Its runs skip boards checked in the last 45 minutes.
- **Manual:** Actions -> Collect jobs -> Run workflow.
- Run titles show who started them: `(supabase-timer)`, `(manual)` or `(schedule)`.

## Secrets (never put these in a file)
| Where | Name | Notes |
|---|---|---|
| GitHub -> Settings -> Secrets -> Actions | `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | The service key has full database access |
| Supabase Vault | `github_token` | Fine-grained token limited to this repo, permission Actions: read and write. Expires, so set a reminder |
| `site/index.html` (`CFG` lines) | Project URL + **Publishable** key | Public by design. Never use the secret key here |

## Profiles and companies (all in SQL, no code changes)
- Profiles and titles: tables `profiles`, `profile_titles`. Example: `supabase/profile_analyst.sql`.
- Companies: table `company_boards` (`source_id` + `board_token`). Bulk import: load a CSV into `company_import`, then run the matching `*_load.sql`.
- Lanes: `recheck_minutes` (e.g. 1380 = once an evening). `batch` numbers let you enable companies in steps.
- Dead boards switch themselves off after 3 failed runs (404/410) or 12 other failures. A 429 never counts. Auto-disabled boards have `disabled_reason like 'auto-disabled%'`; blocked ones start with `blocked`.

## Useful settings (workflow environment)
`RUN_BUDGET_MINUTES` (30), `MIN_RECHECK_MINUTES`, `DETAIL_CAP` (40), `WORKERS` (16), `SR_EMPLOYMENT`, `WD_EMPLOYMENT`,
`FUNNEL_SOURCES`, `HOUSEKEEPING` (off). Nothing is deleted automatically unless `HOUSEKEEPING=on`.

## Reading the data
Open these views in Supabase: `latest_jobs`, `recent_runs`, `recent_runs_by_vendor`, `board_health`, `board_overview`,
`recent_location_rejections`, `storage_usage`. Times are stored in UTC; the views add IST text columns.

## The website
Jobs, Applied and Hidden tabs. Filters, profile switcher, time zone picker (IST and four US zones), CSV export of applied jobs.
Applied, hidden jobs and hidden companies are saved **in the browser only**, so export a CSV backup now and then.
A small "build ..." label at the bottom of the page shows which version is live.

## Known limits
- GitHub's own schedule is unreliable, which is why Supabase is the main timer.
- Job descriptions are not stored (only read in memory for salary). `include_keywords` therefore only sees titles for Greenhouse and Workday.
- Posting dates from Workday are day-level estimates until the detail call gives the exact day.
- Free-tier limits: Supabase 500 MB database, GitHub Actions is free for public repos.
