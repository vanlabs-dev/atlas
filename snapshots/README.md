# snapshots

One directory per runtime spec version, written by the grounding job
(`grounding/atlas_grounding.py snapshot`) when the live chain moves to a new
spec. Do not edit these files by hand: the job's scope check allows it to
write `snapshots/<spec>/` only, and `GROUNDING.md` cites them.

| File | Holds |
|---|---|
| `meta.json` | Spec version, release tag and commit, the block the snapshot was read at, the time |
| `pallets.json` | Extrinsics and storage items, with defaults, from the runtime metadata |
| `chain.json` | Plain chain-wide values read from storage at that block |
| `subnets.json` | Per-subnet parameters read from storage at that block |
| `DIFF.md` | What changed against the previous snapshot |

See [`grounding/README.md`](../grounding/README.md) for the job.
