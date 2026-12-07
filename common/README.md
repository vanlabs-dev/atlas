# common

Shared plumbing. Standard library only. Nothing here runs on its own, and
nothing here knows a component's schema, config or credentials.

| File | What it gives |
|---|---|
| `atlas_store.py` | `open_store(db_path, schema_sql, migrations)`: write-ahead logging, a 10 second lock wait, and migrations that run once and are counted in `PRAGMA user_version`. `open_readonly(db_path)` for a store that must not be written. `add_columns` for migrations. `load_retention(path)` and `prune(connection, policy)` for the retention policy. |
| `atlas_env.py` | `read_env_file(path)` and the one order for a credential: the env files first, then the process environment (`lookup`, `merged`). |
| `atlas_secrets.py` | One list of registered secret values for the process (`register`), and `redact` / `redact_tree`: registered values, then the pattern rules of `inventory/atlas_redact.py`, one marker `[REDACTED]`. `describe(exc)` gives the type and message of a caught error as one redacted line, for a path that absorbs an error and goes on. |
| `atlas_time.py` | `utc_now()`: the ISO 8601 UTC timestamp every store row uses. |
| `atlas_fs.py` | `atomic_write(path, text, private=False)`: replace a file whole. |
| `atlas_chain.py` | Block time: `BLOCK_SECONDS` (12, the target) and `BLOCKS_PER_DAY` (7,200) for counts of blocks and amounts per day; `BLOCK_SECONDS_MEASURED` (12.015) only to place a block on the clock away from a recorded block time. |
| `atlas_bounds.py` | Reads with a size limit: `read_body(response, max_bytes)`, `read_text(path, max_bytes)` and `run_capped(command, max_bytes=...)`. Each raises `TooLarge` when the source has more; none returns a cut result. |
| `atlas_mcp.py` | The base of the four MCP servers: JSON-RPC framing over stdio, the handshake, the error shape, the call log, and `read_text_lines` (a file tool reads at most 2 MiB). A server keeps its tool table and its `handle_tool_call`. |

## Use

A component adds this directory to `sys.path` and keeps its own names:

```python
sys.path.insert(0, os.path.join(_REPO_ROOT, "common"))

import atlas_store  # noqa: E402
from atlas_time import utc_now as _utc_now  # noqa: E402

MIGRATIONS = (_add_spec_columns,)   # append only

def open_store(db_path):
    return atlas_store.open_store(db_path, SCHEMA_SQL, MIGRATIONS)
```

## Rules

- **Migrations are append only.** A migration's position in the list is
  its number. Never reorder or remove one. A migration must not commit and
  must not call `executescript`: the opener owns the transaction.
- **Migration 1 is a guard.** Stores from before 2026-12-07 have
  `user_version` 0 and already hold their added columns, so the first
  migration of each component adds a column only when it is missing.
- **Register a secret, do not pass it around.** A value registered by one
  component is stripped by every component in the process, and the
  Telegram send check refuses it.
- **The MCP servers import `atlas_mcp` only.** Their import lists are
  pinned by tests, and `atlas_mcp` itself is pinned to modules that
  cannot start a process, open a connection or open a database. Do not
  import `atlas_store` or `atlas_secrets` from it.
- **Read from outside through `atlas_bounds`.** An HTTP reply, a file
  of a third-party clone and the output of a command on one have no
  size you control. Give each read a limit and decide what a source
  over it means (spec `bounded-reads`).
- **Not used by** the inventory collector (it runs from its own
  directory).

## Retention

Each store has a `retention.json` beside its code. It lists every table
of the schema with one rule:

| Rule | Meaning |
|---|---|
| `"forever"` | History that is kept on purpose |
| `"state"` | Current state, rewritten in place |
| `{"own_rule": "..."}` | The component bounds the table itself; the text says where |
| `{"days": N, "column": "...", "keep_latest_per": "..."}` | `prune` deletes rows older than N days; with `keep_latest_per`, the newest row of each key stays |

`tools/tests/test_retention.py` fails when a table has no rule, so add
the rule with the table. `prune` deletes at most 20,000 rows of a table
in one call and runs last in the fleet reconcile pass and the live-data
gate poll. Deleting rows stops a store file from growing; it does not
shrink it.

Tests: `python3 -m unittest discover -s common/tests`.
