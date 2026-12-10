# Design

## Context

The chain identity (`SubnetIdentitiesV3`) carries `logo_url`, free text
the subnet owner writes. On 2026-12-10, 117 of 131 identities had one,
all `https`, on about 100 hosts. A dry run of the checks below accepted
100: 81 PNG, 9 JPEG, 7 SVG, 3 WebP, 5.2 MB in all, median 14 KB.
Refused: 7 dead addresses, 5 that are not an image, 4 over the size
limit of the time (512 KB), 1 over 4,096 pixels.

The site's pages allow images from their own origin only
(`img-src 'self' data: blob:`).

## Goals

- A logo before each subnet name, on every page that names a subnet.
- No request from a visitor's browser to a host the site does not own.
- An owner cannot use the logo to reach the Pi's network, to run script
  on subnt.dev, or to fail a publish.

## Non-goals

- No logo for the root network. No logo in the Telegram alerts.
- No resize on the Pi (standard library only).

## Decisions

### D1. The Pi fetches, the store holds, the site serves

The Pi already reads the chain and writes the hosted store. A new table
`public.subnet_logos` holds one row per subnet: content type, content
hash, hash of the source address, the image in base64, and the time of
the last check. Public read, publisher write, as for `boards`.

The address itself is not stored: only its hash, which is enough to see
a change.

Alternatives: loading from the owner's host (needs `img-src https:`,
gives each owner every visitor's address); a proxy on Vercel that
fetches on demand (an open fetch to owner-chosen hosts from the site's
own servers, on the request path).

### D2. A job of its own, once a day

`python3 sitedata/atlas_sitedata.py logos`, with `atlas-sitelogos.timer`
at 04:40. It is not part of the hourly `publish`: a slow or dead owner
host must not delay a board or raise the publish alert.

A subnet is fetched when it has no stored logo, when its address
changed, or when its stored logo is older than 7 days. A stored logo is
removed when the subnet has no address any more, or when a changed
address cannot be fetched (the old image belongs to the old address,
and a netuid can pass to a new subnet). A host that is down keeps its
stored logo.

A refused logo is one line in the journal and does not fail the run. A
failed chain read or store write exits non-zero. A read that would
remove more than half of the stored logos (5 or more) changes nothing
and fails: that is a bad read, not the owners.

### D3. Checks on the address and the fetch

- `https` only, default port, no credentials, a host name with a dot,
  not an IP literal, ASCII, at most 1,024 characters.
- Every address the name resolves to must be global
  (`ipaddress.is_global`, IPv4-mapped included). The connection goes to
  the checked address, with the certificate verified against the name,
  so a second lookup cannot answer with a private address.
- Redirects are followed by hand, at most 3, each with the same checks.
- 10 seconds per socket read, 20 seconds per logo in all (an alarm, so
  a host that sends a byte at a time is cut off).
- A generic `User-Agent` with no project name.

### D4. Checks on the image

The type comes from the first bytes, never from the response header.
PNG, JPEG, WebP and SVG pass. Refused: over 1 MiB (SVG: 128 KiB), wider
or taller than 4,096 pixels, animated, and an SVG that holds a
`script`, `foreignObject`, `iframe`, `embed` or `object` element, an
event handler attribute, a `javascript:` address, an entity
declaration, or a `use` of another host.

The site repeats the type and SVG checks before it serves a row.

### D5. One address per image, cached for a year

`/logos/<netuid>/<first 16 hex of the content hash>`. A new image has a
new address, so the answer is `immutable` for a year. A hash that does
not match the stored row is 404 for 60 seconds. A store that is down is
502 and not cached.

Raster logos go through `next/image` (two sizes, 32 and 48 pixels wide):
a 1 MB source must not be sent for a 20-pixel tile. `images.localPatterns`
allows `/logos/**` only and `remotePatterns` is empty, so the optimizer
resizes nothing else. An SVG is served as stored (`unoptimized`).

### D6. A header rule of the route's own

A logo is shown only in an image element, where no script runs. A
visitor can still open its address. The route has the policy
`default-src 'none'; style-src 'unsafe-inline'; sandbox`, set in
`next.config.ts`, because a header rule there wins over a header the
route sets. The page rule now leaves `/logos/` out.

### D7. One mid-grey tile, a letter when there is no logo

Some logos are black on a clear ground and some are white: on a contact
sheet of the 103 fetched logos, only a mid tone showed all of them in
both schemes. The tile is `#8d8d92` in both. A subnet with no logo has
an outlined tile with the first letter or digit of its name, so a list
keeps one left edge. The tile is decoration and hidden from assistive
technology.

### D8. A failed logo read never fails a page

`getLogos()` answers "none" with no store, with no table, and on any
failed read. So the site can ship before the migration and before the
first run of the job.

## Risks

- The Pi's address is visible to about 100 owner-chosen hosts. They
  already see every explorer visitor.
- An image decoder fault in the resize step (`sharp`, in Next.js). The
  size and pixel limits bound the input; the optimizer answers from its
  own sandboxed response.
- A logo can be offensive. The site shows what the owner put on chain,
  as every explorer does. Removing the row removes it until the next
  weekly check; no block list exists yet.
