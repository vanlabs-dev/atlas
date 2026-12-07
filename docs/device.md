# The target device

Atlas runs on one Raspberry Pi. This page records how it is laid out. Network
addresses, firewall rules and access details are kept out of the public
repository.

## Hardware and OS

Raspberry Pi 5 Model B, 16 GB RAM, 256 GB NVMe, Debian 13 (trixie). The
acceptance environment is the Pi itself. Tests run off-device; the suites need
only Python and `git`.

## Deployment

- The repository is cloned in the `atlas` directory of the `pi` user's home
  and kept current with `git pull`. This is the live working tree. No files
  are copied across.
- Scheduled work runs as user-level systemd units in
  `.config/systemd/user/` with linger on. The Schedule table in the
  [README](../README.md#schedule) lists every timer; it is generated from
  the unit files. The retired `atlas-subnt` units stay masked on the Pi;
  their sources left the repository on 2026-12-07. Only
  `atlas-dashboard.service` and the
  `atlas-notify-failure-sys@.service` template are system units
  (`SYSTEM_UNITS` in `tools/atlas_deploy.py`). The unit files live in each
  component's `systemd/` directory. The README schedule table is generated
  from them.
- Privileged steps need a password and are run by the operator. Automation
  never enters one.

### Deploy

The upgrade job pulls the live tree after its own push; anything else on
`main` reaches the Pi by a deliberate deploy (change: pi-deploy-step). On
the Pi, in `~/atlas`:

```bash
python3 tools/atlas_deploy.py plan    # read-only
python3 tools/atlas_deploy.py apply
```

`plan` fetches and prints, then exits 0 only when nothing is pending:
- the commits a pull would bring, with code commits marked (anything but
  the corpus, the supersession markers and `docs/`);
- each repo unit whose installed copy is missing or differs, with the
  operator commands for system units;
- stale installed units (an `atlas-*` unit the repo lacks, or a copy in the
  wrong place) with the command that removes each;
- units masked on purpose (linked to `/dev/null`), which never count as
  drift;
- Hermes MCP entries that do not run their repo server directly.

`apply`:
1. Takes `var/upgrade/lock`, so the upgrade and grounding jobs cannot run
   (waits up to 20 minutes).
2. Waits up to 15 minutes until no `atlas-*.service` is active or
   activating.
3. Refuses a dirty tree or local commits, then `git pull --ff-only`.
4. Installs every changed or missing user unit and runs
   `systemctl --user daemon-reload` once. It never enables, disables,
   starts or stops a unit: a newly installed timer runs only after the
   operator enables it, and the output names it.
5. When code changed, restarts `hermes-gateway` under the upgrade job's
   safety rules (unit active, state fresh, no active agent or work), or
   reports that a restart is still needed.
6. Sends one Telegram report (class `deploy-applied`) when it pulled or
   installed anything: commits (first 8, then a count), units installed,
   units not enabled, the restart result, and how many `sudo` steps are
   owed.

Left to the operator: every `sudo` step (system units, stale units),
enabling new timers, and a gateway restart that was unsafe.

## Hermes

Hermes runs as user `pi` under the user unit `hermes-gateway.service`
(`Restart=always`). The unit is not in this repo. The
operator restarts it with `/restart` in Telegram. The Telegram agent is
read-and-answer only. Atlas registers four read-only
stdio MCP servers with it. Each `~/.hermes/config.yaml` entry runs
`/usr/bin/python3` with the server's absolute path in `~/atlas` and nothing
else; `atlas_deploy.py plan` flags any entry that does not:

| Server | Entry point | Serves |
|---|---|---|
| `atlas-kb` | `knowledge/atlas_kb_server.py` | The validated corpus |
| `atlas-repo` | `repotrack/atlas_repo_server.py` | Subtensor source evidence |
| `atlas-live` | `livedata/atlas_live_server.py` | Current provider data |
| `atlas-fleet` | `fleet/atlas_fleet_server.py` | Fleet search, rotation metrics, mining screen |

## Stores

All stores are device-local, gitignored and live under `var/`:
`var/knowledge/`, `var/repotrack/`, `var/livedata/`, `var/telegram/` and
`var/fleet/` (clones, `fleet.db`, `www/`). Secrets live only in the 0600
`.env`; see [`env.example`](../env.example).

Dated acceptance records for every phase are in
[`decisions.md`](decisions.md).
