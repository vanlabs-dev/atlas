# subnet-screener: brainstorm

Date: 2026-12-08. Session 1 of the greenfield lifecycle.

## Goal

Add one full-width page at `/screener` on subnt.dev that a subnet
investor or swing trader (holds for days to weeks) reviews daily. It
shows per-subnet metrics that follow how dTAO works on mainnet now: pool
depth, flows, emission sell supply, gate position, deregistration risk
and locks. The home page and the four boards stay as they are; the home
page links to the screener.

This is the first of several changes. It ships the public table and
starts the history that later metrics need.

## Success signals

- The owner opens `/screener` daily and finds changes worth reading.
- Every number states its block or read time and traces to one formula.
- A stale or conflicting input shows as unavailable, never as a number.
- History accumulates from the first run, one row per subnet per pass.
- The "new since yesterday" list shows real state changes, not noise.

## Constraints and non-goals

- Python standard library only on the Pi. The site is the existing
  Next.js project in `web/` and follows `web/DESIGN.md`.
- Data reaches the site only through `sitedata` (allowlist, scrub,
  Supabase `boards` table). No wallet address is published.
- Fail closed: a chain cross-check mismatch marks the row conflicting.
- Not in this change: the daily scan of all stake, dump impact, owner
  net flow, wallet clusters, coordination detection, the event ledger,
  the Supporter section, payments.
- Never in scope: portfolio views or anything tied to the owner's own
  wallets. Analysis of other wallets comes in later changes.
- No composite score. Metrics show raw values and percentile ranks
  until history allows a test against later returns.
- Two external analytics sites were read for ideas only. No data,
  layout or copy is taken from them.

## Options considered

Data source:

1. TaoSwap snapshot plus chain checks (chosen). One hourly call to
   `/v2/subnets/`, already schema-pinned, carries nearly every input.
   Pool reserves, moving price and protocol alpha are also read from
   the chain at the same block as a cross-check. Smallest build; one
   provider for the rest.
2. Chain only. No provider dependence, but about a dozen new storage
   decoders that must survive weekly runtime upgrades. Two to three
   times the work.

First slice:

1. Table v1 plus history (chosen).
2. Include the holder scan, so dump impact and owner flow ship at
   once. Larger, and the scan size on the Pi is untested.
3. Backend only, page later.

Page shape:

1. Network strip, change list, then one sortable table (chosen).
2. Table only.
3. Ranked shortlists above the table.

Location: a new route (chosen) or replacing the home page.

## Chosen direction

Approved by the owner on 2026-12-08.

- Route `/screener`. Layout: a network strip (root regime margin,
  breadth, TAO price, gate bar), a "new since yesterday" list, then one
  full-width sortable table with one row per subnet. A row opens a
  detail panel.
- Columns: price trend (7 and 30 days, drawdown, against the median),
  slippage for 10, 100 and 1,000 TAO both ways, non-protocol net TAO
  flow, structural sell supply against chain buys, gate margin,
  deregistration rank with liquidation value against spot, lock profile
  (locked share, perpetual or decaying, 30-day unlock), flags.
- Flags: owner share raised, emission diverted to another subnet's
  gamma, miner burn above 50%, emission or registration switched off,
  netuid re-registered, gate crossing, ownership contested.
- Backend: an hourly Pi job stores the per-subnet snapshot and runs
  the chain cross-check. `sitedata` composes a fifth board, `screener`.
- Later changes, in order: holder scan with dump impact and owner net
  flow; the Supporter section; the event ledger; validation of metrics
  against later returns.
- Supporter (later): a login-backed section. Access is granted by hand
  at first, with no payment code. It holds wallet-level detail and some
  metrics (dump impact, owner net flow). The snapshot layout in this
  change must be able to hold gated rows.

Verified mechanisms, formulas, the TaoSwap field mapping and dropped
metrics are in the research folder kept outside the repo:
`~/src/local/atlas-investor-dashboard/` (start with its `README.md`).
Session 2 must read it.

## Skills for the UI work

The owner asked that the `emil` plugin (github.com/emilkowalski/skills,
MIT, read at commit f2a50de on 2026-12-08) is used where it fits. It
covers motion, polish and stress tests. `web/DESIGN.md` stays the
authority on look; where a skill disagrees with it, `DESIGN.md` wins.
Skills marked (owner) cannot be started by the agent: ask the owner to
type them.

| Session | Skill | Use |
|---|---|---|
| 2, design | `/emil:prototype` (owner) | Only if the table or detail panel layout cannot be settled in words |
| 2, design | `/emil:pick-ui-library` (owner) | Before adding a dependency: sparklines, number display, the detail panel |
| 4, build | `emil:emil-design-eng` | Hover, press and focus states, panel open and close |
| 4, build | `emil:animate`, `emil:choreograph` | The change list entrance and the row detail panel only. A sorted data table is a high-frequency surface: do not animate re-sorts or value updates |
| 4, before verify | `emil:break-ui` | Worst-case rows: long names, non-Latin symbols, missing and conflicting values, extreme percentages, zero flags, 160 rows |
| 4, before verify | `emil:fix-layout-shift` | The board loads from Supabase after first paint. Needs `playwright-core`, Chrome and `ffmpeg` |
| 4, before verify | `emil:mobile-native` | If the page must read well on a phone |
| 4, before verify | `/emil:review-animations` (owner) | Strict review of any motion in the diff |
| 4, end | `/emil:learn-taste` (owner) | Before the session is cleared: turns the owner's design corrections into rules in `web/DESIGN.md` |

Session 4 is two sessions since the review (`07-review.md`, C4): 4a is
the backend and the Pi rollout, 4b is the web page. Every Session 4
skill above belongs to 4b.

Not relevant here: `animate-expo`, `write-swift`, `ask-sonner`,
`gestures`, `apple-design`, `animation-vocabulary`. If the plugin is
not installed, say so and continue with the project's own design
skills.

## Open questions

All answered in Session 2 (2026-12-08). The change is
`openspec/changes/subnet-screener/`.

- Every v1 column is public, the lock profile included (owner).
- Transfers off, Null consensus and owner changed join the v1 flags:
  their chain reads are already declared (owner). The owner coldkey swap
  announcement waits for the event ledger.
- The root regime sum runs over the chain's emit-to set, the one the
  gate pass already builds: 132 subnets, sum 1.1145 at block 9,672,765
  (`run_coinbase.rs:58,581-590`).
- Retention: hourly rows for 90 days, the first pass of each UTC day
  forever (owner).
- The link to the page is in the header, the phone bottom bar and the
  home page (owner).
- The `sitedata` address rule is still to be reworded before the
  Supporter change. Not in this change.
