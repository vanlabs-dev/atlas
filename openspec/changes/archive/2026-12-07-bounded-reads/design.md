# Design

## Decisions

### D1. Refuse, do not cut

`read_body`, `read_text` and `run_capped` raise `TooLarge`. A cut diff
would hide added lines from the signal extraction, and a cut JSON reply
does not parse. Each caller maps the error to the failure it already
has: a failed git call, a skipped file, a failed read, a failed publish.

One exception, D5.

### D2. The limit on git output is in `_run_git`

Every fleet reader (`atlas_fleet_signals`, `atlas_fleet_metrics`,
`atlas_fleet_orgrepos`, the clone executor) calls git through
`atlas_fleet._run_git`, so one limit covers them all, and a new caller
cannot forget it. The limit is a parameter with a default of 64 MiB.

The largest real output on the device is a full `git log` of the
biggest clone: 0.8 MiB (117 clones, 11,787 commits, measured
2026-12-07). 64 MiB is about 670,000 commits of that format. A tree
listing that large means more than 500,000 files, which is over the
clone cap of 50,000 in any case; the slot is then held as unreachable
with backoff.

`run_capped` reads both pipes in threads and keeps at most the limit.
When a pipe passes it, the process is killed. The call returns
`(125, "", "output over N bytes")`. Output is decoded as before: UTF-8
with replacement, line ends as `subprocess.run(text=True)` gives them.

Alternative: write the output to a temporary file. Rejected: it moves
the problem from memory to the disk, which has its own floor.

Alternative: stream `git log` line by line. Rejected for this task: it
changes five callers' contracts and their injected fakes, and the limit
already bounds the memory.

### D3. An oversized manifest is skipped and counted

A manifest over 1 MiB is not a dependency list a person maintains. The
seed skips it, as it skips a file it cannot open, and reports the count
in `oversize_manifests`. Dependencies added later still arrive through
the diff path.

### D4. HTTP limits are constants beside each reader

| Reader | Limit | Over the limit |
|---|---|---|
| live-data provider reply | 32 MiB | read fails, no retry |
| live-data RPC reply | 32 MiB | next endpoint, then the call fails |
| GitHub repository record | 1 MiB | identity check fails |
| site store reply | 8 MiB | publish fails, store unchanged |
| any error reply | 64 KiB | cut (diagnosis only) |

The largest provider reply in the device's cache is 0.26 MiB (138
cached replies, measured 2026-12-07). The largest RPC reply Atlas asks
for is the runtime metadata. The same request gets the same reply, so an
oversized provider reply is not retried, and an oversized RPC reply
moves to the next endpoint without a second attempt on the first.

Alternative: config keys. Rejected: no operator need, and a limit that
config can remove is not a bound.

### D5. The Telegram reply is cut

The sender decides delivery from the HTTP status. If an oversized reply
raised, the event would go to the retry queue and the alert would be
posted twice. The reply is read up to 1 MiB; a real reply is under
4 KiB. A cut reply loses only the message id.

## Risks

- **A legitimate source over a limit.** The git limit is 80 times the
  largest output seen, and the provider limit is over 100 times the
  largest cached reply. A breach fails closed and is visible: a failed
  range, a failed read in the health record, a failed publish.
- **Rollback.** `git revert`; nothing is stored differently.
