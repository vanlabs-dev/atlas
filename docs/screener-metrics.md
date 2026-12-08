# Screener metrics

What each figure, flag and change entry of the subnt.dev screener board
means, and where it comes from (change: `subnet-screener`).

- Code: `sitedata/screener.py` (pure functions). Tests with hand-checked
  figures: `sitedata/tests/test_screener.py`.
- Inputs: the hourly pass `livedata/atlas_live.py poll-screener` stores
  one row per subnet in `screener_snapshot` (`livedata/README.md`). The
  board is built from stored rows only.
- "Chain" means a storage value read at the pass's finalized block.
  "Provider" means the TaoSwap subnet panel of the same pass.

## Source version

Subtensor source lines are from tag `v498` (spec 498, the live runtime on
2026-12-08). The formula files cited below (`balancer.rs`, `swap_step.rs`,
`pallets/swap/src/pallet/mod.rs`, `run_coinbase.rs`, `subnet_emissions.rs`,
`emission_weights.rs`, `stake_utils.rs`, `remove_stake.rs`, `lock.rs`)
are byte-identical at `v497` and `v498`:

```
git diff --stat v497 v498 -- pallets/swap/src/pallet pallets/subtensor/src/coinbase \
  pallets/subtensor/src/subnets/emission_weights.rs \
  pallets/subtensor/src/staking/{stake_utils,remove_stake,lock}.rs
```

Check the cited lines again after each runtime upgrade that touches these
files. Paths below drop the prefixes `pallets/subtensor/src/` (`st/`) and
`pallets/swap/src/pallet/` (`sw/`).

## Rules for every figure

- Percentages are 0 to 100. Amounts are TAO or alpha, never rao.
- A figure that cannot be given is absent and its group carries one
  reason:

| Reason | Meaning |
|---|---|
| `conflicting` | The chain and the provider disagreed on this row past the tolerance. The row has no metric and no flag |
| `input-missing` | An input is absent (failed decode, `chain-only` row, no stored value) or a divisor is zero |
| `history-short` | No stored pass is old enough |
| `history-gap` | A pass is old enough, but the newest one is over 6 hours past the window, or two flow samples are over 14,400 blocks apart |
| `subnet-new` | The netuid was registered inside the window, so older rows belong to another subnet |
| `gate-inactive` | The gate has no bar |
| `pool-too-small` | The trade size is over half the pool TAO |

- Reference pass: for a window of `d` days, the newest stored pass at
  least `d` days older than the latest pass. It is unusable when it is
  more than 6 hours older than that. The change list uses 24 hours with
  the same rule (so 30 hours at most).
- A row of the reference pass is used only when its `registered_at_block`
  equals the latest row's.

## Price trend

| Figure | Formula | Inputs | Source |
|---|---|---|---|
| `poolTao` | `SubnetTAO / 1e9` | TAO | Chain |
| `alphaPrice` | `(w1 / w2) x (y / x)`; `y` pool TAO, `x` pool alpha, `w2` the pool's quote weight, `w1 = 1 - w2` | `SubnetTAO`, `SubnetAlphaIn`, `Swap.SwapBalancer` | Chain. `sw/balancer.rs:11,220-228` |
| `change7dPct`, `change30dPct` | `(price now / price then - 1) x 100` | Price of the reference pass. `change7dSource` is `chain` (a screener pass) or `provider` (`panel_snapshot.alpha_price_tao`, used only while no screener pass is old enough) | Chain, else provider |
| `vsMedian7dPct` | `change7dPct` minus the median `change7dPct` of all subnets that have one | | Derived |
| `drawdownPct` | `(price now / highest daily price - 1) x 100` | One price per UTC day of the last 90 days: the first screener pass of the day, else the first panel pass. The current price counts, so the figure is never above 0 | Chain, else provider |

A subnet with mechanism 0 has no pool price on the chain (the chain counts
it as 1). None exists on mainnet on 2026-12-08; the formula above would
still be applied to its reserves.

## Slippage

For a size `t` of 10, 100 and 1,000 TAO. Fee `f = 33 / 65535`
(`Swap.FeeRate` default, `sw/mod.rs:89-97`; applied in
`sw/swap_step.rs:112-121`). Chain inputs only.

| Figure | Formula |
|---|---|
| `buy{t}Pct` | Alpha out is `x x (1 - (y / (y + t(1 - f)))^(w2/w1))`. The figure is `t / alpha out` over the spot price, minus 1 (`sw/balancer.rs:16,211`) |
| `sell{t}Pct` | Alpha sold is `t / price`. TAO received is `y x (1 - (x / (x + sold x (1 - f)))^(w1/w2))`. The figure is `1 - received / t` (`sw/balancer.rs:15,204`) |

Both are absent with `pool-too-small` when `t > y / 2`. The two figures
are computed apart and differ slightly.

## Net flow (an estimate)

`flow7dPct`, `flow30dPct`: the change in pool TAO that the chain did not
add, over the pool TAO at the start of the window.

```
(y_now - y_then - chain TAO) / y_then x 100
chain TAO = sum over consecutive samples a, b of mean(e_a, e_b) x (block_b - block_a)
e = tao_in_emission + excess_tao_emission   (TAO per block, provider)
```

- `tao_in` is the TAO the chain injects as liquidity; `excess` is the TAO
  it spends on chain buys (`st/coinbase/run_coinbase.rs:245-286`).
- Samples come from `ok` rows only. A window end without a sample uses
  the nearest one.
- Absent with `history-gap` when two samples, or a sample and a window
  end, are more than `screener.max_gap_blocks` apart (14,400 blocks, 48
  hours; `livedata/config.json`).
- It is an estimate: the chain's emission moves each block and the pass
  samples it hourly.
- It includes more than investor trades: sells and buys that convert
  gamma-diverted emission, and the buys that miner registration fees
  cause, all move pool TAO and are not subtracted.

## Sell supply against chain buys

| Figure | Formula | Source |
|---|---|---|
| `rootSharePct` | `min(validator, V0 x root_proportion)`, `V0 = (1 - 11796/65535) / 2 = 0.41` | Provider weights and `root_proportion`. `st/subnets/emission_weights.rs:112-123,244,376-392`, `st/coinbase/run_coinbase.rs:369-375` |
| `liquidSharePct` | `owner + miner x (1 - miner_burned) + (validator - root) + gamma` | Provider weights and gamma shares; `MinerBurned` from the chain (`st/lib.rs:2819-2829`) |
| `sellSupplyTao` | `alpha_out_emission x 7200 x liquid share x price`, TAO a day | Chain emission and price |
| `sellSupplyPct` | `sellSupplyTao / poolTao x 100` | |
| `chainBuysTao` | Mean of `excess_tao_emission` over the `ok` passes of the last 24 hours, x 7200, TAO a day | Provider. An estimate, for the same reason as the flow |
| `chainBuysPct` | `chainBuysTao / poolTao x 100` | |

This is supply that can be sold, not realised sells.

Known gap: root's share is counted as not liquid. That is right for the
part the chain holds or recycles (`st/coinbase/run_coinbase.rs:398-405`),
but each root validator's take on root dividends is paid as liquid alpha
to the validator's own coldkey (`st/coinbase/run_coinbase.rs:944-961`).
Sell supply leaves that out. The gap is at most the take rate times
`rootSharePct`. The take rate per validator is not read by the pass.

## Gate ratio

`gateRatio = share / bar`: the subnet's demand share from the panel pass
stored with the latest gate pass, over that pass's bar (`gate_state.theta`).
The strip gives the bar, its mode and its block (`barBlock`). Absent with
`gate-inactive` when the gate has no bar.

## Deregistration risk

| Figure | Formula | Source |
|---|---|---|
| `pruneRank`, `immune` | As the provider reports them. An immune subnet has no rank | Provider |
| `liquidationRatio` | `(y / claims) / price`. `claims = SubnetAlphaOut - AlphaBurned`, plus `SubnetAlphaIn` when `NetworkRegisteredAt > TaoInRefundDeploymentBlock` | Chain. `st/staking/remove_stake.rs:731-743` |
| `subnetCount`, `subnetLimit` | Rows of the latest pass; `SubnetLimit` from the chain parameter watch, with its block | Chain |

Below 1, a holder receives less TAO per alpha on dissolution than the
spot price.

## Lock profile

Circulating alpha is `SubnetAlphaOut - SubnetProtocolAlpha - AlphaBurned`
(chain). Lock totals are provider figures at their own block (`lockBlock`).

| Figure | Formula |
|---|---|
| `lockedPct` | `total_locked / circulating x 100` |
| `perpetualPct` | `total_locked_perpetual / circulating x 100` |
| `unlock30dPct` | `(total_locked - total_locked_perpetual) x (1 - exp(-216000 / UnlockRate)) / circulating x 100` |

`UnlockRate` is the latest value of the chain parameter watch (934,866
blocks on 2026-12-08). Decay: `st/staking/lock.rs:295-312,315-324`.

## Network strip

| Figure | Formula | Source |
|---|---|---|
| `rootMargin` | Sum of `SubnetMovingPrice` over the emit-to set, minus 1. The set: first emission block set, subtoken enabled, registration allowed. Mechanism 0 counts as 1. At or below 0 the chain recycles all root alpha | Chain only, so a `conflicting` row still counts. `st/coinbase/run_coinbase.rs:58,581-590`, `st/coinbase/subnet_emissions.rs:21-32`, `st/staking/stake_utils.rs:40-51` |
| `breadthPct` | Subnets with `change30dPct > 0` over subnets that have a `change30dPct`, x 100 | Derived |
| `median7dPct` | Median `change7dPct` | Derived |
| `taoUsd`, `taoUsdDate` | Latest stored daily close and its date | `network_vitals` |
| `bar`, `barMode`, `barBlock`, `barActive` | Latest stored gate pass | `gate_state` |
| `conflictingCount`, `chainOnlyCount` | Rows of the latest pass with that status | |

## Flags

Each flag is a predicate on the latest stored row. A flag whose input is
absent is absent, not false. A `conflicting` row has no flag.

| Flag | True when | Source |
|---|---|---|
| `flagOwnerShare` | Owner emission weight is above 0.18 (the default is `11796/65535 = 0.17999`, `runtime/src/lib.rs:1057`) | Provider |
| `flagGamma` | The sum of gamma emission shares is above 0 | Provider |
| `flagMinerBurn` | `MinerBurned` is above 0.5 (exactly 0.5 is false) | Chain |
| `flagEmissionOff` | `SubnetEmissionEnabled` is false | Chain |
| `flagRegistrationOff` | `NetworkRegistrationAllowed` is false | Chain |
| `flagTransfersOff` | `TransferToggle` is false | Chain |
| `flagNullConsensus` | `SubnetEpochConsensus` is Null | Chain |
| `flagNew` | Registered less than 648,000 blocks (90 days) before the pass block | Chain |
| `flagContested` | The top conviction holder is not the owner (`king_is_owner` is false). False when no lock exists | Provider |

`flagContested` does not use the provider's `is_contested`. On 2026-12-08
that field was true on 24 subnets where the owner holds the top
conviction: it means only that a second holder exists.

## Change list

The difference between the latest pass and the 24-hour reference pass.
`changesSince` is the reference pass's time. With no usable reference
pass the list is absent (`changes` is null and `changesReason` says why);
an empty list means nothing changed.

| Kind | Entry |
|---|---|
| One per flag (`owner-share-high`, `gamma-diverted`, `miner-burn-high`, `emission-off`, `registration-off`, `transfers-off`, `null-consensus`, `new-subnet`, `contested`) | `state` is `set` or `cleared` |
| `owner-share-rose` | The owner share rose by 0.005 or more. `fromValue`, `toValue` in percent |
| `owner-changed` | `SubnetOwner` differs. The entry holds no address |
| `registered` | The netuid has no row in the older pass, or its registration block differs |
| `renamed` | The stored name differs in a significant way (rule below). `previousName` is the earlier name |
| `gate-rose-above`, `gate-fell-below` | A confirmed gate crossing after the reference pass, with its time |

Guards:

- A flag entry needs the flag present in both passes.
- A netuid that gives `registered` gives no other entry.
- An owner share step under 0.005 is provider float noise.

### Renamed

A rename is the cheapest visible sign that a team changed direction. The
rule is `renamed` in `sitedata/screener.py`. Each name is folded to
lower-case words of letters and digits. No entry when:

- a name is absent in either pass;
- the names are equal once spacing and punctuation are dropped
  ("ComputeHorde", "Compute Horde");
- both names are placeholders ("unknown" to "for sale"). A placeholder is
  a name on a closed list (`PLACEHOLDER_NAMES`) or a name of generic
  words only ("SN 12", "Subnet 12");
- the names share a word that is not generic ("Compute Horde" to
  "Horde"). The generic words are a closed list (`GENERIC_WORDS`:
  "subnet", "ai", "network", "labs" and the like) plus numbers and
  version tags;
- with the generic words dropped, one name of three or more characters
  contains the other ("Gradients" to "Gradient");
- with the generic words dropped, `difflib.SequenceMatcher` gives a
  ratio of 0.6 or more: a spelling fix ("Templar" to "Tempalr").

A change between a placeholder and a real name gives an entry in both
directions: a parked subnet got a project, or a project went up for
sale. Like `owner-changed`, the entry is a 24-hour diff, so it shows for
about a day, and it is reported on a conflicting row. Both word lists
were set from the 135 names on the chain on 2026-12-08. A wrong call
costs one missed or one extra entry.

## What the board never holds

No wallet address, no holder identity and no figure that joins several
metrics into one score. The stored `owner` column is used only to detect
`owner-changed`; it is not in `sitedata/allowlist.json`, and the scrub
refuses any address.
