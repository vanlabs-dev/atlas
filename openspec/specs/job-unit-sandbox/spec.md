# job-unit-sandbox Specification

## Purpose
Defines the systemd sandbox settings of the first three Atlas job
units, and the rule that no unit sets a memory limit while the device
cannot enforce one.

## Requirements

### Requirement: The first three job units run sandboxed
The units `atlas-sitedata.service`, `atlas-poll-chain-head.service` and
`atlas-alerts.service` SHALL set `NoNewPrivileges=yes` and
`PrivateTmp=yes`.

#### Scenario: A job starts a setuid program
- **WHEN** a process of one of the three jobs runs a setuid program
- **THEN** the program gets no added privileges

#### Scenario: A job writes a temporary file
- **WHEN** a process of one of the three jobs writes to `/tmp`
- **THEN** the file is not in the `/tmp` other processes see
- **AND** the file is removed when the job ends

#### Scenario: A setting is removed from a unit
- **WHEN** one of the three units lacks one of the two settings
- **THEN** the test suite fails and names the unit and the setting

### Requirement: A unit carries no limit the device cannot enforce
While the device boots with the memory controller off, no Atlas unit
SHALL set `MemoryMax`, `MemoryHigh` or `MemorySwapMax`.

#### Scenario: A memory limit is added to a unit
- **WHEN** a unit file sets a memory limit
- **THEN** the test suite fails and names the unit
