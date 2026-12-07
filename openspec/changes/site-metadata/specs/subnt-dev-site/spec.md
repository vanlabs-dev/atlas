## ADDED Requirements

### Requirement: Each page names its address and its card
Home and each board SHALL carry a canonical link to its own address on
the site's host, and Open Graph tags for its title, description,
address, site name and type. A board's description SHALL be its question
from the board list. The address SHALL be on the host that serves the
page without a redirect.

#### Scenario: A board's head
- **WHEN** the fleet board is built
- **THEN** its canonical link and its `og:url` are `https://www.subnt.dev/fleet`
- **AND** its `og:title` is the board's name and its description is the board's question

#### Scenario: The home page's head
- **WHEN** the home page is built
- **THEN** its canonical link is the site's address and its `og:title` is the site's title

### Requirement: The site serves a robots file and a sitemap
The site SHALL serve `/robots.txt` that lets every crawler read every
page and names the sitemap, and `/sitemap.xml` that lists the address of
every page once. Both SHALL carry the security headers.

#### Scenario: A page is added
- **WHEN** a `page.tsx` exists that the page list does not hold
- **THEN** a test fails

#### Scenario: The sitemap is read
- **WHEN** a crawler reads `/sitemap.xml`
- **THEN** it holds the address of home and of each of the four boards
