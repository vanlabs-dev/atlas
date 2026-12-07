"""The shared plumbing (change: shared-plumbing; audit 2026-12-07, M2-1)."""

import contextlib
import datetime
import io
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = os.path.dirname(HERE)
sys.path.insert(0, COMMON)

import atlas_env  # noqa: E402
import atlas_fs  # noqa: E402
import atlas_secrets  # noqa: E402
import atlas_store  # noqa: E402
import atlas_time  # noqa: E402

SCHEMA = "CREATE TABLE IF NOT EXISTS t (id INTEGER PRIMARY KEY, a TEXT);"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.db = os.path.join(self.tmp, "deep", "store.db")

    def open(self, *args, **kwargs):
        connection = atlas_store.open_store(self.db, SCHEMA, *args, **kwargs)
        self.addCleanup(connection.close)
        return connection


class TimeTests(unittest.TestCase):
    def test_utc_now_is_iso_with_a_utc_offset(self):
        parsed = datetime.datetime.fromisoformat(atlas_time.utc_now())
        self.assertEqual(parsed.utcoffset(), datetime.timedelta(0))


class StoreTests(Base):
    def test_a_new_store_is_made_with_its_directory_in_wal_mode(self):
        connection = self.open()
        self.assertEqual(connection.execute(
            "PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(connection.execute(
            "PRAGMA busy_timeout").fetchone()[0], 10000)
        connection.execute("INSERT INTO t (a) VALUES ('x')")
        connection.commit()

    def test_an_old_rollback_store_is_switched_and_keeps_its_rows(self):
        os.makedirs(os.path.dirname(self.db))
        old = sqlite3.connect(self.db)
        old.executescript(SCHEMA)
        old.execute("INSERT INTO t (a) VALUES ('kept')")
        old.commit()
        self.assertEqual(old.execute(
            "PRAGMA journal_mode").fetchone()[0], "delete")
        old.close()
        connection = self.open()
        self.assertEqual(connection.execute(
            "PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(connection.execute(
            "SELECT a FROM t").fetchall(), [("kept",)])

    def test_a_reader_reads_while_a_writer_holds_a_transaction(self):
        writer = self.open()
        writer.execute("INSERT INTO t (a) VALUES ('first')")
        writer.commit()
        writer.execute("INSERT INTO t (a) VALUES ('uncommitted')")
        reader = atlas_store.open_readonly(self.db, timeout=0.2)
        self.addCleanup(reader.close)
        self.assertEqual(reader.execute(
            "SELECT a FROM t").fetchall(), [("first",)])
        writer.commit()
        self.assertEqual(reader.execute(
            "SELECT count(*) FROM t").fetchone()[0], 2)

    def test_readonly_refuses_a_write_and_a_missing_file(self):
        self.open().close()
        reader = atlas_store.open_readonly(self.db)
        self.addCleanup(reader.close)
        with self.assertRaises(sqlite3.OperationalError):
            reader.execute("INSERT INTO t (a) VALUES ('no')")
        with self.assertRaises(sqlite3.OperationalError):
            atlas_store.open_readonly(
                os.path.join(self.tmp, "absent.db")).execute("SELECT 1")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "absent.db")))

    def test_readonly_takes_a_path_with_url_characters(self):
        self.db = os.path.join(self.tmp, "odd #1?%20", "store.db")
        self.open().close()
        reader = atlas_store.open_readonly(self.db)
        self.addCleanup(reader.close)
        self.assertEqual(reader.execute(
            "SELECT count(*) FROM t").fetchone()[0], 0)

    def test_a_store_still_opens_when_the_mode_cannot_change(self):
        # Another connection in a read transaction blocks the switch.
        os.makedirs(os.path.dirname(self.db))
        other = sqlite3.connect(self.db)
        self.addCleanup(other.close)
        other.executescript(SCHEMA)
        other.execute("INSERT INTO t (a) VALUES ('x')")
        other.commit()
        other.execute("BEGIN")
        other.execute("SELECT * FROM t").fetchall()
        noise = io.StringIO()
        with contextlib.redirect_stderr(noise):
            connection = self.open(timeout=0.2)
        self.assertEqual(connection.execute(
            "PRAGMA journal_mode").fetchone()[0], "delete")
        self.assertIn("write-ahead logging not set", noise.getvalue())
        other.rollback()
        # The next open gets it.
        self.assertEqual(self.open().execute(
            "PRAGMA journal_mode").fetchone()[0], "wal")


class MigrationTests(Base):
    def test_each_migration_runs_once_in_order(self):
        ran = []

        def first(connection):
            ran.append(1)
            atlas_store.add_columns(connection, "t", [("b", "TEXT")])

        def second(connection):
            ran.append(2)
            connection.execute("UPDATE t SET b = 'set' WHERE b IS NULL")

        connection = self.open([first])
        connection.execute("INSERT INTO t (a) VALUES ('row')")
        connection.commit()
        self.assertEqual(connection.execute(
            "PRAGMA user_version").fetchone()[0], 1)
        connection = self.open([first, second])
        self.assertEqual(ran, [1, 2])
        self.assertEqual(connection.execute(
            "SELECT b FROM t").fetchall(), [("set",)])
        self.open([first, second])
        self.assertEqual(ran, [1, 2])
        self.assertEqual(connection.execute(
            "PRAGMA user_version").fetchone()[0], 2)

    def test_a_store_from_before_versions_gets_the_guarded_migration(self):
        # The column exists already, and the store counts no migration.
        os.makedirs(os.path.dirname(self.db))
        old = sqlite3.connect(self.db)
        old.executescript(SCHEMA + "ALTER TABLE t ADD COLUMN b TEXT;")
        old.close()
        connection = self.open(
            [lambda c: atlas_store.add_columns(c, "t", [("b", "TEXT")])])
        self.assertEqual([row[1] for row in connection.execute(
            "PRAGMA table_info(t)")], ["id", "a", "b"])
        self.assertEqual(connection.execute(
            "PRAGMA user_version").fetchone()[0], 1)

    def test_a_failed_migration_leaves_the_store_as_it_was(self):
        def breaks(connection):
            connection.execute("ALTER TABLE t ADD COLUMN c TEXT")
            raise RuntimeError("stop")

        self.open().close()
        with self.assertRaises(RuntimeError):
            atlas_store.open_store(self.db, SCHEMA, [breaks])
        connection = self.open()
        self.assertEqual([row[1] for row in connection.execute(
            "PRAGMA table_info(t)")], ["id", "a"])
        self.assertEqual(connection.execute(
            "PRAGMA user_version").fetchone()[0], 0)

    def test_two_processes_that_open_at_once_migrate_once(self):
        self.open().close()
        script = (
            "import sys, time; sys.path.insert(0, %r)\n"
            "import atlas_store\n"
            "def step(c):\n"
            "    time.sleep(0.4)\n"
            "    c.execute('ALTER TABLE t ADD COLUMN b TEXT')\n"
            "    c.execute(\"INSERT INTO t (a) VALUES ('migrated')\")\n"
            "atlas_store.open_store(%r, %r, [step]).close()\n"
            % (COMMON, self.db, SCHEMA))
        results = []

        def run():
            results.append(subprocess.run(
                [sys.executable, "-c", script], capture_output=True,
                text=True, timeout=60))

        threads = [threading.Thread(target=run) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([r.returncode for r in results], [0, 0, 0],
                         [r.stderr for r in results])
        connection = self.open()
        self.assertEqual(connection.execute(
            "SELECT count(*) FROM t WHERE a = 'migrated'").fetchone()[0], 1)


class EnvTests(Base):
    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_the_file_format(self):
        path = self.write("a.env", (
            "# comment\n\nPLAIN=one\n  SPACED = two  \n"
            "export EXPORTED=three\nDOUBLE=\"four four\"\nSINGLE='five'\n"
            "EMPTY=\nQUOTE_INSIDE=six\"\nEQUALS=a=b\nnot a pair\n"))
        self.assertEqual(atlas_env.read_env_file(path), {
            "PLAIN": "one", "SPACED": "two", "EXPORTED": "three",
            "DOUBLE": "four four", "SINGLE": "five",
            "QUOTE_INSIDE": 'six"', "EQUALS": "a=b"})

    def test_only_a_regular_file_is_read(self):
        self.assertEqual(atlas_env.read_env_file(
            os.path.join(self.tmp, "absent")), {})
        self.assertEqual(atlas_env.read_env_file(os.devnull), {})
        self.assertEqual(atlas_env.read_env_file(self.tmp), {})

    @unittest.skipIf(os.geteuid() == 0, "root reads any file")
    def test_an_unreadable_file_is_an_error_not_an_empty_one(self):
        path = self.write("locked.env", "KEY=value\n")
        os.chmod(path, 0)
        with self.assertRaises(PermissionError):
            atlas_env.read_env_file(path)

    def test_the_first_file_wins_and_the_environment_is_last(self):
        first = self.write("first.env", "BOTH=from-first\nONLY_FIRST=1\n")
        second = self.write("second.env", "BOTH=from-second\nONLY_SECOND=2\n")
        environ = {"BOTH": "from-environ", "ONLY_ENV": "3", "ONLY_SECOND": "x"}
        files = [first, second]
        self.assertEqual(atlas_env.lookup("BOTH", files, environ), "from-first")
        self.assertEqual(atlas_env.lookup("ONLY_SECOND", files, environ), "2")
        self.assertEqual(atlas_env.lookup("ONLY_ENV", files, environ), "3")
        self.assertEqual(atlas_env.lookup("ABSENT", files, environ), "")
        self.assertEqual(atlas_env.merged(files, environ), {
            "BOTH": "from-first", "ONLY_FIRST": "1", "ONLY_SECOND": "2",
            "ONLY_ENV": "3"})

    def test_lookup_strips_the_environment_value(self):
        self.assertEqual(atlas_env.lookup("K", [], {"K": "  v \n"}), "v")


class SecretTests(unittest.TestCase):
    def setUp(self):
        saved = list(atlas_secrets.REGISTERED)
        self.addCleanup(lambda: atlas_secrets.REGISTERED.__setitem__(
            slice(None), saved))

    def test_a_registered_value_leaves_the_one_marker(self):
        atlas_secrets.register("fixture-value-0001")
        atlas_secrets.register("fixture-value-0001")
        self.assertEqual(atlas_secrets.REGISTERED.count("fixture-value-0001"), 1)
        self.assertEqual(
            atlas_secrets.redact("a fixture-value-0001 b fixture-value-0001"),
            "a [REDACTED] b [REDACTED]")
        self.assertEqual(atlas_secrets.MARKER, "[REDACTED]")

    def test_a_caught_error_is_described_in_one_redacted_line(self):
        atlas_secrets.register("fixture-value-0002")
        error = ValueError("bad reply\nfor   fixture-value-0002")
        self.assertEqual(atlas_secrets.describe(error),
                         "ValueError: bad reply for [REDACTED]")
        self.assertEqual(atlas_secrets.describe(KeyError()), "KeyError")
        self.assertEqual(len(atlas_secrets.describe(OSError("x" * 900))), 300)

    def test_a_short_or_empty_value_is_not_registered(self):
        before = list(atlas_secrets.REGISTERED)
        for value in ("", None, "short"):
            atlas_secrets.register(value)
        self.assertEqual(atlas_secrets.REGISTERED, before)

    def test_secret_shapes_are_stripped_without_registration(self):
        made_up = "ghp_" + "aB3dE5fG7hJ9kL1mN3pQ" + "5rS7tU9vW1xY3z"
        out = atlas_secrets.redact("push failed for %s here" % made_up)
        self.assertNotIn(made_up, out)
        self.assertIn("[REDACTED]", out)
        self.assertEqual(atlas_secrets.redact_values("x %s" % made_up),
                         "x %s" % made_up)

    def test_a_tree_is_redacted_inside_its_strings(self):
        atlas_secrets.register("fixture-value-0002")
        tree = {"a": ["fixture-value-0002", 3], "b": {"c": "ok"}, "d": None}
        self.assertEqual(atlas_secrets.redact_tree(tree), {
            "a": ["[REDACTED]", 3], "b": {"c": "ok"}, "d": None})


class FileTests(Base):
    def test_the_file_is_replaced_whole_and_the_directory_is_made(self):
        path = os.path.join(self.tmp, "new", "state.json")
        atlas_fs.atomic_write(path, "one")
        atlas_fs.atomic_write(path, "two\n")
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "two\n")
        self.assertEqual(os.listdir(os.path.dirname(path)), ["state.json"])

    def test_a_private_file_is_readable_by_its_owner_only(self):
        path = os.path.join(self.tmp, "state.json")
        atlas_fs.atomic_write(path, "{}", private=True)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_newline_is_kept_as_asked(self):
        path = os.path.join(self.tmp, "page.html")
        atlas_fs.atomic_write(path, "a\nb\n", newline="\n")
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), b"a\nb\n")


if __name__ == "__main__":
    unittest.main()
