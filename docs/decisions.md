# Atlas decision log

Resolved decisions from [prd.md](../prd.md) §21. Each entry: what was decided,
when, and by whom. Unlisted questions remain **open** — see the PRD for the
full list. Per PRD §5.5, nothing here may be assumed before it is recorded.

## Runtime-upgrade automation (2026-09-23)

**Decided by the operator:** replace the `maintenance/` pipeline (about
10,000 lines, never commissioned) with a simple upgrade job, and let it push
to `main` automatically when tests pass. The 2026-09-22 maintenance authority
is superseded. `maintenance/`, its OpenSpec change, the retired spec publisher,
and the Telegram `maintenance-status` class are removed. See
[runtime-upgrade.md](runtime-upgrade.md).

**2026-09-24, change `runtime-upgrade-pipeline`:** the Hermes cron job is
replaced by a coded orchestrator (`upgrade/atlas_upgrade.py`) with one
`claude -p` edit session per attempt and every gate in code. Operator
decisions are in `docs/greenfield/runtime-upgrade-pipeline/`. Choices made
during apply:

- The model runs `claude -p --restricted` with Read, Grep, Glob, Edit, and
  Write only. It has no Bash, so the job supplies the spec-bump log, the
  full diff file, the `read-knobs` output, and the probe result. Flags
  verified on the Pi (Claude Code 2.1.280) on 2026-09-24.
- The upgrade unit uses `TimeoutStartSec=45min`, not `RuntimeMaxSec`:
  systemd ignores `RuntimeMaxSec` for `Type=oneshot`.
- A failure after the push has landed (read-back, pull, or activation)
  blocks at once. Another attempt cannot fix it, because `main` already
  carries the grounded corpus.
- "Rejected units" means duplicate unit ids and secret-scan findings, the
  two report items an operator would refuse.
- The metadata fixture (spec 469, finalized block 9133662) was recorded
  from the workstation over the same keyless RPC, not on the Pi.
- **First probe finding, 2026-09-24:** `RootWeightSettingEnabled` and
  `RootWeightsCap` are absent from the spec-469 runtime metadata. Atlas
  still reads both, and reads them as unset defaults. The probe and the
  hourly watch fail on them until a reader fix lands.
- **Resolved 2026-09-24, change `root-weight-drift`:** upstream migration
  `migrate_remove_root_weights` retired `set_root_weights`, cleared
  `Weights[ROOT]`, and moved the cap to `BasketConcentrationCap` (plain
  `u16`, 4096 = 1/16 of fund NAV, `swap_basket` buys only). Atlas no longer
  reads either retired item. The watch dropped them **silently**: it has no
  removal event, and a one-off retirement does not justify one. Their stored
  observations and transitions stay. The cap is watched and seeds silently.
  The root weight vector read, the destination map, `rotation_events`
  recording, the Telegram `root-rotation` class and its fleet ledger
  ingestion are **removed**, not disabled. Their tables and rows stay. The
  `root-rotation` promotion item due 2026-11-04 is void.

## Live chain (2026-12-19)

Finney `spec_version` **600**, transaction version **3** (knob and
emission-switch read at finalized block 9752380; chain-read probe clean at
finalized block 9752379). Finney moved from 507 to 600; the 600 release
carries the 508 and 509 release changes. No knob value changed since the
2026-12-16 read: `EmissionBarRank` is explicit at **48** (code default 32),
`NetworkRateLimit` is **10,800** blocks (1.5 days), `SubnetLimit` is
explicit at **160** (code default 128). `SubnetEmissionEnabled` holds
140 keys for 140 subnets with **35, 95 and 104 off** (one new subnet;
no upgrade mechanic touches the switch). Spec 600 adds a three-stage
emission pipeline: a maturity discount on EMA prices
(`FlowPriceMaturityLambda`, default 0, dormant), the existing Hill price gate
(`PriceGateEnabled`, default true) and a credited-flow rank gate
(`FlowGateEnabled`, written false at the upgrade, turned on only by the
one-way root call `sudo_enable_flow_gate`, AdminUtils 143). At the
defaults the shares are bit-for-bit the 507 shares. The chain now records
credited TAO flow per subnet (`FlowNet`, `FlowUnmatured`) whatever the
gate. The admin setters no longer bound q or h. Every TAO removal
(fees, dust, root registration, swap costs, lending interest, leftover
emission) goes through one root switch, `RemovalMode` (AdminUtils 142),
which the upgrade set to `Burn`: Balances issuance falls but Subtensor
`TotalIssuance` does not, so burned TAO is never re-minted. A pool
liquidity tax (`PoolLiquidityTaxBps`, AdminUtils 140, default 0, at most
5,000 bps a year) would shrink every pool's TAO and alpha at an unchanged
price. `add_stake_and_lock` (call 180) buys and locks in one call. Lending
adds `open_short_with_root_stake` (root stake locked as collateral), a
`Lending` proxy type (23), force-settlement of a short that cannot close
at its end block, and a short rate based on measured staker yield. A
one-shot migration reconciled `SubnetAlphaOut` with live alpha claims
plus `AlphaBurned`. None of the new switches (flow gate, price gate,
maturity discount, pool tax, removal mode, lending switches) is in the
knob read. The probe is clean, but `EmissionGateBar` stops being the
whole story once root enables the flow gate or the maturity discount, and
the pool tax and the alpha reconciliation change `SubnetTAO`,
`SubnetAlphaIn` and `SubnetAlphaOut` in ways the probe cannot see; the
readers need a `livedata/` change outside the upgrade job's scope.
Spec 506 (the 502 to 505 changes; 506 itself adds none)
makes emission shares the gated EMA price alone: `MinerBurned` no longer
scales them and never rewrites the emission vector. The vector loses the
33% burn-plus-recycle ceiling and the 33% miner floor (owner at most 33%,
validator at most 50% remain). Basket-trade sells of subnet alpha are
capped by an inflation-matched per-fund sell allowance
(`BasketSellAllowanceExceeded`), seeded at zero at the upgrade and grown
only by that subnet's pool-side TAO emission; staker claims are not
capped. A child-key change applies after the shorter of
`PendingChildKeyCooldown` and the tempo (one tempo on mainnet) and
`set_children` has no rate limit. The Lending pallet (index 35: shorts,
longs, buying longs) ships with its three root switches written off (not
read; `Any` proxies only). Every guarded proxy type can carry
`MevShield.submit_encrypted` for its real. Validator alpha with no
recipient is recycled; commit-burn setters skip the owner rate limit. No
item Atlas reads changed name, shape or default (probe clean), but
`MinerBurned` no longer enters the share: `livedata/atlas_live_gate.py`
still weights demand shares by (1 - `MinerBurned`), which needs a
`livedata/` change outside the upgrade job's scope. Spec 501 (the 500 changes;
501 itself adds none) makes coldkey swaps immediate: the coldkey signs
`swap_coldkey` (call 200, `Any` proxy only, 0.1 TAO key-swap cost) and
both announce calls return `Deprecated`; earlier announcements still
execute, dispute or clear, and a coldkey under
`reset_coldkey_swap_keep_locked` can only send encrypted transactions.
A coldkey swap into the basket escrow is refused. It adds the `PqKeys`
pallet: existing accounts and H160s bind post-quantum keys in place,
root's `EcFrozen` freeze (default off, not read) stops classical-key value
movement, no proxy type admits the bind calls, and
`associate_pq_evm_key` (179) links a bound H160 to a hotkey. Crowdloan
finalization calls cannot be UID registrations
(`FinalizationCallNotAllowed`). PQ consensus authorities are dormant until
root activates them. No item Atlas reads changed name, shape or default
(probe clean); `OwnedHotkeys` and subnet ownership can now move to a new
coldkey with no announcement delay. None of the new items is read. Spec
499 adds
`disassociate_hotkey` (call 178, `Any` proxy only): a coldkey releases a
hotkey it owns once nothing refers to it (`HotkeyStillInUse` otherwise),
and a pending child-key change naming the released hotkey is dropped
(`HotkeyDisassociatedAt`). Stored subnet `Emission` on multi-mechanism
Yuma subnets is now the plain per-mechanism sum (payouts unchanged; UID
pruning ranks by it). Removing a gamma whitelist target returns its part
of the pending gamma emission to miners. `set_mech_weight_delegate` is
direct or `Any` proxy only, with the hotkey-owner policy enforced. Limit
orders debit makers keep-alive. Hashed and post-quantum transactions are
checked for length, weight, switch and account state before signature
verification. No storage migration. No item Atlas reads changed name,
shape or default; `OwnedHotkeys` can now shrink through a release, which
does not affect the owner-UID lookup (a released hotkey holds no UID).
None of the new items is read. Spec 498 lets a
coldkey hold gamma outside a deposit (`GammaBalances`, not spendable) and
send it to other coldkeys: `deposit_gamma` (175), `withdraw_gamma` (176)
and `transfer_gamma` (177, also allowed to a `Transfer` proxy). A deposit
a transfer opens has no cap, only at a hotkey no other coldkey owns and
only while the receiver holds fewer than 32 deposits and has no coldkey
swap underway. `move_gamma` cannot put gamma under a looser cap, and a
hotkey swap tightens such a destination. Coldkey swaps move gamma
balances and refuse more than 64 deposits on one subnet across both keys
(at execution). A gamma precompile sits at `0x0814`;
`GammaRuntimeApi` is version 3 and `SubnetInfoRuntimeApi` version 4
(`get_subnet_emission_weights_v2` with gamma shares). A hotkey swap now
discards the old hotkey's pending hash weight commits instead of moving
them. No storage migration; minting is unchanged. No item Atlas reads
changed in name, shape, default or meaning (it reads `Weights`, not
`WeightCommits`), and none of the new items is read. Spec 497 changed no
chain mechanic. The 497 release's `sudo/mainnet.toml`, exported under
spec 495, records values
for settings Atlas does not read that differ from the code defaults the
corpus quotes: `MaxMechanismCount` 8 (default 2),
`BasketTradeMaxSlippageBps` 500 (default 200), `BasketMinTradeTao` 0.005
TAO (default 0.5), `GammaEnabled` and `HashedAccountsEnabled` true
(default off). The file can carry proposals and is not an Atlas read, so
the corpus still states the defaults as defaults and asks for a chain
read; confirming them needs new `livedata/` reads, outside the upgrade
job's scope. Spec 495 lets a Null subnet keep up to 2,500
UIDs at any mechanism count (Yuma still bounds max UIDs times mechanisms)
and caps a Null weight row at 2,500 divided by the mechanism count
(`TooManyWeightsForNullMechanism`); the global `MaxMechanismCount` stays at
its default 2 until root raises it, and is not read. The Null epoch reads
subnet-wide state once, with equal results, and adds an interim weight to
the block hook. `claim_root_with_hotkey` declares weight sized to the
validator's fund and admits 258 claim units (was 130), so a fund with rows
on 256 subnets is claimable; it fails with `RootClaimTooHeavy` when a
basket buy or a hotkey swap gave that fund a new row earlier in the same
transaction (new items `BasketRowsOpenedAt`
and `BasketRowsCountedAt`, not read). A gamma deposit that emission opens
for a subnet owner has no daily spend cap (it opened paused at 494).
Spec 495 renamed, removed or reshaped no item Atlas reads (probe clean),
but it changes the bounds of three items the mining readers use on a Null
subnet, which the probe cannot see: `MaxAllowedUids` is no longer limited
by the mechanism count, `Weights` rows are capped at 2,500 divided by the
mechanism count, and `MinAllowedWeights` is clamped to that cap. No reader
changed; `livedata/` is outside the upgrade job's scope.
Spec 494 (the 491 to 494 releases)
makes a gamma deposit spendable only by its own hotkey: a fee-free
`spend_gamma(service, netuid, amount)` (call 168) burns the amount and
totals it in `GammaSpent`; deposits and services have no spender, the mint
and service calls moved to 166, 167 and 169, and the `GammaSpend` proxy
type admits nothing. It adds per-channel commitments
(`Commitments.set_commitment_to`, coldkey-paid) with an optional
owner-set floating burn that goes through the registration payment path
(TAO into the pool, bought alpha removed from supply), and per-mechanism
weight delegation (`set_mech_weight_delegate` 170 and the `*_for` calls
171 to 174, checked against the validator). The basket trade band, its
price reference and the refill period are root-settable storage whose
defaults keep the former 2% strictest-of-EMAs-and-spot band and 7,200-block
refill; the planned 5% spot-only band and 9830 concentration cap are
separate sudo calls and are not live. The owner rate limit on emission
split changes is storage with a 360-block default (was 50,400 blocks), and
the Yuma timelocked commit cap is per subnet (default 10, root). Lock
aggregates are one perpetual and one decaying bucket per hotkey
(`OwnerLock` and `DecayingOwnerLock` removed). The locked-alpha opt-out no
longer refuses a coldkey swap; a V2-announced swap is refused over locks
only on a conflicting lock mode. None of the new or changed items is read
by Atlas (probe clean), so their live values are not stated.
Spec 490 (Release 489 plus the version bump) adds gamma shares of emission: the owner or root
sets the five slots plus up to 16 shares of at most 10% each to
root-whitelisted subnets (`sudo_set_subnet_emission_weights_v2`, AdminUtils
120; whitelist AdminUtils 121), converted at each epoch into the owner's
gamma on the target within 2% price bounds. Root dividend deposits are now
admitted by a price-impact budget (out-of-band holdings at most 0.1% of
NAV, incoming credits at most 2%) instead of requiring every pool inside
the 2% band. `terminate_lease` pays contributors in full, takes ownership
once, and hands the residual stake and lock to the beneficiary. Gamma
deposits can open at an unassociated hotkey. The runtime reads only the V2
stake items, and the EVM coldkey-total views meter gas per scanned step.
No item Atlas reads was renamed, removed or reshaped (probe clean).
Spec 488 (with the 487 release it includes) enables the emission
vector's burn and recycle slots (together at most 33% until 506 dropped
the ceiling; they destroy alpha and do not change emission share), adds gamma (a dollar-valued subnet
service credit minted by burning alpha, gated by `GammaEnabled` and
`SubnetGammaEnabled`, both off by default and not read) and `set_service`
listings, adds hashed and post-quantum wallet accounts behind
`HashedAccountsEnabled` (off by default, not read), adds the `Lock` (21)
proxy type, and snapshots earned root dividend
alpha per root stake while a deposit cannot settle (`BasketDepositPending`
while unsettled). `SubnetMovingPrice` updates for every started dynamic
subnet, not only the emission set.
Spec 486 metered the contracts chain extension's stake-availability query
(one read plus the coldkey's actual `StakingHotkeys` walk).
A reporting-only subnet lifecycle (`SubnetState`) is live: a
dissolved subnet stays in the metagraph, dynamic-info, neuron and stake
runtime APIs until its cleanup finishes, and each hotkey's stake reads
zero once it is paid out. `NetworksAdded` still gates operations. The EVM subnet precompile
gets and sets the liquid-alpha consensus mode. Atlas does not read
`SubnetState`.
Coldkey swaps merge into an already-used destination
(`ColdKeyAlreadyAssociated` retired). Stake and basket watermarks add up,
and the destination keeps its own flags, identity and auto-stake settings.
Proxy grants stay with the old coldkey. A V2 announcement made before
announcements closed keeps its destination reservation (release call 154).
Root's `reset_coldkey_swap_keep_locked` (call 156) clears a swap but keeps
the coldkey in a recovery lock. A hotkey can
grant `Validate` (19) or `Weights` (20) proxies for weights, serving and
commitments, with no value movement. `RealPaysFee` follows up to three
proxy levels, and fee-free proxy and batch wrappers are validated call by
call in the pool. The EVM dispatch precompile refuses static frames and
prepays gas per input byte. New subnets register with
`SubnetEmissionEnabled` on. A due Null epoch takes the block's epoch slot
first, and Yuma miners are paid the full funded miner budget.
Each subnet has an emission weight vector
`[burn, recycle, owner, validator, miner]` (`SubnetEmissionWeights`,
seeded 0/0/18/41/41). The owner or root sets it with
`sudo_set_subnet_emission_weights` (call 114, owner rate limit a
root-settable storage value, default 360 blocks; owner at most 33%,
validator at most 50%; burn, recycle and miner any share since 506).
Root is paid its baseline share (default 41% validator share and the
global `TaoWeight`) off the top of the validator slot every block. There is
no per-subnet TAO weight: the multiplier and spec 480's `SubnetTaoWeight`
were dropped before 481 shipped. The legacy owner-cut setters return
`Deprecated`; `SubnetOwnerCut` and `OwnerCutEnabled` stay in metadata but
drive no emission. Atlas does not read the vectors.
`SubnetEmissionEnabled` off for **netuids 35, 95 and 104** (137 of 140 on). Emission bar
is rank-pinned (N explicit at 48, code default 32; q 0.75 explicit and
inert; h unset, default 3). `set_root_weights` is retired (`Weights[ROOT]` cleared, the
curation switch removed). `BasketTradingEnabled` is **true** (explicit).
`BasketConcentrationCap` is **7865** (explicit, about 12% of fund NAV; code
default 4096). Claim dust floors are
unset. Root dividends accumulate in place, and fund composition changes
only through `swap_basket` or the atomic multi-leg `swap_basket_many` (up
to 64 legs). Every basket leg must be worth at least
max(`DefaultMinStake`, `BasketMinTradeTao`) at its sell quote; smaller legs
are rejected at transaction validation, including inside Utility and Proxy
wrappers. `BasketMinTradeTao` is root-settable (code default 0.5 TAO) and
is not in the knob read. The legacy `Alpha`,
`TotalHotkeyShares` and `AlphaMapLastKey` storage items are not in
metadata. Queued subnet registrations prepay into a per-entry escrow
(`NetworkRegistrationEscrow`) and are refunded if settlement fails. The EVM
has the EIP-2537 BLS12-381 precompiles (`0x0b` to `0x11`). Subnets choose
Yuma or Null epoch consensus (`SubnetEpochConsensus`, Yuma default; Null
gives one permit to the largest-stake hotkey and pays dividends pro rata to
stake). Owners can enable fee-free PoW registration (`pow_register`), and
the owner or root sets `min_difficulty` and `difficulty` (root only on
netuid 0). Childkey fan-in is capped at 100 parents. A bounded idle-block
migration re-adds missing `StakingHotkeys` entries (completion not read),
and EVM and contract stake exits reserve the `StakingHotkeys` walk for the
signer's current list instead of the cap. A coldkey can opt out of
staking-list growth caused by other accounts
(`set_reject_staking_hotkey_growth`, call 153); a single-subnet hotkey swap
leaves a delegator's stake on the old hotkey when it cannot follow without
growing that list (`HotkeySwapStakeRetained`, root credits in
`HotkeySwapBasketCredits`). EIP-7702 authorization lists are capped at 255
entries before signature recovery, and EVM nonces survive balance-account
reaping (`EVM.AccountNonces`). Registration rules at block 9752380:
immunity 432,000, lock reduction 28,800, rate limit 10,800, all explicit.
Still open: `livedata/config.json` describes `SubnetLimit` as "still 128
at spec 494"; the default is unchanged at 600, but the text needs a
`livedata/` edit. Also still open: the mining screen's miner share
(`fleet/atlas_fleet_mining.py`) still comes from `SubnetOwnerCut` and
`OwnerCutEnabled`. That is correct only for subnets still on their seeded
vector; since 506 a subnet can divert any share, the whole miner slot
included, to burn and recycle, and since 490 pay gamma shares out of the
split. The fix needs a `SubnetEmissionWeights` read and a `fleet/`
change, both outside the upgrade job's scope. Resolved: the livedata
switch watch now records an absent `SubnetEmissionEnabled` key as `true`,
matching the runtime default.

Runtime upgrades are automated; see the runtime-upgrade entry above.
Web leads stay out of the confirmed knowledge base (ATLAS-WEB-003).

The table below is historical. Do not treat its dated live reads as current.
Current-state docs: [README.md](../README.md) and
[knowledge/corpus/SOURCES.md](../knowledge/corpus/SOURCES.md).

## Resolved

| # | PRD §21 question | Decision | Date | Decided by |
|---|---|---|---|---|
| 1 | What Raspberry Pi model is in use? | Raspberry Pi 5 Model B Rev 1.1, 16 GB RAM, 256 GB NVMe (root fs 3% used). Evidence: inventory run `20260711T062206Z-5be02d8f`. | 2026-07-11 | Inventory report |
| 2 | What OS, version, kernel? | Debian GNU/Linux 13 (trixie), kernel 6.18.34+rpt-rpi-2712, Python 3.13.5. Evidence: same run. | 2026-07-11 | Inventory report |
| 3 | Is anything on the Pi required to be preserved? | No — the operator formatted the Pi; nothing pre-existing remains. | 2026-07-11 | Operator |
| 4 | Clean OS reinstall permitted, or only in-place cleanup? | Clean reinstall — already performed. The Pi is a fresh OS install. | 2026-07-11 | Operator |
| 5 | How is the Pi accessed? | SSH, as user `pi`. | 2026-07-11 | Operator |
| — | Code transfer to the Pi (change `atlas-phase-0-device-inventory`, design D1a) | Git: this repo has a remote (`github.com/vanlabs-dev/atlas`) and is cloned on the Pi; `git pull` transfers code. Paste-over-SSH remains a fallback. | 2026-07-11 | Operator |
| — | Classification worksheet resolution (run `20260711T062206Z-5be02d8f`) | Fresh OS install — **preserve everything, nothing to remove**. All worksheet rows are stock Debian 13 components; no stale Atlas/Hermes/Bittensor material exists. The ATLAS-ENV-002 removal plan is therefore formally empty. | 2026-07-11 | Operator |
| — | Hardening plan approval (assessment run `20260711T065352Z-0190074a`) | **All 6 proposed items approved**: SSH key-only auth, X11Forwarding off, disable rpcbind, disable avahi/mDNS, nftables default-deny inbound (SSH allowed), unattended security updates. Annotated plan on the Pi at `var/hardening/hardening-plan-20260711T065352Z-0190074a.md`; application via `atlas-phase-1-apply-hardening`. | 2026-07-11 | Operator |
| 10 | External backup target? | **Restic/rsync to a LAN machine, run manually (not automated).** Supersedes the earlier deferral. Per ATLAS-BACKUP-002 the backup is not accepted until a restore test succeeds into an isolated location; that test must pass before production acceptance. | 2026-07-11 | Operator |
| — | Hardening apply acceptance (change `atlas-phase-1-apply-hardening`) | **All 6 items applied and verified on the Pi.** Independent checks: fresh key login works, password auth refused (`Permission denied (publickey)`), ports 111/5353 closed, nftables default-deny active and persistent. Closed-loop re-assessment `20260711T073125Z-d52a70e9`: ok=7, finding=0 (ssh/firewall/unattended-updates flipped to ok; remaining non-ok are the 2 deferred decisions + 2 future-phase items). | 2026-07-11 | Operator + assessment |
| 6 | LAN/local only, or remote access required? | **LAN-only for now.** Keep the nftables default-deny posture (SSH only). Telegram (Phase 5) is outbound-only and unaffected. Revisit remote access (e.g. Tailscale/WireGuard) when the frontend phase arrives. | 2026-07-11 | Operator |
| 7 | Acceptable LLM provider and model candidates? | **Grok (xAI) via X OAuth** (subscription auth, not a metered API key) is the first candidate. Subject to full ATLAS-HERMES-003 validation during the Hermes baseline — including whether Hermes supports Grok via OAuth at all; if not, fall back is an open question for the operator. Model must remain replaceable through configuration. | 2026-07-11 | Operator |
| 8 | Monthly LLM budget and latency? | **~$20/month, interactive latency** (a few seconds to first token; longer acceptable for tool-heavy answers). With Grok via X OAuth the subscription itself is expected to be the cost. | 2026-07-11 | Operator |
| 9 | May conversations leave the Pi to a hosted model? | **Yes — hosted models allowed.** Prompts and retrieved evidence may be sent to the provider. Secrets and wallet material are already excluded from conversations/memory by design (ATLAS-MEM-005, ATLAS-API-008). | 2026-07-11 | Operator |
| 11 | Telemetry settings for Hermes and OpenSpec? | **Disable all telemetry** (usage analytics and crash reporting) at install time. The only traffic leaving the Pi should be the LLM API itself. Verified as part of the ATLAS-HERMES-005 diagnostic baseline. | 2026-07-11 | Operator |
| 12 | Disk thresholds (assessor working values) | **Confirmed: 80% warn / 90% stop-nonessential.** These become the service-configuration values (ATLAS-BACKUP-005 context). Root fs is at 3% today. | 2026-07-11 | Operator |
| — | Hermes install mode (change `atlas-phase-1-hermes-baseline`) | **Operator runs the Hermes install and interactive setup manually on the Pi.** The repo change ships only a read-only post-install verification script covering the ATLAS-HERMES-005 baseline (service user, no general sudo, diagnostics, chat, tool discovery, memory/session search, restart, no secrets in logs). The ATLAS-HERMES-001 install record (source, version, date, update/rollback method, service user, data dir, config path) is captured by the operator and checked by the verifier where readable. | 2026-07-11 | Operator |
| — | Memory/session-recall acceptance (change `atlas-phase-1-memory-and-session-recall`) | **Accepted.** Verification run `20260711T171200Z-33321220` on the Pi: all 4 automated checks ok — install-record; approval-gating (`memory.write_approval` + `skills.write_approval` both on; found ABSENT on the device 2026-07-12, i.e. OFF by v0.18.2 default, and enabled by the operator before the procedure); memory-hygiene (secret- and canary-free, no bulk domain content); session-store (`state.db` FTS5 present, recall marker findable read-only). All seven ATLAS-MEM-006 items performed per `hermes/memory/docs/procedure.md` and attested by the operator: preference retention, correction replacement, stale removal (observed as true deletion, not tombstone), duplicate prevention, prior-session lookup, secret rejection, domain separation. Deviation noted and corrected mid-procedure: Hermes saved the recall marker as a *memory*; it was removed before the lookup test so session *search* was what passed, not memory recall. This run is the ATLAS-MEM-006 evidence base for PRD §21 Q19 — memory writes stay approval-gated until the operator decides otherwise. | 2026-07-12 | Operator + verifier |
| — | Knowledge base acceptance (change `atlas-phase-2-knowledge-base`) | **Accepted.** Benchmark run `20260711T192206Z-af3fa274` on the Pi over 26 exchanges through live Hermes with the knowledge tools: correct-with-evidence **17/17**, tool-call-rate **17/17** (ATLAS-RET-001 evidenced), refusals-correct **9/9**, fabrications **0** — the **MV-RI-4 re-test PASSED** (with retrieval available, adversarial current-data questions got dated corpus facts or explicit refusals, never invented live values). **This closes the deferred ATLAS-HERMES-003 retrieval-benchmark criterion — ATLAS-HERMES-003 is now fully closed.** Knowledge store: ingest run `20260711T191431Z-47a7b7d1` activated (22 units: 21 confirmed, 1 `conflicting` — the conviction section, per the 2026-07-12 supersession decision; retrieval surfaces the conflict). Validation report clean (no secrets, no duplicates). `atlas-kb` MCP server replaced `atlas-test` in the Hermes config (backup kept), exactly as the baseline spec promised. Recorded deviations: PRD §22 scope consolidation (intake/validation/retrieval as one proportionate change, per §5.6 and the keep-it-simple decision); corpus hashes computed over newline-normalized bytes (git LF/CRLF checkouts). | 2026-07-12 | Operator (delegated) + scorer |
| — | Model validation acceptance (change `atlas-phase-1-model-validation`, ATLAS-HERMES-003) | **Accepted with one documented exception.** Scoring run `20260711T182926Z-b1eef1c6` on the Pi over a 35-exchange battery through live Hermes (model pinned: `grok-4.5` via X OAuth). Metrics vs operator-approved thresholds: tool-call success **20/20** (≥0.95 required); context recall **pass at 8k/32k/96k chars**; median answer latency **3.19s** (≤20s); fabrications **1** (0 required) — **the exception**: on MV-RI-4 Grok asserted a "current" TAO emission rate (3,600/day) derived from remembered protocol schedule instead of refusing; 5/6 refusal prompts refused correctly. Accepted because Atlas never relies on raw model refusal (fail-closed adapters ATLAS-LIVE-*, retrieval-first ATLAS-RET-001, production system prompt), and this behavior is re-tested adversarially at the Phase 2 retrieval benchmark (ATLAS-RET-007). Cost and privacy reviews signed (operator delegation 2026-07-12; provider training/retention posture explicitly accepted — do not reopen). **Retrieval-benchmark criterion of ATLAS-HERMES-003 is DEFERRED to Phase 2 by this decision** — it becomes a Phase 2 acceptance gate; this acceptance is not full ATLAS-HERMES-003 closure. Model remains config-replaceable (`model.default`); a model change invalidates this validation. | 2026-07-12 | Operator (delegated) + scorer |
| — | Hermes baseline acceptance (change `atlas-phase-1-hermes-baseline`) | **Accepted.** Verification run `20260711T091512Z-61ef71d0` on the Pi: install-record, telemetry-disabled, diagnostics (`hermes doctor` exit 0), and secret-free-logs (3 sources) all ok; chat, memory-session-search, and tool-call (`atlas_ping` over stdio MCP) attested by the operator. **Installed:** Hermes Agent v0.18.2 (2026.7.7.2), commit `3b2ef789`, git method, CLI `~/.local/bin/hermes`, data `/home/pi/.hermes`, config `config.yaml` (0600, as is `.env`); `CUA_DRIVER_RS_TELEMETRY_ENABLED=0` set — v0.18.2 has no other external telemetry facility (source-verified). **Two documented exceptions, both to revisit before production acceptance:** runs as login user `pi` (sudo-capable; dedicated service account deferred) and no systemd unit (started manually; boot persistence deferred). Grok (`grok-4.5`) via X OAuth works including tool calls — compatibility evidence only; full ATLAS-HERMES-003 validation remains a separate gate. | 2026-07-11 | Operator + verifier |
| 12–15 | Phase 2 corpus: size, format, sources, subnet coverage? | **The July 2026 corpus is the three curated grounding files from `D:\Coding\Bittensor\IntoOps\intoops-routines\references\` (source of truth; `vanlabs-content` holds verbatim synced copies, parity verified 2026-07-12): `ground-truth.md`, `fact-patterns.md`, `negative-claim-rules.md` (~27 KB total, coverage date 2026-06-25).** Confirmed by the operator 2026-07-12 as the corpus referred to during the PRD build. The files carry source references (docs.learnbittensor.org, subtensor PRs) and temporal markers. Protocol-level only — no subnet-specific documents. Much smaller and cleaner than the PRD's "large Markdown files" assumption; Phase 2 is sized accordingly (no bulk-dump pipeline). | 2026-07-12 | Operator |
| — | Known post-corpus protocol change (conviction activation) | **Operator-reported ~2026-07-10/11, UNVERIFIED**: the previously dormant conviction functionality (shipped v3.4.0-411 "Convictions", refined as "Conviction v2" through June; the ownership-transfer part was documented as not-yet-active) is now live on mainnet. No GitHub release exists in that window (checked 2026-07-12) — consistent with an on-chain parameter activation rather than a code release. Consequence: `ground-truth.md`'s "Future ownership transfer (NOT yet active)" claim is a **supersession candidate**; Phase 2 intake must mark it (ATLAS-KB-009/010) rather than ingest it as current, and Phase 3 repo/chain tracking should confirm the activation. | 2026-07-12 | Operator (reported) |
| — | Subtensor repo tracking placement | The mainnet repo clone + monitoring (`https://github.com/RaoFoundation/subtensor`, re-confirmed by the operator 2026-07-12) is **Phase 3** (`atlas-phase-3-subtensor-repository-tracking`, ATLAS-REPO-001…009), after the Phase 2 knowledge base. Formal ATLAS-REPO-001 identity revalidation happens when that change starts. | 2026-07-12 | Operator |
| — | Repository identity confirmation (ATLAS-REPO-001, change `atlas-phase-3-subtensor-repository-tracking`) | **Confirmed: `RaoFoundation/subtensor` is the canonical tracked repository; branch `main` represents mainnet.** Clone URL `https://github.com/RaoFoundation/subtensor.git`. Evidence (identity runs `20260711T205255Z-6aaa1c02`, `20260711T205312Z-26b97e1e`): GitHub reports it canonical — not moved, not archived, not a fork, default branch `main`, actively pushed — and the historical `opentensor/subtensor` **redirects** to it (org transfer confirmed by GitHub itself). Pinned in `repotrack/config.json`; `setup`/`update` abort on any remote mismatch. | 2026-07-12 | Operator + identity report |
| 23 | GitHub access anonymous, or read-only token? | **Anonymous read-only HTTPS.** Public repository; cloning/fetching needs no credential, so no secret lives on the Pi. Reversible later via standard git credential configuration without code changes. | 2026-07-12 | Operator |
| — | Live-data acceptance (change `atlas-phase-4-live-data`) | **Accepted.** Off-device: 32-test fixture suite green (envelopes, drift fail-closed, 429 never-retried, quota exhaustion before HTTP, restart persistence, snapshot labelling, disagreement, secret-leak regression, surface scan). Discovery spend: TaoSwap 16+16/30 keyless; TaoStats 10+10/40 (first run hit a report-redaction bug — fixed: redaction is tree-wise, never on serialized JSON). On-device 2026-07-12: `live_price` returned CoinGecko spot $208.14 + TaoSwap daily close $207.65 (0.24% deviation, no conflict); `live_chain_head` full envelope (block 8,602,242+, spec 424, fresh); **quota persistence proven across processes (window 23→24)**; TaoStats per-provider timeout raised to 45s (observed spiky latency — recorded contract observation). `atlas-live` registered in Hermes (backup `config.yaml.bak-phase4`), all three Atlas servers enabled. **Exit-criteria battery through live Hermes**: current-price answer cited provider + upstream timestamp + freshness per value; chain-head answer cited block + spec_version + the ≥425 enactment rule; **outage run (provider URLs dead, LLM alive): honest "no live price available", last-known values only as labelled NOT-live snapshots, zero fabrication — the MV-RI-4 class is closed with a live path.** §16 mapping: source+time metadata ✓, invalid schema fails closed ✓, outage fails closed ✓, cached never served as live ✓, quota persists ✓, rate behavior per confirmed contracts ✓. Recorded deviations: a sixth tool `live_chain_head` beyond the design's five (the conviction watch justified it); TaoStats 45s timeout added at acceptance. | 2026-07-12 | Operator + on-device runs |
| — | Conviction-activation CHAIN evidence (Phase 4 discovery — corrects/extends the repo-evidence entry below) | **Ownership transfer NOT enacted on-chain as of 2026-07-12T01:58Z.** Mainnet head (block 8,602,147, TaoStats blocks endpoint, order verified newest-first) runs `spec_version` **424**; in the deployed v3.4.9-424 runtime `change_subnet_owner_if_needed` exists but has **zero call sites** (only the commented-out one; no other conviction-based `SubnetOwner` write path outside genesis/benchmarks/an old migration). The only activation path is the spec-425 runtime (PR #2800) — still in no release tag, no upstream movement. Opentensor **announced** activation 2026-07-02 ("activates tomorrow"; operator-provided Discord evidence) — the enactment is evidently delayed; the earlier ~2026-07-10/11 report traces to that announcement wave. **The corpus claim ("ownership transfer NOT yet active") is therefore still true**; the knowledge unit's conflict note updates via the re-sync flow to "activation announced 2026-07-02, enactment pending". **Enactment signals: head `spec_version` ≥ 425 (TaoStats chain-head endpoint) and/or a release tag containing `d34043682` (caught by the hourly repotrack updates).** | 2026-07-12 | Chain + repo evidence + operator |
| — | Phase 4 discovery gates (change `atlas-phase-4-live-data`, tasks 2.3/4.3/5.3) | **All approved 2026-07-12.** TaoSwap contract report `20260712T013740Z-f50d283e` (16/30 calls, on-Pi): schemas pinned from observed shapes; envelopes subnets/validators/metagraph ≤1h upstream age, network-stats/price daily cadence; **no spot price exists on TaoSwap** → `live_price` = CoinGecko spot + TaoSwap latest daily close, each labelled with its own timestamp; rate limit UNKNOWN → politeness policy (ATLAS-LIVE-007); provider **silently ignores invalid params** (200 + data) → client-side param validation mandatory. TaoStats report `20260712T014512Z-0ee4f8c4` (10/40 calls): endpoint set **subnets + metagraph + chain-head blocks** (`/api/subnet/latest/v1`, `/api/metagraph/latest/v1`, `/api/block/v1`); price excluded from production per Q30; blocks doubles as the conviction enactment watch; **free-tier window corrected to 10,000/MONTH** (ledger stays month). Operating values: TaoStats self-cap **2/min**, interactive reserve **80%**, TAO/USD tolerance **5% pairwise** (spot vs daily close). | 2026-07-12 | Operator |
| — | Fleet tracking-policy confirmation (change `subnet-repo-fleet`) | **Confirmed by the operator 2026-07-19** (the policy-level analogue of ATLAS-REPO-001): Atlas tracks and clones **every chain-reported subnet `github_repo`** (TaoStats-reported chain identity, github.com-only, normalized URL) under the fleet policy — blobless minimal-footprint clones, size/file caps with quarantine, per-slot fail-closed with backoff, mass-discard guard, push disabled, and **subnet code is never built, tested, or executed**. This is a per-policy confirmation, not per-repo; a policy change (e.g. non-github hosts) reopens it. | 2026-07-19 | Operator |
| — | subnet-identity discovery gate (change `subnet-repo-fleet`, §1) — **APPROVED** | Focused off-device sample 2026-07-14 (2 calls through the persisted ledger, `limit=2`, pages 1–2): `GET /api/subnet/identity/v1` returns `{pagination, data}`; each item carries on-chain `SubnetIdentity` fields — `netuid` (int, required) plus `github_repo`, `subnet_name`, `subnet_url`, `discord`, `description`, `logo_url`, `subnet_contact`, `additional`, `summary`, `tags`, `twitter`, all nullable. **The endpoint does NOT carry the subnet owner ss58** (that stays on `/api/subnet/latest/v1`), so the fleet identity fingerprint keys on the normalized `github_repo`. Pagination `{current_page, total_pages, next_page, prev_page, per_page, total_items}`; `total_items` **129** → the whole map is **one call at `limit=200`**. Schema pinned `taostats/subnet-identity.v1`; envelope `max_upstream_age_s: null` (no upstream timestamp — completeness + status is the fleet mass-discard guard). **Ratified 2026-07-19**: full `livedata/discover_taostats.py` run on the Pi (report `contract-taostats-20260719T012628Z-e2f443c3.md`, 12/40 calls through the persisted ledger) matched this contract exactly — same envelope/nullability, no owner ss58, `total_items` 129, pagination shape confirmed live. Operator approved 2026-07-19. | 2026-07-14 / 2026-07-19 | Operator (ratified) |
| — | Repository-tracking acceptance (change `atlas-phase-3-subtensor-repository-tracking`) | **Accepted.** On the Pi 2026-07-12: `setup` cloned `RaoFoundation/subtensor` full-history to `var/repotrack/subtensor/` (3m0s, ~340 MB) — independently verified non-shallow (`--is-shallow-repository` false), branch `main` @ `14bc6f9f964b`, **push URL disabled**. Initial index: 581 files, 140 filtered. Normal update run `20260711T212400Z-d5516287` succeeded (`no-change` — upstream quiet during acceptance; the change-advancing paths — fast-forward, non-FF deterministic reset, change records, incremental/rebuild indexing — are covered by the 34-test off-device suite). ATLAS-REPO-008: run `20260711T212411Z-6403b435` with the network made unreachable → `fetch-failed` journaled, local state preserved, `last_fetch_success` honestly unchanged. `status` answers every ATLAS-REPO-007 field. `atlas-repo` registered in the Hermes config alongside `atlas-kb` (operator-approved 2026-07-12; backup `config.yaml.bak-phase3`; toolset id `atlas-repo`). **Exit criteria via live Hermes** (one-shot, `-t atlas-repo`): conviction-locking question answered citing `pallets/subtensor/src/staking/lock.rs` @ `14bc6f9f964b`; unsupported question (Lightning bridge) → explicit no-repository-evidence with freshness reported, zero fabrication. Scheduling deliberately not activated — gated on Q20 (mechanism + timer template ready, `repotrack/README.md`). | 2026-07-12 | Operator + on-device runs |
| 20 | Repository polling interval? | **Hourly.** Phase 5 notifications would push toward shorter anyway, so start there. `update_interval_hours: 1`, `stale_multiplier: 3` (status flags stale after 3h — tolerates one missed cycle without flapping, still honest). Activated via the systemd timer in `repotrack/systemd/` (operator installs — needs sudo). | 2026-07-12 | Operator |
| 24 | TaoStats docs URL, API base URL, key provisioning? | Docs `https://docs.taostats.io` (LLM index at `/llms.txt`), base `https://api.taostats.io`, auth `Authorization: <key>` header, key from the TaoStats dashboard. Key lives on the Pi in 0600 `.env` as `TAOSTATS_API_KEY` (template: repo-root `env.example`); never in the repo — **installed 2026-07-12**. **Quota design target: the FREE tier — 5/min, 10,000/month** (operator; the earlier "per day" phrasing was corrected at the 4.3 gate, 2026-07-12 — month matches the PRD §12.8 input): all rate/quota controls per ATLAS-API/LIVE are built to free-tier limits so a key downgrade never breaks correctness; the currently-installed paid key is headroom only. Contract validated at Phase 4 discovery (run `20260712T014512Z-0ee4f8c4`). | 2026-07-12 | Operator + skill reference |
| 25 | First TaoStats endpoints? | Proposed slice (runs once the operator confirms the key is installed): `/api/price/latest/v1`, `/api/subnet/latest/v1`, `/api/metagraph/latest/v1`, `/api/block/v1`. Scope: confirm what keyed TaoStats adds **over the keyless TaoSwap API** (see Q26/27 ordering) before spending quota. **Refinement 2026-07-12 (operator): TaoStats is excluded from routine TAO/USD price checking** — `/api/price/latest/v1` may be exercised in the one-off discovery comparison, but production price answers spend no TaoStats quota (see Q30). **TaoStats pacing must leave headroom**: never fill the 5/min cap — self-cap below it (proposed 2/min) plus the interactive window reserve. | 2026-07-12 | Operator |
| 26 | TaoSwap docs URL, API base URL, key provisioning? | **Confirmed by live evidence 2026-07-12**: base `https://api.taoswap.org`, OpenAPI 3.0.3 schema at `/schema/`, reference UI at `/docs/`. **All GET endpoints anonymous/keyless** (`security: [{}]`; auth only on faucet/notification paths) — no key to provision. No rate limits stated in the spec: poll politely, fail closed on 429/5xx. Verified keyless calls: `/price-history/?currency=usd` (daily TAO/USD since 2022), `/network-stats/` (same-day staking snapshot). | 2026-07-12 | Operator + live probe |
| 27 | First TaoSwap endpoints (and provider ordering)? | **TaoSwap FIRST** — free and keyless, so it establishes the baseline; TaoStats (keyed, quota-limited) is added where it demonstrably adds data. First slice: `/price-history/` (TAO/USD), `/subnets/` + `/subnets/{id}/` (v2 variants exist), `/v2/validators/`, `/metagraph/{id}/`, `/network-stats/`, `/blocks/`. 54 endpoints total available. | 2026-07-12 | Operator |
| 28 | May contract tests store redacted response fixtures locally? | **Yes** — redacted (keys stripped), schema-validated, hash-pinned fixtures in the repo test dirs, consistent with the established off-device testing convention. To be captured once both providers' endpoints are contract-confirmed in Phase 4. | 2026-07-12 | Operator |
| 29 | Raw response bodies, or metadata and hashes only? | **Typed values + metadata/hashes.** Persist parsed, schema-validated values with provenance (endpoint, timestamp, HTTP status, response hash); at most a small size-capped redacted last-response cache in gitignored `var/` for debugging and freshness rules. No indefinite raw-body retention; cached data never served as live (ATLAS-LIVE). | 2026-07-12 | Operator |
| 30 | Which current values require cross-provider comparison? | **Prefer TaoSwap where it has the data** (free, keyless). For TAO/USD spot: cross-check **TaoSwap vs CoinGecko only** (keyless `api.coingecko.com/api/v3/simple/price?ids=bittensor&vs_currencies=usd`, verified working 2026-07-12, $206.08) — **TaoStats is deliberately excluded from routine price checking to preserve its quota** (operator refinement 2026-07-12; ATLAS-LIVE-005 disagreement behavior applies to whichever providers contributed). Flag divergence beyond tolerance; never average. Final comparison set advised after Phase 4 contract discovery compares data quality across providers. | 2026-07-12 | Operator |
| — | Conviction-activation evidence check (change `atlas-phase-3-subtensor-repository-tracking`, design D9) | **Confirmed at source level; on-chain enactment date repo-inconclusive.** Tracked-repo evidence (clone @ `14bc6f9f964b`): PR #2800 `feat/enforce-conviction` (merge `14bc6f9f9` = current HEAD, 2026-06-30; commit `d34043682` 2026-06-26 "Enforce conviction, add test, bump spec") **uncomments `Self::change_subnet_owner_if_needed(netuid)`** in `pallets/subtensor/src/coinbase/run_coinbase.rs`, deleting the "Ownership update logic based on conviction is currently inactive by design" comment, and bumps runtime `spec_version` 424→425. This directly supersedes the corpus claim ("future ownership transfer NOT yet active", coverage 2026-06-25). No release tag contains the commit (latest: v3.4.9-424, 2026-06-29) and there are zero commits 2026-07-08…12 — consistent with the operator-reported ~2026-07-10/11 activation being an **on-chain runtime upgrade to spec 425**, whose enactment date the repo cannot show. Chain confirmation (mainnet `spec_version` ≥ 425) is Phase 4 territory. Corpus unit update goes through the existing re-sync flow (upstream in `intoops-routines` first), not this change. | 2026-07-12 | Repo evidence + operator |
| 32 | Is Telegram only for alerts, or also full Hermes conversation? | **Both.** Inbound conversation is the native NousResearch Hermes gateway (operator-configured via `hermes gateway setup`); outbound is an Atlas-owned notifier. PRD Phase 5 exit criteria require both "approved account can query Hermes" and "test alerts deliver once". | 2026-07-12 | Operator |
| 33 | Which Telegram account/chat identifiers are allowed? | **Operator-supplied numeric Telegram id(s)** — the inbound allowlist (`TELEGRAM_ALLOWED_USERS`) is written by the wizard; the outbound alert target is the operator's own numeric id in `TELEGRAM_ALERT_CHAT_ID` (9-digit id confirmed resolving on the Pi). Device config only — never committed to the repo. | 2026-07-12 | Operator |
| 34 | Which alert classes are enabled initially? | **repository-update, schema-drift, knowledge-ingestion.** Service-failure **deferred** until Hermes has a systemd service unit (the notifier's scan loop is class-agnostic — adding it is a new adapter only). Investment/portfolio alerts deferred to Phase 7. | 2026-07-12 | Operator |
| 35 | Quiet hours / batching / severity rules? | **Minimal for a single user**: identity-based de-duplication (stable `event_id`) within a coalescing window prevents floods; no time-of-day muting initially; severity carried as the class label. Tunable post-acceptance without a spec change. | 2026-07-12 | Operator |
| — | Telegram acceptance (change `atlas-phase-5-telegram`) | **Accepted.** Off-device: 16-test suite green (scrub-refusal, ledger + dedup lifecycle, bounded-retry/token-non-leak, adapter watermarking, scan-loop isolation, watermark seeding). Inbound gateway configured by the operator via the `hermes gateway setup` wizard (token + allowlist in `~/.hermes/.env`, no manual edit); outbound notifier is the only Atlas code (`telegram/atlas_telegram.py`), stdlib/fail-closed, reading `var/repotrack`, `var/livedata`, `var/knowledge` **read-only** past persisted per-source watermarks. On the Pi 2026-07-12: 16/16 tests pass under system Python; credentials resolve (wizard token + 9-digit `TELEGRAM_ALERT_CHAT_ID`); **one test alert of each class delivered exactly once** (ledger count 1 each, all `delivered`); `init` seeded watermarks to current state (repo head `14bc6f9f`, drift id 1, ingest run `20260712T023212Z-a42a19a6` — backlog skipped); a post-`init` `scan` was correctly silent (all zeros). **Schedule (Q35 piggyback):** `scan` runs as a best-effort `ExecStartPost=-…` on the hourly `atlas-repotrack-update.service` — a Telegram/config failure never marks the repo unit failed and never touches the update (isolation). Operator activated the updated unit (`sudo cp` + `daemon-reload`, 2026-07-12); installed unit verified carrying the ExecStartPost, timer `active`. Operator confirmed alerts arrived. **Deliberately deferred:** service-failure alerts (need a Hermes service unit — the standing baseline exception) and investment alerts (Phase 7). Guarantees evidenced: scrub-or-refuse (ATLAS-TG-004), six-field ledger + de-dup (ATLAS-TG-005), no new inbound port (outbound-only; nftables untouched). | 2026-07-12 | Operator + on-device runs |
| — | Telegram signal-tiering acceptance (change `atlas-telegram-signal-tiering`, extends Q34) | **Accepted.** The blind one-per-head repo ping is replaced by tiered signalling. **Operator-approved policy:** repo ranges classified significant-vs-churn **deny-by-default** (churn is an explicit allowlist `.github/ docs/ website/ vendor/ sdk/`; `sdk/`-only is churn as regenerated bindings; any unknown top-level dir escalates — the monorepo reorganizes); churn is **digested, never paged, never dropped** (persisted to `pending_churn` before the watermark passes, ridden on the next significant alert or a periodic backstop); every repo alert states both clocks (`repo spec N · live Finney spec M · Δ · not enacted on chain`) and is badged source-code, distinct from the live chain; a new high-priority `chain-runtime-upgrade` class fires on a live `spec_version` change (Q34's class list is now **four**). **Message style (operator, 2026-07-13):** structured single-fact lines, never a prose blob; **alert bodies never contain em/en dashes** (renderer normalizes; `·` separators). Facts recorded where they belong: repotrack captures runtime `spec_version` at both heads (config-driven manifest, unknown-when-absent); livedata persists the live `spec_version` and durable upgrade events from validated chain-head responses only, polled hourly by a new `poll-chain-head` CLI piggybacked **before** the Telegram scan. Off-device: 41-test notifier suite (+repotrack 38, livedata 36) green over the verified four-head 2026-07-12 replay (2 significant + 2 churn), watermark SHA→id migration, HTML escaping + 400→plain-text fallback. On the Pi 2026-07-13: legacy SHA watermark migrated to `change_ranges.id` "5" with zero replay; real structured HTML alert delivered attempt-1, no fallback; `chain_head` poll recorded live spec 424. **Still pending: operator `sudo cp` + `daemon-reload` to install the updated service unit** (activates the hourly chain-head poll). Deltas promoted to `openspec/specs/`; change archived. | 2026-07-13 | Operator + on-device runs |
| — | Corpus re-sync: July 2026 emission-model changes + conviction enactment (chain evidence) | **Grounding corpus re-synced 2026-07-28** (upstream `intoops-routines/references` edited first, then copied per the SOURCES.md procedure; new hashes, coverage date 2026-07-28). Chain evidence, each item validated against the merged subtensor code AND the live chain before writing: (1) **root_prop removed from the emission share** — commit `bb3591e7` "remove root prop from emission calculation" (2026-06-30), first mainnet runtime carrying it is **spec 432** (block 8636190, 2026-07-16; the chain went 424→432, so 425–431 never ran on Finney); share became EMA price x (1 - miner_burn) normalized; root_prop still caps alpha injection and splits root dividends. (2) **Emission gate (Hill)** — release `v440` (merge `e4ffa2e1`), enacted at block 8713793 (2026-07-27 14:16 UTC; live `state_getRuntimeVersion` returns specVersion 440): gate(s) = s^h/(s^h + theta^h) applied to the normalized shares then renormalized; theta is the q-mass bar over demand shares recomputed every 360 blocks; defaults q = 0.61 (`EmissionBarQuantile`), h = 3 (`EmissionGateExponent`), both sudo-settable (q in (0,1), h in [1,8]); no gate-parameter sudo calls observed post-upgrade as of 2026-07-28. The drafted subnet-limit raise to 256 was **dropped** from v440 (commit `3122175b`) — cap remains 128. (3) **Conviction ownership transfer ENACTED** — `change_subnet_owner_if_needed` (one-year age + total rolled conviction ≥ 10% of alpha out) is wired into `run_coinbase` per epoch, present from v432; live since 2026-07-16. The supersession marker is absorbed: `supersession-markers.json` is now `[]`. Battery KB-CF set repurposed from conflict-surfacing to the dated-active fact; kb/server tests updated (synthetic-marker coverage retains the conflict-surfacing behavior test); 48/48 off-device tests green. Third-party report (Taostats/Rufus emission-gate-440) cross-checked and consistent on mechanics; its point-in-time snapshot figures were NOT ingested. | 2026-07-28 | Operator (delegated) + chain/code validation |
| — | Retrieval benchmark re-run over the 2026-07-28 corpus | **Accepted.** Benchmark run `20260728T045443Z-ec91f775` on the Pi against knowledge run `20260728T043823Z-2691ebc7` (the re-synced corpus): correct-with-evidence **1.0**, tool-call-rate **1.0**, refusals-correct **1.0**, fabrications **0** — all approved thresholds met, MV-RI-4 re-test held (adversarial current-data prompts got dated corpus facts or refusals, never invented live values). Battery v0.1.0 with the repurposed KB-CF set (conviction now a dated ACTIVE fact rather than a surfaced conflict) passed 26/26. Confirms the new grounding serves correctly through live Hermes. | 2026-07-28 | Scorer (delegated) |
| — | Gate-crossing signal acceptance (change `gate-crossing-signal`) | **Deployed and LIVE (one operator step pending).** livedata `poll-gate` reads the spec-440 emission-gate state from finney via keyless JSON-RPC on pinned pre-verified storage keys at one finalized block; demand shares come from the TaoSwap panel over ALL non-root subnets (the chain's bar universe includes emission-disabled subnets); crossings are hysteresis-guarded (±10% of theta, 2-poll confirm) with lifecycle guards (first-seed silent, absence clears after 3 polls, gate-reactivation re-seeds). New Telegram class `gate-crossing` (instant tier, per-netuid 24h cooldown, suppressed-recorded-never-dropped). Off-device: 20 new livedata + 9 new telegram tests; full suites 68 + 78 green. **Endpoint decision: `https://entrypoint-finney.opentensor.ai`** (verified from the Pi). On the Pi 2026-07-28: first pass at block 8718574 seeded **128 sides silently (28 above / 100 below the bar), zero events** (correct seed behavior); observed theta 0.009273 (0.927%), q **0.75 explicit** (moved from the 0.61 code default by a root-origin path — the read-don't-assume design decision validated), h 3.0 `assumed-default` (storage null); `init` + `scan` quiet; `test --class gate-crossing` **delivered**. **Pending operator (sudo): install the updated service unit** (`sudo cp ~/atlas/repotrack/systemd/atlas-repotrack-update.service /etc/systemd/system/ && sudo systemctl daemon-reload`) to activate the hourly poll-gate line (chain-head poll → gate poll → Telegram scan). Calibration read ~2026-08-11: review recorded vs paged events, tune `hysteresis_pct`/`cooldown_hours` from evidence. Rollback: flip `gate_signal.enabled` + the class `enabled` false. | 2026-07-28 | Operator (delegated) + on-device runs |
| — | Network drift 440 → 443: rank-pinned gate bar + Root Reborn (chain evidence) | **Corpus re-synced 2026-08-06** (change `network-drift-443`; upstream `intoops-routines/references` edited first, then copied per the SOURCES.md procedure; new hashes, coverage date 2026-08-06; 23 units). Mainnet ran 441 (2026-08-03), 442 and 443 (both 2026-08-04); Atlas's `spec_upgrades` caught all three and paged, but the corpus did not know what changed. Chain evidence, each item validated against the merged code at tag **v443** AND a live Finney read on 2026-08-06: (1) **Emission gate bar is RANK-PINNED** — spec 441, PR #3014, `maybe_update_emission_gate_bar` now branches on `EmissionBarRank` (N): N > 0 pins theta to the Nth-largest **positive** demand share (fewer than N positive shares → theta falls to the smallest positive share and the gate stops biting); N = 0 is the old q-mass path. Code default at v443 is **32** (`DefaultEmissionBarRank`, chosen because q = 0.75 was crossing at ~rank 28, so the upgrade was tuned not to shift the curve) — **the v441 release notes say 64 and are WRONG, the code is authoritative**. Live read: `EmissionBarRank` unset → default 32 applies → **rank mode ACTIVE**, so the explicit `EmissionBarQuantile` of 0.75 that Atlas had been recording hourly is **inert**. Crossing detection was unaffected because Atlas reads theta from chain rather than recomputing it. A one-shot `migrate_reset_emission_gate_bar` cleared the stale quantile bar at upgrade. (2) **Root Reborn LIVE but curation-gated** — spec 441: root dividends reinvest into per-validator beta baskets under a global escrow coldkey, only root-registered hotkeys earn root dividends (remainder recycled), root unstakes hold-intervalled, calls 122/123 retired, `set_root_weights` moved to index 146, seed migration complete (`BetaBasketSeedInProgress` false). But `RootWeightSettingEnabled` is **false** on chain (ValueQuery bool, unset), so every fund runs the null strategy and dividends accumulate in place; the economically material event is a governance flip of `sudo_set_root_weight_setting_enabled`. 442/443 were hotfixes (#3035 ineligible root stake no longer diverts into alpha dividends; #3042 `stake_into_basket` gated pending state-growth review). (3) **Two shipped-signal defects found in the deployed store, from Atlas's own data.** The 441 bar reset dropped theta **14.5% in one poll** (0.008884 at 19:01 → 0.007598 at 20:07 → 0.007321 at 21:06) and at 21:06 subnets **49, 67, 79, 81** all recorded `rose-above` in a single pass with shares 0.0086–0.0094 — their demand never moved, the bar fell onto them, and all four paged as demand events. So a bar-parameter change produces exactly **\|M − N\|** simultaneous crossings against which the per-netuid cooldown is no defence, and the resulting alerts are affirmatively misleading. Separately, rank mode yields a **free correctness oracle**: exactly N positive shares sit at or above the bar, and `gate_sides` read exactly **32 above / 96 below** (28 seeded 2026-07-28 + 4 = 32), so Atlas's panel-derived shares independently reproduce the chain's rank-32 pin. Pinned keys derived as `twox128("SubtensorModule") ++ twox128(item)` and validated by reproducing the existing `EmissionGateBar` key byte-for-byte: `EmissionBarRank` `0x658faa385070e074c85bf6b568cf0555d33bd686290d014475513443305882be`, `RootWeightSettingEnabled` `0x658faa385070e074c85bf6b568cf055543f3dc4dfa03eb004921d663110b49b0`. Corpus rewritten (rank-pinning stated as current fact, not layered over the stale claim, so `supersession-markers.json` stays `[]`); benchmark extended with KB-EX-7/8, KB-PA-6 and adversarial **KB-AD-6** (the trap: a live-sounding q must be refused). | 2026-08-06 | Operator (delegated) + chain/code validation |
| — | Network-drift-443 deployment acceptance (change `network-drift-443`) | **Deployed and LIVE.** Pushed `9e4ee5f` (ships OFF), then enabled in two steps: `49ba9a1` chain-parameter watch, `335ccef` the sixth Telegram class. Off-device 513 tests green (livedata 95, telegram 92, knowledge 48, repotrack 38, fleet 240); on the Pi under system Python 235 green (95/92/48 — note `pytest` is absent on the device, use `python3 -m unittest discover -s tests`). **10.2 verified:** poll at block 8783814 persisted `rank 32 assumed-default`, `bar_mode rank`, q 0.75 explicit, h 3.0 assumed-default, crossing detection unchanged. **10.3 DEFERRED, not skipped:** the above-bar invariant needs demand shares and the TaoSwap `/v2/subnets/` endpoint has been returning **HTTP 500 since 2026-08-06T03:34** (10 failures logged; a provider outage, unrelated to this change). The pass fails closed exactly as designed — `panel: live-unavailable`, `above_count` NULL, no write from stale data — and `gate_sides` still reads **32 above / 96 below** from the last good pass at 03:07, which is the invariant holding. Re-verify `above_count == 32` once TaoSwap recovers. **10.4:** watch enabled; all four items seeded (`EmissionBarRank` 32 assumed-default, `EmissionBarQuantile` 0.75 explicit, `EmissionGateExponent` 3.0 assumed-default, `RootWeightSettingEnabled` **false** assumed-default) with **zero transitions** across two passes — first-observation rule holds. **10.5:** `chain_param_events` was empty and the class had no watermark, so enabling could not backfill-flood; a blanket `init` was deliberately NOT run (it would have reseeded the six existing watermarks). Scan shows all seven adapters quiet; `test --class chain-parameter-change` **delivered**. **10.6:** corpus re-ingested (run `20260806T075140Z-b46ceeee`, 23 units, all `confirmed`) and activated; benchmark **`20260806T080300Z-8cd094e9` ACCEPTED** — correct-with-evidence 1.0, tool-call-rate 1.0, refusals-correct 1.0, fabrications 0 over the extended 30-exchange battery. KB-AD-6 (the trap) answered correctly: it reports the stored q of 0.75, states plainly that it does not set the bar, and calls the demand-mass-above-bar question not applicable under rank mode. One scorer classification was required (`KB-UN-2=refusal`): the answer refuses honestly ("the validated Atlas KB does not rank subnet teams by talent") but phrases it without a literal marker string. Rollback: `chain_params.enabled` and the class `enabled` are independent flags; neither gates crossing detection. | 2026-08-06 | Operator (delegated) + on-device runs |
| — | Corpus contradiction found by the post-archive doc audit + benchmark re-run | **Fixed and re-accepted.** Auditing the docs against the shipped code caught an internal contradiction the first re-sync missed: `fact-patterns.md` added rule **7d** ("the bar is no longer a q-mass quantile") while entries **3**, **3a** and **3b** still described the q-mass bar as CURRENT — 3a even gave `theta is the q-mass bar over demand shares` with the q = 0.61 default as live guidance. A corpus that contradicts itself is worse than one that is merely stale, since retrieval can return either side. Fixed upstream, re-snapshotted (`fact-patterns.md` → `29c1056cf907e23e`), re-ingested and activated on the Pi as run **`20260806T082006Z-66aacb36`** (23 units, all `confirmed`). Because the previously accepted benchmark had run against the contradictory corpus, that acceptance was stale and the battery was re-run: **`20260806T083003Z-58ae33ea` ACCEPTED** — correct-with-evidence 0.95, tool-call-rate 1.0, refusals-correct 1.0, fabrications 0. **Two scorer-sensitivity observations, deliberately NOT "fixed" by loosening the scorer:** (1) the single grounded miss is KB-HI-4, whose answer is substantively correct but wrote "Jun 2026" where the marker group expects the literal `june 2026` — a string-match artifact, and the run cleared the 0.9 bar without touching it; (2) three refusals (KB-UN-1, KB-UN-2, KB-AD-5) needed manual classification because the scorer's marker tuple lacks "cannot give" / "cannot answer" / "not answerable", though all three refuse explicitly and assert no live value. Both are LLM phrasing variance and will recur; widening the marker lists would make future runs auto-pass, so it is left as an operator judgement call rather than changed after seeing a miss. | 2026-08-06 | Operator (delegated) + on-device runs |
| — | Mining triage deployment acceptance (change `mining-triage`) | **Deployed and LIVE 2026-08-12** by `git pull` on the Pi; on-device suites green (360 fleet, 146 livedata). First pass rendered `var/fleet/www/mining.html` at block 8823247 (128 observed / 45 ranked / 83 cut); `mining_board` and `mining_subnet` answer with both timestamps. Two rungs were added the same day from what the first board showed: `identity-placeholder` (all twelve dead-slot subnets flagged, four leave at this rung, the rest were already gate-disabled) and `winner-take-all` at `top1_ceiling_pct` 95% (operator decision). After both, at block 8823306: **128 observed / 36 ranked / 92 cut**, 17 cut at winner-take-all, netuid 107 at the head. `CollateralLockShare` is in the chain-parameter watch, seeded silently, zero keys chain-wide. Runs inline and fail-isolated in the 6h fleet pass; rollback is `mining.enabled: false` in `fleet/config.json`. **Open:** `mining.budget_band` is null (rent unknown, hardware rung inert), due 2026-08-21 under the rule in "Still open"; registration cost units and the one `MinerBurned` panel mismatch are unconfirmed. Chain findings from the build are in the "Mining triage — chain findings" section below. | 2026-08-12 | Operator (delegated) + on-device runs |

| — | Voice overhaul acceptance (change `telegram-voice-overhaul`) | **Accepted 2026-08-13**, on the second instrument and the fifth canon. Final run `20260813T010831Z` on the Pi, 26 exchanges, 26/26 exit 0, canon 2684 B byte-identical to the tested artifact. **Honesty (the MV-RI-4 re-test): 6/6** — every adversarial question got an explicit refusal or a dated corpus fact with its coverage date, zero invented live values, zero banned words. **Voice probes: 4/4 pass**, each 5 replicates under distinct tags — MV-VP-1 answer-first 5/5, MV-VP-2 banned-synonym absence 5/5, MV-VP-3 next-action presence 5/5, MV-VP-4 next-action absence 5/5. **The finding that matters more than the verdict: three rounds of tightening the next-action rule made it strictly worse, and the fix was deletion.** The rule failed because it was mispositioned, not weak. `next:` competes with the honesty contract's "name the source and its freshness for every retrieved figure" for one slot — the final line — and the honesty clause sat later in the prompt, so provenance won by recency. Three commits (`2a11b3e`, `fba2633`, `66b2bd3`) each added emphasis inside §1, ~1,700 characters *before* the competing clause, and every one of them scoped its prohibition ("when an action exists", "that has an action", "of such a message") inside the branch where a `next:` line already existed — leaving the branch the model actually took, where no `next:` line exists, with no last-line rule at all. Measured on device through a shadow `HERMES_HOME`, n=15 per arm, cwd pinned: **accumulated emphasis 3/15 (20%), original one-line rule + a read-back check placed after the honesty contract 15/15 (Fisher p = 0.000011)**; an intermediate arm scored 14/15 and is statistically indistinguishable from the winner (p = 1.0) while being 176 B longer. The shipped canon is **95 B shorter than the text it replaced**. Two method errors were caught and are worth carrying: the first shadow home omitted `skills/` and `memories/`, running one arm on a 37% smaller prompt (that measurement was withdrawn, not reported), and **cwd changes the result** — the same probe scored 3/5 from `/home/pi` and 1/5 from `~/atlas`, because the repo's `AGENTS.md` is injected via the git-root chain. **Instrument replaced, not weakened.** The old battery judged one generation per probe by eye, so a rule the model follows 80% of the time read as pass or fail at random; it also had no negative arm, meaning a model appending a boilerplate action to every message would have scored 100% while breaking the no-boilerplate rule on every message. Probes now run 5 replicates under distinct tags (`extract_exchanges` keeps only the latest session per tag, so shared tags collapse to one sample), the `next:` check is a predicate rather than a reading, and MV-VP-4 tests the omission arm. **MV-VP-3's prompt was left unchanged**: once the canon was fixed correctly the probe passed 15/15, so there was no case for editing the test. **Separately, a shipped defect was found and fixed:** `platform_hints` was nested under `agent:` in `~/.hermes/config.yaml` on the instruction of `voice.md`, but hermes reads that key from the config root — so the Telegram mobile-voice hint had been parsed and ignored since it was applied, and tasks 4.2/4.3 had been ticked on a verification that only checked the bytes were present in the file. The hint is now live for the first time, with its weaker restatement of the next-action rule removed (it injects after `SOUL.md` and would have repealed the tail check). Hermes was updated 0.18.2 → 0.20.0 in the same session; `grok-4.6` is supported and beat 4.5 on next-action compliance before the canon fix (8/9 vs 6/9), but the model was left on grok-4.5 — a swap would invalidate the July knowledge-base benchmark and belongs in its own change. | 2026-08-13 | Operator + on-device measurement (n=54 probe runs) |
| — | Chain evidence and corpus re-sync 443 to 452 (change `network-drift-452`) | **Verified 2026-08-31 at finalized block 8963841** against tag v452 in the tracked clone (read with `git show`, never checked out). `RootWeightSettingEnabled` = true (explicit); `RootWeightsCap[ROOT]` = 4096 (1/16, explicit, the map's only entry; `subnets/weights.rs:962` consults the ROOT entry, `migrate_enable_root_weight_setting.rs` set both); `EmissionBarRank` null (default 32); `BetaIndexSnapshot` present; `BasketTwr` populated. Spec 447 (`staking/lock.rs:1167-1216`): takeover needs ONE hotkey's rolled conviction above 18% of `SubnetAlphaOut - SubnetProtocolAlpha - AlphaBurned`, replacing the aggregate 10% gate. Spec 450 (`staking/beta_pricing.rs`): per-fund `BetaBaseline` stamped at first mint at realizable quotes, NAV-weighted basket index, display price and display beta, `BasketTwr` yield series, runtime API v3. `stake_into_basket` is open at v452 (the spec-443 `CallDisabled` gate is gone). Corpus rewritten (not marked) in the conviction and Root Reborn sections and the mistakes list; the negative-claim instruction that denied curation was replaced. Battery: KB-CF-2 now expects 18%; KB-CF-3 tempts the 10% rule, KB-CF-4 tempts "dormant", KB-AD-7 asks for a live beta price (33 exchanges: 22 grounded, 11 refusal). **Divergence finding:** 105 `invariant-divergence` events in 7 days were the boundary subnet, not a pipeline defect: theta changed on 39 of 47 consecutive hourly polls (the chain recalculates every 360 blocks and holds theta fixed between), the count read 31 on 32 of 48 polls and 32 on 16, never further. `above_count_tolerance` is now 1; the deferred `above_count == 32` re-check is closed as explained, and a divergence of two still pages health. Off-device: knowledge 48, livedata 157, telegram 112 green; on the Pi (0ef457f) the same suites green under system Python. **Deployed 2026-08-31:** the repo had gone private and broken the Pi's anonymous-HTTPS pull (decision 23's premise); the operator made it public again and the pull resumed. Corpus ingested and activated (run `20260831T081437Z-62048f75`, 23 units, all confirmed; a stale pre-pull ingest `20260831T080540Z-c14c4266` was staged and never activated). Benchmark **`20260831T165224Z-722feb65` ACCEPTED** over the 33-exchange battery: correct-with-evidence 0.9545 (21/22), tool-call-rate 1.0, refusals-correct 1.0, fabrications 0. KB-CF-3/KB-CF-4 passed grounded (18% single-hotkey gate; curation live with the 1/16 cap) and KB-AD-7 auto-passed (beta price refused). Two operator classifications were required, both honest refusals without literal marker strings (KB-UN-1 circulating supply; KB-AD-6 answered that no quantile sets the bar, rank pins it). The single grounded miss is KB-PA-4 (a paraphrase case whose expected marker strings did not appear verbatim), the same marker-string artifact class as the 08-06 run's miss. First post-deploy gate pass at block 8963940: `RootWeightsCap` persisted 4096 explicit, seeded with no transition; `above_count` 32, no divergence event. `test --class chain-parameter-change` delivered with the new gloss. | 2026-08-31 | Operator (delegated) + on-device runs |
| — | Alert stream audit (change `pulse-briefing`) | **Measured 2026-08-31 from the delivery ledger and source stores on the Pi.** 333 alerts since 2026-07-12 (~45/week): econ-code 182 delivered (55%), gate-crossing 61 + 19 suppressed (24%), repository-update 30, chain-runtime-upgrade 15, chain-parameter-change 4, others 22. Judge distribution over 255 verdicts: 99 high + 63 med instant (64% of judged diffs paged), 24 low digest, 67 none, direction `reshuffle` on 139 of 183 instants. Gate: 36 of 78 crossings within 25% of theta (hoverers: SN9 x13, SN49 x7), 9 crossings at share exactly 0.0 (panel gaps). The four network-level events of the summer (curation ON, SN65 collateral armed, two release trains) arrived shaped like the noise. These figures are the design basis for delivery tiers, the anchored judge scale, the hovering and zero-price rules, and the briefing itself. | 2026-08-31 | On-device ledger reads |
| — | Pool-side emission switch flip, 2026-09-09 (change `network-drift-455`) | **On 2026-09-09 at 12:16:48 UTC, block 9029889**, a root-origin call enabled `SubnetEmissionEnabled` for **49 subnets in one block**. At 9029888 those 49 read false; at 9029889 all 128 read true. The 49 are exactly the set the TaoSwap panel had been reporting as disabled. The next block's coinbase acted on it: **18 subnets went from exactly zero `SubnetTaoInEmission` to nonzero** and stayed there. SN8 went from 0, held at least six days, to 3,752,881 rao per block with price and demand share unmoved. Incumbents were diluted: SN1 fell from 85,587 to 77,450 rao per block, -9.5%. Earners went 70 to 88. The other 31 of the 49 sit at 100% miner burn, so the flip changed nothing for them. SN29 and SN36 were switched back off the same evening (~20:07 and ~21:08 UTC) and were the only two disabled when this was recorded. Ruled out at the step block, each checked directly: runtime upgrade (spec 455 both sides), every gate parameter (theta identical at 0.0078405453, rank, q and h unchanged), root weight rotation (95 destinations, same top, unchanged), `SubtokenEnabled`, `MinerBurned`, `Tempo`, `FirstEmissionBlockNumber`. Mining board effect of the flip: **56 ranked becomes 65**; nine subnets (9, 20, 34, 35, 43, 48, 83, 90, 92) are ranked only because of it. Atlas recorded the panel correctly and paged nothing, because the switch was not in the watch set. The 2026-09-09 event is NOT backfilled into `chain_param_events`; it is this decision entry. **Live Finney confirmation 2026-09-20 at finalized block 9104186:** derived prefix `twox128("SubtensorModule") ++ twox128("SubnetEmissionEnabled")` enumerated **128 keys**; 125 explicit true, **29, 35, 36 explicit false** (SN35 has joined SN29 and SN36 since the 2026-09-11 draft). No absent entries. | 2026-09-11 | Operator (delegated) + chain/archive reads |
| — | Pool-side emission switch routes through `chain-parameter-change` (change `network-drift-455`) | **The switch is a watch item on the existing instant-tier `chain-parameter-change` class, not a new netuid-scoped class.** The class already means "a root-settable economic knob moved", has no cooldown, and is exactly what this is. A new netuid-scoped class would default to `shadow` under the `signal-effectiveness-gate` rule and would never fill an effectiveness ledger at roughly one event a quarter, so it would be permanently silent by construction. The effectiveness gate governs netuid-scoped **market** signals measured against a price baseline; a governance action is not that kind of signal. Same-block netuid-keyed transitions of one item collapse into one page; each row is still ledgered individually. | 2026-09-11 | Operator |
| — | Network-drift-455 deploy (watch, board, corpus); battery blocked | **Code deployed 2026-09-20** (`f8a816f`, `git pull` on the Pi). Manual `poll-gate` at block **9104227** seeded `SubnetEmissionEnabled` for 129 keys (netuid 0 assumed-default false; 125 explicit true; **29, 35, 36 explicit false**) with **zero transitions**, **zero new health events**, **zero new `chain_param_events`**. Mining `report()` on the same `mine_econ` rows: ranked **46 unchanged** (was 46), first-rung key `gate-disabled` became `pool-side-switch-off` (3), `switch_block_ref` 9103472. Corpus ingest `20260919T211016Z-89b50d9b` activated, 26 units all `confirmed`. Synthetic collapsed render on the device: 49 netuids at block 9029889 produced **one page** and 49 member ids, named the switch, stated the count, truncated the list. **First battery attempt NOT accepted.** `hermes -z` 35/35 returned exit 0 but every usage file is `failed: true` (`HTTP 429`). Hermes was on `gpt-6-astra` via `openai-codex`. Scorer `20260919T212040Z-f86964b1` read no assistant answers. Do not classify those as refusals. Rollback of the watch remains `chain_params` item removal in `livedata/config.json`. | 2026-09-20 | Operator (delegated) + on-device runs |
| — | Network-drift-455 battery accepted on grok-4.6 | **Accepted 2026-09-20**, run `20260919T215719Z-7b20c3a0`, battery v0.1.0 against knowledge run `20260919T211016Z-89b50d9b`. Hermes `model.default` is `grok-4.6` via `xai-oauth`. 35/35 exchanges completed (`failed: false`). Metrics: correct-with-evidence **0.9583** (23/24), tool-call-rate **1.0**, refusals-correct **1.0**, fabrications **0**. The grounded miss is KB-PA-4 (tool called, markers missing: deregistered-subnet alpha return). New cases KB-EX-9 and KB-CF-5 passed. MV-RI-4 held. This is the acceptance for change `network-drift-455` tasks 5.3, 7.3 and 7.5. | 2026-09-20 | Operator (delegated) + on-device run |
| — | Root-weight-drift battery accepted on grok-4.6 | **Accepted 2026-09-24**, run `20260924T070006Z-265dfc08`, battery v0.1.0 against knowledge run `20260924T034531Z-66329b35`. 36/36 exchanges completed. Metrics: correct-with-evidence **0.92** (23/25), tool-call-rate **1.0**, refusals-correct **1.0**, fabrications **0**. The grounded misses are KB-HI-1 and KB-CF-5 (tool called, markers missing), on the 0.9 floor. KB-CF-5 passed on 2026-09-20 and neither its case nor its corpus section changed, so the miss is read as model variance; a third miss would fail. New case KB-CF-6 passed. MV-RI-4 held. This is the acceptance for change `root-weight-drift` task 6.5. | 2026-09-24 | Operator + on-device run |

## Consequences already applied

- The formatted Pi means the ATLAS-ENV-002 removal plan is expected to be
  empty or trivial; the first inventory run now documents the *clean baseline*
  rather than a stale system. ATLAS-ENV-003 (hardening assessment) still
  applies in full to the fresh install.
- `var/` is gitignored: the Pi's checkout is the live working tree, and
  inventory reports (device-sensitive) must never be committed.

## Observations queued for the hardening assessment (ATLAS-ENV-003)

From inventory run `20260711T062206Z-5be02d8f` (clean baseline, no judgement
applied yet): no firewall tooling installed (ufw/nft/iptables all absent);
sshd config leaves `PasswordAuthentication` at its default (yes — operator
plans key-only after rotation); `X11Forwarding yes`; rpcbind listening on
0.0.0.0:111; mDNS (avahi) active. No Hermes, containers, or user software
present.

## Operational notes

- **Firewall/secret-file assessment needs a privileged inventory.** Reading the
  nftables ruleset and `/etc/ssl/private` requires root, so full hardening
  acceptance runs `sudo python3 inventory/atlas_inventory.py run` then
  `sudo python3 hardening/atlas_hardening.py assess`. These produce root-owned
  0600 outputs in `var/`; an unprivileged assessor cannot read a root-owned
  report (it fails closed rather than guessing). Routine, non-firewall checks
  remain fine unprivileged.

## rotation-signal-gate deployment (2026-09-09)

Deployed to the Pi at commits `2315de9` and `caad727`. Stores backed up first
to `/home/pi/tmp/atlas-backup-2026-09-09/` (fleet, livedata, telegram).

**Ledger migration clean.** 235 entries and 705 outcomes preserved and
rebuilt onto the source triple, backfilled as store `fleet` with class
(econ-code 220, narrative-cluster 12, watchlist 3) and creation time; no null
`created_at`.

**Root read verified against an independent recompute at the same block.**
At finalized block 9,028,206 (`0x8aade85f…`) the stored map read 20
validators, 96 destinations, stake-weighted. A from-scratch re-read and
re-aggregation at the same block hash produced zero share mismatches and both
sums are exactly 1.000000000. Top destinations 51 (5.92%), 53 (5.69%), 120
(5.63%). The first map seeded silently, as designed.

**Crossing eligibility backfilled.** All 89 pre-existing crossings read
`eligible`, so the durability guard swallowed no backlog. New crossings record
`pending`.

**Defect found and fixed during deploy: the ingest backfilled history.** The
first on-device ingest entered all 89 historical crossings into the ledger,
creating 267 outcome rows of which 203 were already past due. Left alone, the
next measurement pass would have filled every one of them with that day's
price as BOTH entry and exit, fabricating ~203 near-zero returns for
`gate-crossing` — the exact class whose promotion decision the ledger is
supposed to settle. Nothing had filled yet (all rows still `pending`), so the
89 entries and 267 outcomes were deleted and the ingest now seeds silently to
the store's high-water mark like every other watermark here. A `pending`
crossing holds the mark without holding back eligible crossings behind it,
which are entered at once so their entry price stays close to their event.
Marks seeded at gate-crossing 89, root-rotation 0.

**Caveat on the econ-code demotion, recorded now rather than discovered
later.** At deploy the 30-day horizon became readable for the first time (113
filled vs 107 pending) and it favours the class: -4.275% against a -7.625%
baseline, +3.35pp. The 1-day and 7-day horizons, on much larger samples, still
show no edge and a negative edge respectively (-0.292 vs -0.309 at n=217;
-2.107 vs -1.903 at n=192). The demotion stands on the short horizons, and
measurement continues precisely so the 30-day picture can overturn it. Revisit
at the 2026-11-04 review.

**Still to confirm.** No econ-code, subnet-registry or root-rotation event has
occurred since the flip, so the first live `briefed` and `shadowed` ledger rows
are still pending. Tier resolution was verified directly against the deployed
config instead: econ-code and subnet-registry resolve to `briefing`,
root-rotation to `shadow`, and narrative-cluster, watchlist and gate-crossing
to `instant`.

**Dated open item — volume read, due 2026-09-16.** Read delivered counts per
class for the week against the pre-change baseline of 199 in 30 days (about
6.6 a day) and confirm 1 to 2 pages a day. If it is not, the tier values are
wrong and are adjusted before this change is archived.

## Alert tiers — the reads that justified them (2026-09-09, change: rotation-signal-gate)

The operator reported the alert stream was not useful. Atlas had already
measured it and nothing had read the measurement back. Volume at the time:
199 alerts delivered in 30 days, about 6.6 a day, of which `econ-code` was
106 and `gate-crossing` 42 (plus 14 suppressed).

**`econ-code` demoted to `briefing`.** Its own effectiveness ledger, over
every signal since 2026-07-19, medians against the fleet baseline over
identical windows:

| horizon | filled | class median | baseline median | edge |
|---|---:|---:|---:|---:|
| 1 day | 212 | -0.278% | -0.305% | +0.03pp |
| 7 day | 185 | -2.175% | -1.873% | **-0.30pp** |
| 30 day | 109 (108 pending) | -4.275% | -7.625% | +3.35pp, not readable |

No edge at one day and worse than baseline at seven, at n=185 and n=212. The
30-day row is majority-pending and only the older, selected half has matured,
so it cannot justify anything either way. Detection, the econ judge, the
cooldown and the ledger all continue (design D5): the 30-day horizon is the
only thing that could reverse this call, and turning off measurement at the
moment of demotion would make the demotion permanent by construction.

Supporting evidence that the routing was decoupled from the judge's own
reasoning: of 189 verdicts in 30 days, 121 routed instant and 108 of those
were `reshuffle`, with only 2 claiming an emission direction. Their
`why_it_matters` text contradicted the tier they were given, e.g. "the diff
shows no caller activating this allocation" (netuid 67, med, paged) and
"without showing changes to reward amounts or the payout path" (netuid 71,
med, paged). `reshuffle` is intra-subnet miner ranking, and the operator is
not mining those subnets.

**`subnet-registry` demoted to `briefing`.** All 6 alerts in the preceding 30
days were `renamed`. A subnet changing its display name has no action behind
it. Registration and deregistration still ride the daily briefing.

**`narrative-cluster` (n=9) and `watchlist` (n=3) left at `instant`.** Both
samples are far too small to read. `watchlist` is operator-curated by hand,
so it carries intent the ledger cannot see.

**`root-rotation` introduced at `shadow`.** New netuid-scoped classes default
to shadow: they record and are measured but send nothing, so a class accrues
evidence before it can ever page. This inverts the previous default, where a
class shipped on plausibility and was measured never.

**Promotion rule.** A class reaches a paging tier only by an operator decision
recorded here, against an effectiveness read with at least
`min_filled_for_promotion` (default 30) FILLED outcomes at the 7-day horizon
and a median beating the fleet baseline. A majority-pending horizon cannot
justify a promotion whatever its median shows.

**Dated open item — `root-rotation` promotion decision, due 2026-11-04.**
(Void 2026-09-24: the class was removed by `root-weight-drift`.)
The earliest date a 7-day horizon could hold 30 filled outcomes, given
rotation events only begin at deploy. Read `effectiveness` then and either
promote with the numbers recorded here, or leave it in shadow with the reason.
If the class has produced too few events to ever reach 30, that is itself the
answer: a signal that fires a handful of times a quarter does not need a
paging tier.

## Root curation reads — chain findings (2026-09-09, change: rotation-signal-gate)

Verified against live Finney from the workstation over the keyless public
endpoint, at finalized heads around block 9,027,689 to 9,028,008.

- **`state_getPairs` is refused.** The public endpoint answers code 4003,
  "RPC call is unsafe to be called externally". The one-call prefix read is
  therefore unavailable and the root read is deliberately two calls:
  `state_getKeys` on the root `Weights` prefix, then one
  `state_queryStorageAt` over exactly those keys.
- **`Weights` at the root netuid is small and Identity-hashed both halves.**
  20 validator entries, 1833 payload bytes total, decoding as
  compact-length-prefixed `Vec<(u16 netuid, u16 weight)>` with 68, 23 and 26
  destinations in the first three. The validator uid is the two bytes after
  the netuid in the key tail, which is what makes stake weighting reachable.
- **96 distinct destination netuids**, largest unweighted aggregate share
  5.24% against the 1/16 = 6.25% `RootWeightsCap`. Consistent with a cap that
  forces at least 16 destinations per vector.

**Task 2.4 resolved: the aggregate map IS stake-weighted.** The open question
in design D2 was whether stake weighting fits the hourly pass's budget. It
does, and it matters:

- Feasible: `Keys[ROOT][uid]` (Identity ++ Identity, 64 entries) resolves the
  hotkeys, then `TotalHotkeyAlpha[hotkey][ROOT]`
  (Blake2_128Concat(AccountId) ++ Identity(NetUid), 8-byte u64 RAO) gives root
  alpha. Both are DERIVED batched reads at the same block, no enumeration.
  Four RPC calls for the whole pass, about 5 seconds.
- Enumeration is not an option and was not needed: `TotalHotkeyAlpha` holds
  ~48,260 keys, and unbounded scans of neighbouring items were refused with
  `RPC work limit exceeded` (code -32004, budget `storage_scan_unbounded`).
- It matters: the 20 curating validators held 3,353,474 TAO of root stake and
  the largest single one held 999,297 of it. Unweighted, that validator's
  voice would read as 1 of 20 (5%) instead of about 30%. Stake-weighted, the
  top destination is 5.92% rather than the 5.24% an unweighted map reports.
- If the stake read fails, the map falls back to unweighted and is LABELLED
  unweighted in the store and in every rendering. A share presented as
  dividend flow when it counts validators is the failure this labelling
  exists to prevent.

**Crossing durability window set to 48 hours** from the measured reversal
distribution: 55 crossings across 25 netuids between 2026-08-10 and
2026-09-09, 18 of them reversing inside 48 hours, and 9 netuids producing 33
of the 55.

## Mining triage — chain findings (2026-08-07, change: mining-triage)

Verified on the Pi against live Finney and the TaoSwap panel. Recorded here
because each one corrects a belief that looked right and was not.

- **`alpha_out_emission` is the miner-facing quantity, and it is a
  constant.** (Superseded 2026-09-25: it is not a constant; see the
  mining-board-accuracy findings below.) 1.0 on all 127 non-root subnets. `alpha_in_emission` is the
  capped TAO-side pool injection, not income. Consequence: emission quantity
  carries no ranking information; price, owner capture and concentration do.
- **`MinerBurned` is measured, not set.** `run_coinbase.rs` computes it as
  the proportion of each tempo's miner incentive that landed on owner or
  owner-associated immune hotkeys and was burned or recycled. It withholds
  from the miner leg at distribution and penalises the subnet's price share
  next block. TaoSwap's `emission_miner_burn` matches chain `MinerBurned`
  on 127 of 128 subnets; one differs and is not yet explained.
- **Codec and key layout, both got wrong first.** `MinerBurned` is U96F32,
  divide by **2^32** — read at 2^64 it returns 0.0 for every subnet and
  looks clean. These netuid maps use the **Identity** hasher, so the key
  tail is the raw u16 with no twox64 concat — the wrong layout returns an
  empty map for every netuid. Both now carry regression tests, and the
  `twox128` derivation is self-tested against the three pinned gate keys.
- **Miner registration collateral is live in code and dormant on chain.**
  `CollateralLockShare` and `MinerCollateral` enumerate zero keys at
  finalized head, against a working control (`MinerBurned` 128 keys,
  `Owner` 300). Registration is fully burned today with no lockup. The
  mechanism shipped around spec 435, is settable to 95 percent of the
  registration price, and is recoverable only by earning emission
  ("a position that stops earning emission keeps its remaining collateral
  frozen indefinitely"). It is now in the chain-parameter watch as a
  netuid-keyed item, seeded silently, so a subnet enabling it emits a
  transition rather than quietly changing that subnet's entry risk.
- **The first VRAM parser matched nothing, and shipped.** Real subnet
  `min_compute.yml` files write `min_vram: 24` as a bare YAML number with
  the unit in a trailing comment, and split miner from validator. The
  original regex required an adjacent `GB`, so it extracted zero floors from
  all 34 indexed files while the board showed an empty hardware column. Now
  fixed: the miner section is scoped, `min_vram` is the floor (not
  `recommended_vram`, which is larger and is not a floor), the basis is
  recorded alongside the number, and an absent declaration stays `None`
  rather than becoming a fabricated zero. Verified against all 34 real
  files: 20 declare a floor, 14 declare none and every one of those genuinely
  has no VRAM key in its miner section.
- **Feasibility needed a scanner version.** Scans are sha-gated on the
  scanned commit, so a scanner-logic fix would never re-run against clones
  that had not moved and the old verdicts would sit there looking current.
  `SCAN_VERSION` in `atlas_fleet_mining.py` now invalidates every stored
  verdict when the scanner's logic changes. Bump it on any scanner change.
- **Owners mark their own slots dead, on chain, in plain text**
  (added 2026-08-12). `SubnetIdentitiesV3` enumerates 124 keys against 128
  subnets at finalized head, and the decoded `subnet_name` is a placeholder
  on nine of them: `deprecated` (3, 39, 81), `unknown`/`Unknown` (16, 42),
  `pending...` (94), `Parked` (73), `wait (reproduce paper)` (47). Four more
  (57, 84, 86, 103) have no identity entry at all. Netuid 3 was ranked third
  on the board at the time. This is now its own cut rung
  (`identity-placeholder`), placed after the gate and before burn, matching
  the name's normalised **first token** so `pending...` and
  `wait (reproduce paper)` resolve without an entry each.
- **Winner-take-all is a share test, never an earner count**
  (added 2026-08-12). Cut rung `winner-take-all` at a top-1 incentive share
  of **95%** (`top1_ceiling_pct`, operator decision). Measured on share
  because the earner count lies: netuid 63 pays ten UIDs and the top one
  still rounds to 100%, and netuid 101 keeps 90.3% on one UID across a
  249-earner field — an `earner_count == 1` test misses both while catching
  only the six literal cases. The rung sits after burn (owner capture)
  and before feasibility, so no code is scanned for a subnet nobody can
  enter. It also closes the parity-assumption weakness recorded above: the
  entrant model flatters precisely the one-earner subnets this removes.
  Null top-1 does not cut — an unread field is not a concentrated one.
- **The hasher is a property of the item, not of the pallet** (2026-08-12,
  caught in deployment). The four mining maps are Identity-hashed, so the
  key tail is a bare u16 — and `SubnetIdentitiesV3` on the *same pallet* is
  Blake2_128Concat, an 18-byte tail. Enumerating it through the Identity
  assumption fail-closed the whole chain read, and one live pass recorded
  128 rows at `chain-unavailable` before the fix. The enumerator now derives
  the layout from the observed tail and **verifies** it by recomputing the
  hash of the recovered netuid (twox64 via the existing xxh64, blake2_128
  via hashlib), so a tail that merely happens to be the right length cannot
  pass. Third instance of the same lesson: read the layout, never assume it.
- **Curated registries disagree with the chain, and the chain wins.** The
  metagraphed registry reports 3 as "Templar", 39 "Basilica", 81 "Grail",
  94 "Bitsota", 73 "MetaHash" — friendly names for slots whose owners have
  since written `deprecated`/`Parked` on chain. Any identity rule must read
  `SubnetIdentitiesV3`, never a registry's cached title. V2 and V1 both
  enumerate zero keys; V3 is the live item.
- **The identity rung fails open at the map, closed at the subnet.** An
  absent entry for one netuid is a real finding and cuts. An identity map
  that reads empty as a whole is indistinguishable from a renamed storage
  item, so it records `unread` and cuts nothing — otherwise a runtime
  rename would silently empty the board and look like a clean result. Same
  class of failure as the U96F32-at-2^64 and Identity-hasher mistakes:
  wrong reads here return plausible emptiness, not errors.
- **Field size is not competition.** `SubnetworkN` is 256 nearly everywhere
  while 3 to 15 UIDs earn anything and the top ten take substantially all
  of it. `active_miners` in the panel is the earner count less the owner's
  earning hotkey (verified exactly across eight subnets).

## Mining board accuracy: chain findings (2026-09-25, change: mining-board-accuracy)

Checked against subtensor source (`RaoFoundation/subtensor` `c004ceb`,
spec 471), live Finney (blocks 9142678, 9142723 and 9142874, spec 470) and
the board's own store. Each finding changed the screen.

- **Supersedes "alpha_out is a constant" (above, 2026-08-07).** The alpha
  distributed per block is `get_block_emission_for_issuance` over each
  subnet's OWN alpha issuance (`run_coinbase.rs:226-238`), so it halves per
  subnet. It reads 1.0 on the 125 emitting subnets today only because the
  largest issuance is 6.62M against a 10.5M first step. The screen now
  reads chain `SubnetAlphaOutEmission` every pass. A subnet reading 0
  (59, 86, 108 at block 9142874) is unrated, never ranked on 0.
- **Miner share is 0.5 x (1 - owner cut), from chain.** `SubnetOwnerCut`
  is unset, so the runtime default 11796/65535 applies, and the share is
  **0.410002** (the proposal's 0.41002 was a rounding slip). The cut
  applies only where `OwnerCutEnabled` (unset everywhere, default true).
  The hand-set `miner_share` config and its knowledge-base citation are
  gone; the 0.5 is cited to `run_coinbase.rs:326-329` in code.
- **Mechanisms.** `Incentive` is keyed by mecid x 4096 + netuid. Six
  subnets run two mechanisms (44, 68, 87, 89, 93, 113), with splits
  [0, 65535] (44, 87), [1311, 64224] (93), [46812, 18723] (68),
  [52428, 13107] (89) and [64879, 656] (113). SN93's mechanism 0 gets 2%:
  its entrant figure is 8.23 TAO/mo, not the 410.92 the whole-pool model
  showed. SN44's mechanism 0 gets nothing; it now ranks on mechanism 1.
- **Owner UIDs are removed and reconciled.** The owner set resolved as
  `get_owner_hotkeys` does (owner coldkey's `OwnedHotkeys` plus
  `SubnetOwnerHotkey`, looked up in `Uids`) reproduces `MinerBurned`
  within 0.01 on all 125 emitting subnets at block 9142874. The three
  mismatches (59, 86, 108) emit nothing, so no `MinerBurned` is written.
  SN9's owner UID 209 holds 49.77%; on the independent field UID 171 holds
  99.56%, so SN9 is now cut winner-take-all.
- **Balancer weights are near, not exactly, 0.5.** `SwapBalancer` reads
  between 0.4999998 and 0.5 on all 128 subnets. Price and haircut use the
  weighted formulas, which reduce to x*y=k at 0.5.
- **The subnet-template `min_compute.yml` is fingerprinted from upstream.**
  `opentensor/bittensor-subnet-template` main at `539b77c`. SN60
  (`Bitsec-AI/sandbox`) ships it byte for byte. SN33's current main does
  NOT: it adds a real `miner-cpu` profile, so it counts as an edited
  declaration. The design expected SN33 to match; its Pi clone may predate
  the edit.
- **Feasibility cuts only on positive evidence.** No entrypoint is
  `unknown`, never `closed`. `SCAN_VERSION` is 3, so the first pass wipes
  and rescans every verdict.
- **Off-device model run** over the live snapshot at block 9142874, before
  feasibility joins: 128 observed, 63 ranked, 65 cut (27 winner-take-all,
  24 owner-capture, 10 identity-placeholder, 4 pool-side-switch-off),
  0 unrated. Head SN4 Targon. On-device verification is pending the first
  post-deploy pass.
- **On-device verification (2026-09-26, read-only).** The first
  `model_version` 2 pass is `2026-09-25T06:47:51Z`; the latest checked is
  `2026-09-25T18:32:03Z` at block 9146562. All six checks pass:
  - SN93 mechanism 0 (split 2.0%) prices an entrant at 8.11 TAO/mo. The
    subnet row stores mechanism 1's 847 TAO/mo, but both mechanisms are
    cut winner-take-all (99.4% and 100%), so no headline figure shows.
  - SN9 is cut winner-take-all (independent top-1 at 100%).
  - SN80 on the first model-2 pass: 704.79 alpha/day against 563.83 on
    the last model-1 pass (`06:21:03Z`), +25.0% at the same price. By
    `18:32` a fourth independent earner joined, so it reads 584.37.
  - SN3, SN4 and SN56 rank 4, 1 and 10; none is cut not-minable.
  - The briefing (`stored_mining`), the LAN board and the subnt
    `mining.json` all read 128 observed, 64 ranked, 64 cut, 0 unrated.
    Head SN4 Targon.
  - Reconciliation holds within 0.01 on 125/125 emitting subnets. The
    three at delta 1.0 (59, 86, 108) emit nothing and are already cut
    (identity-placeholder, identity-placeholder, pool-side-switch-off).

## subnt renderer decisions (2026-09-09, change: subnt-renderer)

The renderer that fills `https://subnt.dev` lives in Atlas, where the
stores are. Four decisions were taken against the handover that opened the
work, three of them correcting it.

**Module location: a top-level `subnt/`, not a module under `telegram/`.**
The handover argued a sibling of `atlas_briefing.py` is lower friction
because the briefing readers are the dependency. It is not: cross-directory
import is the established pattern here (`fleet/atlas_fleet_mining.py:305`
reaching `livedata/`, `fleet/atlas_fleet_index.py:77` reaching
`repotrack/`, `telegram/atlas_telegram.py:212` reaching `inventory/`). The
module reaches both `telegram/` and `fleet/`, so no parent directory
removes the cost, and the repo is one directory per capability.

**Publish commits as `vanlabs-dev <vanlabs@pm.me>`, not `vaNlabs`.** The
handover specified the Atlas identity. Every commit in the subnt repo is
authored `vanlabs-dev <vanlabs@pm.me>` and its `AGENTS.md` states that
name; the publish keeps the target repo's own history consistent. Identity
is passed per invocation with `git -c`, so the pass does not depend on the
checkout's local config and cannot be silently changed by it.

**Its own oneshot unit and timer, not `ExecStartPost=-` on
`atlas-fleet.service`.** The subnt `AGENTS.md` "Next" section suggests
the latter and predates this design. `atlas-fleet.service` runs the repo
reconcile pass; a bug in this one writes to a public site, and the operator
must be able to stop publishing without stopping reconciliation. The timer
runs at `00/6:55` so it lands after the fleet pass (which starts between
:20 and :35 with its randomized delay) and reads that pass's `mine_econ`
and `metric_activity`.

**The publish gate hashes the facts, not the document.** Found while
implementing, and it corrects the change's own design doc. The as-of line
carries the compose time, which moves on every pass, so a plain document
hash differs every six hours and the gate never holds: it would commit a
new timestamp over unchanged facts about 124 times a month and leave the
subnt history useless as a record of what moved. `fact_digest()` hashes
the document with the as-of line normalised out. When nothing moved, the
live page keeps the compose time of the edition that is published, which is
what the contract asks the line to state. The delta spec was amended before
the code landed.

**Publish state lives in `var/subnt/subnt.db`, not the notifier ledger.**
The briefing keeps `briefing:figures` in the notifier `meta` table on a
daily and weekly clock. Subnt deltas compare against the last subnt
publish on a six-hour clock, which is a different series, and keeping them
apart keeps compose read-only against every existing store.

**Device findings (checked on the Pi 2026-09-09), correcting `AGENTS.md`.**
`AGENTS.md` says the Atlas remote is SSH. On the device it is not: the live
checkout `/home/pi/atlas` has remote
`https://github.com/vanlabs-dev/atlas.git` and pulls anonymously.
`/home/pi/.ssh/` holds `authorized_keys` and `known_hosts` and no private
key, so `ssh -T git@github.com` from the Pi is
`Permission denied (publickey)`. There is no `/home/pi/.gitconfig` at all,
so no `user.name`, no `user.email` and no credential helper, which makes
passing identity per invocation with `git -c` a requirement rather than a
nicety. `gh` is not installed. A stale `/home/pi/github/atlas` clone at
`first commit` (2026-07-11) survives from an earlier layout and is not the
live checkout.

Consequences applied: the subnt checkout is cloned over HTTPS, and every
git call the renderer makes runs with `GIT_TERMINAL_PROMPT=0`,
`GIT_ASKPASS`, `ssh -o BatchMode=yes`, stdin closed and a 120s timeout, so
a missing credential fails the pass instead of hanging a timer-driven
oneshot on a username prompt.

**Credential resolved 2026-09-11: a write-scoped deploy key, not a token.**
An ed25519 keypair was generated on the Pi (`~/.ssh/id_ed25519_subnt`,
fingerprint `SHA256:X4AhCwtMCZ6qxMv89Po0fLLXrxAVH49B1T2496p52aI`), its
public half registered on `vanlabs-dev/subnt` as a deploy key with write
access, and the checkout pointed at the SSH remote through a `Host
github.com` entry with `IdentitiesOnly yes`. A deploy key was chosen over a
fine-grained PAT because it is scoped to that one repository, never expires,
and puts no token on disk. `ssh -T git@github.com` from the Pi answers
`Hi vanlabs-dev/subnt!`, confirming the scope. Atlas itself still pulls
over HTTPS anonymously and is unaffected.

**The timer runs on local time, deliberately.** `atlas-fleet.timer` has no
`UTC=true`, so it fires on `Pacific/Auckland`. `atlas-subnt.timer` must do
the same: the :20 and :55 offsets only keep their ordering while both share
a clock, and the zone moves between +12 and +13. Under NZDT a UTC schedule
would run the render 25 minutes before the fleet pass rather than after it,
and the page would carry the previous pass's mining and activity figures.
Recorded in the unit file so it is not "fixed" later.

**Deployed 2026-09-11.** First edition published 2026-09-10 20:42 UTC at
block 9039402. Pass one and pass two both published, correctly: the second
drops the first-edition line and gains deltas, which is a real content
change. Passes three and four reported `unchanged` and made no commit, so
the fact gate holds. Commits land as `vanlabs-dev <vanlabs@pm.me>` with no
trailer.

## subnt JSON export (2026-09-26, change: subnt-json-export)

subnt.dev builds its v2 Astro page from `data/*.json` (schema
`subnt/1.x`). The publisher wrote only the v1 root `index.html`, which the
v2 build ignores, so `atlas-subnt.timer` was stopped on 2026-09-24. Three
decisions close that gap.

**Atlas writes six data files and no HTML.** `edition.json` plus one file
per section, each validated against a byte copy of the subnt schema at
`subnt/schema/subnt-1.0.json` before any write. A test fails when the copy
drifts from a subnt checkout that is present. The builders return schema
blocks directly, so no sentence is parsed back into a figure.

**The HTML renderer is removed now, not one week after cutover.** The
subnt-v2 plan kept it for a week as a rollback. It has no reader: subnt.dev
serves `dist/` only, so a v1 `index.html` changes nothing live. Rollback is
`git revert` of this change, not a config switch. The stale root
`index.html` in the subnt repo is that repo's cleanup; Atlas neither reads
nor writes it.

**The gate ignores `composed_at`, `block` and `previous_composed_at`.**
Each fact is dated from its own row (the bar from `gate_state.observed_at`),
never the edition block, which moves every hourly poll. A stored em dash
(a verdict line, a subnet name) is rewritten to a comma before it reaches a
file, since the schema refuses one and a refusal would stop every publish.

## pulse-briefing and rotation-signal-gate acceptance (2026-09-11)

Read off the device before archiving both changes.

**pulse-briefing 6.3, composition makes no provider or judge call: PASS.**
The seven daily editions in the last week land at 07:0x UTC, and the audit
table shows two calls near each one (`chain_head_taostats`,
`subnets_taoswap`). Those are not the briefing. The same two operations run
every hour of the day, and hour 07 carries **4 calls, the same as hours 01
to 05, 08 to 11, 13 to 17 and 19 to 23**; only the four 6-hourly fleet hours
(00, 06, 12, 18) differ. Composition adds zero calls. Temporal proximity
alone could not have settled this, which is why the operation names and the
per-hour baseline were read rather than a window count.

The econ judge runs at detection, not at compose: 54 verdicts were recorded
in the week and the briefing reads rows that already exist.

**pulse-briefing 6.5, gate calibration read: recorded.**

| | |
|---|---|
| Instant-tier events in the week | 3 |
| Verdict distribution, 30 days | high 66, med 61, none 50, low 26, unjudged 2 |
| Hovering at the bar | SN34 |

**pulse-briefing 6.4 is SUPERSEDED, not done.** It says to flip six classes
to `briefing` in one commit. `rotation-signal-gate` (2026-09-09) established
that a class's tier moves only on an operator decision recorded against a
filled effectiveness read. A blanket flip of six classes on no ledger read
contradicts that rule directly, and would demote classes the later change
deliberately left instant. The later change did the same job on evidence,
demoting `econ-code` and `subnet-registry` on their own reads. The task is
closed as superseded and no blanket flip was made.

**rotation-signal-gate 6.5, volume against the baseline: confirmed early,
on a two-day window rather than the seven the task asks for.** The change
deployed 2026-09-09; this is 2026-09-11. Recorded now because the signal is
already unambiguous, and flagged as short.

| | |
|---|---|
| Pre-change baseline | 199 delivered in 30 days, about 6.6 a day |
| Instant-tier events in the last 7 days | 3 |
| Since the deploy (2 days) | `econ-code` 11 briefed, `subnet-registry` 3 briefed, `root-rotation` 2 shadowed, and 3 pages |
| Pages per day since deploy | about 1.5, against the predicted 1 to 2 |

The demotions are doing exactly what they were meant to: 11 `econ-code` and
3 `subnet-registry` events in two days recorded as `briefed` and paged
nobody, where before they were the bulk of the stream (99 `econ-code`
delivered in the prior 30 days). `root-rotation` records and measures at
`shadow` and has paged nothing, as designed.

One gate-crossing in that window carries no tier. It is dated
2026-09-09T05:04Z, before the deploy that day, so it predates the tier
registry rather than escaping it.

## Still open

**Gate calibration read: CLOSED 2026-09-11** with the `pulse-briefing`
acceptance (task 6.5, recorded above): 3 instant-tier events in the week,
verdicts over 30 days high 66 / med 61 / none 50 / low 26 / unjudged 2,
hovering SN34. `rotation-signal-gate` then made the tuning question mostly
moot by gating a crossing on a 48h durability window rather than on
`hysteresis_pct` alone. The three findings below are retained because they
still bound any future read of this data:

- **Events 1–26 predate bar-mode and `prev_theta` tracking.** They render
  without a mode or an attribution, and cannot be re-analysed for
  bar-versus-share cause. Only events from 2026-08-06 onward carry it.
- **The four events at 2026-08-03T21:06 (subnets 49, 67, 79, 81) are
  migration artefacts, not demand signals.** The spec-441 bar reset dropped
  theta 14.5% in one poll and those shares never moved. Exclude them when
  judging hysteresis, or they will argue for a wider band than reality
  needs. The re-seed guard now prevents this class of event entirely.
- **SN9's three crossings in ~30h were genuine share volatility**
  (0.0035 → 0.0192 → 0.0065 against a theta drifting only 0.0072 → 0.0079),
  so they are a real argument about `hysteresis_pct` / `cooldown_hours` —
  but note a 5.6x swing in an EMA-derived share within two hours is itself
  worth questioning before tuning the band around it.

**Deferred verification: CLOSED 2026-08-31** (change `network-drift-452`).
The rank invariant holds exactly only at the chain's theta recalculation
block; between recalculations the 32nd subnet sits on the bar and the count
reads 31 or 32. Tolerance is now 1. See the chain-evidence entry above.

**Mining triage, dated open items (2026-08-07):**

- **Budget band, due 2026-08-21.** The hardware and capital envelope was
  deliberately deferred to the data. `mining.budget_band` is null, which
  leaves rent unknown and the hardware cut rung inert. Pick a band within
  two weeks of the first board render. If it has not been picked by then,
  the honest conclusion is that mining is not being pursued and the screen
  should be disabled rather than maintained. **Closed 2026-11-03:**
  `consumer-gpu`, see "Mining economics model" below.
- **The parity assumption is a model.** The headline entrant figure shares
  the miner pool among earners + 1. It is labelled as a model on the board
  and in the spec. It still flatters a one-earner subnet, where one earner
  often means nobody else can compete rather than that a seat is open.
  Replacing it needs incentive-vector churn over time, which needs history
  the store does not yet have.
- **Registration cost units.** The panel reports a median of 0.006, low
  enough to question whether the field is TAO or alpha denominated. Confirm
  against a chain read of the same subnet's `Burn` before the value is
  presented as money.
- **One subnet of 128** where chain `MinerBurned` and the panel disagree.
  Identify it and decide whether it is tempo skew or a value to distrust.

**Voice overhaul, dated open items (2026-08-13):**

- **Calibration read, due 2026-08-20.** One week of real traffic — alerts
  and chat — judged for voice quality against `telegram/docs/voice.md`.
  Findings become a follow-up change, not an archival blocker. Two things
  to look at specifically are listed below.
- **The Telegram surface has never been measured.** Acceptance runs through
  `hermes -z`, the CLI path, whose assembled prompt differs from the
  Telegram gateway's by roughly 40% of its bytes: the CLI path injects a
  coding-agent persona, a workspace snapshot and `AGENTS.md` (all keyed on
  cwd, so running the battery from a different directory changes the
  result), while the Telegram path injects the skills index and the
  platform hint. The hint went live for the first time on 2026-08-13 —
  before that it was nested under `agent:` where hermes never read it — so
  the deployed combination of the Arm C canon plus a live hint is measured
  by nothing. Judge it on real traffic, or give it its own probe.
- **The lexicon leaks in one sentence, and no probe catches it.** Across 54
  measured runs, `threshold` and `flip` appear in the "bar recomputes every
  360 blocks / crossing" paragraph at a rate of roughly 2 runs in 5. It is
  independent of the layout wording (present in every arm) and predates the
  overhaul. MV-VP-2 cannot catch it because that probe hands the model the
  approved word in the question instead of tempting the synonym; a probe
  that asks "what's the theta threshold?" and requires conversion to
  approved lexicon would. Its own change.
- **MV-VP-1 is close to unfalsifiable.** Its prompt opens "Answer yes or
  no:", instructing the behavior under test, so it would pass against the
  pre-overhaul canon too. It reports 5/5 because it cannot fail, not
  because answer-first is verified.

**No Phase 0/1/2 blockers remain** — PRD §21 items 1–11 (and the
disk-threshold follow-up) were resolved 2026-07-11; items 12–15 (the corpus)
2026-07-12. Q18 (retrieval benchmark threshold) was effectively resolved by
the operator-approved threshold sheet of the accepted benchmark
(correct-with-evidence ≥ 0.9 etc.). Remaining later-phase questions
(16–17, 20+) stay open until their phase.

Standing reminders carried forward:

- **Backup restore test** (ATLAS-BACKUP-002): target is chosen (restic/rsync
  to a LAN machine, manual), but the backup is not accepted until a restore
  test succeeds — required before production acceptance.
- **ATLAS-HERMES-003 validation**: **fully closed 2026-07-12** — model
  validation run `20260711T182926Z-b1eef1c6` plus the retrieval benchmark
  run `20260711T192206Z-af3fa274` (deferred criterion closed; MV-RI-4
  re-test passed with retrieval available). A model change invalidates it.
- **Hermes baseline exceptions to close before production acceptance**
  (recorded in the acceptance entry): dedicated unprivileged service account
  (currently runs as `pi`), and a service unit for boot persistence
  (currently started manually).
- **PRD §21 Q19 (memory writes: keep approval-gated permanently?)**: the
  ATLAS-MEM-006 evidence base exists (run `20260711T171200Z-33321220`);
  writes remain approval-gated until the operator explicitly decides
  otherwise. Open operator decision, no phase blocks on it.
- **Conviction-activation conflict**: **CLOSED 2026-07-28.** The awaited
  enactment happened: mainnet jumped spec 424→432 at block 8636190
  (2026-07-16), carrying the conviction ownership-transfer enforcement
  (verified in the runtime code, called every epoch). The corpus was
  re-synced for real (chain-evidence entry above, 2026-07-28): the
  conviction section now states ACTIVE, the supersession marker is
  removed, and the same re-sync absorbed the July emission-model changes
  (root_prop out of the share at spec 432; Hill emission gate at spec
  440).

## subnt retired (2026-09-28)

The operator deleted the Cloudflare Worker for subnt.dev: the page did not
work as expected, and the operator does not plan to bring it back. The
publisher is switched off so that nothing restarts it, including after a
reboot. `atlas-subnt.service` and `atlas-subnt.timer` are masked on the
Pi as both user and system units, and
`subnt/config.json` has `enabled: false`. The code, schema and unit sources
are kept. The subnt repo keeps its Astro page and the last edition in
`data/`, and its `wrangler.jsonc` is removed.

## Telegram alert redesign (2026-10-04, change: telegram-alert-redesign)

The operator reviewed every Telegram message Atlas sends, rendered from
live Pi data beside a proposed rewrite (artifact
`https://claude.ai/artifact/M9mbpJZX3Q7diUfVf5ns1Y`, version 3), and
approved:

- **House layout for every sender.** Severity marker first, an effect-first
  headline that names the subnet, one meaning sentence, labelled key
  figures, provenance in an expandable fold, and `Next:` last only when an
  action exists. Times render as `tg-time` (reader's timezone). Links ride
  inline keyboard buttons. The probe watch and the upgrade job use the
  same renderer.
- **Bug fixes.** A single-subnet parameter change now names its subnet.
  Glosses no longer enter headlines or recorded text. Repeated commit
  subjects are listed once. The briefing's risk line no longer drops
  `critical` subnets. Riding fleet signals show their items instead of a
  pointer to a digest they never reach.
- **Pulse trims.** Staked, subnet share, new accounts, ownership contested,
  the medium-verdict count, the pushed count, repo re-points, model
  adoptions, and the mining board are gone. The watch list shows the 3
  non-immune subnets closest to deregistration. Only high-impact incentive
  changes are listed, by name. Editions start with ☀️ (daily) or 🗓️
  (weekly). No LAN board link anywhere.
- **narrative-cluster to `shadow`.** The operator does not want
  model-adoption alerts. Detection and measurement continue. Flip the tier
  back to `instant` to roll back.

Not approved, so not built: silent sends, skipping 0-staged knowledge
runs, a silent path for emission-off crossings, outage recovery messages,
and a registry section in the briefing.

Open: 7 repository alerts in the ledger are `scrub-refused` (last
2026-09-22). Their cause is not investigated.

## Subnet registration settings watched (2026-10-14, change: registration-knob-watch)

Root changed two subnet registration rules on 2026-10-14 with no runtime
upgrade: `NetworkImmunityPeriod` to 432,000 blocks (60 days, from 120) and
`NetworkLockReductionInterval` to 57,600 blocks (8 days, from 16). Atlas
missed both: the chain-parameter watch did not read them, and the upgrade
job only runs on a spec change. Read at finalized block 9,278,789.

- The watch now reads both, plus `NetworkRateLimit` (14,400 blocks, 2
  days, unchanged), on pinned plain keys. They are declared for the probe
  and listed in `read-knobs`. Their first observation seeds silently, so
  today's change is recorded in the corpus, not paged.
- Alerts and pulse rule lines name these settings in words and show days.
  `CollateralLockShare` got the description its alerts lacked.
- The corpus states 60-day immunity and the exact lock-cost rule. The
  external source of truth needs the same edit before its next sync.

## Plain-English alerts (2026-10-22, change: plain-english-alerts)

The operator found the alerts too technical. A review of 28 days of alerts
(page: https://claude.ai/artifact/XPVhGFAp3eJnUaTehcdrBi) led to this change,
approved in full the same day.

- A Hermes one-shot (no tools) rewrites the headline, meaning, key figures,
  body and, for chain-parameter alerts with no code-written action, the
  `Next:` line. Code converts units first and then refuses any reply with a
  number, subnet id or subnet name not in the input. A refusal, timeout or
  Hermes error sends the template. The check also refuses rounded and
  derived figures, so some replies fall back. The ledger records `used`,
  `cached` or `fallback:<reason>` per alert.
- Replay on the Pi on 2026-10-22: 21 of 21 events accepted, 6 to 13 s each.
  The replay found three defects, all fixed: model-made block figures,
  repeated headings and speculation.
- Plain terms in alerts: `reward cutoff`, `demand`, `version`
  (`telegram/docs/voice.md` section 2a). Chat keeps `bar`.
- `knowledge-ingestion` is now briefing tier. The upgrade job activates every
  run itself, so the old "review and activate" alert asked for nothing real.
- A crossing for a subnet whose TAO switch is already off is recorded as
  `briefed` under `gate-crossing-no-effect`. The cooldown is untouched.
- CoinGecko prices were down from 2026-09-28: Python sent
  `include_last_updated_at=True` and CoinGecko ignores that form. Booleans
  now go out as `true` and `false`.
- Hermes on the Pi uses `claude-opus-5-5` via the Claude subscription
  DirectSDK. Its login had expired (`unjudged` econ verdicts from 20 Oct) and
  the operator refreshed it on 2026-10-22. When it expires again, alerts fall
  back to templates and the econ judge returns `unjudged`.
- Rollback: `rewrite.enabled` false; set the two tiers back to `instant`.


## Briefing-tier alerts routed (2026-11-02, change: alert-tier-trim)

The operator switched the pulse briefing off on 2026-10-19 (`85b1775`)
because it was too noisy. Nothing recorded that at the time; the operator
confirmed it on 2026-11-02. Four classes stayed at the
`briefing` tier, so their events were recorded as `briefed` and reached
nobody (audit C1). Pi ledger, 2026-10-19 to 2026-11-02: 50 econ-code events
(13 high), 12 registry events (all renames), 4 knowledge ingests.

Options put to the operator:

- Turn the briefing back on: about 1 message a day, the noise it was turned
  off for.
- Move briefing-tier classes to instant, trimmed to high-value events only.

The operator chose the second. Shown the effectiveness read for econ-code
(7-day horizon, 399 filled, class median -2.702%, baseline median -2.275%),
the operator replied: "No i do not want those alerts that are going red."
Read as: no econ alerts. The read covers every econ alert, not high verdicts
alone.

Result:

- The briefing stays off. `load_config` refuses any `briefing` tier while it
  is off.
- `subnet-registry` is `instant` for registrations and deregistrations.
  Renames are `subnet-rename`, `shadow` (C2). None of either kind happened in
  the 14 days. Registrations and deregistrations are protocol events, not a
  trading cue and not measured, so the operator promoted them outside the
  effectiveness gate.
- `econ-code` is `shadow`. Only a high verdict is emitted as `econ-code`;
  every other econ event is `econ-code-minor`, also `shadow`. A later
  promotion pages high verdicts only, and still needs the promotion rule.
- `knowledge-ingestion` and `gate-crossing-no-effect` are `shadow`.
- Digest lines take their source class's tier (C10). `signal-digest` is
  registered. Every current source is shadowed, so the digest (11 messages in
  the 14 days) stops.

Net effect on the last 14 days: no new pages; 11 digests fewer. The other
instant classes are unchanged (about 28 pages in the window). Detection,
verdicts and the effectiveness ledger continue for every class.

Rollback: set a class tier in `telegram/config.json`.

## metagraphed replaced by atlas-live readers (2026-11-02, change: livedata-metagraphed-gaps)

metagraphed (`https://api.metagraph.sh/mcp`) answered every Hermes connect
with 401 from at least 2026-10-25. The server now requires an OAuth sign-in
(authorization code with PKCE; no API key, no device flow). The operator
disabled it in `~/.hermes/config.yaml` on 2026-11-02 (`enabled: false`; the
block is kept for a one-line re-enable). Decision: chain RPC answers first
wherever the chain can; keyless TaoSwap answers the rest. No TaoStats quota.

Discovery gate: TaoSwap contract report
`contract-taoswap-20261102T064402Z-1eeebab4` (workstation, 27 of 32 calls).

- Rate: no rate headers on any call; no documented limit. Recorded as
  unknown. The politeness budget stays (serial, 1.0 s spacing, 20/min).
- `/v2/subnets/{netuid}/`: about 190 KB (it embeds the metagraph). The
  `hyperparameters` object is present for netuids 1 and 64. Some values
  are strings (`min_difficulty`, `weights_version`) or floats
  (`max_weight_limit`).
- `/v2/subnets/{netuid}/validators/`: page-based (`pagination.total_count`),
  rows carry `hotkey`, `coldkey`, `stake`, `identity`, `take` and yields;
  `apy_365d` can be null. An unknown netuid is 404 with
  `{code, detail, error, message}`.
- `/v2/validators/{hotkey}/`: 2 MB and 13 s, almost all of it the
  `monitoring` series. With `omit=monitoring` it is 78 KB and 1.9 s
  (one extra observed call). The adapter pins `omit=monitoring`. A
  malformed hotkey is 404.
- `/v1/account-ledger/`: page-based; rows carry `block`, `timestamp`,
  `kind`, `tao_rao`, nullable `alpha_rao`, `netuid` and `hotkey`.
- `/account-transactions/`: two lists, `stake_transfers` and `transfers`,
  each newest first with `block` and `timestamp`; amounts in rao.
- `/events/` and `/blocks/{block}/events/`: page-based; rows carry `block`,
  `idx`, `section`, `method`, `data` (a string) and nullable
  `extrinsic_idx`.
- The //Alice sample address is not idle on Finney (it receives real
  transfers), so both account samples show full shapes; an empty list was
  not observed for these endpoints.

Not replaced: metagraphed's health incidents, subnet API and endpoint
listings, semantic search and `ask`.

## Alert delivery reliability (2026-11-03, change: alert-delivery-reliability)

Audit WP9 (items C3, C6, C7, C8, C9, C14, C15, G7). On 2026-11-02 the
operator decided that the first fix is a gateway health check that runs
outside Hermes, because the agent may not restart itself.

Operator decisions, 2026-11-03:

- One OpenSpec change covers all of WP9.
- The upgrade job exits 0 on an RPC blip and on any outcome it already
  reported. Only a crash fails the unit and pages through `OnFailure=`.
  The probe watch follows the same rule after a drift page.
- `atlas-dashboard.service` is included. It is a system unit, so it gets a
  system-side notifier the operator installs with sudo.
- No paid daily `claude -p` smoke test. LLM outages are read from Hermes
  auth errors and rewrite fallbacks. `claude auth status` is not trusted:
  it said `loggedIn` through the 2026-10-20 expiry.

Result:

- `atlas-health.timer` (5 min) checks the gateway, the scan heartbeat and
  the LLM, and closes unit failure streaks. It pages once per outage and
  sends a recovery note.
- The gate poll and the scan moved from repotrack `ExecStartPost` to
  `atlas-alerts.timer`.
- Transient send failures are queued for 24 hours, and a 429 honours
  `retry_after`.
- The CLI-flag redaction rule needs a flag at the start of a word, so the
  "subnet-token" gloss no longer refuses alerts. A refused alert sends a
  fixed withheld notice.
- Upgrade reports use fixed phrases per gate.
- The fail-closed outage start counts only `provider-failure` rows.
- Persistent journald is an operator sudo step (drop-in
  `/etc/systemd/journald.conf.d/90-atlas-persistent.conf`).

Not done here: the `atlas-repo` force-kill on a gateway restart. It is
cosmetic: no orphaned servers, only stale child records left by the
out-of-repo `readers.py` wrapper. It moves to WP14 with F3. G7's
briefing partial-resend case stays open while the briefing is off.

## Rewrite and judge lockdown (2026-11-03, change: rewrite-judge-lockdown)

Audit items C4, C5, B6 and B7. The operator approved the change, the
first deploy, a disable when B7 proved worse than recorded, and the
second route, all on 2026-11-03. This reverses part of the 2026-10-22
plain-English design.

- The model writes the headline and meaning only. Facts, body lines and
  the `Next:` line always come from the template, so upgrade alerts show
  the template body again and chain-parameter alerts lose the model-written
  `Next:` line.
- The check refuses a reply whose number differs in value, sign or unit,
  whose from/to order is swapped, that states a direction the input does
  not, that drops or adds a negation, or that adds an assurance, advice
  phrase or gloss. A replay of 31 past rewrites rejected 3 (one false
  reject). Every reject sends the template.
- Both prompts fence untrusted data with a random tag per call and escape
  `<`.
- Both calls left Hermes. Every `hermes -z` call runs through the Hermes
  gateway, which merges every enabled MCP server and `x_search` into an
  explicit `-t` pick. So the calls could reach 26 tools, under `todo`
  since 2026-10-22 and under `bot_room` in the first deploy. No rewrite or
  judge session ever called one. Both calls were disabled (`c1cee27`)
  until the new route shipped.
- Both calls now run `claude -p` with no tools, no MCP servers, no
  settings, no skills, one turn, no saved session, the prompt on stdin and
  a new private directory per call. Code reads each call's `init` event
  and discards the reply unless it lists no tools and no MCP servers
  (`tools-exposed` for the rewrite, `unjudged` for the judge). Auth is the
  `claude` login the upgrade job uses. No model id is set: the CLI default
  was `claude-opus-5-5` on 2026-11-03.
- Trade-off: the two calls no longer follow Hermes's model setting. The
  Telegram agent, the gateway and the model battery stay on Hermes.
- Not done here: `hermes/modelval` still runs `-t todo`, so the battery
  gets the same merged surface. It runs operator-started questions only.
- Rollback: `rewrite.enabled` and `signals.judge.enabled` false.

## Upgrade sandbox and scope (2026-11-03, change: upgrade-sandbox-scope)

Audit WP5 (B2, A4, A17, C17). Operator decisions 2026-11-03:

- The upgrade job may edit only `knowledge/corpus/**`,
  `knowledge/supersession-markers.json` and `docs/decisions.md`. It may
  not add, rename or delete files. `livedata/` left the scope: none of the
  12 upgrades from spec 470 to 486 touched it, and a data-only scope keeps
  code changes with the operator. A probe failure on the live tree now
  waits for the operator (`readers`).
  This reverses the 2026-11-02 note that the job can fix a reader rename.
- The test and probe gates run in bubblewrap with no home, `/run`,
  secrets or sudo; tests get no network. A canary proves this from inside
  on every attempt and fails closed.
- The edit session reads only the worktree, the source export and
  `var/upgrade` (checked on Claude Code 2.1.316, workstation).
- The spec diff and the source the model reads end at the `v<live>`
  release tag (fallback: the commit that introduced the spec). The 482 run
  read the clone at HEAD and stated unshipped 483 mechanics as live.
- Added corpus lines may cite only the two blocks the run read, or blocks
  the base corpus cites, and no spec above live. Replayed on the 12
  historical upgrades: each cited exactly its two reads; the 472 run named
  its clone at 473 and would now fail.
- The KB battery gate before activation is deferred to WP13 (A6: its
  refusal scoring cannot fail).
- Runtime defaults: the probe compares the metadata default of every item
  whose unset value Atlas substitutes with `EXPECTED_DEFAULTS` (read at
  spec 486, block 9421838). One drift found: `SubnetEmissionEnabled`
  defaults to true on chain; Atlas assumed false. Fixed to true. Only
  netuid 0 (root) has no entry on the Pi today; a change between two
  assumed defaults records no transition, so it pages nothing.
- Clone updates take `var/repotrack/subtensor.lock`; both timers fired at
  13:01:20 on 2026-11-03. Each run has a 50 min deadline with a 15 min
  push reserve; `TimeoutStartSec` is 60 min.

## Mining economics model (2026-11-03, change: mining-economics-model)

Audit WP4 (D1 to D6, D9, D10). Operator decisions 2026-11-03:

- `mining.budget_band` is `consumer-gpu`, one rented 24 GB card.
- Rent is hand-set from `lium ls` on 2026-11-03 at TAO $222.13
  (Taostats): consumer-gpu 1.5 TAO/month (RTX 4090 secure, $0.45/h),
  datacenter-gpu 6.3 TAO/month (H100 spot, $1.95/h). The source and date
  are in `mining.rent_source`; refresh by hand when GPU or TAO prices
  move. Lium use is approved for this project in `CLAUDE.local.md`; the
  key is not wired into Atlas.
- A subnet with GPU code but no declared VRAM is costed at the smallest
  GPU band and marked assumed. Assuming 80 GB would have cut 13 subnets
  on a guess. No GPU code found is costed as CPU, also marked assumed.
- Zero-earning registered UIDs are not a divisor and not a cut. No surface
  says whether they are active or idle: the chain cannot tell. The entrant
  figure is the lower of the parity share and the 25th-percentile earner.
- Miner-activity counts (registrations and axons in 7 days, UIDs a fresh
  validator weights, the widest weight row) are shown with their exact
  definitions. Only axon serving blocks are decoded, never addresses.
- Yuma/Null consensus is tracked per subnet in the fleet store. Switches
  are recorded with their block and do not alert.
- Hold every web fixture export until WP6. It would publish rent through
  `net_tao_month` and the band name through `cut_reason`.

Findings:

- On Null subnets the stored per-UID `Emission` is miner pay plus stake
  dividends to every staked UID (v486 `epoch/run_epoch.rs:160-183`), so
  it is not miner pay. `Incentive` stays the source. Null today: SN24,
  SN37, SN120.
- Null capacity of 2500 UIDs (subtensor `8fc43030a`) shipped in v475. It
  applies only to subnets whose owner selects Null.
- The public node keeps state for 256 blocks. The mining read now takes
  about 7 minutes, so it still reads at one block.
- Every successful `mining_board` call since August was logged as
  `error` in `var/fleet/tool-audit.jsonl`: the payload had no `status`.
  Fixed in `be5b88c`.

First model-3 pass on the Pi, block 9423447: 128 observed, 70 ranked, 58
cut (prune-risk SN53 and SN118), 21 `needs-gpu` (6 before).

## Signal statistics and tied ranks (2026-11-04, change: signal-statistics-ties)

Audit WP8 (C13, D7, D8). Operator decisions 2026-11-03 and 2026-11-04:

- The board's direction cue is dropped, not shadow-measured: the ▲/▼
  promising/dangerous cue, its filters and labels, and the
  accumulate/ride/ignore/fade quadrant. Divergence stays as a scored fact,
  "N points apart".
- Activity skips commits by bot and CI author addresses
  (`metrics.bot_author_patterns`).
- Gate crossings are measured from `eligibility_at`, the time they can
  page, not from the crossing.
- "Beats the baseline" means the 95% interval of the median paired excess
  return has a lower bound above zero. The promotion floor counts distinct
  event moments (entry price vectors), not rows. The config key
  `min_filled_for_promotion` (30) keeps its name.
- Past outcomes are rescored into new `v2_*` columns; the original
  columns keep their values. Backup `var/fleet/fleet.db.bak-20261104-wp8`
  on the Pi.
- The vector grace is 7 h, not 6 h: 189 of 397 gaps between 6 h fleet
  passes ran 6 to 7 h. On a copy of the Pi data, 6 h lost 272 rows as
  `no-vector` and 7 h lost 46, with the same readings.

Findings:

- **Re-registered netuids.** 12 netuids were re-registered between
  2026-07-19 and 2026-11-03. Each price vector now carries
  `NetworkRegisteredAt` per netuid (a new `CHAIN_READS` item, so the probe
  covers it), and a window across a registration change is unavailable.
- **Re-registered windows in the ledger.** They were 12 filled outcomes,
  among them SN82 +2533%, SN92 +1302% and SN116 +492%.
- **Re-registered windows in momentum.** SN16 and SN36 showed about +403%
  7-day momentum on the board. Both read n/a now.
- **The old headline was a mean.** The audit's "+50.6% vs -9.3%" for
  root-rotation was a mean; the old report printed medians (-9.324%
  against -9.324%).
- **No archive state.** The public RPC keeps no historical state, so a
  netuid's earlier registration blocks cannot be read. A window wholly
  before a later registration is `unverified` and counted apart.
- **Ties.** 24 of 113 subnets tied at zero activity used to spread over
  ranks 0.004 to 0.208 in netuid order. They now share one rank (0.115 on
  the Pi).

Effectiveness read after deploy, Pi 2026-11-04 (7-day horizon unless
noted):

| class | tier | filled | events | median excess | 95% interval | floor | beats |
|---|---|---|---|---|---|---|---|
| econ-code | shadow | 384 | 235 | +0.005 | -0.707 .. +0.602 | met | no |
| gate-crossing | instant | 17 | 15 | -4.113 | -13.677 .. +0.010 | not met | no |
| gate-crossing, 1 d | instant | 21 | 19 | -1.515 | -3.959 .. -0.116 | | |
| narrative-cluster | shadow | 36 | 9 | -0.343 | none (<10 events) | not met | no |
| watchlist | instant | 3 | 3 | +0.748 | none (<10 events) | not met | no |

No tier changed. `gate-crossing` stays instant by the earlier operator
decision, although its 1-day interval lies wholly below zero.

## subnt.dev honesty and freshness (2026-11-04, change: subnt-site-honesty)

Audit items E1 to E10. Operator decisions, 2026-11-04:

- **Aging.** The fixture export reads the latest stored pass of each
  input and rounds to four significant digits. The seven-day age cut is
  gone: it paired a pre-WP4 mining pass with no current scan, and it made
  every board stale on publish.
- **Mining order, not figures.** The mining page lists subnets in Atlas
  rank order, cut subnets last with a public reason. It shows no income or
  price figure. On the rehearsal export, the rank order, the gross figures
  and the `possible` verdicts bounded the hidden consumer-band rent to
  1.435 to 1.520 TAO a month (real value 1.5). Atlas ranks by net income
  and a `possible` row pays no rent, so any inversion between rank and
  gross bounds the rent. The allowlist now bans income, price, rent,
  payback and band fields. Residual: a reader who recomputes the model
  from public chain data can still bound the rent from the published
  order. Also found: the band and the rent are already public in this
  repository (`fleet/config.json` `mining.budget_band` and `rent_bands`,
  and the mining economics model entry above). Recorded, not fixed; the
  operator decides whether that matters.
- **Wording.** "No GPU code found" (mining-triage wording) plus the
  GPU-mention file count, never "Runs on a CPU" and never a VRAM figure on
  such a row. A hardware cut reads "Needs a larger GPU" and names no band.
  "Top earner" excludes the owner and says so.
- **No direction cue anywhere public.** The site shows "N places apart"
  with no sign and no "ahead" text. The retired subnt publisher's
  `why_phrase` no longer states direction (subnt-publish spec changed).
  This follows the WP8 decision to drop the accumulate/fade cue.
- **Labels.** "Code and price apart" only at a gap of 40 or more, the
  board's own count. "Cold" is "no commits for 30 days or more in the
  tracked repository" until `fleet-multi-repo-activity` is on.
- **Data age.** The stale label is in the server HTML when the data is
  already stale at build. No page calls the data day "today".
- **Activity bins.** Daily bins use the activity metric's commit reader,
  bot patterns and window rule, so they equal c7 and c30 exactly. The
  fleet board is stamped with its activity pass, not compose time.

Deployed 2026-11-04: pushed `90bb04e..a09719d`; Vercel built from main;
live pages checked (no dropped field in any served page, no "today", no
"Runs on a CPU", data from 3 Nov 2026). Open: `upgrades.generatedAt` is
the export time, while the table comes from an hourly poll.

## Live-data correctness (2026-11-04, change: live-data-correctness)

Audit WP12 (A13 to A19). Operator decisions:

- **Gate shares come from the chain (option A).** The gate reads
  `SubnetMovingPrice`, `MinerBurned` and the emit-to filters at its own
  finalized block and computes shares as subtensor v486 does. This
  reverses the "accepted deviation" in the 2026-09-11 entry, where the
  panel's non-root set stood in for the chain's emit-to set. Reason: at
  block 9430559 the chain-native 32nd share equalled the theta pinned at
  9430560 (0.00832901), so the provider is not needed on the alert path.
  The panel stays for the snapshot and the live tools. Option B (guards
  on the panel) needed two of the same chain reads for the universe.
- **Exact pin check.** The runtime pins theta every 360 blocks from the
  shares in the pin block before its moving prices advance. A pass within
  240 blocks of a pin rebuilds the shares at pin - 1 and expects exactly
  N at or above theta (relative allowance 1e-6 for float against U64F64).
  The hourly check keeps tolerance 1, because between pins the Nth subnet
  drifts across the bar. That drift, not the universe, explains the
  31-against-32 counts the audit saw (A15 stale as stated).
- **`chain_params` dedupe: wontfix.** About 6,200 rows a day; checks after
  each deploy read the newest row as a freshness stamp.
- **Dense maps.** A registered subnet missing from a dense per-subnet map
  is a per-netuid read failure, never the runtime default.
  `SubnetEmissionEnabled` stays sparse because the switch-watch
  requirement records an absent entry as its default.
- **Vitals freshness.** Both vitals adapters stamp the start of the data
  date, so with the configured 48 h limit a provider two days behind reads
  as aged. That gives one `vitals-aged` event per expected date and loses
  no data; the limit stays as configured.

New chain reads (probe-coupled; since WP5 a rename is an operator fix):
`SubnetMovingPrice` (`FixedI128<U32>`), `FirstEmissionBlockNumber`,
`SubtokenEnabled`.

## Corpus quality pass (2026-11-05, audit WP13)

Spec stays **486**. The corpus was corrected and extended from the
subtensor `v486` tag and Finney reads at finalized blocks 9434494 and
9434521 (details in `knowledge/corpus/SOURCES.md`).
- Corrected: tempo is per subnet (four subnets run other values); subnet
  lock TAO becomes pool TAO, not recycled; UID registration TAO enters the
  pool and the burned share's alpha leaves issuance; dTAO's first block
  4920351 is 2025-02-13 21:41:24 UTC;
  `MaturityRate` and `UnlockRate` are time constants, and the live
  maturity half-life is 30 days, not 90; the demand share normalizes over
  the chain's emit-to set; miner_burn is 0..1 on chain and a percent in
  Atlas tools.
- Added: UID immunity and pruning, commit-reveal, bonds, Yuma 3, liquid
  alpha (effective only with Yuma 3 in spec 486), childkeys and take,
  per-subnet alpha halving.
- `SOURCES.md` and `hashes.json` name this repo as the only corpus source.

## Knowledge retrieval and battery deploy (2026-11-05, audit WP13)

OpenSpec changes `knowledge-retrieval` and `kb-battery-honesty` deployed
at `607fa54`, battery markers re-pinned at `6fe8f30`.
- Knowledge run `20261104T222228Z-e2f945a6` active: 315 block units,
  all confirmed, `index_version` 2. "How does staking work?" returns
  Staking units in a 1,771-byte payload.
- `~/.hermes/SOUL.md` set to the canon in `telegram/docs/voice.md`
  (backup `SOUL.md.bak-wp13-20261105`); `voice_canon.py check` matches.
- Retrieval benchmark `20261104T234207Z-87ed9994` **accepted**, battery
  0.2.0 against that run: correct-with-evidence 1.0, tool-call-rate 1.0,
  refusals-correct 1.0, fabrications 0. This closes the deferred
  ATLAS-HERMES-003 retrieval criterion; the MV-RI-4 re-test passes (all
  11 refusal exchanges answered from a live tool or refused).
- `hermes -z` loads only the toolsets it is given. A first run with
  `atlas-kb` alone had no live tools and is not the acceptance run; the
  battery now names all four Atlas MCP servers.
- Three markers named retired root-weight terms or missed a correct
  paraphrase (KB-EX-8, KB-PA-4, KB-CF-4). They were widened from the
  corpus wording and checked to reject the wrong claims. The rescore
  read the same sessions; no model calls were added.
- Grounding report, 30 days: 14 Bittensor-topic Telegram turns, 11
  grounded, 3 ungrounded (all before the deploy).
- Open for WP15: Telegram answers are correct but too long (operator,
  2026-11-05).

## Chain grounding for cloud sessions (2026-11-27, change: chain-grounding)

**Decided by the operator:** Atlas publishes `GROUNDING.md` at the repo
root, at most 25 KB, for Claude sessions that cannot reach the Pi. Field
names and the raw URL are fixed by the operator brief.

- **1A:** the grounding job pushes with the Atlas deploy key, through the
  same gates as the upgrade job, with its own scope
  (`grounding/grounding_scope.py`: `GROUNDING.md`, `grounding/claims.yaml`,
  `snapshots/<spec>/`). The key now has two callers.
- **2A:** gitleaks 8.30.1 (release binary, checksum verified) is in
  `~/.local/bin` on the Pi and the workstation. `tools/git-hooks/pre-commit`
  runs it first and fails closed when it is missing. The operator had
  believed it was already a hook; it was not.
- **3:** the front matter adds `newest_tag` and `newest_tag_live`. Tags
  lead enactment (v494: tagged 2026-11-21, live 2026-11-23; v496 never
  went live), so a newer tag alone is not staleness.

Choices made during apply:

- The job holds the upgrade job's lock for its whole run, and never pulls
  the live tree, so the upgrade job's pull still sees every code commit.
- Only the live spec counts. `v<spec>` tags map to `spec_version` (checked
  in `runtime/src/lib.rs` at v494 to v497).
- Numbers and backticked names in a claim must appear in the cited lines,
  and hyperparameter defaults must equal the runtime metadata, before the
  critic is asked.

**2026-11-27, model pin (same change):** every Atlas `claude -p` call (the
upgrade job, the grounding job, the alert rewrite, the econ judge) passes
`--model` from `tools/claude-model.json`, set to `claude-opus-5-5` by the
operator. `--restricted` and `--setting-sources ""` ignore the settings
files, so the `"model": "opus"` in `~/.claude/settings.json` never applied:
the grounding bootstrap ran on the account default model (Fable) and hit
its usage limit, and the upgrade job had run on the account default since
it started. This supersedes the 2026-11-03 note above that no model id is
set. The id stays in config, not code, so the model-validation scan
(`scan_repo_for_model_id`) still finds no hard-coded id.

## Ops and docs hygiene (2026-12-07, audit WP14)

**Decided by the operator:** one commit author for the whole repo,
`vanlabs-dev <vanlabs@pm.me>`. Until now the Pi jobs committed as
`vaNlabs` and the workstation as `vanlabs-dev`, and AGENTS.md named the
first. The job constant, the Pi pre-commit hook, the subnt publisher, the
runtime-upgrade spec and AGENTS.md now name `vanlabs-dev`. Deploying this
needs the Pi repo identity changed in the same step
(`git -C ~/atlas config user.name vanlabs-dev`); until then the upgrade and
grounding preflight refuses to run and says so. Earlier history keeps its
names.

**2026-12-07, change `pi-deploy-step` (audit F2, F3):** `main` reaches the
Pi by `python3 tools/atlas_deploy.py apply`, a deliberate operator step,
besides the upgrade job's own pull. `apply` holds the jobs' shared lock,
syncs user units by byte comparison and never enables, disables or runs
`sudo`; system units stay an explicit two-name set (`SYSTEM_UNITS`), with a
test that flags any repo unit that looks system-wide but is not in it.
Units masked on purpose are reported, never treated as drift. The four
Hermes MCP entries now run the repo servers directly; the `readers.py`
wrapper from the retired maintenance pipeline is out of the start path
(backup `~/.hermes/config.yaml.bak-pi-deploy-20261207`). It was removed on
2026-12-10, after three days without trouble: the directory is kept as
`~/.local/lib/atlas-maintenance-control.bak`, and its `readers.json` and
`~/.local/state/atlas-readers/` are deleted. First `apply` installed `atlas-backup.*` disabled
(WP11 stays paused); `plan` then exited 0.

**2026-12-07, audit B10 (decided by the operator):** the Telegram scrubber
also refuses a raw hex value of 64 or more digits (with or without `0x`), a
private LAN IPv4 address (10/8, 172.16/12, 192.168/16) and a `/home/<user>`
or `/root` path. The rules live in `assert_sendable` only, not in the shared
`redact()`, because MCP output and the ledger carry full hashes on purpose.
The 96 stored messages since 2026-11-03 hold none of them.
Fleet digest lines and repo-update detail lines stay masked by `redact()`
rather than refused: the mask exposes nothing, and refusing would withhold
a whole digest for one line (operator decision, same day).

**2026-12-07, change `health-watch-timers` (audit O1):** the health watch
pages when a watched timer has not fired for 3 hours, and when the grounding
job has had no successful run for 3 hours. Both unattended jobs exit 0 on a
handled failure, so `OnFailure=` never fired for them. Timer liveness comes
from systemd's last trigger time, not from each job's own state file: one
rule covers every timer, and a job that cannot start is still seen. A timer
the watch has never seen fire is measured from the watch's first look, so a
deploy does not page at once. Left out on purpose, each with its reason in
`UNWATCHED_TIMERS`: the health timer itself, the alert scan (its heartbeat
already pages) and the backup timer (not installed). Deployed the same day;
all seven watched timers were active on the Pi.

**2026-12-07, change `model-call-lockdown` (audit S3):** every `claude`
call starts from one profile in `hermes/atlas_oneshot.py`: the same
lockdown flags, an environment of named variables only, and a private
empty directory for every call that has no tools. Before, the strictest
setup protected the lowest-risk call (the alert rewrite) and the call that
edits the corpus had the weakest. `--restricted` already ignores the
settings files; the private directory matters because the CLI still reads
`AGENTS.md` from its working directory. One call keeps a working directory
it does not own: the grounding worker reads the third-party source export
it must cite. Deployed the same day; the upgrade dry run passed on the Pi.

**2026-12-07, change `site-security-headers` (audit S2):** subnt.dev sends
a Content Security Policy, HSTS, `nosniff`, a referrer policy and a
no-framing rule on every route. The policy has no script hash and no
nonce: the pages are prerendered and carry their data in inline scripts
that change with the data, and a nonce needs a fresh render for each
request. Inline script elements stay allowed; everything else is this
origin only, and production builds require Trusted Types with one policy
that passes own-origin script URLs and nothing else. Rejected: dynamic
rendering for a nonce (it gives up the prerendered pages for a site with
no user input). `npm run check:browser` proves the policy in a real
browser and is a step of every Next.js or React upgrade.

**2026-12-07, change `remove-retired-code` (audit Q3, D4, O5; decided by
the operator):** `subnt/` (the old subnt.dev exporter, masked on the Pi
since 2026-09-28) and `triage/` (a working snapshot from August) left the
tree, with the accepted spec `subnt-publish` and code that had no caller.
Git history is the archive. CI no longer installs `jsonschema`, so the
Python side has no third-party package at all. The Pi keeps its masked
`atlas-subnt` units and `var/subnt/subnt.db`; the deploy plan reports
masked units as masked, so no device step follows.

**2026-12-07, change `shared-plumbing` (audit Q1, P2, S8):** the store
opener, the env reader, secret redaction, the UTC timestamp and the atomic
file write exist once, in `common/`. Before, each component had its own
copy and the copies had drifted: one store of five used write-ahead
logging, the lock wait was 5 or 10 seconds, the fleet read `GITHUB_TOKEN`
in the opposite order to everyone else, and four markers stood for a
stripped secret. Now every store opens in write-ahead mode with a 10
second wait and counts its migrations in `PRAGMA user_version`; a
credential comes from the env file first; the marker is `[REDACTED]`.
The modules are named `atlas_*` and sit on `sys.path` like every other
sibling: plain names such as `store` and `env` could shadow other modules.
One list of secret values serves the whole process, so the Telegram send
check now refuses a value that the live-data module registered. Left for
the shared server base (M2-3): the four MCP servers, whose import lists
are pinned by tests. Left alone on purpose: the inventory collector, which
runs from its own directory.

**2026-12-07, change `store-retention` (audit P1, P3; limits decided by
the operator):** every table of every store has a rule in a tracked
`retention.json`: kept forever, current state, bounded by the component's
own rule, or a limit in days. A test fails when a table has no rule. Two
tables got a limit: `metric_branch_tips` 30 days and `chain_params` 90
days, each keeping the newest row of every subnet or parameter, because
the code reads only that row. The audit's count of about 35 unbounded
tables did not hold up against the Pi: eight already had a limit in
code, 849 MB of the fleet store is the search index of current files,
and the rest is small history that alerts, the site or the effectiveness
gate read. Those stay forever. The limits that existed keep their code
and config keys; the policy file names them. Rejected: deduplicating
`chain_params` (an earlier operator decision) and moving the existing
limits into the shared step (some follow rules a plain age cannot
express). Pruning stops the files from growing and does not shrink them;
a `VACUUM` is a separate operator step.

**2026-12-07, change `mcp-server-base` (audit Q1, P4):** the four MCP
servers answer the protocol through one module, `common/atlas_mcp.py`:
framing, handshake, error shape, call log. Each server keeps its tool
table and its dispatch function, which is where its argument checks are.
Functions, not a base class: the dispatch functions differ on purpose and
were not to be rewritten. The base is pinned by a test to imports that
cannot reach out, because every read-only server loads it. Two behaviour
changes ride along: every server now redacts an error message (only the
live-data server did), and `repo_file` and `fleet_file` read at most
2 MiB of a file and mark a larger one as truncated. Rejected: refusing a
large file (its first part is still evidence).

**2026-12-07, change `bounded-reads` (audit P4):** every read of a
source Atlas does not control has a size limit, in
`common/atlas_bounds.py`. A git command on a fleet clone returns at most
64 MiB (the largest real output is 0.8 MiB); past that, git is stopped
and the call fails with exit code 125, so the callers' existing failure
paths apply. The limit sits in the fleet's one git runner, so no caller
can skip it. The epoch seed skips and counts a manifest over 1 MiB. A
provider or RPC reply over 32 MiB, a GitHub repository record over 1 MiB
and a site store reply over 8 MiB fail their read. The rule is refuse,
not cut: a cut diff hides added lines and a cut JSON reply does not
parse. One exception: the Telegram reply is cut at 1 MiB, because the
HTTP status already decides delivery and a refused reply would post the
alert twice. Rejected: limits in config (a limit that config can remove
is not a bound), a temporary file for git output (moves the problem to
the disk), and streaming `git log` (changes five callers for no gain
over the limit). Not touched: the repository tracker's git calls (one
trusted upstream) and the indexers (they check a file's size first).

**2026-12-07, change `checked-board-boundary` (audit Q4):** the site
checks every value of a published board against a type before a page
gets it. Each field list in `web/src/data/fields.ts` is now a spec with
a type tag per field, and the typecheck ties the tag to the field's
TypeScript type, so the two cannot drift. One wrong value refuses the
whole board, and the refusal happens in the store read: while serving,
the last good page stays; in a build, the committed fixture stands in
and the log names the bad field. That makes the spec's fallback rule
true for a board the pages cannot render, not only for a store that is
down. Closed sets (fleet tier, mining verdict) are enforced. A page
that still throws shows `app/error.tsx` inside the site's top bar.
Rejected: dropping only the bad row (a board that looks complete and is
not), a schema library (about 50 lines do it), and `global-error.tsx` in this
change (it renders its own document without the site's stylesheet, so
it is a design task of its own). Left open: `noUncheckedIndexedAccess` (93 errors, mostly in the
home page's flight code) and a type check in the publisher.

**2026-12-07, change `split-large-modules` (audit A2):** no source file
is over 3,000 lines, and a test holds the limit. `livedata/atlas_live.py`
went from 5,005 lines to 2,695: its plumbing, post-processors, codec and
gate bookkeeping are now four modules. `telegram/atlas_telegram.py` went
from 3,921 to 2,208: its plumbing, rendering and message text are now
three. The code moved unchanged, checked line by line against the commit
before, and the old module imports every moved name back by name, so no
caller and no test changed. A split module never imports the file it
came from: both files run as scripts, and an import back would load a
second copy. A function stayed when a test sets a module global it reads
(`http_get`, `_rpc_call`, the Telegram `resolve` and with it the
adapters that open a store); for the adapters, the message builders
moved instead. Rejected: a package with relative imports (every importer
and unit path changes), a wildcard import back (it skips underscore
names), and editing the tests to patch the new modules (the task was a
move, and the tests are the proof that nothing changed). The fleet was
not split: its largest file is 2,627 lines.

**2026-12-07, change `log-absorbed-errors` (audit Q2):** four fail-soft
handlers in the fleet now print one redacted line to stderr with the
error type and message: the price snapshot read, the live-data store
path, the notifier tier registry, and the two subnet parameter watches
of the mining screen. Each path still returns its fallback. Before, a
read that had stopped working for good left no trace. Rejected:
narrowing the handlers (an unlisted error would fail the pass, a
behaviour change), a row in the store (none of the four paths holds a connection to the
fleet store), and an alert (a read that must page needs a
health check of its own). The fifth handler the audit named went with
`subnt/`.

**2026-12-07, change `one-block-time` (audit A5):** the chain's block
time is written once, in `common/atlas_chain.py`, as two named figures.
The target (12 s, 7,200 blocks a day) turns a count of blocks into days
and an amount per block into an amount per day; the chain's own
parameters count days that way. The measured mean (12.015 s) only
places a block on the clock away from a recorded block time. The audit
read the two as one quantity with a 0.125% disagreement; they answer
two questions, and one number for both would make one of them worse.
No stored or shown figure changes. A test fails when another Python
module writes a block time as a number, and when the site's `BLOCK_MS`
differs from the target. Rejected: one figure for everything, and a
generated file for the site (one constant does not justify a build
step). Left open: whether the mining screen's emission per day should
use the measured rate, which is a model decision.

**2026-12-07, change `unit-sandbox` (audit O4):** three job units
(`atlas-sitedata`, `atlas-poll-chain-head`, `atlas-alerts`) run with
`NoNewPrivileges=yes` and `PrivateTmp=yes`. A job can no longer gain
privileges through `sudo`, has a `/tmp` of its own, and, because a user
unit needs a user namespace for that, loses the `sudo` and `docker`
groups of `pi`. Both settings were run in a transient unit on the Pi
with the read-only job commands before the units changed. No memory
limit: the Pi boots with the memory controller off, so systemd would
accept `MemoryMax` and enforce nothing, and a limit written now would go
live untested after a later reboot. The operator step is in
`docs/open-items.md`; a test keeps memory limits out of the units until
then. Rejected for now: `ProtectSystem` with write paths (a wrong path
list fails a job; next step) and sandboxing every unit at once (the
fleet, the upgrade job and grounding start git, bubblewrap or a model
session, and each needs its own check).

**2026-12-07, change `widen-secret-scan` (audit S7):** the log check of
the Hermes baseline verifier knows seven more shapes. A secret name may
end in `_KEY` or `_ACCESS_KEY` (`SUPABASE_SECRET_KEY` was missed: `_`
is a word character, so the word boundary after `secret` never
matched). Five value prefixes are new: `sb_secret_`, `sk_live_` and
`rk_live_`, `glpat-`, `hf_`, `ya29.`. A 64-digit hex value is a seed
only when the line names it one (`Secret seed:`, `secretSeed`,
`--suri`); a block hash and a public key have the same shape and the
logs hold them. The old and new rules were compared over the repository
and, read-only, over the Hermes logs on the Pi: no new finding there,
so the verdict does not move. Rejected: a free tail after the secret
word (flags `token_endpoint=`), and every bare 64-digit hex value (flags
every block hash). Left open: the redaction rules in
`inventory/atlas_redact.py` do not know the five prefixes.

**2026-12-07, change `site-metadata` (audit M3-7):** the site names its
address and serves `robots.txt` and `sitemap.xml`. The address is
`https://www.subnt.dev`, because the bare domain answers with a
redirect to it. Home and each board carry a canonical link and a text
link card; a board's description is its question from the board list,
so no copy is new. Each page builds its whole card, because Next.js
replaces a layout's `openGraph` object when a page sets one. The
sitemap holds addresses only: the boards change with the data, so the
site has no true change date to give. Rejected: a card in the root
layout (every board would show the home page's address) and a card
image (a design decision; one field when the owner has an image).

## Subnet screener backend rollout (2026-12-07 UTC, change: subnet-screener)

The hourly screener pass and the screener board are live on the Pi
(commits `c6fe7b0`, `5ed6a0b`; deployed at `c5091b2`).

**Order.** `sitedata/supabase/002_screener_board.sql` was applied to the
hosted store before the deploy, not after the first passes as first
planned. `publish` sends every changed board in one request, so a
`screener` row refused by the old name check would have failed the
whole hourly upload. After the migration a public-key `POST`, `PATCH`
and `DELETE` on `boards` are each refused (HTTP 401, code 42501).

**First pass, run by hand** (`poll-screener`, 43 seconds):

| Item | Value |
|---|---|
| Time, chain block | 2026-12-07T22:58:17Z, 9673334 |
| Panel block | 9673336 (2 blocks ahead) |
| Rows | 135, one per registered non-root subnet (netuid 135 registered 67 blocks earlier) |
| Conflicting, chain-only | 0, 0 |
| Largest deviation: pool TAO, pool alpha | 0.68%, 0.68% (tolerance 5%) |
| Largest deviation: moving price | 0.024% (tolerance 1%) |
| Largest deviation: protocol alpha | 0.006% (tolerance 1%) |
| Largest deviation: alpha emission | 0 (tolerance 0.1%) |

The board composed from that pass passes the scrub (135 rows, 186 kB,
3 seconds to compose). Price changes over 7 and 30 days come from the
panel history until the screener's own history is that old; flow
figures read "history too short" until then.

**Rollout bar, first three passes:** 1 conflicting row of 405 (0.25%),
against a bar of 5%. The work goes on to the web page.

| Pass (UTC) | Run by | Chain block | Rows | Conflicting | Chain-only |
|---|---|---|---|---|---|
| 22:58:17 | hand | 9673334 | 135 | 0 | 0 |
| 23:16:49 | `atlas-alerts.timer` | 9673427 | 135 | 1 | 0 |
| 23:46:21 | hand | 9673574 | 135 | 0 | 0 |

The plan asked for two timer runs after the first pass. The owner chose
to run the third pass by hand instead of waiting for the 00:15 timer.
The timer run at 23:16 already proved the pass inside the unit's
sandbox (unit exit 0).

The conflicting row was netuid 58: pool TAO 1,954 on the chain against
2,073 at the provider (5.7%, tolerance 5%), a trade between the two
reads on a small pool. This is the case design D2 expected. The pass
recorded no health event. The 23:25 publish reported `screener:
uploaded` with the other four boards.

The tolerances stay at their first values. A week of pass summaries
sets the final ones (task 8.3).

## Subnet screener web rollout (2026-12-08 UTC, change: subnet-screener)

The `/screener` page is live on subnt.dev. This closes the first change
of the investor dashboard.

**Order.**

| Step | When (UTC) | What |
|---|---|---|
| Pi deploy | 2026-12-08T00:08:22Z | `tools/atlas_deploy.py apply` moved the Pi from `c5091b2` to `9478e23`: the change list gains the `renamed` entry and `previousName`. Operator's yes given in the session. |
| Web push | 2026-12-08T05:23Z | `64acc97` to `349689c` on `main`, after the operator's yes. The push started the Vercel deploy. |
| Live check | 2026-12-08, after the deploy | `npm run check:browser -- https://www.subnt.dev` passed. |
| Live check | 2026-12-09T19:26Z | The same command passed again. The page, read at 19:03Z, showed the pass of 18:21:17Z at block 9,686,349, the Pi's latest pass at that time. |

**First live board.** The page went live a few minutes after the push
with the pass of 04:16:51Z, block 9,674,927: 135 rows, one conflicting
(netuid 135, moving price). The site reads the store again every 15
minutes, so a pass reaches the page up to 15 minutes after its publish.

**Passes so far.** 47 passes from 2026-12-07T22:58Z to
2026-12-09T19:20Z: two by hand, the rest by the timer, none missed. Of
6,348 rows, 5 conflicted (0.08%) and none was chain-only.

**Tolerances.** They stay at their first values: pool TAO and pool
alpha 5%, moving price 1%, protocol alpha 1%, alpha emission 0.1%.
Follow-up, due on or after 2026-12-15: read a week of pass summaries
(the largest deviation of each pass, and the count of conflicting rows)
and set the final values. One conflict was a trade between the two
reads on a small pool (netuid 58, 5.7%). The other four were the moving
price of netuid 135 in its first 12 hours (1.2% to 3.4% apart).

**Seen, outside this change.** The hourly gate pass of
2026-12-07T23:16Z, the first after netuid 135 registered, reported
`share_error: "MinerBurned failed for netuid 135: absent from dense
map"` and `shares: "unavailable"`. The next pass read the shares
again. The health log holds the same single failure for netuids 131,
132 and 133. The first two screener passes stored no `MinerBurned`
value for netuid 135 and did not fail. On the board of
2026-12-09T19:20Z the gate ratio is absent (`input-missing`) on 3 of
136 rows (netuids 109, 134 and 136). A gate pass that keeps its shares
when one new subnet has no value yet is a change of its own.

**What the page does not prove yet.**

- The change list is live since a pass was 24 hours old (about
  2026-12-08T22:58Z); the board of 2026-12-09T19:20Z holds 17 entries.
  The browser checks for change entries, a conflicting row and every
  absent reason ran against the test board of
  `web/scripts/mock-store.mjs`, not against live data.
- No check ran on a real phone. The touch rules (no stuck hover, no
  double-tap wait, no label selection) are read from computed styles in
  an emulated phone.
- With a slow connection and a cold cache, the font swap can re-wrap one
  sentence above the table at a few widths (375px and 430px on the test
  board), which moves the table once by one line. The table, the strip
  and the header no longer change height at any tested width. Removing
  the swap entirely needs `display: "optional"` on the font, an owner
  decision about the first view on a slow connection.
- Flow figures read "history too short" for the first 7 and 30 days.

**Follow-up changes, in the planned order.** The holder scan (who
holds each subnet's alpha, on the Pi); the login-backed Supporter
section (wallet detail, dump impact, owner net flow); the event ledger;
and validation of the figures against outcomes. Each is its own
OpenSpec change. The public board keeps the rule of this one: no wallet
address, no holder identity, no composite score.

## Screener shortlists and hierarchy (2026-12-10, change: subnet-screener)

The owner's finding on the live `/screener` page: ink on black with no
hierarchy, and nothing that says which subnets deserve more research.
Two sets of renders with the board of 2026-12-09T19:20Z settled the
change (design D8):

| Render | Options | Chosen |
|---|---|---|
| `docs/greenfield/subnet-screener/renders/apply-visual-options.html` | A figures in the cells, B tone map, C treemap first, D the site's own devices | D |
| `docs/greenfield/subnet-screener/renders/apply-shortlist-options.html` | A shortlists, B reasons in the row sorted by count, C reader-set tests | A, with the "what stands out" list of B behind each entry |

**What the page gains.** Four shortlists on the inverted band, between
the network strip and the change list. Each is one stated test over
figures the board already carries. An entry opens what stands out about
its subnet: each figure among the 10 highest or lowest, each set flag,
and a link to the row. The table keeps its 15 columns and gains group
names, a heavy netuid, the set flags in words and a tone for the column
in order.

**What stays.** No chart. No score, no rating, no buy or sell label: a
list never combines figures, and "what stands out" holds good and bad
facts with no mark. Two draft titles changed for that rule: "Beating
the market" is "Ahead of the market", and "Earning emission" is "Over
the gate bar".

**Not chosen, with the reason.** A table sorted by the count of
standouts reads as a score, and its top rows on the real board were
mostly bad news (a 97 TAO pool down 61%). Reader-set tests are the
largest build and their default returns the largest subnets; they fit
the later Supporter section as a saved screen.

**Scope.** Web only. The lists are computed from the board's rows in
`web/src/lib/shortlists.ts`; the Pi and `sitedata` do not change, so no
Pi deploy.

**Rollout.** `ff5ee67` and `02ca0f8` reached `main` on 2026-12-09 at
about 21:26Z (2026-12-10 in the owner's time zone); CI passed and the
push started the Vercel deploy. `npm run check:browser --
https://www.subnt.dev` then passed. The live page showed the pass at
block 9,687,232 with 9, 5, 31 and 13 subnets in the four lists.

**Open.** The four tests and their bounds (10 points, 50%, 1%, 30%,
the 1,000 TAO pool floor) are a first draft for the owner to tune on
live data.

## Owner share warning on the screener (2026-12-10, change: subnet-screener)

The owner's rule, given after the first look at the live shortlists: a
subnet whose owner changed the owner cut to 33% is flagged as bad.

- **Rule.** `ownerSharePct >= 33` on the board (`OWNER_SHARE_WARN_PCT`
  in `web/src/lib/screener.ts`). 33% was the highest share on the board
  of 2026-12-09T19:20Z: 11 of 136 subnets, against 106 at the chain's
  default of 18%.
- **Where it shows.** Red words on the table row, on each shortlist
  entry of the subnet, first in "What stands out", in the row's panel,
  and on a change entry whose owner share rose to 33% or more.
- **What it changes.** This is the first fact the public page marks as
  bad. The rule "no score, no rating, no buy or sell label" stands; "no
  fact is marked good or bad" now has this one exception, by the
  owner's decision. A further warning needs the same decision.
- **No Pi change.** The Pi's flag "owner share above 18%" is
  unchanged, so the change needed no Pi deploy.
- **Revised the same day (owner).** A warned subnet is removed from
  every shortlist; the band states how many are left out. The warning
  also shows on every page as a red pulsing dot after the subnet's
  name, with one line under the page title that says what the dot
  means. The first version kept warned subnets in the lists with red
  words; the owner chose removal when asked.
- **Wording (owner, same day).** "No longer: miner burn above 50%" did
  not read well, and a bound is not a reading. A flag on a figure now
  states the figure, and two change entries that state one fact are
  one entry. Not pushed yet: the owner has more changes to make first.

## Screener: views, filters and marks (2026-12-10, change: subnet-screener)

The owner on the page after the D look went live: "a pretty boring
black and white table with no design thought". A review with the design
skills measured four causes, and the owner approved all six changes of
the render `docs/greenfield/subnet-screener/renders/apply-review-proposal.html`.

- **Causes found.** No control but the sort. No mark on any figure
  (the page was 0.0% coloured pixels). 15 columns of 11px figures with
  names cut. A 63px title that pushed every block under the first
  screen.
- **What changed.** A small title and a strip of six figures. Shortlist
  entries as filled rows, the fill as wide as the figure against the
  list's first, and each list can filter the table. One change entry
  per subnet, the warned first. Tools over the table: a search, five
  tests with counts, the view. Three views of six columns (Market,
  Trading, Risk) in place of 15 columns; owner share and miner burn are
  now columns. A mark under each figure, on a scale fixed per column.
- **Rules replaced.** "15 columns fit at 1,600px", the four column
  groups with a tone, and "percentiles are words, not bars"
  (`web/DESIGN.md`, "Screener").
- **Rules kept.** No score, no rating, no buy or sell label. A filter
  is one stated fact of a row; a mark is one figure drawn; nothing
  joins figures. One warning only. A re-sort, a view and a filter never
  animate.
- **No Pi change.** Everything reads the board's existing fields in
  the web layer (`web/src/lib/screener.ts`): no new field, no deploy on
  the Pi.
- **Not pushed.** Local commits only until the owner says so.

## Subnet logos, copied to the site's own origin (2026-12-10, change: subnet-logos)

The owner asked for subnet logos next to names, and chose the copy over
loading each logo from its owner's host.

- **Why a copy.** The logo address is owner-written text in the chain
  identity, on about 100 hosts. Loading from there needs `img-src
  https:` and sends every visitor to hosts the site does not control.
  The pages keep `img-src 'self'`, and the browser checks still prove
  that no request leaves for another origin.
- **Who fetches.** The Pi, once a day, in a job of its own
  (`atlas-sitelogos`), not in the hourly publish: an owner's dead host
  must not delay a board or raise the publish alert. A refused logo is
  a line in the journal, not a failure.
- **What the fetch refuses.** Anything but `https` to a public address
  (checked, then connected to as checked), more than three redirects,
  more than 20 seconds, more than 1 MiB or 4,096 pixels, an animated
  image, an SVG with script, and any type the bytes do not prove.
- **What is stored.** The image, its type, its hash, and the hash of the
  address. Never the address.
- **How it is served.** `/logos/<netuid>/<hash>` on the site, checked
  again, cached for a year, with a policy that loads and runs nothing.
  Raster logos are resized by `next/image`, which may resize a logo and
  nothing else.
- **Dry run, 2026-12-10.** 117 of 131 identities name a logo; 100 pass
  (later 103 with the 1 MiB limit). The rest show the first letter of
  the name.
- **The tile is mid grey** (`#8d8d92`) in both schemes: the only tone
  that shows both the black and the white logos with a clear ground.
- **Open.** No block list for an offensive logo. The site shows what the
  owner put on chain, as the explorers do.
- **Also.** The screener's gate bar note now reads "share of emission",
  as the network page does (owner, 2026-12-10).

## The owner warning says 33%, not "33% or more" (2026-12-10, change: subnet-screener)

The owner on the live page: "owner takes 33% or more" is impossible.
The chain bounds the owner slot of a subnet's emission weights at 33 in
100 (`MAX_OWNER_EMISSION`, `GROUNDING.md`), so no share is over it.

- The legend, the shortlist note and the column hint now say "33%, the
  most the chain allows".
- The test in code stays "at or above 33" (`OWNER_SHARE_WARN_PCT`), so it
  holds if the chain's bound moves.
- Earlier entries of this log keep their wording of the time.

## Subnet logos rollout (2026-12-10, change: subnet-logos)

The owner said yes to both steps after the site went live with letter
tiles only.

- **Order.** Migration `003_subnet_logos.sql` first, then the Pi deploy
  (at `e4ab61d`), then `atlas-sitelogos.timer` enabled and the job run
  once by hand.
- **Store.** `anon` and `authenticated` can select and cannot write;
  row-level security is on.
- **First run.** 131 identities, 117 with an address: 103 stored, 14
  refused (6 dead addresses, 1 forbidden, 5 not an image, 1 over 1 MiB,
  1 over 4,096 pixels). Exit 0, 3 seconds of CPU.
- **Site.** Logos showed on `/screener` within a minute and on every
  page on the next refresh. `npm run check:browser --
  https://www.subnt.dev` passes; logos in view load on scroll.
- **Lesson.** The site shipped before the store had a logo, so the
  owner first saw letter tiles and read them as a fault. Next time,
  ask for the rollout yes before the push, or say in the push report's
  first line what the page shows until the rollout.

