"""Bounded reads of third-party repositories (change: bounded-reads;
audit 2026-12-07, item P4): git output, manifests, econ surface files."""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import _helpers as h  # noqa: E402
from _helpers import fleet  # noqa: E402
import atlas_fleet_metrics as met  # noqa: E402
import atlas_fleet_signals as sig  # noqa: E402

WHEN = "2026-12-07T00:00:00+00:00"
BIG = "".join("filler-package-%05d==1.0\n" % n for n in range(4000))


def small_git(limit):
    """The real git runner with a low output limit."""
    def run(cwd, args, **kwargs):
        return fleet._run_git(cwd, args, max_output_bytes=limit, **kwargs)
    return run


class CloneBase(unittest.TestCase):
    FILES = {"README.md": "# fixture\n"}

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.origin = h.make_origin(self.tmp, files=self.FILES)
        self.clone = os.path.join(self.tmp, "clones", "5")
        state = fleet.setup_clone(self.clone, self.origin)
        self.assertEqual(state["status"], "active", state)


class GitOutputTests(CloneBase):
    FILES = {"README.md": "# fixture\n", "big.txt": BIG,
             "crlf.txt": "one\r\ntwo\r\n"}

    def test_output_inside_the_limit_is_returned(self):
        code, out, _ = fleet._run_git(self.clone, ["show", "HEAD:big.txt"])
        self.assertEqual((code, out), (0, BIG))

    def test_output_over_the_limit_fails_the_call(self):
        code, out, err = fleet._run_git(
            self.clone, ["show", "HEAD:big.txt"], max_output_bytes=1000)
        self.assertEqual(code, fleet.GIT_EXIT_OVERSIZE)
        self.assertEqual(out, "")
        self.assertIn("1000 bytes", err)

    def test_line_ends_are_translated_as_before(self):
        code, out, _ = fleet._run_git(self.clone, ["show", "HEAD:crlf.txt"])
        self.assertEqual((code, out), (0, "one\ntwo\n"))

    def test_a_timeout_keeps_its_exit_code(self):
        self.assertEqual(fleet.GIT_EXIT_TIMEOUT, 124)
        self.assertNotEqual(fleet.GIT_EXIT_OVERSIZE, fleet.GIT_EXIT_TIMEOUT)

    def test_an_oversized_commit_log_fails_the_activity_read(self):
        self.assertTrue(met._commit_log(self.clone, fleet._run_git))
        with self.assertRaises(RuntimeError):
            met._commit_log(self.clone, small_git(10))
        with self.assertRaises(RuntimeError):
            met._commit_log_ids(self.clone, small_git(10))

    def test_an_oversized_diff_fails_the_range(self):
        prev = h.git(self.clone, "rev-parse", "HEAD")
        h.add_commit(self.origin, "requirements.txt", BIG)
        result = fleet.update_clone(self.clone, "main", prev)
        self.assertEqual(result["status"], "ok", result)
        new = h.git(self.clone, "rev-parse", "HEAD")
        added = sig._diff_added_lines(self.clone, prev, new,
                                      ["requirements.txt"])
        self.assertEqual(len(added["requirements.txt"]), 4000)
        with self.assertRaises(RuntimeError):
            sig._diff_added_lines(self.clone, prev, new,
                                  ["requirements.txt"], git=small_git(1000))


class ManifestSeedTests(CloneBase):
    FILES = {"requirements.txt": BIG}

    def setUp(self):
        super().setUp()
        self.conn = fleet.open_store(os.path.join(self.tmp, "fleet.db"))
        self.addCleanup(self.conn.close)
        sig.ensure_schema(self.conn)

    def seed(self):
        return sig.seed_epoch(self.conn, sig.DEFAULT_SIGNALS_CFG, [], 5, 1,
                              self.clone, WHEN, True, WHEN)

    def adoptions(self):
        return self.conn.execute(
            "SELECT count(*) FROM signal_adoptions").fetchone()[0]

    def test_a_manifest_inside_the_limit_is_read(self):
        outcome = self.seed()
        self.assertEqual(outcome["oversize"], 0)
        self.assertGreater(outcome["adoptions"], 0)

    def test_a_manifest_over_the_limit_is_skipped_and_counted(self):
        with mock.patch.object(sig, "MAX_MANIFEST_BYTES", 1000):
            outcome = self.seed()
        self.assertEqual(outcome["manifests"], 1)
        self.assertEqual(outcome["oversize"], 1)
        self.assertEqual(outcome["adoptions"], 0)
        self.assertEqual(self.adoptions(), 0)

    def test_the_limit_is_one_mebibyte(self):
        self.assertEqual(sig.MAX_MANIFEST_BYTES, 1024 * 1024)


class EconScanTests(CloneBase):
    FILES = {"validator/reward.py": "BURN_FRACTION = 0.99\n"}

    def test_a_file_inside_the_limit_is_scanned(self):
        out = met.scan_clone_emissions(self.clone, met.DEFAULT_METRICS_CFG)
        self.assertEqual(len(out["routes"]), 1, out)

    def test_a_file_over_the_limit_is_not_read(self):
        cfg = dict(met.DEFAULT_METRICS_CFG, max_file_bytes=10)
        out = met.scan_clone_emissions(self.clone, cfg)
        self.assertEqual(out["routes"], [])
        self.assertEqual(out["files_scanned"], 1)


if __name__ == "__main__":
    unittest.main()
