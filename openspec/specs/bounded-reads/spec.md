# bounded-reads Specification

## Purpose
Defines the size limits on what Atlas reads from a source it does not
control (git output of a fleet clone, a clone file, an HTTP reply) and
what a reader does when a source is over its limit.

## Requirements

### Requirement: A git command on a fleet clone returns bounded output
Every git command the fleet runs SHALL return at most 64 MiB of output.
When a command writes more, the fleet SHALL stop the command and treat
the call as failed. It SHALL NOT use a part of the output.

#### Scenario: Output inside the limit
- **WHEN** a git command writes less than the limit
- **THEN** the caller gets the whole output and the command's exit code

#### Scenario: Output over the limit
- **WHEN** a git command writes more than the limit
- **THEN** the command is stopped
- **AND** the call returns a failure with no output

#### Scenario: An oversized diff in a change range
- **WHEN** the diff of a range is over the limit
- **THEN** the extraction of that range fails
- **AND** no added line of that range is recorded

### Requirement: The fleet reads a bounded part of a clone file
The epoch seed SHALL NOT read a manifest over 1 MiB, and SHALL report
how many manifests it skipped for that reason. The emission scan SHALL
NOT read a file over its configured size limit.

#### Scenario: An oversized manifest
- **WHEN** a clone holds a manifest over the limit
- **THEN** the seed records no adoption from it
- **AND** the seed result counts one oversized manifest

#### Scenario: An oversized file on the emission scan surface
- **WHEN** a file on the scan surface is over the configured limit
- **THEN** the scan records no route from it

### Requirement: An HTTP reply is read up to a limit
A reader SHALL refuse a reply body over its limit: 32 MiB for a
live-data provider or RPC reply, 1 MiB for a GitHub repository record,
8 MiB for a site store reply. A refused reply SHALL fail the read. A
refused provider reply SHALL NOT be asked for again in the same call. A
refused RPC reply SHALL move the call to the next endpoint. The body of
an HTTP error reply SHALL be cut at 64 KiB.

#### Scenario: A provider reply over the limit
- **WHEN** a provider answers with a body over the limit
- **THEN** the read fails with an error that names the limit
- **AND** the request is sent once

#### Scenario: An RPC reply over the limit
- **WHEN** an RPC endpoint answers with a body over the limit
- **THEN** the next endpoint is asked once
- **AND** the call fails when every endpoint does the same

#### Scenario: A repository record over the limit
- **WHEN** the GitHub API answers with a body over the limit
- **THEN** the identity check fails

#### Scenario: A site store reply over the limit
- **WHEN** the site store answers with a body over the limit
- **THEN** the publish fails and no board is uploaded

### Requirement: A Telegram reply is cut, not refused
The Telegram sender SHALL read at most 1 MiB of a Bot API reply and
SHALL decide delivery from the HTTP status. A long reply SHALL NOT make
the sender post the message again.

#### Scenario: A long reply to an accepted message
- **WHEN** the Bot API accepts a message and its reply is over the limit
- **THEN** the message counts as delivered
- **AND** it is not queued for a retry
