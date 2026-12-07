# Tasks

## 1. Remove

- [x] 1.1 Remove `subnt/`, `triage/`, `knowledge/atlas_spec_sync.py` and `repotrack/scripts/`. Verify: no tracked file under those paths.
- [x] 1.2 Remove `_miner_section` (fleet), `_entry_price_line` (telegram) and the briefing's `stored_mining`, `mining_top_delta` and `MINING_MODEL_UNRECORDED`. Verify: `ruff check` passes and no source names them.
- [x] 1.3 Drop the exporter from the fleet agreement test, the upgrade suite list, the README generator, the test runner's skip list, `ruff.toml`, the health watch's unwatched timers and the CI `jsonschema` step. Verify: `python3 tools/run_tests.py` passes and `python3 tools/readme_sync.py --check` passes.
- [x] 1.4 Update `README.md`, `docs/device.md` and `docs/emission-metrics.md`. Verify: no doc points at a removed path as if it exists.

## 2. Record

- [x] 2.1 Add a `docs/decisions.md` entry and record M3-2 done in the audit tracker. Verify: entry committed.
