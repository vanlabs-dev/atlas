-- The screener board (change: subnet-screener). The boards table gains one
-- allowed name. Nothing else changes: public read, no public write. The
-- check in 001_boards.sql is inline, so Postgres named it boards_name_check.

alter table public.boards drop constraint if exists boards_name_check;
alter table public.boards add constraint boards_name_check
  check (name in ('mining', 'fleet', 'network', 'upgrades', 'screener'));
