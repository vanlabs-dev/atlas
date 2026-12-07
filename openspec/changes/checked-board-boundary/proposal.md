# Proposal

## Why

The site's data layer copied the listed fields of a stored board and did
not look at their types. Three boards were then cast to their
TypeScript types. A board with a text value in a number field, a missing
required field or an unknown tier reached the pages as if it were valid:
a page showed `NaN` or threw while it rendered. The spec says a page
falls back to the last good data when the store cannot be read, but a
board the pages cannot render was not treated as such a failure, and the
site had no fallback for a page that throws (engineering audit
2026-12-07, item Q4, task M2-5).

## What Changes

- `web/src/data/fields.ts`: each field list becomes a spec that gives
  every field a type tag (`number`, `number?`, `string`, `iso`, a closed
  set of values, and so on). The typecheck fails when a tag does not
  match the field's TypeScript type, or a field is missing or extra.
- `only` and `onlyAll` check each value against its tag and throw
  `BoardShapeError` with the path of the bad field. A missing nullable
  field is still null and a missing list is still empty.
- `web/src/data/boards.ts`: one checked parser for each board. The page
  getters use them, and the three casts are gone.
- `web/src/data/source-core.ts`: `fetchBoard` runs the parser. A stored
  board of the wrong type is a failed read: while serving, the last good
  page stays; in a build, the committed fixture stands in.
- `web/src/app/error.tsx`: a page that throws while it renders shows a
  plain message with a retry, inside the site's top bar and footer.

Not changed: the published fields, the fixtures, the read plan, the
refresh interval, the publisher on the Pi.

## Capabilities

### Modified Capabilities
- `subnt-dev-site`: a board is checked against its field types, a
  wrong-typed board counts as a failed read, and a page error has a
  fallback.

## Impact

- Changed: `web/src/data/fields.ts`, `source-core.ts`, the four getters
  (`mining.ts`, `fleet.ts`, `network.ts`, `upgrades.ts`),
  `web/tests/payload.test.ts`, `web/tests/source.test.ts`,
  `web/README.md`.
- New: `web/src/data/boards.ts`, `web/src/app/error.tsx`,
  `web/tests/boards.test.ts`.
- Vercel deploys the site from `main`. The four live boards pass the
  check (read 2026-12-07), so the pages do not change.
