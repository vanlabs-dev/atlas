# sitedata

Builds the public subnt.dev boards (mining, fleet, network, upgrades,
screener) from the Atlas stores. It is the only place where site data is composed.
The Pi publisher and the committed web fixtures both come from it
(change: `supabase-data-layer`).

## Commands

Run from the repository root:

```
python3 sitedata/atlas_sitedata.py compose   # print the boards as JSON
python3 sitedata/atlas_sitedata.py publish   # upload changed boards to Supabase
```

`compose` is read-only. It opens every SQLite store with `mode=ro`, reads
git logs only, and writes nothing.

`publish` composes the boards, scrubs each one, and upserts every clean
board whose data or generated time differs from the stored copy into the
Supabase `boards` table (`supabase/001_boards.sql`,
`supabase/002_screener_board.sql`). It reads
`SUPABASE_URL` and `SUPABASE_SECRET_KEY` from `~/.hermes/.env`, or else the
process environment, and never prints the key. It exits 1 when a
credential is missing (before composing), when the store cannot be
reached or rejects a write, or when any board fails the scrub. Clean
boards still upload in that last case. It never deletes or blanks a
stored board.

On the Pi, `systemd/atlas-sitedata.timer` runs `publish` hourly at `:25`,
after the hourly passes and the hourly fleet pass at `:20`. A failed
run triggers `atlas-notify-failure@`, the Telegram job-failure alert.
Install steps are in the unit file.

## Screener board (change: `subnet-screener`)

The fifth board. `compose.py` reads the latest `screener_snapshot` pass
from `var/livedata/livedata.db`, the history its figures compare against
(30 days of passes, the first pass of each UTC day for 90 days, the panel
price history), the latest gate pass, and the watched `UnlockRate` and
`SubnetLimit`. `screener.py` turns those rows into three record lists:
the network strip, one row per subnet, and the change list.

- The board's time is the time of the latest stored pass.
- With no stored pass there is no screener board; the other four still
  publish.
- A figure that cannot be given is absent, with a reason from a closed
  set of seven. A `conflicting` row carries no metric and no flag.
- The change list is `null`, not empty, when no pass 24 to 30 hours
  older exists.
- The stored `owner` column is read only to detect an owner change. It
  is not in the allowlist, and no entry holds an address.

Every formula, input and source line is in `docs/screener-metrics.md`.

## Files

| File | Holds |
|---|---|
| `compose.py` | Raw rows from the stores: the latest stored pass of each input, with no age limit |
| `atlas_sitedata.py` | `pick` (allowlist), 4-significant-digit rounding, daily commit bins, board assembly, scrub |
| `screener.py` | Screener metrics, flags and change list: pure functions, no store and no socket |
| `allowlist.json` | Field allowlist (site field to source field), banned source-field pattern, day series, public signal classes |
| `scrub.json` | Leak rules: tokens, IP addresses, hosts, private addresses, dropped or rent-bounding fields, em dashes |
| `supabase/001_boards.sql` | The `boards` table: public `SELECT`, no public write (row-level security) |
| `supabase/002_screener_board.sql` | The name check gains `screener` |
| `systemd/` | `atlas-sitedata.service` and `.timer` for the Pi |
| `tests/golden/` | A synthetic raw input and the boards built from it: four by the TypeScript export, the screener board by `screener.py` |

## Rules

- A field reaches the site only if `allowlist.json` names it. A field the
  stores add later is dropped until someone lists it.
- Never list owner data: holdings, positions, hotkeys, wallets, rotation
  decisions, or any address.
- The web tests read the same two JSON files: `web/scripts/allowlist.ts`
  (banned fields, `FIELDS` parity) and `web/scripts/scrub.ts`. Change a
  rule in the JSON, never in a copy.
- A board with any scrub finding is not published.

## Tests

```
python3 -m unittest discover -s sitedata/tests
```

No test reaches the network or the Pi stores: publish tests use a fake
transport.
