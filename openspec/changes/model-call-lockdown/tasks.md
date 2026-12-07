# Tasks

## 1. Profile

- [x] 1.1 Add `lockdown_argv`, `model_env`, `ENV_KEYS` and `private_dir` to `hermes/atlas_oneshot.py`; build `oneshot_argv` and `run_oneshot` on them. Test the argv, the model guard, the environment filter and the directory. Verify: `python3 -m unittest discover -s hermes/tests` passes.
- [x] 1.2 Upgrade job: login check and edit use the profile and the environment; the login check runs in a private directory. Test both calls with a planted secret. Verify: `upgrade/tests` and `tools/tests` pass.
- [x] 1.3 Grounding job: worker, critic and login check use the profile; every model run gets the environment; the critic and the login check run in a private directory. Test the three argvs, the critic's directory and the environment. Verify: `grounding/tests` pass.
- [x] 1.4 Add the test that no other source file names the lockdown flags. Verify: it fails when a flag literal is added to another file.
- [x] 1.5 Run each call shape once against the real CLI with only the listed variables. Verify: no-tools, read-only, edit, critic, login check and one-shot all return.
- [x] 1.6 Update `docs/runtime-upgrade.md` and `grounding/README.md`. Verify: `python3 tools/readme_sync.py --check` passes.

## 2. Pi rollout (each step needs the operator's yes)

- [ ] 2.1 Deploy with `python3 tools/atlas_deploy.py apply`. Then `python3 upgrade/atlas_upgrade.py run --dry-run` on the Pi. Verify: the dry-run report says the run passed, which proves the login check with the new profile. With the corpus at the live spec the dry run skips the edit; the edit uses the profile at the next runtime upgrade, and a failure there is reported at the `edit` step.
- [ ] 2.2 Watch one hourly grounding run and one alert rewrite. Verify: `python3 grounding/atlas_grounding.py status` shows no `auth` error, and `python3 telegram/atlas_telegram.py status` shows no new `model-error` fallback.
- [ ] 2.3 Add a `docs/decisions.md` entry and record M1-6 done in the audit tracker. Verify: entry committed.
