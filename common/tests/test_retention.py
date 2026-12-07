"""The retention policy and the prune step (change: store-retention)."""

import datetime
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import atlas_store  # noqa: E402

NOW = datetime.datetime(2026, 12, 7, tzinfo=datetime.timezone.utc)
SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY, item TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kept (id INTEGER PRIMARY KEY, at TEXT NOT NULL);
"""


def ago(days):
    return (NOW - datetime.timedelta(days=days)).isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.conn = atlas_store.open_store(
            os.path.join(self.tmp, "store.db"), SCHEMA)
        self.addCleanup(self.conn.close)

    def add(self, item, days, table="readings"):
        if table == "readings":
            self.conn.execute(
                "INSERT INTO readings (item, at) VALUES (?, ?)",
                (item, ago(days)))
        else:
            self.conn.execute("INSERT INTO kept (at) VALUES (?)", (ago(days),))
        self.conn.commit()

    def items(self):
        return [(item, at) for item, at in self.conn.execute(
            "SELECT item, at FROM readings ORDER BY id")]


class PruneTests(Base):
    def test_rows_past_the_limit_go_and_the_rest_stay(self):
        for days in (40, 31, 29, 1):
            self.add("a", days)
        deleted = atlas_store.prune(
            self.conn, {"readings": {"days": 30, "column": "at"}}, now=NOW)
        self.assertEqual(deleted, {"readings": 2})
        self.assertEqual(self.items(), [("a", ago(29)), ("a", ago(1))])

    def test_the_newest_row_of_each_key_stays_however_old(self):
        self.add("silent", 200)
        self.add("silent", 100)
        self.add("busy", 100)
        self.add("busy", 1)
        rule = {"days": 30, "column": "at", "keep_latest_per": "item"}
        deleted = atlas_store.prune(self.conn, {"readings": rule}, now=NOW)
        self.assertEqual(deleted, {"readings": 2})
        self.assertEqual(self.items(),
                         [("silent", ago(100)), ("busy", ago(1))])
        # A second pass has nothing left to do.
        self.assertEqual(atlas_store.prune(
            self.conn, {"readings": rule}, now=NOW), {"readings": 0})

    def test_only_tables_with_a_limit_in_days_are_touched(self):
        self.add(None, 400, table="kept")
        self.add("a", 400)
        deleted = atlas_store.prune(self.conn, {
            "kept": "forever", "readings": {"own_rule": "elsewhere"}},
            now=NOW)
        self.assertEqual(deleted, {})
        self.assertEqual(self.conn.execute(
            "SELECT count(*) FROM kept").fetchone()[0], 1)
        self.assertEqual(len(self.items()), 1)

    def test_one_call_deletes_at_most_one_batch(self):
        for _ in range(7):
            self.add("a", 50)
        rule = {"readings": {"days": 30, "column": "at"}}
        self.assertEqual(atlas_store.prune(self.conn, rule, now=NOW, batch=3),
                         {"readings": 3})
        self.assertEqual(atlas_store.prune(self.conn, rule, now=NOW, batch=3),
                         {"readings": 3})
        self.assertEqual(atlas_store.prune(self.conn, rule, now=NOW, batch=3),
                         {"readings": 1})

    def test_now_may_be_text_or_absent(self):
        self.add("a", 50)
        self.add("a", 0)
        rule = {"readings": {"days": 30, "column": "at"}}
        self.assertEqual(atlas_store.prune(
            self.conn, rule, now=NOW.isoformat()), {"readings": 1})
        self.assertEqual(atlas_store.prune(self.conn, rule), {"readings": 0})

    def test_a_table_the_store_does_not_have_is_skipped(self):
        self.assertEqual(atlas_store.prune(
            self.conn, {"later": {"days": 30, "column": "at"}}, now=NOW), {})

    def test_a_missing_column_is_an_error_and_nothing_is_deleted(self):
        self.add("a", 50)
        for rule in ({"days": 30, "column": "absent"},
                     {"days": 30, "column": "at", "keep_latest_per": "absent"}):
            with self.assertRaises(ValueError):
                atlas_store.prune(self.conn, {"readings": rule}, now=NOW)
        self.assertEqual(len(self.items()), 1)

    def test_the_deletion_is_committed(self):
        self.add("a", 50)
        atlas_store.prune(self.conn, {
            "readings": {"days": 30, "column": "at"}}, now=NOW)
        other = sqlite3.connect(os.path.join(self.tmp, "store.db"))
        self.addCleanup(other.close)
        self.assertEqual(other.execute(
            "SELECT count(*) FROM readings").fetchone()[0], 0)


class PolicyFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def load(self, tables):
        path = os.path.join(self.tmp, "retention.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"_comment": "x", "tables": tables}, handle)
        return atlas_store.load_retention(path)

    def test_every_rule_shape_loads(self):
        tables = {"a": "forever", "b": "state", "c": {"own_rule": "where"},
                  "d": {"days": 30, "column": "at"},
                  "e": {"days": 1, "column": "at", "keep_latest_per": "k"}}
        self.assertEqual(self.load(tables), tables)

    def test_a_wrong_rule_is_refused(self):
        for tables in (
                {}, {"a": "sometimes"}, {"a": 30}, {"a": {}},
                {"a": {"days": 30}}, {"a": {"column": "at"}},
                {"a": {"days": 0, "column": "at"}},
                {"a": {"days": -1, "column": "at"}},
                {"a": {"days": True, "column": "at"}},
                {"a": {"days": 1.5, "column": "at"}},
                {"a": {"days": "30", "column": "at"}},
                {"a": {"days": 30, "column": "at", "extra": 1}},
                {"a": {"own_rule": ""}},
                {"a": {"own_rule": "x", "days": 30, "column": "at"}},
                {"a": {"days": 30, "column": 'at"; DROP TABLE a; --'}},
                {"a": {"days": 30, "column": "at", "keep_latest_per": "k k"}},
                {'a"; DROP TABLE a; --': "forever"}):
            with self.assertRaises(ValueError, msg=tables):
                self.load(tables)

    def test_a_file_without_a_tables_object_is_refused(self):
        path = os.path.join(self.tmp, "retention.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"tables": ["a"]}, handle)
        with self.assertRaises(ValueError):
            atlas_store.load_retention(path)

    def test_prune_checks_a_policy_that_was_not_loaded_from_a_file(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        with self.assertRaises(ValueError):
            atlas_store.prune(connection, {
                "a": {"days": 30, "column": 'at" OR 1=1 --'}})


if __name__ == "__main__":
    unittest.main()
