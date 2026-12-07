"""The fleet store's retention (change: store-retention)."""

import datetime
import json
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import _helpers as h  # noqa: E402
from _helpers import fleet  # noqa: E402
import atlas_fleet_metrics as met  # noqa: E402
import atlas_fleet_signals as sig  # noqa: E402
from test_metrics import MetricsBase  # noqa: E402

NOW = datetime.datetime.now(tz=datetime.timezone.utc)


def ago(days):
    return (NOW - datetime.timedelta(days=days)).isoformat()


class BranchTipRetentionTests(MetricsBase):
    def tips(self, netuid, days, changed=0):
        self.conn.execute(
            "INSERT INTO metric_branch_tips (netuid, epoch, pass_ts, "
            "tips_json, tips_count, changed_tips) VALUES (?, 1, ?, ?, 1, ?)",
            (netuid, ago(days), json.dumps({"main": "a" * 40}), changed))
        self.conn.commit()

    def kept(self):
        return [(n, ts) for n, ts in self.conn.execute(
            "SELECT netuid, pass_ts FROM metric_branch_tips "
            "ORDER BY netuid, pass_ts")]

    def reconcile(self):
        origin = h.make_origin(self.tmp, name="keep_origin",
                               files={"README.md": "x\n"})
        identity = {"status": "ok", "freshness_status": "fresh",
                    "block_reference": 1,
                    "values": {"complete": True, "count": 1, "subnets": [
                        {"netuid": 1,
                         "github_repo": "https://github.com/org/repo",
                         "owner_ss58": None, "subnet_name": "x"}]}}

        def setup(clone_dir, url, token=None, caps=None):
            return fleet.setup_clone(clone_dir, origin, caps=caps)

        return fleet.reconcile(self.conn, identity, self.config, setup=setup)

    def test_a_pass_deletes_snapshots_older_than_thirty_days(self):
        for days in (45, 31, 29, 2):
            self.tips(7, days)
        summary = self.reconcile()
        self.assertEqual(summary["pruned"], {"metric_branch_tips": 2})
        self.assertEqual([row for row in self.kept() if row[0] == 7],
                         [(7, ago(29)), (7, ago(2))])
        # This pass's own snapshot of the cloned subnet is there too.
        self.assertEqual(len([row for row in self.kept() if row[0] == 1]), 1)

    def test_a_silent_subnet_keeps_its_last_snapshot(self):
        self.tips(9, 80)
        self.tips(9, 60, changed=3)
        summary = self.reconcile()
        self.assertEqual(summary["pruned"], {"metric_branch_tips": 1})
        self.assertEqual([row for row in self.kept() if row[0] == 9],
                         [(9, ago(60))])
        self.assertEqual(met._latest_branch_pulse(self.conn)[9],
                         {"changed_tips": 3, "tips_count": 1})

    def test_a_broken_policy_is_audited_and_the_pass_still_ends(self):
        self.tips(7, 45)
        bad = os.path.join(self.tmp, "retention.json")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write('{"tables": {"metric_branch_tips": "sometimes"}}')
        saved = fleet.RETENTION_FILE
        fleet.RETENTION_FILE = bad
        self.addCleanup(setattr, fleet, "RETENTION_FILE", saved)
        summary = self.reconcile()
        self.assertIn("error", summary["pruned"])
        self.assertNotIn("error", summary["metrics"])
        self.assertEqual([row for row in self.kept() if row[0] == 7],
                         [(7, ago(45))])
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM audit WHERE action = 'prune-failed'"
        ).fetchone()[0], 1)

    def test_the_tracked_policy_keeps_what_the_gate_needs(self):
        policy = fleet.atlas_store.load_retention(fleet.RETENTION_FILE)
        self.assertEqual(policy["metric_branch_tips"], {
            "days": 30, "column": "pass_ts", "keep_latest_per": "netuid"})
        for table in ("signal_events", "signal_entries", "signal_outcomes",
                      "signal_adoptions", "signal_econ_verdicts",
                      "change_ranges", "audit"):
            self.assertEqual(policy[table], "forever", table)


class IndexTests(MetricsBase):
    def test_the_cooldown_lookup_uses_an_index(self):
        sig.ensure_schema(self.conn)
        plan = " ".join(row[3] for row in self.conn.execute(
            "EXPLAIN QUERY PLAN SELECT id FROM signal_events WHERE class = ? "
            "AND tier = ? AND netuid = ? AND created_at >= ?",
            ("c", "t", 1, ago(1))))
        self.assertIn("signal_events_netuid_created", plan)


if __name__ == "__main__":
    unittest.main()
