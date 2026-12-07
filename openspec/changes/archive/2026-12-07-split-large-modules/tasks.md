# Tasks

## 1. Live data

- [x] 1.1 Move the base layer, the post-processors, the codec and the
      gate bookkeeping out of `livedata/atlas_live.py`
- [x] 1.2 `atlas_live` imports every moved name back
- [x] 1.3 `livedata/tests/test_split_modules.py`

## 2. Telegram

- [x] 2.1 Move the base layer, the rendering and the message builders
      out of `telegram/atlas_telegram.py`
- [x] 2.2 `atlas_telegram` imports every moved name back
- [x] 2.3 `telegram/tests/test_split_modules.py`

## 3. The limit

- [x] 3.1 `tools/tests/test_module_size.py`

## 4. Checks

- [x] 4.1 Line accounting and name parity against the commit before
- [x] 4.2 Every suite passes with no test edited; ruff; gitleaks

## 5. Records

- [x] 5.1 `livedata/README.md`, `telegram/README.md`,
      `docs/runtime-upgrade.md`, `docs/decisions.md`

## 6. Rollout (operator approval)

- [x] 6.1 Deploy to the Pi; one gate poll, one chain-head poll and one
      alerts pass end without a new failure
