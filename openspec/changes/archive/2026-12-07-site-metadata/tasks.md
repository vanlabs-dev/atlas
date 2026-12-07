# Tasks

## 1. Code

- [x] 1.1 `web/src/lib/site.ts`: address, page list, `pageMetadata`, `boardMetadata`
- [x] 1.2 `metadataBase` in the root layout; metadata on home and the four boards
- [x] 1.3 `web/src/app/robots.ts`, `web/src/app/sitemap.ts`

## 2. Tests

- [x] 2.1 `web/tests/metadata.test.ts`: page list against the files, robots, sitemap, cards
- [x] 2.2 `web/tests/served/metadata.test.ts`: the built head of each page and the two built files
- [x] 2.3 `web/tests/served/headers.test.ts`: the two routes carry the security headers; the canonical link passes

## 3. Records

- [x] 3.1 `web/README.md`, `docs/decisions.md`

## 4. Rollout

- [x] 4.1 After the Vercel deploy: `/robots.txt` and `/sitemap.xml` answer 200 on `www.subnt.dev`, and `/fleet` holds its canonical link
