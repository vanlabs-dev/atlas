# Spec Delta

## MODIFIED Requirements

### Requirement: Boards are composed read-only from the Atlas stores
The publisher SHALL build the mining, fleet, network, upgrades and screener boards from the latest stored passes. It SHALL open every Atlas store read-only and SHALL make no chain, provider or model call.

#### Scenario: No store is written
- **WHEN** a publish run completes
- **THEN** no row in any Atlas store has been inserted, updated or deleted

#### Scenario: Each board carries its source time
- **WHEN** a board is composed
- **THEN** its generated time is the time of the stored pass it was built from, not the time of the publish run

#### Scenario: The screener board has no pass yet
- **WHEN** the store holds no screener pass
- **THEN** the publisher uploads the other four boards and does not upload a screener board
