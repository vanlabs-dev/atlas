# Design

## Decisions

### D1. The tag is tied to the type

`Spec<T>` maps each field of `T` to the one tag its TypeScript type
allows: `number` for `number`, `number?` for `number | null`, `string`
or `iso` for `string`, a `oneOf` set for a union of text values,
`numbers?` for `number[] | null`. A wrong tag, a missing field or an
extra field fails `npm run typecheck`. The list of fields and the list
of types are then one object, so they cannot drift apart.

Alternative: a schema library. Rejected: the site has five runtime
dependencies, and the check is about 50 lines.

Alternative: infer the types from the spec. Rejected: `types.ts` holds
the field comments and is what the components import; the spec follows
it, not the reverse.

### D2. What counts as wrong

- A value whose JavaScript type does not match the tag; a number that is
  not finite; a time that `Date.parse` cannot read; text outside a
  closed set.
- A required field that is missing or null.
- A list field that holds something else; a record that is not an
  object.

Kept as before: a missing nullable field is null, a missing list is
empty, a missing `gate` or `job` is null, and a field the spec does not
name is dropped.

### D3. One wrong value refuses the whole board

A row left out without notice gives a board that looks complete and is
not. The pages already have an honest path for a board they cannot
read: the last good copy, with its own age and the stale label. So the
check throws, and `fetchBoard` reports a failed read with the path of
the bad field (`board fleet: wrong type, fleet.rows[3].score is not a
number`).

The check runs inside `fetchBoard`, which the cached server function
calls. That placement decides the outcome: while serving, the throw
fails the refresh and Next keeps the last good page; in a build, the
read plan uses the committed fixture and the build log names the bad
field. A check in the page getters alone would fail the build.

The getters run the same parser again. It costs a pass over a few
hundred records and it also covers the fixture path.

### D4. Closed sets are enforced

`FleetRow.tier` and `MiningRow.verdict` are unions in `types.ts`, and
the components switch on them. A value outside the set is a wrong type.
The site deploys on a push and the Pi on an operator step, so the site
learns a new value first.

### D5. `error.tsx` is the last fallback, not the first

A wrong-typed board never reaches a page (D3). `app/error.tsx` covers
what is left: a page that throws while it renders in the browser or on a
request. It sits inside the root layout, so the top bar, the footer and
the tabs stay. It shows no board data and not the error's text; it shows
the reference Next gives a server error. Next 16 passes `retry`, which
fetches and renders the segment again.

Not added: `global-error.tsx`. It renders its own document without the
site's stylesheet, fonts and colour schemes, so it is a design task of
its own. The root layout reads two boards for the block readout; a
failed read there keeps the last good page (D3). A throw in the root
layout still shows Next's built-in page.

## Not in this change

- `noUncheckedIndexedAccess` (named in the finding). It reports 93
  errors, 45 of them in the home page's flight and lead panel code. The
  boundary no longer depends on it.
- A type check in the publisher before it uploads. It would show a bad
  board at the source; today the site's build log and the stale label
  show it.

## Risks

- **A live board the check refuses.** The page then stays on its last
  good copy and shows the stale label after 48 hours. Checked
  2026-12-07: all four live boards and all four fixtures pass.
- **Rollback.** `git revert`; Vercel redeploys.
