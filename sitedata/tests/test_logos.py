"""Subnet logos (sitedata/logos.py, change: subnet-logos). No test reaches
the network: the resolver, the HTTP hop, the fetcher and the store are
fakes."""

import base64
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import atlas_sitedata as s  # noqa: E402
import logos  # noqa: E402

URL = "https://example.supabase.co"
KEY = "sb_secret_testkeyAAAAAAAAAAAAAAAAAAAAAA"
NOW = datetime.datetime(2026, 12, 10, 4, 40, tzinfo=datetime.timezone.utc)
PUBLIC = ["93.184.216.34"]


def png(width=64, height=64, animated=False):
    head = (b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR"
            + width.to_bytes(4, "big") + height.to_bytes(4, "big")
            + b"\x08\x06\x00\x00\x00" + b"\x00\x00\x00\x00")
    return head + (b"\x00\x00\x00\x08acTL" + b"\x00" * 12 if animated else b"") \
        + b"\x00\x00\x00\x01IDAT\x00" + b"\x00" * 4


def jpeg(width=64, height=64):
    app0 = b"\xff\xe0" + (16).to_bytes(2, "big") + b"JFIF\x00" + b"\x00" * 9
    sof = (b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08"
           + height.to_bytes(2, "big") + width.to_bytes(2, "big") + b"\x00" * 10)
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def webp(kind, width=64, height=64, animated=False):
    if kind == "VP8X":
        chunk = (bytes([0x02 if animated else 0x00]) + b"\x00" * 3
                 + (width - 1).to_bytes(3, "little")
                 + (height - 1).to_bytes(3, "little"))
    elif kind == "VP8 ":
        chunk = (b"\x00\x00\x00\x9d\x01\x2a" + width.to_bytes(2, "little")
                 + height.to_bytes(2, "little"))
    else:
        chunk = b"\x2f" + ((width - 1) | ((height - 1) << 14)).to_bytes(
            4, "little") + b"\x00" * 5
    body = b"WEBP" + kind.encode() + len(chunk).to_bytes(4, "little") + chunk
    return b"RIFF" + len(body).to_bytes(4, "little") + body + b"\x00" * 8


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8"><rect width="8" height="8"/></svg>'


class Address(unittest.TestCase):
    def test_a_plain_https_address_passes(self):
        self.assertEqual(logos.check_url("https://example.org/a/logo.png?v=2"),
                         ("example.org", "/a/logo.png?v=2"))
        self.assertEqual(logos.check_url("https://example.org"),
                         ("example.org", "/"))
        self.assertEqual(logos.check_url("https://example.org:443/x"),
                         ("example.org", "/x"))

    def test_every_other_shape_is_refused(self):
        for bad in ("", "http://example.org/logo.png", "ftp://example.org/x",
                    "data:image/png;base64,AAAA", "file:///etc/passwd",
                    "https://user:pw@example.org/x", "https://example.org:8443/x",
                    "https://127.0.0.1/x", "https://[::1]/x", "https://10.0.0.5/x",
                    "https://localhost/x", "https:///x", "https://exa mple.org/x",
                    "https://example.org/é.png", "//example.org/x",
                    "https://example.org:port/x",
                    "https://example.org/" + "a" * 1100):
            with self.subTest(bad=bad[:40]):
                with self.assertRaises(logos.LogoRefused):
                    logos.check_url(bad)

    def test_a_host_must_resolve_to_public_addresses_only(self):
        self.assertEqual(logos.public_address("example.org", lambda h: PUBLIC),
                         PUBLIC[0])
        for private in (["127.0.0.1"], ["10.1.2.3"], ["192.168.1.20"],
                        ["169.254.169.254"], ["::1"], ["fe80::1%eth0"],
                        ["fd00::5"], ["::ffff:192.168.1.20"], ["100.64.0.9"],
                        ["0.0.0.0"], PUBLIC + ["192.168.1.20"], [], ["nope"]):
            with self.subTest(private=private):
                with self.assertRaises(logos.LogoRefused):
                    logos.public_address("example.org", lambda h, p=private: p)


class Image(unittest.TestCase):
    def test_the_type_comes_from_the_bytes(self):
        self.assertEqual(logos.sniff(png()), logos.PNG)
        self.assertEqual(logos.sniff(jpeg()), logos.JPEG)
        for kind in ("VP8X", "VP8 ", "VP8L"):
            self.assertEqual(logos.sniff(webp(kind)), logos.WEBP, kind)
        self.assertEqual(logos.sniff(SVG), logos.SVG)
        self.assertEqual(logos.sniff(b'\xef\xbb\xbf<?xml version="1.0"?>\n' + SVG),
                         logos.SVG)

    def test_what_is_not_a_still_image_is_refused(self):
        for bad in (b"", b"<html><body>404</body></html>", b"GIF89a" + b"\x00" * 40,
                    b"\x00\x00\x01\x00" + b"\x00" * 40, b"%PDF-1.7",
                    b'{"error":"not found"}', png(animated=True),
                    webp("VP8X", animated=True), b"<?xml version='1.0'?><rss/>"):
            with self.subTest(bad=bad[:12]):
                with self.assertRaises(logos.LogoRefused):
                    logos.sniff(bad)

    def test_an_image_over_the_limits_is_refused(self):
        side = logos.MAX_PIXELS_A_SIDE
        self.assertEqual(logos.sniff(png(side, side)), logos.PNG)
        for bad in (png(side + 1, 8), png(8, side + 1), png(0, 8),
                    jpeg(side + 1, 8), jpeg(8, side + 1),
                    webp("VP8X", side + 1, 8), webp("VP8L", 8, side + 1),
                    png() + b"\x00" * logos.MAX_RASTER_BYTES,
                    SVG + b" " * logos.MAX_SVG_BYTES):
            with self.subTest(size=len(bad)):
                with self.assertRaises(logos.LogoRefused):
                    logos.sniff(bad)

    def test_an_svg_with_script_is_refused(self):
        for inner in (b"<script>alert(1)</script>", b'<rect onload="x()"/>',
                      b'<a href="javascript:x()">a</a>', b"<foreignObject/>",
                      b'<use href="https://evil.example/x.svg#a"/>',
                      b"<iframe/>", b"<SCRIPT>x</SCRIPT>"):
            body = SVG.replace(b"<rect", inner + b"<rect", 1)
            with self.subTest(inner=inner):
                with self.assertRaises(logos.LogoRefused):
                    logos.sniff(body)
        with self.assertRaises(logos.LogoRefused):
            logos.sniff(b'<!DOCTYPE svg [<!ENTITY a "aaaa">]>' + SVG)
        with self.assertRaises(logos.LogoRefused):
            logos.sniff(b"<svg>\xff\xfe</svg>")


class Fetch(unittest.TestCase):
    def hops(self, answers):
        """A hop that answers from a list and records what it was asked."""
        asked = []

        def hop(host, address, target):
            asked.append((host, address, target))
            return answers[len(asked) - 1]
        return hop, asked

    def test_the_connection_goes_to_the_checked_address(self):
        hop, asked = self.hops([(200, {}, png())])
        out = logos.fetch_logo("https://example.org/logo.png", hop, lambda h: PUBLIC)
        self.assertEqual(out, (logos.PNG, png()))
        self.assertEqual(asked, [("example.org", PUBLIC[0], "/logo.png")])

    def test_the_response_header_does_not_set_the_type(self):
        hop, _ = self.hops([(200, {"content-type": "image/png"}, b"<html></html>")])
        with self.assertRaises(logos.LogoRefused):
            logos.fetch_logo("https://example.org/logo.png", hop, lambda h: PUBLIC)

    def test_a_redirect_is_checked_like_the_first_address(self):
        hop, asked = self.hops([(302, {"location": "/b.png"}, b""),
                                (301, {"location": "https://cdn.example.net/c.png"}, b""),
                                (200, {}, jpeg())])
        out = logos.fetch_logo("https://example.org/a.png", hop, lambda h: PUBLIC)
        self.assertEqual(out[0], logos.JPEG)
        self.assertEqual([a[0] + a[2] for a in asked],
                         ["example.org/a.png", "example.org/b.png",
                          "cdn.example.net/c.png"])
        for target in ("http://example.org/x.png", "https://192.168.1.1/x.png",
                       "file:///etc/passwd"):
            hop, asked = self.hops([(302, {"location": target}, b"")])
            with self.subTest(target=target):
                with self.assertRaises(logos.LogoRefused):
                    logos.fetch_logo("https://example.org/a.png", hop,
                                     lambda h: PUBLIC)
                self.assertEqual(len(asked), 1)

    def test_a_redirect_to_a_private_host_is_never_asked(self):
        hop, asked = self.hops([(302, {"location": "https://intranet.example/x"}, b"")])

        def resolve(host):
            return ["192.168.1.20"] if host == "intranet.example" else PUBLIC
        with self.assertRaises(logos.LogoRefused):
            logos.fetch_logo("https://example.org/a.png", hop, resolve)
        self.assertEqual(len(asked), 1)

    def test_a_redirect_loop_ends(self):
        hop, asked = self.hops([(302, {"location": "/again"}, b"")] * 10)
        with self.assertRaises(logos.LogoRefused):
            logos.fetch_logo("https://example.org/a.png", hop, lambda h: PUBLIC)
        self.assertEqual(len(asked), logos.MAX_REDIRECTS + 1)

    def test_a_host_that_drips_its_answer_is_refused(self):
        import time

        def slow(host, address, target):
            time.sleep(5)
            return 200, {}, png()
        started = time.monotonic()
        with unittest.mock.patch.object(logos, "FETCH_DEADLINE", 0.2):
            with self.assertRaises(logos.LogoRefused) as caught:
                logos.fetch_logo("https://example.org/a.png", slow, lambda h: PUBLIC)
        self.assertEqual(str(caught.exception), "host answers too slowly")
        self.assertLess(time.monotonic() - started, 2)
        # The alarm is off again and the old handler is back.
        import signal
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        self.assertIsNot(signal.getsignal(signal.SIGALRM), logos._on_alarm)

    def test_an_ipv4_address_is_used_before_an_ipv6_one(self):
        both = ["2606:2800:220:1:248:1893:25c8:1946", "93.184.216.34"]
        self.assertEqual(logos.public_address("example.org", lambda h: both),
                         "93.184.216.34")
        self.assertEqual(logos.public_address("example.org", lambda h: both[:1]),
                         both[0])

    def test_a_failed_answer_is_refused(self):
        for answer in ((404, {}, b""), (500, {}, b""), (302, {}, b"")):
            hop, _ = self.hops([answer])
            with self.assertRaises(logos.LogoRefused):
                logos.fetch_logo("https://example.org/a.png", hop, lambda h: PUBLIC)


class FakeStore:
    """The subnet_logos table behind PostgREST, in memory."""

    def __init__(self, rows=None, down=False):
        self.rows = {r["netuid"]: dict(r) for r in (rows or [])}
        self.down = down
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url))
        if self.down:
            raise OSError("connection refused with key %s" % headers.get("apikey"))
        if headers.get("apikey") != KEY:
            return 401, b'{"message":"Invalid API key"}'
        if method == "GET":
            return 200, json.dumps([
                {k: r[k] for k in ("netuid", "source_hash", "content_hash", "checked_at")}
                for r in self.rows.values()]).encode()
        netuid = int(url.rsplit("eq.", 1)[1]) if "eq." in url else None
        if method == "POST":
            for row in json.loads(body):
                self.rows[row["netuid"]] = row
            return 201, b""
        if method == "PATCH":
            self.rows[netuid].update(json.loads(body))
            return 204, b""
        if method == "DELETE":
            self.rows.pop(netuid, None)
            return 204, b""
        return 405, b""


def row(netuid, url, body, checked=NOW):
    return {"netuid": netuid, "content_type": logos.PNG,
            "content_hash": logos._sha256(body),
            "source_hash": logos.source_hash(url),
            "body": base64.b64encode(body).decode(),
            "checked_at": checked.isoformat(), "published_at": checked.isoformat()}


def fetcher(images):
    """A fetcher over {address: bytes}; an absent address is refused."""
    asked = []

    def fetch(url):
        asked.append(url)
        if url not in images:
            raise logos.LogoRefused("host answers HTTP 404")
        return logos.sniff(images[url]), images[url]
    return fetch, asked


A, B, C = "https://a.example/logo.png", "https://b.example/logo.png", "https://c.example/l.svg"


class Sync(unittest.TestCase):
    def sync(self, urls, store, images, unread=(), now=NOW):
        fetch, asked = fetcher(images)
        out, reasons = logos.sync(urls, set(unread), URL, KEY, store, fetch, now)
        return out, reasons, asked

    def test_a_new_logo_is_stored_with_its_hashes_and_no_address(self):
        store = FakeStore()
        out, _, _ = self.sync({1: A, 2: "", 3: C}, store, {A: png(), C: SVG})
        self.assertEqual(out["stored"], [1, 3])
        stored = store.rows[1]
        self.assertEqual(base64.b64decode(stored["body"]), png())
        self.assertEqual(stored["content_type"], logos.PNG)
        self.assertEqual(stored["content_hash"], logos._sha256(png()))
        self.assertEqual(stored["source_hash"], logos.source_hash(A))
        self.assertEqual(store.rows[3]["content_type"], logos.SVG)
        self.assertNotIn(2, store.rows)
        self.assertNotIn("a.example", json.dumps(store.rows))

    def test_a_current_logo_is_not_fetched_again(self):
        store = FakeStore([row(1, A, png())])
        out, _, asked = self.sync({1: A}, store, {A: png()})
        self.assertEqual(asked, [])
        self.assertEqual(out, {"stored": [], "unchanged": [], "refused": [], "removed": []})
        self.assertEqual([c[0] for c in store.calls], ["GET"])

    def test_an_old_logo_is_read_again_and_only_its_time_moves(self):
        old = NOW - datetime.timedelta(days=logos.REFRESH_DAYS, hours=1)
        store = FakeStore([row(1, A, png(), old)])
        out, _, asked = self.sync({1: A}, store, {A: png()})
        self.assertEqual((asked, out["unchanged"]), ([A], [1]))
        self.assertEqual(store.rows[1]["checked_at"], NOW.isoformat())
        self.assertEqual([c[0] for c in store.calls], ["GET", "PATCH"])

    def test_a_new_image_behind_the_same_address_replaces_the_old(self):
        old = NOW - datetime.timedelta(days=30)
        store = FakeStore([row(1, A, png(), old)])
        out, _, _ = self.sync({1: A}, store, {A: jpeg()})
        self.assertEqual(out["stored"], [1])
        self.assertEqual(store.rows[1]["content_type"], logos.JPEG)

    def test_a_changed_address_is_fetched_at_once(self):
        store = FakeStore([row(1, A, png())])
        out, _, asked = self.sync({1: B}, store, {B: jpeg()})
        self.assertEqual((asked, out["stored"]), ([B], [1]))
        self.assertEqual(store.rows[1]["source_hash"], logos.source_hash(B))

    def test_a_host_that_is_down_keeps_the_stored_logo(self):
        old = NOW - datetime.timedelta(days=30)
        store = FakeStore([row(1, A, png(), old)])
        out, reasons, _ = self.sync({1: A}, store, {})
        self.assertEqual((out["refused"], out["removed"]), ([1], []))
        self.assertEqual(reasons, {1: "host answers HTTP 404"})
        self.assertIn(1, store.rows)

    def test_a_changed_address_that_fails_removes_the_old_logo(self):
        # The stored image belongs to the old address: a netuid can pass to
        # a new subnet, and the old logo must not stand for it.
        store = FakeStore([row(1, A, png())])
        out, _, _ = self.sync({1: B}, store, {})
        self.assertEqual((out["refused"], out["removed"]), ([1], [1]))
        self.assertEqual(store.rows, {})

    def test_a_subnet_with_no_address_loses_its_logo(self):
        store = FakeStore([row(n, A, png()) for n in range(1, 11)])
        out, _, _ = self.sync({n: A for n in range(1, 9)} | {9: ""}, store, {A: png()})
        self.assertEqual(out["removed"], [9, 10])
        self.assertEqual(sorted(store.rows), list(range(1, 9)))

    def test_an_identity_that_did_not_decode_changes_nothing(self):
        store = FakeStore([row(1, A, png()), row(2, A, png())])
        out, _, asked = self.sync({2: B}, store, {B: png()}, unread={1, 2})
        self.assertEqual((asked, out["removed"], out["stored"]), ([], [], []))
        self.assertEqual(sorted(store.rows), [1, 2])

    def test_a_read_that_would_remove_most_logos_changes_nothing(self):
        store = FakeStore([row(n, A, png()) for n in range(1, 11)])
        with self.assertRaises(logos.StoreError) as caught:
            self.sync({n: A for n in range(1, 5)}, store, {A: png()})
        self.assertIn("6 of 10", str(caught.exception))
        self.assertEqual(len(store.rows), 10)
        self.assertEqual([c[0] for c in store.calls], ["GET"])

    def test_a_store_failure_stops_the_run(self):
        with self.assertRaises(logos.StoreError):
            self.sync({1: A}, FakeStore(down=True), {A: png()})
        fetch, _ = fetcher({A: png()})
        with self.assertRaises(logos.StoreError):
            logos.sync({1: A}, set(), URL, "wrong", FakeStore(), fetch, NOW)


class Command(unittest.TestCase):
    def run_logos(self, urls, store, images, env="SUPABASE_URL=%s\nSUPABASE_SECRET_KEY=%s\n" % (URL, KEY)):
        fetch, _ = fetcher(images)
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, ".env")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(env)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = s.run_logos(path, urls, store, fetch)
        return code, out.getvalue(), err.getvalue()

    def test_a_refused_logo_is_reported_and_does_not_fail_the_run(self):
        store = FakeStore()
        code, out, err = self.run_logos(lambda: ({1: A, 2: B, 3: ""}, set()),
                                        store, {A: png()})
        self.assertEqual(code, 0)
        self.assertIn("1 stored, 0 unchanged, 1 refused, 0 removed "
                      "(3 subnets, 2 with an address)", out)
        self.assertIn("SN 2: refused (host answers HTTP 404)", out)
        self.assertNotIn("b.example", out + err)

    def test_a_failed_chain_read_fails_the_run_and_changes_nothing(self):
        store = FakeStore([row(1, A, png())])

        def read():
            raise s.PublishError("chain read failed: no finalized head")
        code, _, err = self.run_logos(read, store, {})
        self.assertEqual(code, 1)
        self.assertIn("chain read failed", err)
        self.assertEqual(store.calls, [])

    def test_a_store_failure_fails_the_run_without_the_key(self):
        code, out, err = self.run_logos(lambda: ({1: A}, set()),
                                        FakeStore(down=True), {A: png()})
        self.assertEqual(code, 1)
        self.assertNotIn(KEY, out + err)

    def test_no_credential_fails_before_any_read(self):
        asked = []

        def read():
            asked.append(1)
            return {1: A}, set()
        code, _, err = self.run_logos(read, FakeStore(), {}, env="")
        self.assertEqual((code, asked), (1, []))
        self.assertIn("SUPABASE_URL", err)


if __name__ == "__main__":
    unittest.main()
