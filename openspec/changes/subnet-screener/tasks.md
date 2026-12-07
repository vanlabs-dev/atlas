# Tasks

## 1. Chain reads

- [ ] 1.1 Declare `AlphaAssets.AlphaBurned`, `SubnetMechanism` and `TaoInRefundDeploymentBlock` in `CHAIN_READS` (`livedata/atlas_live_codec.py`), with hashers and value types read from live metadata; `python3 livedata/atlas_probe.py check` passes against Finney
- [ ] 1.2 Add an `EXPECTED_DEFAULTS` entry for each sparse item whose unset value the pass substitutes (`SubnetProtocolAlpha`, `AlphaBurned`, `SubnetMechanism`, `TransferToggle`, `SubnetEpochConsensus`, `TaoInRefundDeploymentBlock`); `livedata/tests/test_chain_reads.py` passes and the probe check still passes
- [ ] 1.3 Add `SCREENER_MAP_ITEMS` and the coverage entries for the new dense maps; a fixture test in `livedata/tests/test_subnet_maps.py` reads all items at one block and fails on a missing dense key

## 2. Snapshot pass

- [ ] 2.1 Create `livedata/atlas_live_screener.py` (no import of `atlas_live`): the `screener_snapshot` schema of design D3, row building, the cross-check of D2 and the own-rule prune; `atlas_live` imports every name back and `livedata/tests/test_split_modules.py` passes
- [ ] 2.2 Add the `screener` block to `livedata/config.json` (`enabled`, tolerances, `max_gap_blocks`, `retention_days`) and the table to `livedata/retention.json`; `tools/tests/test_retention.py` passes
- [ ] 2.3 Add `run_screener_pass` and the `poll-screener` command to `atlas_live.py`: panel call, one batched chain read, `check_panel`, rows, health events, pass summary with the largest deviation per item; `atlas_live.py` stays under 3,000 lines (`tools/tests/test_module_size.py`)
- [ ] 2.4 Write `livedata/tests/test_screener.py` with the fixture provider: a normal pass, the switch off, panel failed, chain failed, panel lagging, panel short, a conflicting row per cross-checked item, a decode failure stored as absent, a provider field absent from every row (health event), units (rao against whole units), and the prune rule (hourly row deleted, first row of the day kept); every scenario of the first five requirements of `specs/subnet-screener/spec.md` has a test
- [ ] 2.5 Add the `poll-screener` line to `telegram/systemd/atlas-alerts.service` after `poll-gate`; `tools/tests/test_unit_sandbox.py` passes
- [ ] 2.6 Document the pass, the table, the config block and the command in `livedata/README.md`; run `python3 tools/readme_sync.py` and `python3 tools/readme_sync.py --check` exits 0

## 3. Metrics and board

- [ ] 3.1 Write `docs/screener-metrics.md`: one entry per figure and flag with its formula, inputs, units, source (chain or provider) and the subtensor source lines; state the validator-take gap in sell supply and why `king_is_owner` replaces `is_contested`
- [ ] 3.2 Create `sitedata/screener.py` with the pure functions of design D4 and D5: reference pass selection, price, slippage, net flow, sell supply, chain buys, gate ratio, liquidation ratio, lock profile, network strip, flags, change list, absent reasons; type-annotate every public function
- [ ] 3.3 Write `sitedata/tests/test_screener.py`: each formula against a hand-checked figure (the spec scenarios: price 0.05802, buy slippage 1.05%, unlock 206, liquid share 95%, margin 0.1145, liquidation ratio 0.4), each absent reason, the re-registration guard, the history gap, the panel-history fallback, the flag thresholds, and the three change list states (entries, empty, unavailable)
- [ ] 3.4 Read the rows in `sitedata/compose.py` (screener passes, panel price history, latest gate state and shares, gate events, `UnlockRate`, `SubnetLimit`, latest TAO price) and add the `screener` board to `atlas_sitedata.py` (`BOARDS`, the three allowlist kinds, no board when no pass exists); `sitedata/tests/test_compose.py` and `test_publish.py` pass, with a test that four boards still publish when no screener pass exists
- [ ] 3.5 Add the three kinds to `sitedata/allowlist.json` with source names clear of `banned_source`; extend `sitedata/tests/test_sitedata.py`: a planted address in a screener row fails the scrub, the `owner` column never reaches the board, and no field joins several metrics into a score
- [ ] 3.6 Add `sitedata/supabase/002_screener_board.sql` (the name check gains `screener`) and extend the golden input and boards in `sitedata/tests/golden/`; the golden test passes
- [ ] 3.7 Update `sitedata/README.md` (five boards, the new module, the migration file)

## 4. Backend rollout on the Pi

- [ ] 4.1 Push, then `python3 tools/atlas_deploy.py plan` and, on the operator's yes, `apply`; `systemctl --user cat atlas-alerts.service` on the Pi shows the `poll-screener` line
- [ ] 4.2 Run `poll-screener` once by hand on the Pi; the summary shows one row per registered non-root subnet; record the block, the row count, the conflicting count and the deviations in `docs/decisions.md`
- [ ] 4.3 After the next two timer runs, confirm three passes in `screener_snapshot` and no new `integration_health` event from the pass
- [ ] 4.4 On the operator's yes, apply `002_screener_board.sql` to the Supabase project; a public-key write to `boards` is still refused and `atlas_sitedata.py publish` on the Pi reports `screener: uploaded`

## 5. Web data layer

- [ ] 5.1 Add the screener types to `web/src/data/types.ts`, their field tags to `fields.ts`, the parser to `boards.ts` and `screener` to `BOARD_NAMES`; `npm run typecheck` passes and `tests/boards.test.ts` refuses a row with text in a number field and a reason outside the closed set
- [ ] 5.2 Add `web/src/data/screener.ts` and export `web/src/data/fixtures/screener.json` from the Pi with `scripts/export-fixtures.ts` (rehearse with `--out` first); `npm test` passes the scrub and the allowlist parity
- [ ] 5.3 Make the stale threshold a parameter of the data-age rule (6 hours for the screener, 48 elsewhere); `tests/freshness.test.ts` covers both

## 6. Web page

- [ ] 6.1 Read the Next.js 16 guides in `web/node_modules/next/dist/docs/` that cover the files to be written (route, metadata, client components) before writing code
- [ ] 6.2 Add one navigation list (`SCREENER` plus `BOARDS`) and use it in the header, the bottom bar, the page list and the sitemap; add the home page link; `tests/metadata.test.ts` and `tests/served/metadata.test.ts` pass with `/screener` in the list
- [ ] 6.3 Add `web/src/lib/screener.ts`: the sort rule (absent last in both directions), the percentile rank, the open-row rule and the words for each absent reason, flag and change entry; `tests/state.test.ts` and a new `tests/screener.test.ts` cover each
- [ ] 6.4 Build `web/src/app/(boards)/screener/page.tsx` with the strip, the change list, the table and the inline detail row, following `web/DESIGN.md` and the `emil:emil-design-eng` skill for hover, press and focus states; `npm run lint` and `npm run test:build` pass and the served payload holds no field outside the types
- [ ] 6.5 Build the phone list below 640px (subnet, 7-day change, flag count, the same panel)
- [ ] 6.6 Add motion to the change list arrival and the panel open and close only, with `emil:animate` and `emil:choreograph`; reduced motion keeps the finished state; no animation on sort
- [ ] 6.7 Extend `web/scripts/browser-checks.mjs`: load `/screener`, sort by a column with mouse and keyboard, open two rows in turn, open `/screener#sn-<netuid>`, check the conflicting and absent cells of a test board, the 390px list, and the bottom bar labels at 390px; `npm run check:browser` passes against a local build
- [ ] 6.8 Add a "Screener" section to `web/DESIGN.md` (edge-to-edge table, columns, the detail row, the phone list, the motion) and the two state machines and the page to `web/README.md`

## 7. UI review before verify

- [ ] 7.1 Run `emil:break-ui` on the page: long names, non-Latin symbols, a conflicting row, every reason, extreme percentages, zero flags, 160 rows; fix what breaks and list the fixes in the commit
- [ ] 7.2 Run `emil:fix-layout-shift` on `/screener` at phone and desktop widths; no shift remains after first paint
- [ ] 7.3 Run `emil:mobile-native` on the page at 390px; fix each finding or record why it stays
- [ ] 7.4 Ask the owner to run `/emil:review-animations` on the diff; resolve each finding
- [ ] 7.5 Lighthouse accessibility is 95 or more on `/screener` in both schemes, and the inspector passes with `--app`

## 8. Integration and close

- [ ] 8.1 `python3 tools/run_tests.py`, `uvx ruff@0.17.6 check`, and in `web/`: `npm run lint`, `npm run typecheck`, `npm test`, `npm run test:build` all pass
- [ ] 8.2 On the operator's yes, push the web work; after the Vercel deploy, `npm run check:browser -- https://www.subnt.dev` passes and `/screener` shows the Pi's latest pass time and block
- [ ] 8.3 Record the rollout in `docs/decisions.md`: the deploy, the first live board, the tolerances chosen, and the follow-up changes (holder scan, Supporter section, event ledger, validation)
- [ ] 8.4 Ask the owner to run `/emil:learn-taste` before the session is cleared, so the design corrections reach `web/DESIGN.md`
