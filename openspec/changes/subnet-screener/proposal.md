# Proposal

Approved: 2026-12-08 (owner)
Revised after review: 2026-12-08 (owner). Findings and their resolution:
`docs/greenfield/subnet-screener/07-review.md`.
Revised in apply: 2026-12-10 (owner). The live page did not show which
subnets deserve a closer look. The owner chose shortlists and the site's
own visual devices from two sets of renders (design D8).

## Why

The site shows Atlas data, but no page helps an investor choose or
review a subnet each day. The owner wants one page for a holder of days
to weeks that follows how dTAO works on mainnet now: pool depth, flows,
emission sell supply, the gate, deregistration risk and locks.

No history of pool state exists yet, and most later metrics need it. The
first change must start that history.

Brainstorm: `docs/greenfield/subnet-screener/01-brainstorm.md` (approved
2026-12-08). Research and the live field check of 2026-12-08 are in
`~/src/local/atlas-investor-dashboard/`, outside the repository.

## What Changes

- A new hourly pass on the Pi reads the TaoSwap subnet panel and the
  chain at one finalized block, checks the two against each other, and
  stores one row per subnet. A row whose chain and provider values
  disagree is stored as conflicting. When the panel is unusable, the
  pass stores the chain values alone, so history has no hole.
- History: hourly rows for 90 days, and the first pass of each UTC day
  forever.
- `sitedata` composes a fifth public board, `screener`: a network strip,
  one row per subnet with the v1 metrics and flags, and a list of what
  changed since the pass 24 hours earlier.
- v1 metrics: price trend, slippage for 10, 100 and 1,000 TAO both ways,
  non-protocol net TAO flow, structural sell supply against chain buys,
  gate ratio, deregistration rank with liquidation value against spot,
  lock profile. Every metric is public.
- v1 flags (10): owner share above the default or raised, emission
  diverted to another subnet's gamma, miner burn above 50%, emission or
  registration off, transfers off, Null consensus, re-registered within
  90 days, top conviction holder is not the owner, owner changed, gate
  crossing. The change list also names a subnet that was renamed in a
  significant way (added 2026-12-08).
- A new page `/screener` on subnt.dev: the strip, the change list, one
  full-width sortable table, and a detail panel per row. The header, the
  phone bottom bar and the home page link to it.
- A figure with a missing, failed or conflicting input shows as
  unavailable with its reason. It never shows as a number.
- Three chain reads are added to the declared list: burned alpha, the
  subnet mechanism and the refund deployment block.
- The hosted `boards` table accepts a fifth name.

Not in this change: the scan of all stake, dump impact, owner net flow,
wallet clusters, the event ledger, the Supporter section, a composite
score, filters, search and price charts. No wallet address is published.

## Capabilities

### New Capabilities

- `subnet-screener`: the hourly snapshot pass, the chain cross-check, the
  snapshot history, and the definition of each metric, flag and change
  entry that the screener board carries.

### Modified Capabilities

- `site-data-publish`: the publisher builds a fifth board, `screener`.
- `subnt-dev-site`: the site serves the `/screener` page, links to it
  from every page, and shows an unavailable figure as unavailable.

## Impact

- `livedata/`: a new split module for the screener pass, a
  `poll-screener` command, the `screener_snapshot` table, three declared
  chain reads with their expected defaults, a `screener` config block, a
  retention entry, tests.
- `telegram/systemd/atlas-alerts.service`: one more `ExecStart` line,
  with a 300-second limit.
  The operator installs the changed unit on the Pi.
- `sitedata/`: a metrics module, the composer, the allowlist, the board
  list, a Supabase migration for the `boards` name check, tests.
- `web/`: the route, the data module, types and field tags, a fixture,
  the table and detail panel, navigation, tests, browser checks. No new
  dependency.
- Docs: `docs/screener-metrics.md` (new, one formula per figure),
  `livedata/README.md`, `sitedata/README.md`, `web/README.md`,
  `web/DESIGN.md`, `docs/decisions.md`, the generated tables in
  `README.md`.
- Providers: one more TaoSwap `/v2/subnets/` call and one more batched
  chain read per hour.
- Supabase: one migration, applied by the operator.
