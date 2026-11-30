-- Run AFTER importing workday_import.csv into the company_import table.
-- Everything is added DISABLED. Companies already present are never overwritten.
insert into company_boards (source_id, board_token, company_name, enabled, batch, disabled_reason, recheck_minutes)
select source_id, board_token, company_name, false, batch, nullif(disabled_reason, ''), recheck_minutes
from company_import
where source_id = 'workday'
on conflict (source_id, board_token) do nothing;

select count(*) as workday_boards,
       count(*) filter (where batch = 1) as pilot,
       count(*) filter (where disabled_reason like 'blocked%') as blocked,
       count(*) filter (where recheck_minutes = 180) as every_3h,
       count(*) filter (where recheck_minutes = 1380) as once_a_day
from company_boards where source_id = 'workday';
-- Pilot first (about 15 boards):
--   update company_boards set enabled = true where source_id = 'workday' and batch = 1;
