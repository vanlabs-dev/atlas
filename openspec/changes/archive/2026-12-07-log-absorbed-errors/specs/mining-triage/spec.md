## ADDED Requirements

### Requirement: A failed parameter watch is named
When a subnet parameter watch fails during the chain snapshot of the
mining screen, the screen SHALL write one line to stderr that names the
watched item and the type of the error. The line SHALL be redacted. The
screen SHALL still get the snapshot.

#### Scenario: A watch raises
- **WHEN** the watch of one item raises
- **THEN** the snapshot is returned as read
- **AND** stderr holds one line with the item and the error type
