# Open items

Operator steps, decisions and debts that are still open. Last checked
2026-12-10. The rollout checks of a change in progress are in its
`tasks.md`; `openspec list` shows the changes.

## Operator steps

- **Reader wrapper leftovers.** The Hermes MCP entries start the repo
  servers directly since 2026-12-07 (change `pi-deploy-step`). The retired
  wrapper's files are still on the Pi: move
  `~/.local/lib/atlas-maintenance-control` aside and remove
  `~/.config/atlas-maintenance/readers.json` and
  `~/.local/state/atlas-readers/` (task 4.3 of that change).
- **Memory controller.** The Pi boots with `cgroup_disable=memory`, so
  no unit can have a memory limit (change `unit-sandbox`, 2026-12-07).
  To turn it on: add `cgroup_enable=memory` to the one line of
  `/boot/firmware/cmdline.txt` (sudo), reboot, and check that
  `cat /sys/fs/cgroup/cgroup.controllers` lists `memory`. After a week,
  `systemctl --user show <unit> -p MemoryPeak` gives the numbers to set
  `MemoryMax` from. Then remove the guard in
  `tools/tests/test_unit_sandbox.py`.
- **Off-site backup.** The backup units are installed on the Pi, the
  timer is disabled, and no backup has run (change `pi-offsite-backup`).
  It waits for a backup target. Until then the restore test of
  ATLAS-BACKUP-002 is open too.
- **Fleet store size.** The retention pass deletes old rows since
  2026-12-07 (change `store-retention`) and does not shrink the file. A
  one-time `VACUUM` of `var/fleet/fleet.db` returns the space.

## Decisions still open

- **Legacy live-data tables.** `root_vectors`, `root_destination_map`
  and `rotation_events` in `livedata.db` are no longer written (see
  [`livedata/README.md`](../livedata/README.md)). Drop them or keep them
  as history.
- **Memory writes.** PRD section 21 Q19: writes stay approval-gated
  until the operator decides otherwise.
- **Link card image.** The subnt.dev link card is text only (see
  [`web/README.md`](../web/README.md)).

## Before the next proposal

- **Voice calibration.** Run one week of real Telegram traffic against
  [`telegram/docs/voice.md`](../telegram/docs/voice.md). Acceptance ran
  through the CLI only.

## Blocked

- **Phase 6**, the operator monitoring frontend, waits on PRD section 21
  questions 36 to 40.

## Standing debts

- **A dedicated service account.** Hermes and the Atlas jobs run as the
  `pi` user (recorded in [`decisions.md`](decisions.md)).
