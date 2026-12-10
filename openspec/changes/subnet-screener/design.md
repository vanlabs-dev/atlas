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
- Pools are small: the median pool held 5,503 TAO, and 32 of 134 held
  under 2,000 TAO (probe of 2026-12-08).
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
`atlas-alerts.service`, after `poll-gate` and before the scan. The
command runs under `/usr/bin/timeout 300`: the `-` prefix forgives a
failed exit, but a hung command would hold the alert scan until the
unit's 20-minute limit. Before the scan, so a failed scan cannot skip
the pass. Network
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
block holds the tolerances, the screener's own panel lag limit
(`panel_max_lag_blocks`, 30), the gap limit and the retention days.

### D2. The chain is read at the finalized head; the panel is checked with a tolerance

An exact check is not possible: the provider does not read all subnets
at its stated block. Reading the chain at the panel's block gave no
better match than the finalized head. The pass calls `check_panel`
with the `screener` block, so the lag limit is 30 blocks, not the gate's
300. It then compares five items per subnet.

The chain batch decides whether a pass is stored; the panel does not.

| Panel | Rows stored |
|---|---|
| Current and complete | Full rows, cross-checked |
| Call failed, or lagging | Every row `chain-only`: chain columns, provider columns absent |
| Current but short | The unlisted subnets `chain-only`, the rest full |

Each case but the first records a health event. A `chain-only` row is
not cross-checked.

| Item | Chain | Provider field | Tolerance (first value) |
|---|---|---|---|
| Pool TAO | `SubnetTAO` | `root_in_pool` | 5% |
| Pool alpha | `SubnetAlphaIn` | `alpha_in_pool` | 5% |
| Moving price | `SubnetMovingPrice` | `moving_price` | 1% |
| Protocol alpha | `SubnetProtocolAlpha` | `alpha_chain_owned` (rao) | 1% |
| Alpha emission | `SubnetAlphaOutEmission` | `alpha_out_emission` | 0.1% |

The deviation of an item is `abs(chain - provider)` over the larger of
the two values, so it lies between 0 and 1. Each tolerance is about
three times the largest deviation measured. The pass summary records the largest deviation per item, so the values can
be tuned from that record. The chain value is stored (the Atlas rule:
chain first, provider as the check).

Rollout bar: 5% of the median pool is a 275 TAO trade, so the first
values may blank small pools. When more than 5% of the rows of the
first three passes are conflicting, the rollout stops and the
tolerances are tuned before any web work.

### D3. One wide table of raw inputs

`screener_snapshot` in `livedata.db`, one row per subnet per pass.
Amounts are stored in the unit of their source; the column name states
it.

| Group | Columns |
|---|---|
| Pass | `observed_at`, `block_number`, `panel_block` (absent when the panel was not used), `netuid`, `name`, `status` (`ok`, `conflicting`, `chain-only`), `conflict` |
| Chain | `tao_reserve_rao`, `alpha_reserve_rao`, `alpha_out_rao`, `protocol_alpha_rao`, `alpha_burned_rao`, `moving_price`, `quote_weight`, `alpha_out_emission_rao`, `miner_burned`, `emission_enabled`, `registration_allowed`, `subtoken_enabled`, `first_emission_set`, `mechanism`, `transfers_enabled`, `consensus`, `registered_at_block`, `owner`, `refund_block` |
| Provider | `tao_in_emission`, `excess_tao_emission`, `weight_owner`, `weight_validator`, `weight_miner`, `gamma_share_total`, `root_proportion`, `locked_alpha`, `locked_perpetual_alpha`, `lock_block`, `king_is_owner`, `prune_rank`, `is_immune` |

`owner` is stored to detect a change of owner. It is not in the
allowlist, and the scrub refuses any address.

`refund_block` is `TaoInRefundDeploymentBlock`, a plain value read at
the pass block and stored on every row, so the liquidation figure needs
no second store. It is absent when that read fails. `name` is the chain
identity name, else the panel name.

The table's DDL and `ensure_screener_schema` live in
`livedata/atlas_live_screener.py`, not in the base schema: the base
module cannot import a higher layer. The pass and the retention test
call it.

The panel postprocessor carries four more fields for the pass:
`emission_weights`, `gamma_emission_shares`,
`conviction.total_locked_perpetual` and `alpha_chain_owned`.

One index, on (`netuid`, `observed_at`): the composer reads about
97,000 rows (30 days of passes) each hour.

Three reads are new in `CHAIN_READS`: `AlphaAssets.AlphaBurned`
(Twox64Concat netuid), `SubtensorModule.SubnetMechanism` (Identity
netuid, `u16`) and `SubtensorModule.TaoInRefundDeploymentBlock` (plain
`u64`). Every sparse item whose unset value the pass substitutes gets
an entry in `EXPECTED_DEFAULTS`, read from live metadata, so the hourly
probe checks it. That includes `SubnetAlphaOutEmission`, which is unset
on a subnet that has not started.

Retention is an own rule in `retention.json`: the pass deletes rows
older than `retention_days` (90) unless their pass is the first of its
UTC day.

### D4. Metrics are pure functions in `sitedata/screener.py`

`compose.py` reads the rows; `screener.py` turns them into the board.
No function there opens a store or a socket, so every formula has a
unit test with hand-checked figures. The full list, with inputs and the
subtensor source lines, goes in `docs/screener-metrics.md`. Lines are
stated at tag v498 (the live spec); the cited files are identical at
v497. `BLOCKS_PER_DAY` comes from `common/atlas_chain.py`. The
core formulas:

- Price: `(w1 / w2) x (y / x)`, with `y` pool TAO, `x` pool alpha, `w2`
  the stored quote weight, `w1 = 1 - w2` (`balancer.rs`, `calculate_price`).
- Buy of `t` TAO, fee `f = 33/65535`: alpha out
  `x x (1 - (y / (y + t(1-f)))^(w2/w1))`; slippage is the paid price over
  the spot price, minus 1. Sell: the alpha worth `t` TAO at spot, with
  the mirrored formula. Absent (`pool-too-small`) when `t > y / 2`.
- Net flow over a window: `y_now - y_then - sum(mean(e_a, e_b) x blocks
  between a and b)`, over `y_then`, with `e = tao_in + excess` and the
  sum over consecutive passes that hold `e`. A window end without a
  sample uses the nearest one. Absent when two such passes are more
  than `max_gap_blocks` (14,400, 48 hours) apart. It is an estimate:
  the chain's emission moves each block. It includes gamma-diverted
  sells and buys and miner registration buys; the method doc says so.
- Liquid share of emission: `owner + miner x (1 - burned) + (validator -
  root) + gamma`, with `root = min(validator, V0 x root_proportion)` and
  `V0 = (1 - 11796/65535) / 2`, the default validator share (0.41).
  Live check: `root_proportion` equals `0.18 x root TAO / (0.18 x root
  TAO + alpha issuance)` on six subnets, and the three weights plus the
  gamma shares sum to 1 less the burn and recycle slots.
- Chain buys: the mean of `excess` over the passes of the last 24
  hours, times 7200, in TAO a day. An estimate, for the same reason.
- Circulating alpha: `alpha_out - protocol_alpha - alpha_burned`.
- Liquidation per alpha: `y / (alpha_out - alpha_burned)`, with the pool
  alpha added to the divisor when the subnet was registered after
  `TaoInRefundDeploymentBlock` (`remove_stake.rs:731-743`).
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
`panel_snapshot.alpha_price_tao`. The panel is used only while no
screener pass is old enough, so the fallback stops being used on its
own.

Absent reasons at the edges: a zero divisor gives `input-missing`; a
subnet with no row in the reference pass gives `history-gap`; a
reference row with another registration block gives `subnet-new`.

### D5. Flags are state predicates; the change list is a diff

Nine state flags are booleans on the row, each a predicate on the
latest row: owner share above 0.18; `gamma_share_total > 0`;
`miner_burned > 0.5`; emission off; registration off; transfers off;
consensus is Null; registered less than 648,000 blocks ago; `king_is_owner`
is false. The change list is the difference of those predicates between
the latest pass and the 24-hour reference pass, plus five entries that
are not states: owner share rose (by 0.005 or more), `owner` differs,
registered, renamed, and each confirmed row of `gate_events` in the
window.

Three guards keep noise out. A flag entry needs the flag present in
both passes. A conflicting row has no flag, so it gives none. A
`chain-only` row has its chain flags (miner burn, emission,
registration, transfers, consensus, new) and no provider flag, so it
can give entries for the chain flags only. A netuid
with no older row, or whose `registered_at_block` differs, gives the
one entry "registered" and no other: its older row is another subnet.
An owner share step under 0.005 is provider float noise.

"Renamed" (added 2026-12-08, built in session 4b) is the cheapest
visible sign that a team changed direction: the stored `name` differs
between the two passes at the same registration block. The rule is a
pure function in `sitedata/screener.py`, standard library only. Each
name is folded to lower-case words of letters and digits. No entry
when:

- a name is absent in either pass;
- the names are equal once spacing and punctuation are dropped
  ("ComputeHorde", "Compute Horde");
- both names are placeholders: a closed list ("unknown", "for sale",
  "tbd", "none", "test", "reserved" and the like), a name of generic
  words only, or "SN 12" and "Subnet 12" ("unknown" to "for sale");
- the names share a word that is not generic; the generic words are a
  closed list ("subnet", "sn", "ai", "network", "protocol", "labs",
  version tags) ("Compute Horde" to "Horde", "Omega" to "Omega Labs");
- one squashed name of three or more characters contains the other
  ("Chutes" to "Chutes.ai", "Gradients" to "Gradient");
- `difflib.SequenceMatcher` gives the squashed names a ratio of 0.6 or
  more, a spelling fix ("Templar" to "Tempalr").

The last two tests compare the names with the generic words dropped
(built 2026-12-08): "Alpha AI" against "Beta AI" compares "alpha" with
"beta", so a shared suffix does not hide a rename.

A change between a placeholder and a real name gives an entry in both
directions: a parked subnet got a project, or a project went up for
sale. The entry carries the earlier name. Like "owner changed", it is a
24-hour diff: it shows for about a day. The words in both lists are
tuned from the names seen on the chain; a wrong call costs one missed
or one extra line in the change list.

`owner` is a chain value, so "owner changed" is reported even when a
row is conflicting. The same holds for the name. A subnet with no lock (`king_is_owner` absent and
`locked_alpha` 0) is not contested.

"Ownership contested" uses `king_is_owner`, not the provider's
`is_contested`: that field was true on 24 subnets where the owner holds
the top conviction, so it means only that a second holder exists.

### D6. The board is three allowlist kinds of scalar fields

`screenerNetwork`, `screenerRow`, `screenerChange`, built with `pick`
like every other board. Each absent figure group carries one reason
field from a closed set: `conflicting`, `input-missing`,
`history-short`, `history-gap`, `subnet-new`, `gate-inactive`,
`pool-too-small`. Pool TAO is a row field. Source
field names avoid the banned prefixes (`alpha_price`, `flow_7d_pct`,
`gate_ratio`). Percentile ranks are computed on the site, from the
column, so the board holds each figure once.

`screenerChange` gains one text field, `previousName`, set on a
`renamed` entry only.

`changes` is null, not an empty list, when no comparison pass exists;
`changesReason` says why. `perpetualPct` is perpetual locked alpha over
circulating alpha. The strip carries `subnetLimitBlock`. A conflicting
row publishes the reason `conflicting` and not the conflict detail.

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
- The table has 15 columns (owner, 2026-12-08): subnet, pool TAO,
  price, 7d, 30d, drawdown, buy 100, sell 100, flow 7d, sell supply,
  chain buys, gate ratio, liquidation ratio, locked share, flags. Every
  other figure is in the detail panel only. The owner may reorder or
  swap columns in the web session; the spec is then revised with
  `/opsx:update`.
- The panel states each figure's source, block or date, percentile and
  the inputs the board already carries. The full input list is in
  `docs/screener-metrics.md`, not on the board. Flow and chain buys are
  labelled as estimates.
- The detail panel is a row under its row (`aria-expanded`, one open at
  a time, `#sn-<netuid>`). Against a side drawer: no focus trap, no new
  dependency, the same markup on a phone.
- Two state machines, as pure functions with tests and DOM attributes:
  the sort (`data-sort`, `aria-sort`) and the open row (`data-open`).
- The stale threshold becomes a parameter of the data-age rule: 6 hours
  here, 48 elsewhere.
- Motion (built 2026-12-08): the change list arrival (the first four
  entries in turn, all inside 300ms) and a 160ms fade on a panel opened
  with a pointer. A panel opened with the keyboard or by a link is
  there at once; the close and the sort do not animate. Reduced motion
  keeps the finished state. No new dependency; a need for one goes to
  the owner first (`/emil:pick-ui-library`).
- Below 640px the table is a list: the name, the 7-day change and the
  flag count. The other 12 figures are in the row's panel. The header
  row is not on screen there, so a native select with a direction
  button orders the list.
- The top nav has the label "Main" and the bottom bar "Pages". Six
  labels do not fit six equal tabs below 390px: each tab takes its
  label's width and a share of the room left, 44px or more, and the
  type steps down to 11.5px at 320px. From `md` to `lg` the header row
  takes a tighter gap and the block readout drops its progress line;
  the readout keeps room for its number.
- A subnet with no name, or an empty or blank one, reads "unnamed". A
  board with no row shows a sentence in place of the table.
- Each column has a fixed number of decimals, so its figures line up.
- `web/scripts/mock-store.mjs` stands in for the hosted store with a
  test board (worst case, empty, or one row). The live board seldom
  holds a conflicting row or every absent reason, so the browser checks
  for those states and for change entries run against that board only.

### D8. Shortlists and the table's hierarchy (owner, 2026-12-10)

The owner's finding on the live page: ink on black with no hierarchy,
and no answer to "which subnets deserve more research". Two sets of
renders with real data settled it:

- `docs/greenfield/subnet-screener/renders/apply-visual-options.html`:
  four looks. The owner chose D, the site's own devices (the inverted
  band, heavy figures, the red tab line), over in-cell graphics, a tone
  map and a treemap. The rule "no chart" stays.
- `docs/greenfield/subnet-screener/renders/apply-shortlist-options.html`:
  three ways to point at subnets. The owner chose A, shortlists, and
  asked that an entry opens the "what stands out" list of option B.

Decisions:

- A shortlist is one stated test over figures the board already
  carries, ordered by one figure. Four lists in v1:
  ahead of the market (7 days against the median subnet at least 10
  points, pool of 1,000 TAO or more); down hard, turning up (at least
  50% below the 90-day high and up over 7 days, same pool floor); over
  the gate bar, cheap to trade (gate ratio of 1 or more and sell
  slippage for 100 TAO under 1%); held tight (locked share of 30% or
  more, same pool floor). The titles and bounds are the owner's to
  change; they are constants in `web/src/lib/shortlists.ts`.
- Against a sorted count of standouts (option B as drawn): it reads as
  a score, and on the real board its top rows were mostly bad news.
  "What stands out" is kept for one subnet at a time, with no count.
- Against reader-set tests (option C): the largest build, and its
  default set returns the largest subnets. It fits the later Supporter
  section as a saved screen.
- A figure stands out when the subnet is among the 10 highest or
  lowest of the subnets that have it, and 30 or more subnets have it.
  A tie counts whole: when more than 10 subnets share a figure (a zero
  locked share), none stands out. Each set flag stands out. The list
  holds good and bad facts together and marks neither.
- The lists are computed in the web layer from the board's rows. The
  Pi and `sitedata` do not change, so no deploy on the Pi.
- The no-verdict rule holds: no list combines figures into one number,
  and no title uses a word of advice. The first draft's title "Beating
  the market" became "Ahead of the market" for that reason, and
  "Earning emission" became "Over the gate bar", which is what the gate
  ratio states.
- The table keeps its 15 columns and gains a hierarchy: the netuid as
  a heavy figure, the set flags in words under the name, four named
  column groups with a tone behind every second one, and the column in
  order in ink with the accent tab line. The order changes colour
  only, so a re-sort still moves nothing.
- One more state machine: the open shortlist entry (`data-open` on the
  section). An entry opens and closes at once; the page's motion stays
  at two items.
- One warning (owner, 2026-12-10, after the first look at the live
  lists): a subnet whose owner takes 33% of its emission, the chain's
  limit, is flagged as bad. On the board of 2026-12-09T19:20Z that was 11 of 136
  subnets, two of them in the first four of "Held tight". It is the
  one exception to "no fact is marked good or bad", and it is the
  owner's call: the rule against a score and a buy or sell label
  stands. The bound is `ownerSharePct >= 33` in the web layer, read
  from the board, so no new flag on the Pi and no deploy there. The
  existing flag "owner share above 18%" stays as it is.
- Revised the same day by the owner: a warned subnet is removed from
  every shortlist, and the band says how many are left out. The warning
  also shows on every page as a red dot after the subnet's name, with
  one line under the page title that says what the dot means. The dot
  pulses (a fading ring on transform and opacity; still under reduced
  motion). Each page reads the warned set from the screener board.
- Wording (owner, 2026-12-10): a flag on a figure states the figure
  ("miner burn 72%"; "Miner burn fell to 31%, from above 50%"), and two
  change entries that state one fact are one entry. The reading comes
  from the subnet's row in the same pass, so the Pi's change entries
  are unchanged.
- Six changes from a review (owner, 2026-12-10, render
  `docs/greenfield/subnet-screener/renders/apply-review-proposal.html`).
  The owner found the page "a boring black and white table". The
  review measured why: no control but the sort, no mark on any figure,
  15 columns of 11px figures with names cut, and a title that pushed
  every block under the first screen. The owner approved all six:
  1. A small header and a strip of six figures in one surface.
  2. Shortlist entries as filled rows, the fill as wide as the figure
     against the list's first; each list can filter the table.
  3. The change list as one entry per subnet, the warned first.
  4. Tools over the table: a search, five tests with counts, the view.
  5. Three views of six columns (Market, Trading, Risk) in place of 15
     columns. Owner share and miner burn become columns, in Risk.
  6. A mark under each figure, on a scale fixed per column.
  This replaces three earlier rules of D7 and D8: "15 columns at
  1,600px", the four column groups with a tone, and "percentiles are
  words, not bars". The rule against a score holds: a filter is one
  stated fact of a row, a mark is one figure drawn, and nothing joins
  figures. All of it is the web layer on the board's existing fields:
  no new field, no Pi deploy. The view, the filters, the search and
  the marks are pure functions in `web/src/lib/screener.ts`. A scale
  is fixed per column so a length means the same in every pass; only
  the pool's full length reads the board (the largest pool). The tools
  stick from 1,280px, where they fit on one line; the phone keeps its
  list and gains the search and the tests.

## Risks / Trade-offs

- [The provider changes or drops a field] → The field is stored absent,
  its figures show as unavailable, and a health event names the field.
- [A tolerance is too tight and blanks good rows] → Each pass records
  the largest deviation. The rollout bar of D2 stops the work when over
  5% of rows conflict; the first week's record sets the final values.
- [The provider is down for days] → Rows are `chain-only`: price,
  slippage, liquidation and the root regime keep their history; flow is
  absent once the gap passes 48 hours.
- [Lock, weight and prune figures are unchecked provider data] → The
  detail panel names the source of each figure. A chain read of locks
  is a later change.
- [The first 7 and 30 days show few flow figures] → Stated on the page
  as history too short. Price trend works from day one through the
  panel history.
- [Sell supply leaves out the validator take on root dividends, which
  is liquid] → Root's share is its own figure, and the method doc states
  the gap (at most the take rate times root's share).
- [Six links in a 390px bottom bar] → Solved in the build: tabs sized
  by their label. The browser check proves every label whole and apart
  from its neighbour at 390px, 360px and 320px.
- [A runtime upgrade moves a storage item] → The hourly probe already
  checks every declared read against live metadata.

## Migration Plan

1. Apply `002_screener_board.sql` in Supabase (operator's yes first),
   before any screener pass is stored. `publish` sends every changed
   board in one request, so a `screener` row refused by the old name
   check would fail the whole hourly upload.
2. Merge the `livedata` and `sitedata` work. The Pi takes it by `git
   pull`. The operator installs the changed `atlas-alerts.service`.
3. Run `poll-screener` once by hand on the Pi. Check the row count, the
   conflicting count and the deviations. Record them in
   `docs/decisions.md`. Apply the rollout bar of D2 over the first three
   passes. The next publish uploads the board.
4. Export the fixture from the Pi, finish the page, deploy through
   Vercel (operator's yes first).

Steps 1 to 3 are apply session 4a (task groups 1 to 4). Step 4 is apply
session 4b (groups 5 to 8), in a fresh context.

Rollback: set `screener.enabled` to false and the pass stops. The
board in the hosted store then ages and the page shows the stale label.
The page is removed by reverting the web commit. The table and its rows
stay.

## Open Questions

- The final tolerances and the gap limit, from the first week's record.
  This closes after the change: task 8.3 records the first values and a
  dated follow-up.
- Whether the validator take on root dividends is worth a chain read
  for the sell supply figure.
