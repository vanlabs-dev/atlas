# Proposal

## Why

The health watch pages when the gateway, the alert scan, the LLM or a
failed unit needs attention. It does not see a job that stops being
started. A timer that is stopped, masked or lost after a deploy raises no
failure, so `OnFailure=` never fires and nothing pages. The grounding job
also ends with exit status 0 after a handled failure. It reports each new
failure once, then stays silent, and readers of `GROUNDING.md` find out
only when the file looks old (engineering audit 2026-12-07, item O1, task
M1-4).

## What Changes

- The health watch reads when each Atlas timer last started its job. When
  a timer has not fired for longer than its limit (default 3 hours for
  the 30-minute and hourly jobs), the watch pages once and sends one
  recovery note when the timer fires again. The limit is per timer, so a
  short maintenance stop does not page.
- The health watch reads the grounding job's last successful run from
  `var/grounding/state.json`. When no run has succeeded for longer than
  the limit (default 3 hours), it pages once and sends one recovery note.
- A test fails when a timer in the repo is neither watched nor named as
  an exception, so a new job cannot be left out.

Not changed: the upgrade job and the site publisher. The upgrade job
reports its own waits and blocks; the publisher ends with a failure
status, which the unit-failure notifier pages. Both are covered here by
their timers.

## Capabilities

### Modified Capabilities
- `ops-health-watch`: two new requirements (stopped timers, stalled
  grounding job).

## Impact

- `telegram/atlas_health.py`, `telegram/tests/test_health.py`,
  `telegram/README.md`.
- New pages on the operator's phone: at most one per stopped timer and
  one for a stalled grounding job, each with one recovery note.
- Takes effect on the Pi at the next deploy. No unit file changes.
