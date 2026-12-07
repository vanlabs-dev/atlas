"""Live-data plumbing: errors, secrets, config, the store and its schema,
audit and health records, and the quota ledger. No network.

Split out of atlas_live.py unchanged (change: split-large-modules).
`atlas_live` imports every name back; import from there."""

from __future__ import annotations

import datetime
import json
import os
import sqlite3
import sys
import time
import secrets as secretsmod
from typing import Any, Callable, Dict, Optional

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_MODULE_DIR)
sys.path.insert(0, os.path.join(_REPO_ROOT, "common"))

import atlas_env  # noqa: E402  (shared plumbing: standard library only)
import atlas_secrets  # noqa: E402
import atlas_store  # noqa: E402
from atlas_time import utc_now as _utc_now  # noqa: E402

LIVEDATA_VERSION = "0.1.0"
CONFIG_FILE = os.path.join(_MODULE_DIR, "config.json")
ENV_FILE = os.path.join(_REPO_ROOT, ".env")
RETENTION_FILE = os.path.join(_MODULE_DIR, "retention.json")
USER_AGENT = "atlas-livedata/" + LIVEDATA_VERSION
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
