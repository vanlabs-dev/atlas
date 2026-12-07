# Design

## Context

See `proposal.md` for the motive. Facts that shape the approach, all
read from the code or measured live on 2026-12-08 (blocks 9,672,765 and
9,672,772):

- `atlas-alerts.service` runs `atlas_live.py poll-gate` hourly at `:15`.
  That pass already reads chain maps at one finalized block with
  `read_subnet_maps`, calls `subnets_taoswap`, checks the panel
  (`check_panel`) and writes `panel_snapshot`.
- `CHAIN_READS` already declares `SubnetTAO`, `SubnetAlphaIn`,
  `SubnetAlphaOut`, `SubnetProtocolAlpha`, `SubnetMovingPrice`,
  `SwapBalancer`, `SubnetAlphaOutEmission`, `MinerBurned`,
  `SubnetEmissionEnabled`, `NetworkRegistrationAllowed`,
  `SubtokenEnabled`, `FirstEmissionBlockNumber`, `NetworkRegisteredAt`,
  `TransferToggle`, `SubnetEpochConsensus` and `SubnetOwner`.
- The TaoSwap panel trailed the finalized head by 7 blocks. Its values
  are close to the chain but not exact: pool reserves differ by a median
  of 1e-6 and at most 1.9%; moving price by at most 0.06%; protocol
  alpha by at most 0.02%; alpha emission per block is exact.
- All pool weights are 0.5 to within 4e-7.
- `panel_snapshot` holds about 88 days of hourly provider prices.
- `atlas_live.py` has 2,695 lines; the limit is 3,000.
- The allowlist bans source names that start with `net_`, `price_tao`,
  `gate_state`, `gross_` and others, and the scrub bans `priceTao`,
  `gateState` and `confidence` in board text.
- `livedata.db` is already in the backup, the retention test and the
  unit sandbox.

## Goals / Non-Goals

**Goals:**

- Raw inputs are stored; metrics are computed when the board is
  composed. A formula fix then needs no rewrite of history.
- One new code path per layer: one pass, one metrics module, one page.
- No new timer, store, unit, dependency or decoder type.

**Non-Goals:**

- A chain check of lock totals, emission weights, gamma shares or prune
  rank. They are provider figures in v1 and are labelled so.
- Gated (Supporter) data. The store may hold columns that are not
  published; the public `boards` table holds public data only. A later
  change adds its own table and access rule.
- Filters, search, price charts, a column picker.

## Decisions

### D1. The pass is a new command in `livedata`, run by the alerts unit

`atlas_live.py poll-screener`, as one more `ExecStart=-` line in
`atlas-alerts.service`, after `poll-gate` and before the scan. Network
calls stay in `atlas_live.py` (`run_screener_pass`); row building, the
cross-check, the table and the prune go in a new split module,
`livedata/atlas_live_screener.py`, which imports no higher layer.

- Against a new component with its own store and timer: that needs a
  unit, a sandbox entry, a backup entry, a retention file, a README and
  a test harness, for no gain in v1.
- Against writing rows inside `run_gate_pass`: the gate pass returns
  early when the gate is off or the share read fails, and a screener
  fault must not stop gate events.
- Cost: a second panel call each hour (limit 20 a minute), and the alert
  scan starts some seconds later.

Kill-switch: `screener.enabled` in `livedata/config.json`. The same
block holds the tolerances, the gap limit and the retention days.

### D2. The chain is read at the finalized head; the panel is checked with a tolerance

An exact check is not possible: the provider does not read all subnets
at its stated block. Reading the chain at the panel's block gave no
better match than the finalized head. The pass reuses `check_panel`
(lag and row count) and then compares five items per subnet.

| Item | Chain | Provider field | Tolerance (first value) |
|---|---|---|---|
| Pool TAO | `SubnetTAO` | `root_in_pool` | 5% |
| Pool alpha | `SubnetAlphaIn` | `alpha_in_pool` | 5% |
| Moving price | `SubnetMovingPrice` | `moving_price` | 1% |
| Protocol alpha | `SubnetProtocolAlpha` | `alpha_chain_owned` (rao) | 1% |
| Alpha emission | `SubnetAlphaOutEmission` | `alpha_out_emission` | 0.1% |

Each tolerance is about three times the largest deviation measured. The
pass summary records the largest deviation per item, so the values can
be tuned from that record. The chain value is stored (the Atlas rule:
chain first, provider as the check).

### D3. One wide table of raw inputs

`screener_snapshot` in `livedata.db`, one row per subnet per pass.
Amounts are stored in the unit of their source; the column name states
it.

| Group | Columns |
|---|---|
| Pass | `observed_at`, `block_number`, `panel_block`, `netuid`, `name`, `status` (`ok`, `conflicting`), `conflict` |
| Chain | `tao_reserve_rao`, `alpha_reserve_rao`, `alpha_out_rao`, `protocol_alpha_rao`, `alpha_burned_rao`, `moving_price`, `quote_weight`, `alpha_out_emission_rao`, `miner_burned`, `emission_enabled`, `registration_allowed`, `subtoken_enabled`, `first_emission_set`, `mechanism`, `transfers_enabled`, `consensus`, `registered_at_block`, `owner` |
| Provider | `tao_in_emission`, `excess_tao_emission`, `weight_owner`, `weight_validator`, `weight_miner`, `gamma_share_total`, `root_proportion`, `locked_alpha`, `locked_perpetual_alpha`, `lock_block`, `king_is_owner`, `prune_rank`, `is_immune` |

`owner` is stored to detect a change of owner. It is not in the
allowlist, and the scrub refuses any address.

Three reads are new in `CHAIN_READS`: `AlphaAssets.AlphaBurned`
(Twox64Concat netuid), `SubtensorModule.SubnetMechanism` (Identity
netuid, `u16`) and `SubtensorModule.TaoInRefundDeploymentBlock` (plain
`u64`). Every sparse item whose unset value the pass substitutes gets
an entry in `EXPECTED_DEFAULTS`, read from live metadata, so the hourly
probe checks it.

Retention is an own rule in `retention.json`: the pass deletes rows
older than `retention_days` (90) unless their pass is the first of its
UTC day.

### D4. Metrics are pure functions in `sitedata/screener.py`

`compose.py` reads the rows; `screener.py` turns them into the board.
No function there opens a store or a socket, so every formula has a
unit test with hand-checked figures. The full list, with inputs and the
subtensor v497 source lines, goes in `docs/screener-metrics.md`. The
core formulas:

- Price: `(w1 / w2) x (y / x)`, with `y` pool TAO, `x` pool alpha, `w2`
  the stored quote weight, `w1 = 1 - w2` (`balancer.rs`, `calculate_price`).
- Buy of `t` TAO, fee `f = 33/65535`: alpha out
  `x x (1 - (y / (y + t(1-f)))^(w2/w1))`; slippage is the paid price over
  the spot price, minus 1. Sell: the alpha worth `t` TAO at spot, with
  the mirrored formula.
- Net flow over a window: `y_now - y_then - sum((tao_in + excess) x
  blocks between consecutive passes)`, over `y_now`. Absent when two
  passes are more than `max_gap_blocks` (1,800) apart.
- Liquid share of emission: `owner + miner x (1 - burned) + (validator -
  root) + gamma`, with `root = min(validator, 0.41 x root_proportion)`.
  Live check: `root_proportion` equals `0.18 x root TAO / (0.18 x root
  TAO + alpha issuance)` on six subnets, and the three weights plus the
  gamma shares sum to 1 less the burn and recycle slots.
- Chain buys: `excess x 7200` TAO a day.
- Circulating alpha: `alpha_out - protocol_alpha - alpha_burned`.
- Liquidation per alpha: `y / (alpha_out - alpha_burned)`, with the pool
  alpha added to the divisor when the subnet was registered after
  `TaoInRefundDeploymentBlock` (`remove_stake.rs:735-745`).
- 30-day unlock: `decaying x (1 - exp(-216000 / UnlockRate))`, with
  `UnlockRate` from the stored chain parameter watch.
- Root regime margin: the sum of `moving_price` over the emit-to set
  (first emission set, subtoken enabled, registration allowed; a subnet
  with mechanism 0 counts as 1), minus 1. This is the set
  `get_network_root_sell_flag` sums (`run_coinbase.rs:58,581-590`).

Reference passes: for a window of `d` days, the newest pass at least
`d` days older than the latest. It is unusable when it is more than 6
hours older than that (30 hours for the 24-hour change list). A past
price comes from `screener_snapshot`, else from
`panel_snapshot.alpha_price_tao`. The fallback stops being used on its
own after 90 days.

### D5. Flags are state predicates; the change list is a diff

Nine state flags are booleans on the row, each a predicate on the
latest row: owner share above 0.18; `gamma_share_total > 0`;
`miner_burned > 0.5`; emission off; registration off; transfers off;
consensus is Null; registered less than 648,000 blocks ago; `king_is_owner`
is false. The change list is the difference of those predicates between
the latest pass and the 24-hour reference pass, plus three entries that
are not states: owner share rose, `owner` differs, and each confirmed
row of `gate_events` in the window.

"Ownership contested" uses `king_is_owner`, not the provider's
`is_contested`: that field was true on 24 subnets where the owner holds
the top conviction, so it means only that a second holder exists.

### D6. The board is three allowlist kinds of scalar fields

`screenerNetwork`, `screenerRow`, `screenerChange`, built with `pick`
like every other board. Each absent figure group carries one reason
field from a closed set: `conflicting`, `input-missing`,
`history-short`, `history-gap`, `subnet-new`, `gate-inactive`. Source
field names avoid the banned prefixes (`alpha_price`, `flow_7d_pct`,
`gate_ratio`). Percentile ranks are computed on the site, from the
column, so the board holds each figure once.

The hosted table needs `sitedata/supabase/002_screener_board.sql`: the
name check gains `screener`.

### D7. The page: boards shell, edge-to-edge table, inline detail row

- Route `web/src/app/(boards)/screener/page.tsx`, data module
  `src/data/screener.ts`, fixture `fixtures/screener.json`, field tags in
  `fields.ts`. `BOARDS` stays four; a `SCREENER` link joins it in one
  navigation list that the header, the bottom bar, the page list and the
  sitemap read.
- The table runs to the page gutter, past the 1,600px content width.
  `web/DESIGN.md` gets a "Screener" section; it stays the authority on
  look.
- The detail panel is a row under its row (`aria-expanded`, one open at
  a time, `#sn-<netuid>`). Against a side drawer: no focus trap, no new
  dependency, the same markup on a phone.
- Two state machines, as pure functions with tests and DOM attributes:
  the sort (`data-sort`, `aria-sort`) and the open row (`data-open`).
- The stale threshold becomes a parameter of the data-age rule: 6 hours
  here, 48 elsewhere.
- Motion: the change list arrival and the panel open and close only.
  Reduced motion keeps the finished state. No new dependency; a need
  for one goes to the owner first (`/emil:pick-ui-library`).

## Risks / Trade-offs

- [The provider changes or drops a field] → The field is stored absent,
  its figures show as unavailable, and a health event names the field.
- [A tolerance is too tight and blanks good rows] → Each pass records
  the largest deviation; the first week's record sets the final values.
- [Lock, weight and prune figures are unchecked provider data] → The
  detail panel names the source of each figure. A chain read of locks
  is a later change.
- [The first 7 and 30 days show few flow figures] → Stated on the page
  as history too short. Price trend works from day one through the
  panel history.
- [Sell supply leaves out the validator take on root dividends, which
  is liquid] → Root's share is its own figure, and the method doc states
  the gap (at most the take rate times root's share).
- [Six links in a 390px bottom bar] → The browser check proves no label
  is clipped; if it fails, the fix is shorter labels, decided with the
  owner.
- [A runtime upgrade moves a storage item] → The hourly probe already
  checks every declared read against live metadata.

## Migration Plan

1. Merge the `livedata` and `sitedata` work. The Pi takes it by `git
   pull`. The operator installs the changed `atlas-alerts.service`.
2. Run `poll-screener` once by hand on the Pi. Check the row count, the
   conflicting count and the deviations. Record them in
   `docs/decisions.md`.
3. Apply `002_screener_board.sql` in Supabase (operator's yes first).
   The next publish uploads the board.
4. Export the fixture from the Pi, finish the page, deploy through
   Vercel (operator's yes first).

Rollback: set `screener.enabled` to false and the pass stops. The
board in the hosted store then ages and the page shows the stale label.
The page is removed by reverting the web commit. The table and its rows
stay.

## Open Questions

- The final tolerances and the gap limit, from the first week's record.
- Whether the validator take on root dividends is worth a chain read
  for the sell supply figure.
