# model-call-lockdown Specification

## Purpose
Defines the one profile every `claude -p` call of Atlas starts from:
the flags, the pinned model, the environment the process gets, and the
private directory of a call with no tools.

## Requirements

### Requirement: Every model call starts from one profile

Every `claude -p` call Atlas makes SHALL be built by one function. The
call SHALL carry `--restricted`, `--strict-mcp-config` with no
`--mcp-config`, `--setting-sources ""`, `--disable-slash-commands`,
`--no-session-persistence`, the pinned model and an explicit tool list.
A call with no pinned model SHALL be refused. No other source file SHALL
name these flags.

#### Scenario: Upgrade edit
- **WHEN** the upgrade job starts its edit session
- **THEN** the call carries every profile flag, the pinned model and the
  edit tool list, followed by the job's own tool rules

#### Scenario: Grounding worker and critic
- **WHEN** the grounding job runs a worker or a critic
- **THEN** each call carries every profile flag and the pinned model

#### Scenario: A new caller builds its own flags
- **WHEN** a source file other than the profile module names a lockdown
  flag
- **THEN** a test fails

### Requirement: A model process gets a named environment only

The environment of every model process SHALL hold only variables from a
fixed list of names: path, home, user, locale, time zone, temporary and
XDG directories, the CLI's own login and config variables, and proxy and
certificate settings. Every other variable of the calling process SHALL
be left out.

#### Scenario: Secret in the job's environment
- **WHEN** the calling process has `TELEGRAM_BOT_TOKEN` set
- **THEN** the model process does not receive it

### Requirement: A call with no tools runs in a private directory

A call with an empty tool list SHALL run in a new empty directory outside
the repository, readable by its owner only, removed after the call. This
SHALL cover the alert rewrite, the econ judge, the grounding critic and
the login checks of the upgrade and grounding jobs.

#### Scenario: Critic
- **WHEN** the grounding critic runs
- **THEN** its working directory is new, empty and outside the
  repository, and is gone after the call

#### Scenario: Call fails
- **WHEN** a call in a private directory raises or times out
- **THEN** the directory is still removed
