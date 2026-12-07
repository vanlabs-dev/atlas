# Proposal

## Why

Two files held too much to read or review as one unit:
`livedata/atlas_live.py` (5,005 lines) and `telegram/atlas_telegram.py`
(3,921 lines). Each mixed plumbing, pure functions and the code that
talks to the network. A reader who wanted the SCALE decoders or the text
of one alert had to find them between the HTTP layer and the CLI
(engineering audit 2026-12-07, item A2, task M2-4).

## What Changes

- `livedata/atlas_live.py` keeps the HTTP and RPC calls, the operation
  runner, the chain readers, the watch passes and the CLI (2,695 lines).
  Four new modules hold the rest:
  - `atlas_live_base.py`: errors, secrets, config, the store and its
    schema, audit and health records, the quota ledger.
  - `atlas_live_postprocess.py`: pinned-schema validation and the
    per-operation post-processors.
  - `atlas_live_codec.py`: the declared reads, storage-key derivation
    and the SCALE decoders.
  - `atlas_live_gate.py`: demand shares, the sides ledger and the panel
    snapshot.
- `telegram/atlas_telegram.py` keeps config, the store, the scrubber,
  the transport, the event adapters, delivery, the retry queue and the
  CLI (2,208 lines). Three new modules hold the rest:
  - `atlas_telegram_base.py`: paths, the store schema, classification
    constants, statuses and tiers, errors, redaction.
  - `atlas_telegram_render.py`: the `Message` type, layout, reading
    formats, labels, links and severity.
  - `atlas_telegram_messages.py`: the text of each alert class.
- The code is moved unchanged. `atlas_live` and `atlas_telegram` import
  every moved name back, so every caller and every test works as before.
  No test is edited.
- A test fails when any source file passes 3,000 lines.

Not changed: what any function does, the files the systemd units run,
the MCP servers, and the fleet (no fleet file is over the limit; the
largest is 2,627 lines).

## Capabilities

### New Capabilities
- `source-file-size`: the size limit on a source file, and the rules a
  split follows.

## Impact

- New: four modules in `livedata/`, three in `telegram/`, a
  `test_split_modules.py` in each, and `tools/tests/test_module_size.py`.
- Changed: `livedata/atlas_live.py`, `telegram/atlas_telegram.py`, the
  two component READMEs, `docs/runtime-upgrade.md`, `docs/decisions.md`.
- The runtime upgrade job: its scope gate already denies `livedata/**`,
  so the new files are outside the job's edit scope as the old one was.
- The Pi: no config change. The next deploy brings the new files in.
