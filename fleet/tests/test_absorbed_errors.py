"""A fail-soft path names the error it absorbs (change:
log-absorbed-errors; audit 2026-12-07, item Q2). Each of these paths
still returns its fallback; the journal now shows why."""

import contextlib
import io
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import _helpers  # noqa: E402,F401  (puts the fleet modules on sys.path)
import atlas_fleet_mining as mining  # noqa: E402
import atlas_fleet_signals as sig  # noqa: E402
import atlas_secrets  # noqa: E402

SECRET = "fixture-credential-0042"


class BrokenLive:
    """Stands in for atlas_live: every call raises with a secret in the
    message."""

    def __getattr__(self, name):
        def fail(*_args, **_kwargs):
            raise RuntimeError("no %s for key %s" % (name, SECRET))
        return fail


class WatchFailsLive:
    """A live-data layer whose snapshot reads and whose watch raises."""

    def __init__(self):
        self.closed = False

    def load_config(self):
        return {"db": "unused"}

    def resolve(self, path):
        return path

    def open_store(self, _path):
        return self

    def close(self):
        self.closed = True

    def read_mining_snapshot(self, _config, connection=None):
        return {"ok": True, "values": {"SubnetworkN": {1: 4, 2: 8}},
                "block_hash": "0x00", "block_number": 7}

    def run_subnet_param_watch(self, *_args, **_kwargs):
        raise sqlite3.OperationalError("locked by %s" % SECRET)


class AbsorbedErrorTest(unittest.TestCase):
    def setUp(self):
        saved = list(atlas_secrets.REGISTERED)
        self.addCleanup(lambda: atlas_secrets.REGISTERED.__setitem__(
            slice(None), saved))
        atlas_secrets.register(SECRET)

    def captured(self, call):
        stream = io.StringIO()
        with contextlib.redirect_stderr(stream):
            result = call()
        return result, stream.getvalue()

    def check_line(self, text, prefix, error_type):
        lines = text.splitlines()
        self.assertEqual(len(lines), 1, text)
        self.assertTrue(lines[0].startswith(prefix), lines[0])
        self.assertIn(error_type, lines[0])
        self.assertNotIn(SECRET, lines[0])
        self.assertIn(atlas_secrets.MARKER, lines[0])

    def test_price_snapshot_failure_is_named(self):
        with mock.patch.dict(sys.modules, {"atlas_live": BrokenLive()}):
            result, text = self.captured(sig.default_price_fetcher)
        self.assertIsNone(result)
        self.check_line(text, "atlas_fleet_signals: price snapshot not read: ",
                        "RuntimeError")

    def test_livedata_path_failure_is_named(self):
        with mock.patch.dict(sys.modules, {"atlas_live": BrokenLive()}):
            result, text = self.captured(sig._livedata_db_path)
        self.assertIsNone(result)
        self.check_line(
            text, "atlas_fleet_signals: livedata store path not resolved: ",
            "RuntimeError")

    def test_unreadable_notifier_config_is_named(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "telegram"))
            with open(os.path.join(root, "telegram", "config.json"), "w",
                      encoding="utf-8") as handle:
                handle.write("{not json")
            with mock.patch.object(sig, "_REPO_ROOT", root):
                result, text = self.captured(sig.delivery_tiers)
        self.assertEqual(result, {})
        lines = text.splitlines()
        self.assertEqual(len(lines), 1, text)
        self.assertTrue(lines[0].startswith(
            "atlas_fleet_signals: notifier tiers not read: JSONDecodeError"),
            lines[0])

    def test_a_readable_notifier_config_prints_nothing(self):
        result, text = self.captured(sig.delivery_tiers)
        self.assertTrue(result)
        self.assertEqual(text, "")

    def test_a_failed_param_watch_is_named_and_the_snapshot_returns(self):
        live = WatchFailsLive()
        snapshot, text = self.captured(
            lambda: mining.collect_snapshot({}, live=live))
        self.assertTrue(snapshot["ok"])
        self.assertTrue(live.closed)
        lines = text.splitlines()
        self.assertEqual(len(lines), 2, text)  # one line per watched item
        for line, item in zip(lines, ("CollateralLockShare",
                                      "SubnetEmissionEnabled")):
            self.assertTrue(line.startswith(
                "atlas_fleet_mining: %s watch failed: OperationalError" % item),
                line)
            self.assertNotIn(SECRET, line)


if __name__ == "__main__":
    unittest.main()
