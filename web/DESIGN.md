# subnt.dev design

Approved: 2026-11-02 (owner, comp D "Flight and instrument"). It
replaces comp F, "Strata as an instrument" (2026-10-30), across the
whole site.

Reference comp: `docs/explore/home-motion/d-combined.html`, with the
picker `index.html` beside it (real
fixture data; screenshots beside it). It is a picture of the system,
not code to copy. Comps A to C and the comp F stills stay beside it for
history.

## History

- First build: `design-taste-frontend` direction "One motif", bottle
  green and gold, General Sans. Rejected by the owner as flat and
  boring, with a two-colour system that did not work.
- Comps A (Instrument), B (Telemetry), C (Aurora) and D (C's layout in
  A's colours) were rendered on real data. B was rejected. D was
  rejected for AI tells: the "X, watched" headline formula, the italic
  serif keyword, and a generic aurora background.
- E ("Strata") replaced those after research into 2026 AI-default
  patterns. Once built it read as distinctive but not excellent. F
  ("Strata as an instrument") kept E's identity and fixed those, and
  shipped on 2026-10-31.
- 2026-11-02: the owner found F not top of the line and asked for
  modern, motion-forward options. Research (Anthropic's Opus 5.5 guide:
  name the banned patterns; 2026 motion practice: one data object that
  moves for a reason) led to comps A "Re-sort", B "Fly-through" and C
  "Live instrument". The owner liked B's flight but found it flat once
  the motion ended, liked C's board hover, and asked to combine them
  with the look of the subnt trader design
  (`subnt-trader/web/design/home-options/b-lead-setup.html`). That is
  comp D. On review the owner found the red field overwhelming: red is
  now the accent only, and rises are green.

## Owner decisions, 2026-11-02

- Archivo replaces Newsreader and Schibsted Grotesk, site-wide.
- Red is the accent only: the main action, tab lines, head-tier marks,
  the band underline, falls. Never a whole field.
- Green is allowed for rises, and for nothing else. This overrides the
  green ban below for that one use.
- Dark is the target; a light scheme is derived and follows the system.
- The look applies to the whole site: header, footer and the four
  boards share the tokens.
- The brand is subnt.dev: the wordmark at the top left reads
  "subnt.dev" in Archivo display with a red dot, and page titles end in
  "| subnt.dev". Atlas is the system underneath that reads the data;
  copy names it as the reader, and the large "Atlas." closes every page
  in the footer.

## Rules relaxed from design-taste-frontend

The owner relaxed these house rules for this site:

- one scrim gradient behind the hero copy, for legibility over the
  field;
- a living background (the field), which the inspector may read as
  motion or decoration;
- `headline-lines`, `few-pictures`, `still-page`: pass
  `inspect.mjs --allow <rule>` for those rules only, and use a
  same-line `taste-skill-ignore` in lint;
- the inspector's `pinned-over-picture` warning: the flight's copy over
  the field is the concept;
- data panels on the home page (the lead panel, the band figures, the
  lists) carry `data-ui`: they are product fragments, and follow the
  app-screen rules inside. The boards are inspected with `--app`.

Added 2026-11-12 with the phone composition (the owner asked for a
phone-native site; these three follow from that and are open to a veto):

- `covered-text` at 390px only: the phone's bottom bar is fixed, so a
  heading passes under it while the page scrolls. The inspector exempts a
  top bar and not a bottom one. `npm run check:browser` proves the two
  bars are the only things that ever pass over large text, and that the
  last line of every page clears the bottom bar.
- the inspector's `side-scroll` warning on the home strip of statements:
  the strip is the phone's flight, one statement per view, with a pager
  that marks the position and steps it.
- the inspector's `numeric-align` warning on the boards at 390px: a table
  row is a list row there, and each figure sits under its own label.

Every other house rule still holds.

## Never use (AI tells)

- Headline formulas ("X, watched", "Transform your X", "The future of X").
- An italic or coloured keyword in a headline. Gradient text.
- Aurora or blurred colour blobs, glow, bloom, neon, background grids.
- Frosted glass on static cards.
- Geist, Inter, Instrument Serif, Space Grotesk.
- Pill badges and pill buttons, eyebrow labels above headings, pulsing
  "live" dots, scroll-reveal on every block, icon-topped feature cards,
  coloured borders on card tops or edges.
- The five Opus 5.5 defaults: a cream or off-white yellow ground, italic
  accent words, "01/02/03" labels, monospace labels, pill buttons.
- Teal, and green as a brand colour: it reads as taostats. Violet.

## Copy

- h1: "Atlas reads all N Bittensor subnets.", N being the registered
  subnets in the fleet board (128 until the limit rose to 160 on
  2026-11-23; it grows by one as each new subnet registers).
- Under it, one sentence with real figures from the data layer: "Code,
  chain and market, all from one Raspberry Pi. In the last 30 days
  it read {commits30} commits across {repos} repositories."
- "Code and price apart": Atlas ranks every subnet by commits in 30
  days and by price change in 7 days; the gap is code rank minus price
  rank, in places out of 100, and 40 or more counts as apart. Copy that
  shows the gap shows the 7-day price beside it, and says "places" or
  "ranks", never "points".
- A statement describes what is on screen. Never pair a picture of one
  ranking with a sentence about another.
- Plain, specific sentences. Digits, not words. No "we". No hype verbs.

## Type

- Archivo only (Google, variable, `wght` and `wdth` axes), loaded with
  `next/font/google` and `axes: ["wdth"]`.
- `font-display`: weight 820, width 92%, tracking -0.04em. The h1 at
  clamp(52px, 6.6vw, 118px), leading 0.9, tracking -0.045em.
- `fig` for large figures: weight 850, width 85%, tracking -0.045em,
  leading 0.86, as in the subnt trader band.
- Text 16 to 22px at 400 to 600; notes 14 to 15px; nothing under 13px.
- The width axis is part of the motion: board names widen to 122% on
  hover, watch-list names to 112%, and the footer wordmark widens from
  62% to 125% as it scrolls in.
- Proportional figures; numeric columns align right.

## Colour

| Role | Dark | Light |
|---|---|---|
| ground | `#0a0a0b` | `#f2f2f0` |
| s1 (panels, the boards field) | `#161618` | `#e7e7e4` |
| s2 (hover) | `#1e1e21` | `#dcdcd8` |
| rule | `#2c2c31` | `#cfcfcb` |
| ink | `#f1f1ef` | `#0d0d0f` |
| ink 2 | `#a3a0a6` | `#48484e` |
| ink 3 | `#8b8890` | `#5b5b61` |
| accent (marks, the action) | `#ff3b30` | `#e0261b` |
| accent 2 (red text), down | `#ff5147` | `#b5150c` |
| up (rises only) | `#3fcf7a` | `#0a6630` |
| band ground / ink | `#f1f1ef` / `#0a0a0b` | `#0d0d0f` / `#f2f2f0` |
| band underline | `#c8170e` | `#ff3b30` |
| logo tile | `#8d8d92` | `#8d8d92` |

- The ink is a neutral bone, not a yellow cream (the inspector checks).
- The band inverts the page: a light bar on the dark page, a dark bar on
  the light page, with a 6px red underline.
- The main button is red with dark text in dark, white text in light;
  both pass AA. Every text pair above passes AA (checked by script and
  by Lighthouse `color-contrast` in both schemes).
- Lanes and bar charts on the boards are ink, not accent.
- The logo tile is one mid grey in both schemes (see "Subnet logos").

## Width and shape

- Content runs to 1600px, centred, with a gutter of clamp(16px, 4vw,
  64px). The field and the bands run edge to edge.
- Header: one row at every width. 76px from md up, with the five links
  and the block readout; 56px on a phone, with the wordmark and the
  block readout, and the pages in the bottom bar.
- Buttons: solid, radius 3px, 48px tall. Secondary actions: an
  underlined text link. Panels: no border, no shadow; surfaces separate
  by tone. Rules only in tables and lists.

## The home page, in order

1. **The flight.** A Three.js field (one `InstancedMesh`): one row per registered subnet, in
   sediment order (no code at the back as dotted lines, then silent,
   then by 30-day commits, busiest at the front) by 90 days, newest on
   the right. Box height and tone follow `log1p(commits)`; head-tier
   rows in red. Flat Lambert shading, no bloom or glow. The days rise
   left to right once on load (1 s). On wide screens a 420vh stage
   holds while the scroll flies the camera through three stops, each
   with a statement that describes what is on screen: "One row for
   every subnet" (the quiet back), "90 days of commits" (how to read a
   mark, and what red means), "Where the code is moving" (the busiest
   front rows, naming the busiest subnet). Pointing lifts a row and a
   tag names it.
   Labels (dates, the today edge with "est. block N", names) are HTML
   projected from 3D. Phones: copy first, then the field as a figure,
   then the three statements as a strip, one per view. A swipe through
   the strip moves the camera between three views made for an upright
   screen (the whole field, low enough to read a mark's height, along
   the busiest rows), and the camera sways slowly on the view it rests
   on. Reduced motion: still, statements stacked. No WebGL: drawn flat.
2. **The band.** The month's commits as a large figure that counts up,
   a proportional bar of who wrote them (opens left to right), and four
   figures with the estimated block. On phones a legend replaces the
   names in the bar.
3. **The lead panel.** The top 3 of the fleet board as tabs that advance
   every 8 s while in view (a red line fills under the tab), until the
   visitor takes over. Each: name, why it ranks, the 7-day price as the
   large figure (30-day beside it), 90 days of commit bars (last 30 in
   red) with a running total, and five figures ending with the gap
   ("Code against price"). Pointing at the chart reads one day.
4. **Next on the board.** Rows 4 to 12, each with five squares (code
   this week, code this month, three or more authors, price up over 30
   days, emission route visible) that fill in green row by row.
5. **Four boards** on the s1 field. Names widen and turn red on hover.
6. **Three columns:** gone cold (days since the last commit), busiest
   this week (green sparklines that draw in), runtime upgrades (gaps
   between specs as bars).
7. **What it reads**, then the footer: the name returns at full width
   and widens as it scrolls in.

## Motion list

1. The flight: load rise, scroll camera, hover lift, the phone's swipe
   camera and sway, the block clock.
2. Once-on-arrival data motion: count-ups, the band bar, the lead
   chart, the squares, the sparklines, the upgrade gaps. Each is the
   data drawing itself, never a fade-up on a section.
3. The lead panel's tab cycle.
4. Width-axis hovers and the footer wordmark.
5. Hover and press feedback: colour, background tone, scale 0.98.
6. The screener: the change list's arrival and the row panel's fade
   (see "Screener"). Nothing else on that page moves: a shortlist entry
   opens and closes at once.

Rules: transform, opacity and stroke only. Server markup is the
finished state; the client arms a start state only below the fold.
Reduced motion keeps every finished state and stops the cycle, the
sway and the flight.

## Engineering notes

- The stage mode (fly, overlay, swipe, still, flat) is decided once, by
  an inline head script that writes `data-flight` on `<html>` before
  first paint from the width (900px), `prefers-reduced-motion` and a
  WebGL probe, and again when one of them changes. The styles and the
  Flight component both read that attribute: no layout jump after
  hydration, and a tablet that turns rebuilds the field in the new mode.
  The rule is `src/state/flight-mode.ts`. Without script the page has no
  mode: copy and statements, no field.
- Every part with states has them named and tested: README, "State
  machines".
- Next 16 keeps pages alive in React Activity: effects re-run on the
  same DOM. The flight creates a fresh canvas per mount, disposes the
  renderer, geometries and materials, and releases the context on
  cleanup.
- Three.js loads with `import("three")` inside the effect, out of the
  first bundle. Versions are pinned exactly.
- Field colours come from `--field-*` CSS variables and repaint on a
  scheme change.

## The phone

Below md the site is its own composition, not the desktop squeezed.

- The pages (Home, the screener and the four boards) are a bottom bar
  in thumb reach, six tabs with the short labels of
  `src/components/boards.ts`. Each tab is as wide as its label plus an
  equal share of the room left, never under 44px, and the type steps
  down to 11.5px at 320px, so no label meets its neighbour:
  a plain bar one tone above the page (s2), text only, 56px plus the
  home-bar inset, the 2px accent line over the page on show. No icons,
  no glass, no pill. The page keeps the same room free at its end.
- The page draws under the notch (`viewport-fit=cover`); the bars and
  the gutters add the safe-area insets.
- Hover is for pointers: every hover style sits behind `(hover: hover)`,
  and every row, tab and button has an `:active` state for a thumb.
  Touch targets are 44px or more.
- Home: the main action is a full-width button, 52px. The lead panel
  runs edge to edge with three equal tabs; a sideways drag across its
  chart reads the days. "Next on the board" rows are two lines: the name
  with its figure, then the last commit with the squares. "What it
  reads" is a list.
- Boards: below 640px a table is a list of rows. Every field stays: the
  name with its key figure, a line of words, then a strip of labelled
  figures. The filter is one row that scrolls sideways inside itself and
  sticks to the top while the list scrolls. The network vitals are a
  list with the figure on the right.
- Screener hovers also need a fine pointer (`(hover: hover) and
  (pointer: fine)`): some Android phones report hover with a finger.
  Its controls take `touch-action: manipulation` and their labels do
  not select on a long press; a subnet name does, since it is content.
- Screener: the one exception to "every field stays". A row is the
  name, the 7 day change and the flag count; every other figure is in
  the row's panel, one tap away. The order control is a native select
  with a direction button, in one row that sticks to the top; it stands
  for the views, which a list has no use for. Above it are the search
  (44px, 16px type) and the tests in one row that scrolls sideways
  inside itself. A list row has no marks. The shortlists are one list
  under the other, and an entry is 56px tall or more.

## Boards (mining, fleet, network, upgrades)

- Same tokens and type. Shell: the top bar (the subnt.dev wordmark,
  five links, the block readout on the boards). Each board: an Archivo
  title, one finding sentence, the data age and stale label, then the
  content. Tables with rules, right-aligned numbers, ink activity lanes.
  Filters: text tabs with an accent underline as wide as the label.

## Subnet logos

A subnet's logo stands before its name in every list and table that
names a subnet: the screener (shortlists, change list, table), mining,
fleet, network and the two home lists (change: `subnet-logos`).

- **One tile.** 20px square, `--radius`, 9px before the name. Never a
  second size on a page.
- **The tile is `#8d8d92` in both schemes.** Owners' logos are opaque,
  black on a clear ground, or white on a clear ground. On a contact
  sheet of the 103 logos fetched on 2026-12-10, a white tile hid the
  white ones, a dark tile hid the black ones, and only a mid tone showed
  all of them. Most logos cover the tile.
- **No logo, one letter.** A subnet with no usable logo has an outlined
  tile (1px `--rule`, on the band `--inv-line`) with the first letter or
  digit of its name in ink 3, or nothing when the name has none. The
  list keeps one left edge.
- **Decoration.** The name is beside it, so the tile is hidden from
  assistive technology and the image has an empty `alt`.
- **The site's own origin.** The image address is `/logos/<netuid>/<hash>`
  (README, "Subnet logos"). No page may hold an image address of another
  host, and `img-src` stays `'self' data: blob:`.
- **A `b` element**, not a span: the phone lists style the spans of a
  name cell.
- **No motion.** A logo does not fade in.
- In the mining and fleet tables the netuid has a width of three digits,
  so the tiles stand in one column.

## Screener

One page for two jobs: see which subnets pass a stated test, and
compare every subnet on the same figures, then open one. It follows the
board rules above, with these additions. The owner chose this look on
2026-12-10 from two sets of renders
(`docs/greenfield/subnet-screener/renders/`): the site's own devices
give the page its hierarchy. On the same day the owner approved six
changes from a review render (`apply-review-proposal.html`), which the
rules below hold: a small header, bars in the shortlists, one change
entry per subnet, tools over the table, three views in place of 15
columns, and a mark under each figure.

- Order: title, one finding sentence, the data age (stale past 6
  hours), the pass block, a strip of six network figures, the
  shortlists, "Changed in 24 hours", then the table. No chart, no
  card, no pill.
- The header is small. The screener is a screen to work in, so its
  title is 28 to 34px (`BoardHeader compact`), not the boards' section
  size, and the finding is 17px. The finding states the count of
  warned subnets. The strip is one s1 surface of six cells split by
  lines of the rule colour: a 13px label over a 26px figure over a 13px
  note. The median 7-day change takes green or red; the others are ink.
  At 1,600px the shortlists start on the first screen.
- The shortlists are the page's inverted band, gutter to gutter, with
  the red underline: the same device as the home page's band, and the
  only one on this page. It holds four lists. Each list is a title,
  its test in one sentence, and the subnets that pass, largest first
  by one figure. An entry is a filled row (`--inv-s`): the netuid as a
  heavy figure, the name over a few words, and the figure at the right.
  The row's fill (`--inv-s2`) is as wide as the figure against the
  list's first entry, which is full. A press, a hover and the open
  entry take a line around the row, never a tone: the tone is the
  figure. A list shows 4 entries and the count that pass; a text button
  shows them all, and "Filter the table" shows the list's subnets in
  the table below and brings it into view. A list that no subnet passes
  says so. The titles and the tests of one line of lists share their
  rows, so the entries start level.
- A shortlist entry is one control. It opens "What stands out" under
  itself: each figure where the subnet is among the 10 highest or
  lowest, with its place in words ("2nd highest of 132"), then each
  set flag, then a link to the subnet's row in the table. One entry is
  open at a time. The facts are good and bad together, in the panel's
  figure order; none is marked.
- A list is one test on the board's own figures. No list and no
  column combines figures into one number, and no title uses a word
  of advice (the served-page test holds the word list).
- The table is the page, in three views (`VIEWS`). Market, Trading and
  Risk each show the subnet and six figures; the table's markup holds
  all 17 columns and the view hides the rest. Six columns leave room
  for 15px figures, a mark under each, a name that is not cut and the
  flag words whole. From 1,280px the subnet column takes 38% of the
  width; narrower, the table scrolls inside itself and the subnet
  column sticks. A name longer than its column ends in an ellipsis; the
  open row and the change list show it whole. A subnet with no name, or
  a blank one, reads "unnamed". The view and the sort move together: a
  view that does not show the sorted column orders by its own first
  column, largest first.
- The tools stand over the table: a search by name or number, five
  tests as toggles with the count that pass each ("No warning", "Over
  the gate bar", "Pool 1,000 TAO or more", "Up in 7 days", "No flags"),
  a chip for the shortlist whose test is on, the three views as text
  tabs with the accent line, and "N of M subnets". A toggle that is on
  is an inverted block. A test is a fact of the row, stated in its
  label; none is a judgement. A test reads the figure as the page shows
  it: +0.04% is shown as 0.0%, so that row is not "up in 7 days", in
  the filter or in a shortlist. A gate figure is never rounded across
  the bar: 0.996 is shown as 0.99, with the hollow dot, and is not
  "over the gate bar". From 1,280px the tools stick to the top
  while the rows scroll; narrower they would take a third of the
  screen, so they scroll away. A search or a set of tests that no
  subnet passes is a sentence with a way back, never an empty table. A
  subnet that a link names stays in the table whatever the tests say.
- Figures: tabular numerals, right-aligned, fixed decimals per column
  so the points line up (`0.10%`, never `0.1%`). A header label ends
  where its figures end; the sort mark sits before it and keeps its
  room, so a re-sort moves nothing.
- The table's hierarchy. The subnet cell is the netuid as a heavy
  figure, the name in semibold, and the set flags in words under it
  ("no flags" when none is set). The column in order has the accent tab
  line under its label, its figures in ink and its marks in ink; the
  other figures are ink 2 and their marks ink 3. The order changes
  colour only, never weight, so a re-sort moves no column.
- The marks (`mark` in `src/lib/screener.ts`). Under each figure is a
  line 96px by 4px that shows its size, on a scale fixed per column so
  a length means the same in every pass. Pool TAO and the two 100 TAO
  trades are a length on a square root. A price change and the flow
  run from a middle line, right for a rise and left for a fall (the
  half is 20% for 7 days and the flow, 50% for 30 days). The drop from
  the high and the locked share are a length of 100%. The gate ratio is
  a dot on a log scale against a line at 1, hollow under the bar. Owner
  share has lines at 18% and 33%; miner burn has one at 50%. The price
  and the flag count have no mark, and an absent figure has none. A
  mark is drawn from its figure and adds no fact: it is hidden from a
  screen reader, and it never moves.
- Colour: only the price changes take green and red, by the same rule
  as the other boards; on the band they take `--inv-up` and
  `--inv-down`, which read on its ground. Every other figure is ink.
  A mark follows its figure: a change mark is green or red, the owner
  share mark is the warning's red from 33%, every other mark is
  neutral. The page gives no score, no rating and no buy or sell label.
- One warning (owner, 2026-12-10). A subnet whose owner takes 33% or
  more of its emission is marked as bad, and it is in no shortlist; the
  band says how many subnets that leaves out. On the screener the words
  "owner takes 33%" stand first in the row's flag words, in the down
  colour, semibold; the row's panel opens with the warning; a change
  entry whose owner share rose to 33% is in the same colour. On
  a phone a warned row keeps the words on a line of its own. No other
  fact is marked good or bad; a second warning is the owner's decision,
  not a styling choice.
- The warning dot (owner, 2026-12-10). On every page, a warned subnet
  has a red dot after its name, raised toward the top of the letters:
  7px, `--down`, with the warning as its accessible name and its
  tooltip (`src/components/warn-dot.tsx`; the set of warned subnets
  comes from the screener board, `src/data/warnings.ts`). A page that
  shows a dot says what it means once, under its title: "A red dot
  after a name is a warning: the owner takes 33% of that subnet's
  emission, the most the chain allows." A page with no dot shows no
  such line. The page never says "33% or more": 33% is the chain's
  limit (`MAX_OWNER_EMISSION`), so no share is over it (owner,
  2026-12-10). The dot
  itself never moves. A ring of its own colour leaves it and fades,
  2.4s, `--ease-out`, on transform and opacity only; this is the dot's
  own motion and the one loop on the site's boards. With reduced
  motion the dot is still. The home field's labels are drawn by script
  and carry no dot; the lead panel's tabs do not either (the panel's
  heading does).
- A flag on a figure states the figure. The words under a name read
  "miner burn 72%", not "miner burn high"; "What stands out" and the
  panel give the reading beside the test; a change entry reads "Miner
  burn rose above 50%, to 72%" or "Miner burn fell to 31%, from above
  50%". No entry starts with "No longer:". Two change entries that
  state one fact are one entry (`listedChanges`): the share that rose
  is not also listed as the flag "owner share above 18%".
- Absent is a dash in ink-3, never a zero and never an empty cell. The
  panel says why in a sentence. A conflicting row shows no figure at
  all and one line under its name.
- A row is one control. The whole row takes the press (hover s1,
  pressed s2, open s1); the button in the subnet cell carries
  `aria-expanded` for the keyboard. One panel is open at a time, under
  its row: eight groups, each with its source, its block and every
  figure's percentile among subnets. A percentile is a dot on a 120px
  line, with the words in ink-3 under it.
- The change list is text, one entry per subnet (`groupChanges`): the
  netuid, the name, then a line for each change. The subnets with a
  warning entry stand first and that line leads, in the warning's red;
  the rest follow by netuid. The line over the list counts both: "12
  changes on 10 subnets". An entry is a link to its row. With no
  comparison pass the section says that changes cannot be listed; it
  never reads as "nothing changed".
- Motion, two items and the warning dot's ring. The change list arrives once: the first four
  entries rise 6px in turn with shrinking gaps (0, 40, 70, 90ms) and the
  rest land together at 100ms, 200ms each, all inside 300ms. A panel
  opened with a pointer fades in as one piece over 160ms, 4px down from
  its row; its groups do not stagger. A panel opened with the keyboard
  or by a link is there at once, and closing is instant. A sort never
  animates: it is the most repeated action on the page. A shortlist
  entry, a view, a filter and a mark do not animate either. Reduced motion shows every finished
  state at once.

## Checks to keep

Lighthouse a11y of 95 or more in both schemes, AA contrast, the reduced
motion check, the first-screen check at 1280x720 and 390x844, the
inspector (home with the allowances above; boards with `--app`) on a
production build, a client-navigation round trip with no WebGL errors,
the fixture scrub and allowlist tests, and operator-free data. At 390px
the inspector also takes `--allow covered-text` (see the rules relaxed).
`npm run check:browser` covers the state machines in a real browser:
the stage mode on a phone, a tablet that turns, reduced motion and a
desktop; the lead panel cycle; links into the fleet board; the filter
keys; what the phone's bars pass over; and the screener (the Market
view's seven columns at 1,600px, the small header and its strip, the
sort by mouse and keyboard, the three views and the sort that follows
them, the marks in Market and Risk, a filter, two filters, a search
with and without a match, the tools that stick, a shortlist as a
filter of the table, an entry's fill, two rows opened in turn, a
link to a row, the four shortlists, an entry opened by mouse and
keyboard, the whole list on request, the entry's link to its row, the
owner share warning on its rows at 1,600px and 390px, no warned subnet
in a shortlist, the warning dot and its legend on every page at 1,280px
and 390px, the
390px list, the six bottom bar labels, reduced
motion, the logo tiles (20px, hidden from a screen reader, an image of
this origin or one letter), and on the test board of
`scripts/mock-store.mjs` the conflicting row, every absent reason, the
change entries and the three test logos: a PNG shown resized, an SVG
shown as stored, an SVG with script refused).
