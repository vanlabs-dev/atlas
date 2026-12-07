# Proposal

## Why

Four handlers in the fleet caught every exception and left no trace. The
paths are fail-soft on purpose: a price read that fails must not stop
the signal pass, and a parameter watch that fails must not stop the
mining screen. But with no trace, a read that stopped working for good
looked the same as one that worked (engineering audit 2026-12-07, item
Q2, task M3-3). The audit named five handlers; the fifth was in
`subnt/`, removed in change `remove-retired-code`.

## What Changes

- Each of the four handlers prints one line to stderr: the module, what
  was not done, the exception type and its message. The line is
  redacted and at most 300 characters. The path then goes on as before.
  - `atlas_fleet_signals.default_price_fetcher`
  - `atlas_fleet_signals._livedata_db_path`
  - `atlas_fleet_signals.delivery_tiers`
  - `atlas_fleet_mining.collect_snapshot` (the two subnet parameter
    watches)
- `common/atlas_secrets.py` gains `describe(exc)`: the type and message
  of a caught error as one redacted line.

Not changed: what any of the four paths returns, and the handlers that
already record a failure (a count in the pass summary or a row in the
store).

## Capabilities

### Modified Capabilities
- `fleet-signals`: a fail-soft read names the error it absorbs.
- `mining-triage`: a failed parameter watch is named.

## Impact

- Changed: `fleet/atlas_fleet_signals.py`, `fleet/atlas_fleet_mining.py`,
  `common/atlas_secrets.py`, `common/README.md`, `docs/decisions.md`.
- New: `fleet/tests/test_absorbed_errors.py`; one case in
  `common/tests/test_common.py`.
- The Pi: the fleet pass may print new lines to the journal when one of
  these reads fails. No alert is added.
