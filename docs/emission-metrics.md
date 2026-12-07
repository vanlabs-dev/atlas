# Emission & miner-economics metrics

How to read TaoSwap emission data correctly, and which fields lie.

Every constant and formula below was **verified against live data**, not taken
from protocol documentation. Verification method is recorded next to each claim
so it can be re-run. Where a claim was tested on only some subnets, the sample
is stated.

**Evidence base:** TaoSwap snapshot `2026-08-11T04:30:02Z`, `as_of_block`
8818814, 129 subnets, plus 30 full `/metagraph/{netuid}/` pulls. The working
files were under `triage/`, removed from the tree on 2026-12-07 (git history
keeps them).

### Scope — read this first

This is a **provider-field reference for TaoSwap consumers**: what the fields
mean, what they are denominated in, and which of them mislead. It is not the
mining screen and does not define its metrics.

The screen is specified in
[`docs/design/2026-08-07-mining-triage-design.md`](design/2026-08-07-mining-triage-design.md)
and `openspec/specs/mining-triage/spec.md`, and it is the authority on ranking,
entrant income, concentration, and cut rules. It reads **chain storage
directly** (`SubnetworkN`, `Incentive`, `MinerBurned`, `CollateralLockShare`
via `livedata/atlas_live.py`), so several traps below — the empty
`block_at_registration`, the dual-stream `daily_rewards_alpha` — do not apply
to it. They apply to anything consuming the TaoSwap metagraph endpoint.

Where the two documents overlap, the design doc wins. It verified the emission
split against `atlas-kb` with a citation and `MinerBurned` against chain
storage on 127 of 128 subnets; this document verified the same constants
independently from the API side, and they agree.

---

## 1. Endpoints

| Endpoint | Gives |
|---|---|
| `GET /v2/subnets/` | one row per subnet: price, emission, burn, pool depth, identity, dereg |
| `GET /metagraph/{netuid}/` | `{subnet, count, neurons[]}` — per-UID incentive, dividends, rewards, type |

Base `https://api.taoswap.org`, **auth: none**. Self-imposed politeness cap
20/min, 1.0 s spacing (`livedata/config.json`, ATLAS-LIVE-007). Both endpoints
are already wired as live-data operations — see `livedata/README.md`.

---

## 2. The emission model

Verified constants:

| Quantity | Value | How verified |
|---|---|---|
| Blocks per day | 7200 | `owner_emission_share × 7200` reproduces `owner_emission_per_day` exactly |
| Alpha emitted per subnet | 1 α/block = **7200 α/day** today, **not a constant**: each subnet follows the halving curve on its own alpha issuance (`run_coinbase.rs:226-238`) | Chain `SubnetAlphaOutEmission` = 1.0 α on the 125 emitting subnets at block 9142874 (2026-09-25); largest issuance 6.62M against a 10.5M first step, so none has halved yet. Corrected 2026-09-25 (change `mining-board-accuracy`); the earlier "1.0 on all 129 subnets" read was the TaoSwap panel |
| Network TAO emission | **0.5 TAO/block** | `sum(emission_value)` = 0.49999994; `sum(emission_percent)` = 100.000 |
| Owner share | **18%** = 1296 α/day | `owner_emission_share` = 0.179995 on every subnet |
| **Miner pool** | **41%** = **2952 α/day** | a pure miner's `daily_rewards_alpha ÷ incentive` = **2952.07** |
| Validator pool | **41%** = 2952 α/day | netuid 13 dividend rows sum to 2952.02 |

The owner's 1296 α/day is paid **outside the neuron list** — summing
`daily_rewards_alpha` over all neurons yields 5904 (= 82%), not 7200.

### Volatile inputs — never hardcode these

The table above is structural: those values change only if the protocol
changes. Everything below moves continuously and **must be pulled live at
use time**. A figure quoted without its `as_of_block` is not a number, it
is a rumour.

| Input | Where to get it live |
|---|---|
| TAO/USD | CoinGecko spot via `live_price` (`livedata/atlas_live_server.py`, Q30 — spends no TaoStats quota). Fallback: `emission_usd ÷ emission_tao` from any metagraph neuron, which self-refreshes with the payload. |
| Subnet alpha price | `price` in `/v2/subnets/`, or `subnet.price` in the metagraph payload |
| `registration_cost` | `/v2/subnets/` — a **dynamic recycle price** that rises with demand |
| `emission_percent`, pool depths, `active_miners` | `/v2/subnets/`, per call |

**Prefer alpha over fiat.** Alpha/day is price-free and stays correct as
markets move; TAO and USD are conversions applied at the moment of
reporting, not properties of the subnet:

```
alpha/day  = 2952 × incentive(uid)          # structural, no price input
TAO/day    = alpha/day × subnet.price       # live price required
USD/day    = TAO/day × TAO_USD              # live rate required
```

Payback is best expressed without fiat at all, since registration cost is
already denominated in TAO:

```
payback_days = registration_cost / (alpha_per_day × subnet.price)
```

### Payment streams

- `incentive` → **miner** stream, pool distributed ∝ incentive
- `dividends` → **validator** stream, pool distributed ∝ dividends

A single UID may hold both. Do not treat them as one number.

Verified: predicted vs actual `daily_rewards_usd` agrees within **0.7%**
(netuids 55, 54); pool-level prediction within **0.1–2.6%** (netuids 11, 83).
Conversion formulas are in §2.1 — derive in alpha, convert last.

---

## 2.1 The bar is read, not computed (2026-09-11; shares from chain 2026-11-04)

Atlas does not compute `EmissionGateBar` (theta). It reads it from chain
storage on a pinned key that re-derives as
`twox128("SubtensorModule") ++ twox128(item)`. What Atlas computes is the
demand share it compares against theta. Since 2026-11-04 (change:
live-data-correctness) it reads every input from chain storage at the
gate's own block, as subtensor v486 does: `SubnetMovingPrice x (1 -
MinerBurned)`, normalized over the chain's `get_subnets_to_emit_to` set
(non-root, a recorded `FirstEmissionBlockNumber`, `SubtokenEnabled`,
registration allowed). At block 9430559, the block before the pin at
9430560, the 32nd share computed this way was 0.00832901, equal to the
theta pinned at 9430560. The runtime pins theta every 360 blocks from the
shares in the pin block before its moving prices advance, so between
pins the count drifts by one either way.

The history below describes the panel-based shares Atlas used before.

Measured at block 9041640: the 32nd-largest share was `0.0086453632`
against a chain theta of `0.0086161991`, **+0.34%**, with exactly 32
subnets at or above the bar. Dropping the miner-burn factor gives -15.54%
and 27 above, so the coupling is load-bearing and correct.

The chain's own `get_subnets_to_emit_to` is narrower than that panel set.
It also requires a recorded `FirstEmissionBlockNumber`, `SubtokenEnabled`
true, and network registration allowed. Atlas normalises over every
non-root priced panel subnet, which at the measurement included SN59,
SN76 and SN86, none of which the chain emits to. Their shares sit inside
the +0.34% residual. The difference is accepted, not unknown: the rank
cross-check is the standing measure of whether it has grown material. A
divergence beyond tolerance is a possible universe divergence, not only
a panel fault.

Including subnets whose pool-side emission switch is off is correct: the
chain selects the bar over the share distribution first and applies that
switch afterwards.

---

## 3. `emission_miner_burn`

**Unit: percent, 0–100.** Not a fraction. Verified: 75 of 129 values exceed 1.0;
min 0.0, max 100.0. A subnet at 100.0 pairs with `emission_percent` 0.0.

**Mechanism: a designated burn UID absorbs that share of the miner incentive
stream.** Confirmed on all 16 burning subnets in the sample — the burn UID's
`incentive` matches the reported burn to 3–4 decimals every time.

The burn UID is usually `type: "owner"` but **not always**, and it may *also*
earn dividends. Locate it by incentive share, then confirm by residual:

```
sum(incentive where type == "miner") ≈ 1 − burn/100      # burn UID excluded
```

Do **not** identify it by a loose tolerance on incentive alone — a ±0.02 window
produced false positives on netuids 55 and 54 (real miners whose incentive
happened to sit near a small burn value).

---

## 4. The miner-accessible pool — and a retracted claim

```
miner_accessible_alpha_day = 2952 × (1 − emission_miner_burn/100)
```

This is correct, and it matches
[`docs/design/2026-08-07-mining-triage-design.md`](design/2026-08-07-mining-triage-design.md)
Stage A. Use it.

### Retracted: "stake-gating" (was §4, 2026-08-11)

An earlier revision of this document claimed the reachable pool was far
smaller than `2952 × (1 − burn)` because validator-permit UIDs "capture" most
incentive, and defined an `accessible_incentive_share` over `type == "miner"`
rows only. **That claim was wrong and is withdrawn.**

Incentive is awarded by validator weights on miner performance. It is **not
gated by stake or by holding a validator permit.** Evidence from the same
snapshot:

- The dominant incentive holders on netuids 63, 15, and 8 are `type:
  "validator"` but carry `vtrust: 0` and `dividends: 0` — they are *mining*,
  not validating. The permit is incidental to how they earn.
- On netuid 8, uid 96 holds `stake: 0.00` and still earns 2.69% of incentive,
  and uid 210 holds 15 TAO and earns 18.7%. Zero stake is no bar.

So `type` separates *who currently wins* from *who could*. What the retracted
metric actually measured is *concentration among well-capitalised miners* —
a real observation, but one already carried by `top1_share_pct` and
`top10_share_pct`, and it does not lower the pool a new entrant competes for.

The correct entrant model is the spec's, not a share-of-pool filter: report an
**entrant figure under a stated parity assumption** (pool shared among
`earner_count + 1`), alongside what a current earner receives, plus the
displacement rank. See
`openspec/specs/mining-triage/spec.md`.

The lesson worth keeping: **a provider's role label is not a payment rule.**
Verify what a field gates before filtering on it.

---

## 5. Fields that are wrong, empty, or misread

| Field | Problem |
|---|---|
| `active_miners` | Counts **earners**, not participants. Disagreed with the metagraph on every subnet checked. Registered miner slots are typically ~240 while `active_miners` reads 1–245. Never use it as a per-miner denominator. |
| `block_at_registration` | **0 for all 256 neurons on every subnet.** Registration age, churn rate, and time-to-deregistration are **not obtainable** from this API. |
| `daily_rewards_alpha` | **Sums both streams.** On a dual-role UID it includes validator income. Summing it over incentive-earners inflated 6 of 30 subnets by up to 96% (netuid 26 read 5795 α/day against a 2952 ceiling). Use `2952 × incentive` for miner-stream alpha. |
| `daily_rewards_alpha` (burn) | Does **not** net out the burn. Netuid 13 at 70.68% burn still shows ~2949 α/day across incentive rows. |
| `registration_cost` (per-neuron, metagraph) | Broadcast as a single constant on most subnets — does not reflect what incumbents paid. Subnet-level `registration_cost` is the live recycle price and is **dynamic**. |
| `total_alpha_burned` | Reads 0 while `alpha_burned_all_time` holds the real figure (netuid 107: 0 vs 384,341,056,353,167 rao, the latter matching the TaoSwap UI). |
| `mechanism_emission_split` | Empty array `[]` with `mechanism_count` 1 across the sample. Untested for multi-mechanism subnets. |
| UID capacity | **Not always 256.** Netuid 107 has 94 UIDs (85 miner slots). Netuid 18 reports **257** against a 256 cap, unexplained. Being at cap is **not** a barrier to entry — see §5.1. |

## 5.1 Registration into a full subnet — being at UID cap is not a barrier

A subnet sitting at `max_allowed_uids` does **not** block registration. The
chain evicts a UID and hands the slot to the newcomer, immediately. There is no
queue and no waiting.

Source: `pallets/subtensor/src/subnets/registration.rs` in the tracked mainnet
clone (`13d5a5e9b`, release-444).

```rust
if current_subnetwork_n < Self::get_max_allowed_uids(netuid) {
    // No replacement required, the uid appends the subnetwork.
} else {
    match Self::get_neuron_to_prune(netuid) {
        Some(uid_to_replace) => { Self::replace_neuron(...) }
        None => Err(Error::<T>::NoNeuronIdAvailable.into()),
    }
}
```

### Who gets pruned (`get_neuron_to_prune`, registration.rs:285)

1. Owner-immortal hotkeys are skipped entirely.
2. Non-immune UIDs are preferred, but only while `free_count >
   MinNonImmuneUids` — a safety floor. If the floor is reached it falls back to
   pruning an **immune** UID.
3. Among candidates the comparator is:

```rust
let better = if emission != *be { emission < *be }        // 1. lowest emission
             else if reg_block != *bb { reg_block < *bb } // 2. then oldest
             else { uid < *bu };                          // 3. then lowest uid
```

**Lowest emission first, oldest only as tie-break** — but on these subnets 200+
miners sit at exactly zero emission, so they all tie and the *oldest zero-earner*
is what actually gets evicted. Both halves of the common "oldest / lowest"
description are right, in that order.

Immunity is pure age (`utils/misc.rs:569`):

```rust
current_block.saturating_sub(registered_at) < u64::from(immunity_period)
```

### What this means for reading the tables

A high `miner_slots` count with a low `earn_rate_pct` is **not** a wall of
competitors. It is largely the eviction queue. Produce any emission at all and
you leave the zero-tie pool; the next registrant prunes someone else.

The parameters that actually govern entry — all in
`triage/hyperparams.json` (now in git history only), none of them in the
TaoSwap payload:

| Parameter | Meaning |
|---|---|
| `immunity_period` | grace window in blocks before you are prunable. **Observed range 100 → 65,535 blocks (0.01 → 9.1 days) across 30 subnets** — a 655× spread. |
| `registration_allowed` | can be false; true on all 30 sampled |
| `min_burn_tao` / `burn_increase_mult` / `burn_half_life` | registration cost is **dynamic**: floor at `min_burn_tao`, ×`burn_increase_mult` per registration (1.26 typical, 1.70 on netuid 83, 3.0 on netuid 74), decaying with a 360-block half-life, capped at `max_burn_tao` |
| `target_regs_per_interval` / `max_regs_per_block` | throttles churn; 1 and 1 on nearly all |

So a `registration_cost` from `/v2/subnets/` is a **momentary** value that a
burst of registrations spikes and time decays. Never treat it as fixed.

Immunity is the figure to weigh against setup time: netuid 76 gives 100 blocks
(~20 minutes) before you are prunable, netuid 8 gives 1200 (~4 hours), while
netuids 50 and 18 give 65,535 (9.1 days). Long immunity also explains high
`earn_rate_pct` — on netuid 50, 235 of 248 slots earn because dead slots cannot
be recycled quickly.

---

## 6. Recommended metric set

For miner viability, these held up under adversarial re-checking:

| Metric | Definition |
|---|---|
| `miner_slots` | count of `type == "miner"` |
| `earning` | miner slots with `daily_rewards_usd > 0` |
| `earn_rate_pct` | `earning ÷ miner_slots` — but see §4; the entrant figure belongs to the screen, not here |
| `median_alpha_day` / `p25` | `2952 × incentive`, or measured from `daily_rewards_alpha` on single-stream UIDs |
| `top10_share_pct` | concentration; >90% means the median is meaningless |
| `immunity_period_blocks` | §5.1 — grace window before prunable; weigh against setup time |
| `payback_days` | `registration_cost ÷ (median_alpha_day × subnet.price)`, with `registration_cost` refetched, not cached |

`earn_rate_pct` needs reading alongside `immunity_period`: a low rate on a
short-immunity subnet means slots churn, not that the work is impossible.

Report in **alpha** and convert to fiat only at the moment of display, with
the rate's timestamp attached. Fiat columns stored in a CSV are stale the
moment they are written.

**Never report a per-miner mean.** Distributions are extreme: netuid 54 has a
top-decile share of 96.7% and netuid 8 of 80.5%, with medians three orders of
magnitude below their top earners. Report median with p25 and top10 share.

**Cross-check any subnet-level claim against the metagraph.** Every error found
during this exercise came from trusting a `/v2/subnets/` aggregate without
opening the neuron list.

---

## 7. Worked example — netuid 107 (Minos)

Confirmed against the TaoSwap mobile UI 2026-08-11:

| UI | Field | Value |
|---|---|---|
| Miners 20 | `active_miners` | 20 — **earners**, matching metagraph |
| Miner Burn 0.0% | `emission_miner_burn` | 0.0 |
| Reg. Cost 0.9900 τ | `registration_cost` | 0.99 |
| Root Proportion 36.13% | `root_proportion` | 0.36142 |
| Top 10 share 33% | `top10_share` | 0.3289 |
| Alpha Burned 384.34K | `alpha_burned_all_time` | matches (not `total_alpha_burned`) |

Metagraph: 94 UIDs — 85 miner / 8 validator / 1 owner. So 20 of 85 miner slots
earn (23.5%); 65 registered miners earn nothing. The UI shows neither the slot
count nor the zero-earners.

Burn is 0, so the miner-accessible pool is the full **2952 α/day**. But
`top10_share` is 92%: the top UID holds incentive 0.899 = **2654 α/day**,
against a median of **9.05 α/day**. One UID takes 90% of the subnet's entire
miner emission — which is a displacement problem, not a pool-size one (§4).

Payback at the median, price-free in structure:
`0.99 TAO ÷ (9.05 α/day × price)` ≈ **1.8 days** at the snapshot price —
recompute with a live price before quoting it.

Netuid 107 is the one subnet in the 30-subnet sample **not at UID capacity**
(94 of 256). That is a curiosity, not an advantage — per §5.1 the other 29 are
equally registerable; the cap simply means a low-emission UID gets evicted to
make room. Its `immunity_period` is 14,400 blocks (2 days).

Emission read 9.02% in the UI vs 9.050% in the 04:30Z snapshot — normal drift,
and the only field that moved.
