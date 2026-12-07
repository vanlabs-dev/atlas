# mcp-server-base Specification

## Purpose
Defines what the four Atlas MCP servers (`atlas-kb`, `atlas-repo`,
`atlas-live`, `atlas-fleet`) do the same way through one shared
implementation: the stdio protocol, the error shape, the call log and
the bounded file read.

## Requirements

### Requirement: One protocol implementation serves every Atlas MCP server
The servers `atlas-kb`, `atlas-repo`, `atlas-live` and `atlas-fleet`
SHALL answer the MCP stdio protocol through one shared implementation.
It SHALL read one JSON-RPC message per line, answer `initialize` with the
server's name and version and the requested protocol version when that
version is supported, answer `ping` and `tools/list`, run `tools/call`,
give no answer to a notification, and keep reading after a line it
cannot parse.

#### Scenario: Handshake
- **WHEN** a client sends `initialize` with a supported protocol version
- **THEN** the answer carries that version and the server's own name and
  version

#### Scenario: An unsupported version
- **WHEN** a client sends `initialize` with a version the servers do not
  know
- **THEN** the answer carries the servers' current protocol version

#### Scenario: A line that is not JSON
- **WHEN** a line cannot be parsed
- **THEN** the server answers with a parse error
- **AND** it answers the next valid request

#### Scenario: A call without a tool name
- **WHEN** `tools/call` has no name or its arguments are not an object
- **THEN** the server answers with an invalid-params error and runs no
  tool

### Requirement: Tool errors have one shape and a redacted message
A tool that fails SHALL return an error with a category, the server's
name as component, a retry flag, a message and a correlation id, and the
tool result SHALL be marked as an error. The message SHALL be redacted
before it is returned.

#### Scenario: A failing tool
- **WHEN** a tool cannot answer
- **THEN** the result is marked as an error
- **AND** its payload holds category, component, retry_safe, message and
  correlation_id

#### Scenario: A secret in an error message
- **WHEN** an error message holds text in a secret shape
- **THEN** the returned message holds `[REDACTED]` in its place

### Requirement: Every tool call is logged, redacted before it is capped
Each server SHALL append one line per tool call to its call log with the
time, the tool, the arguments and the outcome. Each argument SHALL be
redacted first and capped at 120 characters second. A log above 5 MiB
SHALL be rotated to one older file. A failure to write the log SHALL NOT
fail the tool call.

#### Scenario: A secret near the cap
- **WHEN** an argument holds a secret that starts before character 120
  and ends after it
- **THEN** the logged argument holds no part of the secret

#### Scenario: The log cannot be written
- **WHEN** the call log's directory cannot be created
- **THEN** the tool call still returns its result

### Requirement: A file tool reads a bounded part of a file
`repo_file` and `fleet_file` SHALL read at most 2 MiB of a file. For a
larger file they SHALL return the lines that end inside the limit, mark
the result as truncated, and say in the note that the line count covers
only the part that was read.

#### Scenario: A file inside the limit
- **WHEN** the file is not larger than the limit
- **THEN** the result is not marked as truncated
- **AND** `total_lines` is the file's line count

#### Scenario: A file over the limit
- **WHEN** the file is larger than the limit
- **THEN** the result is marked as truncated
- **AND** the content ends at a whole line
- **AND** the note says the line count is partial

### Requirement: The shared implementation cannot reach out
The shared implementation SHALL import no module that can start a
process, open a network connection or open a database. A test SHALL pin
its imports, and each server's import test SHALL name it.

#### Scenario: A new import in the base
- **WHEN** the shared implementation gains an import outside its pinned
  list
- **THEN** the test suite fails
