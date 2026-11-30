-- Workday setup. Run once in Supabase -> SQL Editor. Safe to re-run. Does not touch existing boards.
insert into sources (id, name) values ('workday', 'Workday') on conflict do nothing;
truncate company_import;          -- clear old import rows (already loaded) so the new CSV is the only content
