"""Bounded GitHub API reply (change: bounded-reads; audit 2026-12-07,
item P4). urlopen is stubbed: no test reaches the network."""

import io
import json
import unittest
from unittest import mock

from _helpers import arp


class Reply(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class RepoMetadataTests(unittest.TestCase):
    def test_a_reply_inside_the_limit_is_parsed(self):
        body = json.dumps({"full_name": "opentensor/subtensor"}).encode()
        with mock.patch("urllib.request.urlopen", return_value=Reply(body)):
            got = arp.fetch_repo_metadata("opentensor", "subtensor")
        self.assertEqual(got["full_name"], "opentensor/subtensor")

    def test_a_reply_over_the_limit_fails_the_identity_check(self):
        body = json.dumps({"full_name": "x" * 500}).encode()
        with mock.patch.object(arp, "API_MAX_BODY_BYTES", 100), \
                mock.patch("urllib.request.urlopen",
                           return_value=Reply(body)):
            with self.assertRaises(arp.FatalRepoError) as caught:
                arp.fetch_repo_metadata("opentensor", "subtensor")
        self.assertIn("over 100 bytes", str(caught.exception))
        self.assertIn("identity cannot be validated", str(caught.exception))

    def test_the_limit_is_one_mebibyte(self):
        self.assertEqual(arp.API_MAX_BODY_BYTES, 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
