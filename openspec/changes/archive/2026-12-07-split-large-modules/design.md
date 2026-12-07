# Design

## Decisions

### D1. Move statements, change none

A script cut whole top-level statements, with the comments above them,
out of the file and into the new module. No statement was edited. A
check then compared the files with the commit before: every line of the
two old files is still in a file, except three import lines that were
reworded, and the only new lines are module docstrings and imports. A second check loaded
the old and the new module side by side: the new one has every name the
old one had (252 in `atlas_live`, 253 in `atlas_telegram`), with the same
type and, for constants, the same value. The names that are gone are
imports nothing used through the module (`collections`, `Callable`,
`atlas_env`, `atlas_secrets`, `dataclass`, `field`, `secretsmod`) and
`_AHV` (D4).

### D2. The old module imports every name back

Other modules (the fleet, the upgrade job, grounding, the probe, the
health watch, the briefing) and most tests reach this code as
`atlas_live.<name>` or `atlas_telegram.<name>`, including names with a leading underscore. The
old module imports each moved name by name, so those callers do not
change and no test is edited. A wildcard import was rejected: it skips
underscore names, and a list in the file shows a reader where each name
lives.

A test compares the two sides: every name a split module binds at its
top level is the same object on the old module.

### D3. Layers, and no import back

Each split module may import only the split modules before it:
base, post-processors, codec, gate; and base, render, messages. None
imports `atlas_live` or `atlas_telegram`. Both files run as scripts
under systemd, so a module that imported one back would load a second
copy of it, with its own globals. A test reads the import statements
and fails on a loop.

`atlas_live_base` and `atlas_telegram_base` put `common/` on `sys.path`,
as the old files did, so each split module also imports on its own.

### D4. What stays, and why

A function stays in the old file when a test or a caller changes a
module global that the function reads at call time. A moved function
would read the global of its new module, and the change would miss it.

- `http_get` and `_rpc_call` read `MAX_BODY_BYTES` and
  `MAX_ERROR_BODY_BYTES`, which the bounded-read tests set on
  `atlas_live`.
- `resolve` in `atlas_telegram` reads `_REPO_ROOT`, which one notifier
  test sets on `atlas_telegram`. So `resolve` stays, and with it every
  adapter that opens a store by a path from config. The audit named the
  adapters as code to move; their message builders moved instead, which
  is the larger part.
- `_do_post` reads `MAX_REPLY_BYTES`, and `send_message` calls it.
- `prune_store` in `atlas_live`: the retention test reads the text of
  the job file for the prune step.
- `_AHV` is a cache that `_ahv()` rebinds in `atlas_live_base`. A copy
  in `atlas_live` would stay `None`, so it is not imported back. Nothing
  outside the function read it.

### D5. Four modules for live data, not two

The audit named the codec and the post-processors. Those two are about
1,460 lines, which leaves `atlas_live.py` near 3,600. The base layer
(600 lines) and the gate bookkeeping (370 lines) bring it to 2,695. Both
are cut along an existing line: the base layer has no network call, and
the gate module works only on values a reader already returned.

### D6. The read-site scan follows the code

`test_chain_reads` parses `atlas_live.py` for calls to the key builders
and requires each literal item to be in `CHAIN_READS`. The readers that
name a literal item stayed in `atlas_live.py`, so that test still finds
them. The builders' own calls moved to `atlas_live_codec.py`; a new test
runs the same scan over the split modules.

### D7. The limit is a test

`tools/tests/test_module_size.py` counts the lines of every source file
(`.py`, `.sh`, `.ts`, `.tsx`, `.mjs`, `.css`) outside `var/`,
`node_modules/` and hidden directories, and fails over 3,000. The
largest files after this change are `atlas_live.py` (2,695),
`atlas_fleet_mining.py` (2,627) and `atlas_fleet_signals.py` (2,608).

## Risks

- A split module is imported under two names. Not possible here: each
  component directory is on `sys.path` once and the modules are not in a
  package.
- A later edit adds a function to a split module and forgets the import
  back. The re-export test fails.
- The fleet files are close to the limit. The size test fails before
  one passes it; the split then follows the same rules.
