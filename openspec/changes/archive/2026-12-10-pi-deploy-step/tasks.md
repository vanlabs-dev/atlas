# Tasks

## 1. Deploy plan (read-only)

- [x] 1.1 Add `tools/atlas_deploy.py` with the unit inventory: every repo unit file, its placement (an explicit system-unit set; all others user), and its installed state (missing, equal, differs, masked). Test with temp unit dirs, including a masked `/dev/null` link and a test that fails when a repo unit cannot be placed. Verify: `python3 -m unittest discover -s tools/tests` passes.
- [x] 1.2 Add stale detection: installed `atlas-*` units the repo lacks, and system copies of user units, each with its `sudo` removal command. Test the July `atlas-fleet.*` case. Verify: tests pass.
- [x] 1.3 Add the MCP registration check over `~/.hermes/config.yaml` using `parse_config_scalars` and `parse_config_lists`: each Atlas entry must run `/usr/bin/python3 <repo>/<component>/<server>.py`. Test a direct entry, a wrapped entry and a missing entry. Verify: tests pass.
- [x] 1.4 Add `plan`: fetch, list `HEAD..origin/main` with code commits marked by the upgrade job's `NON_CODE_PATHS` rule, then units, stale units and MCP findings; exit 0 only when nothing is pending. Test exit codes with a fake runner. Verify: tests pass; `plan` on the workstation against a temp tree prints each section.
- [x] 1.5 Document `plan` in `docs/device.md` (new "Deploy" section) and the component table; run `python3 tools/readme_sync.py`. Verify: `python3 tools/readme_sync.py --check` passes.

## 2. Locked apply

- [x] 2.1 Add `apply`: take `var/upgrade/lock` with a bounded wait, wait (bounded, 15 minutes) until no `atlas-*.service` is active or activating, refuse a dirty tree or local commits, `git pull --ff-only`. Test lock contention, the wait expiring and a dirty tree, each changing nothing. Verify: tests pass.
- [x] 2.2 Install changed and missing user units, one `systemctl --user daemon-reload`, no enable/disable/start; print `sudo` commands for system and stale units. Test that enablement calls never appear and that a system unit is never written. Verify: tests pass.
- [x] 2.3 Restart the gateway after a code deploy through the upgrade job's `gateway_unsafe` and restart confirm; report a pending restart instead of forcing. Test idle, busy and failed restart. Verify: tests pass.
- [x] 2.4 Send one report per changing `apply` through `tg.send_alert` (new event class `deploy-applied`, with its severity and wording in the Telegram class tables): commits (capped, with the rest counted), units installed, units installed but not enabled, restart result, `sudo` steps owed. Nothing sent when nothing changed. Test the report text and the no-op case. Verify: `telegram/tests` and `tools/tests` pass.
- [x] 2.5 Document `apply` and its report in `docs/device.md`. Verify: doc names every step `apply` takes and every step it leaves to the operator.

## 3. Upgrade report drift line

- [x] 3.1 After its pull, the upgrade job runs the deploy module's unit comparison and adds one line naming drifted units and pointing to `atlas_deploy.py plan`; a comparison error is printed and ignored. Test drift, no drift and a comparison error with `FakeJob`. Verify: `upgrade/tests` pass.
- [x] 3.2 Update `docs/runtime-upgrade.md` for the drift line. Verify: doc matches the report text in the test.

## 4. Pi rollout (each step needs the operator's yes)

- [x] 4.1 Push; on the Pi, deploy this change itself with `git pull --ff-only` (state the commits pulled), then run `python3 tools/atlas_deploy.py plan`. Verify: plan lists the three July system copies as stale, `atlas-subnt.*` as masked, and the four wrapped MCP entries.
- [x] 4.2 Operator: back up `~/.hermes/config.yaml`, rewrite the four Atlas MCP entries to direct commands (keep every other key), `/restart` in Telegram. Verify: the four server processes run the repo scripts directly and one Telegram question uses `knowledge_search`. (2026-12-07: processes verified; the operator waived the Telegram question.)
- [x] 4.3 Move `~/.local/lib/atlas-maintenance-control` aside, remove `~/.config/atlas-maintenance/readers.json` and `~/.local/state/atlas-readers/` once 4.2 holds for a day. Verify: `plan` reports no MCP finding. (Run by the operator 2026-12-10; the four servers still run.)
- [x] 4.4 Operator `sudo`: remove the stale system copies and `daemon-reload`. Verify: `plan` exits 0.
- [x] 4.5 Add a `docs/decisions.md` entry (deploy step, wrapper removed, unit classification) and record F2 and F3 done in the audit tracker. Verify: entry committed.
