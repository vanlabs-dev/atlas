## ADDED Requirements

### Requirement: A subnet name has its logo, served by the site itself
Every page that names a subnet in a list or a table SHALL show that subnet's logo before the name, on a tile of one size. The image SHALL come from the site's own origin: no page SHALL hold an image address of another host, and the content policy of the pages SHALL NOT allow one. A subnet with no stored logo SHALL show the first letter or digit of its name on the tile. The tile SHALL be hidden from assistive technology.

#### Scenario: A subnet with a stored logo
- **WHEN** the hosted store holds a logo for a subnet on the page
- **THEN** the tile before its name holds an image whose address is on the site's own origin

#### Scenario: A subnet with no logo
- **WHEN** the hosted store holds no logo for a subnet
- **THEN** the tile holds the first letter or digit of the subnet's name, and no image

#### Scenario: The logo list cannot be read
- **WHEN** the store is not configured, has no logo table, or fails
- **THEN** every page renders with letter tiles and no page fails

### Requirement: A logo is served only after the site's own checks, with a policy that runs nothing
The site SHALL serve a stored logo only when the address names the stored image's hash, the stored type is PNG, JPEG, WebP or SVG, the bytes are of that type and at most 1 MiB, and an SVG holds no script. Each logo answer SHALL carry a content policy that loads nothing and runs nothing, with a sandbox, and `nosniff`. A served logo SHALL be cacheable for a year, because a new image has a new address. The image optimizer SHALL resize a logo and no other file, local or remote.

#### Scenario: An SVG with script in the store
- **WHEN** the stored row for a subnet is an SVG that holds a script element
- **THEN** the logo address answers 404 with no body

#### Scenario: An address with another hash
- **WHEN** a logo address names a hash that is not the stored image's
- **THEN** the answer is 404

#### Scenario: A visitor opens a logo address
- **WHEN** a browser loads a logo address as a document
- **THEN** the response policy is `default-src 'none'; style-src 'unsafe-inline'; sandbox`

#### Scenario: The optimizer is asked for another file
- **WHEN** the image optimizer is asked for a file that is not a logo, or for an address of another host
- **THEN** it answers 400
