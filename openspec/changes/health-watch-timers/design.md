# Design

## Context

`telegram/atlas_health.py` runs every 5 minutes from `atlas-health.timer`.
Each check returns a reason or nothing; `evaluate` keeps one outage row
per check, pages once and sends one recovery note. Checks read the system
through `Readers`, which the tests replace.

## Decisions

### 1. The timer's last trigger is the liveness signal

`systemctl --user show <timer> -p LastTriggerUSec` gives the last time the
timer started its service. A stopped, masked or missing timer stops
moving that time, so one rule covers every way a job stops being started:
the last trigger is older than the limit.

Alternatives rejected:

- A heartbeat file written by each job. It changes seven components and
  cannot see a job that never starts.
- The mtime of `var/upgrade/state.json`. The upgrade job writes the file
  only when its state changes; a healthy idle job leaves it untouched for
  days.
- `ActiveState` of the timer. It pages during a short planned stop (the
  operator stops `atlas-upgrade.timer` for a corpus ingest).

The watch runs `systemctl` with `TZ=UTC` and `LC_ALL=C`, so the time
prints as `Mon 2026-12-07 00:10:02 UTC` on every systemd version. A value
that does not parse counts as "no trigger seen".

### 2. No trigger seen: measure from the first look

A timer that never fired, is not installed, or gives no answer has no
last trigger. The watch then measures from the first time it looked at
that timer (kept in `meta`). A fresh deploy is not paged at once, and a
timer that stays unreadable pages after the limit: the check fails
closed.

### 3. One outage per timer

Each timer is its own check (`timer:<unit>`), so a second timer that
stops during an outage still pages. The page names the timer and the
command that lists the timers. If the user manager stops, the health
watch stops too; nothing in this change watches the watcher.

### 4. The watched set is a default in code

`DEFAULTS["timers"]` maps each timer to its limit in hours. The Pi can
override it in `health.timers` in `telegram/config.json`. Left out, each
with a reason next to the default:

- `atlas-health.timer`: the watch cannot watch itself.
- `atlas-alerts.timer`: the scan heartbeat already pages a stopped scan.
- `atlas-subnt.timer`: retired and masked on the Pi.
- `atlas-backup.timer`: not installed (audit WP11). Add it with a
  30-hour limit when the backup is installed.

### 5. Grounding: last success, not last run

`var/grounding/state.json` holds `last_success`, which the job sets on a
quiet run and on a completed run, and does not set when a gate stops the
run. A stalled job therefore shows as an old `last_success` while its
timer still fires. A missing or unreadable file is treated like a timer
with no trigger seen (decision 2).

The job already pages each new gate failure once. The stall page can
follow it 3 hours later for the same cause. That is accepted: the stall
page says the failure did not clear, and it brings the recovery note the
job's own report lacks.

## Risks

- A timer that is not active on the Pi pages once after the deploy. That
  is a true finding; the deploy step lists the timers first.
- A long upgrade holds the shared lock, so the grounding job can miss
  runs. More than 3 hours without a grounding success then pages. That
  is rare and also true.
