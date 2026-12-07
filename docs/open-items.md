# Open items

Carried over from the old README when it was rewritten on 2026-10-30. These
were last confirmed between 2026-09-24 and 2026-10-22. Check each before
acting on it.

## Operator steps

- **Hermes script cleanup.** After the first real runtime upgrade, delete
  `atlas_live_spec.py` from the Hermes scripts directory (task 7.4 of the
  runtime upgrade).
- **Reader wrapper leftovers.** The Hermes MCP entries start the repo
  servers directly since 2026-12-07 (change `pi-deploy-step`). The retired
  wrapper's files are still on the Pi: move
  `~/.local/lib/atlas-maintenance-control` aside and remove
  `~/.config/atlas-maintenance/readers.json` and
  `~/.local/state/atlas-readers/` (task 4.3 of that change).

## Before the next proposal

- **Voice calibration.** Run one week of real Telegram traffic against
  [`telegram/docs/voice.md`](../telegram/docs/voice.md). Acceptance ran
  through the CLI only.

## Blocked

- **Phase 6**, the operator monitoring frontend, waits on PRD section 21
  questions 36 to 40.

## Standing debts

Recorded in [`decisions.md`](decisions.md): backup restore test, a dedicated
service account, a service unit for boot persistence (which also gates the
deferred service-failure alerts), and the PRD section 21 Q19 gating decision.
