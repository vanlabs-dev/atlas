# Proposal

## Why

The site told a crawler and a link preview almost nothing (engineering
audit 2026-12-07, task M3-7). It had a title and one description for
every page. It had no base address, no canonical link, no Open Graph
tags, no `robots.txt` and no sitemap. A link to a board pasted into a
chat showed the home page's description, and a crawler had to find the
boards by following the navigation.

## What Changes

- `web/src/lib/site.ts`: the site's address (`https://www.subnt.dev`,
  the host the bare domain redirects to), the list of pages, and one
  function that builds a page's metadata.
- The root layout sets `metadataBase`.
- Home and the four boards each carry a canonical link, an Open Graph
  card (title, description, address, site name, type) and a summary
  card for X. A board's description is its question from the board
  list.
- `web/src/app/robots.ts`: every crawler may read every page; the file
  names the sitemap.
- `web/src/app/sitemap.ts`: the address of each page.

Not changed: what any page shows. No image is added to the card.

## Capabilities

### Modified Capabilities
- `subnt-dev-site`: each page names its address and its card; the site
  serves `robots.txt` and `sitemap.xml`.

## Impact

- New: `web/src/lib/site.ts`, `web/src/app/robots.ts`,
  `web/src/app/sitemap.ts`, `web/tests/metadata.test.ts`,
  `web/tests/served/metadata.test.ts`.
- Changed: `web/src/app/layout.tsx`, the five `page.tsx` files,
  `web/tests/served/headers.test.ts`, `web/README.md`,
  `docs/decisions.md`.
- The push deploys the site on Vercel. The Pi is not involved.
