#!/usr/bin/env python3
"""Atlas Phase 4 live data — shared plumbing (store, quota, HTTP, secrets).

This module carries the fail-closed machinery every live-data component
uses (ATLAS-API-006/007/008, ATLAS-LIVE-006/007/008/009, Q29):

- `.env` loader + secret redaction (key never appears in any output);
- SQLite store: call ledger (quota windows), audit records (the
  Q29/LIVE-009 field set), integration_health events, size-capped
  labelled last-response cache;
- QuotaLedger: persisted per-minute sliding window + day/month window
  with interactive reserve; the TaoStats self-cap sits BELOW the
  provider limit by design (operator refinement 2026-07-12 — never
  fill 5/min);
- http_get: fixed-URL GETs with bounded, endpoint-specific, observable
  retries (never on 429), redacted errors, timing capture.

Adapters/validators (tasks 3.x/4.4) and the MCP server (task 5.4) build
on this after the discovery-report operator gates; nothing here invents
freshness thresholds or endpoint contracts (ATLAS-LIVE-002).

Envelope: unprivileged; writes only `var/livedata/` (gitignored, 0600).
"""

from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import secrets as secretsmod
from typing import Any, Callable, Dict, List, Optional, Tuple

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_MODULE_DIR)
sys.path.insert(0, os.path.join(_REPO_ROOT, "common"))

import atlas_bounds  # noqa: E402  (shared plumbing: standard library only)
import atlas_env  # noqa: E402
import atlas_secrets  # noqa: E402
import atlas_store  # noqa: E402
from atlas_time import utc_now as _utc_now  # noqa: E402

LIVEDATA_VERSION = "0.1.0"
CONFIG_FILE = os.path.join(_MODULE_DIR, "config.json")
ENV_FILE = os.path.join(_REPO_ROOT, ".env")
RETENTION_FILE = os.path.join(_MODULE_DIR, "retention.json")
USER_AGENT = "atlas-livedata/" + LIVEDATA_VERSION
# The most one provider or RPC reply may hold. A larger reply fails the
# read; it is never parsed in part.
MAX_BODY_BYTES = 32 * 1024 * 1024
# An error reply is kept for diagnosis only, so it may be cut.
MAX_ERROR_BODY_BYTES = 64 * 1024

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS calls_provider_ts ON calls (provider, ts);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    provider TEXT NOT NULL,
    operation TEXT NOT NULL,
    params TEXT NOT NULL,
    request_started TEXT NOT NULL,
    request_finished TEXT NOT NULL,
    status_code INTEGER,
    schema_version TEXT,
    validation_result TEXT NOT NULL,
    response_sha256 TEXT,
    error_category TEXT
);
CREATE TABLE IF NOT EXISTS integration_health (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    provider TEXT NOT NULL,
    operation TEXT NOT NULL,
    category TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS response_cache (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    operation TEXT NOT NULL,
    params_key TEXT NOT NULL,
    stored_at TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT 'historical-snapshot',
    payload TEXT NOT NULL,
    UNIQUE (provider, operation, params_key)
);
CREATE TABLE IF NOT EXISTS provider_limits (
    provider TEXT PRIMARY KEY,
    reported_at TEXT NOT NULL,
    headers_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS spec_upgrades (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL,
    prev_spec INTEGER NOT NULL,
    new_spec INTEGER NOT NULL,
    block_reference INTEGER
);
CREATE TABLE IF NOT EXISTS gate_state (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL,
    block_hash TEXT,
    block_number INTEGER,
    gate_active INTEGER NOT NULL,
    theta REAL,
    q REAL NOT NULL,
    q_provenance TEXT NOT NULL,
    h REAL NOT NULL,
    h_provenance TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    rank INTEGER,
    rank_provenance TEXT,
    bar_mode TEXT,
    above_count INTEGER
);
CREATE TABLE IF NOT EXISTS gate_sides (
    netuid INTEGER PRIMARY KEY,
    side TEXT NOT NULL,
    pending_side TEXT,
    pending_count INTEGER NOT NULL DEFAULT 0,
    miss_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS gate_events (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL,
    netuid INTEGER NOT NULL,
    direction TEXT NOT NULL,
    share REAL NOT NULL,
    theta REAL NOT NULL,
    prev_side TEXT NOT NULL,
    emission_enabled INTEGER,
    block_number INTEGER,
    prev_theta REAL
);
CREATE INDEX IF NOT EXISTS gate_events_netuid_observed
    ON gate_events (netuid, observed_at);
CREATE TABLE IF NOT EXISTS chain_params (
    id INTEGER PRIMARY KEY,
    item TEXT NOT NULL,
    value TEXT NOT NULL,
    provenance TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    block_number INTEGER,
    block_hash TEXT
);
CREATE INDEX IF NOT EXISTS chain_params_item_id
    ON chain_params (item, id DESC);
CREATE INDEX IF NOT EXISTS chain_params_item_observed
    ON chain_params (item, observed_at);
CREATE TABLE IF NOT EXISTS chain_param_events (
    id INTEGER PRIMARY KEY,
    item TEXT NOT NULL,
    prev_value TEXT NOT NULL,
    new_value TEXT NOT NULL,
    prev_provenance TEXT NOT NULL,
    new_provenance TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    block_number INTEGER
);
CREATE TABLE IF NOT EXISTS panel_snapshot (
    id INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL,
    block_number INTEGER,
    netuid INTEGER NOT NULL,
    share REAL,
    moving_price_tao REAL,
    alpha_price_tao REAL,
    emission_percent REAL,
    emission_evolution_d_1 REAL,
    emission_evolution_d_30 REAL,
    inflow REAL,
    outflow REAL,
    volume_24h REAL,
    holders_count INTEGER,
    market_cap REAL,
    active_miners INTEGER,
    emission_miner_burn REAL,
    emission_is_enabled INTEGER,
    dereg_risk_level TEXT,
    dereg_prune_rank INTEGER,
    dereg_is_immune INTEGER,
    conviction_is_contested INTEGER,
    takeover_eligible INTEGER,
    king_is_owner INTEGER,
    name TEXT
);
CREATE INDEX IF NOT EXISTS panel_snapshot_netuid
    ON panel_snapshot (netuid, id DESC);
CREATE INDEX IF NOT EXISTS panel_snapshot_observed
    ON panel_snapshot (observed_at);
CREATE TABLE IF NOT EXISTS network_vitals (
    date TEXT PRIMARY KEY,
    observed_at TEXT NOT NULL,
    total_staked_tao REAL,
    available_tao REAL,
    root_stake_tao REAL,
    subnets_stake_tao REAL,
    subnets_share_pct REAL,
    subnet_reg_cost_tao REAL,
    total_accounts INTEGER,
    new_accounts_today INTEGER,
    tao_usd REAL,
    tao_usd_close_date TEXT
);
"""

META_LAST_LIVE_SPEC = "last_live_spec"
META_LAST_LIVE_SPEC_BLOCK = "last_live_spec_block"
META_LAST_LIVE_SPEC_OBSERVED = "last_live_spec_observed_at"
META_GATE_ACTIVE = "gate_active"
META_VITALS_DATE = "network_vitals_date"  # no longer read (2026-11)
# The expected vitals date a `vitals-aged` health event was last recorded
# for, so a lagging provider gives one event per date, not one per pass.
META_VITALS_AGED_FOR = "network_vitals_aged_for"


class FatalLiveError(Exception):
    """Input-contract failure; the operation aborts fail-closed."""


# ---------------------------------------------------------------------------
# Shared-helper access (lazy, same pattern as repotrack)
# ---------------------------------------------------------------------------

_AHV: Any = None


def _ahv() -> Any:
    global _AHV
    if _AHV is None:
        sys.path.insert(0, os.path.join(_REPO_ROOT, "hermes"))
        import atlas_hermes_verify  # noqa: E402
        _AHV = atlas_hermes_verify
    return _AHV


def write_private(path: str, content: str) -> None:
    _ahv()._write_private(path, content)


def _parse_iso(value: str) -> datetime.datetime:
    """Parse a stored ISO timestamp, assuming UTC when it carries no offset
    (older rows predate the tz-aware writer)."""
    parsed = datetime.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed


def run_id() -> str:
    return (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            + "-" + secretsmod.token_hex(4))


# ---------------------------------------------------------------------------
# Secrets (ATLAS-API-008): .env loader + redaction
# ---------------------------------------------------------------------------

# The process-wide list and rules in common/atlas_secrets.py. Every
# error, report and audit path goes through `redact`.
_SECRET_VALUES = atlas_secrets.REGISTERED
register_secret = atlas_secrets.register
redact = atlas_secrets.redact
redact_tree = atlas_secrets.redact_tree


def load_env(path: str = ENV_FILE) -> Dict[str, str]:
    """The names and values of the repository's `.env`. The file holds
    credentials only, so every value is registered for redaction."""
    values = atlas_env.read_env_file(path)
    for value in values.values():
        register_secret(value)
    return values


def provider_key(config: Dict[str, Any], provider: str,
                 env: Optional[Dict[str, str]] = None) -> Optional[str]:
    spec = config["providers"][provider]
    if spec.get("auth") != "header":
        return None
    env = env if env is not None else load_env()
    key = (env.get(spec["key_env"])
           or os.environ.get(spec["key_env"], "")).strip()
    if not key:
        raise FatalLiveError(
            "provider %s needs %s in %s (0600) — see env.example"
            % (provider, spec["key_env"], ENV_FILE))
    register_secret(key)
    return key


# ---------------------------------------------------------------------------
# Config / store
# ---------------------------------------------------------------------------


def load_config(path: str = CONFIG_FILE) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError) as exc:
        raise FatalLiveError("cannot load config %s: %s" % (path, exc))
    for key in ("providers", "db", "output_dir", "retry",
                "request_timeout_seconds"):
        if key not in config:
            raise FatalLiveError("config missing %r" % key)
    return config


def resolve(path: str, repo_root: str = _REPO_ROOT) -> str:
    return path if os.path.isabs(path) else os.path.join(repo_root, path)


def _add_gate_columns(connection: sqlite3.Connection) -> None:
    # Change network-drift-443. Stores written before rank-pinned bar
    # selection lack these columns; existing rows stay NULL, which readers
    # MUST treat as "unrecorded" and never back-fill: theta really was
    # q-mass-derived until the spec-441 bar reset.
    for table, additions in (
            ("gate_state", (("rank", "INTEGER"),
                            ("rank_provenance", "TEXT"),
                            ("bar_mode", "TEXT"),
                            ("above_count", "INTEGER"),
                            ("pin_block", "INTEGER"),
                            ("pin_above_count", "INTEGER"),
                            ("pin_status", "TEXT"))),
            ("gate_events", (("prev_theta", "REAL"),
                             ("hovering", "INTEGER"),
                             ("eligibility", "TEXT"),
                             ("eligibility_at", "TEXT"))),
            ("gate_sides", (("hovering", "INTEGER"),)),
            ("panel_snapshot", (("panel_block", "INTEGER"),)),
            ("spec_upgrades", (("source", "TEXT"),))):
        atlas_store.add_columns(connection, table, additions)
    # Crossings recorded before the durability guard (change:
    # rotation-signal-gate) are treated as eligible. Backfilling them as
    # pending would make the deploy swallow a backlog the notifier has
    # already reasoned about; backfilling as reversed would lose them.
    # Every crossing written since carries its own eligibility.
    connection.execute(
        "UPDATE gate_events SET eligibility = 'eligible' "
        "WHERE eligibility IS NULL")


# Run once each, in this order (common/atlas_store.py). Append only.
MIGRATIONS = (_add_gate_columns,)


def open_store(db_path: str) -> sqlite3.Connection:
    return atlas_store.open_store(db_path, SCHEMA_SQL, MIGRATIONS)


def health_event(connection: sqlite3.Connection, provider: str,
                 operation: str, category: str, detail: str) -> None:
    connection.execute(
        "INSERT INTO integration_health (timestamp, provider, operation, "
        "category, detail) VALUES (?, ?, ?, ?, ?)",
        (_utc_now(), provider, operation, category, redact(detail)[:500]))
    connection.commit()


def audit_call(connection: sqlite3.Connection, provider: str,
               operation: str, params: Dict[str, Any], started: str,
               finished: str, status_code: Optional[int],
               schema_version: Optional[str], validation_result: str,
               response_sha256: Optional[str],
               error_category: Optional[str],
               params_cap: int = 400) -> None:
    """One Q29/ATLAS-LIVE-009 audit record per provider call."""
    connection.execute(
        "INSERT INTO audit (timestamp, provider, operation, params, "
        "request_started, request_finished, status_code, schema_version, "
        "validation_result, response_sha256, error_category) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (_utc_now(), provider, operation,
         redact(json.dumps(params, sort_keys=True))[:params_cap],
         started, finished, status_code, schema_version,
         validation_result, response_sha256, error_category))
    connection.commit()


def cache_put(connection: sqlite3.Connection, config: Dict[str, Any],
              provider: str, operation: str, params_key: str,
              payload: Dict[str, Any]) -> None:
    """Size-capped labelled last-response cache (Q29): newest per
    (provider, operation, params); oldest rows pruned beyond the cap."""
    connection.execute(
        "INSERT INTO response_cache (provider, operation, params_key, "
        "stored_at, payload) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(provider, operation, params_key) DO UPDATE SET "
        "stored_at = excluded.stored_at, payload = excluded.payload",
        (provider, operation, params_key, _utc_now(),
         redact(json.dumps(payload))))
    connection.execute(
        "DELETE FROM response_cache WHERE id NOT IN (SELECT id FROM "
        "response_cache ORDER BY stored_at DESC LIMIT ?)",
        (int(config.get("cache_max_rows", 200)),))
    connection.commit()


def meta_get(connection: sqlite3.Connection, key: str) -> Optional[str]:
    row = connection.execute("SELECT value FROM meta WHERE key = ?",
                             (key,)).fetchone()
    return row[0] if row else None


def meta_set(connection: sqlite3.Connection, key: str, value: str) -> None:
    connection.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value))


def record_spec_observation(connection: sqlite3.Connection,
                            values: Dict[str, Any]) -> Optional[int]:
    """Persist the last-seen live runtime `spec_version` and write one
    durable upgrade event when a *validated* chain-head response reports a
    changed value. Called only from the validated-response path — never
    from stale, cached, or failed data. Idempotent across restarts: the
    last-seen value lives in `meta`, so an already-recorded spec_version
    never re-emits. Returns the new spec_upgrades row id, or None."""
    new_spec = values.get("spec_version")
    if not isinstance(new_spec, int):
        return None
    block = values.get("block_number")
    source = values.get("source", "taostats")
    prev_raw = meta_get(connection, META_LAST_LIVE_SPEC)
    # A runtime rollback is real, but only RPC at a finalized block may say
    # so (change: live-data-correctness, audit A16): a lagging provider head
    # would otherwise record a fake downgrade and then a fake upgrade.
    if (prev_raw is not None and new_spec < int(prev_raw)
            and source != "rpc"):
        health_event(connection, source, "spec_observation",
                     "spec-regression-unconfirmed",
                     "%s reported spec %d below the recorded %s; not "
                     "recorded without RPC confirmation"
                     % (source, new_spec, prev_raw))
        return None
    upgrade_id: Optional[int] = None
    if prev_raw is not None and int(prev_raw) != new_spec:
        cursor = connection.execute(
            "INSERT INTO spec_upgrades (observed_at, prev_spec, new_spec, "
            "block_reference, source) VALUES (?, ?, ?, ?, ?)",
            (_utc_now(), int(prev_raw), new_spec, block,
             source))
        upgrade_id = cursor.lastrowid
    meta_set(connection, META_LAST_LIVE_SPEC, str(new_spec))
    if block is not None:
        meta_set(connection, META_LAST_LIVE_SPEC_BLOCK, str(block))
    meta_set(connection, META_LAST_LIVE_SPEC_OBSERVED, _utc_now())
    connection.commit()
    return upgrade_id


def cache_get(connection: sqlite3.Connection, provider: str,
              operation: str, params_key: str
              ) -> Optional[Dict[str, Any]]:
    row = connection.execute(
        "SELECT stored_at, label, payload FROM response_cache WHERE "
        "provider = ? AND operation = ? AND params_key = ?",
        (provider, operation, params_key)).fetchone()
    if row is None:
        return None
    return {"stored_at": row[0], "label": row[1],
            "payload": json.loads(row[2])}


# ---------------------------------------------------------------------------
# Quota ledger (ATLAS-LIVE-006/007) — persisted, headroom by design
# ---------------------------------------------------------------------------


def _window_start(kind: str,
                  now: datetime.datetime) -> datetime.datetime:
    if kind == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    if kind == "month":
        return now.replace(day=1, hour=0, minute=0, second=0,
                           microsecond=0)
    raise FatalLiveError("unknown quota window kind %r" % kind)


class QuotaLedger:
    """Persisted call ledger. `acquire` must succeed before any provider
    request; every acquisition is recorded whether or not the HTTP call
    later succeeds (a call is a call)."""

    def __init__(self, connection: sqlite3.Connection,
                 config: Dict[str, Any],
                 sleep: Callable[[float], None] = time.sleep):
        self.connection = connection
        self.config = config
        self.sleep = sleep

    def _quota(self, provider: str) -> Dict[str, Any]:
        return self.config["providers"][provider].get("quota", {})

    def usage(self, provider: str,
              now: Optional[float] = None) -> Dict[str, Any]:
        now = now if now is not None else time.time()
        quota = self._quota(provider)
        minute_count = self.connection.execute(
            "SELECT count(*) FROM calls WHERE provider = ? AND ts > ?",
            (provider, now - 60)).fetchone()[0]
        last_ts = self.connection.execute(
            "SELECT max(ts) FROM calls WHERE provider = ?",
            (provider,)).fetchone()[0]
        usage: Dict[str, Any] = {
            "provider": provider,
            "minute_count": minute_count,
            "per_minute_cap": quota.get("per_minute_cap"),
            "last_call_ts": last_ts,
            "estimate_source": "local-ledger",
        }
        if quota.get("window_limit"):
            now_dt = datetime.datetime.fromtimestamp(
                now, tz=datetime.timezone.utc)
            start = _window_start(quota["window_kind"], now_dt).timestamp()
            window_count = self.connection.execute(
                "SELECT count(*) FROM calls WHERE provider = ? AND ts >= ?",
                (provider, start)).fetchone()[0]
            usage.update({
                "window_kind": quota["window_kind"],
                "window_limit": quota["window_limit"],
                "window_count": window_count,
                "window_remaining": quota["window_limit"] - window_count,
                "interactive_reserve_fraction":
                    quota.get("interactive_reserve_fraction"),
            })
        reported = self.connection.execute(
            "SELECT reported_at, headers_json FROM provider_limits WHERE "
            "provider = ?", (provider,)).fetchone()
        if reported:
            usage["provider_reported"] = {
                "reported_at": reported[0],
                "headers": json.loads(reported[1]),
            }
        return usage

    def acquire(self, provider: str, interactive: bool = True,
                now: Optional[float] = None,
                wait_spacing: bool = False) -> Optional[Dict[str, Any]]:
        """Return None when the call may proceed (and record it), or a
        structured refusal dict. The per-minute self-cap is strictly
        below any provider limit — headroom by design.

        With `wait_spacing`, a call inside `min_spacing_seconds` of the last
        one sleeps out the remainder instead of being refused. Scheduled
        passes make back-to-back calls, and a refusal there drops the data
        for the whole pass whenever the first call returns quickly."""
        fixed_now = now is not None
        now = now if fixed_now else time.time()
        quota = self._quota(provider)
        usage = self.usage(provider, now)
        spacing = quota.get("min_spacing_seconds")
        if (wait_spacing and spacing and usage["last_call_ts"] is not None
                and now - usage["last_call_ts"] < spacing):
            remaining = spacing - (now - usage["last_call_ts"])
            self.sleep(remaining)
            now = now + remaining if fixed_now else time.time()
            usage = self.usage(provider, now)
        if (spacing and usage["last_call_ts"] is not None
                and now - usage["last_call_ts"] < spacing):
            return {"category": "paced",
                    "message": "provider %s pacing: %.1fs between calls"
                               % (provider, spacing),
                    "retry_safe": True}
        cap = quota.get("per_minute_cap")
        if cap and usage["minute_count"] >= cap:
            return {"category": "paced",
                    "message": "provider %s self-cap reached (%d/min, "
                               "below the provider limit by design)"
                               % (provider, cap),
                    "retry_safe": True}
        if quota.get("window_limit"):
            limit = usage["window_limit"]
            if not interactive:
                fraction = quota.get("interactive_reserve_fraction")
                if fraction:
                    limit = int(limit * fraction)
            if usage["window_count"] >= limit:
                return {"category": "quota-exhausted",
                        "message": "provider %s %s budget spent "
                                   "(%d/%d used%s)"
                                   % (provider, usage["window_kind"],
                                      usage["window_count"],
                                      usage["window_limit"],
                                      "" if interactive else
                                      "; interactive reserve active"),
                        "retry_safe": False}
        self.connection.execute(
            "INSERT INTO calls (provider, ts) VALUES (?, ?)",
            (provider, now))
        # prune entries older than any window we still need
        self.connection.execute(
            "DELETE FROM calls WHERE provider = ? AND ts < ?",
            (provider, now - 40 * 24 * 3600))
        self.connection.commit()
        return None

    def record_reported_limits(self, provider: str,
                               headers: Dict[str, str]) -> None:
        interesting = {key: value for key, value in headers.items()
                       if "limit" in key.lower() or "quota" in key.lower()
                       or "remaining" in key.lower()
                       or "retry-after" in key.lower()}
        if not interesting:
            return
        self.connection.execute(
            "INSERT INTO provider_limits (provider, reported_at, "
            "headers_json) VALUES (?, ?, ?) ON CONFLICT(provider) DO "
            "UPDATE SET reported_at = excluded.reported_at, headers_json "
            "= excluded.headers_json",
            (provider, _utc_now(), json.dumps(interesting)))
        self.connection.commit()


# ---------------------------------------------------------------------------
# HTTP (bounded observable retries — ATLAS-LIVE-008)
# ---------------------------------------------------------------------------


def query_string(params: Dict[str, Any]) -> str:
    """URL-encode request params. A boolean goes out as `true` or `false`:
    Python's `True` made CoinGecko drop `last_updated_at` from the reply
    from 2026-09-28, which failed the pinned schema closed."""
    return urllib.parse.urlencode(
        {k: ("true" if v is True else "false" if v is False else v)
         for k, v in params.items() if v is not None})


def http_get(config: Dict[str, Any], provider: str, path: str,
             params: Optional[Dict[str, Any]] = None,
             headers: Optional[Dict[str, str]] = None,
             attempts: Optional[int] = None,
             base_url: Optional[str] = None,
             timeout: Optional[float] = None) -> Dict[str, Any]:
    """One logical GET with bounded retries. Returns a result dict:
    {ok, status, headers, body(bytes), elapsed_s, attempts, error?}.
    Never retries on 429 or 4xx; never raises on HTTP failure (fail
    closed at the caller); redacts every error string."""
    spec = config["providers"][provider]
    url = (base_url or spec["base_url"]).rstrip("/") + path
    if params:
        url += "?" + query_string(params)
    retry = config["retry"]
    max_attempts = attempts or retry["default_attempts"]
    request_headers = {"User-Agent": USER_AGENT,
                       "Accept": "application/json"}
    request_headers.update(headers or {})
    timeout = timeout or config["request_timeout_seconds"]

    attempt_log: List[Dict[str, Any]] = []
    for attempt in range(1, max_attempts + 1):
        started = time.time()
        try:
            request = urllib.request.Request(url, headers=request_headers)
            with urllib.request.urlopen(request,
                                        timeout=timeout) as response:
                try:
                    body = atlas_bounds.read_body(response, MAX_BODY_BYTES)
                except atlas_bounds.TooLarge as exc:
                    # The same request gets the same reply: no retry.
                    elapsed = time.time() - started
                    attempt_log.append({"attempt": attempt,
                                        "status": response.status,
                                        "elapsed_s": round(elapsed, 3)})
                    return {"ok": False, "status": response.status,
                            "headers": dict(response.headers),
                            "body": b"", "elapsed_s": round(elapsed, 3),
                            "attempts": attempt,
                            "attempt_log": attempt_log,
                            "error": redact("%s for %s" % (exc, path))}
                elapsed = time.time() - started
                return {"ok": True, "status": response.status,
                        "headers": dict(response.headers),
                        "body": body, "elapsed_s": round(elapsed, 3),
                        "attempts": attempt,
                        "attempt_log": attempt_log}
        except urllib.error.HTTPError as exc:
            elapsed = time.time() - started
            status = exc.code
            body = b""
            try:
                body = exc.read(MAX_ERROR_BODY_BYTES)
            except OSError:
                pass
            entry = {"attempt": attempt, "status": status,
                     "elapsed_s": round(elapsed, 3)}
            attempt_log.append(entry)
            if (status in retry["retry_on_status"]
                    and status not in retry["never_retry_on_status"]
                    and attempt < max_attempts):
                time.sleep(random.uniform(*retry["jitter_seconds"]))
                continue
            return {"ok": False, "status": status,
                    "headers": dict(exc.headers or {}), "body": body,
                    "elapsed_s": round(elapsed, 3), "attempts": attempt,
                    "attempt_log": attempt_log,
                    "error": redact("HTTP %d for %s" % (status, path))}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            elapsed = time.time() - started
            attempt_log.append({"attempt": attempt, "status": None,
                                "elapsed_s": round(elapsed, 3)})
            if attempt < max_attempts:
                time.sleep(random.uniform(*retry["jitter_seconds"]))
                continue
            return {"ok": False, "status": None, "headers": {},
                    "body": b"", "elapsed_s": round(elapsed, 3),
                    "attempts": attempt, "attempt_log": attempt_log,
                    "error": redact("connection failure for %s: %s"
                                    % (path, exc))}
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# Pinned-schema validation (ATLAS-API-006/007)
# ---------------------------------------------------------------------------

SCHEMAS_DIR = os.path.join(_MODULE_DIR, "schemas")
_SCHEMA_CACHE: Dict[str, Dict[str, Any]] = {}


def load_schema(name: str) -> Dict[str, Any]:
    """`name` like 'taoswap/subnets.v1' → schemas/taoswap/subnets.v1.schema.json"""
    if name not in _SCHEMA_CACHE:
        path = os.path.join(SCHEMAS_DIR, *name.split("/")) \
            + ".schema.json"
        try:
            with open(path, "r", encoding="utf-8") as handle:
                _SCHEMA_CACHE[name] = json.load(handle)
        except (OSError, ValueError) as exc:
            raise FatalLiveError("pinned schema %s unreadable: %s"
                                 % (name, exc))
    return _SCHEMA_CACHE[name]


def _type_ok(expected: str, value: Any) -> bool:
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return (isinstance(value, (int, float))
                and not isinstance(value, bool))
    if expected == "string":
        return isinstance(value, str)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    return True  # "any"


def validate_schema(schema: Dict[str, Any], value: Any,
                    path: str = "$") -> List[str]:
    """Tiny JSON-schema subset: type (str or list), required, properties,
    items. Extra fields are tolerated by design — drift means a missing
    or mistyped REQUIRED/known field (recorded schema policy)."""
    errors: List[str] = []
    expected = schema.get("type")
    if expected is not None:
        types = expected if isinstance(expected, list) else [expected]
        if not any(_type_ok(t, value) for t in types):
            return ["%s: expected %s, got %s"
                    % (path, "/".join(types), type(value).__name__)]
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing required %r" % (path, key))
        for key, sub in schema.get("properties", {}).items():
            if key in value:
                errors.extend(validate_schema(sub, value[key],
                                              "%s.%s" % (path, key)))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value[:200]):
            errors.extend(validate_schema(schema["items"], item,
                                          "%s[%d]" % (path, index)))
            if errors:
                break  # first bad item is enough evidence
    return errors


# ---------------------------------------------------------------------------
# Per-operation post-processing (typed values + provenance extraction)
# ---------------------------------------------------------------------------


def _epoch_iso(epoch: Any) -> Optional[str]:
    try:
        return datetime.datetime.fromtimestamp(
            float(epoch), tz=datetime.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _pp_price_spot_coingecko(payload, params):
    entry = payload["bittensor"]
    return {"values": {"tao_usd": entry["usd"],
                       "kind": "spot"},
            "units": "USD per TAO (spot)",
            "upstream_timestamp": _epoch_iso(entry["last_updated_at"]),
            "block_reference": None}


def _pp_price_daily_taoswap(payload, params):
    if payload.get("currency", "").upper() != "USD":
        raise FatalLiveError("provider echoed currency %r, expected USD "
                             "(TaoSwap silently ignores bad params — "
                             "client-side check per the 2.3 gate)"
                             % payload.get("currency"))
    if not payload["results"]:
        raise FatalLiveError("price-history returned no rows")
    last = payload["results"][-1]
    return {"values": {"tao_usd": last["price"], "kind": "daily-close",
                       "close_date": last["date"]},
            "units": "USD per TAO (daily close)",
            "upstream_timestamp": last["date"] + "T00:00:00+00:00",
            "block_reference": None}


_CONVICTION_KEYS = (
    "king_is_owner", "is_contested", "takeover_eligible",
    "takeover_enforced", "gate_ceiling_pct", "total_locked_pct_supply",
    "holder_count", "owner_conviction_pct", "age_days",
    "takeover_age_ok", "owner_emission_share", "as_of_block",
    "king", "total_locked",
)

_SUBNET_SCALAR_KEYS = (
    # prices / stake / pools
    ("alpha_price_tao", "price"),
    ("moving_price_tao", "moving_price"),
    ("alpha_stake", "alpha_stake"),
    ("root_in_pool", "root_in_pool"),
    ("alpha_in_pool", "alpha_in_pool"),
    ("alpha_outstanding", "alpha_outstanding"),
    ("root_proportion", "root_proportion"),
    # emission diagnostics (TaoSwap: *_percent are 0-100)
    ("emission_percent", "emission_percent"),
    ("emission_ema_percent", "emission_ema_percent"),
    ("emission_miner_burn", "emission_miner_burn"),
    ("emission_value", "emission_value"),
    ("emission_is_enabled", "emission_is_enabled"),
    ("emission_evolution_d_1", "emission_evolution_d_1"),
    ("emission_evolution_d_30", "emission_evolution_d_30"),
    ("excess_tao_emission", "excess_tao_emission"),
    ("excess_tao_emission_percent", "excess_tao_emission_percent"),
    ("tao_in_emission", "tao_in_emission"),
    ("alpha_in_emission", "alpha_in_emission"),
    ("alpha_out_emission", "alpha_out_emission"),
    # flows / activity
    ("inflow", "inflow"),
    ("outflow", "outflow"),
    ("active_miners", "active_miners"),
    ("registration_cost", "registration_cost"),
    ("tempo", "tempo"),
    ("blocks_since_epoch", "blocks_since_epoch"),
    ("volume_24h", "volume_24h"),
    ("volume_24h_usd", "volume_24h_usd"),
    ("market_cap", "market_cap"),
    ("fdv", "fdv"),
    ("holders_count", "holders_count"),
    ("top10_share", "top10_share"),
    ("hhi_normalized", "hhi_normalized"),
    ("nakamoto_coefficient", "nakamoto_coefficient"),
    ("owner", "owner"),
)


def _pp_subnets_taoswap(payload, params):
    netuid = params.get("netuid")
    rows = payload["results"]
    if netuid is not None:
        rows = [row for row in rows if row.get("id") == netuid]
        if not rows:
            raise FatalLiveError("no subnet with id %s in the provider "
                                 "response" % netuid)
    # Every row is kept (change: live-data-correctness): the list is bounded
    # by the chain's subnet count, and a cut at a fixed length would make a
    # complete panel look short. A row with no integer id cannot be placed,
    # so it fails the panel instead of being skipped downstream.
    pruned = []
    for row in rows:
        if not isinstance(row.get("id"), int) or isinstance(row.get("id"),
                                                             bool):
            raise FatalLiveError("subnet row without an integer id: %r"
                                 % (row.get("id"),))
        conviction = row.get("conviction") or {}
        identity = row.get("identity") or {}
        dereg = row.get("dereg") or {}
        item = {
            "netuid": row.get("id"),
            "name": row.get("name"),
            "symbol": row.get("symbol"),
        }
        for out_key, src_key in _SUBNET_SCALAR_KEYS:
            item[out_key] = row.get(src_key)
        item["identity"] = {
            "name": identity.get("name"),
            "url": identity.get("url"),
            "github": identity.get("github"),
            "description": identity.get("description"),
        } if identity else None
        item["dereg"] = {
            "is_immune": dereg.get("is_immune"),
            "risk_level": dereg.get("risk_level"),
            "prune_rank": dereg.get("prune_rank"),
            "immunity_end_block": dereg.get("immunity_end_block"),
        } if dereg else None
        item["conviction"] = (
            {key: conviction.get(key) for key in _CONVICTION_KEYS}
            if conviction else None)
        # Explicit unit note for the burn field consumers.
        item["emission_miner_burn_unit"] = "percent_0_100"
        pruned.append(item)
    block = (payload.get("dereg_context") or {}).get("current_block")
    return {"values": {"subnets": pruned, "count": len(pruned)},
            "units": ("alpha prices in TAO; emission_percent / "
                      "emission_miner_burn / excess_tao_emission_percent "
                      "are 0-100 (NOT 0-1 fractions)"),
            "upstream_timestamp": None,
            "block_reference": block}


def _pp_metagraph_taoswap(payload, params):
    limit = params.get("limit")
    try:
        limit = int(limit) if limit is not None else 25
    except (TypeError, ValueError):
        limit = 25
    limit = max(1, min(limit, 64))
    subnet = payload.get("subnet") or {}
    neurons = list(payload.get("neurons") or [])

    def _emission(neuron):
        try:
            return float(neuron.get("emission") or 0)
        except (TypeError, ValueError):
            return 0.0

    neurons.sort(key=_emission, reverse=True)
    pruned = []
    for neuron in neurons[:limit]:
        pruned.append({
            "uid": neuron.get("uid"),
            "hotkey": neuron.get("hotkey"),
            "coldkey": neuron.get("coldkey"),
            "is_validator": neuron.get("is_validator"),
            "is_owner": neuron.get("is_owner"),
            "stake": neuron.get("stake"),
            "incentive": neuron.get("incentive"),
            "emission": neuron.get("emission"),
            "emission_tao": neuron.get("emission_tao"),
            "emission_usd": neuron.get("emission_usd"),
            "dividends": neuron.get("dividends"),
            "vtrust": neuron.get("vtrust"),
            "consensus": neuron.get("consensus"),
            "daily_rewards": neuron.get("daily_rewards"),
            "daily_rewards_alpha": neuron.get("daily_rewards_alpha"),
            "daily_rewards_usd": neuron.get("daily_rewards_usd"),
            "delegate_take": neuron.get("delegate_take"),
            "status": neuron.get("status"),
            "type": neuron.get("type"),
        })
    return {
        "values": {
            "netuid": subnet.get("id"),
            "name": subnet.get("name"),
            "symbol": subnet.get("symbol"),
            "subnet": {
                "price": subnet.get("price"),
                "emission_value": subnet.get("emission_value"),
                "registration_cost": subnet.get("registration_cost"),
                "blocks_since_epoch": subnet.get("blocks_since_epoch"),
                "tempo": subnet.get("tempo"),
                "owner_ss58": (subnet.get("identity") or {}).get(
                    "ss58_address"),
            },
            "neurons": pruned,
            "count": len(pruned),
            "total_neurons": payload.get("count") or len(
                payload.get("neurons") or []),
            "sorted_by": "emission_desc",
        },
        "units": "stake/emission as TaoSwap reports; incentive/dividends "
                 "fractional; emission_tao in TAO",
        "upstream_timestamp": None,
        "block_reference": None,
    }


def _pp_blocks_taoswap(payload, params):
    results = payload.get("results") or {}
    if not results:
        raise FatalLiveError("blocks endpoint returned no rows")
    # results is a map keyed by block id (string or int)
    blocks = []
    for row in results.values():
        if not isinstance(row, dict):
            continue
        blocks.append(row)
    if not blocks:
        raise FatalLiveError("blocks endpoint returned empty results map")
    blocks.sort(key=lambda row: int(row.get("id") or 0), reverse=True)
    head = blocks[0]
    return {
        "values": {
            "block_number": head.get("id"),
            "block_hash": (head.get("hash") or "")[:18],
            "timestamp": head.get("timestamp"),
            "is_final": head.get("is_final"),
            "extrinsics_count": head.get("extrinsics_count"),
            "events_count": head.get("events_count"),
            "spec_version": None,
            "spec_version_note": (
                "TaoSwap /blocks/ does not expose runtime spec_version; "
                "use live_chain_head (TaoStats) for that"),
        },
        "units": "block metadata only — no runtime spec",
        "upstream_timestamp": head.get("timestamp"),
        "block_reference": head.get("id"),
    }


def _pp_portfolio_balance_taoswap(payload, params):
    account = params.get("account")
    if not account:
        raise FatalLiveError("portfolio-balance requires account=ss58")
    held = payload.get("held_netuids")
    if held is None and isinstance(payload.get("results"), list):
        held = []
    return {
        "values": {
            "account": account,
            "account_known": payload.get("account_known"),
            "rank": payload.get("rank"),
            "value_change": payload.get("value_change"),
            "held_netuids": held,
            # Keep subnet_value_change / results — useful but large; cap
            # held list only. Full results stay for agent inspection.
            "subnet_value_change": payload.get("subnet_value_change"),
            "results": payload.get("results"),
            "coldkey_swap": payload.get("coldkey_swap"),
        },
        "units": "portfolio balances; some tao deltas may be in rao "
                 "(1 TAO = 1e9 rao) depending on field",
        "upstream_timestamp": ((payload.get("rank") or {}).get("as_of")
                               and (payload["rank"]["as_of"]
                                    + "T00:00:00+00:00")) or None,
        "block_reference": None,
    }


def _pp_portfolio_pnl_apy_taoswap(payload, params):
    account = params.get("account")
    if not account:
        raise FatalLiveError("portfolio-pnl-apy requires account=ss58")
    return {
        "values": {
            "account": account,
            "account_known": payload.get("account_known"),
            "as_of": payload.get("as_of"),
            "apy": payload.get("apy"),
            "pnl": payload.get("pnl"),
        },
        "units": "APY percent; PnL fields as TaoSwap reports "
                 "(some amounts in rao)",
        "upstream_timestamp": payload.get("as_of"),
        "block_reference": None,
    }


def _pp_validators_taoswap(payload, params):
    rows = payload["results"]

    def stake(row):
        try:
            return float(row.get("total_stake") or 0)
        except (TypeError, ValueError):
            return 0.0

    limit = _list_limit(params, 15, 64)
    top = sorted(rows, key=stake, reverse=True)[:limit]
    pruned = [{
        "name": (row.get("identity") or {}).get("name"),
        "hotkey": row["validator_hotkey"],
        "total_stake_tao": stake(row),
        "take": row.get("take"),
        "apy_7d": row.get("apy_7d"),
        "delegators": row.get("count_delegators"),
    } for row in top]
    return {"values": {"validators": pruned,
                       "shown": len(pruned), "cap": limit,
                       "total_listed": len(rows)},
            "units": "stake in TAO; take and apy_7d in percent (0-100)",
            "upstream_timestamp": None,
            "block_reference": None}


_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
SS58_PREFIX = 42  # generic Substrate prefix, used by Bittensor


def valid_ss58(address: Any) -> bool:
    """True for a well-formed SS58 account address with prefix 42.

    Decodes base58, then checks the layout (1 prefix byte, 32-byte
    account id, 2 checksum bytes) and the blake2b-512 `SS58PRE`
    checksum. A caller-supplied hotkey or coldkey goes into a provider
    URL or query only after this passes (change:
    livedata-metagraphed-gaps)."""
    if not isinstance(address, str) or not 40 <= len(address) <= 50:
        return False
    number = 0
    for char in address:
        index = _BASE58.find(char)
        if index < 0:
            return False
        number = number * 58 + index
    leading = len(address) - len(address.lstrip("1"))
    raw = b"\x00" * leading + (
        number.to_bytes((number.bit_length() + 7) // 8, "big")
        if number else b"")
    if len(raw) != 35 or raw[0] != SS58_PREFIX:
        return False
    digest = hashlib.blake2b(b"SS58PRE" + raw[:33], digest_size=64).digest()
    return raw[33:] == digest[:2]


def _list_limit(params: Dict[str, Any], default: int, maximum: int) -> int:
    """Client-side cap for a ranked list (change: livedata-metagraphed-gaps)."""
    value = params.get("limit")
    if not isinstance(value, int) or isinstance(value, bool):
        return default
    return max(1, min(value, maximum))


def _as_float(value: Any) -> Optional[float]:
    """TaoSwap sends some stake totals as strings."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date_iso(value: Any) -> Optional[str]:
    """A TaoSwap `YYYY-MM-DD` date as midnight UTC, else None."""
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value + "T00:00:00+00:00"
    return None


def _identity_name(row: Dict[str, Any]) -> Optional[str]:
    identity = row.get("identity")
    return identity.get("name") if isinstance(identity, dict) else None


def _pp_subnet_validators_taoswap(payload, params):
    limit = _list_limit(params, 15, 64)
    rows = sorted(payload["results"], key=lambda row: row["stake"],
                  reverse=True)
    pruned = [{
        "hotkey": row["hotkey"],
        "coldkey": row.get("coldkey"),
        "uid": row.get("uid"),
        "name": _identity_name(row),
        "stake": row["stake"],
        "take_pct": row.get("take"),
        "apy_7d_pct": row.get("apy_7d"),
        "vtrust": row.get("vtrust"),
        "dividends": row.get("dividends"),
        "last_update_block": row.get("last_update_block"),
    } for row in rows[:limit]]
    return {"values": {"netuid": payload["netuid"],
                       "validators": pruned,
                       "shown": len(pruned), "cap": limit,
                       "total_count": payload["pagination"]["total_count"],
                       "yields_as_of": payload.get("yields_as_of")},
            "units": "stake is TaoSwap's stake weight on this subnet; "
                     "take_pct and apy_7d_pct in percent (0-100); vtrust "
                     "and dividends 0-1",
            "upstream_timestamp": _date_iso(payload.get("yields_as_of")),
            "block_reference": None}


def _pp_validator_detail_taoswap(payload, params):
    limit = _list_limit(params, 15, 64)
    stakes = sorted(payload["stakes"], key=lambda row: row["stake"],
                    reverse=True)
    delegators = payload["delegators"]
    paging = payload.get("delegators_pagination") or {}
    return {"values": {
        "hotkey": payload["validator_hotkey"],
        "coldkey": payload.get("validator_coldkey"),
        "name": _identity_name(payload),
        "take_pct": payload.get("take"),
        "apy_7d_pct": payload.get("apy_7d"),
        "apy_30d_pct": payload.get("apy_30d"),
        "total_stake_tao": _as_float(payload["total_stake"]),
        "total_stake_root_tao": _as_float(payload.get("total_stake_root")),
        "total_stake_alpha_tao": _as_float(
            payload.get("total_stake_alpha")),
        "dominance_pct": _as_float(payload.get("dominance")),
        "delegator_count": payload.get("count_delegators"),
        "subnets": [{"netuid": row["subnet_id"],
                     "name": row.get("subnet_name"),
                     "stake": row["stake"],
                     "share_pct": row.get("percent")}
                    for row in stakes[:limit]],
        "subnets_total": len(stakes),
        "top_delegators": [{"account": row["account"],
                            "netuid": row.get("subnet_id"),
                            "stake_tao": row.get("alpha_root_tao"),
                            "rank": row.get("rank")}
                           for row in delegators[:limit]],
        "delegators_listed": paging.get("total_count"),
        "cap": limit,
        "yields_as_of": payload.get("yields_as_of")},
        "units": "stake in TAO (alpha valued in TAO); take, apy, "
                 "dominance and share in percent (0-100)",
        "upstream_timestamp": _date_iso(payload.get("yields_as_of")),
        "block_reference": None}


_RAO = 1e9
_EVENT_DATA_CHARS = 200


def _tao(rao: Any) -> Optional[float]:
    return rao / _RAO if isinstance(rao, int) and \
        not isinstance(rao, bool) else None


def _newest(rows: List[Dict[str, Any]]) -> Tuple[Optional[str], Optional[int]]:
    """Timestamp and block of the newest row, for the envelope."""
    if not rows:
        return None, None
    top = max(rows, key=lambda row: row["block"])
    stamp = top.get("timestamp")
    if isinstance(stamp, str) and stamp.endswith("Z"):
        stamp = stamp[:-1] + "+00:00"
    return stamp, top["block"]


def _pp_account_ledger_taoswap(payload, params):
    limit = _list_limit(params, 20, 50)
    rows = sorted(payload["results"],
                  key=lambda row: (row["block"], row.get("event_idx") or 0),
                  reverse=True)
    stamp, block = _newest(rows)
    return {"values": {
        "account": params.get("account"),
        "entries": [{"block": row["block"],
                     "timestamp": row.get("timestamp"),
                     "kind": row["kind"],
                     "tao": _tao(row.get("tao_rao")),
                     "alpha": _tao(row.get("alpha_rao")),
                     "netuid": row.get("netuid"),
                     "dest_netuid": row.get("dest_netuid"),
                     "counterparty": row.get("counterparty"),
                     "hotkey": row.get("hotkey"),
                     "success": row.get("success")}
                    for row in rows[:limit]],
        "shown": min(len(rows), limit), "cap": limit,
        "total_count": payload["pagination"]["total_count"]},
        "units": "tao in TAO, alpha in subnet alpha (both from rao / 1e9)",
        "upstream_timestamp": stamp,
        "block_reference": block}


def _pp_account_transactions_taoswap(payload, params):
    limit = _list_limit({"limit": params.get("limit_shown")}, 20, 50)
    stakes = sorted(payload["stake_transfers"],
                    key=lambda row: row["block"], reverse=True)
    transfers = sorted(payload["transfers"], key=lambda row: row["block"],
                       reverse=True)
    stamp, block = _newest(stakes + transfers)
    return {"values": {
        "account": params.get("account"),
        "stake_transfers": [{"block": row["block"],
                             "timestamp": row.get("timestamp"),
                             "operation": row["operation"],
                             "netuid": row.get("subnet_id"),
                             "dest_netuid": row.get("dest_subnet_id"),
                             "hotkey": row.get("hotkey"),
                             "dest_hotkey": row.get("dest_hotkey"),
                             "tao": _tao(row.get("amount_rao")),
                             "alpha": _tao(row.get("alpha_amount"))}
                            for row in stakes[:limit]],
        "transfers": [{"block": row["block"],
                       "timestamp": row.get("timestamp"),
                       "sender": row["sender"],
                       "receiver": row["receiver"],
                       "tao": _tao(row.get("amount_rao")),
                       "is_protocol": row.get("is_protocol")}
                      for row in transfers[:limit]],
        "cap": limit,
        "note": "TaoSwap returns at most 50 of each list; older history "
                "is not included"},
        "units": "tao in TAO, alpha in subnet alpha (both from rao / 1e9)",
        "upstream_timestamp": stamp,
        "block_reference": block}


def _event_rows(payload, limit):
    rows = sorted(payload["results"],
                  key=lambda row: (row["block"], row["idx"]), reverse=True)
    return rows, [{"block": row["block"], "idx": row["idx"],
                   "extrinsic_idx": row.get("extrinsic_idx"),
                   "section": row["section"], "method": row["method"],
                   "data": (row.get("data") or "")[:_EVENT_DATA_CHARS]}
                  for row in rows[:limit]]


def _pp_events_taoswap(payload, params):
    limit = _list_limit(params, 20, 50)
    rows, shown = _event_rows(payload, limit)
    return {"values": {"events": shown, "shown": len(shown), "cap": limit},
            "units": "event data is provider text, cut at %d characters"
                     % _EVENT_DATA_CHARS,
            "upstream_timestamp": None,
            "block_reference": rows[0]["block"] if rows else None}


def _pp_block_events_taoswap(payload, params):
    limit = _list_limit(params, 20, 50)
    rows, shown = _event_rows(payload, limit)
    if any(row["block"] != params.get("block") for row in rows):
        raise FatalLiveError("block events carry a different block")
    return {"values": {"block": params.get("block"), "events": shown,
                       "shown": len(shown), "cap": limit,
                       "total_count": payload["pagination"].get(
                           "total_count")},
            "units": "event data is provider text, cut at %d characters"
                     % _EVENT_DATA_CHARS,
            "upstream_timestamp": None,
            "block_reference": params.get("block")}


def _pp_subnet_detail_taoswap(payload, params):
    if params.get("netuid") is not None and payload["id"] != params["netuid"]:
        raise FatalLiveError("subnet detail is for netuid %r, asked %r"
                             % (payload["id"], params["netuid"]))
    return {"values": {"netuid": payload["id"], "name": payload.get("name"),
                       "hyperparameters": payload["hyperparameters"]},
            "units": "provider native (see live_hyperparams)",
            "upstream_timestamp": None,
            "block_reference": None}


def _pp_network_stats_taoswap(payload, params):
    return {"values": {key: payload.get(key) for key in (
        "date", "total_staked_tao", "available_tao", "root_stake_tao",
        "subnets_stake_tao", "subnets_share_pct", "sum_alpha_price",
        "subnet_reg_cost_tao", "total_accounts", "new_accounts_today")},
        "units": "TAO",
        "upstream_timestamp": payload["date"] + "T00:00:00+00:00",
        "block_reference": None}


def _pp_subnets_taostats(payload, params):
    """Chain settings from /v1/subnets/hyperparameters (the settings half of
    the retired /api/subnet/latest/v1). Owner, emission and activity come
    from _pp_subnet_metrics_taostats. kappa is a fraction of 65535."""
    rows = payload["data"]
    pruned = [{
        "netuid": row["netuid"],
        "kappa": row.get("kappa"),
        "immunity_period": row.get("immunity_period"),
        "activity_cutoff": row.get("activity_cutoff"),
        "max_neurons": row.get("max_allowed_uids"),
        "tempo": row.get("tempo"),
    } for row in rows[:50]]
    block = max((row["block_number"] for row in rows), default=None)
    return {"values": {"subnets": pruned, "count": len(pruned)},
            "units": "chain settings; kappa as a fraction of 65535 "
                     "(string), counts as integers",
            "upstream_timestamp": None,
            "block_reference": block}


def _pp_subnet_metrics_taostats(payload, params):
    """Activity figures from /v1/subnets/metrics (the activity half of the
    retired /api/subnet/latest/v1). owner is a plain SS58 string."""
    rows = payload["data"]
    pruned = [{
        "netuid": row["netuid"],
        "owner_ss58": row.get("owner"),
        "emission": row.get("emission"),
        "active_validators": row.get("active_validators"),
        "active_miners": row.get("active_miners"),
        "registration_cost_rao": row.get("neuron_registration_cost"),
    } for row in rows[:50]]
    block = max((row["block_number"] for row in rows), default=None)
    return {"values": {"subnets": pruned, "count": len(pruned)},
            "units": "raw chain values; *_rao fields in rao "
                     "(1 TAO = 1e9 rao)",
            "upstream_timestamp": None,
            "block_reference": block}


def _pp_metagraph_taostats(payload, params):
    rows = payload["data"]
    pruned = [{
        "hotkey": row["hotkey"],
        "coldkey": row["coldkey"],
        "active": row["active"],
        "alpha_stake_rao": row.get("alpha_stake"),
        "emission_rao": row.get("emission"),
        "is_owner_hotkey": row.get("is_owner_hotkey"),
        "is_immune": row.get("is_immune"),
    } for row in rows[:25]]
    block = max((row["block_number"] for row in rows), default=None)
    return {"values": {"neurons": pruned, "count": len(pruned)},
            "units": "amounts in rao (1 TAO = 1e9 rao)",
            "upstream_timestamp": None,
            "block_reference": block}


def _pp_chain_head_taostats(payload, params):
    if not payload["data"]:
        raise FatalLiveError("block endpoint returned no rows")
    head = payload["data"][0]
    return {"values": {
        "block_number": head["block_number"],
        "spec_version": head["spec_version"],
        "spec_name": head.get("spec_name"),
        "block_hash": (head.get("hash") or "")[:18],
        "conviction_ownership_enacted": head["spec_version"] >= 425,
    },
        "units": "spec_version is the runtime version; >= 425 enacts "
                 "conviction-based subnet ownership",
        "upstream_timestamp": head["timestamp"],
        "block_reference": head["block_number"]}


def _pp_subnet_identity_taostats(payload, params):
    """One page of the netuid -> on-chain SubnetIdentity map. The endpoint
    does not carry the owner ss58, so `owner_ss58` is None (the fleet
    fingerprint keys on the normalized repo URL). Pagination metadata is
    surfaced for the aggregator to page to completion."""
    rows = payload["data"]
    pagination = payload.get("pagination") or {}
    subnets = [{"netuid": row["netuid"],
                "github_repo": row.get("github_repo"),
                "subnet_name": row.get("subnet_name"),
                "owner_ss58": None} for row in rows]
    return {"values": {"subnets": subnets, "count": len(subnets),
                       "current_page": pagination.get("current_page"),
                       "total_pages": pagination.get("total_pages"),
                       "next_page": pagination.get("next_page")},
            "units": "netuid -> on-chain SubnetIdentity.github_repo "
                     "(owner ss58 not provided by this endpoint)",
            "upstream_timestamp": None,
            "block_reference": None}


POSTPROCESSORS = {
    "price_spot_coingecko": _pp_price_spot_coingecko,
    "price_daily_taoswap": _pp_price_daily_taoswap,
    "subnets_taoswap": _pp_subnets_taoswap,
    "validators_taoswap": _pp_validators_taoswap,
    "subnet_validators_taoswap": _pp_subnet_validators_taoswap,
    "validator_detail_taoswap": _pp_validator_detail_taoswap,
    "subnet_detail_taoswap": _pp_subnet_detail_taoswap,
    "account_ledger_taoswap": _pp_account_ledger_taoswap,
    "account_transactions_taoswap": _pp_account_transactions_taoswap,
    "events_taoswap": _pp_events_taoswap,
    "block_events_taoswap": _pp_block_events_taoswap,
    "network_stats_taoswap": _pp_network_stats_taoswap,
    "metagraph_taoswap": _pp_metagraph_taoswap,
    "blocks_taoswap": _pp_blocks_taoswap,
    "portfolio_balance_taoswap": _pp_portfolio_balance_taoswap,
    "portfolio_pnl_apy_taoswap": _pp_portfolio_pnl_apy_taoswap,
    "subnets_taostats": _pp_subnets_taostats,
    "subnet_metrics_taostats": _pp_subnet_metrics_taostats,
    "metagraph_taostats": _pp_metagraph_taostats,
    "chain_head_taostats": _pp_chain_head_taostats,
    "subnet_identity_taostats": _pp_subnet_identity_taostats,
}


# ---------------------------------------------------------------------------
# Operation runner — the single fail-closed live pipeline
# (ATLAS-LIVE-001/002/003/004, ATLAS-API-006/007)
# ---------------------------------------------------------------------------


def _freshness_status(envelope_cfg: Dict[str, Any],
                      upstream_iso: Optional[str],
                      now: Optional[datetime.datetime] = None) -> str:
    if upstream_iso is None:
        return "unknown-upstream"
    now = now or datetime.datetime.now(tz=datetime.timezone.utc)
    try:
        upstream = datetime.datetime.fromisoformat(
            upstream_iso.replace("Z", "+00:00"))
    except ValueError:
        return "unknown-upstream"
    age = (now - upstream).total_seconds()
    limit = envelope_cfg.get("max_upstream_age_s")
    return "fresh" if limit is None or age <= limit else "aged-upstream"


def _failure(connection, config, provider, operation, params_key,
             category, message, retry_safe,
             include_last_known: bool) -> Dict[str, Any]:
    """ATLAS-LIVE-004: unavailable result; the cached value itself only
    on explicit request, clearly labelled."""
    result: Dict[str, Any] = {
        "status": "live-unavailable",
        "error": {"category": category, "message": redact(message),
                  "retry_safe": retry_safe,
                  "correlation_id": secretsmod.token_hex(6)},
    }
    snapshot = cache_get(connection, provider, operation, params_key)
    if snapshot is not None:
        result["snapshot_available"] = {"stored_at": snapshot["stored_at"],
                                        "label": snapshot["label"]}
        if include_last_known:
            result["historical_snapshot"] = snapshot
            result["snapshot_warning"] = (
                "This is a labelled historical snapshot returned on "
                "explicit request — NOT live data.")
    return result


def run_operation(connection: sqlite3.Connection, config: Dict[str, Any],
                  ledger: QuotaLedger, op_name: str,
                  dynamic_params: Optional[Dict[str, Any]] = None,
                  interactive: bool = True,
                  include_last_known: bool = False,
                  env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    operation = config["operations"].get(op_name)
    if operation is None:
        raise FatalLiveError("unknown operation %r" % op_name)
    provider = operation["provider"]
    params = dict(operation.get("params") or {})
    params.update(dynamic_params or {})
    params_key = json.dumps(params, sort_keys=True)

    # Path templating: /metagraph/{netuid}/ → fill from params, then strip
    # path keys + client-only keys from the query string.
    path = operation["path"]
    path_keys: List[str] = []
    if "{" in path:
        path_keys = re.findall(r"\{(\w+)\}", path)
        format_kwargs = {}
        for key in path_keys:
            if params.get(key) is None:
                raise FatalLiveError(
                    "operation %s requires path param %r" % (op_name, key))
            format_kwargs[key] = params[key]
        try:
            path = path.format(**format_kwargs)
        except (KeyError, ValueError) as exc:
            raise FatalLiveError("bad path template %s: %s"
                                 % (operation["path"], exc))
    client_keys = set(operation.get("client_params") or [])
    query_params = {
        key: value for key, value in params.items()
        if key not in path_keys and key not in client_keys
        and value is not None
    }

    refusal = ledger.acquire(provider, interactive=interactive,
                             wait_spacing=not interactive)
    if refusal is not None:
        audit_call(connection, provider, op_name, params, _utc_now(),
                   _utc_now(), None, operation["schema"], "not-attempted",
                   None, refusal["category"])
        return _failure(connection, config, provider, op_name, params_key,
                        refusal["category"], refusal["message"],
                        refusal["retry_safe"], include_last_known)

    headers: Dict[str, str] = {}
    if config["providers"][provider].get("auth") == "header":
        headers[config["providers"][provider]["auth_header"]] = \
            provider_key(config, provider, env)

    started = _utc_now()
    result = http_get(config, provider, path, params=query_params,
                      headers=headers,
                      timeout=config["providers"][provider].get(
                          "timeout_seconds"))
    finished = _utc_now()
    ledger.record_reported_limits(provider, result.get("headers", {}))
    body = result.get("body") or b""
    body_sha = __import__("hashlib").sha256(body).hexdigest() if body \
        else None

    if not result["ok"] and result.get("status") == 404 and path_keys:
        # A templated path names one resource; 404 usually means it does
        # not exist (unknown netuid, hotkey or block). TaoSwap sends the
        # same body for a retired endpoint (report 20261102T064402Z-1eeebab4),
        # so every 404 is also a health event: a run of them on valid
        # inputs shows in live_status as a moved endpoint.
        audit_call(connection, provider, op_name, params, started,
                   finished, 404, operation["schema"], "not-validated",
                   body_sha, "not-found")
        health_event(connection, provider, op_name, "not-found",
                     "HTTP 404 for %s" % path)
        return _failure(connection, config, provider, op_name, params_key,
                        "not-found", "%s has no such %s (if valid inputs "
                        "keep failing, the endpoint may have moved: see "
                        "live_status)" % (provider, "/".join(path_keys)),
                        False, include_last_known)

    if not result["ok"]:
        audit_call(connection, provider, op_name, params, started,
                   finished, result.get("status"), operation["schema"],
                   "not-validated", body_sha, "provider-failure")
        health_event(connection, provider, op_name, "provider-failure",
                     result.get("error") or "HTTP %s"
                     % result.get("status"))
        return _failure(connection, config, provider, op_name, params_key,
                        "provider-failure",
                        result.get("error") or "provider call failed",
                        True, include_last_known)

    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        audit_call(connection, provider, op_name, params, started,
                   finished, result["status"], operation["schema"],
                   "unparseable", body_sha, "schema-drift")
        health_event(connection, provider, op_name, "schema-drift",
                     "unparseable body: %s" % exc)
        return _failure(connection, config, provider, op_name, params_key,
                        "schema-drift", "response body is not valid JSON",
                        False, include_last_known)

    errors = validate_schema(load_schema(operation["schema"]), payload)
    if not errors:
        try:
            processed = POSTPROCESSORS[op_name](payload, params)
        except FatalLiveError as exc:
            errors = [str(exc)]
    if errors:
        audit_call(connection, provider, op_name, params, started,
                   finished, result["status"], operation["schema"],
                   "drift", body_sha, "schema-drift")
        health_event(connection, provider, op_name, "schema-drift",
                     "; ".join(errors[:3]))
        return _failure(connection, config, provider, op_name, params_key,
                        "schema-drift",
                        "response no longer matches the pinned schema "
                        "%s: %s" % (operation["schema"], errors[0]),
                        False, include_last_known)

    audit_call(connection, provider, op_name, params, started, finished,
               result["status"], operation["schema"], "valid", body_sha,
               None)
    envelope_cfg = operation["envelope"]
    response = {
        "status": "ok",
        "provider": provider,
        "operation": op_name,
        "request_completed": finished,
        "upstream_timestamp": processed["upstream_timestamp"],
        "block_reference": processed["block_reference"],
        "units": processed["units"],
        "validation_status": "valid (schema %s)" % operation["schema"],
        "freshness_status": _freshness_status(
            envelope_cfg, processed["upstream_timestamp"]),
        "values": processed["values"],
    }
    cache_put(connection, config, provider, op_name, params_key, response)
    if (op_name == "chain_head_taostats"
            and response["freshness_status"] == "fresh"):
        # Validated, fresh live chain head: persist the last-seen runtime
        # spec_version and record an upgrade event on change (the
        # chain-runtime-upgrade notifier class reads these read-only). An
        # aged head records nothing (change: live-data-correctness).
        record_spec_observation(connection, response["values"])
    return response


# ---------------------------------------------------------------------------
# subnet-identity aggregator — pages the identity operation to completion
# and returns the fleet-consumable netuid->identity map. A failed or
# unfinished pagination is reported degraded (complete=False) so the fleet's
# mass-discard guard treats it as untrusted and makes no destructive change.
# ---------------------------------------------------------------------------


_FRESHNESS_ORDER = ("fresh", "aged-upstream", "unknown-upstream")


def _worst_freshness(statuses: List[str]) -> str:
    """The least fresh of several page statuses; an unrecognized status
    counts as unknown."""
    worst = 0
    for status in statuses:
        rank = (_FRESHNESS_ORDER.index(status)
                if status in _FRESHNESS_ORDER else len(_FRESHNESS_ORDER) - 1)
        worst = max(worst, rank)
    return _FRESHNESS_ORDER[worst] if statuses else "unknown-upstream"


def run_subnet_identity(connection, config, ledger, env=None,
                        max_pages: int = 200, run_op=None) -> Dict[str, Any]:
    """Page the identity map to completion. Pages are fetched one after the
    other, so the list can shift between pages: an identical repeat of a
    netuid is dropped, a conflicting repeat or a revisited page fails the
    read (the map would be a mix of two states). The result's freshness is
    the worst page's, not the last page's."""
    run_op = run_op or run_operation
    subnets: List[Dict[str, Any]] = []
    by_netuid: Dict[Any, Dict[str, Any]] = {}
    freshness: List[str] = []
    seen_pages: set = set()
    page = 1
    pages_fetched = 0

    def inconsistent(message: str) -> Dict[str, Any]:
        return {"status": "live-unavailable",
                "freshness_status": "unknown-upstream",
                "block_reference": None,
                "values": {"subnets": subnets, "count": len(subnets),
                           "complete": False},
                "error": {"category": "pagination-inconsistent",
                          "message": message}}

    while pages_fetched < max_pages:
        if page in seen_pages:
            return inconsistent("page %s requested twice" % page)
        seen_pages.add(page)
        result = run_op(connection, config, ledger, "subnet_identity_taostats",
                        dynamic_params={"page": page}, interactive=False,
                        env=env)
        pages_fetched += 1
        if result.get("status") != "ok":
            return {"status": "live-unavailable",
                    "freshness_status": "unknown-upstream",
                    "block_reference": None,
                    "values": {"subnets": subnets, "count": len(subnets),
                               "complete": False},
                    "error": result.get("error") or {
                        "category": "pagination-failed",
                        "message": "page %d did not validate" % page}}
        values = result["values"]
        freshness.append(result.get("freshness_status")
                         or "unknown-upstream")
        for row in values["subnets"]:
            earlier = by_netuid.get(row.get("netuid"))
            if earlier is None:
                by_netuid[row.get("netuid")] = row
                subnets.append(row)
            elif earlier != row:
                return inconsistent("netuid %s differs between pages"
                                    % row.get("netuid"))
        next_page = values.get("next_page")
        total_pages = values.get("total_pages")
        if not next_page or (total_pages and page >= total_pages):
            return {"status": "ok",
                    "freshness_status": _worst_freshness(freshness),
                    "block_reference": None,
                    "values": {"subnets": subnets, "count": len(subnets),
                               "complete": True}}
        page = next_page if isinstance(next_page, int) else page + 1
    return {"status": "live-unavailable",
            "freshness_status": "unknown-upstream", "block_reference": None,
            "values": {"subnets": subnets, "count": len(subnets),
                       "complete": False},
            "error": {"category": "pagination-incomplete",
                      "message": "exceeded %d pages without completing"
                                 % max_pages}}


# ---------------------------------------------------------------------------
# Emission-gate poll (change: gate-crossing-signal). Reads the spec-440
# gate state — theta (EmissionGateBar), q (EmissionBarQuantile), h
# (EmissionGateExponent) — from finney via keyless allowlisted JSON-RPC
# `state_getStorage` on PINNED pre-verified keys, all at one finalized
# block. Null storage is a defined state (Substrate never writes
# ValueQuery defaults): null q/h persists the documented per-runtime
# default marked `assumed-default`; null/zero theta persists gate-inactive.
# Demand shares come from the TaoSwap subnets panel of the SAME pass,
# normalized over ALL non-root panel subnets (the chain's bar universe
# includes emission-disabled subnets — they are zeroed only after gating).
# Crossing events are hysteresis-guarded and lifecycle-safe; the notifier
# reads gate_events read-only past a row-id watermark.
# ---------------------------------------------------------------------------

GATE_PROVIDER = "finney-rpc"
GATE_OPERATION = "poll_gate"
GATE_ABOVE = "above"
GATE_BELOW = "below"
GATE_FELL_BELOW = "fell-below"
GATE_ROSE_ABOVE = "rose-above"
_GATE_ITEMS = ("EmissionGateBar", "EmissionBarQuantile",
               "EmissionGateExponent", "EmissionBarRank")
GATE_MODE_RANK = "rank"
GATE_MODE_QMASS = "q-mass"


def _rpc_call(config: Dict[str, Any], method: str, params: List[Any],
              endpoint: Optional[str] = None) -> Dict[str, Any]:
    """One JSON-RPC POST across the configured endpoint list (first
    endpoint that answers wins). Returns {ok, result?, endpoint} or
    {ok: False, error} — never raises on transport failure, redacts every
    error string. Bounded attempts per endpoint (reuses the retry policy)."""
    gcfg = config.get("gate_signal") or {}
    endpoints = [endpoint] if endpoint else list(
        gcfg.get("rpc_endpoints") or [])
    if not endpoints:
        return {"ok": False, "error": "no rpc_endpoints configured"}
    timeout = float(gcfg.get("rpc_timeout_seconds")
                    or config["request_timeout_seconds"])
    attempts = int(config["retry"]["default_attempts"])
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                       "params": params}).encode("utf-8")
    last_error = "no endpoint reachable"
    for url in endpoints:
        for attempt in range(1, attempts + 1):
            try:
                request = urllib.request.Request(
                    url, data=body, method="POST",
                    headers={"User-Agent": USER_AGENT,
                             "Content-Type": "application/json",
                             "Accept": "application/json"})
                with urllib.request.urlopen(request,
                                            timeout=timeout) as response:
                    payload = json.loads(atlas_bounds.read_body(
                        response, MAX_BODY_BYTES).decode("utf-8"))
                if "error" in payload and payload["error"] is not None:
                    last_error = "rpc error for %s: %s" % (
                        method, payload["error"])
                    break  # a structured RPC error will not improve on retry
                return {"ok": True, "result": payload.get("result"),
                        "endpoint": url}
            except atlas_bounds.TooLarge as exc:
                last_error = "rpc failure for %s at %s: %s" % (
                    method, url, exc)
                break  # the same call gets the same reply: next endpoint
            except (urllib.error.URLError, TimeoutError, OSError,
                    ValueError) as exc:
                last_error = "rpc failure for %s at %s: %s" % (
                    method, url, exc)
                if attempt < attempts:
                    time.sleep(random.uniform(
                        *config["retry"]["jitter_seconds"]))
    return {"ok": False, "error": redact(last_error)}


def _payload_bytes(hex_payload: str) -> bytes:
    if not isinstance(hex_payload, str) or not hex_payload.startswith("0x"):
        raise ValueError("not a 0x hex payload")
    return bytes.fromhex(hex_payload[2:])


def decode_u64f64(hex_payload: str) -> float:
    """Decode a SCALE U64F64 storage payload (16 bytes little-endian,
    value = raw / 2^64). Raises ValueError on any malformed input."""
    data = _payload_bytes(hex_payload)
    if len(data) != 16:
        raise ValueError("expected 16 bytes, got %d" % len(data))
    return int.from_bytes(data, "little") / float(2 ** 64)


def decode_u16(hex_payload: str) -> int:
    """Decode a SCALE u16 storage payload (2 bytes little-endian).
    Raises ValueError on any malformed input. Deliberately NOT
    interchangeable with decode_u64f64: a fixed-point payload is 16 bytes
    and fails the length check loudly rather than decoding to nonsense."""
    data = _payload_bytes(hex_payload)
    if len(data) != 2:
        raise ValueError("expected 2 bytes, got %d" % len(data))
    return int.from_bytes(data, "little")


def decode_bool(hex_payload: str) -> bool:
    """Decode a SCALE bool storage payload (1 byte, 0x00 or 0x01).
    A correct-length byte that is neither encoding is rejected — length
    checking alone would pass it."""
    data = _payload_bytes(hex_payload)
    if len(data) != 1:
        raise ValueError("expected 1 byte, got %d" % len(data))
    if data[0] not in (0, 1):
        raise ValueError("not a SCALE bool: 0x%02x" % data[0])
    return data[0] == 1


# Codec is a property of the storage item, never inferred from the payload:
# a length-based guess is unambiguous today and silently wrong for the first
# item that shares a length with another codec.
_CODECS = {"u64f64": decode_u64f64, "u16": decode_u16, "bool": decode_bool}


def decode_by_codec(codec: str, hex_payload: str) -> Any:
    """Decode a storage payload with the item's declared codec."""
    decoder = _CODECS.get(codec)
    if decoder is None:
        raise ValueError("unknown codec %r" % codec)
    return decoder(hex_payload)


# ---------------------------------------------------------------------------
# Storage-key derivation (change: mining-triage)
#
# The gate poll reads plain items on PINNED keys. A netuid-keyed map cannot be
# pinned per subnet at 129 subnets x 4 items, so the prefix is derived. That
# needs twox128, which needs xxh64, which is not installed on the device — so
# it is implemented here and SELF-TESTED against the three gate keys that were
# verified against live Finney on 2026-07-28. A derivation that reproduces all
# three is correct; one that does not must block every derived read, because a
# wrong prefix returns an empty key set that is indistinguishable from a map
# that is genuinely empty.
# ---------------------------------------------------------------------------

SUBTENSOR_PALLET = "SubtensorModule"

_XXH_M = (1 << 64) - 1
_XXH_P1 = 11400714785074694791
_XXH_P2 = 14029467366897019727
_XXH_P3 = 1609587929392839161
_XXH_P4 = 9650029242287828579
_XXH_P5 = 2870177450012600261


def _xxh_rotl(value: int, bits: int) -> int:
    return ((value << bits) | (value >> (64 - bits))) & _XXH_M


def _xxh_round(acc: int, chunk: int) -> int:
    acc = (acc + chunk * _XXH_P2) & _XXH_M
    return (_xxh_rotl(acc, 31) * _XXH_P1) & _XXH_M


def _xxh_merge(acc: int, value: int) -> int:
    acc ^= _xxh_round(0, value)
    return (acc * _XXH_P1 + _XXH_P4) & _XXH_M


def xxh64(data: bytes, seed: int = 0) -> int:
    """XXH64 over `data`. Substrate's twox hashers are built from this."""
    length = len(data)
    index = 0
    if length >= 32:
        v1 = (seed + _XXH_P1 + _XXH_P2) & _XXH_M
        v2 = (seed + _XXH_P2) & _XXH_M
        v3 = seed & _XXH_M
        v4 = (seed - _XXH_P1) & _XXH_M
        while index + 32 <= length:
            v1 = _xxh_round(v1, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
            v2 = _xxh_round(v2, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
            v3 = _xxh_round(v3, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
            v4 = _xxh_round(v4, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
        acc = (_xxh_rotl(v1, 1) + _xxh_rotl(v2, 7)
               + _xxh_rotl(v3, 12) + _xxh_rotl(v4, 18)) & _XXH_M
        for value in (v1, v2, v3, v4):
            acc = _xxh_merge(acc, value)
    else:
        acc = (seed + _XXH_P5) & _XXH_M

    acc = (acc + length) & _XXH_M
    while index + 8 <= length:
        acc ^= _xxh_round(0, int.from_bytes(data[index:index + 8], "little"))
        acc = (_xxh_rotl(acc, 27) * _XXH_P1 + _XXH_P4) & _XXH_M
        index += 8
    if index + 4 <= length:
        acc ^= (int.from_bytes(data[index:index + 4], "little")
                * _XXH_P1) & _XXH_M
        acc = (_xxh_rotl(acc, 23) * _XXH_P2 + _XXH_P3) & _XXH_M
        index += 4
    while index < length:
        acc ^= (data[index] * _XXH_P5) & _XXH_M
        acc = (_xxh_rotl(acc, 11) * _XXH_P1) & _XXH_M
        index += 1

    acc ^= acc >> 33
    acc = (acc * _XXH_P2) & _XXH_M
    acc ^= acc >> 29
    acc = (acc * _XXH_P3) & _XXH_M
    acc ^= acc >> 32
    return acc


def twox128(name: str) -> bytes:
    """Substrate twox128: xxh64 at seeds 0 and 1, each little-endian."""
    raw = name.encode("utf-8")
    return (xxh64(raw, 0).to_bytes(8, "little")
            + xxh64(raw, 1).to_bytes(8, "little"))


# Every storage item Atlas reads (change: runtime-upgrade-pipeline). The
# probe (atlas_probe.py) checks each entry against live runtime metadata, so
# a renamed or removed item fails loudly instead of reading as a default.
# Value types are the metadata names that scale_meta.type_name resolves:
# FixedU128<U64> is U64F64 and FixedU128<U32> is U96F32.
ChainRead = collections.namedtuple("ChainRead",
                                   "pallet item hashers value_type")

CHAIN_READS: Tuple[ChainRead, ...] = tuple(
    ChainRead(SUBTENSOR_PALLET, item, hashers, value_type)
    for item, hashers, value_type in (
        ("EmissionGateBar", (), "FixedU128<U64>"),
        ("EmissionBarQuantile", (), "FixedU128<U64>"),
        ("EmissionGateExponent", (), "FixedU128<U64>"),
        ("EmissionBarRank", (), "u16"),
        ("BasketConcentrationCap", (), "u16"),
        ("BasketTradingEnabled", (), "bool"),
        ("BasketClaimRowDustCapTao", (), "u64"),
        ("BasketClaimRowDustBps", (), "u16"),
        ("BasketClaimSliceDustTao", (), "u64"),
        # Subnet registration rules (change: registration-knob-watch).
        # Root changed the first two on 2026-10-14 with no runtime upgrade.
        ("NetworkImmunityPeriod", (), "u64"),
        ("NetworkLockReductionInterval", (), "u64"),
        ("NetworkRateLimit", (), "u64"),
        # Root raised it 128 -> 160 on 2026-11-23 with no runtime upgrade.
        ("SubnetLimit", (), "u16"),
        # Plain values the corpus states as live (audit WP13): conviction
        # rates, childkey rules and the commit-reveal version. Types and
        # defaults confirmed against live metadata at spec 486, block
        # 9434728.
        ("MaturityRate", (), "u64"),
        ("UnlockRate", (), "u64"),
        ("StakeThreshold", (), "u64"),
        ("PendingChildKeyCooldown", (), "u64"),
        ("MaxChildkeyTake", (), "PerU16"),
        ("MinChildkeyTake", (), "PerU16"),
        ("TxChildkeyTakeRateLimit", (), "u64"),
        ("CKBurn", (), "u64"),
        ("CommitRevealWeightsVersion", (), "u16"),
        ("SubnetworkN", ("identity",), "u16"),
        ("Incentive", ("identity",), "Vec<PerU16>"),
        ("MinerBurned", ("identity",), "FixedU128<U32>"),
        ("CollateralLockShare", ("identity",), "u16"),
        ("SubnetIdentitiesV3", ("blake2_128concat",), "SubnetIdentityV3"),
        ("SubnetEmissionEnabled", ("identity",), "bool"),
        # Mining screen chain snapshot (change: mining-board-accuracy).
        # Hashers and value types confirmed against live metadata at spec
        # 470, block 9142816. Balances are raw u64 in rao (1e9 per unit).
        ("SubnetAlphaOutEmission", ("identity",), "AlphaBalance"),
        ("SubnetOwnerCut", (), "u16"),
        ("OwnerCutEnabled", ("identity",), "bool"),
        ("MechanismCountCurrent", ("twox64concat",), "MechId"),
        ("MechanismEmissionSplit", ("twox64concat",), "Vec<u16>"),
        ("SubnetOwner", ("identity",), "AccountId32"),
        ("SubnetOwnerHotkey", ("identity",), "AccountId32"),
        ("OwnedHotkeys", ("blake2_128concat",), "Vec<AccountId32>"),
        ("Uids", ("identity", "blake2_128concat"), "u16"),
        ("SubnetTAO", ("identity",), "TaoBalance"),
        ("SubnetAlphaIn", ("identity",), "AlphaBalance"),
        ("SubnetAlphaOut", ("identity",), "AlphaBalance"),
        ("SubnetProtocolAlpha", ("identity",), "AlphaBalance"),
        ("Burn", ("identity",), "TaoBalance"),
        ("ImmunityPeriod", ("identity",), "u16"),
        ("MaxAllowedUids", ("identity",), "u16"),
        # Subnet hyperparameters for live_hyperparams (change:
        # livedata-metagraphed-gaps). Declarations read from the subtensor
        # source at spec 487, unchanged since 486.
        ("Tempo", ("identity",), "u16"),
        ("Kappa", ("identity",), "u16"),
        ("Rho", ("identity",), "u16"),
        ("MinAllowedWeights", ("identity",), "u16"),
        ("MaxWeightsLimit", ("identity",), "u16"),
        ("WeightsSetRateLimit", ("identity",), "u64"),
        ("ActivityCutoff", ("identity",), "u16"),
        ("AdjustmentInterval", ("identity",), "u16"),
        ("AdjustmentAlpha", ("identity",), "u64"),
        ("MinBurn", ("identity",), "TaoBalance"),
        ("MaxBurn", ("identity",), "TaoBalance"),
        ("MinDifficulty", ("identity",), "u64"),
        ("MaxDifficulty", ("identity",), "u64"),
        ("Difficulty", ("identity",), "u64"),
        ("BondsMovingAverage", ("identity",), "u64"),
        ("BondsPenalty", ("identity",), "u16"),
        ("CommitRevealWeightsEnabled", ("identity",), "bool"),
        ("RevealPeriodEpochs", ("twox64concat",), "u64"),
        ("LiquidAlphaOn", ("blake2_128concat",), "bool"),
        ("Yuma3On", ("blake2_128concat",), "bool"),
        ("WeightsVersionKey", ("identity",), "u64"),
        ("MaxAllowedValidators", ("identity",), "u16"),
        ("TargetRegistrationsPerInterval", ("identity",), "u16"),
        ("NetworkRegistrationAllowed", ("identity",), "bool"),
        ("NetworkPowRegistrationAllowed", ("identity",), "bool"),
        ("ServingRateLimit", ("identity",), "u64"),
        ("TransferToggle", ("identity",), "bool"),
        ("AlphaSigmoidSteepness", ("identity",), "i16"),
        ("MinAllowedUids", ("identity",), "u16"),
        # Miner-activity and consensus context for the mining screen
        # (change: mining-economics-model). Hashers, value types and
        # defaults read from live metadata at spec 486, block 9423151.
        ("SubnetEpochConsensus", ("identity",), "EpochConsensus"),
        ("NullPruningTarget", ("identity",), "u16"),
        ("ValidatorPermit", ("identity",), "Vec<bool>"),
        ("LastUpdate", ("identity",), "Vec<u64>"),
        ("Weights", ("identity", "identity"), "Vec<(u16, u16)>"),
        ("BlockAtRegistration", ("identity", "identity"), "u64"),
        ("Axons", ("identity", "blake2_128concat"), "AxonInfo"),
        # Registration block per netuid, the occupant key for signal price
        # vectors (change: signal-statistics-ties). Identity hasher, u64,
        # ValueQuery default 0; read from live metadata at spec 486, block
        # 9423920. Netuid 0 (root) has no entry and reads as block 0.
        ("NetworkRegisteredAt", ("identity",), "u64"),
        # Gate demand-share inputs and the chain's emit-to filters (change:
        # live-data-correctness), per subtensor v486 get_subnets_to_emit_to
        # and get_shares. Identity hasher; value types and defaults read
        # from live metadata at spec 486, block 9430842. An unset moving
        # price is zero; an unset subtoken flag is false; the first-emission
        # block is only checked for presence.
        ("SubnetMovingPrice", ("identity",), "FixedI128<U32>"),
        ("FirstEmissionBlockNumber", ("identity",), "u64"),
        ("SubtokenEnabled", ("identity",), "bool"),
    )) + (
        # Balancer is a struct with one Perquintill field, the quote weight.
        ChainRead("Swap", "SwapBalancer", ("twox64concat",), "Balancer"),
    )

# The runtime default of every chain read whose unset value Atlas
# substitutes (change: upgrade-sandbox-scope), as SCALE bytes in hex, read
# from live metadata at spec 486, finalized block 9421838. The probe checks
# each against the live metadata default, so a runtime that moves a default
# fails loudly. Every code constant and configured default for these items
# must equal this table (livedata/tests/test_chain_reads.py).
EXPECTED_DEFAULTS: Dict[Tuple[str, str], str] = {
    (SUBTENSOR_PALLET, "EmissionBarQuantile"):
        "00285c8fc2f5289c0000000000000000",  # 0.61, U64F64
    (SUBTENSOR_PALLET, "EmissionGateExponent"):
        "00000000000000000300000000000000",  # 3.0, U64F64
    (SUBTENSOR_PALLET, "EmissionBarRank"): "2000",  # 32
    (SUBTENSOR_PALLET, "BasketConcentrationCap"): "0010",  # 4096
    (SUBTENSOR_PALLET, "BasketTradingEnabled"): "00",  # false
    (SUBTENSOR_PALLET, "NetworkImmunityPeriod"): "80c6130000000000",
    (SUBTENSOR_PALLET, "NetworkLockReductionInterval"): "c089010000000000",
    (SUBTENSOR_PALLET, "NetworkRateLimit"): "201c000000000000",  # 7200
    (SUBTENSOR_PALLET, "SubnetLimit"): "8000",  # 128
    (SUBTENSOR_PALLET, "MaturityRate"): "d2430e0000000000",  # 934866
    (SUBTENSOR_PALLET, "UnlockRate"): "d2430e0000000000",  # 934866
    (SUBTENSOR_PALLET, "StakeThreshold"): "0000000000000000",  # 0
    (SUBTENSOR_PALLET, "PendingChildKeyCooldown"): "201c000000000000",  # 7200
    (SUBTENSOR_PALLET, "MaxChildkeyTake"): "142e",  # 11796 (18%)
    (SUBTENSOR_PALLET, "MinChildkeyTake"): "0000",  # 0
    (SUBTENSOR_PALLET, "TxChildkeyTakeRateLimit"): "c04b030000000000",  # 216000
    (SUBTENSOR_PALLET, "CKBurn"): "0000000000000000",  # 0
    (SUBTENSOR_PALLET, "CommitRevealWeightsVersion"): "0400",  # 4
    (SUBTENSOR_PALLET, "CollateralLockShare"): "0000",  # 0
    (SUBTENSOR_PALLET, "SubnetEmissionEnabled"): "01",  # true
    (SUBTENSOR_PALLET, "SubnetOwnerCut"): "142e",  # 11796
    (SUBTENSOR_PALLET, "SubnetOwner"): "00" * 32,  # the all-zero account
    # Mining context (change: mining-economics-model), spec 486, block
    # 9423151. An unset consensus entry is Yuma; an unset vector is empty.
    (SUBTENSOR_PALLET, "SubnetEpochConsensus"): "00",  # Yuma
    (SUBTENSOR_PALLET, "ValidatorPermit"): "00",  # empty Vec<bool>
    (SUBTENSOR_PALLET, "LastUpdate"): "00",  # empty Vec<u64>
    (SUBTENSOR_PALLET, "Weights"): "00",  # empty Vec<(u16, u16)>
    # Signal registration key (change: signal-statistics-ties), spec 486,
    # block 9423920. An unset entry is block 0.
    (SUBTENSOR_PALLET, "NetworkRegisteredAt"): "00" * 8,
    # Gate share inputs (change: live-data-correctness), spec 486, block
    # 9430842.
    (SUBTENSOR_PALLET, "SubnetMovingPrice"): "00" * 16,  # 0.0, I96F32
    (SUBTENSOR_PALLET, "SubtokenEnabled"): "00",  # false
}


def expected_default(item: str, pallet: str = "") -> bytes:
    """The declared runtime default of one chain read, as SCALE bytes."""
    return bytes.fromhex(EXPECTED_DEFAULTS[(pallet or SUBTENSOR_PALLET,
                                            item)])


_DECLARED_READS = {(read.pallet, read.item) for read in CHAIN_READS}
_READ_BY_ITEM = {(read.pallet, read.item): read for read in CHAIN_READS}
# Item names are unique across the declared pallets, so the map reader can
# find an item's pallet from its name alone.
_ITEM_PALLET = {read.item: read.pallet for read in CHAIN_READS}


def storage_prefix(pallet: str, item: str) -> str:
    """Hex prefix for every entry of a storage item. Refuses an item that
    CHAIN_READS does not declare, so no read escapes the probe."""
    if (pallet, item) not in _DECLARED_READS:
        raise FatalLiveError("storage item %s.%s is not declared in "
                             "CHAIN_READS" % (pallet, item))
    return "0x" + (twox128(pallet) + twox128(item)).hex()


def storage_key_identity_u16(pallet: str, item: str, netuid: int) -> str:
    """Storage key for a netuid-keyed map using the Identity hasher: the key
    tail is the raw u16, with no twox64 concat. Confirmed by enumerating each
    prefix and observing 2-byte tails; an assumed twox64-concat layout returns
    null for every netuid and looks exactly like an empty map."""
    return storage_prefix(pallet, item) + int(netuid).to_bytes(
        2, "little").hex()


def storage_key_blake2_concat_u16(pallet: str, item: str,
                                  netuid: int) -> str:
    """Storage key for a netuid-keyed map using Blake2_128Concat: a 16-byte
    blake2b digest of the encoded key, then the raw u16. `SubnetIdentitiesV3`
    uses this while the mining maps on the same pallet use Identity, so the
    hasher is a property of the item and is never assumed."""
    raw = int(netuid).to_bytes(2, "little")
    return (storage_prefix(pallet, item)
            + hashlib.blake2b(raw, digest_size=16).digest().hex() + raw.hex())


# Hashers a netuid-keyed WATCHED item may declare (change: network-drift-452).
# The hasher is a property of the item, never assumed: `SubnetIdentitiesV3`
# is Blake2_128Concat while the mining maps on the same pallet are Identity.
WATCH_HASHERS = {
    "identity": storage_key_identity_u16,
    "blake2_128concat": storage_key_blake2_concat_u16,
}


_KEY_HASHERS = {
    "identity": lambda raw: raw,
    "blake2_128concat": lambda raw: (
        hashlib.blake2b(raw, digest_size=16).digest() + raw),
    "twox64concat": lambda raw: xxh64(raw, 0).to_bytes(8, "little") + raw,
}


def storage_key(pallet: str, item: str, *keys: bytes) -> str:
    """Full storage key of one map entry, built from the item's DECLARED
    hashers in CHAIN_READS. Each element of `keys` is one SCALE-encoded key
    (a u16 netuid, a 32-byte account). A key count that does not match the
    declared hashers is refused rather than guessed at."""
    read = _READ_BY_ITEM.get((pallet, item))
    if read is None:
        raise FatalLiveError("storage item %s.%s is not declared in "
                             "CHAIN_READS" % (pallet, item))
    if len(keys) != len(read.hashers):
        raise FatalLiveError("%s.%s takes %d key(s), got %d"
                             % (pallet, item, len(read.hashers), len(keys)))
    return storage_prefix(pallet, item) + "".join(
        _KEY_HASHERS[hasher](key).hex()
        for hasher, key in zip(read.hashers, keys))


def derived_watch_key(spec: Dict[str, Any]) -> Optional[str]:
    """Derive the storage key of a netuid-keyed watched item from its
    declared hasher and netuid. Returns None for a plain pinned item (no
    `hasher`). The caller compares the result to the item's pinned `key`;
    a mismatch blocks the read, because a wrong key returns null and null
    is indistinguishable from an unset default."""
    hasher = spec.get("hasher")
    if not hasher:
        return None
    derive = WATCH_HASHERS.get(hasher)
    if derive is None:
        raise FatalLiveError("chain_params item %r declares unknown hasher %r"
                             % (spec.get("item"), hasher))
    netuid = spec.get("netuid")
    if not isinstance(netuid, int) or isinstance(netuid, bool):
        raise FatalLiveError("chain_params item %r declares hasher %r but "
                             "no integer netuid" % (spec.get("item"), hasher))
    return derive(SUBTENSOR_PALLET, str(spec.get("item")), netuid)


def verify_key_derivation(config: Dict[str, Any]) -> Dict[str, str]:
    """Self-test the derivation against the pinned, live-verified gate keys.
    Raises FatalLiveError on any mismatch so no derived-key read is attempted.
    Free: the pinned keys are already in config and cost no network call."""
    pinned = ((config.get("gate_signal") or {}).get("storage_keys") or {})
    if not pinned:
        raise FatalLiveError("no pinned storage keys to self-test against")
    checked: Dict[str, str] = {}
    for item, expected in sorted(pinned.items()):
        derived = storage_prefix(SUBTENSOR_PALLET, item)
        if derived != expected:
            raise FatalLiveError(
                "storage-key derivation self-test failed for %s: derived %s "
                "does not match the pinned live-verified key" % (item,
                                                                 derived))
        checked[item] = derived
    return checked


def decode_u96f32(hex_payload: str) -> float:
    """Decode a SCALE U96F32 storage payload (16 bytes little-endian,
    value = raw / 2^32). The scale is the whole point: reading a U96F32 at
    2^64 returns 0.0 for every realistic value, which looks like a clean
    result rather than an error."""
    data = _payload_bytes(hex_payload)
    if len(data) != 16:
        raise ValueError("expected 16 bytes, got %d" % len(data))
    return int.from_bytes(data, "little") / float(2 ** 32)


def decode_i96f32(hex_payload: str) -> float:
    """Decode a SCALE I96F32 storage payload (16 bytes little-endian,
    two's complement, value = raw / 2^32), the type of SubnetMovingPrice."""
    data = _payload_bytes(hex_payload)
    if len(data) != 16:
        raise ValueError("expected 16 bytes, got %d" % len(data))
    return int.from_bytes(data, "little", signed=True) / float(2 ** 32)


def _decode_compact(data: bytes, offset: int = 0) -> Tuple[int, int]:
    """SCALE compact integer. Returns (value, bytes_consumed)."""
    if offset >= len(data):
        raise ValueError("compact prefix past end of payload")
    flag = data[offset] & 0b11
    if flag == 0:
        return data[offset] >> 2, 1
    if flag == 1:
        if offset + 2 > len(data):
            raise ValueError("truncated two-byte compact")
        return int.from_bytes(data[offset:offset + 2], "little") >> 2, 2
    if flag == 2:
        if offset + 4 > len(data):
            raise ValueError("truncated four-byte compact")
        return int.from_bytes(data[offset:offset + 4], "little") >> 2, 4
    width = (data[offset] >> 2) + 4
    if offset + 1 + width > len(data):
        raise ValueError("truncated big-integer compact")
    return int.from_bytes(data[offset + 1:offset + 1 + width], "little"), \
        1 + width


def decode_vec_u16(hex_payload: str) -> List[int]:
    """Decode a SCALE Vec<u16>: compact length prefix then that many
    little-endian u16 values. A 256-element vector needs the two-byte compact
    form, so all encoded forms must round-trip."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    expected = offset + 2 * count
    if len(data) != expected:
        raise ValueError("Vec<u16> length mismatch: prefix says %d values "
                         "(%d bytes) but payload is %d bytes"
                         % (count, expected, len(data)))
    return [int.from_bytes(data[offset + 2 * i:offset + 2 * i + 2], "little")
            for i in range(count)]


def decode_identity_name(hex_payload: str) -> str:
    """Decode the LEADING `subnet_name: Vec<u8>` field of a SubnetIdentityV3.

    The struct carries further fields (repo, contact, url, description and
    so on); only the first is read, because only the first is the name and
    the trailing layout is free to grow without breaking this decode. The
    name is operator-written free text: it is data, never an instruction,
    and it is decoded with replacement rather than raising, so one subnet's
    malformed bytes cannot blind the whole map read.
    """
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if offset + count > len(data):
        raise ValueError("subnet_name length prefix says %d bytes but only "
                         "%d remain" % (count, len(data) - offset))
    return data[offset:offset + count].decode("utf-8", "replace")


def decode_u8(hex_payload: str) -> int:
    """Decode a SCALE u8 (`MechId`)."""
    data = _payload_bytes(hex_payload)
    if len(data) != 1:
        raise ValueError("expected 1 byte, got %d" % len(data))
    return data[0]


def decode_account_id(hex_payload: str) -> str:
    """Decode an AccountId32 to its 0x hex form. Kept as hex, not SS58: it
    is a key for further reads, never shown as an address."""
    data = _payload_bytes(hex_payload)
    if len(data) != 32:
        raise ValueError("expected 32 bytes, got %d" % len(data))
    return "0x" + data.hex()


def decode_vec_account_id(hex_payload: str) -> List[str]:
    """Decode a SCALE Vec<AccountId32>: compact length, then 32 bytes each."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    expected = offset + 32 * count
    if len(data) != expected:
        raise ValueError("Vec<AccountId32> length mismatch: prefix says %d "
                         "accounts (%d bytes) but payload is %d bytes"
                         % (count, expected, len(data)))
    return ["0x" + data[offset + 32 * i:offset + 32 * (i + 1)].hex()
            for i in range(count)]


PERQUINTILL_ONE = 10 ** 18


def decode_perquintill(hex_payload: str) -> float:
    """Decode a Perquintill (u64 over 1e18) to a 0..1 fraction. Also the
    whole of a swap `Balancer`, whose only field is its quote weight."""
    data = _payload_bytes(hex_payload)
    if len(data) != 8:
        raise ValueError("expected 8 bytes, got %d" % len(data))
    raw = int.from_bytes(data, "little")
    if raw > PERQUINTILL_ONE:
        raise ValueError("Perquintill %d exceeds one" % raw)
    return raw / float(PERQUINTILL_ONE)


_CODECS["u96f32"] = decode_u96f32
_CODECS["i96f32"] = decode_i96f32
_CODECS["vec_u16"] = decode_vec_u16
_CODECS["identity_name"] = decode_identity_name
_CODECS["u8"] = decode_u8
_CODECS["account_id"] = decode_account_id
_CODECS["vec_account_id"] = decode_vec_account_id
_CODECS["perquintill"] = decode_perquintill


# Epoch consensus variants by SCALE index (`EpochConsensus`, ps/lib.rs:559,
# spec 486). Any other index is refused, never read as Yuma.
EPOCH_CONSENSUS = {0: "Yuma", 1: "Null"}


def decode_epoch_consensus(hex_payload: str) -> str:
    """Decode the `EpochConsensus` enum to its variant name."""
    data = _payload_bytes(hex_payload)
    if len(data) != 1:
        raise ValueError("expected 1 byte, got %d" % len(data))
    if data[0] not in EPOCH_CONSENSUS:
        raise ValueError("unknown EpochConsensus index %d" % data[0])
    return EPOCH_CONSENSUS[data[0]]


def decode_vec_bool(hex_payload: str) -> List[bool]:
    """Decode a SCALE Vec<bool>. A byte other than 0 or 1 is refused."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if len(data) != offset + count:
        raise ValueError("Vec<bool> length mismatch: prefix says %d, "
                         "payload holds %d" % (count, len(data) - offset))
    body = data[offset:]
    if any(b > 1 for b in body):
        raise ValueError("Vec<bool> holds a byte other than 0 or 1")
    return [b == 1 for b in body]


def decode_vec_u64(hex_payload: str) -> List[int]:
    """Decode a SCALE Vec<u64>."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if len(data) != offset + 8 * count:
        raise ValueError("Vec<u64> length mismatch: prefix says %d values "
                         "but payload is %d bytes" % (count, len(data)))
    return [int.from_bytes(data[offset + 8 * i:offset + 8 * i + 8], "little")
            for i in range(count)]


def decode_vec_u16_pairs(hex_payload: str) -> List[Tuple[int, int]]:
    """Decode a SCALE Vec<(u16, u16)> (a weight row: target uid, weight)."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if len(data) != offset + 4 * count:
        raise ValueError("Vec<(u16, u16)> length mismatch: prefix says %d "
                         "pairs but payload is %d bytes" % (count, len(data)))
    out = []
    for i in range(count):
        at = offset + 4 * i
        out.append((int.from_bytes(data[at:at + 2], "little"),
                    int.from_bytes(data[at + 2:at + 4], "little")))
    return out


def decode_axon_block(hex_payload: str) -> int:
    """The serving block of an `AxonInfo`, its leading u64, and nothing
    else. The address, port and protocol that follow are never decoded,
    so they cannot be stored or returned."""
    data = _payload_bytes(hex_payload)
    if len(data) < 8:
        raise ValueError("AxonInfo shorter than its block field")
    return int.from_bytes(data[:8], "little")


_CODECS["epoch_consensus"] = decode_epoch_consensus
_CODECS["vec_bool"] = decode_vec_bool
_CODECS["vec_u64"] = decode_vec_u64
_CODECS["vec_u16_pairs"] = decode_vec_u16_pairs
_CODECS["axon_block"] = decode_axon_block


# Netuid-keyed maps the mining screen reads. Codec is a property of the item
# and is never inferred from payload length.
SUBNET_MAP_ITEMS: Dict[str, str] = {
    "SubnetworkN": "u16",
    "Incentive": "vec_u16",
    "MinerBurned": "u96f32",
    "CollateralLockShare": "u16",
    # The on-chain name. V2 and V1 both enumerate zero keys at finalized head
    # (verified 2026-08-12); V3 is the live item, 124 entries against 128
    # subnets, so an absent entry is a real state and not a read fault.
    "SubnetIdentitiesV3": "identity_name",
    # Pool-side emission switch (change: network-drift-455). A root-settable
    # bool: present entries are 0x01/0x00; an absent entry is ON, because
    # the runtime ValueQuery default is true (EXPECTED_DEFAULTS; Atlas
    # assumed false until 2026-11-03). Empty or short batches of
    # THIS item fail the item closed (see SUBNET_MAP_FAIL_EMPTY).
    "SubnetEmissionEnabled": "bool",
    # Mining chain snapshot (change: mining-board-accuracy). Every figure
    # the screen uses is read here at the same block.
    "SubnetAlphaOutEmission": "u64",
    "OwnerCutEnabled": "bool",
    "MechanismCountCurrent": "u8",
    "MechanismEmissionSplit": "vec_u16",
    "SubnetOwner": "account_id",
    "SubnetOwnerHotkey": "account_id",
    "SubnetTAO": "u64",
    "SubnetAlphaIn": "u64",
    "SubnetAlphaOut": "u64",
    "SubnetProtocolAlpha": "u64",
    "Burn": "u64",
    "ImmunityPeriod": "u16",
    "MaxAllowedUids": "u16",
    "SwapBalancer": "perquintill",
}

# A map known to be written every tempo. If the control comes back empty the
# read is not trusted: that is the signature of a wrong prefix, not of an
# empty chain.
SUBNET_MAP_CONTROL = "MinerBurned"

# Maps whose empty or short batch is a derivation fault, not a real
# all-absent state. An empty SubnetEmissionEnabled key set is
# indistinguishable from every subnet being off, so it must not seed 128
# "off" rows. CollateralLockShare is the opposite: it is dormant
# network-wide and an empty map is the documented default. The emission and
# pool reserves are written for every live subnet, so an empty batch of
# those would read as 128 subnets not emitting and unpriced.
SUBNET_MAP_FAIL_EMPTY = frozenset({"SubnetEmissionEnabled",
                                   "SubnetAlphaOutEmission", "SubnetTAO",
                                   "SubnetAlphaIn", "NetworkRegisteredAt"})

# Per-subnet maps that hold a key for every registered subnet ("all") or
# every non-root registered subnet ("non-root"), measured at spec 486, block
# 9430798 (change: live-data-correctness). For these a registered subnet
# with no key is a read failure, never the runtime default: an absent
# SubnetOwner would otherwise read as "the owner owns nothing". Every item
# not listed is sparse, and an absent key there is a real unset state.
SUBNET_MAP_COVERAGE: Dict[str, str] = {
    "SubnetworkN": "all",
    "Burn": "all",
    "ImmunityPeriod": "all",
    "MaxAllowedUids": "all",
    "NetworkRegistrationAllowed": "all",
    "SubnetTAO": "all",
    "SubnetAlphaIn": "all",
    "SubnetAlphaOut": "all",
    "SubnetOwner": "non-root",
    "SubnetOwnerHotkey": "non-root",
    "MinerBurned": "non-root",
    "SwapBalancer": "non-root",
}
# SubnetEmissionEnabled holds a key for every non-root subnet too, but stays
# sparse: the switch watch records an absent entry as its assumed default,
# distinct from a failed read (live-data spec, "An absent switch entry is
# off, not unread"), and SUBNET_MAP_FAIL_EMPTY already catches a lost batch.
UNIVERSE_ITEM = "SubnetworkN"
DENSE_MISSING = "absent from dense map"

# Maps keyed by NetUidStorageIndex = mecid * 4096 + netuid
# (`subnets/mechanism.rs:21-40`). Their values are returned keyed by
# (netuid, mecid), so a mechanism-1 vector is never mistaken for a netuid.
MECHANISM_INDEXED_ITEMS = frozenset({"Incentive", "LastUpdate"})
GLOBAL_MAX_SUBNET_COUNT = 4096

_KEYS_PAGE = 400
_QUERY_CHUNK = 256


def _netuid_from_tail(tail: bytes) -> int:
    """Recover the netuid from an enumerated map key tail, VERIFYING the
    layout rather than assuming one.

    Three layouts appear on this pallet, and which one an item uses is not
    guessable: the mining maps are Identity (bare u16), while
    `SubnetIdentitiesV3` is Blake2_128Concat (16-byte hash then the u16).
    Each concat form is confirmed by recomputing the hash of the recovered
    key, so a tail that merely happens to be the right length cannot pass.
    """
    if len(tail) == 2:
        return int.from_bytes(tail, "little")

    netuid_bytes = tail[-2:]
    hashed = tail[:-2]
    if len(hashed) == 8:
        expected = xxh64(netuid_bytes, 0).to_bytes(8, "little")
        layout = "twox64_concat"
    elif len(hashed) == 16:
        expected = hashlib.blake2b(netuid_bytes, digest_size=16).digest()
        layout = "blake2_128_concat"
    else:
        raise FatalLiveError(
            "unexpected map key layout: %d-byte tail is neither the 2-byte "
            "Identity netuid nor a recognised concat form" % len(tail))
    if hashed != expected:
        raise FatalLiveError(
            "map key tail looks like %s but the hash does not match the "
            "recovered netuid; refusing to guess at the layout" % layout)
    return int.from_bytes(netuid_bytes, "little")


def _enumerate_map_keys(rpc: Any, prefix: str,
                        block_hash: str) -> Tuple[List[str], List[int]]:
    """Page a map prefix to completion. Returns (keys, netuids), deriving the
    key layout from the observed tail and verifying it rather than guessing
    at a hasher."""
    prefix_len = len(bytes.fromhex(prefix[2:]))
    keys: List[str] = []
    start = prefix
    while True:
        page = rpc("state_getKeysPaged", [prefix, _KEYS_PAGE, start,
                                          block_hash])
        if not page.get("ok"):
            raise FatalLiveError(page.get("error") or "key enumeration failed")
        batch = page.get("result") or []
        if not batch:
            break
        keys.extend(batch)
        if len(batch) < _KEYS_PAGE:
            break
        start = batch[-1]

    netuids: List[int] = []
    for key in keys:
        netuids.append(_netuid_from_tail(bytes.fromhex(key[2:])[prefix_len:]))
    return keys, netuids


CHAIN_PROVIDER = "finney-rpc"
CHAIN_AUDIT_OPERATION = "chain_storage"
_CHAIN_AUDIT_PARAMS_CAP = 4000


class _RpcRecorder:
    """Wraps an rpc callable to note the endpoint that answered and the
    methods used, for the audit record. Values are never kept."""

    def __init__(self, rpc: Any) -> None:
        self.rpc = rpc
        self.endpoint: Optional[str] = None
        self.methods: List[str] = []

    def __call__(self, method: str, params: List[Any]) -> Dict[str, Any]:
        result = self.rpc(method, params)
        if method not in self.methods:
            self.methods.append(method)
        if isinstance(result, dict) and result.get("endpoint"):
            self.endpoint = result["endpoint"]
        return result


def _recorder(config: Dict[str, Any], rpc: Optional[Any]) -> _RpcRecorder:
    if isinstance(rpc, _RpcRecorder):
        return rpc
    return _RpcRecorder(rpc or (lambda method, params: _rpc_call(
        config, method, params)))


def audit_chain_read(connection: Optional[sqlite3.Connection],
                     recorder: _RpcRecorder, items: List[str],
                     requested: Dict[str, int], returned: Dict[str, int],
                     block_number: Optional[int], block_hash: Optional[str],
                     started: str, error: Optional[str] = None,
                     category: Optional[str] = None) -> None:
    """One audit record per chain read made for another component: the
    endpoint, methods, items, key counts and block. No storage value is
    retained. A read with no store to write to (the hourly switch watch) is
    live-data's own and is not audited here."""
    if connection is None:
        return
    audit_call(connection, CHAIN_PROVIDER, CHAIN_AUDIT_OPERATION,
               {"endpoint": recorder.endpoint, "methods": recorder.methods,
                "items": sorted(items), "keys_requested": requested,
                "keys_returned": returned, "block_number": block_number,
                "block_hash": block_hash},
               started, _utc_now(), None, None,
               "ok" if error is None else "failed", None,
               None if error is None else (category or "chain-read"),
               params_cap=_CHAIN_AUDIT_PARAMS_CAP)


def _map_slot(item: str, index: int) -> Any:
    """Netuid for a netuid-keyed map; (netuid, mecid) for a map keyed by
    NetUidStorageIndex."""
    if item in MECHANISM_INDEXED_ITEMS:
        return (index % GLOBAL_MAX_SUBNET_COUNT,
                index // GLOBAL_MAX_SUBNET_COUNT)
    return index


def read_subnet_maps(config: Dict[str, Any],
                     items: Optional[Dict[str, str]] = None,
                     rpc: Optional[Any] = None,
                     block: Optional[Tuple[str, Optional[int]]] = None,
                     connection: Optional[sqlite3.Connection] = None
                     ) -> Dict[str, Any]:
    """Read netuid-keyed subnet maps at ONE finalized block.

    Batched through `state_queryStorageAt` so a whole-network view is
    internally consistent: assembling it from per-key reads spread over a
    couple of minutes smears a moving chain across one reported snapshot.

    `block` pins the read to a (hash, number) the caller already holds, so
    several reads share one block. Maps keyed by mechanism index return
    values keyed by (netuid, mecid).

    Fail-closed: the key derivation is self-tested first, an empty control map
    invalidates the whole read, and a per-netuid decode failure is recorded
    against that netuid only. With a `connection`, every outcome, failures
    included, leaves one audit record.
    """
    items = items or SUBNET_MAP_ITEMS
    rpc = _recorder(config, rpc)
    started = _utc_now()
    requested: Dict[str, int] = {item: 0 for item in items}
    returned: Dict[str, int] = {item: 0 for item in items}
    block_hash: Optional[str] = block[0] if block else None
    block_number: Optional[int] = block[1] if block else None

    def failed(error: str, category: str) -> Dict[str, Any]:
        audit_chain_read(connection, rpc, list(items), requested, returned,
                         block_number, block_hash, started, error, category)
        return {"ok": False, "error": error}

    try:
        verify_key_derivation(config)
    except FatalLiveError as exc:
        return failed(redact(str(exc)), "key-derivation")

    if block_hash is None:
        head = rpc("chain_getFinalizedHead", [])
        if not head.get("ok") or not head.get("result"):
            return failed(head.get("error") or "no finalized head",
                          "transport")
        block_hash = head["result"]
        header = rpc("chain_getHeader", [block_hash])
        if header.get("ok") and isinstance(header.get("result"), dict):
            try:
                block_number = int(str(header["result"].get("number")), 16)
            except (TypeError, ValueError):
                block_number = None

    key_to_slot: Dict[str, Tuple[str, Any]] = {}
    all_keys: List[str] = []
    empty_items: List[str] = []
    try:
        for item in items:
            prefix = storage_prefix(_ITEM_PALLET.get(item, SUBTENSOR_PALLET),
                                    item)
            keys, netuids = _enumerate_map_keys(rpc, prefix, block_hash)
            requested[item] = len(keys)
            if not keys:
                empty_items.append(item)
            for key, index in zip(keys, netuids):
                key_to_slot[key] = (item, _map_slot(item, index))
                all_keys.append(key)
    except FatalLiveError as exc:
        return failed(redact(str(exc)), "key-layout")

    if SUBNET_MAP_CONTROL in items and SUBNET_MAP_CONTROL in empty_items:
        return failed("control map %s enumerated empty; treating the read "
                      "as a derivation or endpoint fault rather than an "
                      "empty chain" % SUBNET_MAP_CONTROL, "control-empty")

    # The registered-subnet universe for dense coverage, from the same
    # block. Enumerating keys is enough; no value is needed.
    universe: Optional[set] = None
    if any(item in SUBNET_MAP_COVERAGE for item in items):
        try:
            _, universe_netuids = _enumerate_map_keys(
                rpc, storage_prefix(SUBTENSOR_PALLET, UNIVERSE_ITEM),
                block_hash)
        except FatalLiveError as exc:
            return failed(redact(str(exc)), "key-layout")
        universe = set(universe_netuids)
        if not universe:
            return failed("%s enumerated empty; dense maps cannot be "
                          "checked" % UNIVERSE_ITEM, "control-empty")

    values: Dict[str, Dict[Any, Any]] = {item: {} for item in items}
    failures: Dict[str, Dict[Any, str]] = {item: {} for item in items}
    for start in range(0, len(all_keys), _QUERY_CHUNK):
        chunk = all_keys[start:start + _QUERY_CHUNK]
        read = rpc("state_queryStorageAt", [chunk, block_hash])
        if not read.get("ok"):
            return failed(read.get("error") or "batched read failed",
                          "transport")
        for block_changes in (read.get("result") or []):
            for key, raw in (block_changes.get("changes") or []):
                slot = key_to_slot.get(key)
                if slot is None:
                    continue
                item, netuid = slot
                returned[item] = returned.get(item, 0) + 1
                if raw is None:
                    continue  # unset key: absent, not a failure
                try:
                    values[item][netuid] = decode_by_codec(items[item], raw)
                except ValueError as exc:
                    failures[item][netuid] = str(exc)

    # Per-item fail-closed. A short batch (the query answered fewer keys
    # than were enumerated) is a truncated response for ANY item. An empty
    # batch fails only the maps that are never legitimately empty. The rest
    # of the read still stands.
    failed_items: Dict[str, str] = {}
    for item in items:
        if item in SUBNET_MAP_FAIL_EMPTY and requested.get(item, 0) == 0:
            failed_items[item] = "empty batch"
        elif returned.get(item, 0) < requested.get(item, 0):
            failed_items[item] = "short batch"
        if item in failed_items:
            values[item] = {}
            failures[item] = {}

    # Dense coverage: a registered subnet with no value is a per-netuid
    # failure, so no consumer substitutes the runtime default for it. This
    # also catches a truncated key enumeration, which lowers `requested`
    # with it and so cannot show up as a short batch.
    if universe is not None:
        for item in items:
            coverage = SUBNET_MAP_COVERAGE.get(item)
            if coverage is None or item in failed_items:
                continue
            expected = (universe if coverage == "all"
                        else universe - {ROOT_NETUID})
            for netuid in expected:
                if (netuid not in values[item]
                        and netuid not in failures[item]):
                    failures[item][netuid] = DENSE_MISSING

    audit_chain_read(connection, rpc, list(items), requested, returned,
                     block_number, block_hash, started)
    return {"ok": True,
            "block_hash": block_hash,
            "block_number": block_number,
            "values": values,
            "failures": {item: fails
                         for item, fails in failures.items() if fails},
            "empty_items": empty_items,
            "failed_items": failed_items}


REGISTRATION_ITEM = "NetworkRegisteredAt"


def read_registration_blocks(config: Dict[str, Any],
                             rpc: Optional[Any] = None,
                             connection: Optional[sqlite3.Connection] = None
                             ) -> Dict[str, Any]:
    """`NetworkRegisteredAt` for every netuid at one finalized block (change:
    signal-statistics-ties). Returns {ok, values: {netuid: block},
    block_number, block_hash} or {ok: False, error}.

    The block a netuid was last registered at is the occupant key: two price
    readings belong to one subnet only when they carry the same block. An
    absent entry is the runtime default, block 0 (the root network). An
    empty or short batch, or any decode failure, fails the whole read: a
    partial map would mark live subnets as never registered."""
    result = read_subnet_maps(config, {REGISTRATION_ITEM: "u64"}, rpc=rpc,
                              connection=connection)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error") or "read failed"}
    if REGISTRATION_ITEM in result.get("failed_items", {}):
        return {"ok": False, "error": "%s %s" % (
            REGISTRATION_ITEM, result["failed_items"][REGISTRATION_ITEM])}
    if result.get("failures"):
        return {"ok": False, "error": "%s decode failed for %d netuid(s)"
                % (REGISTRATION_ITEM,
                   len(result["failures"].get(REGISTRATION_ITEM, {})))}
    values = result["values"].get(REGISTRATION_ITEM) or {}
    return {"ok": True, "values": {int(n): int(b) for n, b in values.items()},
            "default_block": int.from_bytes(
                expected_default(REGISTRATION_ITEM), "little"),
            "block_number": result.get("block_number"),
            "block_hash": result.get("block_hash")}


def read_point_values(config: Dict[str, Any], item: str, codec: str,
                      keys: Dict[Any, str], block: Tuple[str, Optional[int]],
                      rpc: Optional[Any] = None,
                      connection: Optional[sqlite3.Connection] = None,
                      pallet: str = SUBTENSOR_PALLET) -> Dict[str, Any]:
    """Batched point reads of one item at a pinned block. `keys` maps a
    caller label to a full storage key (see `storage_key`). Returns
    {ok, values, failures, absent} keyed by label, or {ok: False, error}.
    One audit record per call, failures included."""
    rpc = _recorder(config, rpc)
    started = _utc_now()
    block_hash, block_number = block
    by_key = {key: label for label, key in keys.items()}
    returned = 0
    values: Dict[Any, Any] = {}
    failures: Dict[Any, str] = {}
    ordered = list(by_key)
    for start in range(0, len(ordered), _QUERY_CHUNK):
        chunk = ordered[start:start + _QUERY_CHUNK]
        read = rpc("state_queryStorageAt", [chunk, block_hash])
        if not read.get("ok"):
            error = read.get("error") or "batched point read failed"
            audit_chain_read(connection, rpc, [item], {item: len(keys)},
                             {item: returned}, block_number, block_hash,
                             started, error, "transport")
            return {"ok": False, "error": error}
        for block_changes in (read.get("result") or []):
            for key, raw in (block_changes.get("changes") or []):
                label = by_key.get(key)
                if label is None:
                    continue
                returned += 1
                if raw is None:
                    continue
                try:
                    values[label] = decode_by_codec(codec, raw)
                except ValueError as exc:
                    failures[label] = str(exc)
    audit_chain_read(connection, rpc, ["%s.%s" % (pallet, item)]
                     if pallet != SUBTENSOR_PALLET else [item],
                     {item: len(keys)}, {item: returned}, block_number,
                     block_hash, started)
    absent = [label for label in keys
              if label not in values and label not in failures]
    return {"ok": True, "values": values, "failures": failures,
            "absent": absent}


# Runtime default for an unset `SubnetOwner` (`DefaultSubnetOwner`,
# `ps/lib.rs:1038-1042`): the all-zero account. The runtime resolves owner
# hotkeys from it like any other coldkey, so this does too.
ZERO_ACCOUNT = "0x" + expected_default("SubnetOwner").hex()
# Per-coldkey cap on owned hotkeys. Observed maximum 25 at block 9142723.
OWNED_HOTKEYS_CAP = 256


def _read_failure_reason(item: str, failure: str) -> str:
    """Plain reason for a per-netuid map failure: a key missing from a dense
    map, or a value that did not decode."""
    if failure == DENSE_MISSING:
        return "%s %s" % (item, DENSE_MISSING)
    return "%s undecodable" % item


def resolve_owner_uids(config: Dict[str, Any], values: Dict[str, Any],
                       failures: Dict[str, Any], netuids: List[int],
                       block: Tuple[str, Optional[int]],
                       rpc: Optional[Any] = None,
                       connection: Optional[sqlite3.Connection] = None,
                       cap: int = OWNED_HOTKEYS_CAP) -> Dict[str, Any]:
    """Owner-controlled UIDs per subnet, resolved as the runtime does in
    `get_owner_hotkeys` (`run_coinbase.rs:659-689`): every hotkey owned by
    the subnet owner's coldkey that holds a UID, plus the owner hotkey when
    it holds one. All reads at the snapshot block.

    Returns {ok, owners: {netuid: {state, uids | reason}}} or
    {ok: False, error}. A coldkey over `cap` hotkeys, or any undecodable
    input, leaves that subnet's owner set `unread`: it is never truncated.
    """
    owner_values = values.get("SubnetOwner") or {}
    hotkey_values = values.get("SubnetOwnerHotkey") or {}
    owner_fail = failures.get("SubnetOwner") or {}
    hotkey_fail = failures.get("SubnetOwnerHotkey") or {}
    owners: Dict[int, Dict[str, Any]] = {}

    coldkey_of: Dict[int, str] = {}
    for netuid in netuids:
        if netuid in owner_fail:
            owners[netuid] = {"state": "unread",
                              "reason": _read_failure_reason(
                                  "SubnetOwner", owner_fail[netuid])}
        elif netuid in hotkey_fail:
            owners[netuid] = {"state": "unread",
                              "reason": _read_failure_reason(
                                  "SubnetOwnerHotkey", hotkey_fail[netuid])}
        else:
            coldkey_of[netuid] = owner_values.get(netuid, ZERO_ACCOUNT)

    coldkeys = sorted(set(coldkey_of.values()))
    owned = read_point_values(
        config, "OwnedHotkeys", "vec_account_id",
        {ck: storage_key(SUBTENSOR_PALLET, "OwnedHotkeys",
                         bytes.fromhex(ck[2:])) for ck in coldkeys},
        block, rpc=rpc, connection=connection)
    if not owned["ok"]:
        return {"ok": False, "error": owned["error"]}

    candidates: Dict[Tuple[int, str], str] = {}
    for netuid, coldkey in coldkey_of.items():
        if coldkey in owned["failures"]:
            owners[netuid] = {"state": "unread",
                              "reason": "OwnedHotkeys undecodable"}
            continue
        hotkeys = list(owned["values"].get(coldkey) or [])
        if len(hotkeys) > cap:
            owners[netuid] = {"state": "unread",
                              "reason": "owner coldkey owns %d hotkeys, over "
                                        "the cap of %d" % (len(hotkeys), cap)}
            continue
        owner_hotkey = hotkey_values.get(netuid)
        if owner_hotkey and owner_hotkey not in hotkeys:
            hotkeys.append(owner_hotkey)
        owners[netuid] = {"state": "ok", "uids": [],
                          "hotkeys": len(hotkeys)}
        for hotkey in hotkeys:
            candidates[(netuid, hotkey)] = storage_key(
                SUBTENSOR_PALLET, "Uids", int(netuid).to_bytes(2, "little"),
                bytes.fromhex(hotkey[2:]))

    uids = read_point_values(config, "Uids", "u16", candidates, block,
                             rpc=rpc, connection=connection)
    if not uids["ok"]:
        return {"ok": False, "error": uids["error"]}
    for (netuid, _hotkey), uid in uids["values"].items():
        if owners[netuid]["state"] == "ok":
            owners[netuid]["uids"].append(int(uid))
    for (netuid, _hotkey) in uids["failures"]:
        owners[netuid] = {"state": "unread", "reason": "Uids undecodable"}
    for entry in owners.values():
        if entry["state"] == "ok":
            entry["uids"] = sorted(set(entry["uids"]))
    return {"ok": True, "owners": owners}


# Default of the global `SubnetOwnerCut` when unset (`DefaultSubnetOwnerCut`,
# `ps/lib.rs:980`, the runtime's `InitialSubnetOwnerCut`), as a u16 fraction
# of 65535. The chain leaves it unset on Finney, so this value is live.
SUBNET_OWNER_CUT_DEFAULT = int.from_bytes(
    expected_default("SubnetOwnerCut"), "little")  # 11796


def read_mining_snapshot(config: Dict[str, Any], rpc: Optional[Any] = None,
                         connection: Optional[sqlite3.Connection] = None
                         ) -> Dict[str, Any]:
    """Every chain input of the mining screen at ONE finalized block: the
    subnet maps, the global owner cut, and the owner UID sets. Each read is
    audited against `connection`. Any read failing as a whole fails the
    snapshot, so no economics are built from a partial chain view."""
    rpc = _recorder(config, rpc)
    started = _utc_now()
    try:
        verify_key_derivation(config)
    except FatalLiveError as exc:
        error = redact(str(exc))
        audit_chain_read(connection, rpc, list(SUBNET_MAP_ITEMS), {}, {},
                         None, None, started, error, "key-derivation")
        return {"ok": False, "error": error}
    block_hash, block_number, error = _finalized_block(rpc)
    if error:
        audit_chain_read(connection, rpc, list(SUBNET_MAP_ITEMS), {}, {},
                         None, None, started, error, "transport")
        return {"ok": False, "error": error}
    block = (block_hash, block_number)

    maps = read_subnet_maps(config, rpc=rpc, block=block,
                            connection=connection)
    if not maps.get("ok"):
        return maps

    cut = read_point_values(
        config, "SubnetOwnerCut", "u16",
        {"cut": storage_key(SUBTENSOR_PALLET, "SubnetOwnerCut")}, block,
        rpc=rpc, connection=connection)
    if not cut["ok"]:
        return {"ok": False, "error": cut["error"]}
    if cut["failures"]:
        return {"ok": False,
                "error": "SubnetOwnerCut undecodable: %s"
                         % cut["failures"]["cut"]}

    netuids = sorted(n for n in maps["values"].get("SubnetworkN", {})
                     if n != ROOT_NETUID)
    owners = resolve_owner_uids(config, maps["values"],
                                maps.get("failures") or {}, netuids, block,
                                rpc=rpc, connection=connection)
    if not owners["ok"]:
        return {"ok": False, "error": owners["error"]}

    # Context, not economics: a failure here marks the context unread and
    # never fails the snapshot.
    context = read_mining_context(config, maps["values"], netuids, block,
                                  rpc=rpc, connection=connection)

    return dict(maps,
                owner_cut=cut["values"].get("cut", SUBNET_OWNER_CUT_DEFAULT),
                owner_cut_state="set" if "cut" in cut["values"]
                else "runtime-default",
                owners=owners["owners"], context=context)


# ---------------------------------------------------------------------------
# Mining context (change: mining-economics-model): consensus mode, pending
# pruning, validator permits and fresh weight rows, registration blocks and
# axon serving blocks, all at the snapshot block. Counts are derived by the
# mining screen; nothing here claims a UID is active or idle.
# ---------------------------------------------------------------------------

MINING_CONTEXT_MAP_ITEMS: Dict[str, str] = {
    "SubnetEpochConsensus": "epoch_consensus",
    "NullPruningTarget": "u16",
    "ValidatorPermit": "vec_bool",
    "LastUpdate": "vec_u64",
    "ActivityCutoff": "u16",
}
# Per-subnet bound on the UID-keyed point reads. Null capacity is 2500
# shared across mechanisms (spec 486); a larger registered count is refused
# for that subnet rather than read partially.
CONTEXT_UID_CAP = 4096


def _uid_key(item: str, index: int, uid: int) -> str:
    return storage_key(SUBTENSOR_PALLET, item,
                       int(index).to_bytes(2, "little"),
                       int(uid).to_bytes(2, "little"))


def _axon_netuid(tail: bytes) -> int:
    """Netuid of an `Axons` key tail: Identity u16, then Blake2_128Concat of
    a 32-byte hotkey. The hash is recomputed so a tail of the right length
    with the wrong layout cannot pass. The hotkey is not returned."""
    if len(tail) != 2 + 16 + 32:
        raise FatalLiveError("unexpected Axons key tail of %d bytes"
                             % len(tail))
    account = tail[18:]
    if hashlib.blake2b(account, digest_size=16).digest() != tail[2:18]:
        raise FatalLiveError("Axons key tail hash does not match its "
                             "account; refusing to guess at the layout")
    return int.from_bytes(tail[:2], "little")


def _read_axon_blocks(config: Dict[str, Any], rpc: Any,
                      block: Tuple[str, Optional[int]],
                      connection: Optional[sqlite3.Connection]
                      ) -> Dict[str, Any]:
    """Every axon's serving block, grouped by netuid. Enumerated once over
    the whole map; only the block field is decoded."""
    started = _utc_now()
    block_hash, block_number = block
    prefix = storage_prefix(SUBTENSOR_PALLET, "Axons")
    prefix_len = len(bytes.fromhex(prefix[2:]))
    keys: List[str] = []
    try:
        start = prefix
        while True:
            page = rpc("state_getKeysPaged", [prefix, _KEYS_PAGE, start,
                                              block_hash])
            if not page.get("ok"):
                raise FatalLiveError(page.get("error")
                                     or "key enumeration failed")
            batch = page.get("result") or []
            keys.extend(batch)
            if len(batch) < _KEYS_PAGE:
                break
            start = batch[-1]
        netuid_of = {key: _axon_netuid(bytes.fromhex(key[2:])[prefix_len:])
                     for key in keys}
    except FatalLiveError as exc:
        error = redact(str(exc))
        audit_chain_read(connection, rpc, ["Axons"], {"Axons": len(keys)},
                         {"Axons": 0}, block_number, block_hash, started,
                         error, "key-layout")
        return {"ok": False, "error": error}
    blocks: Dict[int, List[int]] = {}
    failures: Dict[int, int] = {}
    returned = 0
    for at in range(0, len(keys), _QUERY_CHUNK):
        chunk = keys[at:at + _QUERY_CHUNK]
        read = rpc("state_queryStorageAt", [chunk, block_hash])
        if not read.get("ok"):
            error = read.get("error") or "batched read failed"
            audit_chain_read(connection, rpc, ["Axons"],
                             {"Axons": len(keys)}, {"Axons": returned},
                             block_number, block_hash, started, error,
                             "transport")
            return {"ok": False, "error": error}
        for changes in read.get("result") or []:
            for key, raw in changes.get("changes") or []:
                netuid = netuid_of.get(key)
                if netuid is None:
                    continue
                returned += 1
                if raw is None:
                    continue
                try:
                    blocks.setdefault(netuid, []).append(
                        decode_axon_block(raw))
                except ValueError:
                    failures[netuid] = failures.get(netuid, 0) + 1
    audit_chain_read(connection, rpc, ["Axons"], {"Axons": len(keys)},
                     {"Axons": returned}, block_number, block_hash, started)
    return {"ok": True, "blocks": blocks, "failures": failures}


def read_mining_context(config: Dict[str, Any], values: Dict[str, Any],
                        netuids: List[int], block: Tuple[str, Optional[int]],
                        rpc: Optional[Any] = None,
                        connection: Optional[sqlite3.Connection] = None
                        ) -> Dict[str, Any]:
    """The mining screen's context at the snapshot block. Never raises and
    never fails the snapshot: each item that cannot be read is listed in
    `unread`, and a per-subnet decode failure is listed in `failures`.

    Returns {block_number, block_hash, maps, failures, unread, weights,
    registration, axons}. `weights` maps (netuid, mecid, uid) to the
    target UIDs that row weights above zero, for permit-holding UIDs only;
    `registration` maps netuid to the registration block of each UID below
    the registered count (None where unset or undecodable); `axons` maps
    netuid to the serving blocks of its axon entries."""
    rpc = _recorder(config, rpc)
    block_hash, block_number = block
    out: Dict[str, Any] = {"block_hash": block_hash,
                           "block_number": block_number, "maps": {},
                           "failures": {}, "unread": {}, "weights": {},
                           "registration": {}, "axons": {}}
    try:
        maps = read_subnet_maps(config, items=MINING_CONTEXT_MAP_ITEMS,
                                rpc=rpc, block=block, connection=connection)
    except FatalLiveError as exc:
        maps = {"ok": False, "error": redact(str(exc))}
    if not maps.get("ok"):
        for item in list(MINING_CONTEXT_MAP_ITEMS) + ["Weights"]:
            out["unread"][item] = maps.get("error") or "read failed"
    else:
        out["maps"] = maps["values"]
        out["failures"] = dict(maps.get("failures") or {})
        # A failed item (empty or short batch) comes back as an empty map;
        # without this it would read as every subnet at the runtime default.
        for item, reason in (maps.get("failed_items") or {}).items():
            out["unread"][item] = reason
        permits = maps["values"].get("ValidatorPermit") or {}
        permit_failures = (maps.get("failures") or {}).get(
            "ValidatorPermit") or {}
        counts = values.get("MechanismCountCurrent") or {}
        keys: Dict[Any, str] = {}
        for netuid in netuids:
            if netuid in permit_failures:
                continue
            holders = [uid for uid, ok in enumerate(permits.get(netuid, []))
                       if ok]
            for mecid in range(int(counts.get(netuid, 1) or 1)):
                index = mecid * GLOBAL_MAX_SUBNET_COUNT + netuid
                for uid in holders:
                    keys[(netuid, mecid, uid)] = _uid_key("Weights", index,
                                                          uid)
        try:
            rows = read_point_values(config, "Weights", "vec_u16_pairs",
                                     keys, block, rpc=rpc,
                                     connection=connection)
        except FatalLiveError as exc:
            rows = {"ok": False, "error": redact(str(exc))}
        if rows.get("ok"):
            for label, row in rows["values"].items():
                out["weights"][label] = sorted(uid for uid, w in row if w)
            for label in rows.get("absent") or []:
                out["weights"][label] = []
            out["failures"]["Weights"] = dict(rows.get("failures") or {})
        else:
            out["unread"]["Weights"] = rows.get("error") or "read failed"

    sizes = values.get("SubnetworkN") or {}
    keys = {}
    oversized = []
    for netuid in netuids:
        n = int(sizes.get(netuid) or 0)
        if n > CONTEXT_UID_CAP:
            oversized.append(netuid)
            continue
        for uid in range(n):
            keys[(netuid, uid)] = _uid_key("BlockAtRegistration", netuid,
                                           uid)
    try:
        reg = read_point_values(config, "BlockAtRegistration", "u64", keys,
                                block, rpc=rpc, connection=connection)
    except FatalLiveError as exc:
        reg = {"ok": False, "error": redact(str(exc))}
    if reg.get("ok"):
        bad = {label[0] for label in reg.get("failures") or {}}
        for netuid in netuids:
            if netuid in oversized:
                continue
            n = int(sizes.get(netuid) or 0)
            out["registration"][netuid] = [
                reg["values"].get((netuid, uid)) for uid in range(n)]
        out["failures"]["BlockAtRegistration"] = {
            netuid: "undecodable entry" for netuid in bad}
        for netuid in oversized:
            out["failures"]["BlockAtRegistration"][netuid] = (
                "registered count above the %d cap" % CONTEXT_UID_CAP)
    else:
        out["unread"]["BlockAtRegistration"] = (reg.get("error")
                                                or "read failed")

    try:
        axons = _read_axon_blocks(config, rpc, block, connection)
    except FatalLiveError as exc:
        axons = {"ok": False, "error": redact(str(exc))}
    if axons.get("ok"):
        out["axons"] = axons["blocks"]
        out["failures"]["Axons"] = {netuid: "%d undecodable" % count
                                    for netuid, count
                                    in axons["failures"].items()}
    else:
        out["unread"]["Axons"] = axons.get("error") or "read failed"
    return out


# The root netuid. Spec 469 retired `set_root_weights` and cleared
# `Weights[ROOT]`, so no root read remains (change: root-weight-drift).
ROOT_NETUID = 0


def resolve_crossing_eligibility(connection: sqlite3.Connection,
                                 config: Dict[str, Any],
                                 now: Optional[str] = None) -> Dict[str, int]:
    """Settle the eligibility of recorded crossings (change:
    rotation-signal-gate).

    A crossing cannot be known to be durable when it is recorded, so it is
    withheld until a configured window has passed without an opposing
    crossing for the same netuid. An opposing crossing inside the window
    marks BOTH permanently ineligible: at a rank-pinned bar the marginal
    subnet oscillates by construction, and an oscillation is a state for
    the standing briefing line, not a pair of pages.

    Eligibility is persisted, never recomputed on read, so a restart cannot
    resurrect a crossing that was already settled as reversed.
    """
    gcfg = config.get("gate_signal") or {}
    hours = float(gcfg.get("durability_window_hours") or 48)
    now = now or _utc_now()
    cutoff = (_parse_iso(now) - datetime.timedelta(hours=hours)).isoformat()
    counts = {"eligible": 0, "reversed": 0}

    pending = connection.execute(
        "SELECT id, netuid, direction, observed_at FROM gate_events "
        "WHERE eligibility = 'pending' ORDER BY id").fetchall()
    for event_id, netuid, direction, observed_at in pending:
        opposing = connection.execute(
            "SELECT id FROM gate_events WHERE netuid = ? AND id > ? "
            "AND direction != ? AND observed_at <= ? LIMIT 1",
            (netuid, event_id, direction,
             (_parse_iso(observed_at)
              + datetime.timedelta(hours=hours)).isoformat())).fetchone()
        if opposing is not None:
            connection.execute(
                "UPDATE gate_events SET eligibility = 'reversed', "
                "eligibility_at = ? WHERE id IN (?, ?)",
                (now, event_id, opposing[0]))
            counts["reversed"] += 1
            continue
        if observed_at <= cutoff:
            connection.execute(
                "UPDATE gate_events SET eligibility = 'eligible', "
                "eligibility_at = ? WHERE id = ?", (now, event_id))
            counts["eligible"] += 1
    connection.commit()
    return counts


def poll_gate_state(connection: sqlite3.Connection,
                    config: Dict[str, Any],
                    rpc: Optional[Any] = None) -> Dict[str, Any]:
    """Read theta/q/h at one finalized block and persist ONE gate_state
    observation. Fail-closed: transport failure or an out-of-bounds decode
    records a health event and persists nothing. Null semantics per the
    gate-crossing-signal spec: null q/h -> assumed per-runtime default;
    null/zero theta -> gate-inactive observation."""
    gcfg = config.get("gate_signal") or {}
    rpc = rpc or (lambda method, params: _rpc_call(config, method, params))
    keys = gcfg.get("storage_keys") or {}
    defaults = gcfg.get("assumed_defaults") or {}
    for item in _GATE_ITEMS:
        if item not in keys:
            raise FatalLiveError("gate_signal.storage_keys missing %r" % item)

    head = rpc("chain_getFinalizedHead", [])
    if not head.get("ok") or not head.get("result"):
        health_event(connection, GATE_PROVIDER, GATE_OPERATION,
                     "provider-failure",
                     head.get("error") or "no finalized head")
        return {"ok": False, "error": "finalized head unavailable"}
    block_hash = head["result"]
    endpoint = head.get("endpoint") or "unknown"

    header = rpc("chain_getHeader", [block_hash])
    block_number: Optional[int] = None
    if header.get("ok") and isinstance(header.get("result"), dict):
        try:
            block_number = int(str(header["result"].get("number")), 16)
        except (TypeError, ValueError):
            block_number = None

    raw: Dict[str, Optional[str]] = {}
    for item in _GATE_ITEMS:
        read = rpc("state_getStorage", [keys[item], block_hash])
        if not read.get("ok"):
            health_event(connection, GATE_PROVIDER, GATE_OPERATION,
                         "provider-failure",
                         read.get("error") or ("read failed: %s" % item))
            return {"ok": False, "error": "storage read failed: %s" % item}
        raw[item] = read.get("result")  # None == key unset on chain

    def _decode_or_default(item: str, low: float, high: float,
                           low_inclusive: bool,
                           codec: str = "u64f64") -> Tuple[Any, str]:
        value = raw[item]
        if value is None:
            default = defaults.get(item)
            if default is None:
                raise ValueError("%s unset on chain and no assumed "
                                 "default configured" % item)
            return (int(default) if codec == "u16" else float(default),
                    "assumed-default")
        decoded = decode_by_codec(codec, value)
        ok_low = decoded >= low if low_inclusive else decoded > low
        if not (ok_low and decoded <= high):
            raise ValueError("%s out of bounds: %r" % (item, decoded))
        return decoded, "explicit"

    try:
        theta_raw = raw["EmissionGateBar"]
        theta: Optional[float] = None
        if theta_raw is not None:
            theta = decode_u64f64(theta_raw)
            if not (0.0 <= theta < 1.0):
                raise ValueError("EmissionGateBar out of bounds: %r" % theta)
        q, q_provenance = _decode_or_default(
            "EmissionBarQuantile", 0.0, 1.0, low_inclusive=False)
        h, h_provenance = _decode_or_default(
            "EmissionGateExponent", 1.0, 8.0, low_inclusive=True)
        # Rank is u16, NOT fixed-point (spec 441, PR #3014). N > 0 pins theta
        # to the Nth-largest positive demand share and makes q inert.
        rank, rank_provenance = _decode_or_default(
            "EmissionBarRank", 0, 65535, low_inclusive=True, codec="u16")
    except ValueError as exc:
        health_event(connection, GATE_PROVIDER, GATE_OPERATION,
                     "validation-failure", str(exc))
        return {"ok": False, "error": "gate state failed validation"}

    gate_active = bool(theta and theta > 0.0)
    # The bar mode is a property of THIS observation: a crossing recorded
    # last week must stay interpretable with last week's mode. Derived from
    # the effective rank, including an assumed-default one.
    bar_mode = GATE_MODE_RANK if rank > 0 else GATE_MODE_QMASS
    previous = connection.execute(
        "SELECT theta FROM gate_state WHERE theta IS NOT NULL "
        "ORDER BY id DESC LIMIT 1").fetchone()
    prev_theta = previous[0] if previous else None
    connection.execute(
        "INSERT INTO gate_state (observed_at, block_hash, block_number, "
        "gate_active, theta, q, q_provenance, h, h_provenance, endpoint, "
        "rank, rank_provenance, bar_mode) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (_utc_now(), block_hash, block_number, int(gate_active),
         theta if gate_active else None, q, q_provenance, h, h_provenance,
         endpoint, rank, rank_provenance, bar_mode))
    connection.commit()
    # Bar parameters are handed to the chain-parameter watch rather than
    # re-read: one storage read per item, one durable history. This replaces
    # the ephemeral `params_changed` flag, which detected q/h moves but was
    # never persisted and never paged.
    return {"ok": True, "gate_active": gate_active, "theta": theta,
            "prev_theta": prev_theta,
            "q": q, "q_provenance": q_provenance,
            "h": h, "h_provenance": h_provenance,
            "rank": rank, "rank_provenance": rank_provenance,
            "bar_mode": bar_mode,
            "block_number": block_number, "block_hash": block_hash,
            "endpoint": endpoint,
            "bar_params": {
                "EmissionBarRank": (rank, rank_provenance),
                "EmissionBarQuantile": (q, q_provenance),
                "EmissionGateExponent": (h, h_provenance)}}


# ---------------------------------------------------------------------------
# Chain-parameter watch (change: network-drift-443). Discrete root-settable
# knobs whose flip changes network economics with no AdminUtils extrinsic
# trail. Bar parameters arrive already decoded from the gate poll (one read
# per item, one history); everything else is read here on its own pinned key.
# Deliberately NOT gated by the gate kill-switch: rolling back the gate
# signal must not silently stop watching the basket knobs.
# ---------------------------------------------------------------------------

PARAM_PROVIDER = "finney-rpc"
PARAM_OPERATION = "watch_chain_params"
PARAM_SOURCE_GATE = "gate-poll"
PARAM_SOURCE_SUBNET = "subnet-map"


def param_value_text(value: Any) -> str:
    """Canonical text form of a watched value, so persistence and equality
    are exact and stable across int/float/bool without float re-formatting
    surprises."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    raise ValueError("unsupported watched value type: %r" % type(value))


def _record_param(connection: sqlite3.Connection, item: str, value: Any,
                  provenance: str, block_number: Optional[int],
                  block_hash: Optional[str]) -> Optional[Dict[str, Any]]:
    """Persist one observation and return a transition dict when the VALUE
    changed against the last persisted observation. A first-ever observation
    seeds without a transition (nothing to differ from); a provenance-only
    change is recorded but is not a transition — governance pinning a knob
    to the value it already had by default changes nothing economically.
    Nor is a change between two assumed defaults: the chain wrote nothing on
    either side, so only Atlas's documented default moved (change:
    upgrade-sandbox-scope, when SubnetEmissionEnabled's became true)."""
    text = param_value_text(value)
    previous = connection.execute(
        "SELECT value, provenance FROM chain_params WHERE item = ? "
        "ORDER BY id DESC LIMIT 1", (item,)).fetchone()
    now = _utc_now()
    connection.execute(
        "INSERT INTO chain_params (item, value, provenance, observed_at, "
        "block_number, block_hash) VALUES (?, ?, ?, ?, ?, ?)",
        (item, text, provenance, now, block_number, block_hash))
    transition: Optional[Dict[str, Any]] = None
    assumed_both = (previous is not None and provenance == "assumed-default"
                    and previous[1] == "assumed-default")
    if previous is not None and previous[0] != text and not assumed_both:
        cursor = connection.execute(
            "INSERT INTO chain_param_events (item, prev_value, new_value, "
            "prev_provenance, new_provenance, observed_at, block_number) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item, previous[0], text, previous[1], provenance, now,
             block_number))
        transition = {"id": cursor.lastrowid, "item": item,
                      "prev_value": previous[0], "new_value": text,
                      "prev_provenance": previous[1],
                      "new_provenance": provenance}
    connection.commit()
    return transition


def run_chain_param_watch(connection: sqlite3.Connection,
                          config: Dict[str, Any],
                          rpc: Optional[Any] = None,
                          bar_params: Optional[Dict[str, Any]] = None,
                          block_hash: Optional[str] = None,
                          block_number: Optional[int] = None
                          ) -> Dict[str, Any]:
    """Observe every configured watched item and record value transitions.

    `bar_params` carries the gate poll's already-decoded {item: (value,
    provenance)}; when absent (gate disabled, or the poll failed closed)
    gate-sourced items are simply not observed this pass, which is honest
    rather than silent. Independently sourced items are read at the gate
    poll's block when one is supplied, otherwise at a head obtained here.
    One unreadable item never blinds the rest."""
    pcfg = config.get("chain_params") or {}
    if not pcfg.get("enabled"):
        return {"status": "disabled"}
    rpc = rpc or (lambda method, params: _rpc_call(config, method, params))
    items = list(pcfg.get("items") or [])
    gate_values = bar_params or {}

    independent = [i for i in items
                   if i.get("source") != PARAM_SOURCE_GATE]
    # Derived keys ride the same self-test as every other derived read: the
    # prefix derivation must reproduce the pinned gate keys before any item
    # that declares a hasher is read. A failed self-test blinds only those.
    if any(i.get("hasher") for i in independent):
        try:
            verify_key_derivation(config)
        except FatalLiveError as exc:
            health_event(connection, PARAM_PROVIDER, PARAM_OPERATION,
                         "validation-failure", str(exc))
            independent = [i for i in independent if not i.get("hasher")]
    if independent and block_hash is None:
        head = rpc("chain_getFinalizedHead", [])
        if not head.get("ok") or not head.get("result"):
            health_event(connection, PARAM_PROVIDER, PARAM_OPERATION,
                         "provider-failure",
                         head.get("error") or "no finalized head")
            independent = []
        else:
            block_hash = head["result"]
            header = rpc("chain_getHeader", [block_hash])
            if header.get("ok") and isinstance(header.get("result"), dict):
                try:
                    block_number = int(str(header["result"].get("number")),
                                       16)
                except (TypeError, ValueError):
                    block_number = None

    observed: List[str] = []
    skipped: List[str] = []
    transitions: List[Dict[str, Any]] = []

    for spec in items:
        item = spec.get("item")
        if not item:
            continue
        if spec.get("source") == PARAM_SOURCE_SUBNET:
            # Netuid-keyed maps are watched by watch_subnet_emission_switch
            # from the same pass, not as a single state_getStorage.
            continue
        if spec.get("source") == PARAM_SOURCE_GATE:
            if item not in gate_values:
                skipped.append(item)
                continue
            value, provenance = gate_values[item]
        else:
            if item not in [i.get("item") for i in independent]:
                skipped.append(item)
                continue
            key = spec.get("key")
            if not key:
                raise FatalLiveError(
                    "chain_params item %r is independent but has no key"
                    % item)
            derived = derived_watch_key(spec)
            if derived is not None and derived != key:
                health_event(connection, PARAM_PROVIDER, PARAM_OPERATION,
                             "validation-failure",
                             "%s: derived key does not match the pinned "
                             "key; read blocked" % item)
                skipped.append(item)
                continue
            read = rpc("state_getStorage", [key, block_hash])
            if not read.get("ok"):
                health_event(connection, PARAM_PROVIDER, PARAM_OPERATION,
                             "provider-failure",
                             read.get("error") or ("read failed: %s" % item))
                skipped.append(item)
                continue  # one unreadable knob does not blind the others
            payload = read.get("result")
            if payload is None:
                default = spec.get("default")
                if default is None:
                    health_event(connection, PARAM_PROVIDER,
                                 PARAM_OPERATION, "validation-failure",
                                 "%s unset and no default configured" % item)
                    skipped.append(item)
                    continue
                value, provenance = default, "assumed-default"
            else:
                try:
                    value = decode_by_codec(spec.get("codec", ""), payload)
                except ValueError as exc:
                    health_event(connection, PARAM_PROVIDER,
                                 PARAM_OPERATION, "validation-failure",
                                 str(exc))
                    skipped.append(item)
                    continue
                provenance = "explicit"
        transition = _record_param(connection, item, value, provenance,
                                   block_number, block_hash)
        observed.append(item)
        if transition is not None:
            transitions.append(transition)

    return {"status": "ok", "observed": observed, "skipped": skipped,
            "transitions": transitions,
            "block_number": block_number}


# Netuid-keyed watched items reuse the chain_params tables with a composite
# item name. That keeps one durable transition record and needs no migration
# of a live on-device store; the netuid travels inside the item.
_NETUID_ITEM_RE = re.compile(r"^(?P<item>[A-Za-z0-9_]+)\[(?P<netuid>\d+)\]$")

# Substrate never writes ValueQuery defaults, so an absent key means the
# documented default. For the collateral share that default is 0: unset means
# the whole registration price is burned and nothing is locked.
SUBNET_PARAM_DEFAULTS: Dict[str, Any] = {
    "CollateralLockShare": 0,
    # Runtime ValueQuery default is true (EXPECTED_DEFAULTS): an absent
    # entry is enabled, and that state is recorded as assumed-default,
    # distinct from a failed read (which skips the subnet).
    "SubnetEmissionEnabled": True,
}


def netuid_item(item: str, netuid: int) -> str:
    """Composite watched-item name for a netuid-keyed storage item."""
    return "%s[%d]" % (item, int(netuid))


def parse_netuid_item(name: str) -> Tuple[str, Optional[int]]:
    """Split a composite name back into (item, netuid); netuid is None for a
    plain global item."""
    match = _NETUID_ITEM_RE.match(name or "")
    if match is None:
        return name, None
    return match.group("item"), int(match.group("netuid"))


def run_subnet_param_watch(connection: sqlite3.Connection,
                           config: Dict[str, Any],
                           item: str,
                           netuids: Any,
                           values: Dict[int, Any],
                           failures: Optional[Dict[int, str]] = None,
                           block_hash: Optional[str] = None,
                           block_number: Optional[int] = None
                           ) -> Dict[str, Any]:
    """Record one observation per subnet for a netuid-keyed watched item and
    emit a transition when a subnet's value differs from its own previous
    value.

    Values are handed over by the caller's already-completed map read, the
    same way the gate poll hands over the bar parameters, so the watch makes
    no additional network call.

    The observation universe is `netuids`, not the keys present in `values`:
    a dormant map has no keys at all, and seeding only present keys would
    mean the first subnet to enable the parameter seeds silently instead of
    emitting the transition that is the entire point of watching it.
    """
    pcfg = config.get("chain_params") or {}
    if not pcfg.get("enabled"):
        return {"status": "disabled"}
    if item not in SUBNET_PARAM_DEFAULTS:
        raise FatalLiveError("no documented default for netuid-keyed item %r"
                             % item)

    default = SUBNET_PARAM_DEFAULTS[item]
    failures = failures or {}
    observed: List[str] = []
    skipped: List[str] = []
    transitions: List[Dict[str, Any]] = []

    for netuid in sorted(set(int(n) for n in netuids)):
        name = netuid_item(item, netuid)
        if netuid in failures:
            # An unreadable subnet records nothing rather than being written
            # as its default, which would fabricate a transition on recovery.
            skipped.append(name)
            continue
        if netuid in values:
            value, provenance = values[netuid], "explicit"
        else:
            value, provenance = default, "assumed-default"
        transition = _record_param(connection, name, value, provenance,
                                   block_number, block_hash)
        observed.append(name)
        if transition is not None:
            transition["netuid"] = netuid
            transition["base_item"] = item
            transitions.append(transition)

    return {"status": "ok", "item": item, "observed": observed,
            "skipped": skipped, "transitions": transitions,
            "block_number": block_number}


# Items the gate pass reads just to watch the pool-side switch. SubnetworkN
# is the observation universe (every registered subnet); the switch itself
# is the watched map. Adding keys to this batch adds no new pass.
_SWITCH_WATCH_ITEMS: Dict[str, str] = {
    "SubnetworkN": "u16",
    "SubnetEmissionEnabled": "bool",
}


def watch_subnet_emission_switch(connection: sqlite3.Connection,
                                 config: Dict[str, Any],
                                 rpc: Optional[Any] = None,
                                 maps: Optional[Dict[str, Any]] = None
                                 ) -> Dict[str, Any]:
    """Seed or transition SubnetEmissionEnabled from a batched map read.

    When `maps` is supplied (the mining screen already read the maps) this
    makes no network call. When it is not (the hourly gate pass) it reads
    only the two items above at one finalized block. An empty or short
    switch batch skips the watch rather than recording every subnet off.
    Fail-isolated: a bad map read never blinds the caller.
    """
    pcfg = config.get("chain_params") or {}
    if not pcfg.get("enabled"):
        return {"status": "disabled"}
    if maps is None:
        try:
            maps = read_subnet_maps(config, items=_SWITCH_WATCH_ITEMS,
                                    rpc=rpc)
        except (FatalLiveError, TypeError, AttributeError, ValueError):
            return {"status": "skipped", "reason": "map-read-failed"}
    if not maps or not maps.get("ok"):
        return {"status": "skipped",
                "reason": (maps or {}).get("error") or "map-read-failed"}
    failed = maps.get("failed_items") or {}
    if "SubnetEmissionEnabled" in failed:
        return {"status": "skipped",
                "reason": failed["SubnetEmissionEnabled"]}
    values = maps.get("values") or {}
    failures = maps.get("failures") or {}
    universe = set(values.get("SubnetworkN") or {})
    universe |= set(values.get("SubnetEmissionEnabled") or {})
    universe |= set(failures.get("SubnetworkN") or {})
    universe |= set(failures.get("SubnetEmissionEnabled") or {})
    if not universe:
        return {"status": "skipped", "reason": "no-universe"}
    return run_subnet_param_watch(
        connection, config, "SubnetEmissionEnabled", sorted(universe),
        values.get("SubnetEmissionEnabled") or {},
        failures=failures.get("SubnetEmissionEnabled"),
        block_hash=maps.get("block_hash"),
        block_number=maps.get("block_number"))


# The storage items a gate pass reads at its own block to compute demand
# shares the way subtensor v486 does (change: live-data-correctness):
# `get_subnets_to_emit_to` filters, `get_shares_price_ema` prices,
# `scale_price_shares_by_miner_burn` burns. The pool-side emission switch is
# read in the same batch as an annotation.
SHARE_MAP_ITEMS: Dict[str, str] = {
    "SubnetworkN": "u16",
    "SubnetMovingPrice": "i96f32",
    "MinerBurned": "u96f32",
    "FirstEmissionBlockNumber": "u64",
    "SubtokenEnabled": "bool",
    "NetworkRegistrationAllowed": "bool",
    "SubnetEmissionEnabled": "bool",
}
# Items whose failure for any non-root registered subnet leaves the shares
# undefined. The switch is an annotation only.
_SHARE_REQUIRED = tuple(item for item in SHARE_MAP_ITEMS
                        if item != "SubnetEmissionEnabled")


def chain_demand_shares(values: Dict[str, Dict[Any, Any]],
                        failures: Optional[Dict[str, Dict[Any, str]]] = None,
                        failed_items: Optional[Dict[str, str]] = None
                        ) -> Dict[str, Any]:
    """Demand shares from one batched chain read, as the runtime computes
    them: non-root subnets with a first-emission block, subtoken enabled and
    registration allowed form the universe; each weighs its moving price by
    (1 - MinerBurned) and the weights are normalized. When every weight is
    zero the runtime keeps the plain price shares, and so does this.

    Returns {ok, shares, enabled, universe} or {ok: False, reason}. Any
    failure of a required item for a non-root registered subnet fails the
    whole computation: a share set with one subnet missing would misplace
    every other subnet against the bar. A universe member with a zero or
    unset price keeps a zero share (a gap for side tracking)."""
    failures = failures or {}
    failed_items = failed_items or {}
    for item in _SHARE_REQUIRED:
        if item in failed_items:
            return {"ok": False,
                    "reason": "%s %s" % (item, failed_items[item])}
    registered = sorted(n for n in (values.get("SubnetworkN") or {})
                        if n != ROOT_NETUID)
    if not registered:
        return {"ok": False, "reason": "no registered subnets"}
    for item in _SHARE_REQUIRED:
        bad = sorted(n for n in (failures.get(item) or {})
                     if n in registered)
        if bad:
            return {"ok": False, "reason": "%s failed for netuid %s: %s" % (
                item, bad[0], failures[item][bad[0]])}

    first = values.get("FirstEmissionBlockNumber") or {}
    subtoken = values.get("SubtokenEnabled") or {}
    reg_ok = values.get("NetworkRegistrationAllowed") or {}
    universe = [n for n in registered
                if n in first and subtoken.get(n, False)
                and reg_ok.get(n, False)]
    prices = values.get("SubnetMovingPrice") or {}
    burns = values.get("MinerBurned") or {}
    price = {n: max(float(prices.get(n, 0.0)), 0.0) for n in universe}
    weights = {n: price[n] * (1.0 - min(max(float(burns.get(n, 0.0)), 0.0),
                                        1.0))
               for n in universe}
    total = sum(weights.values())
    if total <= 0.0:
        weights, total = price, sum(price.values())
    if total <= 0.0:
        return {"ok": False, "reason": "no subnet has a moving price"}

    switch = values.get("SubnetEmissionEnabled") or {}
    switch_fail = failures.get("SubnetEmissionEnabled") or {}
    default_on = expected_default("SubnetEmissionEnabled") == b"\x01"
    enabled: Dict[int, Optional[bool]] = {
        n: (None if n in switch_fail else bool(switch.get(n, default_on)))
        for n in universe}
    return {"ok": True,
            "shares": {n: w / total for n, w in weights.items()},
            "enabled": enabled, "universe": universe}


def update_gate_sides(connection: sqlite3.Connection,
                      gcfg: Dict[str, Any], theta: float,
                      shares: Dict[int, float],
                      enabled: Dict[int, Optional[bool]],
                      block_number: Optional[int],
                      prev_theta: Optional[float] = None
                      ) -> List[Dict[str, Any]]:
    """Advance per-netuid gate sides and record confirmed crossing events.
    Hysteresis: a side flips only after the share sits beyond the
    relative band around theta on `confirm_polls` consecutive polls.
    Lifecycle: first sight seeds silently; absence for
    `absence_clear_polls` polls clears the side (netuid-reuse guard).
    Idempotent across restarts: state lives in gate_sides."""
    band = float(gcfg.get("hysteresis_pct", 10)) / 100.0
    confirm = max(1, int(gcfg.get("confirm_polls", 2)))
    absence = max(1, int(gcfg.get("absence_clear_polls", 3)))
    hover_crossings = max(1, int(gcfg.get("hover_crossings", 2)))
    hover_days = max(1, int(gcfg.get("hover_window_days", 7)))
    upper = theta * (1.0 + band)
    lower = theta * (1.0 - band)
    now = _utc_now()
    hover_cutoff = (datetime.datetime.now(datetime.timezone.utc)
                    - datetime.timedelta(days=hover_days)).isoformat()

    # A zero share is a panel gap, not a demand reading: a live subnet with
    # a pool cannot have a zero moving price (change: pulse-briefing). Zero
    # stays in the normalization universe upstream, but for side tracking it
    # is a missing observation: no crossing to or from zero, and the pass
    # counts toward the absence threshold.
    shares = {netuid: share for netuid, share in shares.items()
              if share > 0.0}

    existing = {
        row[0]: {"side": row[1], "pending_side": row[2],
                 "pending_count": row[3], "miss_count": row[4],
                 "hovering": bool(row[5])}
        for row in connection.execute(
            "SELECT netuid, side, pending_side, pending_count, miss_count, "
            "COALESCE(hovering, 0) FROM gate_sides")}

    # Hovering clears only after a full quiet window on one side.
    for netuid, row in existing.items():
        if row["hovering"] and connection.execute(
                "SELECT COUNT(*) FROM gate_events WHERE netuid = ? "
                "AND observed_at > ?", (netuid, hover_cutoff)
                ).fetchone()[0] == 0:
            row["hovering"] = False
            connection.execute(
                "UPDATE gate_sides SET hovering = 0 WHERE netuid = ?",
                (netuid,))

    events: List[Dict[str, Any]] = []
    for netuid in sorted(shares):
        share = shares[netuid]
        zone = (GATE_ABOVE if share > upper
                else GATE_BELOW if share < lower else "band")
        row = existing.get(netuid)
        if row is None:
            seed = GATE_ABOVE if share >= theta else GATE_BELOW
            connection.execute(
                "INSERT INTO gate_sides (netuid, side, pending_side, "
                "pending_count, miss_count, updated_at) "
                "VALUES (?, ?, NULL, 0, 0, ?)", (netuid, seed, now))
            continue
        side = row["side"]
        pending_side, pending_count = row["pending_side"], row["pending_count"]
        if zone == "band" or zone == side:
            pending_side, pending_count = None, 0
        else:
            pending_count = (pending_count + 1 if pending_side == zone
                             else 1)
            pending_side = zone
            if pending_count >= confirm:
                direction = (GATE_FELL_BELOW if zone == GATE_BELOW
                             else GATE_ROSE_ABOVE)
                # The crossing that trips the hover threshold is delivered
                # normally; only crossings AFTER the flag carry the
                # annotation (change: pulse-briefing).
                hovering = row["hovering"]
                cursor = connection.execute(
                    "INSERT INTO gate_events (observed_at, netuid, "
                    "direction, share, theta, prev_side, emission_enabled, "
                    "block_number, prev_theta, hovering, eligibility) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')",
                    (now, netuid, direction, share, theta, side,
                     (None if enabled.get(netuid) is None
                      else int(bool(enabled.get(netuid)))), block_number,
                     prev_theta, int(hovering)))
                events.append({"id": cursor.lastrowid, "netuid": netuid,
                               "direction": direction, "share": share,
                               "theta": theta, "prev_theta": prev_theta,
                               "hovering": hovering})
                side = zone
                pending_side, pending_count = None, 0
                if not hovering and connection.execute(
                        "SELECT COUNT(*) FROM gate_events WHERE netuid = ? "
                        "AND observed_at > ?", (netuid, hover_cutoff)
                        ).fetchone()[0] > hover_crossings:
                    row["hovering"] = True
                    connection.execute(
                        "UPDATE gate_sides SET hovering = 1 "
                        "WHERE netuid = ?", (netuid,))
        connection.execute(
            "UPDATE gate_sides SET side = ?, pending_side = ?, "
            "pending_count = ?, miss_count = 0, updated_at = ? "
            "WHERE netuid = ?",
            (side, pending_side, pending_count, now, netuid))

    for netuid, row in existing.items():
        if netuid in shares:
            continue
        misses = row["miss_count"] + 1
        if misses >= absence:
            connection.execute("DELETE FROM gate_sides WHERE netuid = ?",
                               (netuid,))
        else:
            connection.execute(
                "UPDATE gate_sides SET miss_count = ?, updated_at = ? "
                "WHERE netuid = ?", (misses, now, netuid))
    connection.commit()
    return events


_SNAPSHOT_PANEL_FIELDS = (
    "moving_price_tao", "alpha_price_tao", "emission_percent",
    "emission_evolution_d_1", "emission_evolution_d_30", "inflow",
    "outflow", "volume_24h", "holders_count", "market_cap",
    "active_miners", "emission_miner_burn", "name")


def check_panel(gcfg: Dict[str, Any], panel: Dict[str, Any],
                chain_block: Optional[int],
                chain_values: Dict[str, Dict[Any, Any]]) -> Dict[str, Any]:
    """Whether a validated TaoSwap panel is current and complete enough to
    snapshot (change: live-data-correctness, audit A14). Current: its own
    block trails the pass's chain block by at most `panel_max_lag_blocks`;
    a panel with no block is not current. Complete: at least as many
    non-root rows as the chain has non-root registered subnets."""
    max_lag = int(gcfg.get("panel_max_lag_blocks", 300))
    block = panel.get("block_reference")
    block = block if isinstance(block, int) and not isinstance(
        block, bool) else None
    lag = (chain_block - block
           if block is not None and isinstance(chain_block, int) else None)
    out = {"ok": False, "block": block, "lag": lag}
    if lag is None or lag > max_lag:
        out.update(category="panel-lagging",
                   detail="panel block %s vs chain block %s (limit %d)"
                   % (block, chain_block, max_lag))
        return out
    rows = sum(1 for row in (panel.get("values") or {}).get("subnets") or []
               if row.get("netuid") != ROOT_NETUID)
    registered = sum(1 for n in (chain_values.get("SubnetworkN") or {})
                     if n != ROOT_NETUID)
    if rows < registered:
        out.update(category="panel-short",
                   detail="panel has %d non-root rows, chain has %d "
                   "registered subnets" % (rows, registered))
        return out
    out["ok"] = True
    return out


def record_panel_snapshot(connection: sqlite3.Connection,
                          gcfg: Dict[str, Any],
                          subnets: List[Dict[str, Any]],
                          shares: Dict[int, float],
                          block_number: Optional[int],
                          panel_block: Optional[int] = None) -> int:
    """Persist one snapshot row per non-root subnet from the validated
    panel of this pass, carrying the computed demand share (change:
    pulse-briefing) and both the chain block and the panel's own block
    (change: live-data-correctness). Absent fields persist as NULL, never
    zero. Retention is bounded and pruned in the same pass."""
    now = _utc_now()
    retention = max(1, int(gcfg.get("panel_snapshot_retention_days", 90)))
    written = 0
    for row in subnets:
        netuid = row.get("netuid")
        if not isinstance(netuid, int) or netuid == 0:
            continue
        dereg = row.get("dereg") or {}
        conviction = row.get("conviction") or {}
        enabled = row.get("emission_is_enabled")

        def flag(value):
            return None if value is None else int(bool(value))

        values = [now, block_number, netuid, shares.get(netuid)]
        values += [row.get(field) for field in _SNAPSHOT_PANEL_FIELDS[:-1]]
        values += [flag(enabled), dereg.get("risk_level"),
                   dereg.get("prune_rank"), flag(dereg.get("is_immune")),
                   flag(conviction.get("is_contested")),
                   flag(conviction.get("takeover_eligible")),
                   flag(conviction.get("king_is_owner")), row.get("name")]
        connection.execute(
            "INSERT INTO panel_snapshot (observed_at, block_number, netuid, "
            "share, moving_price_tao, alpha_price_tao, emission_percent, "
            "emission_evolution_d_1, emission_evolution_d_30, inflow, "
            "outflow, volume_24h, holders_count, market_cap, active_miners, "
            "emission_miner_burn, emission_is_enabled, dereg_risk_level, "
            "dereg_prune_rank, dereg_is_immune, conviction_is_contested, "
            "takeover_eligible, king_is_owner, name, panel_block) "
            "VALUES (%s)" % ", ".join("?" * 25), values + [panel_block])
        written += 1
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=retention)).isoformat()
    connection.execute("DELETE FROM panel_snapshot WHERE observed_at < ?",
                       (cutoff,))
    connection.commit()
    return written


def run_vitals_daily(connection: sqlite3.Connection, config: Dict[str, Any],
                     ledger: QuotaLedger, run_op: Optional[Any] = None,
                     env: Optional[Dict[str, str]] = None,
                     today: Optional[datetime.date] = None
                     ) -> Dict[str, Any]:
    """Persist one network-vitals row per upstream data date from two
    keyless calls (change: pulse-briefing): TaoSwap network stats and the
    daily TAO/USD close, through the existing contract-validated adapters.
    Zero TaoStats quota.

    Keyed on the data date (change: live-data-correctness, audit A18). The
    expected newest date is the UTC day before the pass; every pass fetches
    until a row for it exists, so a provider that lags one to two days does
    not skip a date. A stored row is never replaced. A failed or invalid
    fetch records a health event; a response that is not fresh writes
    nothing and records one health event per expected date."""
    run_op = run_op or run_operation
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    expected = (today - datetime.timedelta(days=1)).isoformat()
    if connection.execute("SELECT 1 FROM network_vitals WHERE date = ?",
                          (expected,)).fetchone():
        return {"status": "current", "date": expected}
    stats = run_op(connection, config, ledger, "network_stats_taoswap",
                   interactive=False, env=env)
    price = run_op(connection, config, ledger, "price_daily_taoswap",
                   interactive=False, env=env)
    if stats.get("status") != "ok" or price.get("status") != "ok":
        health_event(connection, "taoswap", "network_vitals",
                     "provider-failure",
                     "vitals unavailable: stats=%s price=%s"
                     % (stats.get("status"), price.get("status")))
        return {"status": "live-unavailable", "expected": expected}
    sv, pv = stats["values"], price["values"]
    aged = [name for name, result in (("stats", stats), ("price", price))
            if result.get("freshness_status") != "fresh"]
    if aged:
        if meta_get(connection, META_VITALS_AGED_FOR) != expected:
            health_event(connection, "taoswap", "network_vitals",
                         "vitals-aged",
                         "%s not fresh: data date %s, close %s, expected %s"
                         % ("+".join(aged), sv.get("date"),
                            pv.get("close_date"), expected))
            meta_set(connection, META_VITALS_AGED_FOR, expected)
            connection.commit()
        return {"status": "aged", "date": sv.get("date"),
                "expected": expected}
    cursor = connection.execute(
        "INSERT OR IGNORE INTO network_vitals (date, observed_at, "
        "total_staked_tao, available_tao, root_stake_tao, "
        "subnets_stake_tao, subnets_share_pct, subnet_reg_cost_tao, "
        "total_accounts, new_accounts_today, tao_usd, tao_usd_close_date) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (sv.get("date"), _utc_now(), sv.get("total_staked_tao"),
         sv.get("available_tao"), sv.get("root_stake_tao"),
         sv.get("subnets_stake_tao"), sv.get("subnets_share_pct"),
         sv.get("subnet_reg_cost_tao"), sv.get("total_accounts"),
         sv.get("new_accounts_today"), pv.get("tao_usd"),
         pv.get("close_date")))
    connection.commit()
    if cursor.rowcount == 0:
        return {"status": "waiting", "date": sv.get("date"),
                "expected": expected}
    return {"status": "ok", "date": sv.get("date"), "expected": expected}


# The runtime re-pins theta when block % 360 == 0
# (`EMISSION_BAR_UPDATE_INTERVAL`, subnet_emissions.rs at v486), from the
# shares computed in that block before its moving prices advance, so the
# state at pin - 1 reproduces them.
EMISSION_BAR_UPDATE_INTERVAL = 360
# Atlas sums floats where the runtime truncates U64F64: at the pin the Nth
# share equals theta, so `>=` needs a small relative allowance. The measured
# gap to the next share was 3% (block 9430559), far above it.
PIN_CHECK_REL_EPSILON = 1e-6


def run_pin_check(connection: sqlite3.Connection, config: Dict[str, Any],
                  state: Dict[str, Any], rpc: Optional[Any] = None,
                  read_maps: Optional[Any] = None) -> Dict[str, Any]:
    """Exact rank check at the latest theta pin (change:
    live-data-correctness). Recomputes shares from the state at pin - 1 and
    counts those at or above theta as pinned: exactly N, or every positive
    share when fewer than N are positive. A pass too far from the pin, or a
    node that no longer serves that state, is a skip, never a failure."""
    gcfg = config.get("gate_signal") or {}
    if state.get("bar_mode") != GATE_MODE_RANK:
        return {"status": "skipped", "reason": "not rank mode"}
    block = state.get("block_number")
    if not isinstance(block, int):
        return {"status": "skipped", "reason": "no block number"}
    pin = block - block % EMISSION_BAR_UPDATE_INTERVAL
    max_age = int(gcfg.get("pin_check_max_age_blocks", 240))
    if block - pin + 1 > max_age:
        return {"status": "skipped", "reason": "pass %d blocks past the pin"
                % (block - pin)}
    rpc = rpc or (lambda method, params: _rpc_call(config, method, params))
    read_maps = read_maps or read_subnet_maps
    keys = gcfg.get("storage_keys") or {}

    hashes = {}
    for number in (pin, pin - 1):
        got = rpc("chain_getBlockHash", [number])
        if not got.get("ok") or not got.get("result"):
            return {"status": "skipped", "reason": "no hash for block %d"
                    % number}
        hashes[number] = got["result"]
    raw = {}
    for item in ("EmissionGateBar", "EmissionBarRank"):
        read = rpc("state_getStorage", [keys[item], hashes[pin]])
        if not read.get("ok"):
            return {"status": "skipped", "reason": "state at the pin "
                    "unavailable"}
        raw[item] = read.get("result")
    try:
        theta = (decode_u64f64(raw["EmissionGateBar"])
                 if raw["EmissionGateBar"] is not None else 0.0)
        rank = (decode_u16(raw["EmissionBarRank"])
                if raw["EmissionBarRank"] is not None
                else int((gcfg.get("assumed_defaults") or {}).get(
                    "EmissionBarRank", 32)))
    except ValueError as exc:
        return {"status": "skipped", "reason": "pin decode: %s" % exc}
    if theta <= 0.0 or rank <= 0:
        return {"status": "skipped", "reason": "no rank-mode bar at the pin"}

    maps = read_maps(config, dict(SHARE_MAP_ITEMS), rpc=rpc,
                     block=(hashes[pin - 1], pin - 1), connection=connection)
    if not maps.get("ok"):
        return {"status": "skipped", "reason": "state before the pin "
                "unavailable: %s" % maps.get("error")}
    computed = chain_demand_shares(maps.get("values") or {},
                                   maps.get("failures"),
                                   maps.get("failed_items"))
    if not computed["ok"]:
        return {"status": "skipped", "reason": computed["reason"]}
    positive = [x for x in computed["shares"].values() if x > 0.0]
    count = sum(1 for x in positive
                if x >= theta * (1.0 - PIN_CHECK_REL_EPSILON))
    expected = rank if len(positive) >= rank else len(positive)
    connection.execute(
        "UPDATE gate_state SET pin_block = ?, pin_above_count = ? WHERE id = "
        "(SELECT id FROM gate_state ORDER BY id DESC LIMIT 1)", (pin, count))
    connection.commit()
    result = {"status": "checked", "pin_block": pin, "count": count,
              "expected": expected}
    if count != expected:
        health_event(connection, GATE_PROVIDER, GATE_OPERATION,
                     "pin-check-divergence",
                     "%d shares at or above theta pinned at block %d, "
                     "expected %d (shares from block %d)"
                     % (count, pin, expected, pin - 1))
        result["status"] = "divergent"
    return result


def run_gate_pass(connection: sqlite3.Connection, config: Dict[str, Any],
                  ledger: QuotaLedger, rpc: Optional[Any] = None,
                  run_op: Optional[Any] = None,
                  env: Optional[Dict[str, str]] = None,
                  read_maps: Optional[Any] = None) -> Dict[str, Any]:
    """One full gate pass: chain state -> chain shares -> sides/events,
    then the TaoSwap panel snapshot. Inert when the kill-switch is off. A
    gate-inactive -> active transition re-seeds every side silently (no
    events for the transition pass).

    Shares come from chain storage at the gate's own block (change:
    live-data-correctness); the panel feeds only the snapshot, so a panel
    outage no longer stops crossing events. `read_maps` replaces
    `read_subnet_maps` in tests."""
    gcfg = config.get("gate_signal") or {}
    if not gcfg.get("enabled"):
        return {"status": "disabled"}
    run_op = run_op or run_operation
    read_maps = read_maps or read_subnet_maps

    state = poll_gate_state(connection, config, rpc=rpc)
    if not state.get("ok"):
        return {"status": "live-unavailable", "error": state.get("error")}

    gate_block = (state.get("block_hash"), state.get("block_number"))
    share_read = read_maps(config, dict(SHARE_MAP_ITEMS), rpc=rpc,
                           block=gate_block, connection=connection)

    # The watch runs inside the pass so bar parameters are recorded at the
    # gate observation's own block, with no second storage read.
    watch = run_chain_param_watch(
        connection, config, rpc=rpc, bar_params=state.get("bar_params"),
        block_hash=state.get("block_hash"),
        block_number=state.get("block_number"))
    switch_watch = watch_subnet_emission_switch(
        connection, config, rpc=rpc,
        maps=share_read if share_read.get("ok") else None)
    if switch_watch.get("transitions"):
        watch.setdefault("transitions", []).extend(
            switch_watch["transitions"])
    bar_param_change = [t for t in (watch.get("transitions") or [])
                        if t["item"] in _GATE_ITEMS]

    summary: Dict[str, Any] = {
        "status": "ok", "gate_active": state["gate_active"],
        "theta": state["theta"], "q": state["q"],
        "q_provenance": state["q_provenance"], "h": state["h"],
        "h_provenance": state["h_provenance"],
        "rank": state["rank"], "rank_provenance": state["rank_provenance"],
        "bar_mode": state["bar_mode"],
        "block_number": state["block_number"],
        "chain_params": watch,
    }
    was_active = meta_get(connection, META_GATE_ACTIVE) == "1"
    if not state["gate_active"]:
        meta_set(connection, META_GATE_ACTIVE, "0")
        connection.commit()
        summary["events_recorded"] = 0
        summary["note"] = "gate inactive: no crossing events by design"
        return summary
    if not was_active or bar_param_change:
        # Inactive (or first-ever) -> active: every side re-seeds silently.
        # Same treatment for a bar-parameter change: it re-prices the bar for
        # EVERY subnet at once, so the |M - N| crossings it induces belong to
        # the parameter change, not to per-subnet demand. Paging them
        # individually is what happened at the spec-441 bar reset on
        # 2026-08-03 (four subnets reported as rising when the bar had fallen
        # onto them), and it misinformed.
        connection.execute("DELETE FROM gate_sides")
        if bar_param_change:
            summary["reseeded"] = [t["item"] for t in bar_param_change]
    meta_set(connection, META_GATE_ACTIVE, "1")
    connection.commit()

    computed = (chain_demand_shares(share_read.get("values") or {},
                                    share_read.get("failures"),
                                    share_read.get("failed_items"))
                if share_read.get("ok")
                else {"ok": False,
                      "reason": share_read.get("error") or "read failed"})
    if not computed["ok"]:
        # Fail closed: no shares, no events, no snapshot for this pass.
        health_event(connection, GATE_PROVIDER, GATE_OPERATION,
                     "share-read-failed",
                     "%s at block %s" % (computed["reason"],
                                         state["block_number"]))
        summary["shares"] = "unavailable"
        summary["share_error"] = computed["reason"]
        summary["events_recorded"] = 0
        return summary
    shares, enabled = computed["shares"], computed["enabled"]
    summary["share_universe"] = len(computed["universe"])

    panel = run_op(connection, config, ledger, "subnets_taoswap",
                   interactive=False, env=env)
    if panel.get("status") != "ok":
        summary["panel"] = "live-unavailable"
    else:
        panel_check = check_panel(gcfg, panel, state["block_number"],
                                  share_read.get("values") or {})
        summary["panel_lag_blocks"] = panel_check["lag"]
        if panel_check["ok"]:
            summary["panel_snapshot_rows"] = record_panel_snapshot(
                connection, gcfg, panel["values"]["subnets"], shares,
                state["block_number"], panel_block=panel_check["block"])
        else:
            summary["panel"] = panel_check["category"]
            health_event(connection, "taoswap", "subnets_taoswap",
                         panel_check["category"], panel_check["detail"])
    events = update_gate_sides(connection, gcfg, state["theta"], shares,
                               enabled, state["block_number"],
                               prev_theta=state.get("prev_theta"))
    summary["sides_tracked"] = connection.execute(
        "SELECT COUNT(*) FROM gate_sides").fetchone()[0]
    summary["events_recorded"] = len(events)
    summary["events"] = events

    # Rank-mode invariant: the chain pins theta to the Nth-largest POSITIVE
    # demand share, so exactly N positive shares sit at or above it. Counting
    # them cross-checks the panel data, the normalization universe, and the
    # theta read against the chain's own selection rule, for free. Counted
    # from the shares rather than from gate_sides so Atlas-side hysteresis
    # (an intentional smoothing artefact) cannot masquerade as disagreement.
    above_count: Optional[int] = None
    if state["bar_mode"] == GATE_MODE_RANK:
        above_count = sum(1 for share in shares.values()
                          if share > 0.0 and share >= state["theta"])
        rank = int(state["rank"])
        tolerance = int(gcfg.get("above_count_tolerance", 0))
        connection.execute(
            "UPDATE gate_state SET above_count = ? WHERE id = "
            "(SELECT id FROM gate_state ORDER BY id DESC LIMIT 1)",
            (above_count,))
        connection.commit()
        if abs(above_count - rank) > tolerance:
            # Information, not an error: never suppresses events or discards
            # the pass. It means Atlas and the chain disagree about demand.
            health_event(
                connection, GATE_PROVIDER, GATE_OPERATION,
                "invariant-divergence",
                "above-bar count %d vs rank %d at block %s"
                % (above_count, rank, state["block_number"]))
    summary["above_count"] = above_count
    pin = run_pin_check(connection, config, state, rpc=rpc,
                        read_maps=read_maps)
    summary["pin_check"] = pin
    # Durable on the pass's own row: the Pi keeps no journal, and a NULL
    # would read the same as a row written before the check existed.
    connection.execute(
        "UPDATE gate_state SET pin_status = ? WHERE id = "
        "(SELECT id FROM gate_state ORDER BY id DESC LIMIT 1)",
        (pin["status"] if pin["status"] != "skipped"
         else "skipped: %s" % pin.get("reason"),))
    connection.commit()
    return summary


# ---------------------------------------------------------------------------
# Keyless spec read and live knob read (change: runtime-upgrade-pipeline)
# ---------------------------------------------------------------------------


def _finalized_block(rpc: Any) -> Tuple[Optional[str], Optional[int],
                                         Optional[str]]:
    """(block_hash, block_number, error) at the finalized head."""
    head = rpc("chain_getFinalizedHead", [])
    if not head.get("ok") or not head.get("result"):
        return None, None, head.get("error") or "no finalized head"
    block_hash = head["result"]
    header = rpc("chain_getHeader", [block_hash])
    try:
        number = int(str(header["result"]["number"]), 16)
    except (KeyError, TypeError, ValueError):
        return None, None, header.get("error") or "no finalized header"
    return block_hash, number, None


def read_live_spec(config: Dict[str, Any],
                   rpc: Optional[Any] = None) -> Dict[str, Any]:
    """Live runtime spec_version through keyless RPC at the finalized head.
    Returns {ok, spec_version, block_number, block_hash, source: "rpc"} or
    {ok: False, error}. The spec and the block come from one block hash."""
    rpc = rpc or (lambda method, params: _rpc_call(config, method, params))
    block_hash, number, error = _finalized_block(rpc)
    if error:
        return {"ok": False, "error": error}
    version = rpc("state_getRuntimeVersion", [block_hash])
    spec = (version.get("result") or {}).get("specVersion") \
        if version.get("ok") else None
    if not isinstance(spec, int) or isinstance(spec, bool) or spec <= 0:
        return {"ok": False,
                "error": version.get("error") or "no valid specVersion"}
    return {"ok": True, "spec_version": spec, "block_number": number,
            "block_hash": block_hash, "source": "rpc"}


def decode_u64(hex_payload: str) -> int:
    """Decode a SCALE u64 storage payload (8 bytes little-endian)."""
    data = _payload_bytes(hex_payload)
    if len(data) != 8:
        raise ValueError("expected 8 bytes, got %d" % len(data))
    return int.from_bytes(data, "little")


_CODECS["u64"] = decode_u64


def decode_i16(hex_payload: str) -> int:
    """Decode a SCALE i16 storage payload (2 bytes little-endian, signed)."""
    data = _payload_bytes(hex_payload)
    if len(data) != 2:
        raise ValueError("expected 2 bytes, got %d" % len(data))
    return int.from_bytes(data, "little", signed=True)


_CODECS["i16"] = decode_i16

# Subnet hyperparameters for live_hyperparams (change:
# livedata-metagraphed-gaps): (storage item, codec, TaoSwap key). Each item
# is declared in CHAIN_READS, so the hourly probe checks its hasher and type
# against live metadata. The TaoSwap key fills unset storage and
# cross-checks set storage; None means TaoSwap has no comparable field.
# TaoBalance is a u64 in rao.
HYPERPARAMS: Tuple[Tuple[str, str, Optional[str]], ...] = (
    ("Tempo", "u16", "tempo"),
    ("Kappa", "u16", "kappa"),
    ("Rho", "u16", "rho"),
    ("ImmunityPeriod", "u16", "immunity_period"),
    ("MinAllowedWeights", "u16", "min_allowed_weights"),
    ("MaxWeightsLimit", "u16", "max_weight_limit"),
    ("WeightsSetRateLimit", "u64", "weights_rate_limit"),
    ("ActivityCutoff", "u16", "activity_cutoff"),
    ("AdjustmentInterval", "u16", "adjustment_interval"),
    ("AdjustmentAlpha", "u64", "adjustment_alpha"),
    ("Burn", "u64", None),
    ("MinBurn", "u64", "min_burn"),
    ("MaxBurn", "u64", "max_burn"),
    ("Difficulty", "u64", "difficulty"),
    ("MinDifficulty", "u64", "min_difficulty"),
    ("MaxDifficulty", "u64", "max_difficulty"),
    ("BondsMovingAverage", "u64", "bonds_moving_avg"),
    ("BondsPenalty", "u16", None),
    ("CommitRevealWeightsEnabled", "bool", "commit_reveal_weights_enabled"),
    ("RevealPeriodEpochs", "u64", "commit_reveal_period"),
    ("LiquidAlphaOn", "bool", "liquid_alpha_enabled"),
    ("Yuma3On", "bool", None),
    ("AlphaSigmoidSteepness", "i16", "alpha_sigmoid_steepness"),
    ("WeightsVersionKey", "u64", "weights_version"),
    ("MaxAllowedUids", "u16", "max_n"),
    ("MinAllowedUids", "u16", None),
    ("MaxAllowedValidators", "u16", "max_validators"),
    ("TargetRegistrationsPerInterval", "u16", "target_regs_per_interval"),
    ("NetworkRegistrationAllowed", "bool", "registration_allowed"),
    ("NetworkPowRegistrationAllowed", "bool", None),
    ("ServingRateLimit", "u64", "serving_rate_limit"),
    ("TransferToggle", "bool", "transfers_enabled"),
)


def hyperparam_keys(netuid: int) -> Dict[str, str]:
    """Storage key of every hyperparameter for one netuid, built from the
    item's declared hashers (refuses an undeclared item)."""
    raw = int(netuid).to_bytes(2, "little")
    return {item: storage_key(SUBTENSOR_PALLET, item, raw)
            for item, _, _ in HYPERPARAMS}

# Plain knobs the corpus states as live values, with their codecs. Unset
# prints as unset: a code default is not a live value (SOURCES.md rule 3).
KNOB_ITEMS: Dict[str, str] = {
    "EmissionBarRank": "u16",
    "EmissionBarQuantile": "u64f64",
    "EmissionGateExponent": "u64f64",
    "BasketConcentrationCap": "u16",
    "BasketTradingEnabled": "bool",
    "BasketClaimRowDustCapTao": "u64",
    "BasketClaimRowDustBps": "u16",
    "BasketClaimSliceDustTao": "u64",
    "NetworkImmunityPeriod": "u64",
    "NetworkLockReductionInterval": "u64",
    "NetworkRateLimit": "u64",
    "SubnetLimit": "u16",
    "MaturityRate": "u64",
    "UnlockRate": "u64",
    "StakeThreshold": "u64",
    "PendingChildKeyCooldown": "u64",
    "MaxChildkeyTake": "u16",
    "MinChildkeyTake": "u16",
    "TxChildkeyTakeRateLimit": "u64",
    "CKBurn": "u64",
    "CommitRevealWeightsVersion": "u16",
}


HYPERPARAM_UNITS = ("chain-native: burns in rao (1e9 per TAO); rate limits, "
                    "periods and intervals in blocks; kappa, rho and "
                    "max_weights_limit u16-normalized (65535 = 1.0)")


def _hyperparam_norm(codec: str, value: Any) -> Tuple[bool, Any]:
    """(ok, value) in the chain codec's terms. TaoSwap sends some integers
    as strings or floats; a non-integral float or other text does not
    normalize and is reported as it came."""
    if codec == "bool":
        return (True, value) if isinstance(value, bool) else (False, value)
    if isinstance(value, bool):
        return False, value
    if isinstance(value, int):
        return True, value
    if isinstance(value, float) and value.is_integer():
        return True, int(value)
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        return True, int(value.strip())
    return False, value


def read_hyperparam_storage(config: Dict[str, Any], netuid: int,
                            rpc: Optional[Any] = None,
                            connection: Optional[sqlite3.Connection] = None
                            ) -> Dict[str, Any]:
    """Every HYPERPARAMS item for one netuid at one finalized block.
    Returns {ok, block_hash, block_number, values, failures, absent} or
    {ok: False, error}. Fail-closed: the key self-test runs first."""
    try:
        verify_key_derivation(config)
        keys = hyperparam_keys(netuid)
    except FatalLiveError as exc:
        return {"ok": False, "error": str(exc)}
    rpc = _recorder(config, rpc)
    started = _utc_now()
    block_hash, block_number, error = _finalized_block(rpc)
    if error:
        audit_chain_read(connection, rpc, list(keys), {}, {}, None, None,
                         started, error, "transport")
        return {"ok": False, "error": error}
    read = rpc("state_queryStorageAt", [list(keys.values()), block_hash])
    if not read.get("ok"):
        error = read.get("error") or "hyperparameter read failed"
        audit_chain_read(connection, rpc, list(keys), {}, {}, block_number,
                         block_hash, started, error, "transport")
        return {"ok": False, "error": error}
    by_key = {key: item for item, key in keys.items()}
    codecs = {item: codec for item, codec, _ in HYPERPARAMS}
    values: Dict[str, Any] = {}
    failures: Dict[str, str] = {}
    for block_changes in (read.get("result") or []):
        for key, raw in (block_changes.get("changes") or []):
            item = by_key.get(key)
            if item is None or raw is None:
                continue
            try:
                values[item] = decode_by_codec(codecs[item], raw)
            except ValueError as exc:
                failures[item] = str(exc)
    audit_chain_read(connection, rpc, list(keys),
                     {item: 1 for item in keys},
                     {item: 1 for item in values}, block_number,
                     block_hash, started)
    return {"ok": True, "block_hash": block_hash,
            "block_number": block_number, "values": values,
            "failures": failures,
            "absent": [item for item in keys
                       if item not in values and item not in failures]}


def run_hyperparams(connection: sqlite3.Connection, config: Dict[str, Any],
                    ledger: "QuotaLedger", netuid: int,
                    rpc: Optional[Any] = None,
                    env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """live_hyperparams: chain storage first, TaoSwap for unset items and as
    a cross-check (change: livedata-metagraphed-gaps). Every item names its
    source; a disagreement is reported with both values, never resolved."""
    chain = read_hyperparam_storage(config, netuid, rpc, connection)
    taoswap = run_operation(connection, config, ledger,
                            "subnet_detail_taoswap",
                            dynamic_params={"netuid": netuid}, env=env)
    tao_ok = taoswap.get("status") == "ok"
    tao_missing = (taoswap.get("error") or {}).get("category") == "not-found"
    tao_values = taoswap["values"]["hyperparameters"] if tao_ok else {}
    if not chain["ok"]:
        health_event(connection, CHAIN_PROVIDER, "live_hyperparams",
                     "provider-failure", chain["error"])
    stored = chain.get("values") or {}
    if tao_missing and not stored:
        return {"status": "live-unavailable",
                "error": {"category": "not-found",
                          "message": "netuid %d is not a registered subnet "
                                     "(TaoSwap has no record and the chain "
                                     "stores no hyperparameter)" % netuid,
                          "retry_safe": False}}
    if not chain["ok"] and not tao_ok:
        return {"status": "live-unavailable",
                "error": {"category": "provider-failure",
                          "message": "chain read failed (%s) and TaoSwap "
                                     "failed (%s)" % (
                                         redact(chain["error"]),
                                         (taoswap.get("error") or {}).get(
                                             "message")),
                          "retry_safe": True}}
    items: Dict[str, Dict[str, Any]] = {}
    conflicts: List[str] = []
    for item, codec, tao_key in HYPERPARAMS:
        tao_has = tao_ok and tao_key is not None and tao_key in tao_values
        tao_raw = tao_values.get(tao_key) if tao_has else None
        tao_norm_ok, tao_norm = _hyperparam_norm(codec, tao_raw)
        if item in stored:
            entry: Dict[str, Any] = {"status": "chain",
                                     "value": stored[item]}
            if tao_has:
                if tao_norm_ok and tao_norm == stored[item]:
                    entry["cross_checked"] = "taoswap agrees"
                else:
                    entry = {"status": "conflicting",
                             "chain_value": stored[item],
                             "taoswap_value": tao_raw}
                    conflicts.append(item)
            items[item] = entry
            continue
        if chain["ok"] and item in (chain.get("failures") or {}):
            why = "chain value did not decode"
        elif chain["ok"]:
            why = "chain storage unset (the runtime default applies)"
        else:
            why = "chain read failed"
        if tao_has:
            items[item] = {"status": "taoswap",
                           "value": tao_norm if tao_norm_ok else tao_raw,
                           "note": why}
        else:
            items[item] = {"status": "unavailable", "note": why + (
                "; TaoSwap has no comparable field" if tao_key is None
                else "; TaoSwap did not answer")}
    if conflicts:
        health_event(connection, "hyperparams", "live_hyperparams",
                     "provider-disagreement",
                     "netuid %d: chain and TaoSwap differ on %s"
                     % (netuid, ", ".join(conflicts)))
    counts: Dict[str, int] = {}
    for entry in items.values():
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    notes = []
    if conflicts:
        notes.append("Sources disagree on %s: report both values; the "
                     "chain value is read at the stated block."
                     % ", ".join(conflicts))
    if not chain["ok"]:
        notes.append("The chain read failed; every value is TaoSwap's.")
    if not tao_ok:
        notes.append("TaoSwap failed; unset chain items have no value.")
    return {
        "status": "ok",
        "provider": "chain+taoswap" if chain["ok"] and tao_ok else (
            "chain" if chain["ok"] else "taoswap"),
        "operation": "hyperparams",
        "request_completed": _utc_now(),
        "upstream_timestamp": None,
        "block_reference": {"number": chain.get("block_number"),
                            "hash": chain.get("block_hash")}
        if chain["ok"] else None,
        "units": HYPERPARAM_UNITS,
        "validation_status": "chain: declared codecs at a finalized "
                             "block; taoswap: %s" % (
                                 taoswap.get("validation_status")
                                 or "unavailable"),
        "freshness_status": "finalized-block" if chain["ok"] else
        taoswap.get("freshness_status", "unknown-upstream"),
        "values": {"netuid": netuid,
                   "name": taoswap["values"].get("name") if tao_ok
                   else None,
                   "items": items, "counts": counts,
                   "conflicts": conflicts, "notes": notes},
    }


def read_knobs(config: Dict[str, Any],
               rpc: Optional[Any] = None) -> Dict[str, Any]:
    """Read every corpus-stated live knob at ONE finalized block. Read-only:
    nothing is persisted. Fails closed on any transport or decode error."""
    rpc = rpc or (lambda method, params: _rpc_call(config, method, params))
    spec = read_live_spec(config, rpc)
    if not spec["ok"]:
        return spec
    block_hash = spec["block_hash"]
    keys = {item: storage_prefix(SUBTENSOR_PALLET, item)
            for item in KNOB_ITEMS}
    knobs: Dict[str, Any] = {}
    for name, key in keys.items():
        read = rpc("state_getStorage", [key, block_hash])
        if not read.get("ok"):
            return {"ok": False, "error": read.get("error") or name}
        raw = read.get("result")
        try:
            value = None if raw is None else decode_by_codec(
                KNOB_ITEMS[name], raw)
        except ValueError as exc:
            return {"ok": False, "error": "%s: %s" % (name, exc)}
        knobs[name] = {"value": value, "raw": raw,
                       "state": "unset" if raw is None else "explicit"}

    # Same block for the map: pin the head the map read asks for.
    def pinned(method: str, params: List[Any]) -> Dict[str, Any]:
        if method == "chain_getFinalizedHead":
            return {"ok": True, "result": block_hash}
        return rpc(method, params)

    maps = read_subnet_maps(config, dict(_SWITCH_WATCH_ITEMS), rpc=pinned)
    if not maps.get("ok") or maps.get("failed_items"):
        return {"ok": False, "error": maps.get("error")
                or "SubnetEmissionEnabled: %s" % maps.get("failed_items")}
    enabled = maps["values"]["SubnetEmissionEnabled"]
    subnets = sorted(n for n in maps["values"]["SubnetworkN"]
                     if n != ROOT_NETUID)
    return {"ok": True, "spec_version": spec["spec_version"],
            "block_number": spec["block_number"], "block_hash": block_hash,
            "knobs": knobs,
            "SubnetEmissionEnabled": {
                "keys": len(enabled), "subnets": len(subnets),
                "off": [n for n in subnets if not enabled.get(n, True)]}}


# ---------------------------------------------------------------------------
# CLI: scheduled chain-head poll (its own hourly unit,
# atlas-poll-chain-head, change: runtime-upgrade-pipeline). Everything else
# in this module is served through atlas_live_server.py when Hermes asks;
# this entry point exists so a live runtime upgrade is detected promptly
# rather than only when someone queries. Keyless RPC first; TaoStats (one
# non-interactive call) only when every RPC endpoint fails.
# ---------------------------------------------------------------------------


def _cmd_poll_chain_head() -> int:
    config = load_config()
    connection = open_store(resolve(config["db"]))
    try:
        live = read_live_spec(config)
        if live["ok"]:
            record_spec_observation(connection, live)
            summary: Dict[str, Any] = {
                "status": "ok", "source": "rpc",
                "spec_version": live["spec_version"],
                "block_number": live["block_number"]}
        else:
            health_event(connection, GATE_PROVIDER, "poll_chain_head",
                         "provider-failure", live["error"])
            ledger = QuotaLedger(connection, config)
            result = run_operation(connection, config, ledger,
                                   "chain_head_taostats", interactive=False,
                                   env=load_env())
            summary = {"status": result["status"], "source": "taostats",
                       "rpc_error": live["error"]}
            if result["status"] == "ok":
                summary["spec_version"] = result["values"]["spec_version"]
                summary["block_number"] = result["values"]["block_number"]
            else:
                summary["error"] = result.get("error", {}).get("category")
        row = connection.execute(
            "SELECT id, prev_spec, new_spec FROM spec_upgrades "
            "ORDER BY id DESC LIMIT 1").fetchone()
        summary["last_upgrade_event"] = (
            {"id": row[0], "prev_spec": row[1], "new_spec": row[2]}
            if row else None)
    finally:
        connection.close()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["status"] == "ok" else 1


def _cmd_read_knobs() -> int:
    result = read_knobs(load_config())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


def prune_store(connection: sqlite3.Connection,
                retention_file: str = RETENTION_FILE) -> Dict[str, Any]:
    """Delete the rows that are past their limit in `retention.json`
    (change: store-retention). A failure is recorded as a health event
    and never fails the poll: the readings of this pass are already
    stored, and the next pass tries again."""
    try:
        return dict(atlas_store.prune(
            connection, atlas_store.load_retention(retention_file)))
    except (sqlite3.Error, ValueError, OSError) as exc:
        connection.rollback()
        health_event(connection, "store", "prune", "prune-failed", str(exc))
        return {"error": redact(str(exc))[:200]}


def _cmd_poll_gate() -> int:
    config = load_config()
    env = load_env()
    connection = open_store(resolve(config["db"]))
    try:
        ledger = QuotaLedger(connection, config)
        summary = run_gate_pass(connection, config, ledger, env=env)
        if summary["status"] == "disabled":
            # The gate signal is rolled back, but the chain-parameter watch
            # is a separate concern: the basket knobs have nothing to do
            # with the gate, and a rollback of one must not silently stop
            # the other. Bar parameters pause (that is where
            # their values come from); independent items keep being read.
            watch = run_chain_param_watch(connection, config)
            switch_watch = watch_subnet_emission_switch(connection, config)
            if switch_watch.get("transitions"):
                watch.setdefault("transitions", []).extend(
                    switch_watch["transitions"])
            if watch["status"] != "disabled":
                summary = {"status": "ok", "gate": "disabled",
                           "chain_params": watch}
        summary["crossing_eligibility"] = resolve_crossing_eligibility(
            connection, config)
        summary["vitals"] = run_vitals_daily(connection, config, ledger,
                                             env=env)
        summary["pruned"] = prune_store(connection)
    finally:
        connection.close()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0 if summary["status"] in ("ok", "disabled") else 1


def _cmd_status() -> int:
    config = load_config()
    db = resolve(config["db"])
    if not os.path.exists(db):
        print(json.dumps({"store": "absent", "db": db}))
        return 0
    connection = open_store(db)
    try:
        state_rows = connection.execute(
            "SELECT observed_at, block_number, gate_active, theta, q, "
            "q_provenance, h, h_provenance, endpoint, rank, "
            "rank_provenance, bar_mode, above_count FROM gate_state "
            "ORDER BY id DESC LIMIT 5").fetchall()
        sides = dict(connection.execute(
            "SELECT side, COUNT(*) FROM gate_sides GROUP BY side"
        ).fetchall())
        event_rows = connection.execute(
            "SELECT id, observed_at, netuid, direction, share, theta, "
            "prev_theta FROM gate_events ORDER BY id DESC LIMIT 5"
        ).fetchall()
        # Latest observation per watched item, plus recent transitions.
        param_rows = connection.execute(
            "SELECT item, value, provenance, observed_at, block_number "
            "FROM chain_params WHERE id IN "
            "(SELECT MAX(id) FROM chain_params GROUP BY item) "
            "ORDER BY item").fetchall()
        param_events = connection.execute(
            "SELECT id, item, prev_value, new_value, observed_at "
            "FROM chain_param_events ORDER BY id DESC LIMIT 5").fetchall()
        spec = {"spec_version": meta_get(connection, META_LAST_LIVE_SPEC),
                "block": meta_get(connection, META_LAST_LIVE_SPEC_BLOCK),
                "observed_at": meta_get(connection,
                                        META_LAST_LIVE_SPEC_OBSERVED)}
    finally:
        connection.close()
    print(json.dumps({
        "gate_state_recent": [
            {"observed_at": r[0], "block_number": r[1],
             "gate_active": bool(r[2]), "theta": r[3],
             "q": r[4], "q_provenance": r[5],
             "h": r[6], "h_provenance": r[7], "endpoint": r[8],
             "rank": r[9], "rank_provenance": r[10], "bar_mode": r[11],
             "above_count": r[12]}
            for r in state_rows],
        "gate_sides": sides,
        "gate_events_recent": [
            {"id": r[0], "observed_at": r[1], "netuid": r[2],
             "direction": r[3], "share": r[4], "theta": r[5],
             "prev_theta": r[6]}
            for r in event_rows],
        "chain_params_latest": [
            {"item": r[0], "value": r[1], "provenance": r[2],
             "observed_at": r[3], "block_number": r[4]}
            for r in param_rows],
        "chain_param_events_recent": [
            {"id": r[0], "item": r[1], "prev_value": r[2],
             "new_value": r[3], "observed_at": r[4]}
            for r in param_events],
        "live_spec": spec,
    }, indent=2, sort_keys=True))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        description="Atlas live-data scheduled poll (the MCP server "
                    "atlas_live_server.py serves interactive queries)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("poll-chain-head",
                   help="one validated chain-head read (keyless RPC, "
                        "TaoStats fallback); records the live runtime "
                        "spec_version and an upgrade event on change")
    sub.add_parser("poll-gate",
                   help="one emission-gate pass: theta/q/h from finney "
                        "RPC at a finalized block, demand shares from "
                        "chain storage at that block, hysteresis-guarded "
                        "crossing "
                        "events (inert unless gate_signal.enabled)")
    sub.add_parser("read-knobs",
                   help="read-only: every corpus-stated live knob at one "
                        "finalized block, with its block hash")
    sub.add_parser("status",
                   help="gate state / sides / recent crossing events + "
                        "last live spec_version")
    args = parser.parse_args(argv)
    try:
        if args.command == "poll-chain-head":
            return _cmd_poll_chain_head()
        if args.command == "poll-gate":
            return _cmd_poll_gate()
        if args.command == "read-knobs":
            return _cmd_read_knobs()
        if args.command == "status":
            return _cmd_status()
    except FatalLiveError as exc:
        print("fatal: %s" % redact(str(exc)), file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
