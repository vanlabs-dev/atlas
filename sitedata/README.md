# sitedata

Builds the public subnt.dev boards (mining, fleet, network, upgrades,
screener) from the Atlas stores. It is the only place where site data is composed.
The Pi publisher and the committed web fixtures both come from it
(change: `supabase-data-layer`). It also copies each subnet's logo to the
hosted store (change: `subnet-logos`).

## Commands

Run from the repository root:

```
python3 sitedata/atlas_sitedata.py compose   # print the boards as JSON
python3 sitedata/atlas_sitedata.py publish   # upload changed boards to Supabase
python3 sitedata/atlas_sitedata.py logos     # copy new and changed subnet logos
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

## Logos (change: `subnet-logos`)

`logos` reads each subnet's `logo_url` from the chain identity
(`SubnetIdentitiesV3`, one finalized block, keyless), fetches the image,
checks it, and upserts it into the Supabase table `subnet_logos`
(`supabase/003_subnet_logos.sql`). The site serves it from its own
origin, so no visitor's browser calls an owner's host.

The address and the image are owner-controlled input. `logos.py` trusts
neither:

- **Address.** `https`, default port, no credentials, a host name (not
  an IP literal), ASCII, at most 1,024 characters.
- **Host.** Every address it resolves to must be public. The connection
  goes to the address that was checked, with the certificate verified
  against the name.
- **Redirects.** Followed by hand, at most three, each checked the same
  way.
- **Time and size.** 10 seconds per read, 20 seconds per logo in all,
  1 MiB (SVG: 128 KiB), 4,096 pixels a side.
- **Type.** From the image's bytes, never from the response header: a
  still PNG, JPEG, WebP or SVG. An SVG that holds script, an event
  handler, a `javascript:` address, an entity declaration or a reference
  to another host is refused.

What a run does:

- It fetches a subnet with no stored logo, with a changed address, or
  with a stored logo older than 7 days. The rest cost no request.
- It never stores the address, only its hash.
- A refused logo is one line of output (`SN 12: refused (host answers
  HTTP 404)`) and does not fail the run. The site shows that subnet's
  first letter.
- A host that is down keeps its stored logo. A changed address that
  fails removes it: the stored image belongs to the old address.
- It exits 1, with the stored logos unchanged, when a credential is
  missing, when the chain cannot be read, when the store rejects a
  write, or when the read would remove more than half of the stored
  logos.

On the Pi, `systemd/atlas-sitelogos.timer` runs it daily at 04:40, apart
from the hourly `publish`: an owner's slow host cannot delay a board.
The health watch pages when the timer has not fired for 30 hours.

Apply `supabase/003_subnet_logos.sql` before the first run. Until then
the job fails on its first read of the table and the site shows letters.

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
| `logos.py` | Subnet logos: address, fetch and image checks, and the sync with the hosted store; every network call is an argument |
| `allowlist.json` | Field allowlist (site field to source field), banned source-field pattern, day series, public signal classes |
| `scrub.json` | Leak rules: tokens, IP addresses, hosts, private addresses, dropped or rent-bounding fields, em dashes |
| `supabase/001_boards.sql` | The `boards` table: public `SELECT`, no public write (row-level security) |
| `supabase/002_screener_board.sql` | The name check gains `screener` |
| `supabase/003_subnet_logos.sql` | The `subnet_logos` table: public `SELECT`, no public write |
| `systemd/` | `atlas-sitedata.service` and `.timer` (hourly boards), `atlas-sitelogos.service` and `.timer` (daily logos) |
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
