# Spec Delta

## ADDED Requirements

### Requirement: Screener page
The site SHALL serve a page at `/screener` that shows the screener board:
the network strip, the change list, and one table row per subnet. The
page SHALL show when its data was produced and the chain block, and
SHALL carry a canonical link and a link card for its own address. It
SHALL state that the flow and chain-buy figures are estimates. It SHALL
NOT label a subnet as a buy or a sell.

#### Scenario: The page renders
- **WHEN** a visitor opens `/screener`
- **THEN** the page shows the strip, the change list and one row for every subnet of the board
- **AND** it shows the produced time and the chain block

#### Scenario: Stale screener data
- **WHEN** the screener data is older than 6 hours
- **THEN** the page shows a visible stale label next to the data age, in the server HTML

#### Scenario: Change list unavailable
- **WHEN** the board marks the change list unavailable
- **THEN** the page states that no comparison pass exists and does not state that nothing changed

#### Scenario: No direction cue
- **WHEN** the built page is read
- **THEN** it holds no buy, sell or rating label for any subnet

### Requirement: The screener table has a fixed set of columns
The table SHALL hold these 15 columns: subnet, pool TAO, price, 7-day
price change, 30-day price change, drawdown, buy slippage for 100 TAO,
sell slippage for 100 TAO, 7-day flow, sell supply, chain buys, gate
ratio, liquidation ratio, locked share and flags. Every other figure
SHALL be in the detail panel only.

#### Scenario: Columns
- **WHEN** the page renders at 1,600px wide
- **THEN** the table holds the 15 columns and no other

### Requirement: The screener table sorts on any column
A visitor SHALL be able to order the table by any column, ascending or
descending. The subnet column SHALL order by netuid and the flags column
by the count of set flags. A row whose figure is absent SHALL sort after every row that
has one, in both directions. The first order SHALL be pool TAO, largest
first. The column and direction on show SHALL be readable in the DOM. A
re-sort SHALL NOT animate.

#### Scenario: Sort by a column
- **WHEN** the visitor activates the header of the 7-day price column
- **THEN** the rows are ordered by that figure and the header states the direction

#### Scenario: Absent figures
- **WHEN** the table is sorted by a column in which three rows have no figure
- **THEN** those three rows are last in both directions

#### Scenario: Keyboard
- **WHEN** the visitor reaches a column header with the keyboard and presses Enter
- **THEN** the table sorts as it does on a click

### Requirement: A screener row opens a detail panel
Each row SHALL open a detail panel that states every figure of that
subnet with its source (chain or provider), its block or date, the
inputs that the board carries, and its percentile rank among the subnets
that have the figure.
One panel is open at a time. A link to one subnet's row SHALL open its
panel.

#### Scenario: Open and close
- **WHEN** the visitor opens a row and then opens another
- **THEN** the first panel is closed and the second is open

#### Scenario: Linked row
- **WHEN** a visitor opens `/screener#sn-64`
- **THEN** the panel of subnet 64 is open and in view

#### Scenario: Percentile rank
- **WHEN** a subnet's figure is larger than that of 90 of the 100 subnets that have one
- **THEN** the panel states the 90th percentile for that figure

### Requirement: An absent screener figure is never shown as a number
A figure the board marks absent SHALL show as a dash in the table, and
the detail panel SHALL state the reason in words. The page SHALL NOT
show zero, a default or an older value in its place. A conflicting row
SHALL show the subnet's name and the conflict, with a dash for every
figure.

#### Scenario: Conflicting row
- **WHEN** a board row is conflicting
- **THEN** every figure cell of that row shows a dash and the row states that chain and provider disagree

#### Scenario: History too short
- **WHEN** a 30-day figure is absent because history is too short
- **THEN** the cell shows a dash and the panel states that 30 days of history do not exist yet

### Requirement: Every page links to the screener
The site's header, the phone bottom bar and the home page SHALL each
link to `/screener`. The sitemap SHALL hold its address.

#### Scenario: From a board
- **WHEN** a visitor is on the fleet board
- **THEN** the header from `md` up, or the bottom bar on a phone, holds a link to `/screener`

#### Scenario: Bottom bar on a phone
- **WHEN** the site is shown at 390px, 360px or 320px wide
- **THEN** the bottom bar shows every page link on one row, with no clipped label and no label touching its neighbour

### Requirement: The screener reads on a phone
Below 640px the screener table SHALL be a list of rows. Each row SHALL
show the subnet, its 7-day price change and its count of set flags, and
SHALL open the same detail panel with every figure. A control above the
list SHALL order it by any column, in either direction.

#### Scenario: Phone row
- **WHEN** a visitor opens `/screener` at 390px wide and taps a row
- **THEN** the panel shows every figure the desktop table and panel show

#### Scenario: Phone order
- **WHEN** a visitor at 390px wide picks locked share in the order control
- **THEN** the list is ordered by locked share, largest first

### Requirement: The screener states a missing name and an empty board
A subnet whose name is absent, empty or blank SHALL be labelled
"unnamed". When the board holds no row, the page SHALL state that the
pass stored no subnet and SHALL NOT show an empty table.

#### Scenario: Blank name
- **WHEN** a row's name is absent, empty or only spaces
- **THEN** the row and its change entries read "unnamed"

#### Scenario: Empty board
- **WHEN** the board holds no row
- **THEN** the page states that the pass stored no subnet
