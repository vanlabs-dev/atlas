"""Subnet logos for subnt.dev (change: subnet-logos).

Each subnet owner writes a `logo_url` into the chain identity. This module
copies the image behind it into the hosted store, so the site serves every
logo from its own origin and no visitor's browser calls an owner's host.

The address and the image are owner-controlled input. Nothing here trusts
either:

- the address must be `https`, on the default port, with no credentials;
- every address the host resolves to must be a public one, and the
  connection goes to the address that was checked (a second lookup could
  answer with a private one);
- a redirect is followed by hand, at most three times, with the same checks;
- the body is read against a size limit, and one logo has 20 seconds in
  all, lookups and redirects included;
- the type is taken from the bytes, never from the response header, and
  only PNG, JPEG, WebP and SVG pass; an animated image, an image wider or
  taller than 4,096 pixels, and an SVG that holds script are refused.

A logo that is refused is left out: the site then shows the subnet with no
logo. The address itself is never stored, only its hash.

Standard library only. `sync` and the checks take their network calls as
arguments, so no test reaches the network.
"""

import base64
import contextlib
import datetime
import hashlib
import http.client
import ipaddress
import json
import os
import re
import signal
import socket
import ssl
import sys
import threading
import urllib.error
import urllib.parse
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "common"))

import atlas_bounds  # noqa: E402  (shared plumbing: standard library only)

TABLE = "subnet_logos"
MAX_URL_CHARS = 1024
MAX_RASTER_BYTES = 1024 * 1024
MAX_SVG_BYTES = 128 * 1024
MAX_PIXELS_A_SIDE = 4096
MAX_REDIRECTS = 3
SOCKET_TIMEOUT = 10
# Seconds one logo may take in all. A socket timeout bounds one read, not a
# host that sends a byte at a time.
FETCH_DEADLINE = 20
# A stored logo is read again after this many days, so an image replaced
# behind the same address reaches the site.
REFRESH_DAYS = 7
# The share of the stored logos one run may remove. More than this means the
# chain read is wrong, not that the owners all dropped their logos.
MAX_REMOVED_SHARE = 0.5
MIN_REMOVED_BEFORE_GUARD = 5
# A generic client name: the request says nothing about who sends it.
USER_AGENT = "Mozilla/5.0 (compatible; image-fetch/1.0)"

PNG = "image/png"
JPEG = "image/jpeg"
WEBP = "image/webp"
SVG = "image/svg+xml"
TYPES = (PNG, JPEG, WEBP, SVG)


class LogoRefused(Exception):
    """One logo cannot be used. The message is a short reason with no
    address in it."""


class StoreError(Exception):
    """The hosted store could not be read or written."""


# (host, checked address, path with query) -> (status, headers, body)
Hop = Callable[[str, str, str], Tuple[int, Dict[str, str], bytes]]
Resolver = Callable[[str], List[str]]
# address -> (content type, body); raises LogoRefused
Fetcher = Callable[[str], Tuple[str, bytes]]
# (method, url, headers, body) -> (status, response body)
Transport = Callable[[str, str, Dict[str, str], Optional[bytes]],
                     Tuple[int, bytes]]


# -- the address -----------------------------------------------------------

def check_url(url: str) -> Tuple[str, str]:
    """(host, path with query) of an address that may be fetched."""
    if not url or len(url) > MAX_URL_CHARS:
        raise LogoRefused("address is empty or too long")
    if any(ord(c) < 0x21 or ord(c) > 0x7e for c in url):
        raise LogoRefused("address holds a space or a non-ASCII character")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        raise LogoRefused("address does not parse") from None
    if parts.scheme != "https":
        raise LogoRefused("address is not https")
    if parts.username is not None or parts.password is not None:
        raise LogoRefused("address holds credentials")
    if port not in (None, 443):
        raise LogoRefused("address names a port")
    host = (parts.hostname or "").rstrip(".")
    if not host or "." not in host:
        raise LogoRefused("address has no public host name")
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        raise LogoRefused("address is a number, not a host name")
    return host, (parts.path or "/") + ("?" + parts.query if parts.query else "")


def system_resolver(host: str) -> List[str]:
    """Every address `host` resolves to."""
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise LogoRefused("host does not resolve") from None
    return [entry[4][0] for entry in found]


def public_address(host: str, resolve: Resolver = system_resolver) -> str:
    """One address of `host`, after a check that every one is public."""
    addresses = resolve(host)
    if not addresses:
        raise LogoRefused("host does not resolve")
    for text in addresses:
        try:
            address = ipaddress.ip_address(text.split("%", 1)[0])
        except ValueError:
            raise LogoRefused("host resolves to no address") from None
        mapped = getattr(address, "ipv4_mapped", None)
        if not (mapped or address).is_global:
            raise LogoRefused("host resolves to a private address")
    # An IPv4 address first: the Pi may have no IPv6 route.
    return next((a for a in addresses if ":" not in a), addresses[0])


# -- the request -----------------------------------------------------------

class _PinnedConnection(http.client.HTTPSConnection):
    """An HTTPS connection to one checked address. The certificate is still
    verified against the host name."""

    def __init__(self, host: str, address: str, context: ssl.SSLContext) -> None:
        super().__init__(host, 443, timeout=SOCKET_TIMEOUT, context=context)
        self._address = address
        self._pinned_context = context

    def connect(self) -> None:
        sock = socket.create_connection((self._address, 443), SOCKET_TIMEOUT)
        self.sock = self._pinned_context.wrap_socket(
            sock, server_hostname=self.host)


class _Deadline(Exception):
    """The alarm of `deadline` went off."""


def _on_alarm(_signum: int, _frame: Any) -> None:
    raise _Deadline()


@contextlib.contextmanager
def deadline(seconds: float) -> Iterator[None]:
    """Refuse the logo when the block runs longer than `seconds`. The alarm
    works in the main thread only, which is where the job runs; in any
    other thread the socket timeout is the only limit."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before = signal.signal(signal.SIGALRM, _on_alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    except _Deadline:
        raise LogoRefused("host answers too slowly") from None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def https_hop(host: str, address: str, target: str) -> Tuple[int, Dict[str, str], bytes]:
    """One GET. The body is read against the size limit."""
    connection = _PinnedConnection(host, address, ssl.create_default_context())
    try:
        connection.request("GET", target, headers={
            "Host": host, "User-Agent": USER_AGENT,
            "Accept": "image/png,image/jpeg,image/webp,image/svg+xml",
            "Accept-Encoding": "identity", "Connection": "close"})
        response = connection.getresponse()
        headers = {name.lower(): value for name, value in response.getheaders()}
        body = b""
        if response.status == 200:
            while len(body) <= MAX_RASTER_BYTES:
                chunk = response.read(65536)
                if not chunk:
                    break
                body += chunk
        return response.status, headers, body
    except ssl.SSLError:
        raise LogoRefused("certificate or TLS failure") from None
    except (OSError, http.client.HTTPException):
        raise LogoRefused("host cannot be reached") from None
    finally:
        connection.close()


def fetch_logo(url: str, hop: Hop = https_hop,
               resolve: Resolver = system_resolver) -> Tuple[str, bytes]:
    """(content type, image bytes) from an owner's address, fully checked."""
    with deadline(FETCH_DEADLINE):
        for _ in range(MAX_REDIRECTS + 1):
            host, target = check_url(url)
            status, headers, body = hop(host, public_address(host, resolve),
                                        target)
            if status in (301, 302, 303, 307, 308):
                location = headers.get("location")
                if not location:
                    raise LogoRefused("redirect with no target")
                url = urllib.parse.urljoin(url, location)
                continue
            if status != 200:
                raise LogoRefused("host answers HTTP %d" % status)
            return sniff(body), body
        raise LogoRefused("too many redirects")


# -- the image -------------------------------------------------------------

_SVG_BANNED = re.compile(
    r"<\s*(script|foreignobject|iframe|embed|object|use\b[^>]*https?:)"
    r"|javascript:|<!entity|\son[a-z]+\s*=", re.I)


def _side(pixels: int) -> None:
    if not 0 < pixels <= MAX_PIXELS_A_SIDE:
        raise LogoRefused("image is larger than %d pixels a side"
                          % MAX_PIXELS_A_SIDE)


def _check_png(body: bytes) -> None:
    if len(body) < 33 or body[12:16] != b"IHDR":
        raise LogoRefused("PNG has no header")
    _side(int.from_bytes(body[16:20], "big"))
    _side(int.from_bytes(body[20:24], "big"))
    data = body.find(b"IDAT")
    if b"acTL" in (body if data < 0 else body[:data]):
        raise LogoRefused("image is animated")


def _check_jpeg(body: bytes) -> None:
    """Walk the segments to the frame header, which holds the size."""
    at = 2
    while at + 9 <= len(body):
        if body[at] != 0xFF:
            raise LogoRefused("JPEG is damaged")
        marker = body[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if 0xD0 <= marker <= 0xD9 or marker == 0x01:
            at += 2
            continue
        length = int.from_bytes(body[at + 2:at + 4], "big")
        if length < 2:
            raise LogoRefused("JPEG is damaged")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            _side(int.from_bytes(body[at + 5:at + 7], "big"))
            _side(int.from_bytes(body[at + 7:at + 9], "big"))
            return
        at += 2 + length
    raise LogoRefused("JPEG has no frame header")


def _check_webp(body: bytes) -> None:
    kind = body[12:16]
    if len(body) < 30:
        raise LogoRefused("WebP has no header")
    if kind == b"VP8X":
        if body[20] & 0x02:
            raise LogoRefused("image is animated")
        _side(int.from_bytes(body[24:27], "little") + 1)
        _side(int.from_bytes(body[27:30], "little") + 1)
    elif kind == b"VP8 ":
        if body[23:26] != b"\x9d\x01\x2a":
            raise LogoRefused("WebP is damaged")
        _side(int.from_bytes(body[26:28], "little") & 0x3FFF)
        _side(int.from_bytes(body[28:30], "little") & 0x3FFF)
    elif kind == b"VP8L":
        if body[20] != 0x2F:
            raise LogoRefused("WebP is damaged")
        bits = int.from_bytes(body[21:25], "little")
        _side((bits & 0x3FFF) + 1)
        _side(((bits >> 14) & 0x3FFF) + 1)
    else:
        raise LogoRefused("WebP is of an unknown kind")


def _check_svg(body: bytes) -> None:
    if len(body) > MAX_SVG_BYTES:
        raise LogoRefused("SVG is over %d bytes" % MAX_SVG_BYTES)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise LogoRefused("SVG is not UTF-8") from None
    if _SVG_BANNED.search(text):
        raise LogoRefused("SVG holds script or an outside reference")


def sniff(body: bytes) -> str:
    """The content type of an image, from its bytes. Refuses anything that
    is not a still PNG, JPEG, WebP or SVG inside the limits."""
    if not body:
        raise LogoRefused("empty response")
    if len(body) > MAX_RASTER_BYTES:
        raise LogoRefused("image is over %d bytes" % MAX_RASTER_BYTES)
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        _check_png(body)
        return PNG
    if body.startswith(b"\xff\xd8\xff"):
        _check_jpeg(body)
        return JPEG
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        _check_webp(body)
        return WEBP
    head = body[:2048].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith((b"<svg", b"<?xml", b"<!doctype svg", b"<!--")) \
            and b"<svg" in head:
        _check_svg(body)
        return SVG
    raise LogoRefused("not a PNG, JPEG, WebP or SVG image")


# -- the store -------------------------------------------------------------

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_hash(url: str) -> str:
    """What the store keeps in place of an owner's address."""
    return _sha256(url.encode("utf-8"))


def _older_than(stamp: Optional[str], now: datetime.datetime, days: int) -> bool:
    try:
        then = datetime.datetime.fromisoformat(stamp or "")
    except ValueError:
        return True
    if then.tzinfo is None:
        then = then.replace(tzinfo=datetime.timezone.utc)
    return now - then > datetime.timedelta(days=days)


def plan(urls: Dict[int, str], unread: Set[int],
         stored: Dict[int, Dict[str, Any]],
         now: datetime.datetime) -> Tuple[List[int], List[int]]:
    """(netuids to fetch, netuids to remove).

    `urls` is every subnet's address from one chain read; `unread` is the
    subnets whose identity did not decode, which are left as they are. A
    subnet is fetched when it has no stored logo, when its address changed,
    or when its stored logo is older than REFRESH_DAYS. A stored logo is
    removed when its subnet has no address any more."""
    fetch = [netuid for netuid, url in sorted(urls.items())
             if url and netuid not in unread and (
                 netuid not in stored
                 or stored[netuid].get("source_hash") != source_hash(url)
                 or _older_than(stored[netuid].get("checked_at"), now,
                                REFRESH_DAYS))]
    remove = [netuid for netuid in sorted(stored)
              if netuid not in unread and not urls.get(netuid)]
    return fetch, remove


def sync(urls: Dict[int, str], unread: Set[int], store_url: str, key: str,
         transport: Transport, fetch: Fetcher = fetch_logo,
         now: Optional[datetime.datetime] = None
         ) -> Tuple[Dict[str, List[int]], Dict[int, str]]:
    """Bring the stored logos in line with the chain's addresses.

    Returns the netuids by outcome (stored, unchanged, refused, removed) and
    the reason of each refused one. A refused logo whose address is the one already stored keeps its stored
    image (the host may be down today); one whose address changed loses it,
    since the stored image belongs to the old address. Raises StoreError on
    any store failure, and before any change when the run would remove too
    large a share of the stored logos."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    stamp = now.isoformat()
    headers = {"apikey": key, "Accept": "application/json"}

    def call(method: str, path: str, body: Optional[Any] = None,
             prefer: Optional[str] = None) -> bytes:
        merged = dict(headers)
        payload = None
        if body is not None:
            merged["Content-Type"] = "application/json"
            payload = json.dumps(body).encode("utf-8")
        if prefer:
            merged["Prefer"] = prefer
        try:
            status, answer = transport(method, store_url + path, merged, payload)
        except (urllib.error.URLError, OSError, atlas_bounds.TooLarge) as exc:
            raise StoreError("%s %s failed: %s" % (method, path, exc)) from None
        if not 200 <= status < 300:
            raise StoreError("%s %s returned HTTP %d: %s" % (
                method, path, status, answer[:300].decode("utf-8", "replace")))
        return answer

    rows = json.loads(call(
        "GET", "/rest/v1/%s?select=netuid,source_hash,content_hash,checked_at"
        % TABLE) or b"[]")
    stored = {int(row["netuid"]): row for row in rows}
    to_fetch, to_remove = plan(urls, unread, stored, now)
    if len(to_remove) >= MIN_REMOVED_BEFORE_GUARD \
            and len(to_remove) > MAX_REMOVED_SHARE * len(stored):
        raise StoreError("the chain read would remove %d of %d stored logos; "
                         "nothing was changed" % (len(to_remove), len(stored)))

    out: Dict[str, List[int]] = {"stored": [], "unchanged": [], "refused": [],
                                 "removed": []}
    reasons: Dict[int, str] = {}

    def remove(netuid: int) -> None:
        call("DELETE", "/rest/v1/%s?netuid=eq.%d" % (TABLE, netuid))
        out["removed"].append(netuid)

    for netuid in to_remove:
        remove(netuid)
    for netuid in to_fetch:
        source = source_hash(urls[netuid])
        old = stored.get(netuid)
        try:
            content_type, body = fetch(urls[netuid])
        except LogoRefused as exc:
            out["refused"].append(netuid)
            reasons[netuid] = str(exc)
            if old and old.get("source_hash") != source:
                remove(netuid)
            continue
        digest = _sha256(body)
        if old and old.get("content_hash") == digest \
                and old.get("source_hash") == source:
            call("PATCH", "/rest/v1/%s?netuid=eq.%d" % (TABLE, netuid),
                 {"checked_at": stamp}, "return=minimal")
            out["unchanged"].append(netuid)
            continue
        call("POST", "/rest/v1/%s?on_conflict=netuid" % TABLE, [{
            "netuid": netuid, "content_type": content_type,
            "content_hash": digest, "source_hash": source,
            "body": base64.b64encode(body).decode("ascii"),
            "checked_at": stamp, "published_at": stamp}],
            "resolution=merge-duplicates,return=minimal")
        out["stored"].append(netuid)
    return out, reasons
