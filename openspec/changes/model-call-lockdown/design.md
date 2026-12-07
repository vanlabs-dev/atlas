# Design

## Context

`hermes/atlas_oneshot.py` (change `rewrite-judge-lockdown`) owns the
one-shot call shape. The upgrade job and `grounding/verify.py` each built
their own argv with three of its seven flags and passed `env=None`.

## Decisions

### 1. The profile lives in `hermes/atlas_oneshot.py`

`lockdown_argv(claude_path, model, tools)` returns the binary, the
lockdown flags, `--model` and `--tools`. `model_env()` returns the
environment. `private_dir()` yields the working directory for a call
with no tools. `oneshot_argv` and `run_oneshot` now build on the three.

A new package for four functions is not worth it; the module already
holds the model pin and is already imported across components. The
shared-module move is task M2-1 of the audit.

### 2. The environment is a list of names

`ENV_KEYS` names what the CLI needs to start, find its login and reach
the network. `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_API_KEY` are on the
list: they are the CLI's own login when the host sets one, and dropping
them would change how the CLI authenticates. Every other variable is
dropped, including the bot token, service API keys, the SSH agent socket
and the D-Bus address.

A prefix rule (`CLAUDE_*`) was rejected: a name on a list can be
reviewed, a prefix cannot.

### 3. No tools means no directory

The CLI loads `AGENTS.md` from its working directory. A call with no
tools reads nothing else, so it gets a new empty directory (mode 0700,
removed afterwards). This now covers the critic and both login checks.

The edit stays in the worktree: it edits those files, and the repo's own
`AGENTS.md` is the operator's text. The worker stays in the source
export: its prompt and its citations use paths relative to it. A project
instruction file in the third-party export would be read by the worker.
The worker has read-only tools, code checks every citation and the
critic judges each claim from the cited lines only, so the residual is
accepted here and listed as open.

### 4. `--setting-sources ""` stays although `--restricted` covers it

`--restricted` ignores the user, project and local settings files
(checked against the CLI help, 2026-12-07). The explicit flag costs
nothing and keeps the profile correct if that changes.

### 5. Checked against the real CLI

On the workstation (Claude Code 2.1.337), with only the listed
variables: a no-tools call, a read-only call, an edit call, the grounding
critic and login-check shapes, and the one-shot path with its init-event
check all passed. The init event lists no skills and no commands, and no
session is written. The Pi's CLI version is checked at rollout.

## Risks

- The Pi's CLI needs a variable that is not on the list. The login check
  fails first; the job waits and reports. Add the name to `ENV_KEYS`.
- An older CLI on the Pi rejects a flag. Same signal. The rewrite and
  the judge have used the same flags on the Pi since 2026-11-03.
