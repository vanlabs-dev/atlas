# Design

## Decisions

### D1. The base is functions, not a class to inherit

A server calls `atlas_mcp.handle_message(name, version, tools, call,
message)` and `atlas_mcp.serve(handle, stdin, stdout)`. `call` is the
server's own `handle_tool_call` with its store and call log bound. The
servers keep `handle_tool_call`, `handle_message`, `serve`,
`structured_error`, `AuditLog` and `audit_params` as names, because
tests and the audit-redaction check use them.

Alternative: a base class with tool methods. Rejected: the servers'
dispatch functions validate arguments in their own ways, and rewriting
them is the business logic this task must not touch.

### D2. The base cannot reach out

The servers are read-only by construction: tests pin the modules each
may import. A shared module they all load would be a hole in that if it
could import anything. `common/tests/test_mcp.py` pins the base to
`json`, `os`, `sys`, `secrets`, `typing`, `atlas_redact` and
`atlas_time`, and pins `atlas_time` to `datetime`.

The base does not use `common/atlas_secrets.py` or
`common/atlas_store.py`: the first loads the inventory rules lazily
through `sys.path`, the second imports `urllib.request`. It imports
`inventory/atlas_redact.py` directly, as the servers did.

### D3. Error messages are redacted everywhere

`structured_error` passes the message through the shared pattern rules.
A message can quote a tool argument or an upstream error. The live-data
server passes `al.redact`, which strips its registered keys first and
then applies the same rules, as before.

### D4. A file tool reads at most 2 MiB

The indexers skip a file above 512 KiB, so every path a search returns
is read whole with room to spare. A larger file is read up to the limit
and cut at the last whole line. `total_lines` then counts the part that
was read; `truncated` and the note say so, so the agent does not cite a
line count as the file's length.

Alternative: refuse a large file. Rejected: its first 2 MiB is still
useful evidence, and the refusal would be new behaviour for files the
tool serves today.

## Risks

- **A protocol regression reaches all four servers at once.** The
  servers' own suites still run each server over real pipes, and the
  base has direct tests for every branch of the handshake.
- **Rollback.** `git revert`; nothing is stored differently.
