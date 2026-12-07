# Design

## Decisions

### D1. The address is `https://www.subnt.dev`

`https://subnt.dev` answers with a 308 redirect to the `www` host. A
canonical link or a sitemap entry that names the bare domain would send
every crawler through that redirect, so the constant is the host that
serves the page. A test holds it to one `https` origin with no path.

### D2. Each page builds its whole card

Next.js merges metadata between a layout and a page one level deep: a
page that sets `openGraph` replaces the layout's object whole. A card in
the root layout would therefore give every board the home page's address
and title. `pageMetadata` builds the full card for one page, and the
layout keeps only what all pages share (`metadataBase`, the title
template, the default description). The error page and the not-found
page get no card and no canonical link.

### D3. A board's description is its question

The board list already holds one line per board ("Where can a new miner
still earn?"). That line becomes the page's description and the card's
description. No new copy is written.

### D4. No image

A card image is a design decision and the site has none drawn. The card
is text, with `twitter:card` set to `summary`. An image is one field in
`pageMetadata` when the owner has one.

### D5. The sitemap gives addresses only

The boards change when the Pi publishes data, not when the site
deploys, so a build-time date would be wrong within the hour. The file
lists the five addresses and no date, change rate or priority. The
list is the one the tests compare with the `page.tsx` files on disk.

### D6. The canonical link and the content policy

The served-file test refuses any tag that loads from another origin. A
canonical link holds a full address and loads nothing. The test now
passes that one tag, and only when it names the site's own address.

## Not in scope

A card image, structured data (JSON-LD), and per-subnet pages (the site
has none).
