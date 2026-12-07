## ADDED Requirements

### Requirement: A fail-soft read names the error it absorbs
When the price snapshot read, the resolution of the live-data store
path, or the read of the notifier's tier registry fails with an error,
the fleet SHALL write one line to stderr that names what was not read
and the type of the error. The line SHALL be redacted. The read SHALL
still return its fallback, and the pass SHALL go on.

#### Scenario: The price snapshot read raises
- **WHEN** the live-data layer raises during the price snapshot read
- **THEN** the fetcher returns no snapshot
- **AND** stderr holds one line with the error type and no secret value

#### Scenario: The notifier config does not parse
- **WHEN** the notifier's config file is not valid JSON
- **THEN** the tier registry is empty
- **AND** stderr holds one line with the error type

#### Scenario: The read works
- **WHEN** the notifier's config file is read
- **THEN** nothing is written to stderr
