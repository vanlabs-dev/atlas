# Tasks

## 1. Field specs

- [x] 1.1 `fields.ts`: type tags tied to the TypeScript types
- [x] 1.2 `only`, `onlyAll`, `mismatch`, `BoardShapeError`

## 2. Boards

- [x] 2.1 `boards.ts`: one checked parser for each board
- [x] 2.2 The four getters use the parsers; no cast is left
- [x] 2.3 `fetchBoard` refuses a wrong-typed board

## 3. Page error

- [x] 3.1 `app/error.tsx`
- [x] 3.2 Seen in Chromium at 1280 and 390 wide; retry recovers

## 4. Tests and records

- [x] 4.1 `tests/boards.test.ts`; cases in `source.test.ts` and
      `payload.test.ts`
- [x] 4.2 The four live boards pass the check
- [x] 4.3 `web/README.md`, `docs/decisions.md`

## 5. Rollout

- [x] 5.1 The Vercel build of the commit is green and the four board
      pages show live data (2026-12-07, `68ed1e4`; `check:browser`
      passes on the live site)
