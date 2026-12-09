# Proposal

## Why

Atlas starts `claude -p` from five places: the alert rewrite, the econ
judge, the upgrade job (login check and edit), and the grounding job
(login check, worker, critic). Only the rewrite and the judge used the
strict call shape. The upgrade and grounding calls built their own
argument lists, kept sessions on disk, left skills and commands on, got
the whole process environment, and the grounding critic ran with the
repository as its working directory. The call that edits the corpus from
megabytes of third-party diff had the weakest setup (engineering audit
2026-12-07, item S3, task M1-6).

`--restricted` already ignores the user, project and local settings
files, so the settings gap was smaller than the audit feared. The other
gaps were real.

## What Changes

- One function builds the start of every `claude -p` argument list:
  `--restricted`, `--strict-mcp-config`, `--setting-sources ""`,
  `--disable-slash-commands`, `--no-session-persistence`, the pinned
  model and the tool list. Each caller adds its own turn limit, output
  format and tool rules.
- One function builds the environment of every model process from a
  short list of named variables (path, home, locale, the CLI's own login
  and config, proxy and certificate settings). Nothing else Atlas holds
  is passed on.
- A call with no tools (the critic, both login checks, the rewrite, the
  judge) runs in a new private directory outside the repository.
- A test fails when any other source file names the lockdown flags.

Not changed: what each call may read or edit, the prompts, the model, the
init-event check of the one-shot calls, and the working directory of the
edit (the worktree) and the worker (the source export).

## Capabilities

### New Capabilities
- `model-call-lockdown`: the profile every Atlas model call starts from.

## Impact

- `hermes/atlas_oneshot.py`, `upgrade/atlas_upgrade.py`,
  `grounding/verify.py`, `grounding/atlas_grounding.py`, tests, docs.
- No change in output is expected. A flag or a missing variable that the
  Pi's CLI rejects shows as a login-check wait (upgrade, grounding) or a
  rewrite fallback, each reported; nothing is pushed in that state.
- Takes effect on the Pi at the next deploy.
