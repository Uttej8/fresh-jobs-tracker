-- Run AFTER importing smartrecruiters_import.csv into the company_import table.
-- Everything is added DISABLED. Blocked companies stay disabled with a reason. Existing companies are never overwritten.
insert into company_boards (source_id, board_token, company_name, enabled, batch, disabled_reason, recheck_minutes)
select source_id, board_token, company_name, false, batch, nullif(disabled_reason, ''), recheck_minutes
from company_import
where source_id = 'smartrecruiters'
on conflict (source_id, board_token) do nothing;

select count(*) as smartrecruiters_boards,
       count(*) filter (where disabled_reason like 'blocked%') as blocked,
       count(*) filter (where recheck_minutes > 0) as slow_lane,
       count(*) filter (where batch is not null) as in_batches
from company_boards where source_id = 'smartrecruiters';
-- Then: drop table company_import;   (optional cleanup)
