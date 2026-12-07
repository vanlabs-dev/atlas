# Design

## Context

`web/` is a Next.js 16 app with Cache Components. All five pages are
prerendered. Each page carries 14 to 55 inline scripts with its data
(counted on the build of 2026-12-07), and the data changes without a
deploy.

## Decisions

### 1. Headers in `next.config.ts`, policy text in one module

`headers()` applies one rule to `/:path*`. The values come from
`src/lib/security-headers.ts`, which has no imports, so the config loader
and the tests read the same code.

### 2. Inline script elements stay allowed

Hashes cannot be listed: the inline scripts change with the data. A nonce
forces dynamic rendering of every page and does not work with the
prerendered shell (Next.js CSP guide, "Static vs Dynamic Rendering with
CSP"). The experimental SRI option adds integrity to script files, not to
inline scripts. So `script-src-elem` keeps `'unsafe-inline'`.

`script-src-attr 'none'` still refuses every inline event handler, and
the built pages have none.

### 3. Trusted Types closes the markup sinks

Measured in Chromium on the built site with decision 2 alone: written
markup with an inline handler stayed inert, but a `javascript:` link, a
`javascript:` frame and an inline-document frame still ran.

With `require-trusted-types-for 'script'` and one `default` policy that
has only `createScriptURL` (own origin), the browser refuses the markup
write itself, a script's text and an outside script URL. The bundler's
chunk loading passes through `createScriptURL`. Checked: every page by
client navigation, every control, desktop and phone sizes, no violation
and no console error; all existing browser checks pass.

Not enforced under `next dev`: its overlay and hot reload write markup.

Rejected: a policy with `createHTML`. Nothing in the site needs to write
markup, so there is nothing to allow.

### 4. No `upgrade-insecure-requests`, no HSTS preload token

The site has no insecure request to upgrade, and `.dev` is HTTPS-only in
browsers already. The header keeps Vercel's two-year `max-age` and adds
`includeSubDomains`.

## Risks

- A Next.js or React release that writes markup or script text at run
  time would be refused by Trusted Types in production. `npm test` cannot
  see that. The README makes `check:browser` a step of every framework
  upgrade and of every deploy check.
- A browser without Trusted Types keeps decision 2 only; the three
  vectors of decision 3 stay open there. The code rule (no markup
  writes) is the defence in that case.
