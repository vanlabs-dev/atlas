# Proposal

## Why

The four MCP servers (`atlas-kb`, `atlas-repo`, `atlas-live`,
`atlas-fleet`) each carried a copy of the same 150 lines: the JSON-RPC
loop, the protocol handshake, the error shape, the call log and its
redaction. The copies had started to drift: only the live-data server
redacted an error message. A fix to the protocol or the call log had to
be made four times. The two file tools also read a whole file into
memory before they cut it to 400 lines, so one very large file in a
third-party repository could exhaust memory on an 8 GB device
(engineering audit 2026-12-07, items Q1 and P4, task M2-3).

## What Changes

- `common/atlas_mcp.py` holds the framing, the handshake, the error
  shape, the call log and a bounded file read. Each server keeps its tool
  table and the function that runs a tool call.
- Every server's error message is redacted by the shared rules. The
  live-data server keeps its own redaction, which also knows its
  registered keys.
- `repo_file` and `fleet_file` read at most 2 MiB of a file. A larger
  file is cut at the last whole line, and the result says so
  (`truncated: true` and a sentence in `note`).
- The servers import `atlas_mcp` in place of `atlas_redact`. Their
  import lists in the tests shrink to match, the fleet server gets the
  import test it did not have, and a new test pins the imports of the
  base itself.

Not changed: tool names, tool schemas, result shapes (one new field on
the two file tools), protocol versions, the call log's file, format and
size cap. `inventory/atlas_redact.py` stays where it is.

## Capabilities

### New Capabilities
- `mcp-server-base`: what every Atlas MCP server does the same way.

## Impact

- New: `common/atlas_mcp.py`, `common/tests/test_mcp.py`.
- Changed: `knowledge/atlas_kb_server.py`,
  `repotrack/atlas_repo_server.py`, `livedata/atlas_live_server.py`,
  `fleet/atlas_fleet_server.py` (526 lines removed, 76 added), and the
  import-list assertions in three server test files.
- The Pi: the gateway restart of a deploy starts the servers from the new
  files. No config changes.
