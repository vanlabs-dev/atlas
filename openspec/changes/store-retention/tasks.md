# Tasks

## 1. Shared step

- [x] 1.1 `load_retention` and `prune` in `common/atlas_store.py`
- [x] 1.2 `common/tests/test_retention.py`

## 2. Policy

- [x] 2.1 `retention.json` for `repotrack`, `knowledge`, `livedata`, `telegram`, `fleet`
- [x] 2.2 `tools/tests/test_retention.py`: every table listed

## 3. Enforcement

- [x] 3.1 Fleet reconcile pass prunes last; failure audited
- [x] 3.2 Live-data gate poll prunes last; failure is a health event
- [x] 3.3 Three indexes
- [x] 3.4 `fleet/tests/test_retention.py`, `livedata/tests/test_retention.py`

## 4. Records

- [x] 4.1 `common/README.md`, `docs/decisions.md`

## 5. Rollout (operator approval)

- [x] 5.1 Deploy to the Pi (2026-12-07; first passes pruned 18,819
      `chain_params` rows and 20,000 `metric_branch_tips` rows)
- [x] 5.2 After two passes: the pass summaries show `pruned`, and no row
      of `metric_branch_tips` is older than 30 days except the last one
      of a subnet (read 2026-12-09: 4 older rows, each the last of its
      subnet)
- [ ] 5.3 Store sizes flat for 7 days
