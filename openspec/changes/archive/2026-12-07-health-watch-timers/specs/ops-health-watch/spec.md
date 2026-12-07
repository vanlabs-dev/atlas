# Spec Delta

## ADDED Requirements

### Requirement: Stopped timer pages once

The health watch SHALL read, for each watched Atlas timer, the last time
the timer started its job. When that time is older than the timer's
configured limit (default 3 hours), the watch SHALL page once for that
timer and SHALL send one recovery note when the timer fires again. The
page SHALL name the timer and give a command that lists the timers.

When the watch cannot read a last start time for a timer, it SHALL
measure from the first time it looked at that timer.

Every timer unit in the repository SHALL be watched or SHALL be named as
an exception with its reason.

#### Scenario: Timer stops firing
- **WHEN** `atlas-fleet.timer` last fired more than 3 hours ago
- **THEN** exactly one page names `atlas-fleet.timer`, and later checks
  send nothing more while it stays stopped

#### Scenario: Timer fires again
- **WHEN** a paged timer fires again
- **THEN** one recovery note is sent, and a later stop pages again

#### Scenario: Short planned stop
- **WHEN** the operator stops a timer for 20 minutes and starts it again
- **THEN** nothing is paged

#### Scenario: Timer cannot be read
- **WHEN** a watched timer is not installed or systemd gives no answer
- **THEN** nothing is paged at first, and one page is sent when that has
  lasted longer than the limit

#### Scenario: Two timers stop
- **WHEN** a second timer stops while the first is still stopped
- **THEN** the second timer gets its own page

### Requirement: Stalled grounding job pages once

The health watch SHALL read the time of the grounding job's last
successful run from the job's state file. When no run has succeeded for
longer than a configured limit (default 3 hours), the watch SHALL page
once and SHALL send one recovery note when a run succeeds again. A
missing or unreadable state file SHALL be treated as no success since the
watch first looked.

#### Scenario: Runs keep stopping at a gate
- **WHEN** the grounding timer fires every hour and each run stops at a
  gate for more than 3 hours
- **THEN** one page says `GROUNDING.md` is not being refreshed

#### Scenario: A run succeeds again
- **WHEN** a grounding run succeeds after the page
- **THEN** one recovery note is sent

#### Scenario: Quiet runs
- **WHEN** nothing changed on chain and each run records a quiet success
- **THEN** nothing is paged
