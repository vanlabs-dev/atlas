# Design

## Decisions

### D1. A name may end in `_KEY`, and nothing wider

The name rule gains one optional tail: `_KEY` or `_ACCESS_KEY` (also
with `-`). A free tail (`secret_<anything>`) was rejected: it flags
`token_endpoint=https://...` and `secret_path=/home/...`, and a false
finding turns the baseline verdict to not accepted.

### D2. A hex value is a seed only when the line says so

A block hash, an extrinsic hash and a public key are 32 bytes of hex,
and the Hermes logs hold them whenever the analyst answers a chain
question. The rule therefore needs a name directly before the value
(at most 16 characters that are not letters or digits between them):
`seed`, `suri`, `mnemonic`, `secret key`, `private key`, or one of the
last two followed by `uri`. That covers the output of `subkey` and
`btcli` (`Secret seed: 0x...`, `"secretSeed": "0x..."`) and a seed
passed as an argument. A value with more hex after it (a storage key)
is not a seed.

A bare 64-digit hex value stays clean. The existing test for
`block 0x...` holds this.

### D3. The value rules are prefix rules

Each of the five tokens starts with a fixed prefix that ordinary text
does not hold, so each rule is the prefix plus a minimum length. The
lengths are at or below the real ones (a Hugging Face token has 34
characters after `hf_`; the rule asks for 30).

### D4. Checked against real text before the change

The old and new rules ran over every tracked file of the repository and,
read-only, over the Hermes logs and the user journal on the Pi (about
390,000 lines). The repository gave two new matches, both planted
fixtures of the right shape. The Pi gave none, new or lost. The
baseline verdict does not move with this change.

## Not in scope

The redaction rules (`inventory/atlas_redact.py`) do not know the five
value prefixes. A credential Atlas loads is redacted by its value where
it is loaded, so no known leak follows, but a credential Atlas did not
load would pass. That is a change to a module every component imports and is
left as a follow-up.
