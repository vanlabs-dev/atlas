# Tasks

## 1. Health watch

- [x] 1.1 `Readers.show` runs `systemctl` with `TZ=UTC` and `LC_ALL=C`. Add the timer check: last trigger from `LastTriggerUSec`, first-look fallback in `meta`, one check per timer, limits from `health.timers`. Test stale, recovery, short stop, unreadable, two timers. Verify: `python3 -m unittest discover -s telegram/tests` passes.
- [x] 1.2 Add the grounding check over `var/grounding/state.json` (`last_success`). Test stale, recovery, quiet runs, missing and malformed file. Verify: tests pass.
- [x] 1.3 Add page and recovery templates for both; extend the template scrub test. Verify: tests pass.
- [x] 1.4 Add the test that every repo timer is watched or a named exception. Verify: the test fails when a timer file is added without either.
- [x] 1.5 Update `telegram/README.md` (health watch section). Verify: `python3 tools/readme_sync.py --check` passes.

## 2. Pi rollout (each step needs the operator's yes)

- [x] 2.1 On the Pi, `systemctl --user list-timers 'atlas-*'`: confirm each watched timer is active. Then `python3 tools/atlas_deploy.py apply`. Verify: the next `health` run prints a `timer:` entry per watched timer with no reason, and `grounding` with no reason.
- [x] 2.2 Add a `docs/decisions.md` entry and record M1-4 done in the audit tracker. Verify: entry committed.
