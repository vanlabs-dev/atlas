# tools

Repository tooling. Standard library only, like the rest of the Python
code. Nothing here runs on a schedule.

| File | What it does |
|---|---|
| `run_tests.py` | Finds every `tests` directory (nested ones and shell tests included), runs each suite, and prints the skipped tests per suite. CI and the upgrade gate use it. With `ATLAS_REQUIRE_INTEGRATION=1`, a skipped gate test fails the run. |
| `readme_sync.py` | Rewrites the generated tables of the root `README.md` from the tree: components, accepted specs, timers. `--check` exits 1 when the README is stale. |
| `atlas_deploy.py` | Deliberate deploy of `main` to the Pi. `plan` is read-only. `apply` pulls, syncs the user units and restarts the gateway when it is idle. See [`docs/device.md`](../docs/device.md). |
| `claude-model.json` | The one model that every `claude -p` call passes. Code reads it; no model id is written in code. |
| `git-hooks/` | `pre-commit` runs gitleaks on the staged changes (it fails closed when the scanner is missing), then rejects a commit that is not authored and committed as `vanlabs-dev`. |
| `tests/` | Tests for the files above, plus the repo-wide checks: the model pin, audit-log redaction, the secret scan rules, the retention policies, the one block time, the source file size limit and the sandbox settings of the job units. |

## Use

```bash
python3 tools/run_tests.py              # every suite
python3 tools/readme_sync.py            # after changing a component dir, a spec or a timer
python3 tools/readme_sync.py --check
git config core.hooksPath tools/git-hooks   # once per clone; needs gitleaks on PATH
```

The secret scan rules are in `.gitleaks.toml` at the repository root, with
old non-secret findings listed by fingerprint in `.gitleaksignore`. The
hook scans staged changes; CI scans every commit:

```bash
gitleaks git --redact --no-banner --log-level warn .
```

When the scan flags a value that is not a secret, add its fingerprint to
`.gitleaksignore` with a one-line reason. Add an allowlist to
`.gitleaks.toml` only for a whole class of public values, and extend
`tools/tests/test_secret_scan.py` with it.

Lint is separate: `uvx ruff@0.17.6 check` at the repository root
(`ruff.toml`). Ruff is a development tool only and never runs on the Pi.
