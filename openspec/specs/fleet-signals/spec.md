# fleet-signals Specification

## Purpose
Turn the subnet-repo fleet's recorded change ranges into operator
trading signals: a (netuid, epoch)-scoped term ledger (manifest
dependencies + model-id strings), novelty-gated narrative-cluster /
watchlist / econ-code detection queued for tiered Telegram delivery,
and an effectiveness ledger (alpha-price-in-TAO entry snapshots plus
horizon outcomes vs a fleet-median baseline) — read-only over clones,
per-range fail-closed, never executing subnet code.

## Requirements

### Requirement: Term extraction is diff-scoped, bounded, and never executes subnet code
The signals module SHALL derive terms exclusively from fleet `change_ranges`
rows past a durable extraction watermark, by diffing `prev_sha..new_sha`
restricted to the configured scan surface. It SHALL fetch only the blobs those
diffs require, SHALL never build, install, import, or execute fleet code, and
SHALL cap per-range work: a range exceeding the configured changed-file or
commit caps is processed manifests-only (model-id pass skipped) and the
truncation is recorded and surfaced as a digest line.

#### Scenario: Normal range extraction
- **WHEN** a reconcile records a change range whose `files_json` includes a manifest on the scan surface
- **THEN** extraction diffs only the matching paths, parses added lines into normalized terms, and advances the watermark past the range

#### Scenario: Giant range degrades instead of failing open
- **WHEN** a change range exceeds the configured file or commit caps
- **THEN** only manifest paths are extracted, the model-id pass is skipped, and the range is marked truncated with one digest line reflecting it

#### Scenario: Range with no scan-surface files is free
- **WHEN** a complete, fast-forward change range touches no path on the scan surface
- **THEN** no diff is run, no blobs are fetched, and the watermark still advances past the range

#### Scenario: Truncated or non-fast-forward record never takes the free path
- **WHEN** a change range's recorded file list is truncated or the range is non-fast-forward
- **THEN** extraction rebuilds the changed-path list itself with a capped `git diff --name-only` before deciding, and degrades visibly (never silently skips) if caps are exceeded

### Requirement: Scan surface v1 is manifests plus model-id strings, with noise exclusions
The v1 scan surface SHALL be: (a) dependency terms parsed from
`requirements*.txt`, `pyproject.toml`, `package.json`, `Cargo.toml`,
`setup.py`/`setup.cfg`, with lockfiles (`package-lock.json`, `yarn.lock`,
`poetry.lock`, `Cargo.lock`, `uv.lock`) excluded; and (b) model-identifier
strings matched by configured regex families over added lines in
`*.py|*.json|*.yaml|*.yml|*.toml|.env.example`, excluding `vendor/`,
`node_modules/`, and test paths. Dependency terms SHALL be normalized
(lowercased, extras and version specifiers stripped). The model-id extractor
SHALL be disableable via config without redeploy. Extracted input SHALL be
bounded as untrusted: term length and terms-per-range SHALL be capped (overflow
dropped with a digest note), and watchlist regex entries SHALL be validated at
load — an invalid pattern is skipped and surfaced in status, never a failure.

#### Scenario: Lockfile churn produces no terms
- **WHEN** a change range's only manifest-like change is a lockfile
- **THEN** no terms are extracted from it

#### Scenario: Model-id kill-switch
- **WHEN** `signals.model_ids` is off in config
- **THEN** extraction runs manifests-only and no model-id terms or events are produced

#### Scenario: Hostile manifest cannot flood the ledger
- **WHEN** a range adds more terms than the per-range cap or a term exceeding the length cap
- **THEN** the overflow is dropped, one digest note records the truncation, and the pass completes normally

### Requirement: The ledger records first adoption per (term, netuid, epoch)
The module SHALL persist, in additive tables in the fleet store, a global term
registry and one adoption row per `(term, netuid, epoch)` capturing adoption
time, commit SHA, and source file. Re-appearances of an already-adopted term in
the same `(netuid, epoch)` SHALL be ignored. Adoptions SHALL be keyed by epoch
so a re-pointed slot never inherits a predecessor project's adoptions. The
reconcile store's own schema SHALL remain untouched.

#### Scenario: Duplicate adoption ignored
- **WHEN** a term already recorded for `(netuid, epoch)` appears again in a later range
- **THEN** no new adoption row and no event are produced

#### Scenario: Epoch isolation on re-point
- **WHEN** a slot re-points and a new epoch opens for the netuid
- **THEN** terms adopted under the prior epoch do not count as adoptions of the new project, and their first appearance under the new epoch is recorded fresh

### Requirement: Epoch open seeds adoptions from current manifest state
Because change ranges are recorded only on updates, at each epoch open (first
successful clone of a slot, or a re-point) the module SHALL seed adoptions
from the clone's current manifest blobs (bounded fetch of only those files),
dated at epoch open. Seeded epoch-open adoptions SHALL be ordinary adoptions,
eligible for novelty, cluster, and watchlist evaluation.

#### Scenario: New subnet's existing terms enter the ledger at clone time
- **WHEN** a newly registered subnet's repo is cloned and its manifests already declare a qualifying term
- **THEN** an adoption is recorded for that `(term, netuid, epoch)` dated at epoch open, without waiting for the term to change in a future range

#### Scenario: Re-pointed slot is seeded as a new project
- **WHEN** a slot re-points and the new project's manifests are seeded under the new epoch
- **THEN** the new project's terms are recorded fresh and participate in detection independently of the prior epoch's adoptions

### Requirement: Novelty-gated cluster detection emits one instant event per term episode
A term SHALL qualify for clustering only while its distinct-adopter count is
below the configured novelty ceiling. When the k-th distinct netuid adopts a
qualifying term within the trailing T-day window (k, T from config), the module
SHALL emit exactly one instant-tier cluster event carrying the member netuids,
first mover, window span, and fleet-prevalence snapshot. Later adopters of the
same episode SHALL produce digest lines referencing the cluster, never repeat
instant events.

#### Scenario: Cluster fires at the k-th adopter
- **WHEN** the k-th distinct netuid adopts a qualifying term within T days of the episode's first adoption
- **THEN** one instant cluster event is emitted naming all k members and the first mover

#### Scenario: Post-cluster adopters go to digest
- **WHEN** a further netuid adopts the term after the cluster event
- **THEN** a digest line referencing the existing cluster is produced and no instant event is emitted

#### Scenario: Common terms never cluster
- **WHEN** a term's adopter count already exceeds the novelty ceiling
- **THEN** new adoptions of it produce no cluster evaluation and no instant event

### Requirement: Watchlist terms alert on first adoption
The module SHALL match normalized extracted terms against a config watchlist of
plain strings and regex patterns, emitting one instant-tier event per
`(term, netuid, epoch)` on first match, independent of novelty or clustering. A
starter watchlist SHALL ship in config for the operator to edit.

#### Scenario: Watchlist hit
- **WHEN** a subnet's change range first adopts a term matching a watchlist entry
- **THEN** one instant watchlist event is emitted for that `(term, netuid, epoch)`

### Requirement: Econ-code changes are detected by path and alerted per range with a per-netuid cooldown
The module SHALL match `files_json` paths of each new change range against
configured econ-code path patterns (reward/incentive/scoring/emission/weights
vocabulary), with the same vendor/test exclusions, to identify **candidates**.
Detection SHALL use recorded path metadata only (no blob fetch). A candidate
SHALL NOT be emitted directly; it SHALL be routed through the econ-alert
intelligence gate, which reads the diff and returns a significance verdict, and
the gate's outcome SHALL determine emission: a `high`/`med` verdict emits one
event per matching `(netuid, change-range)` listing matched files,
commit count, and the verdict; a `low` verdict queues a digest line; a `none`
verdict emits nothing but SHALL be recorded. The delivery of an emitted event
SHALL be governed by the notifier's tier registry: a `high` event is
delivered under `econ-code` and every other event under `econ-code-minor`,
each at its registered tier, so the significance verdict continues to drive
detection, cooldown, and the ledger while the registry alone decides whether
anything pages. Emission SHALL be deduplicated by
change-range id. Cooldown SHALL be significance-aware: after an emitted
econ-code event for a netuid, further **`med` or `low`** matching candidates
within the configured cooldown window (default 24 h) SHALL queue digest lines
referencing the open alert instead of emitting, while a **`high`** verdict SHALL
break through the cooldown and emit; the cooldown SHALL suppress emission only,
never recording. When the gate cannot judge a candidate it SHALL emit an
`unjudged` event rather than dropping it, subject to the same dedup and
cooldown-breakthrough rules as a `med` verdict.

#### Scenario: Reward-path commit alerts once when material
- **WHEN** a change range touches files matching econ-code patterns, the gate returns a `high` or `med` verdict, and no cooldown is active for the netuid
- **THEN** exactly one econ-code event is emitted for that range, listing the matched files and carrying the verdict, and it is delivered according to the registered tier for its significance

#### Scenario: Cosmetic reward-path commit does not alert
- **WHEN** a change range matches econ-code patterns but the gate returns a `none` verdict and no high-stakes path is touched
- **THEN** no event and no digest line are emitted, and the verdict is recorded for audit

#### Scenario: Busy subnet is dampened, not silenced
- **WHEN** further `med` or `low` econ-matching candidates arrive for the same netuid within the cooldown window
- **THEN** they are recorded and queued as digest lines referencing the open alert, and no event is emitted

#### Scenario: A material change breaks through cooldown
- **WHEN** a `high`-verdict econ candidate arrives for a netuid already within its cooldown window
- **THEN** it emits an econ-code event rather than being demoted to a digest line

#### Scenario: A high verdict does not page while the class is demoted
- **WHEN** a `high`-verdict econ-code event is emitted while the econ-code class is registered at the briefing tier
- **THEN** the event is recorded, entered into the effectiveness ledger, and carried in the briefing, and no page is sent

#### Scenario: Only a high verdict pages
- **WHEN** econ events with `high` and `med` verdicts are emitted while `econ-code` is `instant` and `econ-code-minor` is `shadow`
- **THEN** the `high` event pages, the `med` event is recorded and entered into the effectiveness ledger, and no page is sent for it

### Requirement: Backfill seeds silently; calibrate reports before any send
A standalone backfill command SHALL seed the term ledger from existing clone
history over manifest paths only (bounded per repo), set the extraction
watermark to the current newest change range, and emit no events. A calibrate
command SHALL replay the seeded ledger under candidate threshold grids and
report the historical clusters each would have fired, so the operator sets
thresholds from evidence. Model-id history SHALL NOT be backfilled in v1;
instead a one-shot `seed-modelids` pass SHALL record current model-id
prevalence from the existing fleet-search file index (read-only), as seeded
adoptions that count toward the novelty ceiling but never toward a cluster
window.

#### Scenario: Backfill emits nothing
- **WHEN** backfill runs over the existing fleet
- **THEN** adoptions and terms are seeded with historical dates, the watermark is set to the newest range, and zero events are queued

#### Scenario: Calibrate is read-only reporting
- **WHEN** calibrate runs with a grid of (k, T, novelty ceiling) candidates
- **THEN** it prints the clusters each candidate would have fired historically and changes no state

#### Scenario: Seeded model-id prevalence prevents cold-start clusters
- **WHEN** `seed-modelids` has recorded a model id as widely prevalent and subnets subsequently touch it in forward ranges
- **THEN** the term is over the novelty ceiling and produces no cluster event

### Requirement: Instant events capture alpha-price context at creation
Every event of a registered netuid-scoped alert class SHALL snapshot the
affected subnet's alpha price in
TAO at its anchor time (a cluster event snapshots each member netuid), sourced
from the keyless TaoSwap subnets operation invoked through the live-data
layer's validated machinery, never a raw HTTP call, never a keyed or
quota-budgeted endpoint. The anchor time SHALL be the event's creation time,
except for a gate crossing, whose anchor SHALL be the time it became eligible
for delivery. Classes whose events originate outside the fleet
store SHALL be entered through the same path, so measurement coverage does not
depend on where an event was produced. At most one price fetch SHALL occur per
extraction pass, and its full per-subnet price vector SHALL be stored
(config-capped retention) so fleet baselines need no extra calls. The entry
price SHALL come from the earliest stored vector at or after the anchor time
and within the late-grace window (7 hours, one fleet timer interval plus
its observed jitter). An entry with no such vector once
the window has passed SHALL be marked unavailable, never filled from a later
vector. A failed fetch SHALL never delay, block, or suppress the event or its
delivery.

#### Scenario: Cluster snapshot covers all members from one fetch
- **WHEN** a cluster event with k member subnets is created during an extraction pass
- **THEN** one price fetch records entry prices for all k members and the full fleet vector is stored

#### Scenario: Price outage never blocks alerting
- **WHEN** the price fetch fails during a pass that emitted events
- **THEN** the events are queued and delivered normally with snapshots marked pending, and a later pass fills them only from a vector stored within the late-grace window

#### Scenario: Entry with no vector in the grace window is unavailable
- **WHEN** no price vector was stored between an event's anchor time and the end of its late-grace window
- **THEN** the entry and every horizon of that event are marked unavailable and no price from a later vector is used

#### Scenario: Gate crossing is anchored at eligibility
- **WHEN** a gate crossing observed at time T becomes eligible for delivery at time E
- **THEN** its entry price is taken at or after E and each horizon falls due at E plus the horizon

#### Scenario: Externally produced event is entered on the same terms
- **WHEN** a netuid-scoped event produced outside the fleet store is registered at the instant or shadow tier
- **THEN** it receives an entry price snapshot and outcome rows exactly as a fleet signal event does

#### Scenario: Shadow-tier event is snapshotted
- **WHEN** an event of a shadow-tier class is created
- **THEN** its entry price is snapshotted even though nothing will be delivered for it

#### Scenario: Demoted class keeps being snapshotted
- **WHEN** an event of a briefing-tier class is created
- **THEN** its entry price is snapshotted on the same terms as any other class, so the demotion can be reversed on later evidence

### Requirement: Outcome horizons are measured against a fleet baseline
For each event of a registered netuid-scoped alert class, whatever its
delivery tier, and each configured horizon (default 1, 7, and 30
days), the module SHALL record the subnet's alpha-price return alongside the
fleet-median return over the identical window, filled by an inline outcomes
step in the hourly hook. The exit price SHALL come from the earliest stored
vector at or after the due time and within the late-grace window. A subnet
deregistered, price-less, re-registered inside the window, or with no vector in
the grace window SHALL be marked unavailable with its reason, never estimated.
The fleet baseline SHALL exclude every netuid re-registered inside the window.
An `effectiveness` command SHALL report, per alert class and horizon, the
filled count, the number of distinct event moments, the median paired excess
return (subnet return minus baseline over the same window), a 95% interval for
that median, the class and baseline medians, and pending/unavailable tallies,
as read-only measurement: the report SHALL derive no recommendations.

The report SHALL cover every registered measured class, including classes at
the `shadow` and `briefing` tiers, and SHALL state each class's current tier
alongside its figures, so a tier can never be argued for without the evidence
being visible next to it. Where a horizon has more pending than filled
outcomes, the report SHALL mark that horizon as not yet readable.

#### Scenario: Horizon fill compares like windows
- **WHEN** an event's 7-day horizon comes due and prices are available
- **THEN** the outcome row records the subnet's return and the fleet-median return over the same window

#### Scenario: Late exit is unavailable, not stretched
- **WHEN** no price vector was stored between a horizon's due time and the end of its late-grace window
- **THEN** that outcome is marked unavailable and no later vector is used as its exit

#### Scenario: Deregistered subnet is honest data
- **WHEN** an alerted subnet has deregistered before a horizon matures
- **THEN** that outcome row is marked unavailable and the effectiveness report counts it as such

#### Scenario: Re-registered netuid is not one subnet
- **WHEN** an alerted netuid is registered to a new subnet between the entry and the exit vector
- **THEN** that outcome is marked unavailable with reason re-registered, and the netuid is left out of the baseline for that window

#### Scenario: Interval resamples event moments
- **WHEN** a class's outcomes come from N distinct event moments with several netuids each
- **THEN** the interval is computed by resampling whole event moments with a fixed seed, so a repeated run gives the same interval

#### Scenario: Too few events for an interval
- **WHEN** a class horizon has fewer than 10 distinct event moments
- **THEN** the report gives its median excess return and no interval

#### Scenario: Effectiveness report is read-only
- **WHEN** the effectiveness command runs
- **THEN** it prints per-class, per-horizon figures with counts and changes no state

#### Scenario: Report names each class's tier
- **WHEN** the effectiveness command runs
- **THEN** every reported class carries its current delivery tier next to its figures

#### Scenario: Majority-pending horizon is marked unreadable
- **WHEN** a class's horizon holds more pending outcomes than filled ones
- **THEN** the report marks that horizon not yet readable rather than printing a median that invites a decision

### Requirement: Extraction is per-range fail-closed and inline on reconcile
Extraction SHALL run inline after each reconcile pass records its ranges, and
SHALL also be invokable standalone. A range whose diff or parse fails SHALL be
marked failed and skipped without blocking other ranges or the reconcile;
extraction failures SHALL never count as reconcile process errors. Emitted
events SHALL be queued append-only in the fleet store for the notifier, and a
status command SHALL report watermark position, ledger counts, queued events,
and failed/truncated ranges. Because the notifier scan runs in a different
scheduled unit than the fleet reconcile, queued events SHALL be delivered by
the next notifier scan (up to one scheduling cycle later); same-run delivery
is NOT required. The fleet store SHALL support this cross-process pattern
(WAL journal mode and a busy timeout), and only fleet-side processes SHALL
write to it.

#### Scenario: One bad range never blocks the pass
- **WHEN** a range's diff fails (e.g., missing objects on a re-pointed slot)
- **THEN** that range is marked failed, remaining ranges are processed, and the reconcile outcome is unaffected

#### Scenario: Events survive the unit boundary
- **WHEN** the fleet unit queues events and the notifier's next scheduled scan runs in its own unit
- **THEN** the scan delivers exactly the queued events past its watermark, at most one cycle after they were queued

#### Scenario: Concurrent reader never corrupts or blocks the writer
- **WHEN** a notifier scan reads the event queue while a reconcile pass is writing the fleet store
- **THEN** both complete without error, the reader sees only committed events, and the reader makes no write to the fleet store

### Requirement: Price vectors carry each subnet's registration block
Each stored price vector SHALL record, per netuid, the `NetworkRegisteredAt`
block read from chain in the same pass through a declared chain read. When that
read fails, the pass SHALL store no vector, as for a failed price fetch. Two
vectors SHALL count as one subnet's prices only when both carry the same
registration block for that netuid. A vector stored before this read existed
SHALL be judged from the netuid's current registration block and recorded
block-time anchors.

#### Scenario: Same registration at both ends
- **WHEN** the entry and exit vectors carry the same registration block for a netuid
- **THEN** the return between them counts as that subnet's return

#### Scenario: Registration read fails
- **WHEN** the price fetch succeeds but the registration read fails
- **THEN** no vector is stored for that pass and pending entries and outcomes wait for a later pass within their grace windows

#### Scenario: Older vector registered after its time
- **WHEN** a vector stored before this change predates the netuid's current registration
- **THEN** returns that start at that vector and end after the registration are unavailable for that netuid

#### Scenario: Older window wholly before a later registration
- **WHEN** both vectors of a window were stored before this change and before the netuid's current registration
- **THEN** the outcome is marked unverified, because an earlier re-registration cannot be ruled out, and the report counts it apart from filled outcomes

### Requirement: Past outcomes can be rescored under the current rules
The module SHALL provide a `rescore` command. It SHALL recompute every filled
or unavailable outcome from the stored vectors under the current entry, exit,
anchor and registration rules. It SHALL write the results to separate columns
and SHALL leave the original return, baseline and status values unchanged. The
command SHALL be idempotent. The effectiveness report SHALL read the rescored
values where they exist. Each measurement pass SHALL also move gate crossings
onto their eligibility anchor and score settled outcomes that carry no
current-rules score, once a stored vector carries registration blocks, with
the same rule and the same columns as `rescore`.

#### Scenario: Rescore keeps the original values
- **WHEN** `rescore` runs over outcomes filled before this change
- **THEN** each row's original return, baseline and status are unchanged and its rescored values sit in their own columns

#### Scenario: Rescore is idempotent
- **WHEN** `rescore` runs twice over the same store
- **THEN** the second run changes no value

#### Scenario: A pass scores old rows without waiting for rescore
- **WHEN** the first pass after this change stores a vector with registration blocks and settled outcomes have no current-rules score
- **THEN** that pass re-anchors old gate crossings first and then writes current-rules scores for those rows, leaving their original values unchanged

#### Scenario: Stretched historical window is unavailable
- **WHEN** a historical gate-crossing 7-day outcome spans about 5 days because its due time was taken from the crossing
- **THEN** rescore recomputes it from the eligibility anchor, or marks it unavailable when no vector lies in the grace window

### Requirement: A fail-soft read names the error it absorbs
When the price snapshot read, the resolution of the live-data store
path, or the read of the notifier's tier registry fails with an error,
the fleet SHALL write one line to stderr that names what was not read
and the type of the error. The line SHALL be redacted. The read SHALL
still return its fallback, and the pass SHALL go on.

#### Scenario: The price snapshot read raises
- **WHEN** the live-data layer raises during the price snapshot read
- **THEN** the fetcher returns no snapshot
- **AND** stderr holds one line with the error type and no secret value

#### Scenario: The notifier config does not parse
- **WHEN** the notifier's config file is not valid JSON
- **THEN** the tier registry is empty
- **AND** stderr holds one line with the error type

#### Scenario: The read works
- **WHEN** the notifier's config file is read
- **THEN** nothing is written to stderr
