# Fact-Check Patterns

Scan the article for these patterns before saving. If any ERROR patterns match, save as draft regardless of auto-publish threshold.

## CRITICAL: SOURCE VERIFICATION (before anything else)

### 0. Unverified mechanism claims
Pattern: Any description of how miners/validators work that was NOT read directly from the subnet's actual main repository README or official docs.

**Check**: For every "miners do X" or "validators do Y" statement, can you point to the exact source line? If not, it's speculation.

**Common failure**: On-chain `github` field may point to a secondary repo (e.g. a competition or fork), not the main subnet code. Always verify the repo you're reading IS the subnet's primary codebase.

Fix: Replace with what the source actually says, or write "details of the mechanism are not publicly documented" if no source exists.

## Known wrong claims

### 1. Emissions described as single-token
Patterns: "emissions paid in tao", "earning tao from emissions", "tao emissions distributed to miners/validators", "receives tao as emissions", "emissions in tao" (but NOT "tao flow"), "emissions paid only in alpha", "emissions are only alpha"

Fix: Both TAO and alpha are injected into the pool each block. At tempo, alpha is distributed to participants by the subnet's emission weight vector (owner/validators/miners, 18/41/41 by default), and the injected TAO backs the pool reserve. Do not describe emissions as only one token.

### 2. Outdated emission rate
Pattern: "7,200 tao" or "7200 tao" when NOT preceded by "from" or "dropped from"

Fix: Current daily emission is ~3,600 TAO (0.5 TAO/block) after the first halving. Halvings are supply-triggered, not calendar-based, so avoid asserting a fixed halving date.

### 3. Outdated emission model
Patterns: "emissions based on net tao flows", "taoflow determines/drives emissions", "flow-based emissions", "net staking flows determine emissions" (when NOT describing Taoflow as the historical November 2025 to June 2026 model)

Fix: As of June 2026, emissions are PRICE-based again (subtensor v3.4.6-421), and the price model itself has since evolved: root_prop was removed from the share on 2026-07-16 (spec 432), an emission gate was added on 2026-07-27 (spec 440), the gate's bar became rank-pinned on 2026-08-03 (spec 441), and the (1 - miner_burn) factor was dropped at spec 506. The CURRENT share is the EMA price alone, normalized across the chain's emit-to set (every non-root subnet with a first emission block, `SubtokenEnabled` and registration allowed); a subnet with `SubnetEmissionEnabled` false stays in that set through the gate and is zeroed only afterwards. The share is then passed through a Hill gate that collapses below-bar (low-demand) subnets toward zero and redistributes to above-bar subnets. Taoflow (flow-based) applied only from November 2025 to June 2026. A correct price-based description must NOT be flagged. Spec 600 added an optional credited-flow gate that re-weights the price-based shares by flow rank; it was written off at the upgrade, only root turns it on, and it is not in the knob read, so do not describe emissions as flow-gated without a chain read, and do not call it a return of Taoflow.

### 3a. Outdated price-based formula (root_prop in the share, or no gate)
Patterns: "root_prop x EMA price", "root proportion weights/determines emission share", any CURRENT-tense share formula that includes root_prop, or any claim that every subnet with demand earns a proportional share (ignoring the gate).

Fix: Since 2026-07-16 (spec 432) root_prop does NOT weight emission share (it still caps alpha injection and splits root dividends). Since 2026-07-27 (spec 440) the normalized share additionally passes through the emission gate: gate(s) = s^h / (s^h + theta^h), where theta (the bar) is recomputed every 360 blocks. Since 2026-08-03 (spec 441) the bar is selected by RANK PIN, not by q-mass: EmissionBarRank (N) pins theta to the Nth-largest positive demand share, and EmissionBarQuantile is inert while N > 0 (see 7d). The code default is N = 32; h defaults to 3. All three are sudo-settable and have already moved live (q was observed at 0.75 on 2026-07-28, before rank pinning made it inert, and N is explicit at 48 at finalized block 9,752,380), so never state a current value without a chain read. Since spec 600 the setters no longer bound q or h. Below-bar subnets' emission collapses toward zero; above-bar subnets receive more than their raw demand share.

### 3b. Mechanic applied to the wrong emission era (temporal misattribution)
Pattern: any past-tense claim ("was", "were", "historically", "used to", "before the change", "has always") that applies a mechanic from a different era than the one in effect then. Most common: stating or implying that miner_burn affected a subnet's emission share BEFORE June 2026 (e.g. "burning was costing them emission share", "miner_burn has always cut the network share"), or that it still does AFTER the spec 506 upgrade (December 2026).

**Check**: For any past-tense claim about a mechanic, confirm the mechanic existed in the emission model active during that period. The eras: original dTAO price-based (February 2025 to November 2025); Taoflow net-flows (November 2025 to June 2026); price-based with root_prop weighting (June 2026, spec 421, to 2026-07-16, spec 432); ungated price x (1 - miner_burn) (2026-07-16 to 2026-07-27); gated with a q-mass bar (2026-07-27, spec 440, to 2026-08-03); gated with a rank-pinned bar (2026-08-03, spec 441, onward), with (1 - miner_burn) until the spec 506 upgrade and the EMA price alone since. The (1 - miner_burn) coupling exists ONLY from June 2026 to the 506 upgrade: under Taoflow emission share was set by net TAO flows, under the original dTAO the ground truth does not establish a coupling, and since 506 `MinerBurned` is observational only. root_prop weighted the share ONLY June 2026 to 2026-07-16. The emission gate exists ONLY from 2026-07-27.

Fix: Use the model in effect THEN. Under Taoflow burning did not touch emission share; from June 2026 to the 506 upgrade it was self-taxing via (1 - miner_burn); on the current chain it again does not touch emission share. If unsure which era a past event sits in, drop the historical claim. Never apply a current mechanic (gate, root_prop removal) retroactively, and never apply the retired miner_burn coupling to the current chain.

### 4. Root validators voting on emissions
Pattern: "root validators vote/voting/decide/determine emissions"

Fix: Root validator voting was replaced by dTAO in February 2025. Emissions are now gated price-based: the EMA price, normalized across the chain's emit-to set (every non-root subnet with a first emission block, `SubtokenEnabled` and registration allowed); a subnet with `SubnetEmissionEnabled` false stays in that set through the gate and is zeroed only afterwards. The share is then passed through the emission gate.

### 4a. Zero TAO attributed to the emission-gate bar alone
Pattern: a subnet with real demand (nonzero moving price, nonzero demand share) earning no TAO is explained only by the emission-gate bar, theta, "below the bar", or "gated emission collapsed", with no mention of the pool-side emission switch / `SubnetEmissionEnabled`.

**Check**: the bar is a continuous Hill function of demand share. The pool-side emission switch is a binary root-settable per-netuid bool. The chain draws the bar first, then zeroes TAO for subnets whose switch is off and redistributes that TAO to the rest. Alpha distribution continues either way. A subnet can sit above the bar and still earn no TAO.

Fix: name the pool-side emission switch (`SubnetEmissionEnabled`). Live off set (2026-12-19, spec 600, finalized block 9,752,380): **netuids 35, 95 and 104**; the other 137 of 140 subnets are on. Of netuids 82 and 103, off at the 2026-10-27 read, both are on, and SN110 is on too. Root changes the switch with no runtime upgrade, so read it before naming any subnet as off. New subnets register with the switch on, so do not assume a new subnet is switched off. Do not answer with the bar alone. Positive demand share does not imply the subnet earns TAO.

### 5. Validators mine
Pattern: "validators mine/mining/produce work"

Fix: Validators evaluate and set weights. They do not mine.

### 6. TAO burned when staking
Pattern: "tao burned/burns when/during/by staking"

Fix: TAO goes into the AMM pool when staking (it is not destroyed). On a non-root subnet, the TAO paid to register a UID or create a subnet also enters the subnet pool; only root (netuid 0) registration takes its TAO out of circulation, through the global TAO removal switch (`RemovalMode`).

### 7. Chain buys confused with emissions
Patterns: "emission buy.*0%", "zero emission", "0% emission", "no emission" when referring to chain_buys or emission_buy_pct

Fix: "Chain buys" (emission_chain_buys_percent / emission_buy_pct) measures what percentage of a subnet's emissions are being market-bought through the AMM. This is NOT the subnet's emission share. A subnet can have high emissions (emission_pct) and 0% chain buys simultaneously. NEVER flag low/zero chain buys as a risk. Low chain buys can indicate the subnet is performing well enough that organic staking demand covers growth without needing emission-funded buying. Always use the term "chain buys" or "chain buy rate" when referencing this metric, never just "emission" which implies the subnet's emission share.

### 7b. Locking or conviction described as boosting emissions
Pattern: "locking ... boosts/increases ... emissions", "conviction ... earns more", "locked stake ... higher rewards/weight"

Fix: Locking stake (conviction) does NOT change emissions or rewards. Canon: "Locking stake does not change the amount of emissions you receive." It is a commitment signal only; locked alpha earns normal staking rewards.

### 7c. Miner burn confused with chain buys or emission share
Pattern: treating "miner burn" / emission_miner_burn as the same thing as chain buys, or as the subnet's emission share.

Fix: miner_burn is a THIRD distinct metric: the proportion (0..1) of a subnet's miner emission withheld from miners in a tempo (incentive aimed at subnet-owner hotkeys, recycled or burned, never credited to the owner), counted whether recycled or burned. Since spec 506 the emission share has no (1 - miner_burn) term, so miner_burn no longer scales the subnet's emission share (it did from June 2026 until the 506 upgrade). It is NOT chain buys and NOT emission share. Keep all three terms distinct. On chain it is `MinerBurned` (per netuid, a 0..1 fraction, written each epoch). Atlas tools report it as a PERCENT: `atlas-live` `emission_miner_burn` is 0-100 (`emission_miner_burn_unit` `percent_0_100`) and the fleet mining board's `miner_burn_pct` is 0-100. A tool value of 57.6 is 0.576 on chain. Never mix the two scales in one answer.

### 7d. Emission gate bar described as a q-mass quantile
Pattern: "the bar is the share at which cumulative demand crosses q", "subnets above the bar carry 75% of demand", or quoting EmissionBarQuantile as the thing that sets the bar.

Fix: OUTDATED as of spec 441 (live 2026-08-03). The bar is selected by EmissionBarRank (N): when N > 0 theta is pinned to the Nth-largest positive demand share and the quantile is INERT. Q-mass is only the N = 0 fallback. Rank mode is currently active (N explicit at 48 on chain at finalized block 9,752,380, 2026-12-19; the code default is 32). Never state a live N, q, or h without a chain read, and never quote a live q as if it set the bar.

### 7e. Bar crossing reported as a demand movement
Pattern: "subnet X's demand rose above the bar" when what actually happened is that the bar moved.

Fix: a rank-pinned bar IS a demand share, so it moves on its own as the distribution shifts, and a subnet can change side with a completely stationary share. Compare the bar to its previous value before attributing a crossing to the subnet. Worked example: the spec-441 bar reset on 2026-08-03 dropped theta about 14.5% in one poll and pushed subnets 49, 67, 79 and 81 above the bar without their shares moving.

### 7f. Root Reborn curation described as live, or a validator described as setting root weights
Pattern: "curation is on/live/enabled", "`RootWeightSettingEnabled` is true", "validators set root weights", "validator X steers root dividends with `set_root_weights`", or "the cap is `RootWeightsCap`".

Fix: Spec 469 retired `set_root_weights`, cleared `Weights[ROOT]`, and removed the `RootWeightSettingEnabled` switch (upstream migration `migrate_remove_root_weights`). Root dividends accumulate in place, and a fund's composition changes only through basket trades: `swap_basket` (one leg) or `swap_basket_many` (1 to 64 atomic legs), both gated by `BasketTradingEnabled` (explicit true). The cap is `BasketConcentrationCap` (7865, about 12% of fund NAV, explicit at finalized block 9,752,380; the 4096 = 1/16 code default is not the live value) and it checks basket-trade buys only, per leg. Since spec 506 a sell of a subnet's alpha out of a fund is also capped by the fund's inflation-matched sell allowance (`BasketSellAllowanceExceeded`). Do not describe a validator as curating with a weight vector. Only root-registered hotkeys earn root dividends (the remainder is recycled); root unstakes sit behind a hold interval; calls 122/123 are retired.

### 7g. Multi-leg basket rebalance described as non-atomic or unavailable
Pattern: "a validator must submit one `swap_basket` per leg", "a rebalance can fail halfway and leave the fund part-traded", "up to 128 legs", a multi-leg rebalance that skips the per-trade guardrails, or a basket trade of any size above the staking minimum described as accepted.

Fix: `swap_basket_many` (call index 151) runs 1 to 64 legs in one call. It flushes queued dividends and values the fund once, then applies every `swap_basket` check to each leg (gates, ownership, trade minimum, the fund's sell allowance for the origin subnet, the root-settable price band (2% from the strictest of both moving prices and spot by code default), turnover budget, liquidity cap, concentration cap, `min_amount_out`). One failed leg rolls back every leg, but the dividend flush stays settled. The `BasketTrading` proxy admits both trade calls. Every leg must sell for at least max(`DefaultMinStake`, `BasketMinTradeTao`); transaction validation rejects a smaller leg before inclusion, including one nested in a Utility batch or Proxy call. `BasketMinTradeTao` is root-settable with a 0.5 TAO code default, so never quote a live minimum without a chain read.

### 7h. Legacy `Alpha` storage described as current
Pattern: telling a reader to query `SubtensorModule.Alpha` or `TotalHotkeyShares` for a stake position, or describing those items as live storage.

Fix: those items, and `AlphaMapLastKey`, are not in the runtime metadata. Stake shares are stored in `AlphaV2` and `TotalHotkeySharesV2`, and the runtime's stake accounting reads only those, so a leftover legacy row counts for nothing. Use a stake runtime API or the V2 items.

### 7i. Queued subnet registration described as a balance lock, or a failed one as lost funds
Pattern: "a queued registration locks/freezes the coldkey's TAO", "the burn cost is taken from the coldkey when the slot opens", "a failed queued registration keeps the deposit", or "a new subnet's pool is seeded with at least the minimum lock cost".

Fix: a queued registration prepays the full price into its own escrow account (`NetworkRegistrationEscrow`) at queue time. Settlement pays the subnet from that escrow. A settlement that fails for any reason other than the subnet limit refunds the escrow, drops the entry, and emits `NetworkRegistrationCancelled`; no subnet is created. Every registration must pay the full price and keep the coldkey above the existential deposit. The new pool's TAO is exactly what was paid, with no top-up to the minimum lock.

### 7j. Every subnet described as running Yuma
Pattern: "all subnets use Yuma Consensus", "the top 64 validators on subnet X", "consensus clipping/bonds on subnet X", or a single validator permit, absent bonds, or one weight-setting validator on a subnet described as a fault or centralization failure, with no check of the subnet's epoch consensus.

Fix: each subnet runs Yuma (default) or Null (`SubnetEpochConsensus`, chosen by the owner or root through `sudo_set_epoch_consensus`). Under Null, the single largest-stake hotkey holds the only permit and is the only key that can set weights; miner incentive follows its weights alone; dividends go to every staked UID in proportion to stake; there are no bonds or consensus clipping. A Null subnet may hold up to 2,500 UIDs at any mechanism count, and its weight rows are capped at 2,500 divided by the mechanism count entries (`TooManyWeightsForNullMechanism`). The tempo and the subnet's emission weight vector are the same in both modes. Do not name a subnet's mode without a chain read.

### 7k. PoW registration described as gone, or as universal, or its difficulty as root-only
Pattern: "registration always burns TAO", "proof-of-work registration was removed", "anyone can register by PoW on any subnet", or "only root/governance can set a subnet's (minimum) PoW difficulty".

Fix: `pow_register` (call index 152) registers a hotkey with no TAO burn and no fee, but only on subnets whose owner enabled PoW (`NetworkPowRegistrationAllowed`, off by default). The proof binds the subnet, a work block at most 5 blocks old, the hotkey and the coldkey. PoW has its own difficulty price, separate from the burn price. The subnet owner or root sets `min_difficulty` (call index 4), `difficulty` (call index 24) and `max_difficulty`; owner changes respect the admin window and a per-parameter owner rate limit, and can go through an `Owner` proxy. Only netuid 0 keeps difficulty root-only. An owner cannot turn both routes off. Root is burn-only. Check the subnet before saying PoW is available.

### 7l. `StakingHotkeys` treated as a complete stake inventory
Pattern: "coldkey X has no stake with hotkey Y because Y is not in its `StakingHotkeys`", or a coldkey's staking list used as the full set of its positions.

Fix: some lists lost entries before the current retention rule. A bounded idle-block repair (`migrate_restore_staking_hotkeys_v1`) re-adds hotkeys that have an `AlphaV2` row or a nonzero `BasketClaimed` watermark, but whether it has finished was not read. Establish a position from `AlphaV2` or a stake runtime API, not from the list. A listed hotkey is not proof of a meaningful stake either: zero and fractional shares keep the entry, and so does an auto-stake destination.

### 7m. Hotkey swap described as moving every delegator, or stake transfers as always accepted
Pattern: "after the swap all stake sits on the new hotkey", "delegators' stake left on the old hotkey means the swap failed", "the validator stranded its delegators", or "anyone can send stake to any coldkey".

Fix: an all-subnets hotkey swap renames every delegator's entry. A single-subnet swap renames an entry when the delegator's stake under the old hotkey exists nowhere else; when following would need a second staking-list entry and the delegator has the growth opt-out on (`set_reject_staking_hotkey_growth`, call index 153) or is at the 128-entry third-party cap, its stake on that subnet stays on the old hotkey with its lock and auto-stake target, and the chain emits `HotkeySwapStakeRetained`. That is the protocol protecting the delegator, not a fault. A receiver with the opt-out on accepts stake transfers only onto hotkeys it already lists or owns (`AccountRejectsStakingHotkeyGrowth` otherwise). Whether a coldkey has the flag on needs a chain read.

### 7n. Emission split described as fixed, or root's cut as owner-controlled
Patterns: "the split is fixed at 18/41/41", "every subnet pays miners 41%", "the protocol fixes the owner cut at 18%", "owners cannot change the split", a specific subnet's owner/validator/miner share stated without a chain read, "the owner lowered the validator share so root stakers earn less", "`OwnerCutEnabled` is false so the owner earns nothing", or "this subnet has its own TAO weight".

Fix: since spec 481 each non-root subnet has an emission weight vector `[burn, recycle, owner, validator, miner]` (`SubnetEmissionWeights`), seeded at 0/0/18/41/41 and set by the owner or root through `sudo_set_subnet_emission_weights` (call index 114): owner 0 to 33% (lease-created subnets at least 18%), validator at most 50%, burn, recycle and miner any share (no burn/recycle ceiling and no miner floor since spec 506; burn and recycle destroy alpha and do not change emission share), owner changes rate-limited by the root-settable `SubnetEmissionWeightsRateLimit` (code default 360 blocks).

The owner or root can also carve out up to 16 gamma shares (at most 10% each, to root-whitelisted subnets) with `sudo_set_subnet_emission_weights_v2` (call index 120); the five slots and the shares sum to one. Root is paid `min(V, r)` of emission off the top of the validator slot, where `r` is root's baseline share computed with the default 41% validator share and the global `TaoWeight`. Lowering the validator share takes the difference from alpha validators, not from root, and a change that leaves alpha validators nothing at that block is rejected (`ValidatorEmissionTooLowToPreserveRoot`). The legacy `SubnetOwnerCut` / `OwnerCutEnabled` setters fail with `Deprecated` and no emission path reads those items. There is one global `TaoWeight`. Atlas does not read the vectors: never state a subnet's live split without a chain read.

### 7o. Coldkey swap described as needing a fresh destination, or a merged swap as a fault
Patterns: "the new coldkey must be unused", "you cannot swap into a coldkey that already has stake", "the swap failed with `ColdKeyAlreadyAssociated`", "the swap overwrote the destination's settings", "stake from two coldkeys was mixed by mistake", "the destination's opt-outs were reset by the swap", "a coldkey swap must be announced first and wait out a delay", or "the coldkey changed with no announcement, so it was compromised".

Fix: a coldkey swap can merge into an already-used coldkey. Shares on the same `(hotkey, netuid)` and basket watermarks add together, and the staking lists merge. The destination keeps its identity, its `AccountFlags` (when it is in use or has flags set), its decaying-lock choices and any auto-stake destination it set. The source's auto-stake setting moves only to a blank destination. Proxy grants and `RealPaysFee` consents stay with the old coldkey. A swap is still refused when the destination is a hotkey (`NewColdKeyIsHotkey`), the basket escrow (`CannotUseSystemAccount`) or holds an active lock (`ActiveLockExists`). It is also refused when the destination's staking-list growth opt-out would be breached (`AccountRejectsStakingHotkeyGrowth`), when the swap would bring an active lock onto a subnet where the destination set a different perpetual-or-decaying choice (`AccountRejectsLockedAlpha`), when the combined work exceeds one call (`ColdkeySwapTooHeavy`), or when the two coldkeys would hold more than 64 gamma deposits on one subnet (`TooManyGammaDeposits`). The destination's locked-alpha opt-out alone does not block a swap. A swap moves gamma balances along with gamma deposits.

A coldkey swap runs at once: the coldkey signs `swap_coldkey` (call index 200) and pays the 0.1 TAO key-swap cost, with no announcement or delay. New announcements are closed (`announce_coldkey_swap` and `announce_coldkey_swap_v2` fail with `Deprecated`); an announcement made before they closed can still execute, be disputed or be cleared, and keeps its destination reservation until then (`ColdkeySwapDestinationReserved`). A coldkey that root reset with `reset_coldkey_swap_keep_locked` can only send `submit_encrypted` transactions and remove its own proxy announcements until root fully resets it; that restriction is a recovery lock, not a fault.

### 7p. Weight setting described as needing the hotkey or a broad proxy
Patterns: "the operator holds the validator's hotkey", "weights can only be delegated through an `Any` / `NonTransfer` proxy", "a weights proxy can move the validator's stake", or "weights signed by another account prove the hotkey was shared".

Fix: a validator hotkey can grant a `Weights` proxy (type index 20: set, commit, reveal, timelocked, per-mechanism and batched weights calls only) or a `Validate` proxy (type index 19: those calls plus `serve_axon`, `serve_axon_tls`, `serve_prometheus`, `associate_evm_key` and `Commitments.set_commitment`). The hotkey is the real account and signs the grant. Neither type admits stake, transfers, registration, key swaps, take or child-key changes, or wrapper calls, so neither can move or lock value. A validator can also name one weight delegate per subnet mechanism (`set_mech_weight_delegate`, call index 170, signed by the hotkey itself or through an `Any` proxy; neither `Weights` nor `Validate` admits it); the delegate signs the `*_for` weights calls (171 to 174) and pays their fee, and every check runs against the validator. A hotkey swap or deregistration ends those grants, and a hotkey swap also discards the old hotkey's pending hash weight commits, so the validator recommits with the new hotkey. Who holds a proxy grant or a delegation needs a chain read.

### 7q. A subnet in the reporting APIs described as live
Patterns: "subnet X is still running" or "subnet X still has N TAO staked" drawn only from a metagraph, dynamic-info, neuron or stake-info runtime API (or a mirror built on them) for a subnet that has been deregistered, or "the stakers' alpha is stuck / was not paid out" because a dissolving subnet still lists stake.

Fix: a dissolved subnet stays in the reporting runtime APIs until its background cleanup finishes (`SubnetState` `PendingDissolution` or `Dissolving`). It no longer operates: `NetworksAdded` is cleared at dissolution. During cleanup each hotkey's stake drops to zero as that hotkey is paid out, and no stake is reported as available. Listed stake on a dissolving subnet is pending settlement, not lost or stuck. Check whether the subnet was deregistered before treating its API rows as a live subnet.

### 7r. Gamma described as a tradeable token, or as live on a subnet without a read
Patterns: "buy/sell gamma", "gamma can be redeemed/unstaked for TAO", "minting gamma burns TAO", "the service/spender spends the customer's deposit", "a `GammaSpend` proxy", "gamma cannot be sent to another coldkey", "gamma sent to my coldkey can be spent right away", "subnet X accepts gamma" or "gamma is live" with no chain read, or a subnet's burn/recycle emission slot described as `miner_burn`.

Fix: gamma is a dollar-valued service credit. `mint_gamma` buys a subnet's alpha with TAO through the pool (the TAO enters the pool) and burns the alpha; `mint_gamma_with_stake` burns staked alpha. Mints credit a deposit owned by a coldkey, and the gamma is spent (burned) by the deposit's own hotkey, which signs a fee-free `spend_gamma` at a service listed on the subnet; the chain totals it in `GammaSpent` and the service credits the customer from that total. A deposit has no spender, and the `GammaSpend` proxy type admits no call. Nothing converts gamma back to TAO or alpha.

Gamma does move between coldkeys: `transfer_gamma` (call index 177, also allowed to a `Transfer` proxy) sends it to another coldkey's gamma balance, or to its deposit at a named hotkey. A balance (`GammaBalances`) is spendable by no key until its coldkey moves it into a deposit with `deposit_gamma` (175); `withdraw_gamma` (176) moves it back. A move or hotkey swap never puts gamma under a looser daily spend cap than its deposit had. Holding or receiving gamma is not proof that the subnet has minting switched on: transfers work with minting off.

A subnet's gamma shares of its emission (paid to root-whitelisted targets) also sell its alpha and buy and burn the target's alpha at each epoch, crediting gamma to the paying subnet owner (a deposit opened that way has no daily spend cap, so the owner hotkey can spend it at once); that is not a chain buy and not `miner_burn`. Minting needs both `GammaEnabled` and the subnet's `SubnetGammaEnabled`, both off by code default and not in the knob read, so never say a subnet accepts gamma, or pays or receives gamma shares, without a chain read. Separately, the emission vector's burn and recycle slots (any share since spec 506) are not `miner_burn`, and neither they nor `miner_burn` cut emission share.

### 7s. A paused root-dividend deposit described as lost dividends
Patterns: "`BasketDepositPending` means the dividends are gone", "the validator is withholding root dividends", or "a claim failed so the staker lost its share".

Fix: a queued root dividend batch is deposited only when its price impact against fast moving prices fits the budget (out-of-band holdings may move fund NAV at most 0.1%; incoming credits and the mint ratio at most 2%). Until then the chain keeps the earned alpha per unit of root stake for the stakers who earned it, and basket trades, basket stakes, claims and root stake changes on that hotkey can fail with `BasketDepositPending`. That is a fair-pricing pause, not a loss and not a decision by the validator.

### 7t. Basket trade band, emission-split rate limit or emission bar rank quoted as a fixed constant
Patterns: "basket trades must fill within 2%", "the turnover bucket refills daily", "an owner can change the emission split once a week", "the bar is the 32nd-largest share", or "a new subnet can register every 2 days", stated as protocol constants.

Fix: these are root-settable storage values. The basket trade band (`BasketTradeMaxSlippageBps`, code default 200 bps), its price reference (`BasketTradePriceReferenceMode`, default the strictest of both moving prices and spot; `SpotOnly` drops the moving-price anchors) and the refill period (`BasketTradeRefillBlocks`, default 7,200 blocks) are not in the knob read, and neither is the owner rate limit on emission-split changes (`SubnetEmissionWeightsRateLimit`, code default 360 blocks): quote a default as a default, not as the live value. Read at finalized block 9,752,380 (2026-12-19): `EmissionBarRank` is explicit at 48, so the bar is the 48th-largest positive demand share, and `NetworkRateLimit` is 10,800 blocks (1.5 days between subnet registrations). Root changes all of these with no runtime upgrade.

### 7u. A paid commitment described as destroyed TAO, or a commitment as always free
Patterns: "posting a commitment burns TAO", "commitments are free on every subnet", "the hotkey pays for its commitment", or "subnet X charges for commitments" with no chain read.

Fix: a coldkey publishes a commitment for a hotkey it owns on one `(netuid, mechanism, channel)` with `Commitments.set_commitment_to` (call index 3). A channel's burn is off unless the subnet owner or root configured it (`AdminUtils` calls 123 to 127); the price rises with each paid commit and decays toward its minimum. The coldkey pays, not the hotkey. The payment follows the UID-registration path: the TAO enters the subnet pool and the alpha it buys is removed from the subnet's alpha supply, so no TAO is destroyed. The legacy free `Commitments.set_commitment` still exists, except on a subnet whose mechanism 0, channel 0 has burn enabled. Atlas does not read burn settings: never say a subnet charges, or quote a price, without a chain read.

### 7v. A hotkey leaving a coldkey described as a swap, a takeover or a lost key
Patterns: "the team's hotkey was taken over", "the coldkey lost its hotkey", or "the hotkey must have been swapped" drawn only from a hotkey no longer appearing under a coldkey (`Owner`, `OwnedHotkeys`).

Fix: the owning coldkey can release a hotkey with `disassociate_hotkey` (call index 178; among proxy types only `Any` admits it), after which any coldkey can associate it. The chain refuses (`HotkeyStillInUse`) while the hotkey still has stake, a UID or queued subnet registration, children, take, root or basket state, an auto-stake route, swap lineage, voting power, a lease payout, an owner-hotkey role, a gamma deposit, a service, collateral or a lock, so a released hotkey held nothing. A pending child-key change naming it as a child, scheduled before the release, is dropped. Check for a `HotkeyDisassociated` event before describing a takeover.

### 7w. Lending described as open, or a subnet's pool moves read as lending, without a chain read
Patterns: "you can short subnet X on chain", "lending is live on Finney", "longs are draining subnet X's pool", or a short/long position named with no chain read.

Fix: the `Lending` pallet (shorts, longs and buying longs on subnet pools) is in the spec 600 runtime, but each kind of open has its own root switch (`IsShortingEnabled`, `IsLongingEnabled`, `IsBuyLongingEnabled`), written false when the pallet arrived and not read by Atlas. A lift moves TAO and alpha out of the pool in the pool's own ratio, so it does not move the price. Since spec 600 a short can lock root stake as collateral (`open_short_with_root_stake`), a `Lending` proxy (type index 23) can open and close positions for its real, and a short that cannot close at its end block is force-settled as a default (there is no overdue state). Say lending is available, or that positions exist, only from a chain read.

### 7x. Child-key changes described as taking a day, or rate-limited
Patterns: "a new childkey takes effect after about a day / 7,200 blocks", "set_children can be called once per 150 blocks".

Fix: since spec 506 a child-key change applies after the shorter of `PendingChildKeyCooldown` (live 7,200, finalized block 9,752,380) and the subnet's tempo, so one tempo on mainnet (360 blocks at the default tempo), and `set_children` has no per-hotkey rate limit. Read `Tempo` for the subnet before quoting a delay.

### 7y. Pool shrinkage or TAO removal misread
Patterns: "subnet X's pool is being taxed/drained by the chain", "the pool liquidity tax is on", "burned fees lower total issuance and delay the halving", or "the chain recycles TAO" stated as a live fact with no chain read.

Fix: spec 600 added a root-set pool liquidity tax (`PoolLiquidityTaxBps`, code default 0, which is off; at most 5,000 bps a year). When on, it takes the same fraction of every non-root pool's TAO and alpha each block, so the price does not move, and pays it to no one. It also added one root switch for every TAO removal, `RemovalMode`, which the upgrade set to `Burn`: removed TAO leaves Balances issuance but stays counted in Subtensor `TotalIssuance`, so it neither delays a halving nor gets minted again; `Recycle` lowers `TotalIssuance` as before. Neither setting is in the knob read: never say the tax is on, or name the mode, without a chain read. A shrinking pool with a stable price is not by itself evidence of a tax: lending lifts also move both reserves in the pool's ratio.

## Claims to verify

### 8. Em dashes
Check for U+2014 or U+2013 characters.

Fix: Replace with commas, periods, or colons.

### 9. "All subnets" claims
Pattern: "all subnets do/are/use/run/focus"

Fix: Not all subnets do the same thing. Verify the claim is accurate.

### 10. "You earn by staking TAO"
Pattern: "you earn by staking tao"

Fix: Stakers earn through validators, not directly. Verify the wording.

## Self-Check Procedure

After writing, before saving:
1. **SOURCE CHECK (most important):** For every claim about how the subnet works, confirm you read it from the subnet's ACTUAL main repo or docs. If the on-chain github points to a different repo than the main subnet code, flag it.
2. **SOURCE PRIORITY CHECK:** Official subnet docs, repo, website, litepaper, and live product surface outrank TAO.app, TaoSwap, TaoStats, Supabase mirrors, Desearch, and social/web summaries for mechanism and product-status claims. The repo is only authoritative after a TaoSwap on-chain identity call confirms the current slot owner declares it. Use APIs to fill gaps, not to overrule official sources.
3. **CONFLICT CHECK:** If official/repo sources diverge from TAO.app, TaoSwap, TaoStats, Supabase, or Desearch on a material claim, the third party is stale: use the official/repo value and proceed. This is NOT a conflict and does not hold the article. Only hold as draft for a GENUINE conflict: two primary sources disagree, the repo is internally ambiguous, the repo 404s or went private, or the on-chain owner changed since last publish. See `references/data-sources.md` "Authority Tiers and Conflict Resolution."
4. Read the article once looking for each error pattern above
5. Verify every number/metric against the data brief
6. Check that no information was fabricated (if data was missing, the article should say so)
7. Confirm no em dashes exist anywhere
8. Confirm the article follows the exact heading structure from article-format.md
9. Ask: "If the subnet team reads this, will they say it's accurate?" If unsure about ANY claim, soften the language or remove it.
10. **TEMPORAL CHECK:** For every past-tense claim about a mechanic, confirm it used the emission model in effect THEN (see error 3b). The (1 - miner_burn) emission-share coupling held only from June 2026 to the spec 506 upgrade (December 2026); under Taoflow (Nov 2025 to June 2026) and on the current chain miner_burn does not affect emission share. Never apply a mechanic outside its era.