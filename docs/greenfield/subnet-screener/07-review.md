# subnet-screener: outside-voice review

Date: 2026-12-08. Session 3 of the greenfield lifecycle. Read cold from
`01-brainstorm.md`, `openspec/changes/subnet-screener/`, the research
folder and the code. No memory of Sessions 1 and 2.

Status of each finding is in the last section.

## Checked and sound

- Spec arithmetic: price 0.05802, buy slippage 1.05%, unlock 206, liquid
  share 95%, liquidation ratio 0.4 all recompute.
- `retention.json` supports an `own_rule` entry. `UnlockRate` and
  `SubnetLimit` are in the chain parameter watch.
- Publish runs at `:25`, the pass at `:15`: the board is at most about
  70 minutes behind the chain, well inside the 6-hour stale limit.
- Metrics computed at compose time from raw stored inputs: a formula
  fix needs no rewrite of history. Keep.

## Critical

### C1. The conflict rule will blank small-pool rows, and nothing gates it

- The 5% reserve tolerance is three times one sample (largest deviation
  1.9% at a 7-block lag).
- `check_panel` accepts a panel up to 300 blocks (one hour) behind
  (`livedata/config.json:85`).
- Pools are small. In the saved probe the median pool holds 5,503 TAO,
  56 of 135 hold under 5,000 and the smallest holds 99. A 5% move of
  the median pool is a 275 TAO trade.
- A conflicting row carries no metric and no flag, although every price
  and slippage input is a chain value at a finalized block.
- Task 4.2 only records the conflicting count. No figure stops the
  rollout.

Fix: give the screener its own lag limit (30 blocks) in the `screener`
config block. Add a bar to tasks 4.2 and 4.3: at most 5% of rows
conflicting over the first three passes, else stop and retune before
any web work.

### C2. History has three ways to break, and history is what this change ships

- A subnet that the panel does not list yet makes `check_panel` return
  `panel-short` (`atlas_live_gate.py:313`), and the pass stores nothing
  for every subnet.
- A provider outage also stores nothing, although the chain batch
  succeeded.
- One gap over 1,800 blocks (6 hours) anywhere in the window makes the
  7-day flow absent for 7 days and the 30-day flow absent for 30 days,
  on every subnet. The alerts unit header records a 19-hour outage in
  2026-09.

Fix: when the chain batch succeeds and the panel is unusable or short,
store the chain columns with the provider columns absent (status
`chain-only`). Price, slippage, liquidation and the root regime keep
their history. For flow, bridge a gap of up to 48 hours with the mean of
the two bounding emission samples; past that the figure is absent.

### C3. The table's columns are not defined anywhere

The specs give about 32 figures per subnet and say "sorts on any
column". No artifact names which figures are table columns and which
are panel only. The apply session would decide the main layout choice
of the page alone. The brainstorm reserved `/emil:prototype` for this
case and it was not used.

Fix: name the table columns in design D7 (14 at most) before apply.
Proposed: subnet, pool TAO, price, 7d, 30d, drawdown, buy 100, sell
100, flow 7d, sell supply, chain buys, gate ratio, liquidation ratio,
locked share, flags. Everything else is panel only.

### C4. One apply session cannot hold this change

40 tasks in 8 groups: three layers of code, two operator-gated deploys,
a two-hour wait for timer runs (4.3), a fixture export from the Pi,
five UI review skills and Lighthouse. This is the context rot the
lifecycle exists to prevent.

Fix: two apply sessions with a fresh context between. 4a is groups 1 to
4 (backend and Pi rollout). 4b is groups 5 to 8 (web, review, verify,
archive). History starts earlier and the page is built against real
conflict rates.

## High

### H1. The change list has unguarded noise sources

The success signal is "real state changes, not noise". No test covers
these:

- A row that is conflicting in one of the two passes has absent flags.
  The spec does not say whether absent to set is a change.
- A re-registered netuid is compared against the previous subnet: owner
  changed plus every flag that differs.
- "Owner share rose" has no minimum step, and the share is a provider
  float.

Fix: an entry needs the flag present in both passes. A netuid whose
`registered_at_block` differs gives one entry, "re-registered", and no
other. Owner share rose needs a step of 0.005 or more. One scenario and
one test each.

### H2. The flow and chain-buy figures are estimates and are not labelled

- Emission is sampled once an hour and multiplied by the blocks to the
  next pass. The rule (left, right or mean) is not stated.
- Chain buys are one sample times 7,200. The fact-check (B2) said the
  value moves each block and asked for the daily change in protocol
  alpha instead. The design stores protocol alpha and does not use it.
- Flow includes gamma-diverted sells and buys (8 source subnets, mostly
  into SN51) and miner registration buys. "Non-protocol" is wrong there.
- The divisor is the current pool. A pool that lost 90% shows -900%.

Fix: state the mean-of-two-samples rule. Chain buys per day are the
mean of the stored samples of the last 24 hours. Divide flow by the
pool at the start of the window. The method doc names the gamma and
registration flows as included.

### H3. A hung screener pass can cost the alert scan

The pass runs before `atlas_telegram.py scan`. The `-` prefix forgives a
non-zero exit. By systemd's rules it does not forgive a timeout, and
`TimeoutStartSec` is 20 minutes. Not tested on the Pi. The design gives
no reason for "before the scan".

Fix: `ExecStart=-/usr/bin/timeout 300 /usr/bin/python3 ... poll-screener`.
The line stays before the scan, so a scan failure cannot skip the pass.

## Medium

- **M1.** "Final tolerances from the first week's record" cannot be met
  inside apply, yet task 8.3 records "the tolerances chosen". Fix: 8.3
  records the first values and a dated follow-up.
- **M2.** "Every figure with its inputs" in the detail panel is
  unbounded: the board would carry raw inputs that no allowlist kind
  lists. Fix: the panel states source, block and the inputs already on
  the board; `docs/screener-metrics.md` holds the full input list.
- **M3.** Pool TAO is the default sort and the divisor of three figures,
  but no requirement puts it on the board. Fix: add it to the price
  requirement.
- **M4.** A 1,000 TAO trade means little on a small pool: 32 of 134
  pools hold under 2,000 TAO and 10 hold under 200. Fix: a size above
  half the pool TAO is absent with a seventh reason, `pool-too-small`.
- **M5.** Every formula cites subtensor v497. Mainnet ran spec 498 on
  2026-12-08 with 9 unchecked PRs. Fix: task 3.1 re-checks each cited
  line at the live spec and the doc states the spec it was checked at.
- **M6.** `screener_snapshot` has no stated index. Compose reads about
  97,000 rows (135 subnets, 720 passes) each hour. Fix: an index on
  (`netuid`, `observed_at`) in D3.

## Low, accept as they are

- Day-one price trend mixes provider price history with chain price.
  The panel should name the source.
- Six labels in a 390px bottom bar. The design already lists the risk.
- `atlas_live.py` has 305 lines of headroom for `run_screener_pass`.
- The change list is a two-point diff: a flag set and cleared inside 24
  hours is not shown. The event ledger change covers it.
- Motion work (6.6, 7.4) is the first thing to cut if 4b runs long.

## Resolution

The owner accepted every finding with its proposed fix on 2026-12-08.
All were folded into the change with `/opsx:update`; `openspec validate
subnet-screener --strict` passes.

| Finding | Resolution | Where |
|---|---|---|
| C1 | Fail-closed rule kept. Own lag limit of 30 blocks; rollout bar of 5% conflicting rows over the first three passes | design D1, D2; tasks 2.2, 4.3 |
| C2 | Both parts: `chain-only` rows when the panel is unusable or short; flow bridges gaps up to 48 hours | spec `subnet-screener` (two requirements replace one, flow); design D2, D3, D4; tasks 2.1 to 2.4, 3.2, 3.3 |
| C3 | The 15 proposed columns. The owner may reorder or swap them in the web session | spec `subnt-dev-site`; design D7; tasks 6.4, 6.7 |
| C4 | Two apply sessions: 4a is groups 1 to 4, 4b is groups 5 to 8 | tasks header and 4.5; design migration plan |
| H1 | Three guards, one scenario and one test each. A netuid with no older row also gives the one entry "registered" | spec change list; design D5; tasks 3.2, 3.3 |
| H2 | Mean of two samples, 24-hour mean for chain buys, start-of-window divisor, estimate label | specs (flow, sell supply, page); design D4, D7; tasks 3.1 to 3.3, 6.4 |
| H3 | `/usr/bin/timeout 300` on the unit line, before the scan | design D1; task 2.5 |
| M1 to M6 | Folded as written | tasks 8.3, 3.1; specs; design D3, D6, D7 |

Low findings are accepted as they are.

One point for the apply sessions: H3 rests on systemd's documented
behaviour and was not tested on the Pi. Task 2.5 keeps the unit sandbox
test as its check.
