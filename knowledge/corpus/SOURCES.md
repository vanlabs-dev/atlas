# Corpus snapshot provenance

The three grounding files Atlas retrieves from. Machine-readable hashes in
[hashes.json](hashes.json); ingest verifies them before creating any unit.

| field | value |
|---|---|
| Source of truth | this directory, `knowledge/corpus/` in `vanlabs-dev/atlas` (the IntoOps copy is closed and never synced from) |
| Sync date | 2026-12-19 |
| Coverage date | 2026-12-19 |
| Grounded at | Finney `spec_version` **600** |
| Files | `ground-truth.md`, `fact-patterns.md`, `negative-claim-rules.md` |

## Live facts this snapshot states

Verified 2026-12-19 against Finney RPC by the runtime upgrade job, at
spec 600:

- Spec **600** (transaction version **3**). Knobs and the emission-switch
  map read together at finalized block 9752380
  (`0x53164f0d992779097aaacc1daa9c766a1404e86b0a982325e25b24efb39061ec`).
  Chain-read probe clean at finalized block 9752379
  (`0x93e101c1c901b0c74cd9956ed2868545990cda613676574f91fa9287db297fe3`;
  no failures: every item Atlas reads keeps its name, shape and default).
  Source: the subtensor `v600` tag (`e51a5410a594`, `runtime/src/lib.rs`
  `spec_version: 600`, `transaction_version: 3`); `spec-600.diff` runs
  from the 507 release through the 508 and 509 releases to the 600
  release. Finney moved from 507 to 600.
- Knob values: none changed since the 2026-12-16 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 600); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: **140 keys for 140 subnets, netuids 35, 95 and
  104 off** (one new subnet since the 2026-12-16 read; 20 of 160 slots
  free). No mechanic in the 600 diff writes the switch. If root enables
  the flow gate, a switched-off subnet is also left out of the flow
  ranking.
- Spec 600 shipped (from the 508, 509 and 600 releases):
  - Emission pipeline (`coinbase/subnet_emissions.rs`
    `evaluate_emission_gate`): a maturity discount on EMA prices
    (`FlowPriceMaturityLambda`, default 0, skipped at 0), the Hill price
    gate (`PriceGateEnabled`, default true) and a credited-flow rank gate
    (`FlowGateEnabled`, written false by `start_flow` at the upgrade; root
    `sudo_enable_flow_gate`, AdminUtils 143, turns it on, clears
    `EmissionGateBar`, and has no inverse). The flow gate ranks subnets
    with the switch on and a positive price-stage share by signed credited
    flow over the square root of `SubnetTAO`, multiplies each share by
    1 / (1 + exp((rank - K) / T)) with K = `EmissionBarRank` and T =
    `FlowGateTemperature` (default 50), and renormalizes. At the defaults
    the shares equal the 507 shares exactly. Root setters: AdminUtils 144
    (`FlowDecayRate`, default 432,000 blocks), 145 (`FlowMaturityRate`,
    default 216,000), 148 to 151 (cover and burn-bonus settings), 153
    (temperature), 154 (lambda), 155 (price gate), 156
    (`FlowLockBonusBps`, default 0). `SubnetInfoRuntimeApi` is version 5
    (`get_flow_params`, `get_credited_flow`, `get_all_credited_flow`,
    `get_emission_gate_info`, `get_all_emission_gate_info`).
  - Credited flow is collected whatever the gate (`FlowStartBlock`,
    `FlowNet`, `FlowNetLast`, `FlowUnmatured`, `SubnetInitialFunding`):
    buys count as they mature, sells debit at once, burns, gamma and
    registration burns credit at once.
  - The setters for q (AdminUtils 100), h (101) and the legacy flow
    normalization exponent (82) no longer check a range.
  - TAO removal: every removal site (fees, balance dust, root
    registration, key-swap costs, dissolution leftovers, lending, the pool
    tax, unspent block emission) goes through `recycle_or_burn_tao` under
    `RemovalMode` (root, AdminUtils 142). `migrate_tao_removal_accounting`
    wrote `Burn` and froze `IssuanceAccountingGap`: Balances issuance falls,
    Subtensor `TotalIssuance` does not. `Recycle` also lowers
    `TotalIssuance`. Counters `TotalTaoBurned`, `TotalTaoRecycled` and the
    per-block pairs, `TaoRemovalRuntimeApi`. Minting is capped against the
    larger of the two issuance figures.
  - Pool liquidity tax: `PoolLiquidityTaxBps` (default 0, AdminUtils 140,
    at most 5,000 bps a year) takes a matched per-block fraction of every
    non-root pool's TAO and alpha (price unchanged, reserve floor 1,000,000
    rao), removing the TAO through the switch above and recycling the
    alpha; `PoolLiquidityTaxed` summarizes it at each epoch.
  - `add_stake_and_lock` (call 180): buy and lock all of it in one call;
    flow bonus `FlowLockBonusBps` (default 0).
  - Measured staker yield: `SubnetStakerYieldEma` (per-epoch EMA of
    nominator dividends after take over the tempo's peak
    `TotalAlphaStaked`), half-life `StakerYieldHalfLifeBlocks` (default
    50,400, AdminUtils 141), seeded at 2 x root proportion.
  - Lending: `open_short_with_root_stake` (Lending 20) locks root stake as
    short collateral (`ShortRootCollateral`, `RootStakeLockedTotal`),
    excluded from unstake, move, transfer and conviction lock, moved by a
    hotkey swap, and a `keep_stake` hotkey swap of it is refused. A short
    that cannot close in full at its end block is force-settled as a
    default (`ShortOverdue` kept as a never-emitted index). A minted short's
    default burns its unbought residual from `SubnetAlphaIn` down to the
    swap floor. The short rate base is min(measured staker yield, rate cap),
    scaled by utilisation. `ProxyType::Lending` (23) admits the seven
    position calls only; `NonTransfer`, `NonCritical` and `NonFungible` do
    not.
  - Alpha accounting: block emission is split across the vector's slots to
    the exact rao; `reconcile_alpha_accounting_v1` reset `SubnetAlphaOut`
    to live alpha claims plus `AlphaBurned` once at the upgrade;
    `resync_basket_sell_cap_v3` resynced basket live alpha.
  - Limit orders accept the readable "Limit order" message and the legacy
    "TAO.com order" one. The rest of the runtime change is performance
    work with the same results.
- Not live at 600: an 18%-a-year pool tax by default (`d90e5a61e`), set to
  start at zero before release (`76143dc18`); the overdue-short state
  (removed in `ca0d8413a`). The release page's 2026-12-17 replay is
  illustrative and assumes both gates on; it is not a chain state.
- Off chain in the diff: Python SDK 11.3.14 and 11.3.15, `bittensor-core`
  0.1.21, the TypeScript SDK (#2853), the ML-DSA nonce and era pin
  (#3487), docs, release pages and CI.
- Not read, so not stated as live: `FlowGateEnabled`, `PriceGateEnabled`,
  `FlowPriceMaturityLambda`, `FlowGateTemperature` and the other flow
  settings, `FlowNet`, `PoolLiquidityTaxBps`, `RemovalMode`,
  `TotalTaoBurned`, `SubnetStakerYieldEma`, every `Lending` item.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  `EmissionBarRank` also sets the flow gate's midpoint. If root enables
  the flow gate or a maturity discount, or turns the price gate off, the
  shares are no longer the gated moving-price shares that
  `livedata/atlas_live_gate.py` recomputes from `SubnetMovingPrice` and
  `EmissionGateBar`, and enabling the flow gate clears `EmissionGateBar`
  once. If root sets a pool tax, `SubnetTAO` and `SubnetAlphaIn` fall
  every block with no trade and the tax lowers `SubnetAlphaOut`; a minted
  short's default lowers `SubnetAlphaIn`. `SubnetAlphaOut` took a one-time
  step at the upgrade from the reconciliation, which also moves the
  conviction takeover's eligible alpha. The 506, 501 and 495 notes below
  still apply.

Verified 2026-12-16 against Finney RPC by the runtime upgrade job, at
spec 507. The knob values above supersede this read (none changed; the
switch map gained one subnet); its mechanics are still live at 600 except
where the 600 section above replaces them:

- Spec **507** (transaction version **3**). Knobs and the emission-switch
  map read together at finalized block 9731094
  (`0x3654fe9b1e7a403072a0d70600cc0be21b96ede3d31f0babaa2f4547e7af76d6`).
  Chain-read probe clean at finalized block 9731093
  (`0x991814be45bccc3d638165f6a00c57062fa379110b6947e5d08d6d8b29798205`;
  no failures: every item Atlas reads keeps its name, shape and default).
  Source: the subtensor spec-bump commit `ce6a4e23cc2f` (no `v507` tag;
  `runtime/src/lib.rs` `spec_version: 507`, `transaction_version: 3`);
  `spec-507.diff` runs from the 506 release to the 507 release, with no
  commit list supplied. Finney moved from 506 to 507.
- Spec 507 shipped no chain mechanic. The only runtime source change is
  `spec_version` 506 to 507 in `runtime/src/lib.rs`; no pallet, precompile,
  chain-extension or `common/` file is touched, and there is no storage
  migration. Every mechanic stated for 506 and earlier is live at 507 as
  stated below.
- The rest of the diff is off chain: CI workflows (the shared
  `bittensor-core` wheel build and its cache markers are absent, E2E
  sharding by duration hints is absent), deploy tooling (the CI deployment
  key is a pinned address again, not derived by `derive-ci-key.js`), the
  sccache warm set, test fixtures and fee snapshots, the Python SDK's
  generated `Lending.ShortCapPrincipalTotal` binding (absent from the SDK;
  the runtime item is untouched), and the 506 release page and notes.
  None is a chain fact.
- Knob values: none changed since the 2026-12-11 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 507); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: **139 keys for 139 subnets, netuids 35, 95 and
  104 off** (95 newly off since the 2026-12-16 spec 506 read; 21 of 160
  slots free). Root switched 95 off; no mechanic in the 507 diff touches
  the switch.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  none at 507. The 506, 501 and 495 notes below still apply.

Verified 2026-12-16 against Finney RPC by the runtime upgrade job, at
spec 506. The knob values above supersede this read (none changed; the
switch map gained 95 off); its mechanics are still live at 600 except
where the 600 section above replaces them (lending proxies, overdue
shorts):

- Spec **506** (transaction version **3**). Knobs and the emission-switch
  map read together at finalized block 9729445
  (`0x62139b052e44d2c1fc26fd9092ed6aec7448869b8b861dd60d73b3f9e04af30f`).
  Chain-read probe clean at finalized block 9729444
  (`0x19c8e314bdcdd442d4a55d31f33289746d6157620ffd328346f0754164295cb8`;
  no failures: every item Atlas reads keeps its name, shape and default).
  Source: the subtensor `v506` tag (`536013fa7f00`, `runtime/src/lib.rs`
  `spec_version: 506`, `transaction_version: 3`); `spec-506.diff` runs
  from the 501 release through the 502, 503 and 505 releases to the 506
  release. Finney moved from 501 to 506. The 506 release itself adds no
  calls or migrations; the chain changes below come from 502 to 505.
- Knob values: none changed since the 2026-12-11 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 506); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: **139 keys for 139 subnets, netuids 35 and 104
  off** (three new subnets since the 2026-12-11 read, 21 of 160 slots
  free). Root switched 35 and 104 off; no mechanic in the diff touches the
  switch.
- Spec 506 shipped (from the 502 to 505 releases):
  - Emission shares are the gated EMA price alone: `get_shares` no longer
    scales by (1 - `MinerBurned`) (`coinbase/subnet_emissions.rs`).
    `MinerBurned` is still written each epoch, observational only, and
    never rewrites `SubnetEmissionWeights` (the
    `sync_emission_weights_from_miner_withheld` helper is deprecated and
    has no caller; `MinerBurnedAutoBurn` / `MinerBurnedAutoRecycle` stay
    empty).
  - Emission weight rules: the 33% burn-plus-recycle ceiling and the 33%
    miner floor are gone; owner at most 33% (lease subnets at least 18%),
    validator at most 50% and above root's baseline, exact sum to one.
  - Basket sell allowance: `swap_basket` / `swap_basket_many` sells of a
    non-root subnet's alpha fail with `BasketSellAllowanceExceeded` above
    the fund's banked allowance, which accrues from the subnet's
    `SubnetTaoInEmission` plus `SubnetExcessTao` per unit of live fund
    alpha (`SubnetBasketSellRate`, `BasketLiveAlpha`,
    `SubnetBasketLiveAlpha`, `BasketSellAllowance`, `BasketSellRateLast`,
    `SubnetCumulativeTaoEmission`). Migrations `seed_basket_sell_cap_v1`
    and `_v2` seed live alpha with every allowance at zero. Staker claims
    are not clamped (they debit the allowance); dissolution and dust
    consolidation are exempt; hotkey swaps move it.
  - Child keys: activation after min(`PendingChildKeyCooldown`, tempo),
    so one tempo on mainnet; the `set_children` rate limit is 0; more than
    5 children fails with `TooManyChildren`.
  - Lending pallet (index 35): shorts (lift-funded by default, or minted),
    longs and buying longs on subnet pools, six position calls and nine
    root setters, `LendingRuntimeApi` v2; `IsShortingEnabled`, `IsLongingEnabled` and `IsBuyLongingEnabled`
    written false by its start-up step. Only `Any` proxies admit the
    position calls. Coldkey swaps move positions and refuse a destination
    with positions (`ColdkeySwapDestinationHasLendingPositions`);
    dissolution settles positions into the pot first.
  - Validator alpha with no recipient in a tempo is recycled; childkey
    dividend splits keep alpha/root provenance.
  - Proxies: every guarded proxy type admits `MevShield.submit_encrypted`
    (one `proxy` level), and `RealPaysFee` lets a never-funded delegate
    transact. `terminate_lease` is refused to classical signers while
    `EcFrozen` is set.
  - Commit-burn setters (AdminUtils 123 to 127) no longer consume the
    owner hyperparameter rate limit. Locks exclude miner collateral from
    lockable and transferable stake. Null timelocked commit payloads are
    capped at the CRv3 size divided by the mechanism count. Swap, crowdloan
    (inline or preimage-backed finalization calls with a weight budget),
    commitment, EVM precompile and transaction-validation hardening.
- Not live at 506: the automatic sync of `MinerBurned` into the emission
  weight vector (written, then kept only as a deprecated helper with no
  caller); and the miner-burn multiplier, whose removal was reverted once
  in the branch (`2f940c2bf`): the shipped v506 `get_shares` has no
  multiplier. Lending open calls are not live in effect
  until root sets a switch, which was not read.
- Off chain in the diff: Python SDK 11.3.12 and `bittensor-core` 0.1.19
  (`btcli lending`, lending intents and reads, proxied shield carriers,
  `RealPaysFee`), deploy and release tooling, docs and CI.
- Not read, so not stated as live: the three lending switches and every
  `Lending` item, `BasketSellAllowance` and the other sell-cap items,
  `MinerBurnedAutoBurn`, `MinerBurnedAutoRecycle`, `SubnetEmissionWeights`.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  `MinerBurned` (names, shape and default unchanged) no longer enters the
  emission share; `livedata/atlas_live_gate.py` still computes demand
  shares as moving price x (1 - `MinerBurned`), which overstates the
  effect for subnets that withhold miner emission. `PendingChildKeyCooldown`
  (read 7200) is no longer the child-key delay on its own: the delay is
  the shorter of it and the subnet tempo. If root opens lending, a long or
  lift-funded short moves TAO and alpha out of `SubnetTAO` and
  `SubnetAlphaIn` into custody at an unchanged price, and a minted short
  changes `SubnetAlphaOut`. The 495 and 501 notes below still apply.

Verified 2026-12-11 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read (none changed); its mechanics are
still live at 600 except where the 506 and 600 sections above replace them:

- Spec **501** (transaction version **3**). Knobs and the emission-switch
  map read together at finalized block 9694053
  (`0x929f02942b3d96412dc3e9411c8e20df327a4e0da86f306ba50e90b62a5d3068`).
  Chain-read probe clean at finalized block 9694052
  (`0xb937dbdb4ce01617f89bc3456c47b3a2c03c71a5ce3e01460018f25017486d5c`;
  no failures: every item Atlas reads keeps its name, shape and default).
  Source: the subtensor `v501` tag (`5e9fae3aadde`, `runtime/src/lib.rs`
  `spec_version: 501`, `transaction_version: 3`); `spec-501.diff` runs
  from the 499 release through the 500 release (`d48bfc089` bumps
  `spec_version` to 500) to the 501 release. Finney moved from 499 to 501.
  The 501 release notes list no new calls, migrations or parameter changes
  relative to 500, so the chain changes below are the 500 changes.
- Knob values: none changed since the 2026-12-09 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 501); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: **136 keys for 136 subnets, none off** (one new
  subnet since the 2026-12-09 read, 24 of 160 slots free).
- Spec 501 shipped (as the 500 changes):
  - Immediate coldkey swaps: `swap_coldkey(destination_coldkey)` at call
    index **200** is signed by the coldkey itself, charges the 0.1 TAO
    key-swap cost (`SubtensorInitialKeySwapCost`) and runs at once
    (`NewColdKeyIsSameWithOld` for a self-swap; EVM neuron precompile
    `swapColdkey(bytes32)`; only `Any` proxies). Index 71 (the root-only
    two-key form) is reserved. The fee refund follows the balance to the
    new coldkey. `announce_coldkey_swap` (125) and
    `announce_coldkey_swap_v2` (155) return `Deprecated`; earlier
    announcements still execute, dispute and clear, and their reservations
    run out as before. After `reset_coldkey_swap_keep_locked` the coldkey
    can only send `submit_encrypted` and remove its proxy announcements.
  - A coldkey swap into the basket escrow is refused
    (`CannotUseSystemAccount`), so `BasketRowsOpenedAt` is now written only
    by basket buys and hotkey swaps.
  - Hotkey swaps check the hotkey-owner policy on the old hotkey as well as
    the new one.
  - Post-quantum bindings (`PqKeys`, pallet index 34): existing Sr25519,
    Ed25519, Ledger and H160 accounts bind ML-DSA-65, SLH-DSA-SHAKE-128s or
    ML-DSA-44 keys, or algorithm-tagged commitments including P-384 rolling
    keys, in place, by classical proof or unsigned RISC Zero seed proofs
    (at most 4 per block). Root `set_ec_frozen` (`EcFrozen`, default off)
    freezes classical-key value movement; root `governance_recover` and
    `bind_sudo_pq_key`. No proxy type, `Any` included, admits the permanent
    bind calls; the other `PqKeys` calls are `Any`-only. New call
    `associate_pq_evm_key` (179). Classical limit-order signatures and
    derivative dispatch honour the binding policy.
  - Crowdloans: `FinalizationCallNotAllowed` refuses `register`,
    `burned_register` and `register_limit` as (or inside) a stored
    finalization call, and refuses them when dispatched during
    finalization; permanent PQ bind calls are refused too.
  - PQ consensus authorities: AdminUtils `register_pq_authority`,
    `activate_pq_consensus` and related root calls, dormant until root
    registers and activates them; MEV-shield keys refresh after an
    unscheduled Aura rotation.
- Not live at 501 / not stated: whether `EcFrozen` is set, any binding,
  and any PQ authority activation (none read). Seed-proof migration into a
  rotating hashed wallet opens only while `EcFrozen` is set.
- Off chain in the diff: Python SDK 11.3.10 / 11.3.11 and
  `bittensor-core` 0.1.17 / 0.1.18 (PQ wallet and EVM commands, a default
  5% `--max-burn` ceiling sending burned registration as `register_limit`),
  the PQ migration prover tooling, node keystore and PQ GRANDPA codec
  handling, release tooling, docs and CI.
- Not read, so not stated as live: `EcFrozen`, `PqKeyOf`, `PqKeyOfH160`,
  `PqCommitmentOf`, `MigratedAccounts`, `ColdkeySwapAnnouncements`,
  `ColdkeySwapDestinationReservations`.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  `OwnedHotkeys` (and the subnet-owner coldkey) can now move to a new
  coldkey in the same block the coldkey signs `swap_coldkey`, with no
  announcement delay beforehand. The item's meaning is unchanged; only a
  reader that relied on the delay as advance warning is affected. The 495
  note below still applies.

Verified 2026-12-09 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read (none changed); its mechanics are
still live at 600 except where the 501, 506 and 600 sections above replace them:

- Spec **499** (transaction version 2). Knobs and the emission-switch map
  read together at finalized block 9680403
  (`0xd41ec975a2b20a906311f44396645ef71a75fdd658aaeb0a6869609ac916612d`).
  Chain-read probe clean at finalized block 9680402
  (`0xb36979e795888ee02caecb59b40d1f59698698f2bd473c512382eec739ae38ee`;
  no failures: every item Atlas reads keeps its name, shape and default).
  Source: the subtensor `v499` tag (`3efc1d78cd9f`, `runtime/src/lib.rs`
  `spec_version: 499`); `spec-499.diff` runs from the 498 release to the
  499 release merge (`3efc1d78c`, PR #3381). Finney moved from 498 to 499.
- Knob values: none changed since the 2026-12-04 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 499); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: **135 keys for 135 subnets, none off** (three
  new subnets since the 2026-12-04 read, 25 of 160 slots free). SN82 and
  SN110, off at the 2026-12-04 read, are on; root switched them, and no
  mechanic in the 499 diff touches the switch.
- Spec 499 shipped (no storage migration, no parameter change):
  - `disassociate_hotkey` (call 178): the owning coldkey releases a
    hotkey (`Owner` and its `OwnedHotkeys` entry removed, staking-list
    entry and auto-parent flag cleared), refused with `HotkeyStillInUse`
    while stake, shares, a registration, children, parents, pending
    children, take, root or basket state, an auto-stake route, lineage,
    voting power, a lease payout, an owner-hotkey role, a gamma deposit,
    a service, collateral or a lock refers to it on a live or dissolving
    subnet. Event `HotkeyDisassociated`; new item `HotkeyDisassociatedAt`
    drops a pending child-key change naming the released hotkey that was
    scheduled at or before the release, also across hotkey swaps (which
    now carry the `SetChildren` schedule block to the new hotkey). Only
    the `Any` proxy admits the call (`OwnerKeyCalls`).
  - Stored subnet `Emission` on a multi-mechanism Yuma subnet is the plain
    sum of per-mechanism emission (as on Null), no longer weighted by the
    mechanism split a second time. Payouts are unchanged; UID replacement
    and trimming rank by the stored value.
  - Gamma whitelist removal (and dissolution of a target) moves the
    target's pro-rata part of `PendingGammaEmission` to the pending miner
    emission with its unconverted alpha; the other shares are untouched.
    Adding a target no longer charges the removal weight.
  - `set_mech_weight_delegate` is admitted only by direct hotkey signing
    or an `Any` proxy, and the hotkey-owner policy
    (`HotkeyOwnerPolicyViolation`) is enforced on the grant and every
    delegated call.
  - Limit orders debit makers with keep-alive transfers (fixed buys need
    existential-deposit headroom; linked buys are trimmed by at most the
    existential deposit only when fully funded, otherwise they fail).
  - Hashed and post-quantum transactions check block length, the
    authorization weight ceiling, the `HashedAccountsEnabled` switch and
    account state before signature verification; fixed-key proofs are
    verified once per check.
- Not live at 499: the pre-admission post-quantum checks and pre-auth
  `get_dispatch_info` calls (removed in `d0290d6a9`); the unmetered subnet
  delegate scan in hashed-account registration (removed in `464cde220`);
  the per-mechanism registration weight increase (reverted in
  `74abcacc0`); and the pq-wallet RT-3, RT-6 and RT-10 changes (reverted in
  `61948b864`). Carrying a weight-delegate grant across a hotkey swap is
  still not live (`queue_mech_weight_delegate_move` has no caller outside
  tests). `disassociate_hotkey` and the fixed-key ML-DSA authorization
  dispatch with aliased weights, not benchmarked ones.
- Off chain or node-only in the diff: the node's
  `SubtensorAccountStorageOverride` for `eth_call` / `eth_estimateGas`
  balance overrides; Python SDK 11.3.9 and `bittensor-core` 0.1.16
  (`DisassociateHotkey` intent, Gamma service API keys and
  `btcli service key`, `verify_message` rejecting post-quantum schemes,
  Ed25519 key zeroizing, secret-free error messages); docs, release pages
  and CI.
- Not read, so not stated as live: `HotkeyDisassociatedAt`,
  `MechWeightDelegate`, `PendingGammaEmission`, `Emission`.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  `OwnedHotkeys` can now lose a hotkey through `disassociate_hotkey`, not
  only through swaps. The release requires the hotkey to hold no UID, so
  the owner-UID lookup that reads `OwnedHotkeys` is unaffected. The 495
  note below still applies.

Verified 2026-12-04 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read (none changed); its mechanics are
still live at 600 except where the 501, 506 and 600 sections above replace them:

- Spec **498** (transaction version 2). Knobs and the emission-switch map
  read together at finalized block 9647494
  (`0xe3eb50bf9533df69dde413011dab0a329f4a62a3089f06a196c1a26534620154`).
  Chain-read probe clean at the same finalized block 9647494 (no failures:
  every item Atlas reads keeps its name, shape and default). Source: the
  subtensor `v498` tag (`24df82f16984`, `runtime/src/lib.rs`
  `spec_version: 498`); `spec-498.diff` runs from the 497 release to the
  498 release. Finney moved from 497 to 498.
- Knob values: none changed since the 2026-11-26 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 498); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: **132 keys for 132 subnets** (four new subnets
  since the 2026-11-26 read, 28 of 160 slots free), **82 and 110 off**
  (unchanged).
- Spec 498 shipped (no storage migration):
  - Gamma balances: `GammaBalances(netuid, coldkey)` holds a coldkey's
    gamma at no hotkey; no key can spend it. `deposit_gamma` (call 175)
    moves balance into the signer's deposit at a hotkey and can name the
    cap of a deposit it opens; `withdraw_gamma` (176) moves deposit gamma
    back to the balance. `transfer_gamma` (177) sends an exact amount (at
    least 0.1 gamma, leaving none or at least 0.1) from the signer's
    balance or deposit to another coldkey's balance, or its deposit at a
    named hotkey. A deposit a transfer opens has no cap, only at a hotkey
    no other coldkey owns, only while the receiver holds fewer than 32
    deposits across subnets (`MAX_THIRD_PARTY_GAMMA_DEPOSITS`) and has no
    coldkey swap announced, disputed or reserving it. None of the three
    checks a gamma switch. Events `GammaDeposited`, `GammaWithdrawn`,
    `GammaTransferred`. Mints still credit deposits only.
  - Gamma caps: `move_gamma` into an existing deposit with a looser cap,
    or none, fails (`GammaDepositDailySpendCapMismatch`); a hotkey swap
    gives such a destination the moved deposit's cap
    (`GammaDepositDailySpendCapSet`).
  - Coldkey swaps move gamma balances; a swap leaving more than 64
    deposits on one subnet across both coldkeys fails with
    `TooManyGammaDeposits` at V2 announcement and execution. A gamma
    balance at the destination counts as funds, like TAO, not as state.
    Dissolution also clears `GammaBalances`.
  - Proxies: `Transfer` and `NonCritical` admit `transfer_gamma`;
    `NonCritical` also admits deposit and withdraw; `NonTransfer` admits
    none of the three.
  - EVM: gamma precompile at `0x0814` (index 2068, `PrecompileEnum`
    `Gamma`, enabled by code default; its live switch is not read) with
    the gamma calls and views. The subnet precompile adds
    `get/setSubnetGammaEnabled` and `get/setSubnetEmissionWeightsV2`.
    Registering a hashed account's EVM alias moves the previous mapped
    account's gamma balances and is refused while it owns a deposit.
  - Runtime APIs: `GammaRuntimeApi` version 3 (`get_gamma_balances`);
    `SubnetInfoRuntimeApi` version 4 (`get_subnet_emission_weights_v2`
    with gamma shares; v1 deprecated).
  - Hotkey swaps discard the old hotkey's pending hash weight commits
    (`WeightCommits`) on the subnets swapped, instead of moving them to the
    new hotkey; the validator recommits with the new hotkey.
- Not live at 498: minting gamma into a coldkey balance (`d566f151d`),
  replaced before release by minting only into deposits (`2a39987da`,
  `220b725b8`); and moving an alias's prefunded gamma deposits on hashed
  registration (`3e46a389c`), replaced by refusing the alias while its
  old account holds a deposit (`5889c4932`). The new calls dispatch with
  weights aliased to `move_gamma` plus fixed reads, not benchmarked
  weights.
- Off chain in the diff: Python SDK 11.3.8 and `bittensor-core` 0.1.15
  (`btcli service` and `bittensor.services`, `btcli gamma deposit`,
  `withdraw` and `transfer`, `btcli overview`, bulk stake removal,
  right-to-left symbol fixes), docs, release notes and CI.
- Not read, so not stated as live: `GammaBalances`, `GammaDeposits`,
  `PrecompileEnable`, `SubnetGammaEmission`, `WeightCommits`.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  none. The hotkey-swap change touches `WeightCommits`, not the `Weights`
  rows Atlas reads. The 495 note below still applies.

Verified 2026-11-26 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read (none changed); its mechanics are
still live at 600:

- Spec **497** (transaction version 2). Knobs and the emission-switch map
  read together at finalized block 9587117
  (`0x284aebda484b44b79d8256992c694e867a1048abcf1a1cc7be5918c10851e42e`).
  Chain-read probe clean at the same finalized block 9587117 (no failures:
  every item Atlas reads keeps its name, shape and default). Source: the
  subtensor `v497` tag (`24e1fc7b12ea`, `runtime/src/lib.rs`
  `spec_version: 497`); `spec-497.diff` runs from the 495 release through
  the 496 release (`a8db66106`, PR #3362) to the 497 release merge
  (`24e1fc7b1`, PR #3367). Finney moved from 495 to 497.
- Knob values: none changed since the 2026-11-25 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800, `SubnetLimit` **160** (all explicit; the
  `SubnetLimit` code default is still 128 at spec 497); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetEmissionEnabled`: 128 keys for 128 subnets, **82 and 110 off**
  (unchanged).
- Spec 497 shipped no chain mechanic. The only runtime source change in
  the diff is `spec_version` 495 to 497 in `runtime/src/lib.rs`
  (transaction version stays 2); no pallet, precompile, chain-extension or
  `common/` file is touched. The release notes for 496 and 497 both say
  the same: no new calls, storage migrations or parameter changes. Every
  mechanic stated for 495 and earlier is live at 497 as stated below.
- The rest of the diff is off chain: the `sudo/` root-parameters-as-code
  tooling (per-network TOML files of 51 root settings, read-only export
  and diff scripts, a countersign verifier, CI and Discord notices), the
  Python SDK 11.3.7 and `bittensor-core` 0.1.14 (multisig approvals can
  pin the call hash, the spec version and the timepoint; snapshots expose
  `spec_version`), release-train CI and the release pages. Merging a
  `sudo/` file applies nothing: a change is a proposal until signed and
  executed on chain.
- Not live at 497, and not an Atlas read: the values in the release's
  `sudo/mainnet.toml`. The file is the release's own export of mainnet
  root settings, taken under spec 495; it prints the effective value
  (a code default where the key is unset) and a reviewed edit in it is
  only a proposal. Where the knob read covers a setting the file agrees
  with it. For settings Atlas does not read it records values that differ
  from the code defaults the corpus quotes: `MaxMechanismCount` 8
  (default 2), `BasketTradeMaxSlippageBps` 500 (default 200, with
  `StrictestEmaAndSpot` kept), `BasketMinTradeTao` 0.005 TAO (the corpus
  quotes a 0.5 TAO default), `GammaEnabled` true and
  `HashedAccountsEnabled` true (both default off). None is confirmed by
  an Atlas chain read, so the corpus still gives the defaults as defaults
  and requires a chain read for the live values. Reading them needs a
  `livedata/` change, outside the re-sync's scope.
- Items Atlas reads whose meaning changed in a way the probe cannot see:
  none at 497. The 495 note below still applies.

Verified 2026-11-25 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read (none changed); its mechanics are
still live at 600 except where the 498, 499, 501, 506 and 600 sections above replace them:

- Spec **495** (transaction version 2). Knobs and the emission-switch map
  read together at finalized block 9578564
  (`0x02ee1644558b9808ca4f0b420907e44610034846b45fe125f085c359c426b474`).
  Chain-read probe clean at the same finalized block 9578564 (no failures:
  every item Atlas reads keeps its name, shape and default). Source: the
  subtensor `v495` tag (`e536e6bf4bfa`, `runtime/src/lib.rs`
  `spec_version: 495`); `spec-495.diff` runs from the 494 release to the
  495 release merge (`e536e6bf4`, PR #3358, with the SDK fix PR #3359).
  Finney moved from 494 to 495.
- Knob values: none changed since the 2026-11-24 read. `EmissionBarRank`
  **48** (explicit; code default 32), `EmissionBarQuantile` 0.75 explicit
  and inert, `EmissionGateExponent` unset (default 3),
  `BasketConcentrationCap` 7865, `BasketTradingEnabled` true,
  `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800,
  `NetworkRateLimit` 10800 (all explicit); `MaxChildkeyTake`,
  `MinChildkeyTake`, `TxChildkeyTakeRateLimit`,
  `CommitRevealWeightsVersion` and the three claim dust floors unset.
- `SubnetLimit` is **160** (explicit), now part of the knob read, at
  finalized block 9578564. The code default is still 128 at spec 495
  (`DefaultSubnetLimit`); spec 495 does not change the limit.
- `SubnetEmissionEnabled`: 128 keys for 128 subnets, **82 and 110 off**
  (unchanged).
- Spec 495 shipped:
  - Null mechanisms: a Null subnet's `MaxAllowedUids` may be up to 2,500
    at any mechanism count (`ensure_max_uids_over_all_mechanisms`,
    `do_set_epoch_consensus`); Yuma keeps `MaxAllowedUids` times the
    mechanism count within its default UID cap. A Null weight row holds at
    most `2500 / mechanism count` entries (`max_null_weights_per_row`,
    minimum 1; error `TooManyWeightsForNullMechanism`), checked in the
    `CheckWeights` guard for the set, reveal, batch and `*_for` calls and
    in `internal_set_weights` for every applied row. `MinAllowedWeights`
    is clamped to that cap on Null. `MaxMechanismCount` keeps its code
    default 2 (hard maximum 16); the upgrade does not raise it.
  - The Null epoch reads subnet-wide state once for all mechanisms
    (`epoch/null_epoch.rs`), with the same storage, events and emissions
    as the per-mechanism path, and each Null epoch adds its own weight to
    the block-step hook.
  - `claim_root_with_hotkey` (call 148) declares weight sized to the
    validator's fund (`root_claim_hotkey_declared_weight_for`) and admits
    258 claim units (`MAX_ROOT_CLAIM_HOTKEY_WORK`; was 130): one for the
    validator, one per stored fund row, one per queued credit on a subnet
    the fund does not hold. The quoted fee is the same for every fund
    (4-unit allowance). It fails with `RootClaimTooHeavy` above the
    ceiling, or when a basket trade buy, a hotkey swap or a coldkey swap
    into the basket escrow gave that fund a new row earlier in the same
    transaction. New items `BasketRowsOpenedAt` and `BasketRowsCountedAt`.
    The claim also declares and reports the settlement of the claimant's
    deferred-dividend debts. `claim_root` keeps its 256-unit budget.
  - Deferred dividend credits are snapshotted and sold with storage work
    linear in the number of credits. Payouts are unchanged.
  - Gamma: a deposit that gamma emission opens for a subnet owner has no
    daily spend cap (it opened with cap 0, paused, at 494); an existing
    deposit keeps its cap. Deposits from a mint are unchanged.
- Not live at 495: more than two mechanisms per subnet as a default.
  The code allows 16, but `MaxMechanismCount` stays 2 until root calls
  `sudo_set_max_mechanism_count`; the release proposes no value or time.
  Also not live: a measured Null epoch weight (`null_epoch` reserves one
  more legacy hook envelope for any mechanism and UID count), and the
  5% spot-only basket band and 9830 concentration cap, which the release
  page still lists as proposed sudo calls (the live cap is 7865).
- Not read, so not stated as live: `MaxMechanismCount`,
  `BasketRowsOpenedAt`, `BasketRowsCountedAt`, `PendingBasketDeposits`,
  `SubnetEpochConsensus`, `GammaDeposits`.
- Items Atlas reads whose meaning changed in a way the probe cannot see
  (names, shapes and defaults are unchanged): `MaxAllowedUids` on a Null
  subnet is no longer bounded by 2,500 divided by `MechanismCountCurrent`,
  and `Weights` rows on a Null subnet are capped at 2,500 divided by the
  mechanism count while `MinAllowedWeights` is clamped to that cap. The
  readers (`livedata/`) are out of the re-sync's scope.

Verified 2026-11-24 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read; its mechanics are still live at
600 except where the 495, 498, 499, 501, 506 and 600 sections above replace them:

- Spec **494** (transaction version 2). Knobs and the emission-switch map
  read together at finalized block 9573918
  (`0x6b345a6aaa2664a1e9c3bd6feba3dfb1adcd1e861ca44f7811c9c311722a9d9d`).
  Chain-read probe clean at the same finalized block 9573918 (no failures:
  every item Atlas reads keeps its name, shape and default). Source: the
  subtensor `v494` tag (`a68c6e8c6541`, `runtime/src/lib.rs`
  `spec_version: 494`); `spec-494.diff` runs from the 490 release through
  Release 491 (`be3a11b1a`), Release v492 (`541a50d38`), release-493
  (`8b407e409`) and the 494 release candidate merge (`a68c6e8c6`). Finney
  moved from 490 to 494.
- Knob values that changed since the previous read, all by root with no
  mechanic in the diff setting them: `EmissionBarRank` is **48**
  (explicit; unset, so default 32, before), `NetworkRateLimit` is
  **10800** (1.5 days, explicit; 14400 before). Unchanged:
  `EmissionBarQuantile` 0.75 explicit and inert, `EmissionGateExponent`
  unset (default 3), `BasketConcentrationCap` 7865, `BasketTradingEnabled`
  true, `MaturityRate` 311622 (explicit), `UnlockRate` unset,
  `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn` 0,
  `NetworkImmunityPeriod` 432000, `NetworkLockReductionInterval` 28800
  (all explicit); `MaxChildkeyTake`, `MinChildkeyTake`,
  `TxChildkeyTakeRateLimit`, `CommitRevealWeightsVersion` and the three
  claim dust floors unset.
- `SubnetLimit` is **160** (explicit), read 2026-11-24 at finalized block
  9573855. Root set it from 128 by sudo at block 9570424 (2026-11-23),
  between two runtime upgrades; the code default is 128 at spec 494
  (`DefaultSubnetLimit`). `TotalNetworks` is 129 (root plus netuids 1 to
  128). Atlas watches it as a chain parameter from 2026-11-24.
- `SubnetEmissionEnabled`: 128 keys for 128 subnets, **82 and 110 off**
  (110 newly off).
- Spec 494 shipped (from the 491 to 494 releases):
  - Gamma is spent by the deposit's own hotkey (493): `spend_gamma(service,
    netuid, amount)` (call 168, `Pays::No`, validated before inclusion, one
    pending spend per hotkey and subnet) burns the amount and adds it to
    the new item `GammaSpent(netuid, service, hotkey)`; the service must be
    listed (`ServiceDoesNotExist`). Deposits and services no longer carry
    a spender (`migrate_drop_gamma_spenders`; an uncapped subnet-owner
    deposit and a cap under 0.1 gamma are paused at upgrade). `mint_gamma`
    166, `mint_gamma_with_stake` 167, `set_service` 169; indices 158, 159,
    162, 164 and 165 are retired. Spends, non-emptying moves and nonzero
    caps are at least 0.1 gamma. A hotkey swap moves the coldkey's deposit
    (or pauses it); gamma emission opens the owner deposit with no cap
    since 495 (cap 0 at 494). The
    `GammaSpend` proxy type is deprecated and admits nothing; only `Any`
    proxies a spend. `GammaRuntimeApi` is version 2.
  - Yuma timelocked commit cap is per subnet:
    `MaxTimelockedCommitsPerHotkey` (default 10, root,
    `sudo_set_max_timelocked_commits_per_hotkey`, AdminUtils 122); zero
    pauses new commits. The hash path keeps its fixed 10.
  - Channel commitments: `Commitments.set_commitment_to` (call 3, coldkey
    signed and paid) per `(netuid, mechanism, channel)`, with an optional
    floating burn per channel set by the owner or root (AdminUtils 123 to
    127, `CommitBurnConfig`). The burn takes the registration payment
    path (TAO into the pool, bought alpha removed from `SubnetAlphaOut`).
    Burn on mechanism 0, channel 0 disables legacy `set_commitment`
    (`FreeCommitmentDisabled`). Swap, deregistration and retirement
    cleanup is bounded idle work (`ChannelMigrationPending` meanwhile).
  - Per-mechanism weight delegation: `set_mech_weight_delegate` (170) and
    the delegate calls `set_mechanism_weights_for` (171),
    `commit_mechanism_weights_for` (172), `reveal_mechanism_weights_for`
    (173), `commit_timelocked_mechanism_weights_for` (174); all rules are
    checked against the validator, the delegate pays the fee
    (`NotMechWeightDelegate`). The `Weights` and `Validate` proxy types
    admit the four `*_for` calls. Hotkey swap, UID replacement,
    deregistration, mechanism retirement and dissolution purge grants.
  - Basket trade controls are storage, root only: `BasketTradeMaxSlippageBps`
    (default 200; AdminUtils 128), `BasketTradeRefillBlocks` (default
    7200; 129), `BasketTradePriceReferenceMode` (default
    `StrictestEmaAndSpot`, or `SpotOnly`; 130). The defaults reproduce the
    former constants. Dividend-deposit admission keeps its own fixed 2%
    tolerance.
  - `SubnetEmissionWeightsRateLimit` is storage (default 360 blocks, was
    a 50,400-block constant; root, AdminUtils 131; zero disables).
  - Conviction lock aggregates: one perpetual (`HotkeyLock`) and one
    decaying (`DecayingHotkeyLock`) per hotkey; `OwnerLock` and
    `DecayingOwnerLock` are removed
    (`migrate_one_lock_bucket_per_hotkey` rebuilds the aggregates from the
    individual locks). The owner-hotkey instant-maturity rule is kept; an
    owner-hotkey change rolls the outgoing hotkey's locks forward first.
  - Coldkey swaps: the locked-alpha opt-out no longer refuses a swap;
    a V2-announced swap is refused (`AccountRejectsLockedAlpha`) only on a
    conflicting destination lock mode with an active source lock. Locks on
    dissolving subnets are not moved. Destination flags are kept when it
    has non-balance state (stake, hotkeys, credits, flags, identity, gamma
    deposits, proxy grants, foreign lineage); TAO alone is not state. A
    coldkey with an announced or disputed swap can still call
    `Proxy.remove_announcement`.
  - The Operational transaction priority is given only to the sudo key;
    any other signer of an Operational-class call gets normal priority.
  - `try_state` asserts `CKBurn` is 0 (childkey dividend conservation);
    the live read is 0.
- Not live at 494: a 5% spot-only basket band as the default. A doc
  comment on `swap_basket` still says "5% from spot by default", and the
  release page lists the 5% band, `SpotOnly` and a 9830 concentration cap
  as planned post-merge sudo calls. The storage defaults are 200 bps and
  `StrictestEmaAndSpot`, and the live cap is 7865. Also not live:
  carrying a weight-delegate grant across a hotkey swap
  (`queue_mech_weight_delegate_move` has no caller outside tests; the swap
  purges grants on both hotkeys). The basket governance guide's call
  indices 122 to 124 for the three basket setters are wrong; the code has
  128 to 130. New calls dispatch with aliased or unbenchmarked weights
  (`set_mech_weight_delegate`, the `*_for` calls, `set_commitment_to`
  payment weight).
- Not read, so not stated as live: `BasketTradeMaxSlippageBps`,
  `BasketTradeRefillBlocks`, `BasketTradePriceReferenceMode`,
  `SubnetEmissionWeightsRateLimit`, `MaxTimelockedCommitsPerHotkey`,
  `MechWeightDelegate`, `CommitBurnConfig` and channel commitments,
  `GammaSpent`, `GammaDeposits`, `Services`, `HotkeyLock`,
  `DecayingHotkeyLock`.

Verified 2026-11-11 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read; its mechanics are still live at
600 except where the 494, 495, 498, 499, 501, 506 and 600 sections above replace them:

- Spec **490**. Knobs and the emission-switch map read together at
  finalized block 9478248
  (`0x477dbed57b8ac98be02b6e3e4ffca26927082a8a65b00a82b3e3e9fc258a5517`).
  Chain-read probe clean at the same finalized block 9478248 (no failures:
  every item Atlas reads keeps its name, shape and default). Source: the
  subtensor `v490` tag (`d967d1358883`, `runtime/src/lib.rs`
  `spec_version: 490`); `spec-490.diff` runs from the 488 release through
  Release 489 (`0b9d7403b`), the SDK bump (`1aa3c3824`) and the spec bump
  (`d967d1358`). Finney moved from 488 to 490.
- Knob values: `NetworkLockReductionInterval` is **28800** (4 days,
  explicit; 57600 at the previous read, changed by root with no runtime
  upgrade). Every other value is unchanged: `EmissionBarRank` unset
  (default 32), `EmissionBarQuantile` 0.75 explicit and inert,
  `EmissionGateExponent` unset (default 3), `BasketConcentrationCap` 7865,
  `BasketTradingEnabled` true, `MaturityRate` 311622 (explicit),
  `UnlockRate` unset, `PendingChildKeyCooldown` 7200, `StakeThreshold`
  1000 TAO, `CKBurn` 0, `NetworkImmunityPeriod` 432000, `NetworkRateLimit`
  14400 (all explicit); `MaxChildkeyTake`, `MinChildkeyTake`,
  `TxChildkeyTakeRateLimit`, `CommitRevealWeightsVersion` and the three
  claim dust floors unset.
- `SubnetEmissionEnabled`: 128 keys for 128 subnets, **only 82 off**.
- Spec 490 shipped (from Release 489; the 490 commit only bumps the
  version):
  - Gamma shares of emission: `sudo_set_subnet_emission_weights_v2`
    (AdminUtils 120, owner or root, rules and rate limit of call 114,
    which is the 360-block default storage value since 494;
    proxy filter group `SubnetManagementCalls`) sets the five slots plus up to 16 gamma
    shares of at most 10% each to root-whitelisted targets
    (`sudo_set_subnet_gamma_emission_whitelisted`, AdminUtils 121, root
    only). Shares accrue per block (`PendingGammaEmission`), convert at
    the paying subnet's epoch within 2% price bounds on both pools, and
    credit the owner's gamma deposit on the target. A leased subnet has no
    shares. Removal or dissolution returns a share to the miner slot.
    New items `SubnetGammaEmission`, `PendingGammaEmission`,
    `UnconvertedGammaEmission`, `SubnetGammaEmissionWhitelisted`.
  - Gamma deposits can open at an unassociated hotkey; an associated one
    still admits only its owning coldkey.
  - Root dividend deposits: the all-pools-in-band gate is replaced by a
    price-impact budget (out-of-band holdings at most 10 bps of NAV;
    incoming credits and mint ratio at most 200 bps, against fast-price
    rebased quotes); shares still mint at live realizable prices. Queues
    over 256 credits settle dust in bounded chunks.
  - `terminate_lease`: final dividends crystallize to contributors and pay
    below the transfer minimum; ownership is taken once (marker
    `SubnetLeaseTerminationHotkey`), never again on retry; the residual
    stake and lock move to the beneficiary once contributors are paid.
  - `LegacyAlphaCompatibility` is off in the runtime: stake accounting,
    claim budgets, coldkey swaps and EVM views read only `AlphaV2` /
    `TotalHotkeySharesV2`.
  - EVM staking precompile coldkey totals meter gas per scanned step.
  - Weights for the two new admin calls alias existing ones
    (`sudo_set_subnet_emission_weights`, `sudo_set_gamma_enabled`); not a
    benchmarked weight.
- Not read, so not stated as live: `SubnetGammaEmission`,
  `SubnetGammaEmissionWhitelisted`, lease storage.

Verified 2026-11-07 against Finney RPC by the runtime upgrade job. The
knob values above supersede this read; its mechanics are still live at
600 except where the 490, 494, 495, 498, 499, 501, 506 and 600 sections above replace them:

- Spec **488**. Knobs and the emission-switch map read together at
  finalized block 9451247
  (`0xdc850c0891b133858c4f69ce1fa875f81b9ed36e61faca46315f7f4fa1d8af2f`).
  Chain-read probe clean at the same finalized block 9451247 (no failures:
  every item Atlas reads keeps its name, shape and default). Source: the
  subtensor `v488` tag (`b6a81d144078`, `runtime/src/lib.rs`
  `spec_version: 488`); `spec-488.diff` runs from the 486 release through
  Release 487 (`8b2a978a9`) and Release 488 (`b6a81d144`). Finney moved
  from 486 to 488.
- Knob values, all unchanged from the previous read: `EmissionBarRank`
  unset (default 32), `EmissionBarQuantile` 0.75 explicit and inert,
  `EmissionGateExponent` unset (default 3), `BasketConcentrationCap` 7865,
  `BasketTradingEnabled` true, `MaturityRate` 311622 (explicit),
  `UnlockRate` unset, `PendingChildKeyCooldown` 7200, `StakeThreshold`
  1000 TAO, `CKBurn` 0, `NetworkImmunityPeriod` 432000,
  `NetworkLockReductionInterval` 57600, `NetworkRateLimit` 14400 (all
  explicit); `MaxChildkeyTake`, `MinChildkeyTake`,
  `TxChildkeyTakeRateLimit`, `CommitRevealWeightsVersion` and the three
  claim dust floors unset.
- `SubnetEmissionEnabled`: 128 keys for 128 subnets, **only 82 off**.
  SN103, off at the 2026-10-27 read, is on.
- Spec 488 shipped (from the 487 and 488 releases):
  - Emission vector burn and recycle slots are enabled (any share since
    506, which dropped the 33% ceiling and `BurnRecycleEmissionAboveMaximum`;
    the old must-be-zero errors stay only as deprecated indices). Burn destroys alpha, recycle lowers
    `SubnetAlphaOut`. Neither enters `MinerBurned` or the emission share.
  - Gamma: dollar-valued subnet service credit minted by burning alpha
    (`move_gamma` 160, `close_gamma_deposit` 161, daily cap 163; the mint,
    spend and service calls were re-indexed and the spender removed at
    494, see above), priced at min(spot, `SubnetGammaPrice`) and a
    root-set TAO/USD oracle (`feed_tao_usd_price` 157; AdminUtils 116).
    Gated by `GammaEnabled` (AdminUtils 118) and `SubnetGammaEnabled`
    (117), both default off and not read. Coldkey swaps move deposits (128
    cap across both keys); dissolution deletes them. `set_service`
    publishes a hotkey's service URL (`Services`).
  - Hashed and post-quantum wallet accounts (`HashedAccounts`, pallet
    index 33: ML-DSA-65, Falcon-512/1024, rotating hashed SR/ED), behind
    `HashedAccountsEnabled` (AdminUtils 115, default off, not read);
    registration reserve root-set (AdminUtils 119, default 0.2 TAO).
    Hotkey ownership changes and coldkey swaps refuse to weaken a
    protected account (`HotkeyOwnerPolicyViolation`). Utility
    `as_protected_derivative` (8) and `as_safe_derivative` (9); multisig
    indices 5 to 9 for off-curve composite accounts; account-approved
    limit orders.
  - Proxy type `Lock` (21). `GammaSpend` (22) is deprecated since 494 and
    admits nothing. `Staking` also admits the two root-claim calls;
    `NonTransfer` and `NonCritical` lose basket trading and gamma calls.
  - Root dividend deposits (admission gate replaced at 490, see above):
    dust judged on the fast price; unsettled credits snapshot per root
    stake (`DeferredBasketRates` and related items), convert later or are
    redeemed directly; dissolution sells them into a reserve outside NAV.
    Share mint priced at `N + fund_yield`. Calls that would change the
    claimant base fail with `BasketDepositPending` until settled or
    snapshotted.
  - `SubnetMovingPrice` updates every block for every started dynamic
    subnet, not only the emission set; before `start_call` only the fast
    price moves.
  - Fee schedules for stake calls keep their pre-487 weights by owner
    decision (settlement work runs but is not charged). Not a chain
    mechanic the corpus states.
- Not read, so not stated as live: `GammaEnabled`, `SubnetGammaEnabled`,
  `TaoUsdPriceOracle`, `HashedAccountsEnabled`,
  `HashedAccountRegistrationDeposit`, `SubnetEmissionWeights`.

Verified 2026-11-05 against Finney RPC, workstation reads (audit WP13):

- Per-subnet hyperparameters for all 128 subnets at finalized block
  9434494 (`0x0f641a845c312690e6deb171aefa657a72fb23249692a84a87c1fadc7481036b`):
  `Tempo` 360 on 124 subnets, SN1 99, SN18 1800, SN19 7200, SN38 1440.
  `ImmunityPeriod` set on all 128, 5000 on 68, range 0 to 65535.
  `CommitRevealWeightsEnabled` true on 44, false on 35, unset (default
  true) on 49. `Yuma3On` true on 32, false on 1, unset (default false) on
  95. `LiquidAlphaOn` true on 8. `BondsMovingAverage` unset on 109.
- Plain values at finalized block 9434521
  (`0xacf84f86e78af06dbb9f1589fc9b3db44b3932639c994c21ba967d89f3ab0063`):
  `MaturityRate` 311622 (explicit; code default 934866), `UnlockRate`
  unset, `PendingChildKeyCooldown` 7200, `StakeThreshold` 1000 TAO, `CKBurn`
  0, `MaxChildkeyTake`, `MinChildkeyTake`, `TxChildkeyTakeRateLimit` and
  `CommitRevealWeightsVersion` unset.
- Mechanics added or corrected from the subtensor `v486` tag (commit
  `72323e132`): per-subnet tempo and the `LastEpochBlock` scheduler; UID
  immunity and pruning; commit-reveal, bonds, Yuma 3 and liquid alpha;
  childkeys and take; per-subnet alpha halving; subnet lock and UID
  registration TAO destination; emit-to set normalization; conviction
  rates as time constants. dTAO first block 4920351 (docs) at 2025-02-13
  21:41:24 UTC, from that block's `timestamp.set` inherent (block hash
  `0x31a7917b1773378fa5706dc24e244efe4212be186441497c8a3f031f374a9efd`).


Verified 2026-10-27 against Finney RPC (`https://entrypoint-finney.opentensor.ai`).
The knob values above supersede this read; the mechanics below are still
live at 600 (the 488, 490, 494, 495, 497, 498, 499, 501, 506, 507 and 600 diffs leave them as
stated unless noted above):

- Spec **486**. Knobs, emission-switch map, dust-floor storage and the
  subnet registration rules read together at finalized block 9369802
  (`0xa4f5e96389b63715f7592f1b85288939243033fdcf065f804936a834b6fefab7`).
  Chain-read probe clean at finalized block 9369804
  (`0xc9f7450d8a565cbc98639aee738e9452812470cdeeaa59cfffb4831e9951a4a9`).
  Tracked clone `72323e132` (`runtime/src/lib.rs` `spec_version: 486`).
  `spec-486.diff` has base `spec_version: 482`, so it repeats the 483 and
  484 changes. Against `spec-484.diff`, every pallet, runtime, precompile
  and `common/` blob is identical except `runtime/src/lib.rs` (the version
  bump) and `chain-extensions/src/lib.rs`.
- Spec 486 shipped (Finney moved from 484):
  - The contracts chain extension's stake-availability query
    (`GetStakeAvailabilityV1`) now charges weight before it runs: one read,
    then the `StakingHotkeys` walk for the coldkey's actual list length
    plus one entry. The walk is not clamped at the 256-entry cap. It
    charged nothing before. Returned values are unchanged.
  - No storage item Atlas reads was added, removed, renamed or reshaped;
    the probe is clean. All knob values match the 484 read.
  - The rest of the 486-only diff is CI scripts (deployed-runtime
    publishing) and test files. It changes no chain mechanic.
- Carried from spec 484 and still live:
  - Subnet lifecycle for reporting: new storage item `SubnetState`
    (netuid → `Registered`, `Started`, `PendingDissolution`, `Dissolving`),
    backfilled at upgrade by `migrate_subnet_state`
    (`backfill_subnet_lifecycle_state_v1`). `NetworksAdded` still decides
    what runtime operations may target. Reporting runtime APIs (metagraph,
    selective metagraph and mechagraph, dynamic info, neuron info, subnet
    state, emissions history, stake info, delegate info,
    `current_alpha_price_all`) list every subnet with a `SubnetState`
    entry, so a dissolved subnet stays visible until its idle-block cleanup
    finishes. Once cleanup settles stake, each hotkey's stake reads as zero
    as soon as that hotkey has been paid out. While a subnet is pending or
    dissolving, the stake-availability API reports nothing available.
  - `claim_root_with_hotkey` admission ceiling is 258 units since 495
    (one validator, 256 subnet slots and the root slot; 130 from 484 to
    494), with weight sized to the fund.
  - EVM subnet precompile `getLiquidAlphaConsensusMode(uint16)` and
    `setLiquidAlphaConsensusMode(uint16,uint8)` (0 Current, 1 Previous,
    2 Auto). The setter dispatches `sudo_set_liquid_alpha_consensus_mode`
    signed by the caller, so in practice only the subnet owner succeeds.
  - The swap pallet writes `SwapBalancer` and the balancer reservoirs only
    when the value changes. Values are unchanged.
  - `SubnetState` is not read.
- Carried from spec 483 and still live (the 486 diff carries the same
  coldkey-swap, proxy, fee-wrapper and precompile hunks as the 483 diff):
  - Coldkey swaps merge into an already-used destination
    (`ColdKeyAlreadyAssociated` retired). Shares and basket watermarks add
    together (an overflow fails the swap), and staking lists merge. Queued
    subnet registrations, their escrow, miner collateral and leases move
    with the coldkey. The destination keeps its identity, its decaying-lock
    choices and any auto-stake destination it set. It also keeps its
    `AccountFlags` when it has non-balance state of its own (see the 494
    section). The source's auto-stake setting moves only onto a blank
    destination, and lineage is recorded onto a destination that keeps no
    flags of its own or on a reversal inside one lineage. Rate-limit
    clocks and hotkey-swap cooldowns keep the later stamp. Proxy grants
    and `RealPaysFee` stay with the old coldkey. Still refused: a hotkey
    destination, a destination with any lock holding mass or residual
    conviction, a breached staking-list growth opt-out, a conflicting
    lock mode on a V2-announced swap (494), and work above one call (256 hotkeys across both
    lists, 1,024 positions, 128 destination lock rows, 32 owned queued
    registrations, a 256-entry registration queue).
  - New announcements closed at 501 (both announce calls return
    `Deprecated`; `swap_coldkey`, call 200, swaps at once). For
    announcements made before that, the 483 rules below still apply:
    `announce_coldkey_swap_v2` (call 155, EVM `announceColdkeySwapV2`)
    checked the cleartext destination before the fee and reserved it
    (`ColdkeySwapDestinationReservations` / `ColdkeySwapReservedDestination`)
    against hotkey registration, hotkey swaps onto it, cross-coldkey stake
    and lock transfers, and other announcements
    (`ColdkeySwapDestinationReserved`). The reservation ends at execute,
    clear, reset, destination release
    (`release_own_coldkey_swap_destination_reservation`, call 154), or at
    the execution block plus `ColdkeySwapReannouncementDelay`. A failed
    `swap_coldkey_announced` keeps its announcement.
  - Root `reset_coldkey_swap_keep_locked` (call 156) clears the
    announcement and dispute but keeps the coldkey restricted
    (`ColdkeySwapDisputes` = 0); since 501 it can only send
    `submit_encrypted` and remove its proxy announcements. A full
    `reset_coldkey_swap` or a root `sudo_as` swap releases it.
  - Proxy types `Validate` (19: weights, serving, `associate_evm_key`,
    `Commitments.set_commitment`) and `Weights` (20: weights calls only),
    granted by the hotkey (#3194). Neither admits value movement or
    wrappers.
  - `RealPaysFee` redirection follows up to three `proxy` levels with
    consent at every hop; a homogeneous proxy batch can be the last level.
  - New subnets register with `SubnetEmissionEnabled` true (also on a
    reused netuid). Existing subnets are untouched; root can still switch
    any subnet off.
  - A due Null epoch takes the block's single epoch slot first.
  - Fee-free wrappers (`proxy` and the Utility batches, `as_derivative`,
    `if_else`) are validated call by call in the pool: every proxy hop must
    be a zero-delay grant whose type admits the call (`InvalidRealAccount`
    otherwise), and every inner call faces its outer-call checks.
  - EVM: the dispatch precompile (`0x06`) refuses static frames, and it and
    the proxy precompile's `proxyCall` prepay gas per input byte and refuse
    input longer than the normal block length. An over-weight call spends
    only its own frame's remaining gas.
  - Not live: the first Validate proxy merge (#3041, `d8921c2e0`) and its
    follow-ups, reverted (`768c79ce3`) before 483 shipped, and still
    reverted at 486. The live
    `Validate` / `Weights` types are #3194. Also not live: the
    coldkey-keyed proxy merge on coldkey swap (`6b2d0e356`), replaced by
    `043f17768` and `c6bbc008c`, which leave proxies with the old coldkey.
    Also not live: benchmarked weights for `announce_coldkey_swap_v2`, the
    reservation release and `reset_coldkey_swap_keep_locked`. They dispatch
    with aliased weights from the existing coldkey-swap calls
    (`pallets/subtensor/src/weights.rs`).
  - The coldkey-swap items (`ColdkeySwapDestinationReservations`,
    `ColdkeySwapReservedDestination`, `ColdkeySwapV2PolicySnapshots`) are
    not read. `ColdkeySwapDisputes` uses block 0 as the recovery-lock
    marker; Atlas does not read it.
  - Resolved outside the corpus: `livedata/atlas_live.py`
    `SUBNET_PARAM_DEFAULTS` now records an absent `SubnetEmissionEnabled`
    key as `true`, matching the runtime's `DefaultTrue` (unchanged at
    600). Every live subnet has an explicit key (140 of 140 at finalized
    block 9752380).
- Carried from spec 482 and still live (not touched by the 483, 484 or
  486 diffs):
  - Yuma miner payouts apportion the accumulated miner budget in full by
    incentive (remainders in UID order).
  - The validator-share floor check compares in `u64` parts; the smallest
    accepted share is `root_baseline_share + 1`.
- Carried from spec 481 and still live:
  - Per-subnet emission weights: `SubnetEmissionWeights` holds
    `[burn, recycle, owner, validator, miner]` in `u64::MAX` parts, seeded
    at upgrade from each subnet's legacy owner-cut state
    (`migrate_seed_subnet_emission_weights`; default `[0, 0, 0.18, 0.41,
    0.41]`). The owner or root sets it with
    `sudo_set_subnet_emission_weights` (call 114): owner at most 33%
    (lease-created subnets at least 18%), validator at most 50%; burn,
    recycle and miner any share since 506 (burn plus recycle was capped at
    33% from 488 to 501, with a 33% miner floor). Owner changes are limited per subnet by
    `SubnetEmissionWeightsRateLimit` (default 360 blocks since 494, was
    50,400); the first change is free, root is exempt,
    dissolution clears the key. EVM subnet precompile
    `setSubnetEmissionWeights` / `getSubnetEmissionWeights`.
  - Root off the top: root is paid `min(V, r) x alpha_out` with
    `r = V0 x root_tao x TaoWeight / (root_tao x TaoWeight + alpha_issuance)`,
    `V0` the default validator share, recomputed every block. A set with
    `V <= r` fails (`ValidatorEmissionTooLowToPreserveRoot`). Consensus,
    dividend split, child/parent stake and the pool side use the global
    `TaoWeight`.
  - Legacy owner-cut setters (`sudo_set_subnet_owner_cut` call 28,
    `sudo_set_owner_cut_enabled` call 92, precompile `setOwnerCutEnabled`)
    return `Deprecated`. `SubnetOwnerCut` and `OwnerCutEnabled` stay in
    metadata unchanged in shape, but no emission path reads them.
  - The dissolution lock refund deducts accrued owner alpha
    (`SubnetOwnerCutAccrued`), not the owner's current share.
  - Not live: the per-subnet TAO-weight multiplier
    (`SubnetTaoWeightMultiplier`, `BaseValidatorEmissionShare`,
    `ValidatorEmissionBelowTaoWeightFloor`, `effective_tao_weight`) and
    spec 480's frozen per-subnet `SubnetTaoWeight`. Both were dropped
    before 481 shipped. `migrate_remove_subnet_tao_weight` clears any
    leftover `SubnetTaoWeight` keys. `sudo_set_subnet_emission_weights`
    has an interim weight envelope, not a benchmarked weight.
  - `SubnetEmissionWeights`, `SubnetCreatedViaLease` and
    `SubnetOwnerCutAccrued` are not read, so no subnet's live split is
    stated.
  - Open, outside the corpus: the mining screen
    (`fleet/atlas_fleet_mining.py`) still derives miner share from
    `SubnetOwnerCut` and `OwnerCutEnabled`. That is right only for subnets
    still on their seeded vector. Correcting it needs a
    `SubnetEmissionWeights` read and a `fleet/` change.
- Carried from spec 479 and still live:
  - Third-party staking-list growth opt-out:
    `set_reject_staking_hotkey_growth` (call 153) sets bit 1 of
    `AccountFlags` (off by default, moves no funds; follows a coldkey swap
    onto a fresh key, while a merge keeps the destination's flags).
    With it on, a stake transfer from another coldkey must land on a hotkey
    the receiver lists or owns (`AccountRejectsStakingHotkeyGrowth`). EVM
    staking precompile `setRejectStakingHotkeyGrowth(bool)` /
    `getRejectStakingHotkeyGrowth(bytes32)`. Caps unchanged: 256 entries for
    the coldkey's own actions, 128 through other accounts. Which coldkeys
    set the flag was not read.
  - Single-subnet hotkey swaps rename a delegator's entry when its old
    position exists nowhere else. A delegator that would need a second entry
    and is flagged or at the 128 cap keeps its stake, lock and auto-stake
    target on the old hotkey (`HotkeySwapStakeRetained`). On root, its
    earned basket shares stay claimable under the new hotkey through the new
    storage item `HotkeySwapBasketCredits`, which `claim_root` and coldkey
    swaps include within their bounds. The validator's own split is refused
    past 256 entries before the swap fee. All-subnets swaps still rename.
  - `StakingHotkeys` also keeps a hotkey that an `AutoStakeDestination`
    points at; setting an auto-stake destination and creating a hotkey are
    held to the 256-entry cap.
  - EVM: EIP-7702 authorization lists capped at 255 entries on every entry
    path, checked before signature recovery (`EVM.AuthorizationListTooLarge`);
    the EVM nonce survives balance-account reaping
    (`NoncePreservingAccountProvider`, new storage item `EVM.AccountNonces`).
  - Not live: the benchmarked `swap_hotkey_v2` weight. Dispatch keeps the
    shared `swap_hotkey` envelope until reference measurements exist, and
    `set_reject_staking_hotkey_growth` reuses the `set_reject_locked_alpha`
    weight.
  - `HotkeySwapBasketCredits` and `EVM.AccountNonces` are not read.
- Carried from spec 478 and still live:
  - `StakingHotkeys` repair (`3010d1099`, PR #3235):
    `migrate_restore_staking_hotkeys_v1` re-adds hotkeys with an `AlphaV2`
    row or a nonzero `BasketClaimed` watermark to the coldkey's list, at most
    64 rows per idle block, once the alpha conversion and
    `migrate_cleanup_staking_hotkeys` have finished. It moves no stake and
    keeps issuance. Its progress is a storage alias outside the metadata;
    whether it has finished was not read.
  - Stake-exit gas in the EVM staking precompile and the contracts chain
    extension (`41afc661d`, `900bd9e8f`, PR #3233): the `StakingHotkeys`
    walk is reserved for the signer's current list plus one (capped at the
    declared bound) plus one sizing read, per envelope slot for
    `unstake_all*`. Signed extrinsic weights still reserve the walk at the
    cap. Since spec 486 the chain extension's stake-availability query
    also charges for the walk.
- Carried from spec 477 and still live: the subnet owner or root sets
  `min_difficulty` (call 4) and `difficulty` (call 24) under the admin
  window and per-parameter owner rate limits; the `Owner` proxy admits them
  and the PoW toggle; root can override the owner cooldown; netuid 0 stays
  root-only. The `claim_root_with_hotkey` admission ceiling is 258 units on
  every network since spec 495.
- Carried from specs 474 and 475 and still live:
  - Per-subnet epoch consensus (`SubnetEpochConsensus`, Yuma default,
    owner/root `sudo_set_epoch_consensus` call 111). Null mode: one permit
    for the largest-stake hotkey, miner incentive from its weight row,
    stake-proportional dividends, no bonds, 2,500-UID cap (per subnet at
    any mechanism count since 495, with the weight row capped at 2,500
    divided by the mechanism count), bounded
    pruning via `sudo_trim_null_uids_batch` (call 112, 64 UIDs per call).
    Which subnets run Null was not read.
  - Owner-enabled fee-free PoW registration (`pow_register`, call 152;
    `NetworkPowRegistrationAllowed` default off) with its own difficulty
    price. Owners toggle burn and PoW registration independently; not both
    off.
  - Childkey fan-in capped at 100 parents per child per subnet; longer
    existing lists are kept but cannot grow.
  - Basket trade minimum is root-settable: `BasketMinTradeTao`
    (`sudo_set_basket_min_trade_tao`, call 113, code default 0.5 TAO).
    Not part of the knob read, so its live value is not stated.
  - Not live: the 4K-UID Null cap (`d1c250341`), replaced by the
    2,500-UID cap (`8fc43030a`) before 474 shipped.
- Carried from spec 473 and still live: queued subnet registrations prepay
  into a per-entry escrow (`NetworkRegistrationEscrow`) refunded on failed
  settlement (`NetworkRegistrationCancelled`); a new pool holds exactly
  the TAO paid; EIP-2537 BLS12-381 precompiles at `0x0b` to `0x11`;
  `StakingHotkeys` entries are kept until a pair's last alpha key and
  basket watermark are gone (`migrate_cleanup_staking_hotkeys_v3`).
- `SubnetLimit` is **160** (explicit) at finalized block 9752380; root
  set it from 128 by sudo at block 9570424 (2026-11-23), and the code
  default is 128.
- Emission bar is **rank-pinned**: `EmissionBarRank` explicit at **48**
  (code default 32), `EmissionBarQuantile` 0.75 explicit and inert,
  `EmissionGateExponent` unset (default 3), at finalized block 9752380.
  Shares are the gated EMA price alone since 506 (no miner-burn factor),
  as long as the spec 600 flow gate and maturity discount stay off (their
  code defaults; not read).
- `SubnetEmissionEnabled` is live. 140 keys for 140 subnets at finalized
  block 9752380; **35, 95 and 104 off** (82, 103 and 110 on).
- `set_root_weights` is **retired** (`migrate_remove_root_weights`, spec
  469): `Weights[ROOT]` cleared, `RootWeightSettingEnabled` and
  `RootWeightsCap` removed. Dividends accumulate in place.
- `BasketConcentrationCap` is **7865** (explicit, about 12% of fund NAV;
  code default 4096 = 1/16). It caps basket-trade buys (`swap_basket` and each `swap_basket_many` leg).
  Basket-trade sells of subnet alpha are capped by the fund's
  inflation-matched sell allowance since 506 (not read).
- `BasketTradingEnabled` is **true** (explicit). It gates `swap_basket` and
  `swap_basket_many`, the only ways fund composition changes. A hotkey can
  still be frozen.
- `swap_basket_many` (call index 151) is live: 1 to 64 atomic legs, one
  dividend flush and one valuation, every `swap_basket` check per leg.
  The per-leg price band, its reference and the refill period are
  root-settable storage since 494 (defaults 200 bps, strictest of both
  moving prices and spot, 7200 blocks; not read).
- Basket trade minimum: each leg's sell proceeds must be at least
  max(`DefaultMinStake`, `BasketMinTradeTao`). Transaction validation
  rejects a smaller leg before inclusion, including inside Utility
  batches, `as_derivative`, `if_else`, and Proxy calls.
- The legacy `Alpha`, `TotalHotkeyShares` and `AlphaMapLastKey` storage
  items are gone from metadata (`migrate_alpha_v2_and_unstake_dust_v1`);
  stake shares live in `AlphaV2` / `TotalHotkeySharesV2`, the only items
  the runtime reads since 490.
- Subnet registration rules at finalized block 9752380:
  `NetworkImmunityPeriod` **432,000** (60 days),
  `NetworkLockReductionInterval` **28,800** (4 days), `NetworkRateLimit`
  **10,800** (1.5 days), all explicit. Root set the first two on
  2026-10-14 with no runtime upgrade (the subtensor announcement gives the
  old values as 120 and 16 days), lowered the lock reduction interval
  again from 8 days between the 2026-11-07 and 2026-11-11 reads, and
  lowered the rate limit from 14,400 between the 2026-11-11 and
  2026-11-24 reads. `NetworkMinLockCost` (1 TAO) and
  `NetworkLastLockCost` (884.38 TAO) are not in the knob read; those values
  are from a one-off read at finalized block 9,278,789 on 2026-10-14.
- Claim dust floors are unset on chain at finalized block 9752380. Code
  defaults apply: row floor min(1 TAO, 10 bps of anchored NAV); slice
  floor 0.0001 TAO. Cash-first claims are not live.

[../supersession-markers.json](../supersession-markers.json) is empty,
reviewed at the spec 600 re-sync. The claims spec 600 made stale were
rewritten in place: root registration "recycles its burn out of total
issuance" (now the `RemovalMode` switch, set to `Burn` at the upgrade);
the bar setters' q and h ranges (no longer checked); the flow code path
described as wholly dead (a credited-flow gate now exists, off by
default); lending position calls as `Any`-only (the `Lending` proxy type
also admits them); and the live readings (spec, block, 140 subnets in the
switch map). No stale unit remains, so no marker is needed. Add a marker
if a corpus claim goes stale before the next re-sync.

## Re-sync procedure

The runtime upgrade job (`upgrade/atlas_upgrade.py`) runs this procedure
automatically when the live runtime spec changes (see
`docs/runtime-upgrade.md`). The model edits the files in steps 2 to 5; the
job runs every other step and every gate. A manual refresh follows the
same order:

1. Confirm the tracked clone's `spec_version` is at least the live spec.
   If the clone lags, stop. Do not rewrite from a lagging tree. The job
   records this as `waiting` and checks again each run.
2. Read the spec-bump commits in the clone. State only mechanics that are
   still in the live spec. A path that was added and then dropped before
   the spec shipped is not live.
3. Re-read every live knob the corpus states, at one finalized block, and
   cite that block (`python3 livedata/atlas_live.py read-knobs`). Code
   defaults are not live values.
4. Edit the three files so they state current chain facts, not history.
   Update this file's dates, the "Grounded at" line, and the live facts.
   Update the live-chain entry in `docs/decisions.md`.
5. Review `supersession-markers.json`.
6. Regenerate `hashes.json` (sha256 per file, newline-normalized LF;
   update `sync_date`, `coverage_date`, and `grounded_spec`). The job does
   this itself after checking that the "Grounded at" line is the live spec.
7. Run every `*/tests` suite and `python3 livedata/atlas_probe.py check`.
8. Ingest: `python3 knowledge/atlas_kb.py ingest`, and check the report.
9. Commit as vanlabs-dev and push to `main`. Do not force-push. Do not use
   the subnt deploy key.
10. Activate only after the push lands: `activate --run <run>`.

This directory is the only corpus source. Nothing is synced from the
closed IntoOps copy (ATLAS-KB-007 closed as not-applicable).
