# Design

## Decisions

### D1. Which three units

The audit named the site publisher, the notifier and live data.

- `atlas-sitedata`: reads the stores, uploads four boards. No child
  process.
- `atlas-poll-chain-head`: one RPC read, one store write. No child
  process.
- `atlas-alerts`: the gate poll and the alert scan. It handles the most
  data from outside, and it starts the `claude` CLI for the rewrite, so
  it gains the most. If the sandbox breaks the rewrite, the alert still
  goes out with its template text and the status report counts the
  fallback.

A failure of any of the three pages through `atlas-notify-failure@`,
which is not sandboxed in this change, so a broken sandbox cannot hide
itself.

### D2. Two settings, both checked on the device first

A transient unit on the Pi (systemd 257, Debian 13) ran with both
settings and read-only job commands, 2026-12-07:

- `NoNewPrivs: 1`; the uid map is `1000 1000 1`; groups are `pi nogroup`.
- `/tmp` was empty and writable, and a file written there was gone from
  the host's `/tmp` afterwards.
- `.env` was readable and `var/livedata` writable.
- `atlas_live.py status`, `atlas_live.py read-knobs` (an RPC read) and
  `atlas_telegram.py status` passed.
- `systemctl --user` and `systemctl` both answered.
- `claude --version` ran.

Not checked there: a real model call inside the sandbox (it costs a
call), and a real publish or scan (they write). The first scheduled run
of each job after the deploy is that check.

### D3. No memory limit yet

The audit asked for `MemoryMax`. On the Pi the root control group lists
`cpuset cpu io pids`: the kernel boots with `cgroup_disable=memory`, the
Raspberry Pi default. systemd accepts a `MemoryMax=` line and enforces
nothing. A limit written now would go live, never tested, on the first
boot after someone turns the controller on.

The order is: the operator adds `cgroup_enable=memory` to
`/boot/firmware/cmdline.txt` and reboots; `MemoryPeak` then shows what
each job uses; the limits are set from those numbers.

Rejected: a generous guess now. With no accounting there is no peak to
size it from, and the alert job's `claude` child is the large and
variable part.

### D4. No ProtectSystem, no ReadWritePaths yet

They work in a user unit the same way, but each needs a list of the
paths a job writes (`var/`, the Hermes home, the `claude` state). A
wrong list fails a job. That is the step after this one.

## Risks

- `PrivateTmp` drops the supplementary groups. None of the three jobs
  reads a file through a group of `pi`: the stores, `.env` and the
  Hermes home belong to `pi`.
- The `claude` CLI writes temporary files. They now go to the private
  `/tmp` and are removed with it.
- A later systemd or kernel change turns user namespaces off. The job
  then fails to start and pages. Roll back by removing the two lines.
