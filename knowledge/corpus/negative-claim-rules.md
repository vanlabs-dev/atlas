# Negative Claim Rules

This file governs all claims that characterize a subnet negatively.
These rules are enforced in Step 4 of the pipeline before any article
can be published.

---

## What Counts as a Negative Claim

Any of the following requires the full verification process below:

- Development is inactive, stalled, paused, or absent
- No commits since [date]
- Team is absent, unresponsive, or has departed
- Project appears abandoned or dormant
- No public activity
- GitHub shows no recent work
- Codebase has not been updated
- Development gap of [N] months
- No releases, no changelog, no PRs

---

## Verification Process (Required Before Writing)

### Step A: Check GitHub directly

GitHub API (Source 2 in data-sources.md) must be called before any
inactivity claim. The Supabase snapshot alone is never sufficient.

If `pushed_at` from the GitHub API is within 45 days of today:
- Development is NOT inactive. Do not write inactivity claims.
- Use the live GitHub data in the article.

If `pushed_at` is more than 45 days ago, proceed to Step B.

### Step B: Check Desearch for counter-evidence

Scan the Desearch completion text and tweets for any of the following
signals from the past 30 days:

- Product releases, changelog entries, or version announcements
- Partnership or customer announcements
- Team posts about development, features, or roadmap progress
- Community posts referencing new functionality
- Any evidence the team is actively working

If ANY counter-evidence is found in Desearch:
- Do NOT write inactivity claims
- Instead use: "Public GitHub activity has slowed since [date], though
  the team [has announced / is actively engaged with / recently
  shipped] [specific evidence from Desearch]."
- Save as draft and flag in Telegram so vaN can review

If Desearch also shows no signals of active development:
- Proceed to Step C

### Step C: Write with hedged language and correct attribution

If both GitHub and Desearch confirm low activity, write with:
1. The exact data point and its date: "The public GitHub repository
   shows the last commit on [date from GitHub API]"
2. The source type: "via live GitHub API check" or "via cached snapshot
   from [snapshot_date] — direct API call unavailable"
3. Appropriate hedging: "This may reflect a transition to private
   development, an internal build phase, or reduced public activity"

Never write: "development has been inactive" as a bare assertion.
Always write: "public GitHub commits have slowed since [specific date],
though this may not reflect the full picture of internal development."

---

## Single-Repo Limitation

The github_snapshots cron and the GitHub identity field track ONE repo
per subnet. Before asserting inactivity:

1. Check if `identity.github` from TaoSwap matches what is in
   Supabase subnet_data. If they differ, use the TaoSwap URL.
2. Consider that development may have moved to a private repo or a
   different organization. Desearch is the cross-reference for this.
3. If the GitHub URL returns 404, this means the repo was deleted,
   made private, or moved — NOT that the team is inactive.
   Flag as draft and send a conflict Telegram.

---

## Market Size Claims

Claims like "the market is projected to reach $X billion by [year]"
sourced from Desearch web summaries require either:
- A clearly cited source URL
- Or mandatory hedged language: "reportedly", "according to analysts",
  "industry estimates suggest"

Never present web-sourced market projections as bare facts.

---

## Auto-Publish Restriction

Any article containing a negative claim — even one written with correct
hedging — must save as draft. The `NEGATIVE_CLAIM_PRESENT` flag must
be set to true in the publish logic.

See `references/publish-logic.md` for how this interacts with the
publish decision.

---

## Stale-Identity Stub Exemption

A stale-identity stub (Step 2 **Parked** classification) states only the
verifiable on-chain identity status. Because it makes NO characterization of
the team, development, or activity, it is NOT a negative claim and the
`NEGATIVE_CLAIM_PRESENT` gate does not apply. It publishes normally.

The exemption holds ONLY while the stub stays factual. It must not use
abandonment or inactivity language ("abandoned", "dormant", "inactive",
"for sale", "team has left") or infer WHY the identity is unset. State the
on-chain identity field and nothing more. The moment the article
characterizes the project rather than reporting the chain fact, the normal
negative-claim gate applies again.

---

## Demand share is not TAO earned

Positive demand share does NOT imply the subnet earns TAO.

The emission-gate bar can collapse a below-bar subnet's TAO toward zero.
Independently, the pool-side emission switch (`SubnetEmissionEnabled`) can
zero the TAO-side injection of a subnet that still has substantial demand
and still distributes alpha. Do not write that a subnet "earns nothing
because it is below the bar" unless the switch is on and the share is
below the bar. A zero TAO reading with nonzero demand is first a switch
question, then a bar question.

New subnets register with the switch on. Only root turns it off on an
existing subnet; the owner cannot. A subnet with the switch off (netuids
35, 95 and 104 at finalized block 9,752,380) is therefore a root decision, not
evidence that the team neglected or abandoned the subnet. Do not write it
as a negative claim about the team.

---

## One validator is not a validator outage

A subnet can run Null epoch consensus instead of Yuma. Under Null exactly
one hotkey, the largest by stake, holds a validator permit, and only it can
set weights. The subnet keeps no bonds.

Do not write that a subnet's validators are "inactive", "not setting
weights" or "centralized on one key" from a single permit or a single
weight-setter until a chain read shows the subnet runs Yuma
(`SubnetEpochConsensus`). On a Null subnet that pattern is the protocol
working as designed. It is not a negative claim about the team.

---

## A subnet's emission split is a chain read, not an inference

Each subnet's owner sets its own owner / validator / miner split within
chain bounds (`SubnetEmissionWeights`). Do not write that an owner "takes
more than other owners", "starves miners" or "short-changes validators"
unless a chain read of that subnet's vector supports the figure.
Comparing a subnet with the 18/41/41 default is not evidence, because
the default is only the starting point.

Alpha validators on a subnet can receive nothing in a block when root's
baseline share has grown past the validator slot. Root is paid off the
top of the slot, capped at the whole slot. That is the protocol
preserving root's share, not a team withholding dividends. Do not write
it as a negative claim about the team.

---

## Stake left on an old hotkey is not a stranded delegator

A single-subnet hotkey swap moves a delegator's stake only when it can
follow without adding a staking-list entry the delegator refuses or cannot
take. A delegator with the growth opt-out on, or at the 128-entry
third-party cap, keeps its stake on the old hotkey, and the chain emits
`HotkeySwapStakeRetained`. The delegator can still exit or move it.

Do not write that a validator "abandoned", "stranded" or "left behind" its
delegators because stake remains on its old hotkey after a swap. That is
the protocol respecting the delegator's list, not a failure by the team.

---

## A coldkey merge or a delegated weight setter is not a fault

A coldkey swap can merge into a coldkey that is already in use, so an
owner's or validator's positions can move onto a key that already held
stake. Do not describe that as funds being "mixed", "hijacked" or
"consolidated suspiciously" without other evidence. A coldkey swap now
runs at once when the coldkey signs `swap_coldkey`, with no announcement
or waiting period, so a team's coldkey changing without prior notice on
chain is not by itself evidence of a compromise. A coldkey that root
reset while keeping it locked can only send encrypted transactions and
remove its own proxy announcements until root fully resets it. That is a
recovery lock, not a sign the team lost control.

A post-quantum binding (`PqKeys`) leaves the account's address unchanged.
An account that now signs with a post-quantum key, or a classical-key
freeze set by root, is a security measure, not a change of control. Do
not state that classical keys are frozen without a chain read.

A validator can let an operator submit weights through a `Weights` or
`Validate` proxy granted by its hotkey, or by naming one weight delegate
per subnet mechanism (`set_mech_weight_delegate`). Weights set by a proxy
or a delegate are checked and stored as the validator's. They are not
evidence that the validator is inactive, shared its hotkey or has handed
over its stake.

A coldkey can release a hotkey it owns (`disassociate_hotkey`) once nothing
refers to it: no stake, registration, child or parent link, take, root or
basket state, lock, gamma deposit or service. A team's hotkey that no
longer appears under its coldkey is not evidence of a takeover, a lost key
or abandonment; the release is a deliberate, chain-checked cleanup of an
unused key.

A coldkey swap moves the source's own locks even onto a destination that
rejects locked alpha: that opt-out governs stake transfers, not swaps. Do
not describe such a swap as bypassing or overriding the destination's
settings.

---

## A dissolving subnet's rows are not stuck funds

A deregistered subnet stays in the chain's reporting APIs until its
background cleanup finishes. Its metagraph and stake rows can still show
stake while settlement pays holders out hotkey by hotkey, and no stake is
reported as available to unstake meanwhile.

Do not write that a team "left stakers stuck", "froze withdrawals" or
"has not paid out" because a deregistered subnet still lists stake, and
do not describe it as still operating. Pending cleanup is the protocol
settling the subnet, not a decision by the team.

---

## A paused dividend deposit or a burning subnet is not misconduct

Root dividend deposits wait while a batch's price impact against the
fund's fast moving prices is over budget (out-of-band holdings may move
fund NAV at most 0.1%; incoming credits at most 2%). Meanwhile basket trades, claims and root
stake changes on that validator can fail with `BasketDepositPending`, and
the earned alpha is kept for the stakers who earned it. Do not write that
a validator is "withholding", "freezing" or "skimming" root dividends
because of that error.

A subnet owner may route any share of its alpha emission to the burn and
recycle slots of its emission vector, including the whole miner slot, and
may withhold miner emission by weighting the owner key (`miner_burn`).
Neither changes the subnet's emission share. Do not describe that as the
team "destroying holders' value", "dumping" or "stiffing miners" without
evidence beyond the setting itself; it is a supported choice on the
current chain. Atlas does not read the vectors, so state a subnet's burn,
recycle or miner share only from a chain read.

A validator's basket trade can fail with `BasketSellAllowanceExceeded`:
selling a subnet's alpha out of a root fund is capped by an allowance that
grows only with that subnet's pool-side emission while the fund holds it.
That is a chain limit on rebalancing, not a validator refusing to manage
its fund, and staker claims are never held back by it.

A subnet owner may also pay gamma shares of the subnet's emission (up to
16, at most 10% each) into other whitelisted subnets' gamma. Each epoch
the subnet sells that alpha within a 2% price bound and the gamma is
credited to the owner's deposit on the target. Do not describe that sale
as the team "dumping" its alpha or "diverting" holders' emission without
evidence beyond the setting. Atlas does not read the shares, so state
them only from a chain read.

---

## A commitment burn or a gamma spend is not a team taking funds

A subnet owner may switch on a floating burn for commitments on one
mechanism and channel. The publishing coldkey pays it, the TAO enters the
subnet's pool and the alpha it buys is removed from supply; none of it is
paid to the owner. Do not write that a team "charges miners a fee to
itself" or "pockets" commitment payments. Burn is off unless configured
and Atlas does not read the settings, so say a subnet charges only from a
chain read.

A gamma deposit is spent only by its own hotkey, at a service listed on
the subnet, and the spent gamma is burned. A service holds no spending
authority over its customers' deposits and is paid nothing on chain. Do
not write that a service or subnet team "drained", "pulled" or "seized"
customers' gamma. A deposit whose daily spend cap is 0 is paused by its
own coldkey, not frozen by the team. A subnet owner's emission-funded
deposit opens with no cap, so its owner hotkey can spend that gamma at
once; that is the protocol's design, not a team bypassing a control.

Gamma also moves between coldkeys. Its owning coldkey can send it to
another coldkey with `transfer_gamma`, into that coldkey's gamma balance
or into a deposit at a hotkey no other coldkey owns, and a coldkey swap
moves balances with deposits. A deposit another coldkey opened for you
has no daily spend cap. Do not write that a team "moved customers'
gamma", "airdropped" it or "planted" deposits on a coldkey from a
transfer alone: only the owning coldkey can send its gamma, and another
coldkey can open a deposit for a receiver only while the receiver holds
fewer than 32 deposits across all subnets, its own included. A gamma balance cannot be spent until its own coldkey
deposits it.

---

## Chain-wide pool and lending mechanics are not team actions

Since spec 600 root can set a pool liquidity tax (`PoolLiquidityTaxBps`,
off by code default and not in the knob read) that takes the same
fraction of every non-root pool's TAO and alpha each block and pays it to
no one. If it is on, every pool shrinks at an unchanged price. Do not
write that a team "drained" or "pulled liquidity from" its pool because
the reserves fell, and do not say the tax is on without a chain read.

A lending short that cannot close at its end block is force-settled by
the chain as a default, and a short's root-stake collateral can be drawn
for interest. Those are protocol settlements. Do not describe them as a
team, a validator or the subnet owner seizing a holder's stake.

If root turns on the spec 600 credited-flow gate, a subnet with net TAO
outflow can rank low and lose emission share. That is a market signal
under a root setting, not evidence that the team abandoned the subnet;
the gate is off unless a chain read shows root enabled it.

---

## A validator recommitting after a hotkey swap is not inactivity

A hotkey swap discards the old hotkey's pending hash weight commits on
the subnets it covers, because a hash commit binds the key that signed
it. The validator must commit again with the new hotkey and reveal in the
new commit's reveal window, so its weights can lag by a reveal period
after a swap. Do not write that a validator "stopped setting weights" or
"went inactive" from that gap alone.
