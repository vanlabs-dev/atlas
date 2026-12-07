"""The live-data store's retention (change: store-retention)."""

import datetime
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import atlas_live as al  # noqa: E402

NOW = datetime.datetime.now(tz=datetime.timezone.utc)


def ago(days):
    return (NOW - datetime.timedelta(days=days)).isoformat()


class ChainParamRetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)

    def reading(self, item, value, days):
        """One stored reading, dated `days` ago."""
        transition = al._record_param(self.conn, item, value, "chain", 1, None)
        self.conn.execute(
            "UPDATE chain_params SET observed_at = ? WHERE id = "
            "(SELECT MAX(id) FROM chain_params)", (ago(days),))
        self.conn.commit()
        return transition

    def readings(self, item):
        return [row[0] for row in self.conn.execute(
            "SELECT value FROM chain_params WHERE item = ? ORDER BY id",
            (item,))]

    def test_readings_older_than_ninety_days_go(self):
        for value, days in ((1, 120), (2, 95), (3, 89), (4, 0)):
            self.reading("Tempo", value, days)
        self.assertEqual(al.prune_store(self.conn), {"chain_params": 2})
        self.assertEqual(self.readings("Tempo"), ["3", "4"])

    def test_a_parameter_that_is_no_longer_read_keeps_its_last_value(self):
        self.reading("Retired", 7, 300)
        self.reading("Retired", 8, 200)
        self.reading("Tempo", 1, 0)
        self.assertEqual(al.prune_store(self.conn), {"chain_params": 1})
        self.assertEqual(self.readings("Retired"), ["8"])
        self.assertEqual(self.readings("Tempo"), ["1"])

    def test_pruning_makes_no_false_change_and_hides_no_real_one(self):
        self.reading("Tempo", 360, 200)
        self.reading("Tempo", 360, 150)
        al.prune_store(self.conn)
        self.assertEqual(self.readings("Tempo"), ["360"])
        self.assertIsNone(self.reading("Tempo", 360, 0))
        transition = self.reading("Tempo", 720, 0)
        self.assertEqual((transition["prev_value"], transition["new_value"]),
                         ("360", "720"))

    def test_the_change_record_is_never_pruned(self):
        self.reading("Tempo", 360, 400)
        self.reading("Tempo", 720, 399)
        self.conn.execute("UPDATE chain_param_events SET observed_at = ?",
                          (ago(399),))
        self.conn.commit()
        al.prune_store(self.conn)
        self.assertEqual(self.conn.execute(
            "SELECT prev_value, new_value FROM chain_param_events"
        ).fetchall(), [("360", "720")])
        policy = al.atlas_store.load_retention(al.RETENTION_FILE)
        self.assertEqual(policy["chain_params"], {
            "days": 90, "column": "observed_at", "keep_latest_per": "item"})
        for table in ("chain_param_events", "gate_events", "gate_state",
                      "spec_upgrades", "network_vitals"):
            self.assertEqual(policy[table], "forever", table)

    def test_a_broken_policy_is_a_health_event_and_deletes_nothing(self):
        self.reading("Tempo", 1, 200)
        self.reading("Tempo", 2, 150)
        bad = os.path.join(self.tmp.name, "retention.json")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write('{"tables": {"chain_params": {"days": 0, '
                         '"column": "observed_at"}}}')
        result = al.prune_store(self.conn, bad)
        self.assertIn("error", result)
        self.assertEqual(self.readings("Tempo"), ["1", "2"])
        self.assertEqual(self.conn.execute(
            "SELECT provider, operation, category FROM integration_health"
        ).fetchall(), [("store", "prune", "prune-failed")])

    def test_a_missing_policy_file_is_a_health_event(self):
        result = al.prune_store(
            self.conn, os.path.join(self.tmp.name, "absent.json"))
        self.assertIn("error", result)
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM integration_health").fetchone()[0], 1)


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)

    def plan(self, sql, args):
        return " ".join(row[3] for row in self.conn.execute(
            "EXPLAIN QUERY PLAN " + sql, args))

    def test_the_hover_count_uses_an_index(self):
        self.assertIn("gate_events_netuid_observed", self.plan(
            "SELECT COUNT(*) FROM gate_events WHERE netuid = ? "
            "AND observed_at > ?", (1, ago(1))))

    def test_the_newest_row_check_of_the_prune_uses_an_index(self):
        self.assertIn("chain_params_item_observed", self.plan(
            'SELECT 1 FROM chain_params AS newer WHERE newer."item" = ? '
            'AND newer."observed_at" > ?', ("Tempo", ago(1))))

    def test_the_last_value_lookup_keeps_its_index(self):
        self.assertIn("chain_params_item_id", self.plan(
            "SELECT value, provenance FROM chain_params WHERE item = ? "
            "ORDER BY id DESC LIMIT 1", ("Tempo",)))


if __name__ == "__main__":
    unittest.main()
