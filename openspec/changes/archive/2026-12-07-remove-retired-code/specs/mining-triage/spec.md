# Spec Delta

## REMOVED Requirements

### Requirement: The ranking is decided once per pass and every consumer reads it

**Reason**: The requirement named the pulse briefing and the subnt publisher as consumers. The briefing dropped its mining section (change `telegram-alert-redesign`) and the publisher is removed. OpenSpec does not let a modified requirement drop a scenario, so the requirement is replaced.

**Migration**: See "The ranking is decided once per pass and every surface reads it" below. The stored result and the rules for it are unchanged.

## ADDED Requirements

### Requirement: The ranking is decided once per pass and every surface reads it

After feasibility, each pass SHALL run the cut ladder once and SHALL store
the result against that pass's economics rows. For every subnet it stores
exactly one of:
- the cut rung and detail
- the rank and the mechanism the rank is based on
- an unrated marker naming the missing input, for a subnet that survives the
  ladder but has no figure

An unrated subnet SHALL NOT be ranked below rated subnets as if it had a
low figure. It SHALL be counted and listed separately.
The board page, the query surface and the site-data publisher SHALL read
the stored result. None of them SHALL re-derive cut state or re-sort raw
rows. Consumer tests SHALL obtain their fixtures from
the same writer production uses.

#### Scenario: Board and query surface agree

- **WHEN** a pass stores a result with a given ranked count, cut count and
  head
- **THEN** the board page and the query surface report exactly those
  counts and that head for that pass

#### Scenario: A cut subnet is never published as the head

- **WHEN** the highest raw figure belongs to a subnet cut as winner-take-all
- **THEN** no consumer names it as the board head

#### Scenario: Cut state is in the store

- **WHEN** a pass completes
- **THEN** every economics row of that pass carries exactly one of a cut
  rung and detail, a rank, or an unrated marker

#### Scenario: A subnet without a figure is unrated, not last

- **WHEN** a subnet survives the ladder but its owner reconciliation failed
- **THEN** it is stored as unrated with the reason, counted apart from the
  ranked subnets, and never placed at the bottom of the ranking
