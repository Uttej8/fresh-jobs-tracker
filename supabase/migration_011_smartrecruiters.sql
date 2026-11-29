-- SmartRecruiters setup. Run once in Supabase -> SQL Editor. Safe to re-run. Does not touch existing boards.
insert into sources (id, name) values ('smartrecruiters', 'SmartRecruiters') on conflict do nothing;

-- Slow lane: a board with recheck_minutes = 1440 is checked about once a day. NULL or 0 = every run (all existing boards).
alter table company_boards add column if not exists recheck_minutes int;

-- Holding table for the CSV import (the same trick as before)
create table if not exists company_import (source_id text, board_token text, company_name text, batch int);
alter table company_import add column if not exists disabled_reason text;
alter table company_import add column if not exists recheck_minutes int;
alter table company_import enable row level security;
truncate company_import;       -- clears the old import rows; they are already loaded into company_boards
