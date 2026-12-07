# Spec Delta

## ADDED Requirements

### Requirement: Every response carries the security headers

Every response of the site SHALL carry a Content Security Policy, an
HSTS header of at least one year, `X-Content-Type-Options: nosniff`, a
referrer policy and a rule that forbids framing by any site. This SHALL
hold for pages, files, static assets and not-found responses.

The policy SHALL allow scripts, styles, images, fonts and requests from
the site's own origin only. It SHALL forbid eval, inline event handlers,
frames, plugins and a base URL. In a production build it SHALL require
Trusted Types, with one policy that passes script URLs of the site's own
origin and nothing else.

The site's own pages SHALL load and work with no policy violation.

#### Scenario: Page, asset and not-found response
- **WHEN** a visitor requests a page, a script chunk or a path that does
  not exist
- **THEN** each response carries every header above

#### Scenario: The site's own pages
- **WHEN** a visitor opens every page by navigation and uses every
  control
- **THEN** the browser reports no policy violation and the home field
  draws

#### Scenario: Markup reaches the page
- **WHEN** a string with an inline event handler, a `javascript:` link or
  an inline-document frame is written to the page in a browser with
  Trusted Types
- **THEN** the browser refuses the write and nothing in the string runs

#### Scenario: Request to another origin
- **WHEN** a script on the page tries to load a script or an image from,
  or send a request to, another origin
- **THEN** the browser refuses it

#### Scenario: Framing
- **WHEN** another site puts a page of this site in a frame
- **THEN** the browser refuses to show it
