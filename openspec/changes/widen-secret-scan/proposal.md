# Proposal

## Why

The log check of the Hermes baseline verifier finds credential-shaped
text in the Hermes logs and the journal. It missed seven shapes
(engineering audit 2026-12-07, item S7, task M3-6):

- `SUPABASE_SECRET_KEY=`: the name rule needs a word boundary after
  `secret`, and `_` is a word character. `AWS_SECRET_ACCESS_KEY=` fails
  the same way.
- The value shapes `sb_secret_`, `sk_live_`, `glpat-`, `hf_`, `ya29.`.
- A 32-byte hex seed.

`SUPABASE_SECRET_KEY` is the one credential Atlas gained after the
check was last widened, and the check did not know it.

## What Changes

- The name rule accepts a name that ends in `_KEY` or `_ACCESS_KEY`
  after the secret word.
- Five value rules: Supabase secret key, Stripe live key (`sk_live_`,
  `rk_live_`), GitLab token, Hugging Face token, Google OAuth access
  token.
- One seed rule: 64 hex digits, with or without `0x`, that the line
  names a seed, a secret key, a private key, a mnemonic or a `suri`.

Not changed: the redaction rules in `inventory/atlas_redact.py`, the
repository scan (gitleaks), and what the check does with a finding.

## Capabilities

### Modified Capabilities
- `hermes-baseline`: the log check knows these shapes.

## Impact

- Changed: `hermes/atlas_hermes_verify.py`, `hermes/tests/test_checks.py`,
  `hermes/README.md`, `docs/decisions.md`.
- `hermes/memory/atlas_memory_verify.py` calls the same scan, so the
  memory check gains the shapes too.
- The Pi: no step. The verifier runs by hand.
