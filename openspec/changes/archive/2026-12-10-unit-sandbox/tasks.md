# Tasks

## 1. Units

- [x] 1.1 `NoNewPrivileges=yes` and `PrivateTmp=yes` in
      `atlas-sitedata.service`, `atlas-poll-chain-head.service` and
      `atlas-alerts.service`
- [x] 1.2 A transient unit on the Pi runs the read-only job commands
      with both settings

## 2. Tests

- [x] 2.1 `tools/tests/test_unit_sandbox.py`

## 3. Records

- [x] 3.1 `docs/open-items.md` (the memory controller),
      `docs/decisions.md`

## 4. Rollout (operator approval)

- [x] 4.1 Deploy to the Pi; `systemctl --user show` gives
      `NoNewPrivileges=yes` and `PrivateTmp=yes` for the three units
- [x] 4.2 One site publish, one chain-head poll and one alerts pass end
      with exit 0
- [x] 4.3 One alert rewrite is `used`, not a `model-error` fallback
      (four since the deploy, the first on 2026-12-07T20:18Z, all `used`)
