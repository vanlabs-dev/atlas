# block-time Specification

## Purpose
Defines where the chain's block time is written (one module,
`common/atlas_chain.py`) and which of its two figures, the target or the
measured mean, answers which question.

## Requirements

### Requirement: The block time is defined once
The chain's block time SHALL be written as a number in one Python
module, `common/atlas_chain.py`. Every other Python module that needs it
SHALL import it. The site's block time SHALL equal the target block
time of that module.

#### Scenario: A module writes its own block time
- **WHEN** a Python module other than `atlas_chain` sets a block time
  or a count of blocks a day to a number
- **THEN** the test suite fails and names the module

#### Scenario: The site's figure drifts
- **WHEN** `BLOCK_MS` in the site differs from the target block time
- **THEN** the test suite fails

### Requirement: The target and the measured mean have separate uses
A count of blocks turned into days, and an amount per block turned into
an amount per day, SHALL use the target: 12 seconds, 7,200 blocks a
day. The clock time of a block away from a recorded block time SHALL
use the measured mean.

#### Scenario: A parameter in blocks is shown as days
- **WHEN** an alert shows a parameter of 7,200 blocks as a duration
- **THEN** it shows one day

#### Scenario: A block before the first recorded block time
- **WHEN** the signal measurement needs the time of a block outside the
  recorded block times
- **THEN** it extrapolates at the measured mean
