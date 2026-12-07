## ADDED Requirements

### Requirement: Secret shapes the log check knows
The log check SHALL report a credential assignment when the name holds a
secret word (`secret`, `token`, `password`, `api key`, `private key`,
`credential`, `authorization`) with any prefix and with an optional
`_KEY` or `_ACCESS_KEY` tail. It SHALL report these value shapes
wherever they stand: a Supabase secret key (`sb_secret_`), a Stripe live
key (`sk_live_`, `rk_live_`), a GitLab token (`glpat-`), a Hugging Face
token (`hf_`) and a Google OAuth access token (`ya29.`). It SHALL report
64 hex digits as a seed only when the line names them a seed, a secret
key, a private key, a mnemonic or a `suri` directly before the value.

#### Scenario: A secret name with a key tail
- **WHEN** a log line holds `SUPABASE_SECRET_KEY=` and a value
- **THEN** the check reports a credential assignment
- **AND** the value is not in the finding

#### Scenario: A provider token with no name
- **WHEN** a log line holds a value that starts with `sb_secret_`, `sk_live_`, `glpat-`, `hf_` or `ya29.`
- **THEN** the check reports a finding that names the provider shape

#### Scenario: A named hex seed
- **WHEN** a log line holds `Secret seed:` and then `0x` with 64 hex digits
- **THEN** the check reports a hex seed
- **AND** the digits are not in the finding

#### Scenario: A block hash
- **WHEN** a log line holds `0x` with 64 hex digits and no seed name before it
- **THEN** the check reports nothing for that line
