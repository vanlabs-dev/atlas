# Design

## Context

- The live tree is `~/atlas` on the Pi. Only the upgrade job pulls it
  (`step_pull`, and the post-push recovery in `run_once`); the grounding job
  pushes from its own worktree and never pulls `~/atlas`.
- Both jobs serialize on `var/upgrade/lock` (`fcntl.flock`). The upgrade job
  already has the safe gateway restart (`gateway_unsafe`, `try_restart`) and
  the code-commit rule (`code_commits`, `NON_CODE_PATHS`).
- Unit files live in `<component>/systemd/`. Two are system units
  (`atlas-dashboard.service`, `atlas-notify-failure-sys@.service`); the rest
  are user units in `~/.config/systemd/user/`. On 2026-12-07 the Pi held
  stale July system copies of `atlas-fleet.service`, `atlas-fleet.timer` and
  `atlas-repotrack-update.service` (disabled, inactive) and a masked
  `atlas-subnt.*`.
- Every send outside the alert scan goes through `tg.send_alert` (ledger,
  scrubber, retry queue).
- `readers.py` (`~/.local/lib/atlas-maintenance-control/`) wraps each MCP
  server for the pause/check/resume window of the retired maintenance
  pipeline. No Atlas code calls those verbs now. It runs the fixed
  `/home/pi/atlas/<component>/<server>.py` paths with `/usr/bin/python3`.

## Goals / Non-Goals

**Goals:**
- One operator command that makes the Pi equal to `main`, units included,
  without racing a job.
- Reuse the upgrade job's lock, restart safety and code-commit rule, so the
  two paths cannot disagree.

**Non-Goals:**
- No automatic deploy on a timer. The point of F2 is that a deploy is a
  decision.
- No `sudo` from code. System-unit and stale-unit steps stay operator
  commands, as for every other privileged step on this device.
- No change to the upgrade job's own pull or its gates.

## Decisions

**A `tools/atlas_deploy.py` CLI with `plan` and `apply`, run on the Pi.**
It reads local state (git, unit directories, `~/.hermes/config.yaml`) that
only the Pi has. Alternative: a workstation script over ssh. Rejected:
AGENTS.md says code reaches the device by `git pull` on the Pi, and the
command must work from a Pi shell.

**Explicit unit classification in code, tested for completeness.** A set
names the system units; every other repo unit is a user unit. A test fails
when a repo unit file is added that the deploy cannot place, and the
`readme_sync` unit list already forces new units to be noticed. Alternative:
infer from `WantedBy=multi-user.target` or `User=`. Rejected: the failure
notifier template has no `[Install]` section, so inference guesses.

**Install by byte comparison, keep enablement.** A unit is "changed" when
its installed bytes differ from the repo file. `apply` copies changed user
units, runs `systemctl --user daemon-reload` once, and never calls
`enable`, `disable` or `start`. A new timer that should run is an operator
`enable`, named in the report. Alternative: re-enable everything the repo
has. Rejected: units such as `atlas-subnt` are deliberately masked.

**Hold the shared job lock, then wait for running Atlas services.**
`apply` takes `var/upgrade/lock` blocking (bounded), then polls
`systemctl --user list-units 'atlas-*.service' --state=activating,active`
(oneshots read `activating` while they run) until none remain, bounded at
15 minutes. Alternative: stop every timer. Rejected: a crash mid-deploy
would leave timers stopped; the lock and the wait leave nothing to undo.

**Reuse the upgrade job's restart.** `apply` builds an upgrade `Job` and
calls its `gateway_unsafe` and restart confirm. Same conditions, same
"restart needed" wording.

**Remove `readers.py` rather than adopt it.** Its only purpose was the
retired maintenance window; the upgrade job restarts the gateway instead,
which re-initializes every MCP stream. Direct entries are what
`docs/device.md` already documents. Alternative: move it into the repo.
Rejected: 334 lines kept alive for a protocol nothing speaks, plus the
leaked child records.

**Read the MCP entries with the existing YAML-lite scan.** Atlas has no
YAML package. `parse_config_scalars` and `parse_config_lists` in
`hermes/memory/atlas_memory_verify.py` already read dotted keys such as
`mcp_servers.atlas-kb.command` and `.args`, which is all `plan` needs. The
deploy never writes `~/.hermes/config.yaml`; the rewrite is an operator
step.

**Drift line in the upgrade report via the same comparison function.** The
upgrade job imports the deploy module's comparison (read-only) after its
pull. It reports; it never installs.

## Risks / Trade-offs

- [The lock wait blocks behind a long upgrade edit session] → bounded wait,
  clear exit message; the operator re-runs later.
- [A pull adds a unit the operator must enable] → listed in the report as
  "installed, not enabled".
- [Rewriting `~/.hermes/config.yaml` by hand loses an `env` block] → the
  task copies each entry's other keys unchanged and `plan` verifies the
  result; a backup is taken first.
- [Removing the wrapper while a reader runs] → done only with the gateway
  stopped by the operator's `/restart`, after the config edit.

## Migration Plan

1. Ship the code; first `plan` on the Pi shows the July copies, the masked
   `atlas-subnt` (expected, listed as masked, not stale) and the wrapped MCP
   entries.
2. Operator: back up `~/.hermes/config.yaml`, rewrite the four entries to
   direct commands, `/restart` in Telegram, confirm the four servers answer,
   then remove the wrapper, its config and `~/.local/state/atlas-readers/`.
3. Operator `sudo` removal of the stale system copies, `daemon-reload`.
4. `plan` exits 0.

Rollback: restore the config backup and `/restart`. Step 2 moves the
wrapper directory aside (`atlas-maintenance-control.bak`) and deletes it
only after step 4 passes.
