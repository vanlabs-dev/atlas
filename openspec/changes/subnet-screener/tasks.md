# Tasks

Two apply sessions (review finding C4). Session 4a: groups 1 to 4.
Session 4b: groups 5 to 8, in a fresh context.

## 1. Chain reads

- [x] 1.1 Declare `AlphaAssets.AlphaBurned`, `SubnetMechanism` and `TaoInRefundDeploymentBlock` in `CHAIN_READS` (`livedata/atlas_live_codec.py`), with hashers and value types read from live metadata; `python3 livedata/atlas_probe.py check` passes against Finney
- [x] 1.2 Add an `EXPECTED_DEFAULTS` entry for each sparse item whose unset value the pass substitutes (`SubnetProtocolAlpha`, `AlphaBurned`, `SubnetMechanism`, `TransferToggle`, `SubnetEpochConsensus`, `TaoInRefundDeploymentBlock`); `livedata/tests/test_chain_reads.py` passes and the probe check still passes
- [x] 1.3 Add `SCREENER_MAP_ITEMS` and the coverage entries for the new dense maps; a fixture test in `livedata/tests/test_subnet_maps.py` reads all items at one block and fails on a missing dense key

## 2. Snapshot pass

- [x] 2.1 Create `livedata/atlas_live_screener.py` (no import of `atlas_live`): the `screener_snapshot` schema of design D3 with its index, row building (full and `chain-only`), the cross-check of D2 and the own-rule prune; `atlas_live` imports every name back and `livedata/tests/test_split_modules.py` passes
- [x] 2.2 Add the `screener` block to `livedata/config.json` (`enabled`, tolerances, `panel_max_lag_blocks` 30, `max_gap_blocks` 14400, `retention_days`) and the table to `livedata/retention.json`; `tools/tests/test_retention.py` passes
- [x] 2.3 Add `run_screener_pass` and the `poll-screener` command to `atlas_live.py`: panel call, one batched chain read, `check_panel` with the `screener` block, full or `chain-only` rows by the table of design D2, health events, pass summary with the largest deviation per item; `atlas_live.py` stays under 3,000 lines (`tools/tests/test_module_size.py`)
- [x] 2.4 Write `livedata/tests/test_screener.py` with the fixture provider: a normal pass, the switch off, chain failed (nothing stored), panel failed and panel lagging (every row `chain-only`), panel short (only the unlisted subnet `chain-only`), no cross-check on a `chain-only` row, a conflicting row per cross-checked item, a decode failure stored as absent, a provider field absent from every row (health event), units (rao against whole units), and the prune rule (hourly row deleted, first row of the day kept); every scenario of the first six requirements of `specs/subnet-screener/spec.md` has a test
- [x] 2.5 Add the line `ExecStart=-/usr/bin/timeout 300 /usr/bin/python3 /home/pi/atlas/livedata/atlas_live.py poll-screener` to `telegram/systemd/atlas-alerts.service`, after `poll-gate` and before the scan; `tools/tests/test_unit_sandbox.py` passes
- [x] 2.6 Document the pass, the table, the config block and the command in `livedata/README.md`; run `python3 tools/readme_sync.py` and `python3 tools/readme_sync.py --check` exits 0

## 3. Metrics and board

- [x] 3.1 Write `docs/screener-metrics.md`: one entry per figure and flag with its formula, inputs, units, source (chain or provider) and the subtensor source lines; state the validator-take gap in sell supply, why `king_is_owner` replaces `is_contested`, that flow and chain buys are estimates, and that flow includes gamma-diverted trades and miner registration buys; re-check each cited subtensor line at the live spec version and state that version in the doc
- [x] 3.2 Create `sitedata/screener.py` with the pure functions of design D4 and D5: reference pass selection, price, slippage (with `pool-too-small`), net flow (mean of two samples, start-of-window divisor, 48-hour gap limit), sell supply, chain buys (24-hour mean), gate ratio, liquidation ratio, lock profile, network strip, flags, change list with its three guards, absent reasons; type-annotate every public function
- [x] 3.3 Write `sitedata/tests/test_screener.py`: each formula against a hand-checked figure (the spec scenarios: price 0.05802, buy slippage 1.05%, unlock 206, liquid share 95%, margin 0.1145, liquidation ratio 0.4, flow -10%, chain buys 203), each of the seven absent reasons, a `chain-only` row, the re-registration guard, a bridged 20-hour gap, a 60-hour gap, the panel-history fallback, the flag thresholds, the three change list states (entries, empty, unavailable) and the three change list guards (flag absent in one pass, registered, owner share step under 0.005)
- [x] 3.4 Read the rows in `sitedata/compose.py` (screener passes, panel price history, latest gate state and shares, gate events, `UnlockRate`, `SubnetLimit`, latest TAO price) and add the `screener` board to `atlas_sitedata.py` (`BOARDS`, the three allowlist kinds, no board when no pass exists); `sitedata/tests/test_compose.py` and `test_publish.py` pass, with a test that four boards still publish when no screener pass exists
- [x] 3.5 Add the three kinds to `sitedata/allowlist.json` with source names clear of `banned_source`; extend `sitedata/tests/test_sitedata.py`: a planted address in a screener row fails the scrub, the `owner` column never reaches the board, and no field joins several metrics into a score
- [x] 3.6 Add `sitedata/supabase/002_screener_board.sql` (the name check gains `screener`) and extend the golden input and boards in `sitedata/tests/golden/`; the golden test passes
- [x] 3.7 Update `sitedata/README.md` (five boards, the new module, the migration file)

## 4. Backend rollout on the Pi

- [x] 4.1 On the operator's yes, apply `002_screener_board.sql` to the Supabase project first (one refused board fails the whole hourly upload). Push, then `python3 tools/atlas_deploy.py plan` and, on the operator's yes, `apply`; `systemctl --user cat atlas-alerts.service` on the Pi shows the `poll-screener` line
- [x] 4.2 Run `poll-screener` once by hand on the Pi; the summary shows one row per registered non-root subnet; record the block, the row count, the conflicting count, the `chain-only` count and the deviations in `docs/decisions.md`
- [x] 4.3 After the next two timer runs, confirm three passes in `screener_snapshot` and no new `integration_health` event from the pass; rollout bar: at most 5% of the rows of the three passes are conflicting. Above the bar, stop: tune the tolerances with the owner, record the values, and repeat 4.2 and 4.3 before group 5
- [x] 4.4 Confirm the hosted store: a public-key write to `boards` is still refused and `atlas_sitedata.py publish` on the Pi reports `screener: uploaded`
- [x] 4.5 Session boundary: run `/lock-in`, commit and push, and tell the owner to start a fresh session for groups 5 to 8 (`/greenfield continue subnet-screener`)

## 5. Web data layer

- [x] 5.1 Add the `renamed` change entry (design D5, added 2026-12-08): a pure, type-annotated rule in `sitedata/screener.py`, the `previousName` field in `sitedata/allowlist.json`, the entry in `docs/screener-metrics.md` and the golden files; `sitedata/tests/test_screener.py` covers the four spec scenarios, each "no entry" case of D5, an absent name, and a renamed entry on a re-registered netuid (none: `registered` only); `python3 tools/run_tests.py` passes; on the operator's yes, deploy to the Pi with `tools/atlas_deploy.py apply` before task 5.3 exports the fixture
- [x] 5.2 Add the screener types to `web/src/data/types.ts`, their field tags to `fields.ts`, the parser to `boards.ts` and `screener` to `BOARD_NAMES`; `npm run typecheck` passes and `tests/boards.test.ts` refuses a row with text in a number field and a reason outside the closed set
- [x] 5.3 Add `web/src/data/screener.ts` and export `web/src/data/fixtures/screener.json` from the Pi with `scripts/export-fixtures.ts` (rehearse with `--out` first); `npm test` passes the scrub and the allowlist parity
- [x] 5.4 Make the stale threshold a parameter of the data-age rule (6 hours for the screener, 48 elsewhere); `tests/freshness.test.ts` covers both

## 6. Web page

- [x] 6.1 Read the Next.js 16 guides in `web/node_modules/next/dist/docs/` that cover the files to be written (route, metadata, client components) before writing code
- [x] 6.2 Add one navigation list (`SCREENER` plus `BOARDS`) and use it in the header, the bottom bar, the page list and the sitemap; add the home page link; `tests/metadata.test.ts` and `tests/served/metadata.test.ts` pass with `/screener` in the list
- [x] 6.3 Add `web/src/lib/screener.ts`: the sort rule (absent last in both directions), the percentile rank, the open-row rule and the words for each absent reason, flag and change entry; `tests/state.test.ts` and a new `tests/screener.test.ts` cover each
- [x] 6.4 Build `web/src/app/(boards)/screener/page.tsx` with the strip, the change list, the table (the 15 columns of design D7) and the inline detail row, the estimate label on flow and chain buys, following `web/DESIGN.md` and the `emil:emil-design-eng` skill for hover, press and focus states; `npm run lint` and `npm run test:build` pass and the served payload holds no field outside the types
- [x] 6.5 Build the phone list below 640px (subnet, 7-day change, flag count, the same panel)
- [x] 6.6 Add motion to the change list arrival and the panel open and close only, with `emil:animate` and `emil:choreograph`; reduced motion keeps the finished state; no animation on sort
- [x] 6.7 Extend `web/scripts/browser-checks.mjs`: load `/screener`, count the 15 columns at 1,600px, sort by a column with mouse and keyboard, open two rows in turn, open `/screener#sn-<netuid>`, check the conflicting and absent cells of a test board, the 390px list, and the bottom bar labels at 390px; `npm run check:browser` passes against a local build
- [x] 6.8 Add a "Screener" section to `web/DESIGN.md` (edge-to-edge table, columns, the detail row, the phone list, the motion) and the two state machines and the page to `web/README.md`

## 7. UI review before verify

- [x] 7.1 Run `emil:break-ui` on the page: long names, non-Latin symbols, a conflicting row, every reason, extreme percentages, zero flags, 160 rows; fix what breaks and list the fixes in the commit
- [x] 7.2 Run `emil:fix-layout-shift` on `/screener` at phone and desktop widths; no shift remains after first paint
- [x] 7.3 Run `emil:mobile-native` on the page at 390px; fix each finding or record why it stays
- [ ] 7.4 Ask the owner to run `/emil:review-animations` on the diff; resolve each finding
- [x] 7.5 Lighthouse accessibility is 95 or more on `/screener` in both schemes, and the inspector passes with `--app`

## 8. Integration and close

- [x] 8.1 `python3 tools/run_tests.py`, `uvx ruff@0.17.6 check`, and in `web/`: `npm run lint`, `npm run typecheck`, `npm test`, `npm run test:build` all pass
- [x] 8.2 On the operator's yes, push the web work; after the Vercel deploy, `npm run check:browser -- https://www.subnt.dev` passes and `/screener` shows the Pi's latest pass time and block
- [x] 8.3 Record the rollout in `docs/decisions.md`: the deploy, the first live board, the first tolerance values with a dated follow-up to set the final ones from a week of passes, and the follow-up changes (holder scan, Supporter section, event ledger, validation)
- [ ] 8.4 Ask the owner to run `/emil:learn-taste` before the session is cleared, so the design corrections reach `web/DESIGN.md`

## 9. Shortlists and the table's hierarchy (design D8, owner 2026-12-10)

- [x] 9.1 Add `web/src/lib/shortlists.ts`: the four tests with their bounds, the rows that pass, what stands out about one subnet, and the open-entry rule; add the short flag words and the column groups to `web/src/lib/screener.ts`; `tests/shortlists.test.ts` covers each bound, the order, the tie rule, the thin-figure rule and the flag words
- [x] 9.2 Build `web/src/components/boards/screener-shortlists.tsx` on the inverted band and place it between the strip and the change list; give the table its group names, the netuid figure, the flag words and the tone of the column in order; `npm run lint` and `npm run typecheck` pass
- [x] 9.3 Extend `web/scripts/browser-checks.mjs`: the four lists level at 1,600px, an entry opened by mouse and keyboard with no motion, one entry at a time, the whole list on request, the entry's link opens the table row, the 390px lists; `npm run check:browser` passes against a build on the test board
- [x] 9.4 Extend `tests/served/payload.test.ts` (the four lists are in the built page, no word of advice); `npm test` and `npm run test:build` pass
- [x] 9.5 Update `web/DESIGN.md` ("Screener", the phone, the motion list, the checks to keep) and `web/README.md` (the screener, the state machines); record the choice and the render paths in `docs/decisions.md`
- [x] 9.7 Add the owner share warning (at 33%, the chain's limit): `ownerWarning` and `changeWarns` in `web/src/lib/screener.ts` with tests, the red words on the row, the shortlist entry, "What stands out", the panel and the change entry, the phone row, the served test and the browser checks; update `web/DESIGN.md`, `web/README.md` and `docs/decisions.md`; push and check the live page
- [x] 9.8 Remove warned subnets from every shortlist and state the count left out; add the warning dot and its legend to the screener, fleet, mining, network and home pages (`web/src/components/warn-dot.tsx`, `web/src/data/warnings.ts`) with the pulse and its reduced-motion state; unit, served and browser checks
- [x] 9.9 Reword the flags and the change list: readings in place of bounds (`flagReading`, `flagWords`, `changeText(change, row)`), one entry per fact (`listedChanges`), singular forms on the upgrades page, no "0 GB VRAM" on the mining page
- [x] 9.11 Build the six changes of the review render (design D8): the compact header and six-figure strip, shortlist entries as bars with "Filter the table", one change entry per subnet (`groupChanges`), the tools (`FILTERS`, `matches`, `screenRows`), the three views (`VIEWS`, `pickView`, `pickColumn`) and the marks (`mark`); unit, served and browser checks; `web/DESIGN.md`, `web/README.md`, `docs/decisions.md`
- [x] 9.10 Push 9.8, 9.9 and 9.11 when the owner says so, then check the live pages (pushed 2026-12-10 with the logos work; `npm run check:browser -- https://www.subnt.dev` passes at `8aa7d1d`)
- [x] 9.6 Push; after the Vercel deploy, `npm run check:browser -- https://www.subnt.dev` passes and the lists show subnets of the Pi's latest pass
