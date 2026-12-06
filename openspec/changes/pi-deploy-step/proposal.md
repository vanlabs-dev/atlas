# Proposal

## Why

The Pi's `~/atlas` moves only when the upgrade job pulls after its own push,
so operator commits ride along unannounced, and nothing ever reinstalls a
changed systemd unit: three July copies in `/etc/systemd/system` already
differ from the repo (audit 2026-11-02, item F2). The four Atlas MCP servers
still start through `readers.py`, an unversioned wrapper left over from the
retired maintenance pipeline (removed 2026-09-23); nothing calls its pause
or resume any more, and it leaks child records on every gateway restart
(item F3).

## What Changes

- A deploy command the operator runs on the Pi. `plan` is read-only and
  prints the commits a pull would bring (code commits marked), the unit
  files that differ between the repo and the installed copies (user and
  system), installed Atlas units the repo no longer has, and whether the
  Hermes MCP registration points at the repo's servers. `apply` holds the
  upgrade/grounding job lock, waits for running Atlas jobs to finish, pulls
  fast-forward only, installs changed user units, reloads systemd, restarts
  the gateway safely when code changed, and prints the exact `sudo`
  commands for system units and stale units instead of running them.
- One Telegram report per `apply`, listing the commits deployed, units
  installed, and any `sudo` step still owed.
- The upgrade job's `updated` report names repo units that differ from
  their installed copies after its pull, so drift is visible even without a
  deliberate deploy.
- The Hermes MCP entries start the four server scripts directly; the
  `readers.py` wrapper, its config and its state directory are removed from
  the Pi. `plan` flags any MCP entry that does not start a repo server
  directly.

## Capabilities

### New Capabilities
- `pi-deploy`: the operator's deliberate deploy of `main` to the Pi: the
  read-only plan, the locked apply, unit sync, MCP registration check, and
  the deploy report.

### Modified Capabilities
- `runtime-upgrade`: the `updated` report also names unit drift found after
  the job's pull.

## Impact

- New `tools/atlas_deploy.py` with tests; `upgrade/atlas_upgrade.py` (drift
  line in the `updated` report) and its tests.
- `docs/device.md` (deploy section, MCP registration), README component
  table via `tools/readme_sync.py`.
- Pi, operator steps: `~/.hermes/config.yaml` MCP entries rewritten; the
  wrapper files and `~/.local/state/atlas-readers/` removed; the stale
  `/etc/systemd/system` copies of `atlas-fleet.*` and
  `atlas-repotrack-update.*` removed (sudo).
- No new dependency. The deploy command never runs `sudo` and never
  force-pulls.
