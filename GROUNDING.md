---
spec_version: 506
subtensor_tag: "v506"
subtensor_commit: "536013fa7f00bff3aa254cc818d80d64da4772c9"
newest_tag: "v506"
newest_tag_live: true
last_updated: "2026-12-15T16:45:48Z"
content_changed: "2026-12-15T16:45:48Z"
pending_on_main: []
---

# Bittensor chain grounding

Machine-checked facts about how the Bittensor chain (subtensor) works on
mainnet now. Atlas regenerates this file from `grounding/claims.yaml`.
Every claim cites source lines at a release tag. A model drafted each
claim; a second model, shown only the claim and the cited lines, agreed
with it, and code checked that every number in it appears in those lines.

- Live means mainnet runs that spec (`state_getRuntimeVersion`). Code on
  `main` that mainnet does not run yet is listed in `pending_on_main`.
- Fresh means `last_updated` is under 7 days old and `spec_version` is
  not behind the newest `v*` tag. A newer tag with `newest_tag_live:
  false` is a release mainnet has not enacted yet; facts here are still
  the live ones.
- `UNVERIFIED (pending review)` marks a claim whose last check failed. Its
  last verified text is kept; do not rely on it.
- `live at snapshot` values are read from the chain when the spec went
  live (`snapshots/<spec>/`), not from code.
- Refs: `[tag path:lines]`. `st/` is `pallets/subtensor/src/`, `au/` is
  `pallets/admin-utils/src/`, `sw/` is `pallets/swap/src/`.

## 1. Emission

- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-11-26: `get_shares` starts from `get_shares_price_ema`, which divides each subnet's EMA price `get_moving_alpha_price` (not spot) by their sum, then applies the miner-burn reweight and the gate; it never calls `get_shares_flow`. [v497 st/coinbase/subnet_emissions.rs:255-361,511-538]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: `apply_emission_gate` multiplies each positive share by 1 / (1 + (theta/s)^h), h = `EmissionGateExponent` (default 3), and renormalizes; a zero `EmissionGateBar` disables it, and an all-zero result restores the ungated shares. [v501 st/coinbase/subnet_emissions.rs:459-509; st/lib.rs:2536-2551]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: `EmissionGateBar` is recomputed only at blocks divisible by `EMISSION_BAR_UPDATE_INTERVAL` (360) or when zero; with `EmissionBarRank` 32 (default) it is the 32nd-largest positive share, or the smallest if fewer exist. [v501 st/coinbase/subnet_emissions.rs:396-457; st/lib.rs:2521-2534]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-11-26: `get_subnets_to_emit_to` admits only non-root subnets that have `FirstEmissionBlockNumber` set, have `SubtokenEnabled` true and pass `get_network_registration_allowed`. [v497 st/coinbase/subnet_emissions.rs:21-32]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-11-26: Before the gate, each price share is multiplied by (1 - `MinerBurned`) and renormalized; if every weight comes out zero, the unscaled price shares are used. [v497 st/coinbase/subnet_emissions.rs:350-394]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines show that `MinerBurned` records the owner-hotkey share of miner incentive whichever way `RecycleOrBurn` goe...). last verified 2026-11-26: At each epoch `MinerBurned` is set to the fraction of miner incentive that went to owner-owned hotkeys; that incentive is recycled or burned per `RecycleOrBurn`, and burned when it is unset. [v497 st/coinbase/run_coinbase.rs:817-892]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: `get_subnet_terms` sets `alpha_in` to the TAO share divided by spot `current_alpha_price`, capped at `root_proportion` times the alpha emission; the TAO the cap leaves over becomes `excess_tao`. [v502 st/coinbase/run_coinbase.rs:241-295; st/coinbase/block_step.rs:89-97]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The excess-TAO buy path matches the claim, but `alpha_in_i` is passed in full to `mint_alpha`, whose body is not cited, so...). last verified 2026-11-26: `inject_and_maybe_swap` spends `excess_tao` on a chain buy via `swap_tao_for_alpha` (its TAO enters the pool, bought alpha goes to `SubnetProtocolAlpha`); `tao_in` and `alpha_in` reach reserves only as the price-active part from `adjust_protocol_liquidity`. [v497 st/coinbase/run_coinbase.rs:94-142,143-192,193-231]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines show disabled subnets getting a zero, renormalised share while staying in the map, and alpha_out being comp...). never verified, proposed: A subnet with `SubnetEmissionEnabled` false gets a zero TAO share (redistributed to enabled subnets) but stays in the map, so `emit_to_subnets` still mints its `alpha_out` from `get_block_emission_for_issuance`. [v497 st/coinbase/subnet_emissions.rs:34-76]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: A subnet's alpha_out comes from `get_block_emission_for_issuance` on its own alpha issuance, not its TAO share, and is split by the `[burn, recycle, owner, validator, miner]` slots plus any `SubnetGammaEmission` shares. [v502 st/coinbase/run_coinbase.rs:241-295,321-404]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: `init_new_network` seeds the canonical `default_emission_weights` `[0, 0, owner, validator, miner]`: owner is `InitialSubnetOwnerCut`, validator half the remainder, miner the rest. [v502 st/subnets/subnet.rs:542-560; st/subnets/emission_weights.rs:236-263,405-419]

## 2. Yuma consensus, weights, bonds and dividends

- In the sparse epoch, without `Yuma3On` bonds use `compute_ema_bonds_normal_sparse` with fixed alpha = 1 − `get_bonds_moving_average`/1_000_000, ignoring `LiquidAlphaOn`; liquid alpha runs only via `compute_bonds_sparse` under Yuma3. [v502 st/epoch/run_epoch.rs:1043-1134,1477-1495,1586-1613]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Each block `run_coinbase` calls `emit_to_subnets`, which splits `alpha_out` by `get_subnet_emission_weights` `[burn, recycle, owner, validator, miner]`; burn and recycle act at once, owner accrues to `PendingOwnerCut`, miner to `PendingServerEmission`. [v502 st/coinbase/run_coinbase.rs:32-78,297-404]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: `default_emission_weights` is `[0, 0, owner, validator, miner]`: owner is `InitialSubnetOwnerCut` (`SubtensorInitialSubnetOwnerCut` = 11_796 of `u16::MAX`) scaled, validator half the remainder, miner the rest. [v502 st/subnets/emission_weights.rs:229-263; runtime/src/lib.rs:1115-1115,1196-1196]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Root is paid off the top of the validator slot: `alpha_out` × `get_root_emission_share` (baseline at default validator share and global `TaoWeight`, capped at the slot); without `root_sell_flag` it is recycled. [v502 st/coinbase/run_coinbase.rs:365-414; st/subnets/emission_weights.rs:369-392]
- Consensus is the `active_stake`-weighted column median of weights at `get_float_kappa` (`get_kappa`/`u16::MAX`); weights are clipped to it and incentive is normalized clipped weights × `active_stake`. [v502 st/epoch/run_epoch.rs:999-1027,1319-1322; st/utils/misc.rs:609-611]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-08: Owner vectors are bounded: `MAX_OWNER_EMISSION` and `MAX_BURN_RECYCLE_EMISSION` are `emission_fraction(33, 100)`, `MAX_VALIDATOR_EMISSION` (50, 100), `MIN_MINER_EMISSION` (33, 100). [v499 st/subnets/emission_weights.rs:70-79]
- With commit-reveal on, weights to a UID registered after the validator's earliest unexpired commit (`WeightCommits` or `TimelockedWeightCommits`) are masked; self-weights are masked except the owner UID. [v502 st/epoch/run_epoch.rs:865-928]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Liquid alpha uses current consensus or the stored `ConsensusByMechanism` per `get_liquid_alpha_consensus_mode`; default `ConsensusMode::Auto` uses previous only when `get_bonds_penalty` is `u16::MAX`. [v502 st/lib.rs:710-718,1588-1590; st/epoch/run_epoch.rs:1615-1645]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Under `EpochConsensus::Null`, only the top-stake UID (`null_validator_winner`) holds a permit, its weights alone set incentive, dividends follow `total_stake`, no bonds. [v502 st/epoch/run_epoch.rs:744-856,938-997,1342-1351]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines show the `GammaEmission` type with its 16-share bound, the 10% per-share check and sum-to-one check in the...). never verified, proposed: Gamma shares (`SubnetGammaEmission`, a `GammaEmission` of up to `MAX_GAMMA_SHARES` 16, each at most `MAX_GAMMA_EMISSION`) sum with the five slots to one; their part of `alpha_out_i` accrues to `PendingGammaEmission`. [v501 st/subnets/emission_weights.rs:80-86; st/coinbase/run_coinbase.rs:382-392; st/subnets/gamma.rs:304-391]

## 3. dTAO pools, swaps, fees, slippage

- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: On dynamic subnets (mechanism 1) `current_price` is `calculate_price` = (w1/w2)*(y/x), x = alpha reserve, y = TAO reserve, quote weight w2 stored in `SwapBalancer`; it returns 0 if the alpha reserve is zero, other mechanisms 1. [v502 sw/pallet/impls.rs:22-36; sw/pallet/balancer.rs:218-239; sw/pallet/mod.rs:102-111]
- Swap `price_limit` is RAO per alpha, divided by 1_000_000_000 into a price; if the current price is already past the limit the swap fails `PriceLimitExceeded`. [v502 sw/pallet/impls.rs:445-463,243-325; primitives/swap-interface/src/order.rs:44-87]
- `FeeRate` defaults to 33 parts of `u16::MAX`, taken from the input before the swap; `drop_fees` makes it zero and non-dynamic mechanisms pay none. [v502 sw/pallet/impls.rs:356-372; sw/pallet/mod.rs:89-97; sw/pallet/swap_step.rs:48-55]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines only settle `fee_to_block_author`, which is a separate field from `fee_paid`, and nothing shown proves the...). last verified 2026-11-26: All swap fees go to the block author (`fee_to_block_author`); alpha fees are swapped fee-free for TAO in `settle_alpha_fee_to_author`, and burned if no author is known. [v497 sw/pallet/swap_step.rs:126-151; st/staking/stake_utils.rs:1135-1162]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Net input above `MAX_SWAP_INPUT_RESERVE_MULTIPLIER` (1_000) times the input reserve fails `SwapInputTooLarge`; an output reserve below `MinimumReserve` (`SwapMinimumReserve` 1_000_000) fails `ReservesTooLow`. [v502 sw/pallet/swap_step.rs:10-10; sw/pallet/impls.rs:243-317; runtime/src/lib.rs:1228-1245]
- User liquidity is permanently disabled: `add_liquidity`, `remove_liquidity`, `modify_position`, `toggle_user_liquidity` and `disable_lp` all return `Deprecated`. [v497 sw/pallet/mod.rs:213-270]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: On a buy only the TAO that enters the reserve is added to `SubnetTAO` and `TotalStake`; the swap fee leaves the subnet account for the block author and is not counted. [v502 st/staking/stake_utils.rs:1021-1031]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: `set_fee_rate` is root-only and capped by `MaxFeeRate`, which the runtime sets to `SwapMaxFeeRate` 10000. [v502 sw/pallet/mod.rs:189-211; runtime/src/lib.rs:1228-1245]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: `SubnetFastMovingPrice` is an unclamped spot EMA, half-life `BASKET_FAST_EMA_HALF_LIFE_BLOCKS` 600, that `update_moving_prices` advances for each mechanism 1 subnet even before start_call. [v502 st/staking/stake_utils.rs:53-121; st/coinbase/block_step.rs:55-68; st/lib.rs:287-292]

## 4. Staking

- `do_set_perpetual_lock` stores `DecayingLock` = false, which `is_perpetual_lock` reads, so that lock's mass stops decaying while conviction still matures; a lock on the `SubnetOwnerHotkey` has conviction equal to its locked mass. [v502 st/staking/lock.rs:85-177,266-385,477-596]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: `lock_stake` locks alpha per coldkey per subnet to one hotkey; the lock is subnet-wide, so `validate_remove_stake` rejects unstaking more than total minus locked minus miner collateral with `StakeUnavailable`. [v502 st/macros/dispatches.rs:2825-2846; st/staking/lock.rs:644-678; st/staking/stake_utils.rs:1909-1965]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Non-perpetual locked mass decays by `exp_decay` of dt and `UnlockRate`; when `owner_lock` is false, conviction matures from it with timescale `MaturityRate`; both default to 934_866 blocks (code comment: 50% in ~90 days). [v502 st/lib.rs:2431-2449; st/staking/lock.rs:266-385,845-879]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: Stake weight per hotkey is inherited alpha plus inherited TAO times `get_tao_weight` (`TaoWeight` / u64::MAX); the runtime constant `SubtensorInitialTaoWeight` is 971_718_665_099_567_868 (~5.27%). [v502 st/staking/stake_utils.rs:226-287; st/subnets/emission_weights.rs:96-98; runtime/src/lib.rs:1126-1126]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-14: In `split_parent_child_dividends` (behind `get_parent_child_dividends_distribution`), the childkey take and the recycled `get_ck_burn` share come only from parents whose owning coldkey differs from the child's. [v502 st/coinbase/run_coinbase.rs:1023-1111,1145-1154]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The hold check, the 0-disables rule and the `enforce_root_hold` bypass are shown, but that internal callers actually pass `...). last verified 2026-12-08: Validation of a stake removal from root needs `RootStakeUnlockInterval` blocks since the pair's `LastColdkeyHotkeyStakeBlock`, which root stake adds and removes set to the current block, else `RootStakeLocked`; an interval of 0 disables the hold. [v499 st/staking/stake_utils.rs:1095-1116,1910-1978,1290-1404]
- A lock top-up must target the existing hotkey (`LockHotkeyMismatch`) and keep locked mass within subnet alpha minus miner collateral (`InsufficientStakeForLock`); `do_move_lock` zeroes conviction unless both hotkeys share an owning coldkey. [v502 st/staking/lock.rs:683-738,1562-1603]
- After `ONE_YEAR`, `change_subnet_owner_if_needed` hands the subnet to the top-conviction hotkey only if it alone holds over 18% of `SubnetAlphaOut` minus `SubnetProtocolAlpha` and burned alpha, its coldkey is new and real, and it registers. [v502 st/staking/lock.rs:14-14,931-970,1043-1115]

## 5. Registration, immunity and pruning

- Subnet lock cost from `get_network_lock_cost` is `last_lock * mult - (last_lock / lock_reduction_interval) * (current_block - last_lock_block)`, where `mult` is 2 (1 if `last_lock_block == 0`), floored at `min_lock`. [v497 st/coinbase/root.rs:288-328]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-08: Dissolution refunds the owner only if `NetworkRegisteredAt` < `NetworkRegistrationStartBlock`; `refund` starts as lock minus `SubnetOwnerCutAccrued` (`legacy_owner_cut_accrued` if no entry) at `current_alpha_price`. [v499 st/staking/remove_stake.rs:610-704; st/subnets/emission_weights.rs:421-446]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The gating (half_life > 0 and block > 1), the min/max clamp and the BurnIncreaseMult floor of 1 are all shown, but the body...). never verified, proposed: After block 1, `update_registration_prices_for_networks` multiplies the burn each block by `f` where `f ^ BurnHalfLife = 1/2` (no decay if `half_life` is 0) and always clamps it to [`MinBurn`, `MaxBurn`]; a post-registration bump multiplies it by `BurnIncreaseMult` (at least 1). [v497 st/subnets/registration.rs:815-850,909-918]
- Of the burn price, the `(1 - p)` share is burned and `p` (`get_collateral_requirement_tao`) is locked to the hotkey as miner collateral; a returning hotkey still pays the burned share but tops up collateral only by the shortfall, valued at `get_moving_alpha_price`. [v502 st/subnets/registration.rs:361-418; st/subnets/collateral.rs:208-247,348-450]
- **UNVERIFIED (pending review)** (critic: The statement leaves out that owner-immortal hotkeys from `get_immune_owner_hotkeys` are skipped entirely and excluded from the non-immune count, so...). last verified 2026-11-26: `get_neuron_to_prune` replaces the uid with the lowest `Emission`, then the oldest registration, then the lowest uid; it picks an immune uid only when non-immune uids number at most `get_min_non_immune_uids`. [v497 st/subnets/registration.rs:592-671]
- A neuron is immune while `current_block - registered_at < ImmunityPeriod`, which is set per subnet. [v497 st/utils/misc.rs:568-582]
- `get_neuron_to_prune` skips `get_immune_owner_hotkeys`: up to `ImmuneOwnerUidsLimit` owner-coldkey uids on the subnet, earliest `BlockAtRegistration` first, `SubnetOwnerHotkey` inserted first; `get_neuron_to_prune` never returns these, even when it falls back to an immune uid. [v501 st/subnets/registration.rs:543-598,600-680]
- `get_lock_reduction_interval` multiplies `NetworkLockReductionInterval` by block emission / 1_000_000_000, so each emission halving halves the lock-cost decay window. [v497 st/coinbase/root.rs:366-383]
- `do_pow_register` needs a seal binding netuid, block hash, hotkey and coldkey from a block at most `POW_MAX_WORK_AGE_BLOCKS` (5) old and after `LastPowRegistrationBlock`; it bumps `Difficulty`, never the burn. [v501 st/subnets/registration.rs:85-190,192-253,929-942]

## 6. Key hyperparameter defaults

- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `Tempo` defaults to `INITIAL_SUBNET_TEMPO` = `prod_or_fast!(360, 10)`. [v502 runtime/src/lib.rs:1054-1159; st/lib.rs:1324-1328,2690-2693]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: `CommitRevealWeightsEnabled` defaults to true on every subnet. [v501 st/lib.rs:1556-1560,3024-3026]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `WeightsSetRateLimit` defaults to 100 blocks per subnet; the value is hardcoded in the pallet, not set in runtime config. [v502 st/lib.rs:1330-1334,2993-2996]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: The runtime's initial immunity period is 4096 blocks, but `init_new_network` sets 5000 on each new subnet. [v502 runtime/src/lib.rs:1078-1078; st/subnets/subnet.rs:542-573; st/utils/misc.rs:572-575]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `MaxAllowedUids` defaults to 256 per subnet. [v502 runtime/src/lib.rs:1066-1150; st/lib.rs:1372-1376,2933-2935]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: The runtime's initial maximum allowed validators is 128, but `init_new_network` requests 64 for each new subnet. [v502 runtime/src/lib.rs:1072-1072; st/subnets/subnet.rs:542-573; st/utils/misc.rs:734-745]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `MaxDelegateTake` defaults to 11_796 (18%) and `MinDelegateTake` defaults to 0. [v502 runtime/src/lib.rs:1085-1171; st/lib.rs:1037-1053,1838-1844]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `MinBurn` defaults to 500_000 RAO and `MaxBurn` defaults to 100_000_000_000. [v502 runtime/src/lib.rs:1095-1179; st/lib.rs:1156-1166,3036-3044]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `Kappa` defaults to 32_767 (0.5 of 65535) per subnet. [v502 runtime/src/lib.rs:1065-1148; st/lib.rs:1360-1364,2908-2910]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: `LiquidAlphaOn` defaults to false; `AlphaValues` default to (45875, 58982). [v501 st/lib.rs:1568-1584,3100-3113]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `NetworkRateLimit` (blocks between subnet registrations) defaults to 7200, or 0 in `pow-faucet` builds. [v502 runtime/src/lib.rs:1117-1197; st/lib.rs:1264-1271,2655-2657]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: The runtime's initial minimum allowed weights is 1024, but `init_new_network` sets 1 on each new subnet. [v502 runtime/src/lib.rs:1068-1068; st/subnets/subnet.rs:542-573; st/utils/misc.rs:587-590]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: `Yuma3On` defaults to false, but `init_new_network` calls `set_yuma3_enabled` with true on each new subnet. [v501 st/lib.rs:1574-1578,3105-3108; st/subnets/subnet.rs:542-574]

## 7. Coldkey swap and other safety delays

- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: New coldkey swap announcements no longer apply; now `announce_coldkey_swap` and `announce_coldkey_swap_v2` fail `Deprecated`, and an existing announcement runs via `swap_coldkey_announced` only once `now >= when`, else `ColdkeySwapTooEarly`. [v502 st/macros/dispatches.rs:2454-2535]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The statement leaves out conditions that change the result: a coldkey whose dispute block is nonzero fails with `ColdkeySwa...). never verified, proposed: `CheckColdkeySwap` fails an announced coldkey's calls with `ColdkeySwapAnnounced` except `swap_coldkey_announced`, `dispute_coldkey_swap`, `submit_encrypted`, `remove_announcement`, `clear_coldkey_swap_announcement`, announce and reservation release. [v497 st/guards/check_coldkey_swap.rs:41-82]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `clear_coldkey_swap_announcement` fails `ColdkeySwapClearTooEarly` before `when` plus `ColdkeySwapReannouncementDelay`, and `CheckColdkeySwap` blocks it once the swap is disputed or root-locked. [v502 st/macros/dispatches.rs:2737-2764; st/guards/check_coldkey_swap.rs:12-82]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: A single-subnet hotkey swap, when `LastHotkeySwapOnNetuid` holds a nonzero block for that subnet and coldkey, fails `HotKeySwapOnSubnetIntervalNotPassed` until over `HotkeySwapOnSubnetInterval` (`24 * 60 * 60 / 12` blocks in production builds) after that stored block. [v502 st/swap/swap_hotkey.rs:459-468,775-790; runtime/src/lib.rs:1125-1215]

## 8. Deprecated / common traps

- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines define a migration that would clear `Weights[ROOT]`, and they show that `swap_basket` and `swap_basket_many...). last verified 2026-12-10: `set_root_weights` no longer applies and `Weights[ROOT]` is cleared; now validators rebalance baskets with `swap_basket` or `swap_basket_many`. [v501 st/migrations/migrate_remove_root_weights.rs:8-39; runtime/src/lib.rs:2093-2101; st/macros/dispatches.rs:2376-2423]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: `SubnetOwnerCut` and `OwnerCutEnabled` no longer set the owner's emission, and their setters return `Error::Deprecated`; now the owner share is slot 2 of the per-subnet `SubnetEmissionWeights` vector, and zero disables it. [v501 st/lib.rs:2609-2647; au/lib.rs:1755-1765,3180-3192]
- User liquidity positions no longer apply: `add_liquidity`, `remove_liquidity`, `modify_position`, `toggle_user_liquidity` and `disable_lp` always return `Deprecated`, and user liquidity is permanently disabled. (stopped applying at spec 423) [v497 sw/pallet/mod.rs:213-270]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: SubtensorModule `set_tempo` (call 139) no longer changes tempo: it charges a fee and returns success without changing state; now use `AdminUtils::sudo_set_tempo`. [v502 st/macros/dispatches.rs:2887-2899]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-15: `swap_hotkey` (call 70) is deprecated; now use `swap_hotkey_v2` (call 72), whose `keep_stake` flag can leave the stake on the old hotkey. [v502 st/macros/dispatches.rs:885-929]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-10: The `BlockEmission` storage item is deprecated; now `calculate_block_emission()` derives each block's emission from total issuance. [v501 st/lib.rs:2078-2082; st/coinbase/block_emission.rs:31-45]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-11-26: TAO-flow emission shares (`get_shares_flow`) no longer apply; now `get_subnet_block_emissions` takes shares from `get_shares`, which uses `get_shares_price_ema`, scales by `(1 - MinerBurned)` and applies the emission gate. [spec-419 st/coinbase/subnet_emissions.rs:332-336; v497 st/coinbase/subnet_emissions.rs:34-40,350-394]

## 9. Changelog of live spec bumps

- spec 506 live 2026-12-15 (from 502): 21 PRs: #3479 #3478 #3475 #3476 #3474 #3473 (+15 more)
- spec 502 live 2026-12-11 (from 501): no PR merges
- spec 501 live 2026-12-10 (from 499): 17 PRs: #3423 #3429 #3415 #3428 #3426 #3427 (+11 more)
- spec 499 live 2026-12-08 (from 498): 11 PRs: #3381 #3395 #3383 #3393 #3392 #3388 (+5 more)
- spec 498 live 2026-12-03 (from 497): 9 PRs: #3369 #3380 #3364 #3370 #3366 #3363 (+3 more)
- spec 497 live 2026-11-26 (from 495): 3 PRs: #3367 #3362 #3361
- spec 495 live 2026-11-24 (from 494): 2 PRs: #3358 #3359
- spec 494 live 2026-11-23 (from 493): 2 PRs: #3352 #3351
- spec 493 live 2026-11-20 (from 492): 7 PRs: #3345 #3350 #3349 #3343 #3337 #3340 (+1 more)
- spec 492 live 2026-11-19 (from 491): no PR merges
