## ADDED Requirements

### Requirement: Subnet logos are copied from the chain identity under checks
A daily job SHALL read each subnet's logo address from the chain identity at one finalized block, fetch the image, and store it in the hosted store when it is new or changed. The job SHALL fetch only an `https` address on the default port whose host name resolves to public addresses only, SHALL connect to the address it checked, SHALL follow at most three redirects with the same checks, and SHALL give one logo at most 20 seconds. It SHALL take the image type from the image's bytes and SHALL store only a still PNG, JPEG, WebP or SVG image of at most 1 MiB (SVG: 128 KiB) and at most 4,096 pixels a side. It SHALL refuse an SVG that holds script. It SHALL NOT store the owner's address.

#### Scenario: A new logo
- **WHEN** a subnet's identity names a logo address that passes every check
- **THEN** the hosted store holds the image, its type, its content hash and the hash of the address

#### Scenario: An address on a private network
- **WHEN** a logo address, or a redirect from it, resolves to a private, loopback or link-local address
- **THEN** no request is sent to it and no logo is stored

#### Scenario: A page in place of an image
- **WHEN** the response is not a PNG, JPEG, WebP or SVG image, whatever its content type header says
- **THEN** no logo is stored

#### Scenario: An SVG with script
- **WHEN** the image is an SVG that holds a script element, an event handler or a `javascript:` address
- **THEN** no logo is stored

#### Scenario: A current logo
- **WHEN** a subnet's address is unchanged and its stored logo is less than 7 days old
- **THEN** the job does not fetch it

### Requirement: A logo failure never fails a publish or removes a good logo
The logo job SHALL run apart from the board publish. A logo that is refused SHALL be reported and SHALL NOT fail the run. A host that cannot be reached SHALL NOT remove the stored logo of an unchanged address. A failed chain read or a failed store write SHALL fail the run with a non-zero exit and SHALL leave the stored logos as they were. A chain read that would remove more than half of the stored logos SHALL change nothing and SHALL fail the run.

#### Scenario: An owner's host is down
- **WHEN** the host of an unchanged address does not answer
- **THEN** the run exits zero, reports the subnet, and the stored logo stays

#### Scenario: The address changed and the new one fails
- **WHEN** a subnet's address changed and the new address is refused
- **THEN** the stored logo of the old address is removed

#### Scenario: The chain read fails
- **WHEN** the identity map cannot be read
- **THEN** the run exits non-zero and no stored logo is changed or removed

#### Scenario: Only the publisher writes logos
- **WHEN** a client tries to insert, update or delete a logo using the public key
- **THEN** the hosted store rejects the request
