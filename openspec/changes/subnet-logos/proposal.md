# Proposal

Approved: 2026-12-10 (owner). The owner asked for subnet logos next to
names and chose to copy them to the site's own origin, over loading them
from each owner's host.

## Why

A subnet name alone is slow to find in a list of 136. Every explorer
shows the owner's logo beside it. The logo address is in the chain
identity, on about 100 different hosts. Loading it from there would send
each visitor's browser to hosts the site does not control, which the
site's content policy forbids and its browser checks prove does not
happen.

## What Changes

- A new daily job on the Pi reads each subnet's `logo_url` from the
  chain identity, fetches the image under strict checks, and stores the
  ones that changed in a new table of the hosted store.
- The site serves each stored logo from its own route and shows it
  before the subnet's name on the screener, mining, fleet, network and
  home pages. A subnet with no usable logo shows the first letter of its
  name on the same tile.
- The content policy of the pages does not change: no image comes from
  another origin.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `site-data-publish`: the publisher also copies subnet logos.
- `subnt-dev-site`: the pages show a logo before a subnet name, served
  by the site itself.

## Impact

- `livedata/atlas_live_codec.py`: a codec for the `logo_url` field of
  `SubnetIdentitiesV3`.
- `sitedata/`: `logos.py`, the `logos` command, a unit and a daily timer,
  the migration `supabase/003_subnet_logos.sql`.
- `telegram/atlas_health.py`: the new timer is watched (30 hours).
- `web/`: a logo list and a logo route, `next/image` for the resize, a
  header rule for the route, the `SubnetLogo` component on five pages.
- Operator steps, in this order: apply the migration, deploy to the Pi,
  enable the timer. The site works before each step: with no table or no
  row it shows the letter tiles.
- Cost: the Pi contacts about 100 owner-chosen hosts once a week each.
  Vercel resizes each raster logo once per size (two sizes), then serves
  the copy from its cache.
