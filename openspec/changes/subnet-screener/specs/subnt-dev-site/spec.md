# Spec Delta

## ADDED Requirements

### Requirement: Screener page
The site SHALL serve a page at `/screener` that shows the screener board:
the network strip, the shortlists, the change list, and one table row
per subnet. The
page SHALL show when its data was produced and the chain block, and
SHALL carry a canonical link and a link card for its own address. It
SHALL state that the flow and chain-buy figures are estimates. It SHALL
NOT label a subnet as a buy or a sell.

#### Scenario: The page renders
- **WHEN** a visitor opens `/screener`
- **THEN** the page shows the strip, the shortlists, the change list and one row for every subnet of the board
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

### Requirement: The screener table has three views of six columns
The table SHALL hold these 17 columns: subnet, pool TAO, price, 7-day
price change, 30-day price change, drawdown, buy slippage for 100 TAO,
sell slippage for 100 TAO, 7-day flow, sell supply, chain buys, gate
ratio, owner share, miner burn, locked share, liquidation ratio and
flags. Above the phone width it SHALL show the subnet and the six
columns of one view: Market (pool TAO, price, 7-day change, 30-day
change, drawdown, locked share), Trading (pool TAO, buy and sell
slippage for 100 TAO, 7-day flow, sell supply, chain buys) or Risk
(gate ratio, owner share, miner burn, locked share, liquidation ratio,
flags). The first view SHALL be Market. Every other figure SHALL be in
the detail panel only. When a view does not show the sorted column, the
table SHALL order by the view's first column, largest first.

#### Scenario: The first view
- **WHEN** the page renders at 1,600px wide
- **THEN** the table shows the subnet and the six Market columns, with no sideways page scroll

#### Scenario: Another view
- **WHEN** the visitor chooses Risk while the table is ordered by pool TAO
- **THEN** the table shows the six Risk columns and is ordered by the gate ratio, largest first

#### Scenario: A view that shows the sorted column
- **WHEN** the visitor chooses Trading while the table is ordered by pool TAO
- **THEN** the order does not change

### Requirement: The screener table can be searched and filtered
The page SHALL give a search by subnet name or number and five tests
that the visitor can switch on: no warning, over the gate bar, a pool
of 1,000 TAO or more, up in 7 days, and no flags. Each test SHALL show
the count of subnets that pass it. The table SHALL show the rows that
match the search and pass every test that is on, and SHALL state how
many of the board's subnets it shows. A row with the figure absent
SHALL NOT pass a test on that figure. When no row is left, the page
SHALL say so and give one control that clears the search and the
tests. A subnet that a link opened SHALL stay in the table.

#### Scenario: One test
- **WHEN** the visitor switches on "No warning"
- **THEN** the table shows the subnets with no warning, and the count line states that number

#### Scenario: A search
- **WHEN** the visitor types a part of a subnet's name, in any case
- **THEN** the table shows the subnets whose name holds that text

#### Scenario: Nothing passes
- **WHEN** no subnet matches the search and the tests
- **THEN** the page says that no subnet passes and offers to show all

### Requirement: A shortlist can filter the table
Each shortlist with a passing subnet SHALL have a control that shows
the list's subnets in the table and brings the table into view. The
table SHALL name the list that filters it and SHALL give a control that
removes the filter.

#### Scenario: Filter by a list
- **WHEN** the visitor activates "Filter the table" on a list that 9 subnets pass
- **THEN** the table shows those 9 subnets and names the list

### Requirement: A screener figure has a mark of its size
Above the phone width each figure of the table, but the price and the
flag count, SHALL have a mark under it that shows its size on a scale
fixed for its column. A price change and the flow SHALL run from a
middle line, right for a rise and left for a fall. The gate ratio SHALL
be a dot against a line at the gate bar. The owner share mark SHALL
have lines at 18% and 33% and SHALL take the warning's colour from 33%.
An absent figure SHALL have no mark. A mark SHALL be hidden from
assistive technology and SHALL NOT move.

#### Scenario: A fall
- **WHEN** a row's 7-day change is negative
- **THEN** its mark runs left from the middle line, in the down colour

#### Scenario: An absent figure
- **WHEN** a figure of a row is absent
- **THEN** the cell shows a dash and no mark

### Requirement: A screener row names its subnet and its set flags
The subnet cell of a row SHALL show the netuid, the name and the set
flags in words. A row with no set flag SHALL read "no flags". A row
whose flags were not read SHALL show no flag words.

#### Scenario: Two flags
- **WHEN** a row has the diverted-emission flag and the new-subnet flag set
- **THEN** the row reads "emission diverted, new" under its name

#### Scenario: No flag
- **WHEN** a row has every flag read and none set
- **THEN** the row reads "no flags" under its name

### Requirement: The screener warns of an owner share at the chain's limit of 33%
The page SHALL mark a subnet whose owner share of emission is at the
chain's limit of 33% with a warning that states the share. The page
SHALL NOT say "or more": no share is over the limit. The warning SHALL
show on the subnet's table row, in its detail panel, and on a change
entry whose owner share rose to 33%. A warned subnet SHALL be in no
shortlist, and the shortlists SHALL state how many subnets the warning
leaves out. Below 640px the row SHALL still show the warning. A subnet
under the bound, or with no owner share read, SHALL show no warning.
The page SHALL mark no other fact as good or bad.

#### Scenario: At the bound
- **WHEN** a subnet's owner share is 33%
- **THEN** its row reads "owner takes 33%" in the warning colour before its other flag words

#### Scenario: Under the bound
- **WHEN** a subnet's owner share is 32.99%
- **THEN** its row shows no warning

#### Scenario: A warned subnet that passes a shortlist's test
- **WHEN** a subnet with an owner share of 33% passes a shortlist's test
- **THEN** it is not in that list, and the band counts it among the subnets left out

#### Scenario: The share rose to the bound
- **WHEN** the change list holds "Owner share rose from 18% to 33%"
- **THEN** that entry is in the warning colour

#### Scenario: Phone
- **WHEN** a visitor opens `/screener` at 390px wide
- **THEN** a warned row shows its warning inside the screen

### Requirement: A warned subnet has a dot after its name on every page
Every page that names a subnet SHALL show a red dot after the name of
a subnet that carries the owner share warning, and after no other
name. The dot SHALL carry the warning as its accessible name. A page
that shows a dot SHALL state once, under its title, what the dot
means; a page with no dot SHALL NOT. The dot's pulse SHALL change
transform and opacity only, and SHALL stop under reduced motion.

#### Scenario: Another board
- **WHEN** a visitor opens `/fleet` and a listed subnet carries the warning
- **THEN** that subnet's name has the dot, and the page says under its title what the dot means

#### Scenario: No warned subnet on the page
- **WHEN** a page names no subnet that carries the warning
- **THEN** it shows no dot and no line about the dot

#### Scenario: Reduced motion
- **WHEN** the visitor prefers reduced motion
- **THEN** the dot is still

### Requirement: A change entry states the reading and each fact once
A change entry for a flag on a figure SHALL state the figure's reading
in this pass where the row gives it. No entry SHALL begin with "No
longer:". When two entries of one subnet state the same fact, the page
SHALL list the one that states the figures.

#### Scenario: A flag cleared
- **WHEN** a subnet's miner burn flag cleared and its miner burn is now 31%
- **THEN** the entry reads "Miner burn fell to 31%, from above 50%"

#### Scenario: One fact, two entries
- **WHEN** a subnet has "owner share rose from 18% to 33%" and the flag "owner share above 18%" set in the same pass
- **THEN** the list shows the first entry only

### Requirement: The change list has one entry per subnet
The change list SHALL show one entry for each subnet that changed, with
a line for each of its changes. The subnets with a change that raises
the owner warning SHALL stand first, with that line first; the rest
SHALL follow by netuid. The page SHALL state the count of changes and
the count of subnets.

#### Scenario: Two changes on one subnet
- **WHEN** a subnet's owner changed and its owner share rose to 33% in the same pass
- **THEN** the list holds one entry for that subnet with two lines, the owner share first

### Requirement: The screener has shortlists
The page SHALL show shortlists above the change list. Each shortlist
SHALL state one test in words and SHALL list the subnets of the board
that pass it, ordered by one figure, largest first, with ties by netuid.
A conflicting row SHALL NOT be in a list. A list SHALL show its first 4
entries and the count of subnets that pass, and SHALL show every entry
on request. A list that no subnet passes SHALL say so. A shortlist SHALL
NOT combine figures into one number, and its title and test SHALL NOT
hold a word of advice.

The lists are:

- Ahead of the market: the 7-day price change is 10 points or more above
  the median subnet, and the pool holds 1,000 TAO or more. Ordered by
  that difference.
- Down hard, turning up: the price is 50% or more below its 90-day high,
  the 7-day price change is above zero, and the pool holds 1,000 TAO or
  more. Ordered by the 7-day price change.
- Over the gate bar, cheap to trade: the gate ratio is 1 or more and the
  sell slippage for 100 TAO is under 1%. Ordered by the gate ratio.
- Held tight: the locked share is 30% or more and the pool holds 1,000
  TAO or more. Ordered by the locked share.

#### Scenario: A list with more than four subnets
- **WHEN** 10 subnets pass a list's test
- **THEN** the list shows the 4 with the largest figure and states that 10 subnets pass
- **AND** a control shows all 10

#### Scenario: A subnet just under a bound
- **WHEN** a subnet's locked share is 29.9% and its pool holds 5,000 TAO
- **THEN** the subnet is not in the "Held tight" list

#### Scenario: A small pool
- **WHEN** a subnet's 7-day price change is 90 points above the median and its pool holds 999 TAO
- **THEN** the subnet is not in the "Ahead of the market" list

#### Scenario: An absent figure
- **WHEN** a subnet has no gate ratio
- **THEN** the subnet is not in the "Over the gate bar, cheap to trade" list

#### Scenario: No subnet passes
- **WHEN** no subnet of the board passes a list's test
- **THEN** the list states that no subnet passes the test in this pass

#### Scenario: No word of advice
- **WHEN** the built page is read
- **THEN** no list title or test holds a buy, sell, rating or score word

### Requirement: A shortlist entry opens what stands out
Each shortlist entry SHALL open a list of what stands out about its
subnet, under the entry. A figure stands out when the subnet is among
the 10 highest or the 10 lowest of the subnets that have the figure, and
30 or more subnets have it. The list SHALL state each such figure with
its value and its place in words, then each set flag, then a link that
opens the subnet's row in the table. When more than 10 subnets share a
figure, that figure SHALL NOT stand out for any of them. The list SHALL
NOT mark a fact as good or bad. One entry is open at a time, and the
open entry SHALL be readable in the DOM. An entry SHALL open and close
with no animation.

#### Scenario: Open and replace
- **WHEN** the visitor opens an entry and then opens another
- **THEN** the first list is closed and the second is open

#### Scenario: A place in words
- **WHEN** a subnet's 7-day price change is the second highest of 132 subnets
- **THEN** its list states the change and "2nd highest of 132"

#### Scenario: A shared zero
- **WHEN** 35 of 40 subnets have a locked share of zero
- **THEN** the locked share stands out for none of those 35

#### Scenario: Nothing at an extreme
- **WHEN** no figure of a subnet is among the 10 highest or lowest and no flag is set
- **THEN** its list says so and still holds the link to the row

#### Scenario: The link to the row
- **WHEN** the visitor follows the link in an open entry of subnet 64
- **THEN** the panel of subnet 64 is open in the table

#### Scenario: Keyboard
- **WHEN** the visitor reaches an entry with the keyboard and presses Enter
- **THEN** the entry opens as it does on a click

#### Scenario: Shortlists on a phone
- **WHEN** a visitor opens `/screener` at 390px wide and taps an entry
- **THEN** the lists stand one under the other and the open list stays inside the screen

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
