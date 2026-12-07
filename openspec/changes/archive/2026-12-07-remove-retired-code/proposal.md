# Proposal

## Why

Two retired pieces stayed in the tree. `subnt/` is the old subnt.dev
exporter: its timer is masked on the Pi since 2026-09-28, `web/` and
`sitedata/` replaced it, and its 99 tests still ran in every gate.
`triage/` is a working snapshot from August 2026 that nothing reads. Both
cost time and attention, and `subnt/` was the only reason for a
third-party Python package in CI (engineering audit 2026-12-07, items Q3,
D4, O5, task M3-2). The operator approved the removal on 2026-12-07.

## What Changes

- Remove `subnt/` (code, schema copy, units, tests) and the accepted spec
  `subnt-publish`.
- Remove `triage/`.
- Remove code with no caller: `knowledge/atlas_spec_sync.py`,
  `repotrack/scripts/install-repotrack-unit.sh`, two unused functions, and
  the briefing's stored-ranking reader that only the exporter used.
- `mining-triage`: the requirement that names the consumers of the stored
  ranking no longer names the exporter or the pulse briefing (the briefing
  dropped its mining section in change `telegram-alert-redesign`).
- CI no longer installs `jsonschema`. The README generator and the health
  watch drop their entries for the retired work.

Git history keeps every removed file.

## Capabilities

### Removed Capabilities
- `subnt-publish`: the capability is retired; its replacement is specified
  in `subnt-dev-site` and `site-data-publish`.

### Modified Capabilities
- `mining-triage`: one requirement replaced (the surfaces that read the
  stored ranking).

## Impact

- The Pi keeps its masked `atlas-subnt` units and the old store
  `var/subnt/subnt.db`. `tools/atlas_deploy.py plan` reports masked units
  as masked, not as drift, so no device step is needed.
- The test count drops by the exporter's suite and four tests that
  covered removed code.
