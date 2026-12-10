<div align="center">

# Atlas

**A self-hosted Bittensor analyst that runs on a Raspberry Pi.**

Cited answers. Fail-closed data. No third-party Python packages.

<p>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="Python dependencies: none" src="https://img.shields.io/badge/python%20deps-none-2ea44f?style=flat-square">
  <img alt="SQLite" src="https://img.shields.io/badge/store-SQLite%20%2B%20FTS5-003B57?style=flat-square&logo=sqlite&logoColor=white">
  <img alt="Raspberry Pi 5" src="https://img.shields.io/badge/runs%20on-Raspberry%20Pi%205-A22846?style=flat-square&logo=raspberrypi&logoColor=white">
  <img alt="MCP" src="https://img.shields.io/badge/agent%20tools-MCP-6E56CF?style=flat-square">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-yellow?style=flat-square"></a>
  <img alt="Bittensor" src="https://img.shields.io/badge/network-Bittensor-111111?style=flat-square">
  <img alt="Spec driven: OpenSpec" src="https://img.shields.io/badge/spec--driven-OpenSpec-0969DA?style=flat-square">
  <a href="https://github.com/vanlabs-dev/atlas/actions/workflows/tests.yml"><img alt="Tests" src="https://img.shields.io/github/actions/workflow/status/vanlabs-dev/atlas/tests.yml?branch=main&label=tests&style=flat-square"></a>
  <a href="https://github.com/vanlabs-dev/atlas/actions/workflows/readme.yml"><img alt="README check" src="https://img.shields.io/github/actions/workflow/status/vanlabs-dev/atlas/readme.yml?branch=main&label=readme&style=flat-square"></a>
</p>

<p>
  <a href="#how-it-fits-together">Architecture</a> ·
  <a href="#components">Components</a> ·
  <a href="#getting-started">Getting started</a> ·
  <a href="#documentation">Docs</a>
</p>

</div>

---

Atlas keeps a verified knowledge base, the subtensor source, live market data
and every subnet's code repository on one small device. An LLM agent answers
questions from those sources only, and says so when it has no evidence. A
notifier sends the few changes worth reading to Telegram. The public site,
subnt.dev, shows what Atlas reads.

- **Cited or silent.** Answers carry a source: a corpus fact with its date, a
  commit and file path, or a provider reading with its freshness. No source
  means a stated refusal, not a guess.
- **Fail closed.** A stale, partial or contradictory input is reported as
  unavailable. It is never filled in.
- **Read-only toward the world.** Atlas reads public data and clones public
  repositories. It never builds, runs or executes subnet code, and it holds no
  wallet keys.
- **Python standard library only.** No third-party packages to install.
  The public site in `web/` is a separate Node project.

## How it fits together

```mermaid
flowchart LR
    subgraph Sources
        RPC[Finney RPC]
        API[TaoSwap / TaoStats / CoinGecko]
        GH[GitHub: subtensor + subnet repos]
    end
    subgraph Atlas["Atlas (Raspberry Pi)"]
        LIVE[livedata]
        REPO[repotrack]
        FLEET[fleet]
        KB[knowledge]
        UP[upgrade]
        TG[telegram]
    end
    HERMES[Hermes agent<br/>MCP tools]
    PHONE[Telegram]
    WEB[subnt.dev<br/>web/ on Vercel]

    RPC --> LIVE
    API --> LIVE
    GH --> REPO
    GH --> FLEET
    RPC --> UP
    UP -- edits corpus --> KB
    KB --> HERMES
    LIVE --> HERMES
    REPO --> HERMES
    FLEET --> HERMES
    LIVE --> TG
    FLEET --> TG
    REPO --> TG
    TG --> PHONE
    HERMES --> PHONE
    FLEET -. hourly publish .-> WEB
    LIVE -. hourly publish .-> WEB
```

Each component writes its own SQLite store under the gitignored `var/` and
exposes read-only MCP tools to Hermes: `atlas-kb`, `atlas-repo`, `atlas-live`
and `atlas-fleet`. Scheduled work runs as user-level systemd timers. The
subnt.dev site reads scrubbed public boards that `sitedata/` builds from the
stores and publishes to Supabase each hour. New data needs no deploy. The
site code deploys to Vercel from `main`.

## Components

<!-- BEGIN:components -->
| Directory | Role |
|---|---|
| [`knowledge/`](knowledge/README.md) | Validated Bittensor corpus, search store and the `atlas-kb` MCP server |
| [`repotrack/`](repotrack/README.md) | Verified clone of the subtensor repository, change records, `atlas-repo` MCP server |
| [`livedata/`](livedata/README.md) | Fail-closed TaoSwap, TaoStats, CoinGecko and chain-RPC readers, gate and parameter watches, the hourly screener snapshot, `atlas-live` MCP server |
| [`fleet/`](fleet/README.md) | Clones every subnet's repository, indexes it, scores rotation and mining signals, serves the LAN board and `atlas-fleet` |
| [`telegram/`](telegram/README.md) | Alert classes, tiers, delivery ledger, plain-English rewrite, daily briefing |
| [`upgrade/`](upgrade/README.md) | Runtime upgrade job: detects a new spec, edits the corpus in a worktree, gates and pushes |
| [`grounding/`](grounding/README.md) | Publishes GROUNDING.md: chain snapshots, a cited claims ledger, model-checked claims, hourly |
| [`hermes/`](hermes/README.md) | Read-only verifiers for the Hermes agent baseline, memory and model |
| [`inventory/`](inventory/README.md) | Read-only device inventory collector |
| [`hardening/`](hardening/README.md) | Read-only security-posture assessor and the operator-approved apply scripts |
| [`backup/`](backup/README.md) | Nightly encrypted restic backup of the stores and Hermes state to Google Drive |
| [`common/`](common/README.md) | Shared plumbing: the one store opener, env reader, secret redaction, bounded reads, block time, the MCP server base, time and file helpers |
| [`tools/`](tools/README.md) | Repository tooling: the test runner, the Pi deploy and this README generator |
| [`web/`](web/README.md) | The subnt.dev site: Next.js pages over a typed data layer |
| [`sitedata/`](sitedata/README.md) | Builds the public subnt.dev boards from the stores and publishes them to Supabase hourly |
<!-- END:components -->

## What it does

<!-- BEGIN:capabilities -->
| Capability | Purpose |
|---|---|
| [`agent-voice`](openspec/specs/agent-voice/spec.md) | One voice for every operator-facing surface. |
| [`alert-plain-rewrite`](openspec/specs/alert-plain-rewrite/spec.md) | Rewrite paged Telegram alerts in plain language with a model pass whose output is checked by code, and fall back to the deterministic template whenever the check or the call fails. |
| [`block-time`](openspec/specs/block-time/spec.md) | Defines where the chain's block time is written (one module, `common/atlas_chain.py`) and which of its two figures, the target or the measured mean, answers which question. |
| [`bounded-reads`](openspec/specs/bounded-reads/spec.md) | Defines the size limits on what Atlas reads from a source it does not control (git output of a fleet clone, a clone file, an HTTP reply) and what a reader does when a source is over its limit. |
| [`chain-grounding`](openspec/specs/chain-grounding/spec.md) | Defines the hourly grounding job that publishes `GROUNDING.md`. |
| [`chain-read-probe`](openspec/specs/chain-read-probe/spec.md) | Proves that every storage item Atlas reads still exists on the live chain with the expected shape, so a runtime rename or removal is caught instead of read silently as a default. |
| [`clone-file-containment`](openspec/specs/clone-file-containment/spec.md) | Defines how Atlas resolves and reads files inside the clones it does not control, the subnet fleet clones and the subtensor clone, so that a committed symlink can never make Atlas read, index or serve a file through a link or outside the clone. |
| [`device-inventory`](openspec/specs/device-inventory/spec.md) | Collect a read-only inventory of the target device (hardware, OS, users, services, listening ports) as a redacted, schema-valid record. |
| [`econ-alert-intelligence`](openspec/specs/econ-alert-intelligence/spec.md) | Put a language-model materiality judgment between econ-path detection and the operator's phone. |
| [`fleet-rotation-metrics`](openspec/specs/fleet-rotation-metrics/spec.md) | Turn the subnet-repo fleet's read-only data into a rotation cockpit. |
| [`fleet-search`](openspec/specs/fleet-search/spec.md) | Read-only code search over the subnet-repo fleet. |
| [`fleet-signals`](openspec/specs/fleet-signals/spec.md) | Turn the subnet-repo fleet's recorded change ranges into operator trading signals. |
| [`hardening-apply`](openspec/specs/hardening-apply/spec.md) | Apply operator-approved hardening items to the device, one at a time, each verified afterwards. |
| [`hardening-assessment`](openspec/specs/hardening-assessment/spec.md) | Assess the device's security posture, read-only, against the eleven ATLAS-ENV-003 areas and report findings without changing anything. |
| [`hermes-baseline`](openspec/specs/hermes-baseline/spec.md) | Verify a manually installed Hermes agent (version, model, tool registration, approval gating) with a read-only check. |
| [`job-unit-sandbox`](openspec/specs/job-unit-sandbox/spec.md) | Defines the systemd sandbox settings of the first three Atlas job units, and the rule that no unit sets a memory limit while the device cannot enforce one. |
| [`knowledge-base`](openspec/specs/knowledge-base/spec.md) | Serve a validated, dated Bittensor corpus to Hermes through the read-only `atlas-kb` tools, measured against a fixed question battery. |
| [`live-data`](openspec/specs/live-data/spec.md) | Serve current Bittensor data on the device, fail-closed. |
| [`mcp-server-base`](openspec/specs/mcp-server-base/spec.md) | Defines what the four Atlas MCP servers (`atlas-kb`, `atlas-repo`, `atlas-live`, `atlas-fleet`) do the same way through one shared implementation. |
| [`memory-session-recall`](openspec/specs/memory-session-recall/spec.md) | Verify that Hermes memory and session recall work with approval gating on and no secrets retained. |
| [`mining-triage`](openspec/specs/mining-triage/spec.md) | Join what the fleet's clones say a subnet's code requires to what the chain says it pays, and rank subnets by what a NEW INDEPENDENT MINER could earn. |
| [`model-call-lockdown`](openspec/specs/model-call-lockdown/spec.md) | Defines the one profile every `claude -p` call of Atlas starts from. |
| [`model-validation`](openspec/specs/model-validation/spec.md) | Validate the agent's model against a scripted battery for tool use, context length, latency and honest refusal. |
| [`ops-health-watch`](openspec/specs/ops-health-watch/spec.md) | An out-of-band health watch that runs outside Hermes and the alert scan. |
| [`pi-deploy`](openspec/specs/pi-deploy/spec.md) | Deploy `main` to the Pi on purpose. |
| [`pulse-briefing`](openspec/specs/pulse-briefing/spec.md) | Delivers a scheduled Telegram briefing that reads the network and subnet state Atlas already records and reports it as change since the last edition, so the operator samples the pulse on a rhythm instead of receiving an event stream. |
| [`runtime-upgrade`](openspec/specs/runtime-upgrade/spec.md) | Brings Atlas up to date on the Pi, without an operator, when the live runtime spec changes, with every gate enforced in code rather than in a model prompt. |
| [`shared-plumbing`](openspec/specs/shared-plumbing/spec.md) | Defines what the shared modules in `common/` do for every component. |
| [`signal-effectiveness-gate`](openspec/specs/signal-effectiveness-gate/spec.md) | Governs which alert classes are allowed to page the operator, by requiring every netuid-scoped class to be measured against the fleet baseline before it earns an instant tier and to keep being measured after it loses one. |
| [`site-data-publish`](openspec/specs/site-data-publish/spec.md) | Composes the public subnt.dev boards from the Atlas stores on the Pi and publishes them to the hosted store the site reads, so that the site shows current Atlas data without a commit or a deploy. |
| [`source-file-size`](openspec/specs/source-file-size/spec.md) | Defines the size limit on a source file (3,000 lines) and the rules a split of `atlas_live` or `atlas_telegram` follows. |
| [`subnet-repo-fleet`](openspec/specs/subnet-repo-fleet/spec.md) | Maintain a chain-driven fleet of local subnet repository clones. |
| [`subnt-dev-site`](openspec/specs/subnt-dev-site/spec.md) | Defines the subnt.dev site. |
| [`subtensor-repo-tracking`](openspec/specs/subtensor-repo-tracking/spec.md) | Track the mainnet subtensor repository on the device. |
| [`telegram-integration`](openspec/specs/telegram-integration/spec.md) | Deliver Atlas alerts to Telegram through a scrubbed, de-duplicated, tiered outbound notifier, with inbound chat handled by the native Hermes gateway. |
<!-- END:capabilities -->

Each row links to its accepted spec. The proposal, design and tasks behind
every change are in [`openspec/changes/archive/`](openspec/changes/archive/).

## Schedule

<!-- BEGIN:schedule -->
| Timer | When | Does |
|---|---|---|
| `atlas-backup` | `*-*-* 03:40:00` | Nightly backup |
| `atlas-fleet` | `*:20` | Subnet-repo-fleet reconcile |
| `atlas-grounding` | `*:45` | Chain grounding job |
| `atlas-poll-chain-head` | Every hour | Live chain-head poll |
| `atlas-probe` | Every hour | Chain-read probe |
| `atlas-repotrack-update` | Every hour | Subtensor repository update |
| `atlas-sitedata` | `*:25` | Site-data publisher |
| `atlas-sitelogos` | `*-*-* 04:40:00` | Subnet logos |
| `atlas-alerts` | `*:15` | Alert scan |
| `atlas-health` | Every 5 minutes | Health watch |
| `atlas-upgrade` | Every 30 minutes | Runtime upgrade job |
<!-- END:schedule -->

## GROUNDING.md

[`GROUNDING.md`](GROUNDING.md) is a short, machine-checked summary of how
the Bittensor chain works on mainnet now, for Claude sessions that cannot
reach the Pi. Read it at
`https://raw.githubusercontent.com/vanlabs-dev/atlas/main/GROUNDING.md`.

- **What it holds.** One-sentence claims in nine sections (emission, Yuma,
  dTAO pools, staking, registration, defaults, safety delays, common traps,
  changelog). Each claim cites source lines at the live release tag.
- **How it is checked.** A model drafts each claim from the source at the
  tag. Code checks that the cited lines exist and hold every number and
  name in the claim. A second model, shown only the claim and the cited
  lines, must agree. Anything else shows as `UNVERIFIED (pending review)`.
- **Freshness.** `atlas-grounding` checks every hour. Treat the file as
  stale when `last_updated` is over 7 days old, or when `spec_version` is
  behind `newest_tag` and `newest_tag_live` is true. With no change, a
  heartbeat commit refreshes `last_updated` every 3 days.
- **Manual run.** On the Pi: `systemctl --user start atlas-grounding.service`
  (logs: `journalctl --user -u atlas-grounding.service`).
- **Review UNVERIFIED claims.** `python3 grounding/atlas_grounding.py review
  list`, then `accept`, `reject` or `recheck` an id, and commit the result.

Details: [`grounding/README.md`](grounding/README.md).

## Getting started

Atlas needs Python 3.12 or later and `git`. Run the tests of one component:

```bash
python3 -m unittest discover -s fleet/tests
```

Run every suite:

```bash
python3 tools/run_tests.py
```

It finds every `tests` directory, nested ones and shell tests included, runs
all of them even after a failure, and exits 1 if any fails. Its last lines
count the skipped tests per suite. CI and the upgrade gate use the same
discovery. A test that needs bubblewrap or gitleaks skips where the tool is
missing; CI installs both and sets `ATLAS_REQUIRE_INTEGRATION=1`, which turns
such a skip into a failure.

Lint the Python code with [ruff](https://docs.astral.sh/ruff/), a development
tool that CI also runs. The rules are in [`ruff.toml`](ruff.toml):

```bash
uvx ruff@0.17.6 check
```

The site in `web/` has its own checks: `npm --prefix web test` (see
[`web/README.md`](web/README.md)).

To run Atlas against live data, copy [`env.example`](env.example) to `.env`,
set `chmod 600` on it, and fill in the keys it lists. The file explains each
one. Secrets live only in `.env` and never in the repository, logs or output.

## Documentation

| Read | For |
|---|---|
| [`openspec/specs/`](openspec/specs/) | The accepted specs: what the system must do today |
| [`prd.md`](prd.md) | The original product requirements (2026-07 to 2026-08), kept as history |
| [`docs/decisions.md`](docs/decisions.md) | Decisions and acceptance records, dated |
| [`docs/runtime-upgrade.md`](docs/runtime-upgrade.md) | How the unattended runtime upgrade works and what it may edit |
| [`docs/emission-metrics.md`](docs/emission-metrics.md) | How to read TaoSwap emission fields, checked against live data |
| [`docs/screener-metrics.md`](docs/screener-metrics.md) | Every screener figure, flag and change entry: formula, inputs, source lines |
| [`docs/device.md`](docs/device.md) | The target device and how its services are laid out |
| [`docs/open-items.md`](docs/open-items.md) | Known debts and decisions still open |
| [`telegram/docs/voice.md`](telegram/docs/voice.md) | The voice rules for chat and alerts |
| [`web/DESIGN.md`](web/DESIGN.md) | The subnt.dev site's design and owner decisions |

## Working on Atlas

- **Process.** Changes go through OpenSpec: propose, apply, archive. One change
  per narrow capability.
- **Commits.** Conventional Commits, imperative mood, subject of 50 characters
  or fewer.
- **This README.** The Components, What it does and Schedule tables are
  generated. After changing a component directory, a spec or a timer, run
  `python3 tools/readme_sync.py`. The `tools/tests` suite and CI fail when the
  tables are stale. Add a new top-level component to `COMPONENTS` in
  `tools/readme_sync.py`.
- **Agents.** [`AGENTS.md`](AGENTS.md) holds the identity and push rules for
  automated work.

## Status

Phases 0 to 5 are complete and running on the device. Phase 6, an operator
monitoring frontend, is blocked on open requirements questions. The public
subnt.dev site (`web/`) is live and separate from Phase 6. `openspec list`
shows the changes in progress. This README states no live chain values on
purpose: they go stale in hours. The current figures are in the knowledge
corpus and the records in [`docs/decisions.md`](docs/decisions.md).
