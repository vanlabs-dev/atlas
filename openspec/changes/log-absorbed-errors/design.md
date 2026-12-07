# Design

## Decisions

### D1. Log, do not narrow

The handlers stay as wide as they were. Each wraps a call into another
component (live data, the notifier's config) whose failures the fleet
cannot list in full, and the contract of each path is that it never
stops the pass. Narrowing them would turn an unlisted error into a
failed pass, which is a behaviour change and not this task.

### D2. One line on stderr

The fleet pass runs under systemd, so stderr goes to the journal with
the unit name and the time. The fleet already writes its notes there
(`atlas_fleet_mining: ...`). A row in the store was rejected: none of
the four paths holds a connection to the fleet store.

### D3. The line is redacted

An error from live data can carry a URL or a header value. The line
goes through `atlas_secrets.redact` (registered values, then the shared
patterns) and is cut at 300 characters. `describe` lives in
`common/atlas_secrets.py` so the next caller does not write its own.

### D4. No alert

A line in the journal is the smallest step that makes the failure
visible. The health watch does not read it. If one of these reads
matters enough to page, that is a health check of its own.

## Not in scope

Five other handlers bind no exception but record the failure: a count
in the pass summary (`atlas_fleet_metrics` scan and activity,
`atlas_fleet_signals` backfill), a reason on the row (`combine-failed`),
or an `unjudged` verdict. They lose the error text, not the fact.
