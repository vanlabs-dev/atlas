"""Telegram plumbing: paths, the store schema, classification constants,
delivery statuses and tiers, errors and secret redaction. No network.

Split out of atlas_telegram.py unchanged (change: split-large-modules).
`atlas_telegram` imports every name back; import from there."""

from __future__ import annotations

import os
import re
import sys
import time
import secrets as secretsmod
from typing import Any, Dict, Optional

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_MODULE_DIR)
sys.path.insert(0, os.path.join(_REPO_ROOT, "common"))

import atlas_secrets  # noqa: E402  (shared plumbing: standard library only)

TELEGRAM_VERSION = "0.1.0"
CONFIG_FILE = os.path.join(_MODULE_DIR, "config.json")
USER_AGENT = "atlas-telegram/" + TELEGRAM_VERSION
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_class TEXT NOT NULL,
    created_at TEXT NOT NULL,
    attempted_at TEXT,
    status TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    final_failure TEXT,
    tier TEXT
);
CREATE INDEX IF NOT EXISTS events_class_created ON events (event_class, created_at);
CREATE TABLE IF NOT EXISTS watermarks (
    source TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_churn (
    range_id INTEGER PRIMARY KEY,
    prev_sha TEXT NOT NULL,
    new_sha TEXT NOT NULL,
    dominant_area TEXT NOT NULL,
    detected_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_send (
    id INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    event_class TEXT NOT NULL,
    created_at TEXT NOT NULL,
    first_attempt_at REAL NOT NULL,
    next_attempt_at REAL NOT NULL,
    attempts INTEGER NOT NULL,
    text TEXT NOT NULL,
    html TEXT,
    buttons TEXT NOT NULL,
    tier TEXT
);
CREATE TABLE IF NOT EXISTS pending_signal (
    event_row_id INTEGER PRIMARY KEY,
    line TEXT NOT NULL,
    detected_at TEXT NOT NULL
);
"""

# Repository-range significance policy defaults (config-overridable).
# Churn is DENY-BY-DEFAULT: an explicit allowlist; any directory not
# provably in it (including a top-level dir never seen before) escalates
# to significant — the monorepo reorganizes, fail toward paging.
DEFAULT_PROTOCOL_DIRS = ("pallets", "runtime", "precompiles", "common")
DEFAULT_CHURN_DIRS = (".github", "docs", "website", "vendor", "sdk")
DEFAULT_DIGEST_BACKSTOP_HOURS = 24
DEFAULT_GOVERNANCE_THRESHOLD = 425
SIGNIFICANT = "significant"
CHURN = "churn"

# Interpreted-breakdown display policy (config-overridable). This is the
# PRESENTATION taxonomy — distinct from the significance policy above, which
# governs paging. Classes: core (protocol logic), node (client/network),
# noise (housekeeping). A top-level dir absent from the map is UNKNOWN and is
# surfaced on its own line, never folded into noise — the same deny-by-default
# posture the classifier takes toward never-seen dirs. Grounded in the live
# opentensor/subtensor tree.
CORE, NODE, NOISE, UNKNOWN = "core", "node", "noise", "unknown"
_ROOT_AREA = "(root)"  # synthetic bucket for repo-root files (no '/')
DEFAULT_AREA_MAP = {
    "pallets": CORE, "runtime": CORE, "precompiles": CORE,
    "common": CORE, "primitives": CORE,
    "node": NODE, "chainspecs": NODE, "chain-extensions": NODE,
    "vendor": NOISE, "website": NOISE, "docs": NOISE, "sdk": NOISE,
    ".github": NOISE, "ts-tests": NOISE, "eco-tests": NOISE, "clones": NOISE,
    "scripts": NOISE, ".maintain": NOISE, "support": NOISE,
    "ink-contract": NOISE, ".agents": NOISE, ".claude": NOISE,
    ".vscode": NOISE, _ROOT_AREA: NOISE,
}
# pallets/<name> -> the domain the pallet governs, for semantic labels.
DEFAULT_PALLET_MAP = {
    "subtensor": "staking/emissions/weights",
    "admin-utils": "governance params",
    "swap": "dTAO economics", "limit-orders": "dTAO economics",
    "alpha-assets": "dTAO economics", "transaction-fee": "dTAO economics",
    "drand": "randomness", "shield": "MEV shield",
    "commitments": "commit-reveal", "crowdloan": "crowdloan",
    "proxy": "account tooling", "utility": "account tooling",
}
DEFAULT_LIGHT_TOUCH_RATIO = 0.15
# Plain area words for the repository alert (display only).
_CHURN_AREA_WORDS = {".github": "CI", "docs": "docs", "website": "website",
                     "vendor": "vendored code", "sdk": "SDK"}
_CORE_AREA_WORDS = {"precompiles": "EVM precompiles",
                    "runtime": "runtime config", "common": "shared code",
                    "primitives": "primitives"}

# Commit-subject conventions for the meaningful-commit filter. There is no
# recorded commit->file map, so selection ranks SUBJECTS only.
_CONV_PREFIX_RE = re.compile(r"^([a-z]+)(\([^)]*\))?!?:")
_COMMIT_NOISE_PREFIXES = frozenset(("ci", "test", "docs", "build", "style"))
_COMMIT_HIGH_PREFIXES = frozenset(("feat", "fix", "refactor", "perf"))
_RELEASE_KEYWORDS = ("spec_version", "version", "release")
_PROTOCOL_KEYWORDS = ("pallet", "runtime", "spec_version", "staking",
                      "emission", "weight", "consensus", "governance")

# Terminal ledger states (a repeat of one of these suppresses a re-send).
STATUS_DELIVERED = "delivered"
STATUS_FAILED = "failed"
STATUS_SUPPRESSED = "suppressed"
STATUS_SCRUB_REFUSED = "scrub-refused"
STATUS_BRIEFED = "briefed"
# Not terminal: kept in pending_send and retried by later runs (change:
# alert-delivery-reliability).
STATUS_QUEUED = "queued"
# Telegram statuses worth a later retry; anything else is final.
TRANSIENT_STATUSES = (429, 500, 502, 503, 504)
QUEUE_MAX_AGE_SECONDS = 24 * 3600
DEFAULT_RETRY_AFTER_SECONDS = 60.0
QUEUE_BACKOFF_SECONDS = 300.0
TIER_INSTANT = "instant"
TIER_BRIEFING = "briefing"
# A class that records and is measured but is carried nowhere (change:
# rotation-signal-gate). The default for a newly introduced netuid-scoped
# class, so nothing new can page by accident.
TIER_SHADOW = "shadow"
STATUS_SHADOWED = "shadowed"
STATUS_UNREGISTERED = "unregistered"
DELIVERY_TIERS = (TIER_INSTANT, TIER_BRIEFING, TIER_SHADOW)
# Tier -> the ledger status for an event that is NOT paged. `instant` maps
# to None, meaning "deliver". Any value that is not a known tier (a class
# absent from the registry, or a typo) maps to `unregistered` and delivers
# nothing: drift between the class list and the registry fails closed.
NON_PAGING_STATUS: Dict[Optional[str], Optional[str]] = {
    TIER_INSTANT: None,
    TIER_BRIEFING: STATUS_BRIEFED,
    TIER_SHADOW: STATUS_SHADOWED,
}


def event_tier(config: Dict[str, Any], spec: Dict[str, Any],
               event_class: str) -> Optional[str]:
    """The registered delivery tier governing one event.

    An adapter may emit a class other than the one it is registered under
    (the fleet-signal queue emits econ-code, narrative-cluster and
    watchlist), so the event's own class wins when the registry names it.
    Otherwise the adapter's own entry governs. A class the registry does
    not name at all returns None, which delivers nothing.
    """
    own = (config.get("classes") or {}).get(event_class)
    if isinstance(own, dict) and own.get("tier") in DELIVERY_TIERS:
        return str(own["tier"])
    tier = spec.get("tier")
    return str(tier) if tier in DELIVERY_TIERS else None
_TERMINAL = (STATUS_DELIVERED, STATUS_FAILED, STATUS_SUPPRESSED,
             STATUS_SCRUB_REFUSED)


class FatalTelegramError(Exception):
    """Configuration/contract failure; the run aborts fail-closed."""


class ScrubRefusal(Exception):
    """A message would expose a secret or exceed the exposure policy."""


# ---------------------------------------------------------------------------
# Secrets: the process-wide list and rules in common/atlas_secrets.py
# ---------------------------------------------------------------------------

_SECRET_VALUES = atlas_secrets.REGISTERED
register_secret = atlas_secrets.register
redact = atlas_secrets.redact


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _now_epoch() -> float:
    return time.time()


def run_id() -> str:
    return (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
            + "-" + secretsmod.token_hex(4))
