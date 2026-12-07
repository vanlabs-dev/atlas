"""One way to open an Atlas SQLite store.

Every component keeps its own store and its own schema. What they share is
how the file is opened: write-ahead logging, a busy timeout, and schema
changes that run once and are counted in `PRAGMA user_version`.

Write-ahead logging lets the read-only consumers (the MCP servers, the
alert scan, the site publisher) read while a pass writes. The mode is a
property of the file, so one open by any writer switches the store for
every later connection.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import urllib.request
from typing import Callable, Sequence

Migration = Callable[[sqlite3.Connection], None]

DEFAULT_TIMEOUT = 10.0


def _use_wal(connection: sqlite3.Connection, db_path: str) -> None:
    """Switch the file to write-ahead logging. The switch needs a moment
    with no other connection in a transaction; when it does not get one
    within the busy timeout, or the filesystem has no shared memory, the
    store keeps its mode, still works, and the next open tries again."""
    try:
        mode = connection.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    except sqlite3.OperationalError as exc:
        print("store %s: write-ahead logging not set: %s" % (db_path, exc),
              file=sys.stderr)
        return
    if str(mode).lower() != "wal":
        print("store %s: journal mode stays %s" % (db_path, mode),
              file=sys.stderr)


def _migrate(connection: sqlite3.Connection,
             migrations: Sequence[Migration]) -> None:
    """Run each migration the store has not had, in order, and count it.
    One writer at a time: a second process that opens the store during a
    migration waits, then sees the new count and runs nothing."""
    if connection.execute("PRAGMA user_version").fetchone()[0] >= len(migrations):
        return
    connection.execute("BEGIN IMMEDIATE")
    try:
        done = connection.execute("PRAGMA user_version").fetchone()[0]
        for number, step in enumerate(migrations, start=1):
            if number > done:
                step(connection)
                connection.execute("PRAGMA user_version=%d" % number)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def open_store(db_path: str, schema_sql: str,
               migrations: Sequence[Migration] = (),
               timeout: float = DEFAULT_TIMEOUT) -> sqlite3.Connection:
    """Open a store for writing, creating the file and its directory.

    `schema_sql` holds `CREATE ... IF NOT EXISTS` statements and runs on
    every open. `migrations` change a store that already exists; each runs
    once, inside one transaction, and must not commit or run a script.
    Never reorder or remove a migration: its position is its number."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=timeout)
    connection.execute("PRAGMA busy_timeout=%d" % int(timeout * 1000))
    _use_wal(connection, db_path)
    connection.executescript(schema_sql)
    _migrate(connection, migrations)
    connection.commit()
    return connection


def open_readonly(db_path: str,
                  timeout: float = DEFAULT_TIMEOUT) -> sqlite3.Connection:
    """Open a store that must not be written. Raises
    `sqlite3.OperationalError` when the file does not exist."""
    uri = "file:%s?mode=ro" % urllib.request.pathname2url(
        os.path.abspath(db_path))
    return sqlite3.connect(uri, uri=True, timeout=timeout)


def add_columns(connection: sqlite3.Connection, table: str,
                columns: Sequence[Sequence[str]]) -> None:
    """Add each (name, declaration) column the table does not have yet.
    For migrations: a store made by the current schema already has them."""
    have = {row[1] for row in connection.execute(
        'PRAGMA table_info("%s")' % table)}
    for name, declaration in columns:
        if name not in have:
            connection.execute('ALTER TABLE "%s" ADD COLUMN %s %s'
                               % (table, name, declaration))
