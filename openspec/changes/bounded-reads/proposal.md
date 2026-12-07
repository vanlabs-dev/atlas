# Proposal

## Why

Several readers took in a source whole, with no limit on its size. The
fleet captured all of a `git log` or `git diff` of a third-party
repository, and the epoch seed read a whole manifest. The live-data
layer, the repository tracker, the site publisher and the Telegram
sender read a whole HTTP reply. One very large file, diff or reply could
exhaust memory on the device and take the other jobs down with it
(engineering audit 2026-12-07, item P4, task M2-6). The file tools of
the MCP servers got their limit in change `mcp-server-base`.

## What Changes

- `common/atlas_bounds.py` holds three reads with a limit: an HTTP body,
  a text file, and the output of a command. Each raises `TooLarge` when
  the source has more. None returns a cut result.
- Every git command the fleet runs on a clone returns at most 64 MiB of
  output. Past that, git is stopped and the call fails with exit code
  125, the way a timeout fails with 124. Callers already treat a failed
  git call as a failed read.
- The epoch seed skips a manifest over 1 MiB and counts it
  (`oversize_manifests` in the seed summary).
- The emission scan reads a file through the same limit it already
  checked (`max_file_bytes`), so the check and the read are one step.
- A provider or RPC reply over 32 MiB fails the read with no retry of
  the same request. A GitHub repository record over 1 MiB fails the
  identity check. A site store reply over 8 MiB fails the publish.
- A Telegram Bot API reply is cut at 1 MiB, not refused: the HTTP status
  already says if the message was accepted.
- An HTTP error reply is kept for diagnosis only and is cut at 64 KiB.

Not changed: what any reader does with a source inside its limit, the
clone size caps, the indexers (they check a file's size before they read
it), `fleet/atlas_fleet_orgrepos.py` (it already has a 4 MiB limit), and
the repository tracker's git calls (one trusted upstream).

## Capabilities

### New Capabilities
- `bounded-reads`: the size limits on what Atlas reads from outside.

## Impact

- New: `common/atlas_bounds.py`, `common/tests/test_bounds.py`, and a
  `test_bounded_reads.py` in `fleet/`, `livedata/` and `repotrack/`.
- Changed: `fleet/atlas_fleet.py` (`_run_git`),
  `fleet/atlas_fleet_signals.py`, `fleet/atlas_fleet_metrics.py`,
  `livedata/atlas_live.py`, `repotrack/atlas_repo.py`,
  `sitedata/atlas_sitedata.py`, `telegram/atlas_telegram.py`, and two
  existing test files that gain cases.
- The Pi: no config change. The next deploy brings the limits in.
