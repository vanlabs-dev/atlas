# Tasks

## 1. Shared modules

- [x] 1.1 `common/atlas_store.py`: `open_store`, `open_readonly`, `add_columns`
- [x] 1.2 `common/atlas_env.py`: `read_env_file`, `merged`, `lookup`
- [x] 1.3 `common/atlas_secrets.py`: `register`, `redact`, `redact_tree`, `MARKER`
- [x] 1.4 `common/atlas_time.py`, `common/atlas_fs.py`
- [x] 1.5 `common/tests/test_common.py`

## 2. Adoption, one component at a time

- [x] 2.1 `repotrack`
- [x] 2.2 `knowledge`
- [x] 2.3 `telegram`
- [x] 2.4 `livedata`
- [x] 2.5 `fleet`
- [x] 2.6 `sitedata`
- [x] 2.7 `upgrade`, `grounding`, `hermes`, `hardening`
- [x] 2.8 `upgrade/tests/test_shared_secrets.py`

## 3. Records

- [x] 3.1 `common` in `tools/readme_sync.py`, README regenerated
- [x] 3.2 `common/README.md`
- [x] 3.3 `docs/decisions.md`

## 4. Rollout (operator approval)

- [x] 4.1 Deploy to the Pi (2026-12-07)
- [x] 4.2 After one pass of each job, `PRAGMA journal_mode` is `wal` and
      `PRAGMA user_version` is 1 on all five stores (read 2026-12-09)
