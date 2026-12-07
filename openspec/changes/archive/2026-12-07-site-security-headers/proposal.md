# Proposal

## Why

subnt.dev sent no security header of its own: no Content Security Policy,
no framing rule, no referrer policy. The site shows names that subnet
owners set on chain. The code no longer writes markup (audit task M1-1),
but nothing in the browser stood behind that rule, and any page could be
framed by another site (engineering audit 2026-12-07, item S2, task
M1-2).

## What Changes

- Every route (pages, files, static assets, the 404 page) is served with
  a Content Security Policy, HSTS, `X-Content-Type-Options: nosniff`, a
  referrer policy, a no-framing rule and a Permissions Policy.
- The policy allows this origin only: no outside script, no eval, no
  inline event handler, no request to another origin, no frame, no
  plugin, no base URL.
- In a production build the policy requires Trusted Types. The first
  inline script of every page sets one policy that passes script URLs of
  this origin and nothing else, so the browser refuses a string written
  to a markup sink.
- Tests: the policy text and the policy script (unit), the headers on
  every kind of route of the built site (served), and the policy in a
  real browser (`check:browser`).

Not done, and why: script hashes or a nonce. Every page is prerendered and
carries its data in inline scripts that change with the data; a nonce
needs a fresh render for each request and is incompatible with the
prerendered shell (Next.js CSP guide). Inline script elements therefore
stay allowed.

## Capabilities

### Modified Capabilities
- `subnt-dev-site`: one new requirement (security headers).

## Impact

- `web/next.config.ts`, `web/src/lib/security-headers.ts`,
  `web/src/app/layout.tsx`, tests, `web/scripts/browser-checks.mjs`,
  `web/README.md`.
- Goes live with the next Vercel deploy of `main`.
- A later script, image, font or request from another origin (analytics,
  an embed) is refused until the policy names it.
