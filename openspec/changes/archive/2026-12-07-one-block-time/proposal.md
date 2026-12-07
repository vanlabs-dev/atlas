# Proposal

## Why

Three modules each wrote the chain's block time as a number of their
own: 7,200 blocks a day in `fleet/atlas_fleet_mining.py` and in the
notifier's message builders, and 12.015 seconds a block in
`fleet/atlas_fleet_signals.py`. The site wrote a fourth, 12,000 ms.
Nothing said that 7,200 and 12.015 are answers to two questions, so they
read as one quantity with a 0.125% disagreement (engineering audit
2026-12-07, item A5, task M3-4).

## What Changes

- `common/atlas_chain.py` defines the block time once, as two named
  figures:
  - `BLOCK_SECONDS` (12) and `BLOCKS_PER_DAY` (7,200, derived): the
    chain's target. For a count of blocks as days and an amount per
    block as an amount per day.
  - `BLOCK_SECONDS_MEASURED` (12.015): the measured mean. Only to place
    a block on the clock away from a recorded block time.
- The mining screen and the notifier import `BLOCKS_PER_DAY`. The signal
  measurement imports `BLOCK_SECONDS_MEASURED`. Each module keeps its
  old name, so callers and tests do not change.
- A test fails when any other Python module writes a block time as a
  number, and when the site's `BLOCK_MS` differs from the target.

Not changed: any number. Every figure a pass stores or a message shows
is the same as before.

## Capabilities

### New Capabilities
- `block-time`: the one definition of the chain's block time and the
  rule for which figure answers which question.

## Impact

- New: `common/atlas_chain.py`, `tools/tests/test_block_time.py`.
- Changed: `fleet/atlas_fleet_mining.py`, `fleet/atlas_fleet_signals.py`,
  `telegram/atlas_telegram_messages.py`, a comment in
  `web/src/data/block.ts`, `common/README.md`, `docs/decisions.md`.
- The Pi: no config change and no change in output.
