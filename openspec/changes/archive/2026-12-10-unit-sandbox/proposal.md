# Proposal

## Why

No Atlas unit limited what its job may do. Every job ran with the full
rights of `pi`, including the `sudo` and `docker` groups, and shared
`/tmp` with every other process (engineering audit 2026-12-07, item O4,
task M3-5). The jobs read data from outside: provider replies, chain
storage, model output.

## What Changes

- Three units get `NoNewPrivileges=yes` and `PrivateTmp=yes`:
  `atlas-sitedata.service`, `atlas-poll-chain-head.service` and
  `atlas-alerts.service`.
  - The job cannot gain privileges through a setuid program (`sudo`).
  - The job has a `/tmp` of its own, removed when the job ends.
  - In a user unit, `PrivateTmp` also puts the job in its own user
    namespace. It stays `pi` for every file `pi` owns and loses the
    other groups of `pi`.
- No unit gets a memory limit. The Pi boots with the memory controller
  off (`cgroup_disable=memory` on the kernel command line), so systemd
  cannot enforce one. `docs/open-items.md` records the operator step. A
  test fails if a unit carries a memory limit before that step.

Not changed: the other units (the fleet, the upgrade job, grounding,
repotrack, the probe, the health watch, the failure page, the
dashboard, the backup). They come after these three have run clean.

## Capabilities

### New Capabilities
- `job-unit-sandbox`: the sandbox settings of the job units.

## Impact

- Changed: three unit files, `docs/open-items.md`, `docs/decisions.md`.
- New: `tools/tests/test_unit_sandbox.py`.
- The Pi: `tools/atlas_deploy.py apply` installs the three changed
  units. The next run of each job is the check.
