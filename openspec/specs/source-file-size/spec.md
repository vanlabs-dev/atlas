# source-file-size Specification

## Purpose
Defines the size limit on a source file (3,000 lines) and the rules a
split of `atlas_live` or `atlas_telegram` follows: the old names stay,
and a split module never imports the module it came from.

## Requirements

### Requirement: A source file has a size limit
No source file in the repository SHALL be over 3,000 lines. The test
suite SHALL fail when one is.

#### Scenario: A file inside the limit
- **WHEN** every source file has 3,000 lines or fewer
- **THEN** the size check passes

#### Scenario: A file over the limit
- **WHEN** a source file has more than 3,000 lines
- **THEN** the size check fails and names the file and its line count

### Requirement: A split keeps the old names
When code moves out of `atlas_live` or `atlas_telegram` into a split
module, the old module SHALL still give every moved name, as the same
object.

#### Scenario: A caller uses an old name
- **WHEN** a module reads a moved function or constant as an attribute
  of `atlas_live` or `atlas_telegram`
- **THEN** it gets the object the split module defines

#### Scenario: A name is added to a split module and not imported back
- **WHEN** a split module binds a top-level name that the old module
  does not give
- **THEN** the test suite fails and names it

### Requirement: A split module does not import the module it came from
A split module SHALL import only split modules of a lower layer. It
SHALL NOT import `atlas_live` or `atlas_telegram`.

#### Scenario: A job file runs as a script
- **WHEN** systemd runs `atlas_live.py` or `atlas_telegram.py`
- **THEN** the file is loaded once, and every split module is loaded once

#### Scenario: A split module imports its origin
- **WHEN** a split module holds an import of `atlas_live`,
  `atlas_telegram` or a split module of a higher layer
- **THEN** the test suite fails and names the module
