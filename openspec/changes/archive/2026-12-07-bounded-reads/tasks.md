# Tasks

## 1. Shared reads

- [x] 1.1 `common/atlas_bounds.py`: `read_body`, `read_text`, `run_capped`
- [x] 1.2 `common/tests/test_bounds.py`

## 2. Fleet

- [x] 2.1 `_run_git` bounds its output; exit code 125
- [x] 2.2 The epoch seed skips and counts an oversized manifest
- [x] 2.3 The emission scan reads through its limit
- [x] 2.4 `fleet/tests/test_bounded_reads.py`

## 3. HTTP readers

- [x] 3.1 `livedata/atlas_live.py`: provider and RPC replies
- [x] 3.2 `repotrack/atlas_repo.py`: the GitHub repository record
- [x] 3.3 `sitedata/atlas_sitedata.py`: the site store reply
- [x] 3.4 `telegram/atlas_telegram.py`: the Bot API reply is cut
- [x] 3.5 A test for each

## 4. Records

- [x] 4.1 `common/README.md`, `docs/decisions.md`

## 5. Rollout (operator approval)

- [x] 5.1 Deploy to the Pi; one fleet pass, one alerts pass and one
      site publish end without a new failure
