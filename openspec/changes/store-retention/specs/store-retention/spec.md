## ADDED Requirements

### Requirement: Every table has a stated retention
Each component store SHALL have a tracked `retention.json` that names
every table of the store's schema with exactly one rule: kept forever,
current state, bounded by the component's own rule (with a text that says
where), or a limit in days on a named time column. The tables of a search
index SHALL NOT be listed. A policy file with any other rule, a limit
that is not a whole number above 0, or a name that is not a plain
identifier SHALL be refused.

#### Scenario: A new table without a rule
- **WHEN** a table is added to a schema and not to the store's
  `retention.json`
- **THEN** the test suite fails and names the table

#### Scenario: A rule for a table that is gone
- **WHEN** `retention.json` names a table that the schema does not have
- **THEN** the test suite fails and names the table

#### Scenario: A wrong rule
- **WHEN** a policy file gives a table a rule outside the four, a limit
  of 0 days, or a column name with a space or a quote
- **THEN** loading the file fails
- **AND** no row is deleted

### Requirement: Rows past a limit in days are deleted in the pass
The fleet reconcile pass and the live-data gate poll SHALL delete, as
their last step, the rows of each table whose rule is a limit in days and
whose time column is older than the limit. One step SHALL delete at most
20,000 rows of a table. Tables with any other rule SHALL NOT be touched
by the step.

#### Scenario: Old rows
- **WHEN** a table with a limit of 30 days holds rows of 45, 31, 29 and 2
  days
- **THEN** the pass deletes the first two and keeps the last two

#### Scenario: A backlog
- **WHEN** more rows than one batch are past the limit
- **THEN** one pass deletes one batch
- **AND** later passes delete the rest

#### Scenario: A table that is kept
- **WHEN** a table's rule is forever, state or the component's own rule
- **THEN** the step deletes none of its rows, however old

### Requirement: The newest row of a key outlives the limit
A limit in days that names a key column SHALL keep the newest row of each
value of that column, however old the row is. Branch-tip snapshots SHALL
be kept for 30 days and the newest per subnet; chain parameter readings
SHALL be kept for 90 days and the newest per parameter.

#### Scenario: A subnet whose repository went silent
- **WHEN** the newest branch-tip snapshot of a subnet is 60 days old
- **THEN** the pass keeps it
- **AND** the board still shows that subnet's last branch count

#### Scenario: A parameter that is no longer read
- **WHEN** the newest reading of a parameter is 200 days old
- **THEN** the poll keeps it

#### Scenario: No false change after pruning
- **WHEN** old readings of a parameter were pruned
- **AND** the next reading has the same value as the newest stored one
- **THEN** no parameter change is recorded

#### Scenario: A real change after pruning
- **WHEN** old readings of a parameter were pruned
- **AND** the next reading has a different value
- **THEN** one parameter change is recorded with the stored value as the
  previous one

### Requirement: Decision records are never pruned
The tables that record what Atlas concluded SHALL be kept forever: every
signal event, entry, outcome, adoption and verdict, every gate crossing
and gate state, every parameter change, every observed runtime upgrade,
every change range, the delivery ledger and every audit table.

#### Scenario: An old parameter change
- **WHEN** a parameter change is older than the limit of the readings it
  came from
- **THEN** the change record is still stored

### Requirement: A prune failure does not fail the pass
When the policy file cannot be loaded or the delete fails, the pass
SHALL record the failure where the store records its other failures,
SHALL delete nothing in that step, and SHALL end as it would have
without the step.

#### Scenario: A broken policy file in the fleet
- **WHEN** the fleet's `retention.json` holds a wrong rule
- **THEN** the reconcile pass ends with its other results
- **AND** the store holds one `prune-failed` audit row
- **AND** no row was deleted

#### Scenario: A broken policy file in live data
- **WHEN** the live-data `retention.json` is missing or holds a wrong
  rule
- **THEN** the store holds one `prune-failed` health event
- **AND** no row was deleted
