# livedata — TaoSwap/TaoStats/CoinGecko live data (Phase 4)

Fail-closed current Bittensor data for Hermes (PRD §12.7
ATLAS-API-001…008, §12.8 ATLAS-LIVE-001…009; decisions Q24–30 and the
Phase 4 discovery gates, all 2026-07-12). Providers: **TaoSwap first**
(keyless), **TaoStats** where it adds data (keyed, quota-budgeted),
**CoinGecko** as the TAO/USD spot reference. Production price checking
spends **no TaoStats quota** (Q30).

Interpreting emission, burn, and miner-economics fields from these
providers: [`docs/emission-metrics.md`](../docs/emission-metrics.md) —
verified constants, derivation formulas, and the fields that are empty or
misleading (`active_miners`, `block_at_registration`, `daily_rewards_alpha`).

## Module map

```
discover_taoswap.py    contract discovery, keyless (budget 30 calls)
discover_taostats.py   contract discovery, keyed (hard budget 40 calls,
                       paced through the ledger; run on the Pi)
discovery_common.py    shared probe/report machinery (ATLAS-API-003/004/005)
atlas_live.py          HTTP and RPC calls, the fail-closed operation
                       pipeline, the chain readers and the watch passes;
                       also the `poll-chain-head` CLI (scheduled live-spec
                       poll, keyless RPC first), `read-knobs` (read-only
                       live knob read at one block), live `spec_version`
                       upgrade recording, and
                       the `poll-gate` / `status` CLIs (emission-gate
                       state + crossing events, change: gate-crossing-signal).
                       and the `poll-screener` CLI (hourly screener
                       snapshot, change: subnet-screener).
                       It imports every name of the five modules below
                       back: use `atlas_live.<name>` (change:
                       split-large-modules)
atlas_live_base.py     errors, secrets, config, the store and its schema,
                       audit and health records, the quota ledger
atlas_live_postprocess.py  pinned-schema validation and the per-operation
                       post-processors
atlas_live_codec.py    `CHAIN_READS` (every storage item read),
                       `EXPECTED_DEFAULTS`, storage-key derivation and the
                       SCALE decoders
atlas_live_gate.py     demand shares, the sides ledger and the panel
                       snapshot, from values already read
atlas_live_screener.py the `screener_snapshot` table, the rows of one
                       screener pass, the chain and provider cross-check
                       and the retention prune, from values already read
atlas_live_server.py   `atlas-live` stdio MCP server (twelve tools)
atlas_probe.py         chain-read probe: `check` (upgrade preflight and
                       gate) and `watch` (hourly, pages probe-drift)
                       against live runtime metadata: names, key hashers,
                       value types, and the runtime defaults in
                       `EXPECTED_DEFAULTS` (change: upgrade-sandbox-scope)
scale_meta.py          stdlib SCALE decoder for runtime metadata V14/V15
systemd/               atlas-poll-chain-head and atlas-probe user units
schemas/               pinned per-endpoint schemas (drift = missing or
                       mistyped required field; extras tolerated)
config.json            operator-approved contract: endpoints, freshness
                       envelopes, budgets, tolerance (gates 2.3/4.3/5.3);
                       `gate_signal` block (kill-switch, pinned storage
                       keys, hysteresis policy); `screener` block
                       (kill-switch, tolerances, lag limit, retention)
tests/                 fixture-provider suite (off-device)
```

## The pipeline (every live call)

quota/pacing acquire → HTTP GET (bounded retries: 1 retry on
connect/5xx, **never** on 429; per-provider timeout — TaoStats 45s,
observed spiky) → JSON parse → pinned-schema validation → typed
post-processing → ATLAS-LIVE-003 envelope (provider, operation, request
time, upstream timestamp, block reference, units, validation +
freshness status) → audit record (Q29 field set) + labelled cache.

Failures return structured `live-unavailable`. A cached value is
returned ONLY on explicit `include_last_known: true`, labelled
`historical-snapshot` with its age (ATLAS-LIVE-004). Schema drift fails
closed and writes an `integration_health` event (ATLAS-API-007).

## Quota (ATLAS-LIVE-006/007)

TaoStats free tier: 5/min, 10,000/**month**. Atlas self-caps at
**2/min** with 15s spacing (headroom by design — never fills the
provider limit) and refuses non-interactive use above **80%** of the
month. The ledger (`var/livedata/livedata.db`) persists across
restarts and distinguishes local estimates from provider-reported
headers. TaoSwap/CoinGecko have no documented limits — recorded as
UNKNOWN, politeness budgets applied (never assumed unlimited).

## Tools (`atlas-live`)

`live_price` (CoinGecko spot + TaoSwap daily close, cross-checked at 5%
pairwise tolerance; conflicts surfaced, never averaged, never
TaoStats), `live_subnets` (TaoSwap rich aggregates: emission share,
**emission_miner_burn 0–100%**, root_proportion, moving price, excess
TAO emission, flows, active_miners, identity/github, dereg, conviction;
optional TaoStats protocol params), `live_burn_leaderboard` (one-shot
TaoSwap burn ranking with filters), `live_metagraph` (**default TaoSwap
keyless** full neurons with incentive/emission; optional
`source=taostats`), `live_network_stats` (TaoSwap), `live_chain_head`
(default TaoStats for `spec_version`; optional `source=taoswap` block
head only), `live_portfolio` (TaoSwap coldkey balance + PnL/APY; ss58
or aliases SECURE/5FART/CRUSTY from `config.wallet_aliases`),
`live_status` (health events, quota, last successes and the last chain
read; no provider calls).

Four tools replace the disabled metagraphed MCP (change:
livedata-metagraphed-gaps, 2026-11-02):

- `live_validators`: TaoSwap. Every validator by total stake, one
  subnet's validators (`netuid`), or one validator's subnets and top
  delegators (`hotkey`).
- `live_chain_params`: the latest hourly reading of every network-wide watched chain parameter (gate bar, registration rules, conviction rates, childkey rules, commit-reveal version, basket switches) from the local store, with block, read time and provenance. No provider call.
- `live_hyperparams`: chain first. Each hyperparameter is read from Finney
  storage at one finalized block. TaoSwap fills unset items and
  cross-checks set ones; a mismatch is `conflicting` with both values.
  The items are declared in `CHAIN_READS`, so the hourly probe checks
  them.
- `live_account`: TaoSwap ledger and transfers of one coldkey or alias.
- `live_events`: TaoSwap chain events, newest or for one block.

Each caps its lists and states the cap and the total. A hotkey or
coldkey must pass a full SS58 check (prefix 42, checksum) before any
call.

A validated `chain_head` response also persists the last-seen live
`spec_version` and writes a durable `spec_upgrades` event on any change
(from validated data only, idempotent across restarts). The
`poll-chain-head` CLI runs one live spec read on its own hourly timer
(`atlas-poll-chain-head`): keyless `state_getRuntimeVersion` at the
finalized head, with this TaoStats read as fallback only when every RPC
endpoint fails. Each upgrade event records its source. A live runtime
upgrade is detected promptly rather than only when Hermes happens to query,
and a failing repo update no longer silences it.
The Telegram `chain-runtime-upgrade` alert class reads that event store
read-only; no extra TaoStats quota is spent by the notifier.

**Emission-gate poll** (change: gate-crossing-signal, live 2026-07-28;
extended by network-drift-443, live 2026-08-06). `poll-gate` reads the
gate state — the bar theta (`EmissionGateBar`) plus the sudo-settable
rank N (`EmissionBarRank`), q (`EmissionBarQuantile`) and h
(`EmissionGateExponent`) — from finney via keyless allowlisted JSON-RPC
`state_getStorage` on pinned pre-verified keys, all at one finalized
block (endpoint: `entrypoint-finney.opentensor.ai`). Each item decodes
with its own declared codec: theta/q/h are `U64F64`, N is a SCALE `u16`.
Null storage is a defined state: null N/q/h persists the documented
per-runtime default marked `assumed-default`, null/zero theta persists
gate-inactive.

Since spec 441 (2026-08-03) N selects how the bar is found: N > 0 pins
theta to the Nth-largest positive demand share and makes q **inert**;
N = 0 is the old q-mass fallback. Every observation therefore records its
derived `bar_mode` (`rank` | `q-mass`), so a crossing stays interpretable
with the mode of its own pass rather than whatever the bar is doing
later. Live Finney (spec 469, 2026-09-23, finalized block 9125891): N unset, default 32, rank mode
active; q sits explicit at 0.75, unused.

Because a rank-pinned bar is itself a demand share, it moves on its own,
so each crossing also records the previous observation's theta and the
notifier attributes a crossing to the bar when the bar's movement alone
accounts for it. A change to any bar parameter re-prices the bar for
every subnet at once, which would otherwise emit exactly |M - N|
simultaneous crossings (this happened at the spec-441 bar reset on
2026-08-03: four subnets paged as rising when the bar had fallen onto
them). Such a pass now **re-seeds every side silently** and the
chain-parameter alert carries the story instead.

Rank mode also supplies a free correctness check: exactly N positive
shares sit at or above the bar, so each rank-mode pass persists
`above_count` beside the effective N and records an
`invariant-divergence` health event when they disagree beyond
`above_count_tolerance`. The count comes from the computed shares, not
from tracked sides, so hysteresis cannot masquerade as disagreement. It
never suppresses events or discards a pass. Demand shares are read
from chain storage at the gate's own block (change:
live-data-correctness): `SubnetMovingPrice x (1 - MinerBurned)`,
normalized over the chain's emit-to universe (non-root, a recorded
`FirstEmissionBlockNumber`, `SubtokenEnabled`, registration allowed).
Emission-disabled subnets stay in it; the chain zeroes them only after
gating. A failed share read records `share-read-failed` and the pass
records no events; a TaoSwap outage no longer stops the gate. In rank
mode a pass within `pin_check_max_age_blocks` of the latest 360-block
theta pin also rebuilds the shares at pin - 1, where exactly N must sit
at or above the pinned theta (`pin_block`, `pin_above_count` on
`gate_state`; `pin-check-divergence` otherwise; pruned state is a skip). Per-netuid sides flip only
after the share exits a ±`hysteresis_pct` band around theta on
`confirm_polls` consecutive polls; first sight seeds silently, absence
for `absence_clear_polls` clears a side (netuid-reuse guard), and a
gate-inactive→active transition re-seeds everything silently. Confirmed
crossings land in `gate_events`; the Telegram `gate-crossing` class reads
them read-only by row id. Kill-switch: `gate_signal.enabled` in
[config.json](config.json).

**Chain-parameter watch** (change: network-drift-443, live 2026-08-06).
Discrete root-settable knobs whose flip changes network economics with no
AdminUtils extrinsic trail. The three bar parameters are handed over
already decoded by the gate poll — one storage read per item, one durable
history, while `BasketTradingEnabled` (the `swap_basket` switch) and
`BasketConcentrationCap` (the largest share of a fund's NAV one holding
may reach through a `swap_basket` buy, plain `u16`, default 4096 = 1/16)
are read on their own pinned keys at the same finalized block. Spec 469
retired `RootWeightSettingEnabled` and `RootWeightsCap`; the watch dropped
them without a transition and their stored history stays (change:
root-weight-drift). `SubnetEmissionEnabled` is a netuid-keyed map on the same watch:
live off set is 29, 35, 36. Each
pass persists one observation per item with `explicit` or
`assumed-default` provenance; a differing value records a durable
transition, except between two assumed defaults (only Atlas's documented
default moved). An absent `SubnetEmissionEnabled` entry is on: the
runtime default is true (Atlas assumed false until 2026-11-03). No hysteresis (these do not flap), a first observation seeds
without emitting one, and a provenance-only change at an unchanged value
is recorded but never paged. Independent items fail in isolation — one
unreadable knob does not blind the rest. The watch is deliberately **not**
gated by `gate_signal.enabled`: rolling back the gate signal must not
silently stop watching the basket knobs. Transitions feed the Telegram
`chain-parameter-change` class. Kill-switch: `chain_params.enabled` in
[config.json](config.json).

```bash
python3 livedata/atlas_live.py poll-chain-head   # one validated chain-head read; records live spec + upgrade event
python3 livedata/atlas_live.py poll-gate         # one emission-gate pass: theta/N/q/h + shares -> crossing events + chain-param watch
python3 livedata/atlas_live.py poll-screener     # one screener pass: chain maps + TaoSwap panel -> one screener_snapshot row per subnet
python3 livedata/atlas_live.py status            # gate state (incl. bar mode) / sides / crossings / watched params + last live spec
```

Hermes registration (done 2026-07-12, alongside atlas-kb/atlas-repo):

```yaml
atlas-live:
  command: python3
  args: ["/home/pi/atlas/livedata/atlas_live_server.py"]
```

## Screener snapshot (change: subnet-screener)

`poll-screener` stores the raw inputs of the subnet screener, one
`screener_snapshot` row per registered non-root subnet per pass. The
site publisher computes every metric from these rows
([`docs/screener-metrics.md`](../docs/screener-metrics.md)), so a formula
fix needs no rewrite of history. `atlas-alerts.service` runs the pass
hourly at :15, after `poll-gate` and before the alert scan, under
`timeout 300`.

One pass:

1. Reads the 20 maps of `SCREENER_MAP_ITEMS` at one finalized block
   (`read_subnet_maps`), then `TaoInRefundDeploymentBlock` at the same
   block. A failed chain read stores nothing and records
   `chain-read-failed`.
2. Calls `subnets_taoswap` once.
3. Stores the rows. The chain decides whether a pass is stored; the
   panel does not:

| Panel | Rows | Health event |
|---|---|---|
| Current and complete | Full rows, cross-checked | none |
| Call failed | Every row `chain-only` | `live-unavailable` |
| Block trails the chain block by more than `panel_max_lag_blocks`, or no block | Every row `chain-only` | `panel-lagging` |
| Does not list a registered subnet | That subnet `chain-only`, the rest full | `panel-short` |

A `chain-only` row holds the chain columns, no provider column and no
panel block. It is not cross-checked.

Cross-check, per full row. The stored value is always the chain value.
The deviation is the difference over the larger of the two values. Above
the tolerance, the row is stored with status `conflicting`, and
`conflict` names the item and both values.

| Item | Chain column | Panel field | Tolerance |
|---|---|---|---|
| `pool_tao` | `tao_reserve_rao` (rao) | `root_in_pool` (TAO) | 5% |
| `pool_alpha` | `alpha_reserve_rao` (rao) | `alpha_in_pool` (alpha) | 5% |
| `moving_price` | `moving_price` | `moving_price` | 1% |
| `protocol_alpha` | `protocol_alpha_rao` (rao) | `alpha_chain_owned` (rao) | 1% |
| `alpha_emission` | `alpha_out_emission_rao` (rao a block) | `alpha_out_emission` (alpha a block) | 0.1% |

The tolerances are first values, about three times the largest deviation
measured on 2026-12-08. The pass summary states the largest deviation per
item (`max_deviation`) and each conflict (`conflicts`).

Columns. Amounts keep the unit of their source: `_rao` columns are rao
(1e9 a unit), `locked_alpha` and the emission figures of the provider are
whole units a block.

| Group | Columns |
|---|---|
| Pass | `observed_at`, `block_number`, `panel_block`, `netuid`, `name`, `status` (`ok`, `conflicting`, `chain-only`), `conflict` |
| Chain | `tao_reserve_rao`, `alpha_reserve_rao`, `alpha_out_rao`, `protocol_alpha_rao`, `alpha_burned_rao`, `moving_price`, `quote_weight`, `alpha_out_emission_rao`, `miner_burned`, `emission_enabled`, `registration_allowed`, `subtoken_enabled`, `mechanism`, `transfers_enabled`, `consensus`, `registered_at_block`, `owner`, `first_emission_set`, `refund_block` |
| Provider | `tao_in_emission`, `excess_tao_emission`, `weight_owner`, `weight_validator`, `weight_miner`, `gamma_share_total`, `root_proportion`, `locked_alpha`, `locked_perpetual_alpha`, `lock_block`, `king_is_owner`, `prune_rank`, `is_immune` |

Absent inputs are NULL, never zero. A chain value that fails to decode,
a missing key of a map that holds a key for every subnet
(`SUBNET_MAP_COVERAGE`), and a provider field that is missing or has the
wrong type are all NULL. An unset key of a sparse map is the runtime
default declared in `EXPECTED_DEFAULTS`, which the hourly probe checks
against live metadata. A provider field that no row holds records
`provider-field-missing` with the field name. `name` is the chain
identity name, or the panel name when the chain has none. `owner` is the
owner coldkey as hex: it detects a change of owner and is never
published.

`screener` block in [config.json](config.json): `enabled` (the
kill-switch: off stops the pass and keeps the rows), `tolerances`,
`panel_max_lag_blocks` (30, against 300 for the gate's panel snapshot),
`max_gap_blocks` (read by the publisher) and `retention_days`. Every
pass is kept for `retention_days` (90). Past that, each pass deletes
the old rows except the first pass of each UTC day, which stays forever
(`retention.json`, own rule).

## Panel snapshot, vitals, and gate smoothing (change: pulse-briefing)

Each gate pass that validates the TaoSwap panel persists one
`panel_snapshot` row per non-root subnet (the chain demand share plus the
panel fields the briefing reads; absent fields stay NULL, never zero),
with the chain block and the panel's own `panel_block`, pruned to
`gate_signal.panel_snapshot_retention_days`. Rows are written only when
the panel trails the chain by at most `panel_max_lag_blocks` and holds a
row for every registered non-root subnet; otherwise the pass records
`panel-lagging` or `panel-short` (change: live-data-correctness). The
panel is never cut to a fixed length.

The poll also persists one `network_vitals` row per provider data date
from two keyless calls (`network_stats_taoswap`, `price_daily_taoswap`).
Each pass fetches until UTC yesterday's date is stored, so a provider
lagging one to two days does not skip a date; a stored row is never
replaced. A failed or invalid fetch records a health event; a response
that is not fresh writes nothing and records one `vitals-aged` event per
expected date. Scheduled calls wait out the provider spacing rather than
being refused.

Side tracking treats a zero moving price as a panel gap, not a demand
reading: no crossing to or from zero, and the pass counts toward the
absence threshold. A subnet recording more than
`gate_signal.hover_crossings` crossings inside
`gate_signal.hover_window_days` is flagged hovering; its crossings still
record, carry a `hovering` annotation, and the flag clears only after a
full quiet window.

## Crossing durability (change: rotation-signal-gate)

This change also shipped a root weight vector read, a stake-weighted
destination map, and `rotation_events` recording. Change
`root-weight-drift` (2026-09-24) removed them: spec 469 retired
`set_root_weights` and cleared `Weights[ROOT]`, so the map would always be
empty. The `root_vectors`, `root_destination_map` and `rotation_events`
tables are no longer created or written. Existing rows stay as history.

**Crossing durability.** A gate-crossing event now carries a persisted
`eligibility`. A confirmed crossing starts `pending` and becomes `eligible`
only after `gate_signal.durability_window_hours` (default 48) passes with
no opposing crossing for that netuid; an opposing crossing inside the
window marks **both** `reversed` and permanently undeliverable, and both
rows are retained. Eligibility is stored, never recomputed on read, so a
restart cannot resurrect a settled reversal. Crossings recorded before this
change are backfilled `eligible` so the upgrade does not swallow a backlog.
Set the window to 0 to page on confirmation as before.

## Secrets

`TAOSTATS_API_KEY` from the repo-root `.env` (0600; template
`env.example`; os.environ fallback for tests). Every error/report/audit
path passes through redaction — including redaction of the key value
itself; reports are redacted tree-wise (never on serialized JSON).

## Re-discovery after drift

When a pinned schema drifts (health event + `live_status`): re-run the
provider's discovery script, review the new report, update the pinned
schema with a version bump, and record the change in
`docs/decisions.md`. TaoStats re-discovery stays inside the 40-call
budget.

## Tests

```
cd livedata/tests && python3 -m unittest discover -s .
```

A stdlib fixture provider replays schema-conformant responses and
exercises: envelopes, freshness (fresh/aged-upstream), drift, the
currency-echo guard (TaoSwap ignores bad params), 429 never-retry, 5xx
single-retry, quota exhaustion before HTTP, restart persistence,
snapshot opt-in labelling, disagreement marking, secret-leak
regression, and the server surface scan.
