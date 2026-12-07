"""Bounded provider and RPC replies (change: bounded-reads; audit
2026-12-07, item P4). urlopen is stubbed: no test reaches the network."""

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))
sys.path.insert(0, _HERE)

import atlas_live as al  # noqa: E402
from test_plumbing import make_config  # noqa: E402


class Reply:
    def __init__(self, body, status=200):
        self.status = status
        self.headers = {"Content-Type": "application/json"}
        self._body = io.BytesIO(body)

    def read(self, size=-1):
        return self._body.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def config(tmp):
    cfg = make_config(tmp)
    cfg["gate_signal"] = {"rpc_endpoints": ["https://a.invalid",
                                            "https://b.invalid"]}
    return cfg


class HttpGetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = config(self.tmp)

    def get(self, reply):
        with mock.patch("urllib.request.urlopen", side_effect=reply) as urlopen:
            result = al.http_get(self.config, "taoswap", "/subnets")
        return result, urlopen.call_count

    def test_a_body_inside_the_limit_is_returned(self):
        result, calls = self.get(lambda *a, **k: Reply(b'{"a": 1}'))
        self.assertTrue(result["ok"])
        self.assertEqual(result["body"], b'{"a": 1}')
        self.assertEqual(calls, 1)

    def test_a_body_over_the_limit_fails_without_a_retry(self):
        with mock.patch.object(al, "MAX_BODY_BYTES", 100):
            result, calls = self.get(lambda *a, **k: Reply(b"x" * 101))
        self.assertFalse(result["ok"])
        self.assertEqual(result["body"], b"")
        self.assertEqual(result["status"], 200)
        self.assertIn("over 100 bytes", result["error"])
        self.assertEqual(calls, 1)
        self.assertEqual(result["attempts"], 1)

    def test_an_error_body_is_cut(self):
        def refuse(*args, **kwargs):
            raise urllib.error.HTTPError(
                "https://example.invalid", 404, "Not Found", {},
                io.BytesIO(b"e" * 500))
        with mock.patch.object(al, "MAX_ERROR_BODY_BYTES", 50):
            result, _ = self.get(refuse)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 404)
        self.assertEqual(result["body"], b"e" * 50)

    def test_the_limits(self):
        self.assertEqual(al.MAX_BODY_BYTES, 32 * 1024 * 1024)
        self.assertEqual(al.MAX_ERROR_BODY_BYTES, 64 * 1024)


class RpcCallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.config = config(self.tmp)

    def test_a_reply_inside_the_limit_is_parsed(self):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": "0x01"})
        with mock.patch("urllib.request.urlopen",
                        side_effect=lambda *a, **k: Reply(body.encode())):
            result = al._rpc_call(self.config, "chain_getFinalizedHead", [])
        self.assertEqual(result, {"ok": True, "result": "0x01",
                                  "endpoint": "https://a.invalid"})

    def test_a_reply_over_the_limit_goes_to_the_next_endpoint_once(self):
        big = json.dumps({"jsonrpc": "2.0", "id": 1,
                          "result": "0x" + "00" * 500}).encode()
        with mock.patch.object(al, "MAX_BODY_BYTES", 100), \
                mock.patch("urllib.request.urlopen",
                           side_effect=lambda *a, **k: Reply(big)) as urlopen:
            result = al._rpc_call(self.config, "state_getMetadata", [])
        self.assertFalse(result["ok"])
        self.assertIn("over 100 bytes", result["error"])
        asked = [call.args[0].full_url for call in urlopen.call_args_list]
        self.assertEqual(asked, ["https://a.invalid", "https://b.invalid"])


if __name__ == "__main__":
    unittest.main()
