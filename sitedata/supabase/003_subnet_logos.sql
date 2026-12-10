-- Subnet logos (change: subnet-logos). One row per subnet that has a logo
-- the Pi could fetch and check. The site reads the image through its own
-- route, so a visitor's browser never calls an owner's host. Public read,
-- no public write, as for the boards: row-level security is on, the only
-- policy allows SELECT, and the publisher writes with the secret key.
--
-- The owner's address is not stored, only its hash, which is enough to see
-- that it changed. `body` is the image in base64, at most 1 MiB of bytes.

create table if not exists public.subnet_logos (
  netuid integer primary key check (netuid between 1 and 65535),
  content_type text not null
    check (content_type in ('image/png', 'image/jpeg', 'image/webp', 'image/svg+xml')),
  content_hash text not null check (content_hash ~ '^[0-9a-f]{64}$'),
  source_hash text not null check (source_hash ~ '^[0-9a-f]{64}$'),
  body text not null check (length(body) <= 1500000),
  checked_at timestamptz not null,
  published_at timestamptz not null default now()
);

alter table public.subnet_logos enable row level security;

drop policy if exists "subnet logos are public" on public.subnet_logos;
create policy "subnet logos are public" on public.subnet_logos
  for select to anon, authenticated using (true);

revoke insert, update, delete, truncate on public.subnet_logos from anon, authenticated;
grant select on public.subnet_logos to anon, authenticated;
