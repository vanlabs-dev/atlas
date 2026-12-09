# Proposal

## Why

Each component grew its own copy of the same plumbing: five store
openers, four `.env` readers, six redaction functions with four different
markers, and seventeen copies of one time helper. The copies drifted. Only
the fleet store used write-ahead logging, so a long write on any other
store blocked every reader. Two stores used a 5 second lock wait and three
used 10. The fleet read `GITHUB_TOKEN` from the process environment first;
every other component read the file first. A fix in one copy did not reach
the others (engineering audit 2026-12-07, items Q1, P2 and S8, task M2-1).

## What Changes

- A new directory `common/` holds the shared plumbing as standard-library
  modules: `atlas_store.py`, `atlas_env.py`, `atlas_secrets.py`,
  `atlas_time.py` and `atlas_fs.py`.
- Every component store opens through one opener: write-ahead logging, a
  10 second lock wait, and schema changes that run once and are counted
  in `PRAGMA user_version`. Each component keeps its schema, its
  `open_store(db_path)` and its store file.
- Every env reader uses one file format and one order: the env file
  first, then the process environment. The fleet's `GITHUB_TOKEN` lookup
  changes to this order.
- Every redaction function uses one list of registered values for the
  process, the pattern rules of `inventory/atlas_redact.py`, and one
  marker, `[REDACTED]`. The fleet's `redact` and the publisher's `redact`
  gain the pattern rules.
- The components keep their old names (`open_store`, `load_env`,
  `redact`, `register_secret`, `_utc_now`, `_atomic_write`), so callers
  and tests do not change.

Not changed: the four MCP servers (their import lists are pinned by
tests; they move with the shared server base, task M2-3), the inventory
collector (it stays runnable from its own directory), the backup tool,
and where `inventory/atlas_redact.py` lives. No table, column or stored
value changes.

## Capabilities

### New Capabilities
- `shared-plumbing`: how every component opens a store, reads an env
  file, strips secrets, and replaces a file.

## Impact

- New: `common/`, `common/tests/test_common.py`,
  `upgrade/tests/test_shared_secrets.py`.
- Changed: the main module of `repotrack`, `knowledge`, `telegram`,
  `livedata`, `fleet` (eight files), `sitedata` (two files), `upgrade`,
  `grounding`, `hermes` and `hardening`.
- Tests: four assertions change. Two in `livedata/tests/test_plumbing.py`
  and one in `fleet/tests/test_econ_judge.py` name the marker. One in
  `sitedata/tests/test_compose.py` matched the text of the read-only
  open. `livedata/tests/test_gate.py` resets `user_version` so the test
  still stands for a store from before the guard.
- The Pi: the first run of each job after the deploy switches its store
  to write-ahead logging. The stores gain `-wal` and `-shm` files. The
  backup tool copies through the SQLite backup API, which is safe for
  these stores.
