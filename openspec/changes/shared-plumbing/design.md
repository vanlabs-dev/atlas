# Design

## Context

Atlas is a set of scripts, one directory per component, with no package.
Components find each other by adding a sibling directory to `sys.path`.
Module names carry the prefix `atlas_` so that nothing shadows a
standard-library module.

## Decisions

### D1. A directory on the path, not a package

`common/` holds plain modules named `atlas_store`, `atlas_env`,
`atlas_secrets`, `atlas_time` and `atlas_fs`. A component adds `common/`
to `sys.path` once, at import, as it does for its other siblings. The
audit plan named the files `store.py`, `env.py` and so on; those names
would be importable as top-level `store` and `env`, which is the
shadowing risk the prefix exists to prevent.

Alternative: an installable package. Rejected: it needs packaging on the
Pi, and the project installs nothing.

### D2. Components keep their names

Each component keeps `open_store(db_path)` as a three-line function that
passes its own schema and migration list to the shared opener. `redact`,
`register_secret`, `load_env` and `_utc_now` stay as names in the module
that had them. Callers, other components and tests see no change.

### D3. Migrations are counted

Stores from before this change have `user_version` 0 and already hold the
columns that were added over time. Migration 1 of each component is the
guard it ran on every open ("add the column if it is missing"), so it is
safe on such a store and a no-op on a new one. Later migrations append to
the list; a migration's position is its number.

Migrations run inside one `BEGIN IMMEDIATE` transaction. A second process
that opens the store at the same time waits, reads the new count and runs
nothing. A migration that raises rolls back, and the count does not move.

The live-data store's backfill (`eligibility` NULL to `eligible`) ran on
every open. It is part of migration 1 now. Every crossing written since
the guard carries its own value, so the statement had nothing left to
change.

### D4. Write-ahead logging on every store

The opener asks for write-ahead logging on each open. The mode is a
property of the file, so the first open after the deploy switches a
store for good. The switch needs a moment when no other connection is in
a transaction. When it does not get one inside the lock wait, the opener
prints one line to stderr, the store works in its old mode, and the next
open tries again. The job does not fail.

Readers open with `mode=ro` as the same user in a writable directory, so
they can attach to the shared-memory file. The upgrade sandbox binds the
worktree only and reads no store.

### D5. One secret list for the process

`atlas_secrets.REGISTERED` is one list. The upgrade job, the grounding
job and the probe load the live-data and Telegram modules into one
process. Before, each module held its own list, so the Telegram send
check did not know the provider key that the live-data module had
registered. Now it refuses a message that holds any registered value.
This is stricter, on purpose.

The marker is `[REDACTED]`, which `inventory/atlas_redact.py` already
used. The markers `[REDACTED-KEY]`, `[REDACTED-SECRET]` and `[redacted]`
go. No stored row is rewritten; old audit rows keep the marker they were
written with.

`atlas_secrets` loads `inventory/atlas_redact.py` on first use. That file
stays where it is: the four MCP servers and the inventory collector
import it directly.

### D6. File first, then the process environment

`atlas_env.lookup` reads the env files in order, then the process
environment. Telegram, live data and the publisher already did this. The
fleet read the process environment first. No unit in the repository sets
`GITHUB_TOKEN`, so the fleet reads the same value as before on the Pi.

The reader accepts `export NAME=value`, one pair of matching quotes, and
`#` comments. It reads a regular file only, and it lets a permission
error on a regular file raise.

## Risks

- **A store stays in rollback mode.** Covered by D4; the stderr line
  shows in the unit's journal. Check with `PRAGMA journal_mode` after the
  first pass.
- **A message is refused for a registered value.** The send check now
  knows every value of the repository `.env` in the jobs that load it.
  One of them is the alert chat id, a number. A message that holds the
  same digits is refused and recorded as `scrub-refused`. The chance is
  small and the ledger shows it.
- **Rollback.** `git revert` restores the old openers. A store in
  write-ahead mode keeps working with them; `user_version` is ignored by
  the old code.
