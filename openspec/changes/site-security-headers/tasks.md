# Tasks

## 1. Headers and policy

- [x] 1.1 Add `web/src/lib/security-headers.ts` (policy text, header list, Trusted Types policy script) and serve it from `headers()` in `web/next.config.ts` for `/:path*`. Verify: `npm run build` passes and `.next/routes-manifest.json` holds the rule.
- [x] 1.2 Set the Trusted Types policy in the first inline script of the root layout. Verify: every prerendered page starts its inline scripts with it.
- [x] 1.3 Add `web/tests/headers.test.ts`: directives, dev differences, header list, the policy script against a stand-in. Verify: `npm test` passes.
- [x] 1.4 Add `web/tests/served/headers.test.ts`: start the built site and read the headers on every page, a script chunk, a stylesheet, a file and two not-found paths; check that no prerendered page needs what the policy refuses. Verify: `npm run test:build` passes.
- [x] 1.5 Add policy checks to `web/scripts/browser-checks.mjs`: no violation on the site's own pages, the home field draws, hostile markup stays inert, no request leaves for another origin. Verify: `npm run check:browser` against a local build passes.
- [x] 1.6 Document the policy and its rules in `web/README.md`. Verify: the README names the three tests and the upgrade step.

## 2. Rollout

- [ ] 2.1 Push; after the Vercel deploy run `npm run check:browser -- https://www.subnt.dev` and read the live headers. Verify: all checks pass and every header is present.
- [ ] 2.2 Record M1-2 done in the audit tracker. Verify: tracker row updated.
