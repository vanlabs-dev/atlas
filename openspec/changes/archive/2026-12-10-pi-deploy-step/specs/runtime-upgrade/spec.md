# Spec Delta

## ADDED Requirements

### Requirement: Updated report names unit drift

After its pull, the job SHALL compare each repo unit file with its installed
copy, as the deploy plan does. When any differs or is missing, the `updated`
report SHALL name those units and SHALL say to run the deploy plan. The job
SHALL NOT install units itself. A failed comparison SHALL NOT change the
upgrade outcome.

#### Scenario: Pull changes a timer
- **WHEN** an upgrade's pull brings a changed `atlas-probe.timer`
- **THEN** the `updated` report names `atlas-probe.timer` as not installed
  and points to the deploy plan, and the installed timer is unchanged

#### Scenario: No drift
- **WHEN** every installed unit equals its repo file after the pull
- **THEN** the `updated` report carries no unit line
