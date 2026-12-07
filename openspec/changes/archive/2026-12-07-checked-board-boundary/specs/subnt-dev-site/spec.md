## ADDED Requirements

### Requirement: A board is checked against its field types
The data layer SHALL give every published field a type, and SHALL check
each value of a board against it before a page receives the board: a
number is a finite number, a time is text a date parser reads, a field
with a closed set of values holds one of them, and a required field is
present. The type of a field in the check SHALL be tied to its declared
type, so that the build fails when the two differ. A board with one
value of the wrong type SHALL be refused whole.

#### Scenario: Text in a number field
- **WHEN** a board holds text where a field declares a number
- **THEN** the board is refused
- **AND** the error names the board, the record and the field

#### Scenario: A required field is missing
- **WHEN** a record lacks a field that its type does not allow to be null
- **THEN** the board is refused

#### Scenario: A value outside a closed set
- **WHEN** a fleet row has a tier the site does not know
- **THEN** the board is refused

#### Scenario: A missing optional value
- **WHEN** a record lacks a field that its type allows to be null
- **THEN** the board is accepted and the field is null

#### Scenario: A tag that does not match its type
- **WHEN** a field's check is declared with a type other than the
  field's declared type
- **THEN** the typecheck fails

### Requirement: A page that throws shows a fallback
When a page throws while it renders, the site SHALL show a message that
the page did not load, a control that renders the page again and a link
to the home page, inside the site's top bar and footer. The message
SHALL NOT show board data or the text of the error.

#### Scenario: A page throws in the browser
- **WHEN** a page component throws while it renders
- **THEN** the visitor sees the message and the top bar
- **AND** the text of the error is not on the page

#### Scenario: Retry
- **WHEN** the visitor uses the retry control and the page now renders
- **THEN** the page replaces the message

## MODIFIED Requirements

### Requirement: Pages fall back to the last good data
When the hosted store cannot be read, or the board it returns fails the type check, a page SHALL serve the last copy it read successfully. With no such copy, it SHALL serve the committed fixture. Either way, the page SHALL show the age of the data it serves and apply the stale rule to it.

#### Scenario: Store down with a cached copy
- **WHEN** a refresh from the hosted store fails and an earlier read succeeded
- **THEN** the page keeps serving the earlier data with its own produced time

#### Scenario: Store down with no cached copy
- **WHEN** the hosted store cannot be read and no earlier read succeeded
- **THEN** the page serves the committed fixture and shows its age, with the stale label when it is older than 48 hours

#### Scenario: Store not configured
- **WHEN** the site is built or served without the hosted-store settings
- **THEN** every page renders from the committed fixtures and the build does not fail

#### Scenario: A stored board of the wrong type
- **WHEN** the hosted store returns a board with a value of the wrong type
- **THEN** the read counts as failed
- **AND** the page keeps the last good copy, or the committed fixture in a build
