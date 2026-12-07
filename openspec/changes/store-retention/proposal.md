# Proposal

## Why

No store said how long it keeps a table. Some tables were bounded by code
in five different places, and the rest grew. A read of the Pi on
2026-12-07 showed where the growth is: `metric_branch_tips` in the fleet
store holds 333 MB and grew by 106 MB in November; `chain_params` in the
live-data store holds 437,893 readings. The code reads only the newest
row of each subnet or parameter from both (engineering audit 2026-12-07,
items P1 and P3, task M2-2).

The audit counted about 35 unbounded tables. The read corrected that:
eight tables already have a limit in code, 849 MB of the fleet store is
the search index of current files, and most of the others are small
history that alerts, the site or the effectiveness gate read.

## What Changes

- Each store has a tracked `retention.json` that lists every table of its
  schema with one of four rules: kept forever, current state, bounded by
  the component's own rule, or a limit in days.
- A shared prune step (`common/atlas_store.py`) deletes rows past a limit
  in days. It can keep the newest row of each key, and it deletes at most
  20,000 rows of a table in one call.
- Two tables get a limit, decided by the operator on 2026-12-07:
  `metric_branch_tips` 30 days and `chain_params` 90 days. Both keep the
  newest row of each subnet or parameter.
- The fleet reconcile pass and the live-data gate poll run the prune step
  last. A failure is recorded and does not fail the pass.
- Three indexes: `gate_events (netuid, observed_at)`,
  `signal_events (netuid, created_at)` and
  `chain_params (item, observed_at)`.
- A test fails when a table of any schema is not in its `retention.json`.

Not changed: every limit that already exists in code keeps its place and
its config key; the policy file names it. No table is deduplicated.
`chain_param_events`, the record of every parameter change, is kept
forever.

## Capabilities

### New Capabilities
- `store-retention`: every table has a stated retention, and limits in
  days are enforced in the pass that writes the table.

## Impact

- New: `retention.json` in `repotrack/`, `knowledge/`, `livedata/`,
  `telegram/` and `fleet/`; `common/tests/test_retention.py`,
  `fleet/tests/test_retention.py`, `livedata/tests/test_retention.py`,
  `tools/tests/test_retention.py`.
- Changed: `common/atlas_store.py`, `fleet/atlas_fleet.py`,
  `fleet/atlas_fleet_signals.py`, `livedata/atlas_live.py`.
- The Pi: the first passes after the deploy delete the backlog (about
  49,000 branch-tip snapshots and the parameter readings from before
  2026-09-08). The store files do not shrink: SQLite reuses the freed
  pages, so the files stop growing. Getting the space back needs a
  `VACUUM`, which is a separate operator step.
- History that is lost: branch lists older than 30 days and parameter
  readings older than 90 days can no longer be looked up by hand.
