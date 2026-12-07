# Spec Delta

## Purpose

Stores an hourly, cross-checked record of every subnet's pool, emission
and lock state on the Pi, and defines each metric, flag and change entry
that the public screener board carries, so that every published figure
traces to stated inputs at a stated block.

## ADDED Requirements

### Requirement: An hourly pass stores one row per subnet
The screener pass SHALL run at least hourly. Each pass SHALL read the
TaoSwap subnet panel once and the chain inputs in one batch at one
finalized block, and SHALL store one row for every registered non-root
subnet. Each row SHALL carry the pass time and the chain block, and
the panel's own block when the panel was used.

#### Scenario: A normal pass
- **WHEN** the panel and the chain read both succeed
- **THEN** the store holds one new row per registered non-root subnet
- **AND** every row of the pass carries the same pass time and chain block

#### Scenario: The pass is switched off
- **WHEN** the screener switch in the configuration is off
- **THEN** the pass reads nothing and stores nothing

### Requirement: A pass without the chain stores nothing
A pass SHALL store no row when the batched chain read fails. It SHALL
record a health event that names the cause.

#### Scenario: Chain read fails
- **WHEN** the batched chain read fails
- **THEN** no row is stored and the earlier passes are unchanged

### Requirement: An unusable panel gives chain-only rows
When the chain read succeeds and the panel call fails, or the panel
trails the chain block by more than the screener's own configured lag,
the pass SHALL store every row with its chain inputs and with every
provider input absent, and SHALL mark each row chain-only. When the
panel is current but does not list a registered subnet, that subnet's
row SHALL be chain-only and the other rows SHALL be stored in full. The
pass SHALL record a health event that names the cause. A chain-only row
SHALL NOT be cross-checked.

#### Scenario: Panel call fails
- **WHEN** the chain read succeeds and the panel call fails
- **THEN** one chain-only row per registered non-root subnet is stored and a health event names the failure

#### Scenario: Panel behind the chain
- **WHEN** the panel's block trails the chain block by more than the screener's configured lag
- **THEN** every row of the pass is chain-only and a health event names the lag

#### Scenario: A new subnet is not in the panel yet
- **WHEN** the chain has one registered subnet that the panel does not list
- **THEN** that subnet's row is chain-only and every other row is stored in full

### Requirement: Chain and provider values are cross-checked
For pool TAO, pool alpha, moving price, protocol alpha and alpha
emission per block, the pass SHALL compare the chain value with the
provider value. When they differ by more than the configured tolerance
for that item, the row SHALL be stored as conflicting, with the item and
both values. The stored figure for these items SHALL be the chain value.

#### Scenario: Reserves agree
- **WHEN** the chain and provider pool TAO differ by less than the tolerance
- **THEN** the row is stored as ok with the chain value

#### Scenario: Reserves disagree
- **WHEN** the chain and provider pool TAO differ by more than the tolerance
- **THEN** the row is stored as conflicting and names pool TAO and both values

#### Scenario: Deviation is recorded
- **WHEN** a pass completes
- **THEN** its summary states the largest deviation seen for each cross-checked item

### Requirement: A failed or absent input is stored as absent
When a chain value fails to decode for one subnet, or the provider row
lacks a field, the pass SHALL store that input as absent. It SHALL NOT
store zero, a default or the other source's value in its place, except a
chain item whose unset state has a declared runtime default.

#### Scenario: One subnet fails to decode
- **WHEN** one subnet's pool TAO fails to decode
- **THEN** that row stores pool TAO as absent and the other rows are stored in full

#### Scenario: A provider field disappears
- **WHEN** a provider field the screener uses is absent from every row of the panel
- **THEN** the pass records a health event that names the field

### Requirement: Snapshot history is kept by a stated rule
The store SHALL keep every pass for 90 days. Past 90 days it SHALL keep
the first pass of each UTC day and delete the rest.

#### Scenario: An old hourly pass
- **WHEN** a pass is older than 90 days and is not the first pass of its UTC day
- **THEN** the next pass deletes its rows

#### Scenario: An old daily pass
- **WHEN** a pass is older than 90 days and is the first pass of its UTC day
- **THEN** its rows are kept

### Requirement: The board is built from the latest stored pass
The screener board SHALL be built from stored rows only. Its produced
time SHALL be the time of the latest stored pass, and it SHALL state
that pass's chain block, and its panel block when it has one. Figures
from another store
SHALL state their own block or date.

#### Scenario: Board time
- **WHEN** the board is composed 20 minutes after the latest pass
- **THEN** its produced time is the pass time, not the compose time

#### Scenario: No pass stored
- **WHEN** the store holds no screener pass
- **THEN** no screener board is composed

### Requirement: An unusable figure is absent, with a reason
A figure SHALL be absent when one of its inputs is absent, when its row
is conflicting, when the history it needs is missing or has a gap longer
than the configured limit, or when the netuid was registered again
inside the figure's window. Each absent figure SHALL carry a reason from
a closed set. A conflicting row SHALL carry no metric and no flag.

#### Scenario: Conflicting row
- **WHEN** the latest row of a subnet is conflicting
- **THEN** the board row holds the netuid, the name, the conflict reason and no metric

#### Scenario: Chain-only row
- **WHEN** the latest row of a subnet is chain-only
- **THEN** its price and slippage are given
- **AND** its lock profile is absent with the reason that an input is missing

#### Scenario: History too short
- **WHEN** no stored pass is old enough for a 30-day figure
- **THEN** the 30-day figure is absent with the reason that history is too short

#### Scenario: Netuid registered again
- **WHEN** a netuid was registered again 3 days ago
- **THEN** its 7-day and 30-day figures are absent with the reason that the subnet is new

### Requirement: Price trend
The board SHALL give each subnet its pool TAO from the chain, its
alpha price in TAO from the chain pool reserves and pool weight, the
price change over 7 and 30 days, the
drawdown from the highest daily price of the last 90 days, and the 7-day
change minus the median 7-day change of all subnets. A past price SHALL
come from the stored passes, and from the stored panel history where no
screener pass is that old.

#### Scenario: Price from reserves
- **WHEN** the pool holds 188,091 TAO and 3,241,888 alpha at weight 0.5
- **THEN** the price is 0.05802 TAO

#### Scenario: Against the median
- **WHEN** a subnet is down 5% over 7 days and the median subnet is down 2%
- **THEN** its figure against the median is -3 percentage points

### Requirement: Slippage for fixed trade sizes
The board SHALL give the price impact of a buy and of a sell of 10, 100
and 1,000 TAO, computed with the chain's weighted pool formula from the
chain reserves, the pool weight and the swap fee. A size larger than
half the pool TAO SHALL be absent with the reason that the pool is too
small.

#### Scenario: A size too large for the pool
- **WHEN** the pool holds 1,500 TAO
- **THEN** the 1,000 TAO figures are absent with the reason that the pool is too small
- **AND** the 10 and 100 TAO figures are given

#### Scenario: A buy at equal weights
- **WHEN** the pool holds 100,000 TAO at weight 0.5 and the size is 1,000 TAO
- **THEN** the buy slippage is 1.05%

#### Scenario: A sell is not a buy
- **WHEN** both figures exist for one size
- **THEN** the buy and the sell figure are computed separately

### Requirement: Non-protocol net TAO flow
The board SHALL give, for 7 and 30 days, the change in pool TAO minus
the TAO the chain injected and the TAO the chain spent on chain buys
over the same passes, as a percentage of the pool TAO at the start of
the window. Between two consecutive passes that hold the emission
inputs, the chain's TAO SHALL be the mean of their two samples times the
blocks between them. The figure SHALL be absent when two such passes
inside the window are further apart than the configured limit (48 hours
at first).

#### Scenario: Only the chain added TAO
- **WHEN** the pool TAO rose by exactly the injected TAO plus the chain-buy TAO
- **THEN** the flow is 0%

#### Scenario: The start of the window is the divisor
- **WHEN** the pool held 10,000 TAO at the start of the window, the chain added 500 TAO and the pool holds 9,500 TAO now
- **THEN** the flow is -10%

#### Scenario: A short gap is bridged
- **WHEN** the passes of a window are hourly except for one gap of 20 hours
- **THEN** the flow is given, and the chain's TAO across the gap is the mean of the samples on each side times the blocks of the gap

#### Scenario: A long gap in the passes
- **WHEN** two consecutive passes with emission inputs inside the window are 60 hours apart
- **THEN** the flow is absent with the reason that history has a gap

### Requirement: Structural sell supply against chain buys
The board SHALL give the alpha emitted per day to liquid classes, valued
in TAO at the current price, and the TAO per day of chain buys, each as
a percentage of pool TAO. Chain buys per day SHALL be the mean of the
stored chain-buy samples of the last 24 hours, times 7,200 blocks.
Liquid classes are the owner slot, the miner
slot after miner burn, the validator slot less root's share, and gamma
shares. Root's share SHALL be given as its own figure.

#### Scenario: Default split, no burn
- **WHEN** a subnet has owner 18%, validator 41%, miner 41%, no burn, no gamma share and a root share of 5%
- **THEN** the liquid share of emission is 95%

#### Scenario: Full miner burn
- **WHEN** miner burn is 100%
- **THEN** the miner slot adds nothing to the sell supply

#### Scenario: Chain buys are averaged
- **WHEN** the chain-buy samples of the last 24 hours average 0.02821 TAO per block
- **THEN** chain buys are 203 TAO a day

### Requirement: Gate ratio
The board SHALL give each subnet's demand share divided by the gate bar,
from the latest stored gate pass, with that pass's block. The figure
SHALL be absent when the gate is inactive.

#### Scenario: Above the bar
- **WHEN** a subnet's share is 0.012 and the bar is 0.010
- **THEN** its gate ratio is 1.2

### Requirement: Deregistration risk
The board SHALL give each subnet's prune rank and immunity as the
provider reports them, and the TAO a holder receives per alpha if the
subnet is dissolved, divided by the current price. The strip SHALL state
the count of registered subnets and the subnet limit.

#### Scenario: Liquidation below spot
- **WHEN** dissolution pays 0.02 TAO per alpha and the price is 0.05 TAO
- **THEN** the liquidation ratio is 0.4

### Requirement: Lock profile
The board SHALL give locked alpha as a percentage of circulating alpha,
the perpetual part of locked alpha, and the alpha that decaying locks
release in 30 days as a percentage of circulating alpha. Circulating
alpha is alpha outside the pool less protocol alpha less burned alpha,
from the chain. Lock totals are provider figures and SHALL state their
own block.

#### Scenario: Thirty-day unlock
- **WHEN** 1,000 alpha is in decaying locks and the unlock constant is 934,866 blocks
- **THEN** 206 alpha is counted as unlocking in 30 days

### Requirement: Network strip
The board SHALL give the root regime margin, the breadth, the TAO price
in USD with its date, and the gate bar with its mode. The root regime
margin is the sum of the chain moving price over the subnets the chain
emits to, minus 1. Breadth is the percentage of subnets priced above
their price 30 days ago, among subnets that have one.

#### Scenario: Root regime margin
- **WHEN** the moving prices of the emit-to subnets sum to 1.1145
- **THEN** the margin is 0.1145

#### Scenario: A subnet with no dynamic mechanism
- **WHEN** an emit-to subnet has mechanism 0
- **THEN** it counts as price 1 in the sum, as the chain counts it

### Requirement: Flags
The board SHALL give each subnet these state flags: owner share above
the default, emission share diverted to another subnet's gamma, miner
burn above 50%, emission off, registration off, transfers off, Null
consensus, registered within the last 90 days, and top conviction holder
is not the owner. A flag whose input is absent SHALL be absent, not
false.

#### Scenario: Miner burn at the threshold
- **WHEN** miner burn is exactly 50%
- **THEN** the miner burn flag is false

#### Scenario: No lock exists
- **WHEN** a subnet has no conviction holder
- **THEN** the conviction flag is false

### Requirement: Change list
The board SHALL list what changed between the latest pass and the newest
pass at least 24 hours older: each state flag that was set or cleared,
each owner share that rose, each subnet whose owner changed, each
subnet that was renamed in a significant way, and each confirmed gate
crossing in that time. When no such pass exists within 30
hours, the list SHALL be marked unavailable, not empty.

An entry for a state flag SHALL need the flag present in both passes. A
netuid that has no row in the older pass, or whose registration block
differs between the two passes, SHALL give one entry, registered, and no
other. An owner share that rose by less than 0.005 SHALL give no entry.

A renamed entry SHALL state the earlier name. Names are compared without
case, spacing or punctuation. A name change SHALL give no entry when a
name is absent in either pass, when both names are placeholders (such
as "unknown" or "for sale"), when the two names share a word that is
not a generic word (such as "subnet" or "AI"), when one name contains
the other, or when the names differ by a small spelling change. A change
between a placeholder and a real name SHALL give an entry.

#### Scenario: A flag is set
- **WHEN** miner burn was 40% in the older pass and is 60% now
- **THEN** the list holds one entry for that subnet: miner burn above 50%, set

#### Scenario: A flag was absent in one pass
- **WHEN** a subnet's row was conflicting in the older pass and its miner burn flag is set now
- **THEN** the list holds no entry for that flag

#### Scenario: A netuid was registered again
- **WHEN** a netuid's registration block differs between the two passes
- **THEN** the list holds one entry for that netuid, registered, and none for its owner or its flags

#### Scenario: A small owner share step
- **WHEN** an owner share was 0.180 in the older pass and is 0.182 now
- **THEN** the list holds no entry for it

#### Scenario: A subnet is renamed
- **WHEN** a subnet's name was "Alpha AI" in the older pass and is "Beta AI" now
- **THEN** the list holds one entry for that subnet: renamed, with the earlier name "Alpha AI"

#### Scenario: A placeholder is swapped for another
- **WHEN** a subnet's name was "unknown" in the older pass and is "for sale" now
- **THEN** the list holds no entry for the name

#### Scenario: A name is shortened
- **WHEN** a subnet's name was "Compute Horde" in the older pass and is "Horde" now
- **THEN** the list holds no entry for the name

#### Scenario: A real name becomes a placeholder
- **WHEN** a subnet's name was "Nova Compute" in the older pass and is "for sale" now
- **THEN** the list holds one entry for that subnet: renamed

#### Scenario: Nothing changed
- **WHEN** both passes exist and no state differs
- **THEN** the list is empty and states the time of the older pass

#### Scenario: No comparison pass
- **WHEN** the newest pass at least 24 hours older is 40 hours older
- **THEN** the list is marked unavailable

### Requirement: The board carries no address and no score
The screener board SHALL NOT contain a wallet address, a holder's
identity, or a figure that combines several metrics into one score.

#### Scenario: Owner changed
- **WHEN** a subnet's owner changed
- **THEN** the change entry states that the owner changed and holds neither the old nor the new address
