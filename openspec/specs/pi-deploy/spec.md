# pi-deploy Specification

## Purpose
Deploy `main` to the Pi on purpose: show what a deploy would change, apply
it without racing the Atlas jobs, keep installed systemd units equal to the
repo's, and report the result once.

## Requirements

### Requirement: Read-only deploy plan

The deploy command SHALL offer a `plan` that changes nothing on the device.
After a fetch, it SHALL print:
- the commits between the live tree's `HEAD` and `origin/main`, marking the
  ones that change files other than the corpus, the supersession markers or
  `docs/`;
- every repo unit file whose installed copy (user or system) is missing or
  differs;
- every installed unit named `atlas-*` that the repo does not carry, and
  every system copy of a unit the repo installs as a user unit;
- every Hermes MCP entry for an Atlas server that does not start that
  server's repo script directly.

A unit masked on purpose (linked to `/dev/null`) SHALL be listed as masked
and SHALL NOT count as drift. `plan` SHALL exit 0 when there is nothing to
deploy and nothing drifted, and non-zero otherwise.

#### Scenario: Nothing to deploy
- **WHEN** the live tree equals `origin/main` and every installed unit
  equals its repo file
- **THEN** `plan` prints that nothing is pending and exits 0

#### Scenario: Stale system copy
- **WHEN** `/etc/systemd/system/atlas-fleet.service` exists while the repo
  installs `atlas-fleet.service` as a user unit
- **THEN** `plan` lists it as stale with the `sudo` command that removes it

#### Scenario: Masked unit
- **WHEN** `/etc/systemd/system/atlas-subnt.timer` links to `/dev/null`
- **THEN** `plan` lists it as masked and it does not make `plan` fail

#### Scenario: Wrapped MCP server
- **WHEN** a Hermes MCP entry starts an Atlas server through any other
  program
- **THEN** `plan` names the entry and the direct command it should run

### Requirement: Locked apply

`apply` SHALL hold the lock the upgrade and grounding jobs share, so neither
runs during a deploy, and SHALL wait, bounded, until no Atlas unit is
running before it pulls. It SHALL pull fast-forward only and SHALL refuse a
dirty live tree or one with local commits. It SHALL NOT run `sudo` and SHALL
NOT force anything.

#### Scenario: A job is running
- **WHEN** `apply` starts while `atlas-upgrade.service` holds the lock
- **THEN** `apply` waits for the lock and pulls only after the job ends

#### Scenario: Dirty tree
- **WHEN** the live tree has uncommitted changes
- **THEN** `apply` changes nothing and exits non-zero naming the files

#### Scenario: Wait expires
- **WHEN** an Atlas unit is still running after the bounded wait
- **THEN** `apply` changes nothing and exits non-zero naming the unit

### Requirement: Unit sync

After the pull, `apply` SHALL install every changed or missing user unit
from the repo, reload the user manager once, and leave each unit's
enablement as it was. For system units and stale units it SHALL print the
exact `sudo` commands and SHALL NOT run them.

#### Scenario: Changed user timer
- **WHEN** the pull changes `atlas-probe.timer`
- **THEN** the new file is installed, the user manager is reloaded, and the
  timer keeps its enabled state

#### Scenario: Changed system unit
- **WHEN** the pull changes `atlas-dashboard.service`
- **THEN** the system copy is not touched and the `sudo` commands to install
  it are printed and reported

### Requirement: Gateway restart after a code deploy

When the deployed commits change code, `apply` SHALL restart `hermes-gateway`
under the same safety conditions as the upgrade job, and SHALL report a
pending restart instead of forcing one.

#### Scenario: Gateway busy
- **WHEN** code changed and the gateway shows active work
- **THEN** no restart happens and the report says a restart is still needed

### Requirement: One deploy report

Each `apply` that changes anything SHALL send one Telegram report through
the existing scrubbed sender, listing the commits deployed (capped, with a
count of the rest), the units installed, the restart result, and every
`sudo` step still owed. An `apply` that changes nothing SHALL send nothing.

#### Scenario: Deploy with a sudo step owed
- **WHEN** `apply` pulls three commits, installs one user unit and finds a
  changed system unit
- **THEN** one report lists the three commits, the installed unit and the
  `sudo` commands for the system unit
