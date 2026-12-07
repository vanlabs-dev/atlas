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

import datetime
import json
import os
import re
import sqlite3
import sys
import urllib.request
from typing import Any, Callable, Dict, Optional, Sequence, Union

Migration = Callable[[sqlite3.Connection], None]

DEFAULT_TIMEOUT = 10.0

# Retention policy words (see `load_retention`).
FOREVER = "forever"
STATE = "state"
# Rows one `prune` call may delete from one table. The first pass after a
# new limit has a backlog; this spreads it over a few passes so that no
# single transaction holds the write lock for long.
PRUNE_BATCH = 20000

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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


def _check_rule(table: str, rule: Any) -> None:
    if not isinstance(table, str) or not _NAME.match(table):
        raise ValueError("retention: bad table name %r" % (table,))
    if rule in (FOREVER, STATE):
        return
    if not isinstance(rule, dict):
        raise ValueError("retention: %s needs %r, %r or an object"
                         % (table, FOREVER, STATE))
    if set(rule) == {"own_rule"}:
        if not isinstance(rule["own_rule"], str) or not rule["own_rule"]:
            raise ValueError("retention: %s own_rule needs a text" % table)
        return
    if not set(rule) <= {"days", "column", "keep_latest_per"} \
            or not {"days", "column"} <= set(rule):
        raise ValueError("retention: %s needs days and column" % table)
    days = rule["days"]
    if isinstance(days, bool) or not isinstance(days, int) or days <= 0:
        raise ValueError("retention: %s days must be a whole number above 0"
                         % table)
    for key in ("column", "keep_latest_per"):
        if key in rule and (not isinstance(rule[key], str)
                            or not _NAME.match(rule[key])):
            raise ValueError("retention: %s has a bad %s" % (table, key))


def load_retention(path: str) -> Dict[str, Any]:
    """The retention policy of one store: `{table: rule}` from the
    `tables` object of a tracked `retention.json`. A rule is one of:

    - `"forever"`: history that is kept on purpose;
    - `"state"`: current state, rewritten in place, so it does not grow
      with time;
    - `{"own_rule": "..."}`: the component bounds the table itself, and
      the text says where;
    - `{"days": N, "column": "...", "keep_latest_per": "..."}`: `prune`
      deletes rows whose `column` is older than N days. With
      `keep_latest_per`, the newest row of each value of that column
      stays, however old it is.

    Raises `ValueError` for any other shape. Names never come from
    input: the file is tracked, and every name is checked here."""
    with open(path, "r", encoding="utf-8") as handle:
        tables = json.load(handle).get("tables")
    if not isinstance(tables, dict) or not tables:
        raise ValueError("retention: %s has no tables object" % path)
    for table, rule in tables.items():
        _check_rule(table, rule)
    return tables


def prune(connection: sqlite3.Connection, policy: Dict[str, Any],
          now: Union[None, str, datetime.datetime] = None,
          batch: int = PRUNE_BATCH) -> Dict[str, int]:
    """Delete the rows that are past their limit and commit. Returns
    `{table: rows deleted}` for every table that has a limit in days.

    The time column must hold ISO 8601 UTC text as `atlas_time.utc_now`
    writes it. A table the store does not have yet is skipped; a column
    the table does not have is an error."""
    if now is None:
        moment = datetime.datetime.now(tz=datetime.timezone.utc)
    elif isinstance(now, str):
        moment = datetime.datetime.fromisoformat(now)
    else:
        moment = now
    deleted: Dict[str, int] = {}
    for table, rule in policy.items():
        _check_rule(table, rule)
        if not isinstance(rule, dict) or "days" not in rule:
            continue
        have = {row[1] for row in connection.execute(
            'PRAGMA table_info("%s")' % table)}
        if not have:
            continue
        column: str = rule["column"]
        latest: Optional[str] = rule.get("keep_latest_per")
        for name in (column, latest):
            if name is not None and name not in have:
                raise ValueError("retention: %s has no column %s"
                                 % (table, name))
        cutoff = (moment - datetime.timedelta(days=rule["days"])).isoformat()
        newer = ""
        if latest is not None:
            newer = (' AND EXISTS (SELECT 1 FROM "%(t)s" AS newer WHERE '
                     'newer."%(k)s" = old."%(k)s" AND '
                     'newer."%(c)s" > old."%(c)s")'
                     % {"t": table, "k": latest, "c": column})
        cursor = connection.execute(
            'DELETE FROM "%(t)s" WHERE rowid IN (SELECT old.rowid FROM '
            '"%(t)s" AS old WHERE old."%(c)s" < ?%(newer)s LIMIT ?)'
            % {"t": table, "c": column, "newer": newer},
            (cutoff, int(batch)))
        deleted[table] = cursor.rowcount or 0
    connection.commit()
    return deleted
