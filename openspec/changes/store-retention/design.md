# Design

## Decisions

### D1. One policy file per store, every table listed

`retention.json` sits beside the component's code and is tracked. Its
`tables` object maps each table to a rule:

| Rule | Meaning |
|---|---|
| `"forever"` | History that is kept on purpose |
| `"state"` | Current state, rewritten in place; it does not grow with time |
| `{"own_rule": "..."}` | The component bounds the table itself; the text says where |
| `{"days": N, "column": "...", "keep_latest_per": "..."}` | The shared prune step deletes rows older than N days |

Listing every table is the point: the answer to "how long is this kept"
is one file, and `tools/tests/test_retention.py` builds each store's
schema and fails when a table is missing from the file or the file names
a table the schema does not have. The tables of a search index (an FTS5
table and its shadow tables) follow the table they index and are not
listed.

Alternative: one file for all stores. Rejected: a component owns its
schema, and its policy belongs beside it.

### D2. Existing limits stay where they are

`mine_econ`, `mine_mechanism`, `signal_prices`, `signal_vectors`,
`panel_snapshot`, `metric_activity_repos`, `calls` and `response_cache`
already have a limit in code, some with rules a plain age cannot express
(the price history never drops below the longest outcome horizon). They
keep their code and their config keys. The policy file marks them
`own_rule` and says where the limit is. Moving them would change tested
behaviour for no gain.

### D3. The newest row of a key is never pruned

`_record_param` compares a new reading with the last stored one to find
a change. The fleet board shows the last branch snapshot of each subnet.
A plain age limit would delete the last row of a parameter that is no
longer read, or of a subnet whose repository has been unreachable for a
month; the next reading would then look like a first observation.
`keep_latest_per` keeps a row unless a newer row of the same key exists.

### D4. A bounded delete, last in the pass

One call deletes at most 20,000 rows of a table (`PRUNE_BATCH`). The
first passes after a new limit clear the backlog in a few steps, and no
single transaction holds the write lock for long. The step runs after
every other part of the pass, so the pass reads the full store.

Measured on a workstation with stores the size of the Pi's: 20,000
branch-tip snapshots take 0.5 s, 20,000 parameter readings 0.06 s, and
the new `chain_params` index builds in 0.2 s.

### D5. A prune failure does not fail the pass

A wrong policy file or a store error is recorded (an `audit` row
`prune-failed` in the fleet store, a `prune-failed` health event in the
live-data store) and shown in the pass summary. The readings of the pass
are already stored, and the next pass tries again. The handler names the
errors it expects: `sqlite3.Error`, `ValueError`, `OSError`.

### D6. Names come from the tracked file and are checked

Table and column names go into SQL text. They come from `retention.json`
only, and every name must match `[A-Za-z_][A-Za-z0-9_]*` both when the
file is loaded and when `prune` runs.

### D7. Indexes where growth changes the cost

- `chain_params (item, observed_at)`: the "newer row exists" check of the
  prune step.
- `gate_events (netuid, observed_at)`: the hover count runs once per
  subnet per poll on a table that is kept forever.
- `signal_events (netuid, created_at)`: the cooldown lookup, same reason.

The audit also named `mine_econ WHERE ts = ?`. That query already uses
the primary key `(ts, netuid)`, so it gets no index.

## Risks

- **A row that something still reads is deleted.** Both pruned tables are
  read by "newest row per key" only; `rg` over the readers and the tests
  in `fleet/tests/test_retention.py` and `livedata/tests/test_retention.py`
  cover it.
- **The file does not shrink.** Stated in the proposal. Size stops
  growing; `VACUUM` is the operator's step.
- **Rollback.** `git revert` stops the pruning. Deleted rows do not come
  back.
