# web

The subnt.dev site: a home page that explains Atlas, the subnet screener,
and four boards (mining triage, fleet attention, network pulse, runtime
upgrades). Next.js
16, Tailwind v4, Three.js for the home page field. Design record:
[DESIGN.md](DESIGN.md).

## Run

```
npm install
npm run dev        # http://localhost:3000
npm test           # fixture scrub, allowlist, board type check, export args, data-age tests
npm run test:build # build, then check every served file for dropped fields
npm run lint
npm run typecheck  # generates the route types first
npm run build
npm run check:browser  # state, phone and security policy checks in a real Chromium; see the script's header
```

Node 22 or newer. CI runs the lint, the typecheck, `npm test` and
`npm run test:build` on every push (`.github/workflows/tests.yml`). The
Python side of the repo does not use this directory, and the runtime
upgrade job may not edit it.

## Data

Every page reads through `src/data/` (one module per board, types in
`types.ts`). Each module reads its board from Supabase at request time
(`src/data/source.ts`): the Pi publisher uploads the boards hourly, and
the site refreshes its cached copy every 15 minutes, so new data needs no
commit, push or deploy. If a refresh fails, Next keeps serving the last
good page. With no store settings, or when the store cannot be read
during the build, the pages use the committed fixtures.

| Variable | Where | Purpose |
|---|---|---|
| `SUPABASE_URL` | Vercel (Production, Preview) | Project URL, `https://<ref>.supabase.co` |
| `SUPABASE_PUBLISHABLE_KEY` | Vercel (Production, Preview) | Read-only public key (`sb_publishable_...`); server-side only, never sent to the browser |
| `SITEDATA_REVALIDATE_SECONDS` | Local tests only | Overrides the 15-minute refresh |

Board data is built in one place: `sitedata/` at the repository root
(see `sitedata/README.md`). It reads the latest stored pass of each input,
builds every record from the field allowlist in `sitedata/allowlist.json`,
rounds non-integer numbers to four significant digits, and bins daily
commits with the activity metric's own reader, bot patterns and window
rule, so the last 7 and 30 bins sum to the board's counts.

The committed fixtures in `src/data/fixtures/` are the fallback copy of
those boards. They do not carry the site's data, so they need refreshing
only when the fallback should be newer. Refresh them from the Pi (read-only; the Pi checkout must
have `sitedata/`):

```
node scripts/export-fixtures.ts --out /some/scratch/dir pi@<host>   # rehearsal (or set ATLAS_PI_TARGET)
node scripts/export-fixtures.ts pi@<host>                           # committed fixtures
npm test
npm run test:build
```

`--out` writes a rehearsal and refuses the committed fixture directory.
The site is public, so the data is subnet-level only: no holdings,
hotkeys, wallets or addresses, and no rent, net income, payback or
hardware band (`BANNED_SOURCE` in `sitedata/allowlist.json`). `npm test`
fails on anything shaped like a token, an address, an IP or an internal
host (`sitedata/scrub.json`). `npm run test:build` builds the site and
fails if a dropped field reaches any served file. Each committed fixture
change publishes through Vercel: get the operator's yes first.

The data layer (`src/data/fields.ts`) passes each page only its typed
fields, whatever a stored board or fixture holds. Each field has a type
tag that the typecheck ties to its TypeScript type, and
`src/data/boards.ts` checks every value against it. A board with one
value of the wrong type is refused whole: the store read fails, so the
page keeps its last good copy (the committed fixture in a build), and
the build log names the bad field. A page that still throws while it
renders shows `src/app/error.tsx`.

Pages show when their data was produced, and a stale label past 48
hours (6 hours on the screener, whose pass is hourly). The server HTML
computes the label from when the page read its data; the browser
recomputes it on load.

## Subnet logos

Each subnet owner writes a logo address into the chain identity. The Pi
fetches those images once a day, checks them and stores them in the
Supabase table `subnet_logos` (`sitedata/README.md`, "Logos"). The site
never asks an owner's host for anything.

- `src/data/logos.ts` `getLogos()` reads which subnets have a logo
  (netuid, type, content hash; no image), cached like a board. With no
  store, no table, or a failed read it answers "none": every page then
  shows letter tiles. A failed logo read never fails a page.
- `src/app/logos/[netuid]/[hash]/route.ts` serves one image. The address
  holds the first 16 hex characters of the image's hash, so a served
  logo never changes and is cached for a year; a new image has a new
  address. Before a byte is served, `src/data/logos-core.ts` checks the
  hash, the type (PNG, JPEG, WebP, SVG), the size (1 MiB) and the first
  bytes, and refuses an SVG that holds script. A mismatch is a 404 for
  60 seconds; a store that is down is a 502, not cached.
- `src/components/subnet-logo.tsx` shows it. A raster logo goes through
  `next/image` (32 and 48 pixels wide); an SVG is shown as stored.
  `next.config.ts` lets the optimizer resize `/logos/**` and nothing
  else, local or remote.
- The mock store (`scripts/mock-store.mjs`) holds three logos: a PNG on
  subnet 3, an SVG on subnet 4, and an SVG with script on subnet 5 that
  the site must refuse.

## The screener

`/screener` is four shortlists and one table of every subnet, read from
the `screener` board (`src/data/screener.ts`). The figures and their
rules are in `docs/screener-metrics.md` at the repository root; the page
computes nothing but the order of the rows, each figure's percentile,
which rows pass a shortlist's test, a filter or a search, each figure's
place among the subnets, and the length of each mark.

- `src/lib/screener.ts` holds every word and rule of the page as pure
  functions with tests (`tests/screener.test.ts`): the 17 columns and
  the three views of six (`COLUMNS`, `VIEWS`), the figures of the panel
  with their source, the words for each absent reason and each change
  kind, the sort, the view, the filters, the search, the marks and the
  open row.
- `src/components/boards/screener-board.tsx` holds the one choice the
  shortlists and the table share: the list whose test filters the
  table. `screener-table.tsx` is the table's client component: the
  tools (search, filters, views), the rows with their marks, and the
  panel. It renders the state and keeps no rule of its own.
- To add a column, add it to `COLUMNS`, put it in a view in `VIEWS`
  (six columns a view, in the order of `COLUMNS`), and give it a scale
  in `mark` or leave it without one. To add a filter, add it to
  `FILTERS`: its label must state its test.
- A mark is a fixed scale for each column (`mark`), so a length means
  the same in every pass. The pool's scale is the one that reads the
  board: its full length is the largest pool (`poolScale`).
- `src/lib/shortlists.ts` holds the shortlists as pure functions with
  tests (`tests/shortlists.test.ts`): the four tests with their bounds
  (`SHORTLISTS`), the rows that pass (`shortlistRows`), what stands out
  about one subnet (`standouts`: among the 10 highest or lowest of a
  figure, a tie counted whole, plus the set flags) and the open entry.
  To change a test or add a list, edit `SHORTLISTS`; the page, the
  served test and the browser checks read the list ids from it.
  `src/components/boards/screener-shortlists.tsx` renders them.
- A figure that the pass could not give is `null` with a reason. The
  cell shows a dash, never a zero, and sorts last in both directions.
  The panel states the reason in words.
- The site marks one fact as bad: an owner share of 33%, the most the
  chain allows
  (`OWNER_SHARE_WARN_PCT`, `ownerWarning`, `warnedSubnets` and
  `changeWarns` in `src/lib/screener.ts`). It is computed from
  `ownerSharePct` on the board, so the bound changes in one place and
  needs no Pi deploy. A warned subnet is in no shortlist
  (`shortlistRows`). Every page that names a subnet reads the warned
  set (`src/data/warnings.ts`) and puts a dot after the name, with one
  line that says what the dot means (`src/components/warn-dot.tsx`).
- A flag on a figure states the reading: `flagReading`, `flagWords`
  and `changeText(change, row)`. `listedChanges` drops a flag entry
  that repeats another entry of the same subnet, and `groupChanges`
  gives the page one entry per subnet, the warned first.
- The page shows no score or rating of a subnet, no order of subnets
  other than by one figure, and no buy or sell label.
  `tests/served/payload.test.ts` checks the built page for both, and
  that the payload holds only the typed fields.
- `changes` is `null` when no comparison pass exists. The page then says
  so; it does not say that nothing changed.

The live board seldom holds a conflicting row, and holds no change list
in the first 24 hours of passes. `scripts/mock-store.mjs` stands in for
the store with a test board that plants every worst case; its header
gives the three commands. `npm run check:browser` runs its conflicting,
absent and change-entry checks only against that board, and prints a
note against any other.

## State machines

Every part of the site that has states names them in one place. The rules
are pure functions with tests (`tests/state.test.ts`), the components only
send events and render the state, and the state on show is published in
the DOM so a person, a test or an agent can read it.

| Machine | States | Rule | Read it in the DOM |
|---|---|---|---|
| Field stage mode | `fly`, `overlay`, `swipe`, `still`, `flat` | `src/state/flight-mode.ts` (the head script and the rule are tested against each other; the script writes the mode again if it is cleared) | `html[data-flight]` |
| Site path | the route as the browser shows it (`/index` is `/`) | `src/state/site-path.ts` (`sitePath`) | `aria-current` on the bars, the header clock |
| Field lifecycle | `loading`, `live`, `flat` | `src/components/home/flight.tsx` | `.figure[data-field]` |
| Field story | `hero`, `rows`, `days`, `moving` | `src/state/flight-story.ts` | `.stage[data-scene]`, `.pager [aria-current]` |
| Lead panel tab cycle | `cycling`, `held`, `offscreen`, `taken`, `still` | `src/state/lead-cycle.ts` (reducer) | `.leadp[data-cycle]` |
| Lead chart draw | `pre`, then drawn | `src/components/home/lead-panel.tsx` | `.chart[data-draw]` |
| Arrival motion | server markup, `armed`, `shown` | `src/components/home/reveal.tsx` | `[data-reveal]` |
| Count-up figure | resting on the final value, counting | `src/components/home/reveal.tsx` (`CountUp`) | the figure's text |
| Fleet tier tab | source `default`, `link`, `visitor` | `src/state/fleet-filter.ts` | `[data-filter]`, `[data-filter-source]`, `tr[data-linked]` |
| Screener sort | a column and `asc` or `desc`; first `poolTao:desc` | `src/lib/screener.ts` (`sortStep`: the same column flips, another starts largest first; `sortRows`: absent last, ties by netuid) | `table[data-sort]`, `th[aria-sort]` |
| Screener view | `market`, `trading` or `risk`, held with the sort; first `market` | `src/lib/screener.ts` (`pickView`: the sort holds when the view shows its column, else the view's first column leads; `pickColumn`: a column of another view brings its view) | `table[data-view]`, `aria-pressed` on each view button, `[data-off]` on the columns out of view |
| Screener filters | a search text, a set of the five tests, and one shortlist or none | `src/lib/screener.ts` (`screenRows`, `matches`, `toggleFilter`; a linked subnet stays in), `src/lib/shortlists.ts` (`inShortlist`) | `aria-pressed` on each `[data-filter]`, `[data-list-chip]`, `.screener-section[data-list-filter]`, `.screener-bleed[data-shown]`, `[data-rows-none]` |
| Screener open row | one netuid or none; source `none`, `link`, `visitor` | `src/lib/screener.ts` (`openRow`: `/screener#sn-64` opens a row, the newer of the link and the visitor's last action wins; `toggleRow`) | `.screener-bleed[data-open]`, `[data-open-source]`, `aria-expanded` on each row's button, `tr[data-panel]` |
| Screener shortlist entry | one entry (`list:netuid`) or none | `src/lib/shortlists.ts` (`toggleEntry`: the same entry closes, another replaces it; a list cut back to its first 4 closes its entry) | `.shortlists[data-open]`, `aria-expanded` on each entry, `[data-why]`; `[data-list][data-pass]`, `[data-all]` |
| Mining scan filter | `all`, `possible`, `needs-gpu`, `other` | `src/lib/mining.ts` (`inMiningFilter`) | `[data-filter]` |
| Mining standing | `cut`, `ranked`, `unrated`, `unlisted` | `src/lib/mining.ts` (`standing`) | `tr[data-standing]` |
| Block clock | `none`, `pending`, `ticking` | `src/data/block.ts` (`blockReading`) | `[data-clock]` on the header readout |
| Data age | clock `read` or `live`; status `fresh` or `stale` | `src/data/freshness.ts` (`dataAge`) | `[data-age]`, `[data-clock]` |
| Board read plan | `fixture`; `store` failing to `fixture` (build) or `throw` (serving) | `src/data/source-core.ts` (`readPlan`) | server only |
| Pending upgrade | `waiting`, `unreleased` | `src/lib/upgrades.ts` (`pendingView`) | server only |
| Vercel build step | build, skip | `scripts/vercel-ignore.sh` (`tests/vercel-ignore.test.ts`) | build log |

Server markup must not differ from the browser's first render. A mismatch
makes React render `<html>` again, which clears `data-flight`. Vercel
prerenders the home page as `/index`, so read the path only through
`sitePath`, and run `npm run check:browser -- https://www.subnt.dev`
after each deploy: a local build does not show this.

To add a state: add it to the type, let the compiler show every place that
must handle it, add a test line, then style it from the attribute. Do not
add a boolean beside a machine: two booleans are four states, and one of
them is usually a bug. Next keeps a visited page alive off screen, so state
survives navigation and two pages can hold the same `id`: look a row up
inside its own table, never by document id.

## The phone

Below `md` the site is its own composition (DESIGN.md, "The phone"): the
boards are in a bottom bar, the top bar is one row, board tables are lists
of rows, filters are one sticky row, and the home field's three statements
are a strip that moves the camera. All of it is CSS on one markup, so a
link to a row works at any width. The screener's list shows the name,
the 7 day change and the flag count; a native select orders it, since
the header row is not on screen, and a tapped row opens the same panel.
The search and the five tests work there too; the views do not show.

## Security headers

`src/lib/security-headers.ts` holds the headers every route is served with
(`next.config.ts`): a Content Security Policy, HSTS, `nosniff`, a referrer
policy, no framing, and a Permissions Policy for the device features the
site does not use.

`next.config.ts` has two header rules. Every page and file has the policy
described below. A subnet logo (`/logos/...`) has the same headers with a
policy of its own, `default-src 'none'; style-src 'unsafe-inline'; sandbox`:
a logo is an image an owner chose, and a visitor who opens its address
must get a document that loads nothing and runs nothing. A rule in
`next.config.ts` wins over a header a route sets, so the policy is set
there and not in the route.

The pages are prerendered and carry their data in inline scripts that
change with the data, so the policy cannot use script hashes, and a nonce
would need a fresh render for every request. Inline script elements stay
allowed. Around them the policy allows this origin only: no outside
script, no eval, no inline event handler, no request to another origin, no
frame, no plugin, no base URL.

Trusted Types closes the rest in a production build. The first inline
script of every page sets one policy that passes script URLs of this
origin and nothing else. The browser then refuses a string written to a
markup sink, so markup that reaches the page cannot turn into code. A
browser without Trusted Types keeps the other rules.

Rules that follow:

- Do not write markup strings, and do not add an inline event handler
  attribute. Both are refused at run time. ESLint and
  `tests/markup.test.ts` already ban them in `src/`.
- A script, style, image, font or request from another origin needs a
  line in the policy first. Add the origin to the one directive that
  needs it.
- After a Next.js or React upgrade, run `npm run check:browser` against a
  local build. A framework change that writes markup at run time shows
  there as a policy violation, not in `npm test`.

`tests/headers.test.ts` checks the policy text and runs the policy
script. `tests/logos.test.ts` checks the logo policy and that the two
rules divide the paths between them. `tests/served/headers.test.ts`
starts the built site and reads the headers on every kind of route, a
logo address among them. `npm run check:browser` loads every page,
uses every control, and then writes hostile markup to prove it stays inert.

## Metadata

`src/lib/site.ts` holds the site's address (`https://www.subnt.dev`; the
bare domain redirects there), the list of pages, and `pageMetadata`,
which builds one page's canonical link and link card (Open Graph, and a
summary card for X). A page that sets `openGraph` replaces its layout's
object whole, so each page builds the full card; the root layout sets
only `metadataBase`, the title template and the default description.
The card has no image.

`src/app/robots.ts` lets every crawler read every page and names the
sitemap. `src/app/sitemap.ts` lists the address of each page. A new
`page.tsx` must be added to the page list: `tests/metadata.test.ts`
compares the list with the files, and `tests/served/metadata.test.ts`
reads the built head of each page.

## Deploy

Vercel, project root `web/`, production from `main`. `vercel.json` runs `scripts/vercel-ignore.sh`,
which skips the build when nothing under `web/` changed since the last
deployed commit, and builds when that commit is unknown or the commit
message holds `[build]`. Vercel runs the step on dashboard redeploys
too, so after changing only environment variables, push a commit with
`[build]` in its message (an empty commit is fine). Only code
changes deploy: data reaches the site through Supabase. Publisher
changes under `sitedata/` do not trigger a build.
