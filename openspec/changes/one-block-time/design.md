# Design

## Decisions

### D1. Two figures, because there are two questions

The chain's parameters count time in blocks at the target rate: a limit
of 7,200 blocks is one day by definition, whatever the clock says. A
message that turns `NetworkRateLimit` into days, and an emission per
block turned into an emission per day, use that convention.

The signal measurement asks a different question: at what clock time
was block N sealed, when no recorded block time is near. There the
measured mean (12.015 s over 1,496 anchors) is closer to the truth than
the target, and the difference grows with the distance: 0.125% is about
three hours over 100 days.

So one number for both would make one of the two worse. Rounding the
measurement to 12 would move extrapolated registration times; using
12.015 for a day would show a limit of 7,200 blocks as "1.0 days", not
"1 day".

### D2. One module, and the target's two forms are derived

`BLOCKS_PER_DAY` is `86400 // BLOCK_SECONDS`, so the target is written
once. The measured mean keeps its provenance in the comment beside it.

### D3. Each module keeps its old name

`atlas_fleet_mining.BLOCKS_PER_DAY`, `atlas_telegram.BLOCKS_PER_DAY` and
`atlas_fleet_signals.BLOCK_SECONDS_ASSUMED` still exist and now hold the
shared objects. Tests and callers that use those names are untouched.

### D4. The site is tied by a test, not an import

The site is a Node project and cannot import a Python module. Its
`BLOCK_MS` stays in `web/src/data/block.ts`; a Python test reads the
file and compares the value with `BLOCK_SECONDS`. A generated file was
rejected: one constant does not justify a build step.

### D5. A scan keeps it at one definition

`tools/tests/test_block_time.py` parses every Python module outside the
tests and fails when a module other than `atlas_chain` sets a top-level
name like `BLOCKS_PER_DAY` or `BLOCK_SECONDS...` to a number.

## Not in scope

- Whether the mining screen's emission per day should use the measured
  rate (about 7,191 blocks a day). That changes stored figures and the
  economics model version; it is a model decision, not a cleanup.
- Chain values that happen to be 7,200 (`NetworkRateLimit`,
  `PendingChildKeyCooldown` defaults): they are data read from the
  chain, not a block time.
