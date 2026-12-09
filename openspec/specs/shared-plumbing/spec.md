# shared-plumbing Specification

## Purpose
Defines what the shared modules in `common/` do for every component:
how a store is opened and its schema changed, how read-only consumers
open it, the order env values are read in, how secrets are stripped,
and how a state file is replaced.

## Requirements

### Requirement: Every component store opens through one opener
Each component store (repository tracking, knowledge, live data, Telegram
and fleet) SHALL be opened for writing through the shared opener in
`common/atlas_store.py`. The opener SHALL create the file and its
directory, request write-ahead logging, and set a lock wait of 10
seconds. A store that cannot be switched to write-ahead logging SHALL
still open, and the opener SHALL report the fact on stderr.

#### Scenario: A new store
- **WHEN** a component opens a store that does not exist
- **THEN** the file and its directory are created
- **AND** the store is in write-ahead mode with a 10 second lock wait

#### Scenario: A store from before this change
- **WHEN** a component opens a store that is in rollback-journal mode
- **THEN** the store is switched to write-ahead mode
- **AND** every row it held is still there

#### Scenario: A reader during a write
- **WHEN** one process holds an open write transaction on a store
- **THEN** a read-only connection reads the last committed rows without
  an error and without a wait

#### Scenario: The switch is blocked
- **WHEN** another connection holds a transaction for longer than the
  lock wait while a store in rollback-journal mode is opened
- **THEN** the store opens in its old mode
- **AND** one line on stderr names the store
- **AND** the next open switches it

### Requirement: Schema changes run once and are counted
A change to a store that already exists SHALL be a numbered migration.
The opener SHALL run each migration whose number is above the store's
`PRAGMA user_version`, in order, inside one transaction, and SHALL set
`user_version` to the number of the last one. A migration that fails
SHALL leave the store and its `user_version` as they were. The first
migration of each component SHALL be safe on a store that already holds
its columns.

#### Scenario: A migration runs once
- **WHEN** a store is opened twice with the same migration list
- **THEN** each migration runs on the first open only

#### Scenario: Two processes open at the same time
- **WHEN** two processes open a store that has a migration to run
- **THEN** the migration runs in one of them
- **AND** both processes open the store

#### Scenario: A migration fails
- **WHEN** a migration raises
- **THEN** the open raises
- **AND** the store holds none of that migration's changes
- **AND** `user_version` is unchanged

#### Scenario: A store that already holds the columns
- **WHEN** a store with `user_version` 0 and every current column is
  opened
- **THEN** no column is added twice
- **AND** `user_version` is the number of migrations

### Requirement: Read-only consumers cannot write
A component that reads another component's store SHALL open it through
the shared read-only opener. A write through that connection SHALL fail,
and opening a store that does not exist SHALL NOT create it.

#### Scenario: A write is refused
- **WHEN** a statement that writes runs on a read-only connection
- **THEN** it fails and the store is unchanged

#### Scenario: A missing store
- **WHEN** a read-only open names a file that does not exist
- **THEN** the open or its first statement fails
- **AND** no file is created

### Requirement: Env values are read in one order
A component that reads a credential SHALL look in its env files first,
in their configured order, and in the process environment last. The
reader SHALL accept `NAME=value`, `export NAME=value`, one pair of
matching quotes around the value, blank lines and `#` comments. It SHALL
read a regular file only, and a regular file that cannot be read SHALL
be an error.

#### Scenario: The file wins
- **WHEN** a name is set in an env file and in the process environment
- **THEN** the value from the file is used

#### Scenario: The environment is the fallback
- **WHEN** a name is absent from every env file and set in the process
  environment
- **THEN** the value from the process environment is used

#### Scenario: A path that is not a regular file
- **WHEN** the env path is a device, a directory or absent
- **THEN** the reader returns no value and opens nothing

#### Scenario: A file that cannot be read
- **WHEN** the env path is a regular file the process may not read
- **THEN** the reader raises the permission error

### Requirement: Secrets are stripped the same way everywhere
A process SHALL hold one list of registered secret values. Every
component's redaction SHALL replace each registered value, and each
secret shape the shared pattern rules know, with the marker `[REDACTED]`.
A value of fewer than 8 characters SHALL NOT be registered. A structure
SHALL be redacted inside its strings before it is serialized.

#### Scenario: A value registered by one component
- **WHEN** one component registers a value
- **AND** another component in the same process redacts text that holds
  the value
- **THEN** the text holds `[REDACTED]` in its place

#### Scenario: The send check knows every registered value
- **WHEN** a value is registered by any component in the process
- **AND** a Telegram message holds the value
- **THEN** the message is refused

#### Scenario: A secret shape that nobody registered
- **WHEN** text holds a token in a known shape
- **THEN** redaction replaces it with `[REDACTED]`

#### Scenario: A structure
- **WHEN** a dict or list holds a registered value inside a string
- **THEN** the redacted structure holds `[REDACTED]` there
- **AND** its other values are unchanged

### Requirement: A state file is replaced whole
A component that rewrites a state or page file through the shared writer
SHALL write a temporary file beside it and move it into place, so a
reader sees the old file or the new one. A file written as private SHALL
be readable and writable by its owner only.

#### Scenario: A rewrite
- **WHEN** a file is written twice
- **THEN** it holds the second text
- **AND** no temporary file remains

#### Scenario: A private file
- **WHEN** a file is written as private
- **THEN** its mode is 0600
