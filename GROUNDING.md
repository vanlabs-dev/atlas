---
spec_version: 600
subtensor_tag: "v600"
subtensor_commit: "e51a5410a594c9e9db91ea3cac66c093e0c832ce"
newest_tag: "v600"
newest_tag_live: true
last_updated: "2026-12-18T19:46:29Z"
content_changed: "2026-12-18T19:46:29Z"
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

- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: Live shares come from `get_shares_with_total_price` via `evaluate_emission_gate`: `get_moving_alpha_price` over the sum, then price and flow gates; `get_shares` is `#[cfg(test)]`, `get_shares_flow` `#[allow(dead_code)]`. [v509 st/coinbase/subnet_emissions.rs:42-48,264-383,412-531]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: The price gate (when `PriceGateEnabled`, default true) multiplies each positive share by 1 / (1 + (theta/s)^h), h = `EmissionGateExponent` (default 3), and renormalizes; a zero `EmissionGateBar` disables it; an all-zero result restores ungated shares. [v509 st/coinbase/subnet_emissions.rs:752-805; st/lib.rs:2688-2748]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `EmissionGateBar` is recomputed only at blocks divisible by `EMISSION_BAR_UPDATE_INTERVAL` (360) or when zero; with `EmissionBarRank` 32 (default) it is the 32nd-largest positive share (smallest if fewer); rank 0 uses `EmissionBarQuantile`. [v509 st/coinbase/subnet_emissions.rs:668-750; st/lib.rs:2660-2686]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `get_subnets_to_emit_to` admits only non-root subnets that have `FirstEmissionBlockNumber` set, have `SubtokenEnabled` true and pass `get_network_registration_allowed`. [v509 st/coinbase/subnet_emissions.rs:8-32]
- In `distribute_dividends_and_incentives`, miner incentive to owner hotkeys is recycled or burned per `RecycleOrBurn` (burned when unset), and `MinerBurned` records that withheld fraction. [v509 st/coinbase/run_coinbase.rs:708-781,817-827]
- `get_subnet_terms` sets `alpha_in` to the TAO share divided by spot `current_alpha_price`, capped at `root_proportion` times the alpha emission (then `tao_in` = `alpha_in` times price); the TAO left over becomes `excess_tao`. [v509 st/coinbase/run_coinbase.rs:297-360; st/subnets/emission_weights.rs:110-115]
- `inject_and_maybe_swap` spends `excess_tao` on a chain buy via `swap_tao_for_alpha` (bought alpha to `SubnetProtocolAlpha`); `tao_in` and `alpha_in` are spent and minted in full, but only the `adjust_protocol_liquidity` price-active part enters reserves. [v509 st/coinbase/run_coinbase.rs:155-226,227-295]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `get_subnet_block_emissions_with_total_price` gives subnets with `SubnetEmissionEnabled` false zero TAO and renormalizes over enabled ones, but keeps them in the map so `emit_to_subnets` still mints their alpha_out. [v509 st/coinbase/subnet_emissions.rs:42-85; st/coinbase/run_coinbase.rs:96-128,362-417]
- A subnet's alpha_out comes from `get_block_emission_for_issuance` on its own alpha issuance, not its TAO share, and is apportioned in whole rao over `[burn, recycle, owner, validator, miner, gamma]`, gamma summing `SubnetGammaEmission`. [v509 st/coinbase/run_coinbase.rs:317-331,390-417]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `init_new_network` calls `seed_subnet_emission_weights`, which (skipping root) stores `default_emission_weights` `[0, 0, owner, validator, miner]`: owner `InitialSubnetOwnerCut` in u64 parts, validator half the rest, miner the remainder. [v509 st/subnets/subnet.rs:542-558; st/subnets/emission_weights.rs:243-270,436-444]
- `sudo_enable_flow_gate` (root) only sets `FlowGateEnabled` true and kills `EmissionGateBar`; `start_flow` initializes `FlowGateEnabled` false. [v509 au/lib.rs:3019-3029; st/coinbase/credited_flow.rs:125-133]

## 2. Yuma consensus, weights, bonds and dividends

- In the sparse epoch, without `Yuma3On` bonds use `compute_ema_bonds_normal_sparse` with fixed alpha = 1 − `get_bonds_moving_average`/1_000_000, ignoring `LiquidAlphaOn`; liquid alpha runs only via `compute_bonds_sparse` under Yuma3. [v508 st/epoch/run_epoch.rs:1035-1126,1469-1494,1578-1600]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: Each block `run_coinbase_for` calls `emit_to_subnets`, which splits `alpha_out` in whole rao by `apportion_largest_remainder` over `[burn, recycle, owner, validator, miner, gamma]`; burn and recycle act at once, owner accrues to `PendingOwnerCut`, miner to `PendingServerEmission`. [v509 st/coinbase/block_step.rs:12-37; st/coinbase/run_coinbase.rs:96-138,362-465]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `default_emission_weights` is `[0, 0, owner, validator, miner]`: owner is `InitialSubnetOwnerCut` (`SubtensorInitialSubnetOwnerCut` = 11_796 of `u16::MAX`) scaled, validator half the remainder, miner the rest. [v509 st/subnets/emission_weights.rs:236-270; runtime/src/lib.rs:1178-1178,1259-1259]
- Root is paid off the top of the validator slot: `alpha_out` × `baseline_root_emission_share` (default validator share, global `TaoWeight`), capped at the slot; with `root_sell_flag` it accrues to `PendingRootAlphaDivs`, else it is recycled. [v509 st/coinbase/run_coinbase.rs:390-478; st/subnets/emission_weights.rs:376-390]
- Consensus is the `active_stake`-weighted column median of weights at `get_float_kappa` (`get_kappa`/`u16::MAX`); weights are clipped to it and incentive is normalized clipped weights × `active_stake`. [v508 st/epoch/run_epoch.rs:995-1019,1311-1314; st/utils/misc.rs:609-611]
- `validate_subnet_emission_weights` caps owner at `MAX_OWNER_EMISSION` (33, 100) and validator at `MAX_VALIDATOR_EMISSION` (50, 100) and needs slots plus gamma shares to sum to `EMISSION_WEIGHT_ONE`; miner may be zero. [v508 st/subnets/emission_weights.rs:50-86,511-552]
- With commit-reveal on, weights to a UID registered after the validator's earliest unexpired commit (`WeightCommits` or `TimelockedWeightCommits`) are masked; self-weights are masked except the owner UID. [v508 st/epoch/run_epoch.rs:857-920]
- Liquid alpha uses current consensus or the stored `ConsensusByMechanism` per `get_liquid_alpha_consensus_mode`; `ConsensusMode::Auto` uses previous only when `get_bonds_penalty` is `u16::MAX`. [v509 st/epoch/run_epoch.rs:1704-1734; st/utils/misc.rs:844-846]
- Under `EpochConsensus::Null`, only the top-stake UID (`null_validator_winner`) holds a permit; its weights set incentive (equal shares for all UIDs if its row is all zero), dividends follow `total_stake`, no bonds. [v509 st/epoch/run_epoch.rs:770-808,930-990,1334-1343]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines bound gamma shares at 16 and show unsold alpha staying in `UnconvertedGammaEmission`, but they never show t...). never verified, proposed: Gamma shares (`SubnetGammaEmission`, at most `MAX_GAMMA_SHARES` 16) accrue to `PendingGammaEmission`; `mint_gamma_emission_share` sells only what fits price limits for target gamma to the owner hotkey; the rest waits. [v501 st/subnets/emission_weights.rs:80-86; st/coinbase/run_coinbase.rs:382-392; st/subnets/gamma.rs:304-391]

## 3. dTAO pools, swaps, fees, slippage

- On dynamic subnets (mechanism 1) `current_price` is `calculate_price` = (w1/w2)*(y/x), x = alpha reserve, y = TAO reserve, quote weight w2 stored in `SwapBalancer`; it returns 0 if the alpha reserve is zero, other mechanisms 1. [v508 sw/pallet/impls.rs:20-47; sw/pallet/balancer.rs:416-437; sw/pallet/mod.rs:102-111]
- Swap `price_limit` is RAO per alpha, divided by 1_000_000_000 into a price; a buy needs current price below the limit and a sell above it, otherwise the swap fails `PriceLimitExceeded`. [v508 sw/pallet/impls.rs:426-445,300-313; primitives/swap-interface/src/order.rs:44-87]
- `FeeRate` defaults to 33 parts of `u16::MAX`; `do_swap` takes amount × rate / `u16::MAX` off the input before swapping, and `drop_fees` or a mechanism other than 1 makes the rate 0. [v508 sw/pallet/mod.rs:89-97; sw/pallet/impls.rs:254-343]
- **UNVERIFIED (pending review)** (critic: When `delta_in` is zero, `execute` sets `fee_to_block_author` to `PaidIn::ZERO` while `fee_paid` stays `fee`, so it is not always the whole fee.). last verified 2026-12-16: A swap step's `fee_to_block_author` is its whole fee; `settle_tao_fee_to_author` pays TAO fees to the block author or, with no author, destroys them via `recycle_or_burn_tao`; `settle_alpha_fee_to_author` sells alpha fees fee-free for TAO or burns them. [v508 sw/pallet/swap_step.rs:96-119; st/staking/stake_utils.rs:1130-1178]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: Net input above `MAX_SWAP_INPUT_RESERVE_MULTIPLIER` (1_000) times the input reserve fails `SwapInputTooLarge`; an output reserve below `MinimumReserve` (`SwapMinimumReserve` 1_000_000) fails `ReservesTooLow`. [v509 sw/pallet/swap_step.rs:11-11; sw/pallet/impls.rs:289-303; runtime/src/lib.rs:1292-1307]
- User liquidity is permanently disabled: `add_liquidity`, `remove_liquidity`, `modify_position`, `toggle_user_liquidity` and `disable_lp` all return `Deprecated`. [v497 sw/pallet/mod.rs:213-270]
- On a buy `amount_paid_in` comes from the swap of the input net of fee (`requested_delta_in`), and only `amount_paid_in` is added to `SubnetTAO` and `TotalStake`; the fee is not counted as stake. [v509 sw/pallet/impls.rs:289-330; primitives/swap-interface/src/lib.rs:241-264; st/staking/stake_utils.rs:1016-1026]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `set_fee_rate` is root-only and capped by `MaxFeeRate`, which the runtime sets to `SwapMaxFeeRate` 10000. [v509 sw/pallet/mod.rs:189-211; runtime/src/lib.rs:1292-1307]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `SubnetFastMovingPrice` is an unclamped spot EMA, half-life `BASKET_FAST_EMA_HALF_LIFE_BLOCKS` 600, that `update_moving_prices_for` advances each block for every mechanism 1 subnet, even before start_call. [v509 st/staking/stake_utils.rs:100-165; st/coinbase/block_step.rs:7-126; st/lib.rs:289-294]

## 4. Staking

- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines show that `DecayingLock` = false is stored and read by `is_perpetual_lock`, and how the perpetual and owner...). last verified 2026-12-16: `do_set_perpetual_lock` stores `DecayingLock` = false, which `is_perpetual_lock` reads, so that lock's mass stops decaying while conviction still matures; a lock on the `SubnetOwnerHotkey` has conviction equal to its locked mass. [v508 st/staking/lock.rs:152-270,271-386,477-596]
- `lock_stake` locks alpha per coldkey per subnet to one hotkey; the lock is subnet-wide, so `validate_remove_stake` rejects unstaking beyond total minus locked, miner collateral and (on root) lending-locked stake with `StakeUnavailable`. [v509 st/macros/dispatches.rs:2866-2887; st/staking/lock.rs:644-705; st/staking/stake_utils.rs:1936-1992]
- Non-perpetual locked mass decays by `exp_decay` of dt and `UnlockRate`; when `owner_lock` is false, conviction matures from it with timescale `MaturityRate`; both default to 934_866 blocks (the `MaturityRate` default's code comment: 50% in ~90 days). [v509 st/lib.rs:2583-2601; st/staking/lock.rs:266-385,882-911]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: Stake weight per hotkey is inherited alpha plus inherited TAO times `get_tao_weight` (`TaoWeight` / u64::MAX); the runtime constant `SubtensorInitialTaoWeight` is 971_718_665_099_567_868 (~5.27%). [v509 st/staking/stake_utils.rs:270-331; st/subnets/emission_weights.rs:99-101; runtime/src/lib.rs:1189-1189]
- In `split_parent_child_dividends` (behind `get_parent_child_dividends_distribution`), the childkey take and the recycled `get_ck_burn` share come only from parents whose owning coldkey differs from the child's. [v509 st/coinbase/run_coinbase.rs:1096-1215,1216-1252]
- `validate_remove_stake` on root needs `RootStakeUnlockInterval` blocks since the pair's `LastColdkeyHotkeyStakeBlock` (reset via `touch_root_stake_age`, which root add calls), else `RootStakeLocked`; `0` disables. [v509 st/staking/stake_utils.rs:1090-1111,1936-2005,1421-1428]
- Lock top-ups must target the existing hotkey (`LockHotkeyMismatch`) and stay within alpha minus miner collateral and lending root lock (`InsufficientStakeForLock`); `do_move_lock` zeroes conviction unless hotkeys share an owning coldkey. [v509 st/staking/lock.rs:707-758,1599-1640]
- After `ONE_YEAR`, `change_subnet_owner_if_needed` hands the subnet to the top-conviction hotkey only if it alone holds over 18% of `SubnetAlphaOut` minus `SubnetProtocolAlpha` and burned alpha, its coldkey is new and real, and it registers. [v509 st/staking/lock.rs:14-14,1063-1152]
- Once `SubtokenEnabled`, `schedule_or_apply_ck` holds new children in `PendingChildKeys` for `PendingChildKeyCooldown` (default 7_200) capped at the subnet tempo. [v509 st/staking/set_children.rs:564-584; st/lib.rs:4722-4738,1655-1657]

## 5. Registration, immunity and pruning

- Subnet lock cost from `get_network_lock_cost` is `last_lock * mult - (last_lock / lock_reduction_interval) * (current_block - last_lock_block)`, where `mult` is 2 (1 if `last_lock_block == 0`), floored at `min_lock`. [v508 st/coinbase/root.rs:285-328]
- Dissolution refunds the owner only if `NetworkRegisteredAt` < `NetworkRegistrationStartBlock`; `refund` starts as lock minus `SubnetOwnerCutAccrued` (`legacy_owner_cut_accrued` if no entry) at `current_alpha_price`. [v509 st/staking/remove_stake.rs:610-689; st/subnets/emission_weights.rs:446-471]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The call chain, decay condition and min/max clamp are shown, but the claim that each registration multiplies the burn by `B...). never verified, proposed: Each block `block_step` calls `update_registration_prices_for`, which, when `BurnHalfLife` > 0 and the current block is past 1, scales the burn by `decay_factor_q32`, clamped to [`get_min_burn`, `get_max_burn`]; each burned registration multiplies it by `BurnIncreaseMult` (min 1). [v497 st/subnets/registration.rs:815-850,909-918]
- Of the burn price, the `(1 - p)` share is burned and `p` (`get_collateral_requirement_tao`) is locked to the hotkey as miner collateral; a returning hotkey still pays the burned share but tops up collateral only by the shortfall, valued at `get_moving_alpha_price`. [v509 st/subnets/registration.rs:381-419; st/subnets/collateral.rs:214-253]
- `get_neuron_to_prune` ignores owner-immortal hotkeys, then picks the lowest-`Emission` uid (ties: older registration, lower uid); it takes an immune uid only if non-immune uids are at most `get_min_non_immune_uids`. [v508 st/subnets/registration.rs:625-706]
- A neuron is immune while `current_block - registered_at < ImmunityPeriod`, which is set per subnet. [v497 st/utils/misc.rs:568-582]
- Owner-immortal hotkeys (`immune_owner_tuples_from_keys`) are up to `ImmuneOwnerUidsLimit` subnet uids whose `Owner` is the subnet owner coldkey, earliest `BlockAtRegistration` first, with `SubnetOwnerHotkey` inserted first. [v508 st/subnets/registration.rs:574-623,626-658]
- `get_lock_reduction_interval` multiplies `NetworkLockReductionInterval` by block emission / 1_000_000_000, so each emission halving halves the lock-cost decay window. [v508 st/coinbase/root.rs:370-383]
- `do_pow_register` needs a seal over netuid, block hash, hotkey and coldkey from a block at most `POW_MAX_WORK_AGE_BLOCKS` (5) old and newer than the hotkey's `LastPowRegistrationBlock`; it bumps `Difficulty`, never the burn. [v508 st/subnets/registration.rs:85-193,194-261,960-973]
- `set_new_network_state` keeps the whole paid lock in the pool: `SubnetTAO` = lock and `SubnetAlphaIn` = lock / `median_subnet_alpha_price`, also stored as `SubnetLocked`. [v509 st/subnets/subnet.rs:412-486; st/coinbase/tao.rs:450-481]

## 6. Key hyperparameter defaults

- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `Tempo` defaults to `DefaultTempo`, which returns `InitialTempo` = `SubtensorInitialTempo` = `INITIAL_SUBNET_TEMPO` = `prod_or_fast!(360, 10)`. [v509 runtime/src/lib.rs:1117-1222; st/lib.rs:1365-1369,2970-2973]
- `CommitRevealWeightsEnabled` defaults to true on every subnet. (live at snapshot: true on 100 of 140 subnets) [v509 st/lib.rs:1604-1608,3320-3322]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `WeightsSetRateLimit` defaults to 100 blocks per subnet; the value is hardcoded in the pallet, not set in runtime config. [v509 st/lib.rs:1371-1375,3290-3292]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: The runtime's initial immunity period is 4096 blocks, but `init_new_network` sets 5000 on each new subnet. [v509 runtime/src/lib.rs:1141-1141; st/subnets/subnet.rs:542-575; st/utils/misc.rs:572-575]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `MaxAllowedUids` defaults to 256 per subnet. [v509 runtime/src/lib.rs:1129-1213; st/lib.rs:1413-1417,3229-3231]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: The runtime's initial maximum allowed validators is 128, but `init_new_network` requests 64 for each new subnet. [v509 runtime/src/lib.rs:1135-1135; st/subnets/subnet.rs:542-575; st/utils/misc.rs:734-745]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `MaxDelegateTake` defaults to 11_796 (18%) and `MinDelegateTake` defaults to 0. [v509 runtime/src/lib.rs:1148-1234; st/lib.rs:1078-1094,1887-1893]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `MinBurn` defaults to 500_000 RAO and `MaxBurn` defaults to 100_000_000_000. [v509 runtime/src/lib.rs:1157-1242; st/lib.rs:1197-1207,3332-3340]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `Kappa` defaults to 32_767 (0.5 of 65535) per subnet. [v509 runtime/src/lib.rs:1128-1211; st/lib.rs:1401-1405,3204-3206]
- `LiquidAlphaOn` defaults to false; `AlphaValues` default to (45875, 58982). (live at snapshot: false on 132 of 140 subnets) [v509 st/lib.rs:1616-1632,3396-3409]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `NetworkRateLimit` (blocks between subnet registrations) defaults to 7200, or 0 in `pow-faucet` builds. [v509 runtime/src/lib.rs:1180-1260; st/lib.rs:1305-1312,2935-2937]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: The runtime's initial minimum allowed weights is 1024, but `init_new_network` sets 1 on each new subnet. [v509 runtime/src/lib.rs:1131-1131; st/subnets/subnet.rs:542-575; st/utils/misc.rs:587-590]
- `Yuma3On` defaults to false, but `init_new_network` calls `set_yuma3_enabled` with true on each new subnet. (live at snapshot: false on 90 of 140 subnets) [v509 st/lib.rs:1622-1626,3401-3404; st/subnets/subnet.rs:542-575]

## 7. Coldkey swap and other safety delays

- New coldkey swap announcements no longer apply; now `announce_coldkey_swap` and `announce_coldkey_swap_v2` fail `Deprecated`, and an existing announcement runs via `swap_coldkey_announced` only once `now >= when`, else `ColdkeySwapTooEarly`. [v509 st/macros/dispatches.rs:2472-2553]
- **UNVERIFIED (pending review)** (after one citation retry: critic: The statement leaves out conditions that change the result: a coldkey whose dispute block is nonzero fails with `ColdkeySwa...). never verified, proposed: `CheckColdkeySwap` fails an announced coldkey's calls with `ColdkeySwapAnnounced` except `swap_coldkey_announced`, `dispute_coldkey_swap`, `submit_encrypted`, `remove_announcement`, `clear_coldkey_swap_announcement`, announce and reservation release. [v497 st/guards/check_coldkey_swap.rs:41-82]
- `clear_coldkey_swap_announcement` fails `ColdkeySwapClearTooEarly` before `when` plus `ColdkeySwapReannouncementDelay`, and `CheckColdkeySwap` blocks it once the swap is disputed or root-locked. [v509 st/macros/dispatches.rs:2778-2805; st/guards/check_coldkey_swap.rs:12-82]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: A single-subnet hotkey swap, when `LastHotkeySwapOnNetuid` holds a nonzero block for that subnet and coldkey, fails `HotKeySwapOnSubnetIntervalNotPassed` until over `HotkeySwapOnSubnetInterval` (`24 * 60 * 60 / 12` blocks in production) after that block. [v509 st/swap/swap_hotkey.rs:778-803; runtime/src/lib.rs:1194-1194,1275-1275]

## 8. Deprecated / common traps

- **UNVERIFIED (pending review)** (after one citation retry: critic: The cited lines show `MinerBurned` being written, and its 'observational only' status rests on a comment; the cited part of...). last verified 2026-12-16: `get_shares_with_total_price` gates the raw EMA-price shares and `MinerBurned` does not scale a subnet's share of chain emission. [v508 st/coinbase/subnet_emissions.rs:42-85,359-442,443-532]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: `set_root_weights` no longer applies: `migrate_remove_root_weights` clears `Weights[ROOT]` and kills `RootWeightSettingEnabled`; now validators rebalance funds with `swap_basket` (call 150) or `swap_basket_many` (call 151). [v509 st/migrations/migrate_remove_root_weights.rs:8-91; runtime/src/lib.rs:2199-2207; st/macros/dispatches.rs:2394-2441]
- `SubnetOwnerCut` and `OwnerCutEnabled` no longer set the owner's emission, and their setters return `Error::Deprecated`; now the owner share is slot 2 of the per-subnet `SubnetEmissionWeights` vector, and zero disables it. (stopped applying at spec 480, live from spec 481 (2026-10-19)) [v509 st/lib.rs:2889-2927; au/lib.rs:1805-1815,3328-3340]
- User liquidity positions no longer apply: `add_liquidity`, `remove_liquidity`, `modify_position`, `toggle_user_liquidity` and `disable_lp` always return `Deprecated`, and user liquidity is permanently disabled. (stopped applying at spec 423) [v497 sw/pallet/mod.rs:213-270]
- SubtensorModule `set_tempo` (call 139) no longer changes tempo: it charges a fee and returns success without changing state; now use `AdminUtils::sudo_set_tempo`. (stopped applying at spec 431, live from spec 432 (2026-07-16)) [v509 st/macros/dispatches.rs:2928-2940]
- `swap_hotkey` (call 70) is deprecated; now use `swap_hotkey_v2` (call 72), whose `keep_stake` flag can leave the stake on the old hotkey. (stopped applying at spec 391) [v509 st/macros/dispatches.rs:887-931]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: The `BlockEmission` storage item is deprecated; now `calculate_block_emission()` derives each block's emission from total issuance. [v509 st/lib.rs:2127-2131; st/coinbase/block_emission.rs:21-35; st/coinbase/block_step.rs:7-25]
- **UNVERIFIED (pending review)** (re-check queued). last verified 2026-12-18: At spec 419 `get_shares` called `get_shares_flow`; now `get_shares_with_total_price` calls `evaluate_emission_gate`, which on its fast path normalizes `get_moving_alpha_price` EMA prices, gated when `PriceGateEnabled`. [spec-419 st/coinbase/subnet_emissions.rs:332-336; v509 st/coinbase/subnet_emissions.rs:42-48,359-435]

## 9. Changelog of live spec bumps

- spec 509 live 2026-12-18 (from 508): 2 PRs: #3501 #3505
- spec 508 live 2026-12-16 (from 507): 6 PRs: #3484 #3490 #2853 #3491 #3487 #3492
- spec 507 live 2026-12-15 (from 506): 1 PR: #3489
- spec 506 live 2026-12-15 (from 502): 21 PRs: #3479 #3478 #3475 #3476 #3474 #3473 (+15 more)
- spec 502 live 2026-12-11 (from 501): no PR merges
- spec 501 live 2026-12-10 (from 499): 17 PRs: #3423 #3429 #3415 #3428 #3426 #3427 (+11 more)
- spec 499 live 2026-12-08 (from 498): 11 PRs: #3381 #3395 #3383 #3393 #3392 #3388 (+5 more)
- spec 498 live 2026-12-03 (from 497): 9 PRs: #3369 #3380 #3364 #3370 #3366 #3363 (+3 more)
- spec 497 live 2026-11-26 (from 495): 3 PRs: #3367 #3362 #3361
- spec 495 live 2026-11-24 (from 494): 2 PRs: #3358 #3359
