#!/usr/bin/env python3
"""Atlas Phase 5 — outbound Telegram operational notifier.

The inbound conversation channel is the native NousResearch Hermes
Telegram gateway (operator-configured; Atlas writes none of it). This
module is the *outbound* half only: it turns events already produced by
earlier phases into de-duplicated, secret-scrubbed Telegram alerts and
records every delivery.

Fail-closed, stdlib-only, read-only toward the device except its own 0600
`var/telegram/` store (ATLAS-TG-004/005; PRD §12.11):

- credentials resolved from operator env files (the wizard-written
  `~/.hermes/.env` is reused — no secret is duplicated into the repo);
- source adapters read existing stores read-only and surface only
  events past a persisted per-source watermark:
    chain-runtime-upgrade <- var/livedata/livedata.db   (spec_upgrades)
    gate-crossing         <- var/livedata/livedata.db   (gate_events)
    repository-update     <- var/repotrack/repotrack.db (change_ranges)
    schema-drift          <- var/livedata/livedata.db   (integration_health)
    knowledge-ingestion   <- var/knowledge/knowledge.db (intake_runs)
- repository ranges are tiered: churn (an explicit allowlist of
  non-protocol directories) is digested — persisted durably before the
  watermark passes it, never paged, never dropped — while significant
  ranges page with a breakdown and an explicit repo-vs-live-chain line;
- a **refuse-don't-truncate** scrubber gates every send, built on the
  pinned inventory redaction oracle plus the registered bot token;
- messages render as Telegram HTML (escaped after redaction, sized
  before rendering); an HTTP 400 falls back once to plain text;
- a delivery ledger carries the six ATLAS-TG-005 fields; de-duplication
  is by stable `event_id` within a coalescing window;
- Telegram failure is caught at the per-event boundary, recorded, and
  never propagated — core Atlas functions are unaffected.

Adding service-failure later is a new adapter only (the scan loop and
ledger are class-agnostic).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

import atlas_plain_rewrite as plain_rewrite

# The code below was split out of this file (change: split-large-modules).
# Every name is imported back, so `atlas_telegram.<name>` still works for
# the jobs, the health watch, the briefing and the tests.
# atlas_telegram_base puts common/ on sys.path.
from atlas_telegram_base import (
    _MODULE_DIR, _REPO_ROOT, TELEGRAM_VERSION, CONFIG_FILE,  # noqa: F401
    USER_AGENT, SCHEMA_SQL, DEFAULT_PROTOCOL_DIRS,  # noqa: F401
    DEFAULT_CHURN_DIRS, DEFAULT_DIGEST_BACKSTOP_HOURS,  # noqa: F401
    DEFAULT_GOVERNANCE_THRESHOLD, SIGNIFICANT, CHURN, CORE,  # noqa: F401
    NODE, NOISE, UNKNOWN, _ROOT_AREA, DEFAULT_AREA_MAP,  # noqa: F401
    DEFAULT_PALLET_MAP, DEFAULT_LIGHT_TOUCH_RATIO,  # noqa: F401
    _CHURN_AREA_WORDS, _CORE_AREA_WORDS, _CONV_PREFIX_RE,  # noqa: F401
    _COMMIT_NOISE_PREFIXES, _COMMIT_HIGH_PREFIXES,  # noqa: F401
    _RELEASE_KEYWORDS, _PROTOCOL_KEYWORDS, STATUS_DELIVERED,  # noqa: F401
    STATUS_FAILED, STATUS_SUPPRESSED, STATUS_SCRUB_REFUSED,  # noqa: F401
    STATUS_BRIEFED, STATUS_QUEUED, TRANSIENT_STATUSES,  # noqa: F401
    QUEUE_MAX_AGE_SECONDS, DEFAULT_RETRY_AFTER_SECONDS,  # noqa: F401
    QUEUE_BACKOFF_SECONDS, TIER_INSTANT, TIER_BRIEFING,  # noqa: F401
    TIER_SHADOW, STATUS_SHADOWED, STATUS_UNREGISTERED,  # noqa: F401
    DELIVERY_TIERS, NON_PAGING_STATUS, event_tier, _TERMINAL,  # noqa: F401
    FatalTelegramError, ScrubRefusal, _SECRET_VALUES,  # noqa: F401
    register_secret, redact, _now_epoch, run_id,  # noqa: F401
)
from atlas_telegram_render import (
    html_escape, _typography, _MONO_OPEN, _MONO_CLOSE,  # noqa: F401
    _BOLD_OPEN, _BOLD_CLOSE, _ITAL_OPEN, _ITAL_CLOSE,  # noqa: F401
    _TIME_OPEN, _TIME_CLOSE, _SENTINELS, _TIME_RE, rec, mono,  # noqa: F401
    bold, italic, _strip_mono, _html_spans, SEVERITY_MARK,  # noqa: F401
    Message, _gloss_text, _layout, _fit, _clip_words,  # noqa: F401
    render_html, render_plain, MINUS, plural, fmt_int,  # noqa: F401
    fmt_pct, fmt_change, fmt_tao, fmt_usd, _parse_time,  # noqa: F401
    time_fallback, fmt_time, fmt_date, subnet_names_from,  # noqa: F401
    live_db_path, subnet_label, subnet_tag, DEFAULT_LINKS,  # noqa: F401
    _URL_VALUE_RE, link, repo_slug, button, severity_for,  # noqa: F401
    _ACT_PARAMS, message_event,  # noqa: F401
)
from atlas_telegram_messages import (
    _repo_policy, classify_range, _dominant_area,  # noqa: F401
    _both_clocks_line, _pending_churn_rows, _digest_line,  # noqa: F401
    _area_class, _aggregate_areas, _compact, _area_churn,  # noqa: F401
    _pallet_domains, _conv_prefix, _filter_commits,  # noqa: F401
    _repo_verdict, _digest_details, _sentence_case,  # noqa: F401
    _tidy_subject, _repo_headline, _fold_extra_facts,  # noqa: F401
    _build_repo_event, _build_digest_event, _ordinal,  # noqa: F401
    _gate_crossing_event, DEFAULT_SIGNAL_BACKSTOP_HOURS,  # noqa: F401
    _SN_LINE_RE, _SHA12_RE, _ECON_IMPACT_LABEL,  # noqa: F401
    _ECON_DIRECTION_LABEL, _pending_signal_rows,  # noqa: F401
    _riding_digest, _subnet_label, _digest_items, _slot_repo,  # noqa: F401
    _entry_prices, _build_cluster_event,  # noqa: F401
    _build_watchlist_event, _WHAT_MAX, _WHY_MAX,  # noqa: F401
    _EVIDENCE_MAX, _clip, _build_econ_event,  # noqa: F401
    _build_signal_digest_event, _DIGEST_SOURCE_CLASS,  # noqa: F401
    digest_line_class, _PROVENANCE_WORDS, _NETUID_ITEM_RE,  # noqa: F401
    _PARAM_FETCH_LIMIT, _NETUID_LIST_CAP, parse_netuid_item,  # noqa: F401
    _param_event_id, _switch_body_line, BLOCKS_PER_DAY,  # noqa: F401
    U16_MAX, _u16_share, _sentence, _block_days, _param_value,  # noqa: F401
    _render_param_event,  # noqa: F401
)

import atlas_env  # noqa: E402  (shared plumbing: standard library only)
import atlas_store  # noqa: E402
from atlas_time import utc_now as _utc_now  # noqa: E402

# A Bot API reply is under 4 KiB. The read is cut here, not refused:
# the HTTP status already says if the message was accepted, and a
# refused reply would make the sender post the message again.
MAX_REPLY_BYTES = 1024 * 1024


def resolve(path: str, repo_root: Optional[str] = None) -> str:
    path = os.path.expanduser(path)
    root = _REPO_ROOT if repo_root is None else repo_root
    return path if os.path.isabs(path) else os.path.join(root, path)


# ---------------------------------------------------------------------------
# Config + credentials
# ---------------------------------------------------------------------------

def load_config(path: str = CONFIG_FILE) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError) as exc:
        raise FatalTelegramError("cannot load config %s: %s" % (path, exc))
    for key in ("credential_env_files", "bot_token_env", "alert_chat_id_env",
                "api_base", "db", "retry", "classes", "voice"):
        if key not in config:
            raise FatalTelegramError("config missing %r" % key)
    voice_maps(config)
    _check_briefing_tiers(config)
    return config


def _check_briefing_tiers(config: Dict[str, Any]) -> None:
    """Refuse a `briefing` tier while the briefing is off (change:
    alert-tier-trim). Such a class records every event as `briefed` and
    nothing ever carries it, so the operator hears nothing."""
    if (config.get("briefing") or {}).get("enabled"):
        return
    dead = sorted(name for name, spec in (config.get("classes") or {}).items()
                  if isinstance(spec, dict)
                  and spec.get("tier") == TIER_BRIEFING)
    if dead:
        raise FatalTelegramError(
            "class %s is at the briefing tier but the briefing is "
            "disabled; set the tier to instant or shadow"
            % ", ".join(dead))


def voice_maps(config: Dict[str, Any]) -> Tuple[Dict[str, str],
                                                Dict[str, str]]:
    """The REQUIRED voice maps (change: telegram-voice-overhaul): lexicon
    (concept -> the one approved word) and gloss (jargon term -> its one
    first-use parenthetical gloss), canon telegram/docs/voice.md section 2.
    Fail closed: a missing or malformed map refuses the render rather than
    falling back to untested code defaults."""
    voice = config.get("voice")
    if not isinstance(voice, dict):
        raise FatalTelegramError(
            "config missing 'voice' (lexicon + gloss maps are required; "
            "canon: telegram/docs/voice.md)")
    lexicon, gloss = voice.get("lexicon"), voice.get("gloss")
    for name, mapping in (("voice.lexicon", lexicon),
                          ("voice.gloss", gloss)):
        if (not isinstance(mapping, dict) or not mapping
                or not all(isinstance(k, str) and isinstance(v, str)
                           and k and v for k, v in mapping.items())):
            raise FatalTelegramError(
                "config %s must be a non-empty string map" % name)
    return lexicon, gloss


def load_env(config: Dict[str, Any]) -> Dict[str, str]:
    """The configured env files (the first file that holds a name wins),
    then the process environment. Nothing is registered for redaction
    here: `resolve_credentials` registers the bot token, the one value
    that must never reach a message."""
    return atlas_env.merged(
        [resolve(rel) for rel in config["credential_env_files"]])


def resolve_credentials(config: Dict[str, Any],
                        env: Optional[Dict[str, str]] = None
                        ) -> Tuple[str, str]:
    """Return (bot_token, alert_chat_id) or fail closed with guidance.

    The bot token is registered as a secret so it can never leak into a
    message body, error, or ledger record."""
    env = env if env is not None else load_env(config)
    token = (env.get(config["bot_token_env"]) or "").strip()
    chat_id = (env.get(config["alert_chat_id_env"]) or "").strip()
    if not token:
        raise FatalTelegramError(
            "no %s found in %s — the bot token is written by "
            "`hermes gateway setup`; point credential_env_files at that file"
            % (config["bot_token_env"], config["credential_env_files"]))
    if not chat_id:
        raise FatalTelegramError(
            "no %s found in %s — set it to the operator's numeric Telegram "
            "id (the alert target); see telegram/docs/operator-setup.md"
            % (config["alert_chat_id_env"], config["credential_env_files"]))
    register_secret(token)
    return token, chat_id


# ---------------------------------------------------------------------------
# Store / ledger (ATLAS-TG-005)
# ---------------------------------------------------------------------------

def _add_event_columns(connection: sqlite3.Connection) -> None:
    atlas_store.add_columns(connection, "events", (
        # change rotation-signal-gate: rows written before the tier
        # registry stay NULL, which readers MUST treat as "unrecorded"
        # and never back-fill as instant.
        ("tier", "TEXT"),
        # change plain-english-alerts: NULL for rows written before the
        # rewrite pass; `used`, `cached` or `fallback:<reason>` afterwards.
        ("rewrite", "TEXT"),
        ("rewrite_ms", "INTEGER"),
        # change alert-delivery-reliability: the sent text and the
        # Telegram message id, so the ledger shows what went out.
        ("text", "TEXT"),
        ("message_id", "INTEGER")))


# Run once each, in this order (common/atlas_store.py). Append only.
MIGRATIONS = (_add_event_columns,)


def open_store(db_path: str) -> sqlite3.Connection:
    return atlas_store.open_store(
        db_path, SCHEMA_SQL + plain_rewrite.CACHE_SQL, MIGRATIONS)


def open_source_ro(db_path: str) -> Optional[sqlite3.Connection]:
    """Open a source store read-only. Returns None if it does not exist
    yet (a source that has never run is 'no events', not an error)."""
    if not os.path.exists(db_path):
        return None
    return atlas_store.open_readonly(db_path)


def watermark_get(connection: sqlite3.Connection,
                  source: str) -> Optional[str]:
    row = connection.execute(
        "SELECT value FROM watermarks WHERE source = ?", (source,)).fetchone()
    return row[0] if row else None


def watermark_set(connection: sqlite3.Connection, source: str,
                  value: str) -> None:
    connection.execute(
        "INSERT INTO watermarks (source, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(source) DO UPDATE SET value = excluded.value, "
        "updated_at = excluded.updated_at",
        (source, value, _utc_now()))
    connection.commit()


def ledger_seen_recent(connection: sqlite3.Connection, event_id: str,
                       window_seconds: int) -> bool:
    """True if this event_id already reached a terminal state within the
    coalescing window (identity de-dup that prevents alert floods)."""
    row = connection.execute(
        "SELECT status, created_at FROM events WHERE event_id = ?",
        (event_id,)).fetchone()
    if row is None:
        return False
    status, created_at = row
    if status not in _TERMINAL:
        return False
    try:
        created = datetime.datetime.fromisoformat(created_at)
    except ValueError:
        return True
    age = (datetime.datetime.now(tz=datetime.timezone.utc)
           - created).total_seconds()
    return age <= window_seconds


def ledger_record(connection: sqlite3.Connection, event_id: str,
                  event_class: str, created_at: str, attempted_at: Optional[str],
                  status: str, retry_count: int,
                  final_failure: Optional[str],
                  tier: Optional[str] = None,
                  rewrite: Optional[str] = None,
                  rewrite_ms: Optional[int] = None,
                  text: Optional[str] = None,
                  message_id: Optional[int] = None) -> None:
    """Record one event's outcome. `tier` names the delivery tier that
    governed it (change: rotation-signal-gate), so the ledger stays a
    complete account of what was detected and why it was or was not sent.
    `rewrite` records whether the plain-English rewrite or the template
    was sent (change: plain-english-alerts)."""
    connection.execute(
        "INSERT INTO events (event_id, event_class, created_at, attempted_at, "
        "status, retry_count, final_failure, tier, rewrite, rewrite_ms, "
        "text, message_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(event_id) DO UPDATE SET attempted_at = excluded.attempted_at, "
        "status = excluded.status, retry_count = excluded.retry_count, "
        "final_failure = excluded.final_failure, tier = excluded.tier, "
        "rewrite = COALESCE(excluded.rewrite, events.rewrite), "
        "rewrite_ms = COALESCE(excluded.rewrite_ms, events.rewrite_ms), "
        "text = COALESCE(excluded.text, events.text), "
        "message_id = COALESCE(excluded.message_id, events.message_id)",
        (event_id, event_class, created_at, attempted_at, status,
         retry_count, redact(final_failure)[:400] if final_failure else None,
         tier, redact(rewrite)[:200] if rewrite else None, rewrite_ms,
         redact(text)[:4000] if text else None, message_id))
    connection.commit()


def ledger_collapsed_members(connection: sqlite3.Connection,
                             event: Dict[str, Any], status: str,
                             attempted_at: Optional[str], retry_count: int,
                             detail: Optional[str],
                             tier: Optional[str] = None) -> None:
    """Ledger every collapsed row against its own event id. The page uses
    the first member's id; the rest must still be recorded so replay and
    de-duplication stay per-fact."""
    for member_id in event.get("member_ids") or []:
        if member_id == event.get("event_id"):
            continue
        ledger_record(connection, member_id, event["event_class"],
                      event["created_at"], attempted_at, status,
                      retry_count, detail, tier=tier)


# ---------------------------------------------------------------------------
# Scrubber (ATLAS-TG-004) — refuse, never truncate
# ---------------------------------------------------------------------------

# Telegram-only exposure rules (audit B10). They are not in the shared
# redact(): MCP output and the ledger carry full hashes legitimately, but a
# phone message never needs a raw key-sized hex value, a LAN address or a
# home path.
_EXPOSURE_RULES: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"(?<![0-9A-Fa-f])(?:0x)?[0-9A-Fa-f]{64,}(?![0-9A-Fa-f])"),
     "raw 64-hex value"),
    (re.compile(r"(?<![\d.])(?:10(?:\.\d{1,3}){3}"
                r"|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}"
                r"|192\.168(?:\.\d{1,3}){2})(?![\d.]*\d)"),
     "private LAN IPv4 address"),
    (re.compile(r"(?<![\w/])/(?:home/[^\s/]+|root)(?![\w.-])"),
     "home directory path"),
]


def assert_sendable(text: str) -> None:
    """Raise ScrubRefusal if *text* would expose a secret or exceed the
    approved exposure policy. A registered secret (e.g. the bot token),
    any pinned redaction pattern, or a Telegram exposure rule triggers a
    refusal: the message is not sent at all, not sent-with-a-mask."""
    for value in _SECRET_VALUES:
        if value and value in text:
            raise ScrubRefusal("registered secret value present in message")
    if redact(text) != text:
        raise ScrubRefusal(
            "message matches a secret / over-exposure pattern")
    for pattern, label in _EXPOSURE_RULES:
        if pattern.search(text):
            raise ScrubRefusal(f"message contains a {label}")


def subnet_names(live_db: Optional[str]) -> Dict[int, str]:
    if not live_db:
        return {}
    conn = open_source_ro(resolve(live_db))
    if conn is None:
        return {}
    try:
        return subnet_names_from(conn)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Transport — Telegram Bot API sendMessage with bounded, observable retry
# ---------------------------------------------------------------------------

def _do_post(url: str, data: bytes, timeout: int) -> Tuple[int, str]:
    request = urllib.request.Request(
        url, data=data, method="POST",
        headers={"User-Agent": USER_AGENT,
                 "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(
                MAX_REPLY_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        # The Bot API explains a rejection in the body: a 429 carries
        # parameters.retry_after there. Return it instead of raising, so
        # the caller can honour it (change: alert-delivery-reliability).
        try:
            body = exc.read(MAX_REPLY_BYTES).decode("utf-8", "replace")
        except OSError:
            body = ""
        return exc.code, body


def _reply_fields(body: str) -> Tuple[Optional[int], Optional[float]]:
    """(message_id, retry_after) from a Bot API reply body, each None when
    absent or unparseable."""
    try:
        reply = json.loads(body)
    except (TypeError, ValueError):
        return None, None
    if not isinstance(reply, dict):
        return None, None
    message_id = None
    result = reply.get("result")
    if isinstance(result, dict) and isinstance(result.get("message_id"),
                                               int):
        message_id = result["message_id"]
    retry_after = None
    params = reply.get("parameters")
    if isinstance(params, dict) and isinstance(
            params.get("retry_after"), (int, float)):
        retry_after = float(params["retry_after"])
    return message_id, retry_after


def send_message(config: Dict[str, Any], token: str, chat_id: str,
                 text: str,
                 poster: Optional[Callable[[str, bytes, int], Tuple[int, str]]]
                 = None, parse_mode: Optional[str] = None,
                 buttons: Optional[List[Tuple[str, str]]] = None
                 ) -> Dict[str, Any]:
    """Attempt delivery with bounded retry. Returns a result dict with
    delivered/attempts/status/detail. Never raises for transport or API
    failures — those are the caller's recorded terminal outcomes. The
    token is in the URL and MUST NOT appear in any returned detail.
    `buttons` ride as an inline keyboard, two URL buttons per row."""
    poster = poster or _do_post
    register_secret(token)  # defensive: token is in the URL, never in output
    retry = config["retry"]
    max_attempts = int(retry["max_attempts"])
    retry_on = set(retry.get("retry_on_status", []))
    never_retry = set(retry.get("never_retry_on_status", []))
    backoff = retry.get("backoff_seconds", [1.0, 3.0])
    timeout = int(config.get("request_timeout_seconds", 20))
    url = "%s/bot%s/sendMessage" % (config["api_base"], token)
    fields = {"chat_id": chat_id, "text": text,
              "link_preview_options": json.dumps({"is_disabled": True})}
    if parse_mode:
        fields["parse_mode"] = parse_mode
    if buttons:
        rows = [[{"text": label, "url": url} for label, url in
                 buttons[i:i + 2]] for i in range(0, len(buttons), 2)]
        fields["reply_markup"] = json.dumps({"inline_keyboard": rows})
    payload = urllib.parse.urlencode(fields).encode("utf-8")

    attempts = 0
    last_detail = "no attempt made"
    last_status: Optional[int] = None
    while attempts < max_attempts:
        attempts += 1
        try:
            status, body = poster(url, payload, timeout)
            last_status = status
            if status == 200:
                message_id, _ra = _reply_fields(body)
                return {"delivered": True, "attempts": attempts,
                        "status": status, "detail": "ok",
                        "message_id": message_id}
            last_detail = redact("HTTP %s: %s" % (status, body))[:300]
            if status == 429:
                # Never retried inline: the queue waits retry_after.
                _mid, retry_after = _reply_fields(body)
                return {"delivered": False, "attempts": attempts,
                        "status": status, "detail": last_detail,
                        "retry_after": retry_after}
            if status in never_retry or status not in retry_on:
                break
        except urllib.error.HTTPError as exc:
            last_status = exc.code
            last_detail = redact("HTTP %s" % exc.code)[:300]
            if exc.code == 429:
                return {"delivered": False, "attempts": attempts,
                        "status": 429, "detail": last_detail,
                        "retry_after": None}
            if exc.code in never_retry or exc.code not in retry_on:
                break
        except (urllib.error.URLError, OSError, ValueError) as exc:
            last_detail = redact("transport error: %s" % exc)[:300]
        if attempts < max_attempts:
            time.sleep(backoff[min(attempts - 1, len(backoff) - 1)])
    return {"delivered": False, "attempts": attempts,
            "status": last_status, "detail": last_detail}


# ---------------------------------------------------------------------------
# Event adapters — read existing stores read-only, past a watermark
# ---------------------------------------------------------------------------
# Each returns (events, new_watermark). An event is a dict:
#   {event_id, event_class, created_at, text} plus optional keys:
#   html (rendered Telegram HTML body) and digest_range_ids (pending
#   churn cleared by the scan once the carrying event is DELIVERED).
# Adapters never mutate their source and never invent data. `ctx`
# carries the notifier's own store + config: {"config", "spec",
# "connection"}; adapters that need neither ignore it.


def _resolve_repo_watermark(conn: sqlite3.Connection,
                            watermark: Optional[str]) -> Optional[int]:
    """The repository-update watermark is the last-processed
    `change_ranges.id`. The pre-tiering deployment stored a head SHA —
    translate it once (its range's id, else reseed to the current max so
    a hex string is never int()'d and history is never replayed)."""
    if watermark is None:
        return None
    if watermark.isdigit():
        return int(watermark)
    row = conn.execute("SELECT id FROM change_ranges WHERE new_sha = ?",
                       (watermark,)).fetchone()
    if row is not None:
        return int(row[0])
    row = conn.execute("SELECT MAX(id) FROM change_ranges").fetchone()
    return int(row[0]) if row and row[0] is not None else 0


def read_live_spec(live_db: Optional[str]) -> Optional[Dict[str, Any]]:
    """Last-seen live runtime spec_version from livedata's store,
    read-only. None when unavailable — the caller degrades honestly.

    Paths are resolved against the Atlas repo root (same as source_db).
    Config stores relative paths like ``var/livedata/livedata.db``; the
    hourly systemd unit has no WorkingDirectory, so opening the relative
    path from cwd would miss the store and always report live unavailable.
    """
    if not live_db:
        return None
    conn = open_source_ro(resolve(live_db))
    if conn is None:
        return None
    try:
        rows = dict(conn.execute(
            "SELECT key, value FROM meta WHERE key IN "
            "('last_live_spec', 'last_live_spec_block')").fetchall())
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    spec = rows.get("last_live_spec")
    if spec is None:
        return None
    return {"spec_version": int(spec),
            "block": rows.get("last_live_spec_block")}


def repository_update_events(source_db: str, watermark: Optional[str],
                             ctx: Optional[Dict[str, Any]] = None
                             ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        wm_id = _resolve_repo_watermark(conn, watermark)
        columns = {row[1] for row in conn.execute(
            "PRAGMA table_info(change_ranges)")}
        spec_cols = (", prev_spec, new_spec"
                     if {"prev_spec", "new_spec"} <= columns
                     else ", NULL, NULL")
        rows = conn.execute(
            "SELECT id, prev_sha, new_sha, retrieved_at, non_fast_forward, "
            "commits_json, files_json, tags_json" + spec_cols +
            " FROM change_ranges WHERE id > ? ORDER BY id ASC LIMIT 50",
            (wm_id or 0,)).fetchall()
    finally:
        conn.close()

    ctx = ctx or {}
    config = ctx.get("config") or {}
    store: Optional[sqlite3.Connection] = ctx.get("connection")
    policy = _repo_policy(ctx)
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    live = read_live_spec((ctx.get("spec") or {}).get("live_db"))

    events: List[Dict[str, Any]] = []
    high = wm_id
    for (range_id, prev_sha, new_sha, _retrieved_at, non_ff, commits_json,
         files_json, tags_json, prev_spec, new_spec) in rows:
        high = range_id if high is None else max(high, range_id)
        files_data = json.loads(files_json)
        commits_data = json.loads(commits_json)
        rng = {"id": range_id, "prev_sha": prev_sha, "new_sha": new_sha,
               "non_fast_forward": bool(non_ff),
               "files": [item["path"] for item in files_data["files"]],
               "file_entries": files_data["files"],
               "files_truncated": bool(files_data["truncated"]),
               "commits": commits_data.get("commits", []),
               "commits_truncated": bool(commits_data.get("truncated")),
               "tags": json.loads(tags_json),
               "prev_spec": prev_spec, "new_spec": new_spec}
        tier = classify_range(rng, policy)
        if tier == CHURN and store is not None:
            # Durable BEFORE the watermark passes it (never dropped):
            # committed by the same connection's next commit, and
            # idempotent on re-scan if that commit never lands.
            store.execute(
                "INSERT OR IGNORE INTO pending_churn (range_id, prev_sha, "
                "new_sha, dominant_area, detected_at) VALUES (?, ?, ?, ?, ?)",
                (range_id, prev_sha, new_sha,
                 _dominant_area(rng["files"]), _utc_now()))
            continue
        if tier == CHURN:
            tier = SIGNIFICANT  # no durable store → never silently drop
        pending = _pending_churn_rows(store) if store is not None else []
        events.append(_build_repo_event(rng, live, pending, max_chars,
                                        policy, glosses, config))

    if not events and store is not None:
        # Backstop: pending churn must not linger forever waiting for a
        # significant alert to ride.
        pending = _pending_churn_rows(store)
        if pending:
            backstop = policy["digest_backstop_hours"] * 3600
            oldest = pending[0][3]
            try:
                age = (datetime.datetime.now(tz=datetime.timezone.utc)
                       - datetime.datetime.fromisoformat(oldest)
                       ).total_seconds()
            except ValueError:
                age = backstop + 1
            if age > backstop:
                events.append(_build_digest_event(pending, max_chars,
                                                  glosses))

    new_wm = str(high) if high is not None else watermark
    return events, new_wm


def _release_for_upgrade(repo_db: Optional[str], new_spec: int,
                         prev_spec: Optional[int] = None
                         ) -> Optional[Dict[str, Any]]:
    """The tracked repository ranges whose recorded spec delta covers this
    upgrade: release commit subject, top touched areas and (change:
    plain-english-alerts) the substantive commit subjects, so the upgrade
    alert can say what changed. With `prev_spec`, every range overlapping
    (prev_spec, new_spec] is read, oldest first, so an upgrade that skips
    versions still lists all of it. None when the store, table, or a
    matching range is absent; the caller states that rather than inventing
    repository facts."""
    if not repo_db:
        return None
    conn = open_source_ro(resolve(repo_db))
    if conn is None:
        return None
    try:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'change_ranges'").fetchone()
        if present is None:
            return None
        if prev_spec is None:
            rows = conn.execute(
                "SELECT commits_json, files_json FROM change_ranges "
                "WHERE prev_spec IS NOT NULL AND new_spec IS NOT NULL "
                "AND prev_spec < ? AND new_spec >= ? "
                "ORDER BY id DESC LIMIT 1", (new_spec, new_spec)).fetchall()
        else:
            rows = conn.execute(
                "SELECT commits_json, files_json FROM change_ranges "
                "WHERE prev_spec IS NOT NULL AND new_spec IS NOT NULL "
                "AND prev_spec < ? AND new_spec > ? "
                "ORDER BY id ASC LIMIT 8", (new_spec, prev_spec)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    commits: List[Dict[str, Any]] = []
    files: List[Any] = []
    try:
        for commits_json, files_json in rows:
            commits.extend((json.loads(commits_json) or {}).get("commits")
                           or [])
            files.extend((json.loads(files_json) or {}).get("files") or [])
        subject = str(commits[-1]["subject"]) if commits and prev_spec is None \
            else (str(commits[0]["subject"]) if commits else None)
    except (ValueError, TypeError, KeyError, IndexError):
        return None
    if not subject:
        return None
    counts: Dict[str, int] = {}
    for entry in files:
        path = entry.get("path") if isinstance(entry, dict) else None
        if not path:
            continue
        top = str(path).split("/", 1)[0]
        counts[top] = counts.get(top, 0) + 1
    areas = " · ".join("%s (%d)" % (name, count) for name, count in
                       sorted(counts.items(), key=lambda kv: -kv[1])[:3])
    changes = [_tidy_subject(c) for c in _filter_commits(commits)[:6]]
    return {"subject": subject, "areas": areas, "changes": changes,
            "commits": len(commits)}


def chain_runtime_upgrade_events(source_db: str, watermark: Optional[str],
                                 ctx: Optional[Dict[str, Any]] = None
                                 ) -> Tuple[List[Dict[str, Any]],
                                            Optional[str]]:
    """Live runtime upgrades recorded by livedata — the network actually
    changed, as opposed to the source-code repository moving."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        present = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND "
            "name = 'spec_upgrades'").fetchone()
        if present is None:
            return [], watermark  # livedata not migrated yet: no events
        last_id = int(watermark) if watermark else 0
        rows = conn.execute(
            "SELECT id, observed_at, prev_spec, new_spec, block_reference "
            "FROM spec_upgrades WHERE id > ? ORDER BY id ASC LIMIT 50",
            (last_id,)).fetchall()
    finally:
        conn.close()

    config = (ctx or {}).get("config") or {}
    spec = (ctx or {}).get("spec") or {}
    max_chars = int(config.get("message_max_chars", 3500))
    threshold = int(config.get("governance_threshold",
                               DEFAULT_GOVERNANCE_THRESHOLD))
    _lexicon, glosses = voice_maps(config)
    events: List[Dict[str, Any]] = []
    high = last_id
    for row_id, observed_at, prev_spec, new_spec, block in rows:
        high = max(high, int(row_id))
        crossed = prev_spec < threshold <= new_spec
        meaning = ("The network itself changed (was version %s), not only "
                   "the code on GitHub." % prev_spec)
        next_action = None
        if crossed:
            meaning += (" Governance spec %d is crossed: conviction-based "
                        "subnet ownership is now enforced." % threshold)
            next_action = ("review your subnet positions, because "
                           "conviction enforcement is live.")
        # One message explains the upgrade (change: pulse-briefing): the
        # matching repository range supplies the release subject and the
        # touched areas; its absence is stated, never guessed around.
        release = _release_for_upgrade(spec.get("repo_db"), new_spec,
                                       prev_spec)
        facts = [("Changes", plural(release["commits"], "commit")
                  if release else "not matched to a tracked repo range yet"),
                 ("When", fmt_time(observed_at))]
        touched = (["Release commit: %s" % rec(release["subject"])]
                   + (["Touched: %s" % rec(release["areas"])]
                      if release["areas"] else [])) if release else []
        body = ([bold("What changed")]
                + ["\u2022 " + rec(c) for c in release["changes"]]
                if release and release["changes"] else [])
        msg = Message(
            severity=severity_for("chain-runtime-upgrade",
                                  governance_crossed=crossed),
            headline="Bittensor just updated its software (version %s)" % new_spec,
            meaning=meaning, facts=facts, body=body,
            details=touched + ["Block %s" % fmt_int(block),
                               "Runtime spec %s → %s" % (prev_spec,
                                                         new_spec),
                               "Source: livedata spec record (live chain)"],
            next_action=next_action,
            buttons=button(config, "Subtensor releases",
                           "subtensor_releases"))
        events.append(message_event(
            msg, "chain-runtime-upgrade:%s" % row_id,
            "chain-runtime-upgrade", _utc_now(), max_chars, glosses))
    return events, (str(high) if high else watermark)


def schema_drift_events(source_db: str, watermark: Optional[str],
                        ctx: Optional[Dict[str, Any]] = None
                        ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """A provider reply stopped matching its pinned schema. livedata fails
    closed on drift (the operation reports live-unavailable until the
    pinned schema is updated), so every drift event carries its one
    follow-up. Reads integration_health read-only past a row-id watermark."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        last_id = int(watermark) if watermark else 0
        rows = conn.execute(
            "SELECT id, timestamp, provider, operation, detail FROM "
            "integration_health WHERE category = 'schema-drift' AND id > ? "
            "ORDER BY id ASC LIMIT 50", (last_id,)).fetchall()
    finally:
        conn.close()

    config = (ctx or {}).get("config") or {}
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    events: List[Dict[str, Any]] = []
    high = last_id
    for row_id, ts, provider, operation, detail in rows:
        high = max(high, int(row_id))
        name = provider_name(provider)
        msg = Message(
            severity="watch",
            headline="%s changed its reply format. %s is paused."
                     % (name, rec(operation)),
            meaning=("Atlas rejects the new replies rather than guess, so "
                     "this source shows n/a until the expected format is "
                     "updated."),
            facts=[("Since", fmt_time(ts))],
            details=["What changed: %s" % rec(_clip_words(detail or "n/a",
                                                          300)),
                     "Provider: %s · operation: %s" % (rec(provider),
                                                        rec(operation)),
                     "Source: livedata integration health"],
            next_action="update the pinned schema for %s %s under %s."
                        % (rec(provider), rec(operation),
                           mono("livedata/schemas/%s/" % rec(provider))))
        events.append(message_event(msg, "schema-drift:%s" % row_id,
                                    "schema-drift", _utc_now(), max_chars,
                                    glosses))
    return events, (str(high) if high else watermark)


_PROVIDER_NAMES = {"coingecko": "CoinGecko", "taostats": "TaoStats",
                   "taoswap": "TaoSwap", "finney-rpc": "The chain RPC"}


def provider_name(provider: Any) -> str:
    text = rec(provider)
    return _PROVIDER_NAMES.get(text.lower(), text)


def knowledge_ingestion_events(source_db: str, watermark: Optional[str],
                               ctx: Optional[Dict[str, Any]] = None
                               ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """A knowledge intake run added units (change: plain-english-alerts).
    The upgrade job ingests and activates a run itself, so the message
    states whether the run is already in use and asks for an action only
    when the audit trail shows the run was never activated."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        # intake_runs is keyed by run_id, a sortable "%Y%m%dT%H%M%SZ-hex"
        # string; lexicographic ordering is chronological, so the watermark
        # is the highest run_id already notified.
        rows = conn.execute(
            "SELECT run_id, intake_date, coverage_date FROM intake_runs "
            "WHERE run_id > ? ORDER BY run_id ASC LIMIT 50",
            (watermark or "",)).fetchall()
        staged_counts = {}
        activated = {}
        has_audit = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'audit'").fetchone() is not None
        for rid, _intake_date, _coverage_date in rows:
            staged_counts[rid] = conn.execute(
                "SELECT COUNT(*) FROM units WHERE run_id = ?",
                (rid,)).fetchone()[0]
            activated[rid] = bool(has_audit and conn.execute(
                "SELECT 1 FROM audit WHERE action = 'activate' AND "
                "detail LIKE ? LIMIT 1",
                ("run %s activated%%" % rid,)).fetchone())
    finally:
        conn.close()

    config = (ctx or {}).get("config") or {}
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    events: List[Dict[str, Any]] = []
    high = watermark
    for rid, intake_date, coverage in rows:
        high = rid
        staged = staged_counts[rid]
        details = ["Run %s" % mono(rid), "Ingested %s" % rec(intake_date),
                   "Source: knowledge intake store"]
        if staged > 0:
            in_use = activated.get(rid, False)
            if not in_use:
                details.append("Activate: %s" % mono(
                    "python3 knowledge/atlas_kb.py activate --run %s" % rid))
            msg = Message(
                severity=severity_for("knowledge-ingestion",
                                      staged=0 if in_use else staged),
                headline="Atlas learned %s new Bittensor fact%s"
                         % (fmt_int(staged), "" if staged == 1 else "s"),
                meaning=("They are already in use. Nothing for you to do."
                         if in_use else
                         "They are saved but not switched on yet."),
                facts=[("Covers", "up to %s" % rec(coverage))],
                details=details,
                next_action=None if in_use else
                "review the new facts, then activate them.")
        else:
            msg = Message(
                severity=severity_for("knowledge-ingestion", staged=0),
                headline="Knowledge check finished, nothing new",
                facts=[("Covers", "up to %s" % rec(coverage))],
                details=details)
        events.append(message_event(msg, "knowledge-ingestion:%s" % rid,
                                    "knowledge-ingestion", _utc_now(),
                                    max_chars, glosses))
    return events, high


DEFAULT_GATE_COOLDOWN_HOURS = 24


def _gate_cooldown_active(store: Optional[sqlite3.Connection],
                          netuid: int, hours: float) -> bool:
    """True when a gate-crossing alert for this netuid was DELIVERED
    within the cooldown window (per-netuid paging damper — recorded
    events are never dropped, only not paged)."""
    if store is None or hours <= 0:
        return False
    cutoff = (datetime.datetime.now(tz=datetime.timezone.utc)
              - datetime.timedelta(hours=hours)).isoformat()
    row = store.execute(
        "SELECT 1 FROM events WHERE event_class = 'gate-crossing' AND "
        "status = ? AND event_id LIKE ? AND attempted_at >= ? LIMIT 1",
        (STATUS_DELIVERED, "gate-crossing:%d:%%" % netuid,
         cutoff)).fetchone()
    return row is not None


def gate_crossing_events(source_db: str, watermark: Optional[str],
                         ctx: Optional[Dict[str, Any]] = None
                         ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Confirmed emission-gate crossings recorded by livedata (change:
    gate-crossing-signal) — a subnet's demand share crossed the spec-440
    gate bar, an economic cliff in either direction. Instant tier with a
    per-netuid cooldown: events inside the cooldown are recorded in the
    delivery ledger as suppressed, never dropped. The share is
    read from chain storage at the gate block, like the bar (change:
    live-data-correctness); the body names the source."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'gate_events'").fetchone()
        if present is None:
            return [], watermark  # gate signal not deployed yet
        last_id = int(watermark) if watermark else 0
        # prev_theta and the bar-mode columns arrived with network-drift-443;
        # a store written before that migration simply reports them NULL and
        # the body then asserts neither a mode nor a movement.
        event_cols = {r[1] for r in
                      conn.execute("PRAGMA table_info(gate_events)")}
        has_prev = "prev_theta" in event_cols
        has_hover = "hovering" in event_cols
        # Eligibility arrived with rotation-signal-gate. A store written
        # before it reports NULL, which reads as eligible: those crossings
        # were already pageable under the previous contract and must not be
        # swallowed by the upgrade.
        has_eligibility = "eligibility" in event_cols
        state_cols = {r[1] for r in
                      conn.execute("PRAGMA table_info(gate_state)")}
        has_mode = {"bar_mode", "rank", "q"} <= state_cols

        def _at_event(column: str) -> str:
            """The gate observation in force when the crossing was recorded
            — a crossing must stay interpretable with the mode of its own
            pass, not whatever the bar is doing today."""
            if not has_mode:
                return "NULL"
            return ("(SELECT s.%s FROM gate_state s "
                    " WHERE s.observed_at <= e.observed_at "
                    " ORDER BY s.id DESC LIMIT 1)" % column)

        names = subnet_names_from(conn)
        has_panel = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'panel_snapshot'").fetchone() is not None

        def _price_at(netuid: int, block: Any) -> Optional[float]:
            """Alpha price from the panel snapshot at the crossing's block,
            else the latest at or below it. A recorded row, not a guess."""
            if not has_panel or block is None:
                return None
            row = conn.execute(
                "SELECT moving_price_tao FROM panel_snapshot WHERE "
                "netuid = ? AND block_number <= ? AND moving_price_tao > 0 "
                "ORDER BY block_number DESC, id DESC LIMIT 1",
                (netuid, block)).fetchone()
            return float(row[0]) if row else None

        rows = conn.execute(
            "SELECT e.id, e.observed_at, e.netuid, e.direction, e.share, "
            "e.theta, e.prev_side, e.emission_enabled, e.block_number, "
            + ("e.prev_theta, " if has_prev else "NULL, ")
            + ("e.hovering, " if has_hover else "NULL, ")
            + _at_event("bar_mode") + ", "
            + _at_event("rank") + ", "
            + _at_event("q") + ", "
            + ("COALESCE(e.eligibility, 'eligible')" if has_eligibility
               else "'eligible'") +
            " FROM gate_events e "
            "WHERE e.id > ? ORDER BY e.id ASC LIMIT 50",
            (last_id,)).fetchall()
        prices = {row[0]: _price_at(row[2], row[8]) for row in rows}
    finally:
        conn.close()

    ctx = ctx or {}
    config = ctx.get("config") or {}
    spec = ctx.get("spec") or {}
    store: Optional[sqlite3.Connection] = ctx.get("connection")
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    cooldown_hours = float(spec.get("cooldown_hours",
                                    DEFAULT_GATE_COOLDOWN_HOURS))

    events: List[Dict[str, Any]] = []
    high = last_id
    for (row_id, observed_at, netuid, direction, share, theta,
         _prev_side, emission_enabled, block_number, prev_theta, hovering,
         bar_mode, bar_rank, bar_q, eligibility) in rows:
        event_id = "gate-crossing:%d:%d" % (netuid, row_id)
        # Durability guard (change: rotation-signal-gate). A crossing that
        # has not settled yet is left for a later scan and the watermark
        # STOPS here, so it is reconsidered rather than lost. A crossing
        # settled as reversed is recorded and skipped: at a rank-pinned bar
        # the marginal subnet oscillates by construction, and an
        # oscillation is a state for the briefing, not a pair of pages.
        if eligibility == "pending":
            break
        high = max(high, int(row_id))
        if eligibility == "reversed":
            if store is not None:
                ledger_record(store, event_id, "gate-crossing", observed_at,
                              _utc_now(), STATUS_SUPPRESSED, 0,
                              "reversed inside the durability window",
                              tier=ctx.get("tier"))
            continue
        if hovering and store is not None:
            # A flagged hoverer's crossings are recorded, never paged
            # (change: pulse-briefing): the briefing reports them as a
            # count instead of an alert per wobble.
            ledger_record(store, event_id, "gate-crossing", observed_at,
                          _utc_now(), STATUS_SUPPRESSED, 0,
                          "hovering subnet")
            continue
        if store is not None and _gate_cooldown_active(
                store, netuid, cooldown_hours):
            ledger_record(store, event_id, "gate-crossing", observed_at,
                          _utc_now(), STATUS_SUPPRESSED, 0,
                          "per-netuid cooldown (%gh)" % cooldown_hours)
            continue
        events.append(_gate_crossing_event(
            event_id, observed_at, netuid, direction, share, theta,
            emission_enabled, block_number, prev_theta, bar_mode, bar_rank,
            bar_q, prices.get(row_id), names, config, max_chars, glosses))
    return events, (str(high) if high else watermark)


def fleet_signal_events(source_db: str, watermark: Optional[str],
                        ctx: Optional[Dict[str, Any]] = None
                        ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Fleet signal queue → tiered notifier events. Instant classes page
    (with class-specific ledger dedup via their fleet dedup keys); digest
    rows are persisted durably in pending_signal BEFORE the watermark
    passes them, ride the next instant fleet alert, and are flushed by a
    backstop digest — never paged, never dropped (churn mechanics)."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'signal_events'").fetchone()
        if present is None:
            return [], watermark  # fleet-signals not deployed yet
        last_id = int(watermark) if watermark else 0
        rows = conn.execute(
            "SELECT id, class, tier, netuid, term, dedup_key, payload_json, "
            "created_at FROM signal_events WHERE id > ? ORDER BY id ASC "
            "LIMIT 50", (last_id,)).fetchall()

        ctx = ctx or {}
        config = ctx.get("config") or {}
        spec = ctx.get("spec") or {}
        store: Optional[sqlite3.Connection] = ctx.get("connection")
        max_chars = int(config.get("message_max_chars", 3500))
        _lexicon, glosses = voice_maps(config)
        names = subnet_names(live_db_path(config))

        events: List[Dict[str, Any]] = []
        high = last_id
        for (row_id, event_class, tier, _netuid, _term, dedup_key,
             payload_json, created_at) in rows:
            high = max(high, int(row_id))
            payload = json.loads(payload_json)
            if tier != "instant":
                # A digest line takes its source class's tier (change:
                # alert-tier-trim). An unknown source or a line whose
                # class does not resolve to instant is never kept.
                source = digest_line_class(dedup_key)
                if (source is None or event_tier(config, spec, source)
                        != TIER_INSTANT):
                    continue
                line = redact(str(payload.get("line") or ""))[:200]
                if store is not None and line:
                    store.execute(
                        "INSERT OR IGNORE INTO pending_signal (event_row_id, "
                        "line, detected_at) VALUES (?, ?, ?)",
                        (row_id, line, _utc_now()))
                continue
            pending = _pending_signal_rows(store) if store is not None else []
            if event_class == "narrative-cluster":
                events.append(_build_cluster_event(
                    conn, row_id, payload, created_at, dedup_key, pending,
                    max_chars, glosses, names, config))
            elif event_class == "watchlist":
                events.append(_build_watchlist_event(
                    conn, row_id, payload, created_at, dedup_key, pending,
                    max_chars, glosses, names, config))
            else:  # econ-code (and any future instant class: fail visible)
                events.append(_build_econ_event(
                    conn, row_id, payload, created_at, dedup_key, pending,
                    max_chars, glosses, names, config))

        if not events and store is not None:
            pending = _pending_signal_rows(store)
            if pending:
                backstop = float(spec.get(
                    "digest_backstop_hours",
                    DEFAULT_SIGNAL_BACKSTOP_HOURS)) * 3600
                oldest = pending[0][2]
                try:
                    age = (datetime.datetime.now(tz=datetime.timezone.utc)
                           - datetime.datetime.fromisoformat(oldest)
                           ).total_seconds()
                except ValueError:
                    age = backstop + 1
                if age > backstop:
                    events.append(_build_signal_digest_event(
                        pending, max_chars, glosses, names))
        return events, (str(high) if high else watermark)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Chain-parameter change (change: network-drift-443) — a root-settable knob
# that governs network economics moved. Rare and unconditionally material,
# so: instant tier, NO cooldown, no digest. Suppressing the second flip of a
# switch like `BasketTradingEnabled` would be the wrong failure.
# ---------------------------------------------------------------------------

def chain_parameter_change_events(source_db: str, watermark: Optional[str],
                                  ctx: Optional[Dict[str, Any]] = None
                                  ) -> Tuple[List[Dict[str, Any]],
                                             Optional[str]]:
    """Root-settable chain parameters that changed value, recorded by
    livedata. Reads the transition table read-only past this class's own
    watermark, independent of every other class.

    Netuid-keyed items sharing one (item, reference block) collapse into
    a single page. Each underlying row still has its own event id so the
    delivery ledger records every fact.
    """
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'chain_param_events'").fetchone()
        if present is None:
            return [], watermark  # watch not deployed yet
        last_id = int(watermark) if watermark else 0
        rows = conn.execute(
            "SELECT id, item, prev_value, new_value, prev_provenance, "
            "new_provenance, observed_at, block_number "
            "FROM chain_param_events WHERE id > ? ORDER BY id ASC LIMIT ?",
            (last_id, _PARAM_FETCH_LIMIT)).fetchall()
    finally:
        conn.close()

    ctx = ctx or {}
    config = ctx.get("config") or {}
    spec = ctx.get("spec") or {}
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    governs = dict(spec.get("governs") or {})
    display = dict(spec.get("display") or {})
    names = subnet_names(source_db)

    grouped: Dict[Tuple[Any, ...], List[Any]] = {}
    order: List[Tuple[Any, ...]] = []
    high = last_id
    for row in rows:
        row_id, item, prev_value, new_value, prev_prov, new_prov, \
            observed_at, block_number = row
        high = max(high, int(row_id))
        base_item, netuid = parse_netuid_item(item)
        if netuid is None:
            key: Tuple[Any, ...] = ("global", int(row_id))
        else:
            key = ("netuid", base_item, block_number)
        if key not in grouped:
            order.append(key)
            grouped[key] = []
        grouped[key].append(row)

    events: List[Dict[str, Any]] = []
    for key in order:
        group = grouped[key]
        first = group[0]
        row_id, item, prev_value, new_value, prev_prov, new_prov, \
            observed_at, block_number = first
        member_ids = [_param_event_id(int(r[0])) for r in group]
        netuids: Optional[List[int]] = None
        if key[0] == "netuid":
            parsed = [parse_netuid_item(r[1]) for r in group]
            netuids = sorted(n for _base, n in parsed if n is not None)
            # Shared direction: all rows in the group share one block and
            # one item; mixed values are stated as-is from the first row
            # plus a count of each.
            values = {(r[2], r[3]) for r in group}
            if len(values) == 1:
                prev_value, new_value = next(iter(values))
            else:
                on_count = sum(1 for r in group if r[3] == "true")
                off_count = len(group) - on_count
                prev_value, new_value = (
                    "mixed",
                    "%d on, %d off" % (on_count, off_count))
            item = key[1]
        plain, html, _next, buttons, message = _render_param_event(
            item, prev_value, new_value, prev_prov, new_prov,
            observed_at, block_number, governs, max_chars, glosses,
            netuids=netuids, names=names, config=config, display=display)
        event: Dict[str, Any] = {
            "event_id": member_ids[0],
            "event_class": "chain-parameter-change",
            "created_at": _utc_now(), "text": plain, "html": html,
            "buttons": buttons, "message": message.to_dict()}
        if len(member_ids) > 1:
            event["member_ids"] = member_ids
        events.append(event)
    return events, (str(high) if high else watermark)


def subnet_registry_events(source_db: str, watermark: Optional[str],
                           ctx: Optional[Dict[str, Any]] = None
                           ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Netuid set and chain-name changes between consecutive panel
    snapshots (change: pulse-briefing). The first snapshot seeds the set
    silently; each later snapshot pass diffs against the one before it."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    try:
        present = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND "
            "name = 'panel_snapshot'").fetchone()
        if present is None:
            return [], watermark  # snapshot not deployed yet
        blocks = [r[0] for r in conn.execute(
            "SELECT DISTINCT block_number FROM panel_snapshot "
            "WHERE block_number IS NOT NULL ORDER BY block_number")]
        if not blocks:
            return [], watermark
        if watermark is None:
            return [], str(blocks[-1])  # first snapshot seeds silently
        last_seen = int(watermark)

        def snap(block):
            return {r[0]: r[1] for r in conn.execute(
                "SELECT netuid, name FROM panel_snapshot "
                "WHERE block_number = ?", (block,))}

        pending = [b for b in blocks if b > last_seen]
        events: List[Dict[str, Any]] = []
        config = (ctx or {}).get("config") or {}
        max_chars = int(config.get("message_max_chars", 3500))
        _lexicon, glosses = voice_maps(config)
        prev_block = max((b for b in blocks if b <= last_seen),
                         default=None)
        for block in pending[:10]:
            if prev_block is None:
                prev_block = block
                continue
            prev, cur = snap(prev_block), snap(block)
            changes = []
            for netuid in sorted(set(cur) - set(prev)):
                changes.append((netuid, "registered", None,
                                cur.get(netuid)))
            for netuid in sorted(set(prev) - set(cur)):
                changes.append((netuid, "deregistered", prev.get(netuid),
                                None))
            for netuid in sorted(set(prev) & set(cur)):
                if (prev.get(netuid) or "") != (cur.get(netuid) or ""):
                    changes.append((netuid, "renamed", prev.get(netuid),
                                    cur.get(netuid)))
            for netuid, kind, old_name, new_name in changes:
                if kind == "renamed":
                    headline = 'Subnet %d renamed: "%s" → "%s"' % (
                        netuid, rec(old_name or "n/a"),
                        rec(new_name or "n/a"))
                elif kind == "registered":
                    headline = "Subnet %d registered%s" % (
                        netuid, (': "%s"' % rec(new_name)) if new_name
                        else "")
                else:
                    headline = "Subnet %d deregistered%s" % (
                        netuid, (' (was "%s")' % rec(old_name)) if old_name
                        else "")
                msg = Message(severity=severity_for("subnet-registry"),
                              headline=headline,
                              details=["Blocks %s → %s" % (
                                  fmt_int(prev_block), fmt_int(block)),
                                  "Source: panel snapshot"])
                # A rename has no action behind it: its own class, which
                # the registry shadows (change: alert-tier-trim).
                events.append(message_event(
                    msg, "subnet-registry:%s:%s:%s" % (block, netuid, kind),
                    "subnet-rename" if kind == "renamed"
                    else "subnet-registry", _utc_now(), max_chars, glosses))
            prev_block = block
        new_wm = str(pending[:10][-1]) if pending else watermark
        return events, new_wm
    finally:
        conn.close()


_FAIL_CLOSED_COMPONENTS = (
    # (component label, table with good observations, provider filter)
    ("gate poll", "gate_state", "finney-rpc"),
    ("chain-parameter watch", "chain_params", "finney-rpc"),
)
# component -> (what Atlas cannot read, which alerts pause)
_FAIL_CLOSED_WORDS = {
    "gate poll": ("the emission bar", "Bar-crossing"),
    "chain-parameter watch": ("chain settings", "Chain setting"),
}


def fail_closed_events(source_db: str, watermark: Optional[str],
                       ctx: Optional[Dict[str, Any]] = None
                       ) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """One page per outage when a component has recorded only failures
    for longer than the configured window (change: pulse-briefing). The
    outage is keyed by its first failure, so a persisting outage never
    pages twice; recovery re-arms the key."""
    conn = open_source_ro(source_db)
    if conn is None:
        return [], watermark
    ctx = ctx or {}
    config = ctx.get("config") or {}
    spec = ctx.get("spec") or {}
    store: Optional[sqlite3.Connection] = ctx.get("connection")
    window_hours = float(spec.get("window_hours", 6))
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(hours=window_hours)).isoformat()
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    events: List[Dict[str, Any]] = []
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "integration_health" not in tables:
            return [], watermark
        for component, table, provider in _FAIL_CLOSED_COMPONENTS:
            if table not in tables:
                continue
            last_good = conn.execute(
                "SELECT MAX(observed_at) FROM %s" % table).fetchone()[0]
            if last_good is not None and last_good > cutoff:
                continue  # observed inside the window: healthy
            first_fail = conn.execute(
                "SELECT MIN(timestamp) FROM integration_health "
                "WHERE provider = ? AND category = 'provider-failure' "
                "AND timestamp > COALESCE(?, '')",
                (provider, last_good)).fetchone()[0]
            if first_fail is None or first_fail > cutoff:
                continue  # no failure record, or not yet a whole window
            event_id = "fail-closed:%s:%s" % (table, first_fail)
            if store is not None and store.execute(
                    "SELECT 1 FROM events WHERE event_id = ?",
                    (event_id,)).fetchone():
                continue  # this outage already paged once
            what, paused = _FAIL_CLOSED_WORDS.get(
                component, (component, "Related"))
            msg = Message(
                severity=severity_for("fail-closed"),
                headline="Atlas can't read %s (%g+ hours)" % (
                    what, window_hours),
                meaning="The %s has recorded only failures since %s. %s "
                        "alerts are paused until it recovers." % (
                            component, fmt_time(first_fail), paused),
                facts=[("Last good reading",
                        fmt_time(last_good, "r") if last_good
                        else "none recorded")],
                details=["First failure %s" % rec(first_fail),
                         "Last good observation %s" % rec(
                             last_good or "none recorded"),
                         "Source: livedata integration health"],
                next_action="check the chain RPC from the Pi: %s"
                            % mono("python3 livedata/atlas_live.py "
                                   "poll-gate"))
            events.append(message_event(msg, event_id, "fail-closed",
                                        _utc_now(), max_chars, glosses))
    finally:
        conn.close()
    return events, watermark


_ADAPTERS: Dict[str, Callable[..., Tuple[List[Dict[str, Any]],
                                         Optional[str]]]] = {
    "chain-runtime-upgrade": chain_runtime_upgrade_events,
    "chain-parameter-change": chain_parameter_change_events,
    "subnet-registry": subnet_registry_events,
    "fail-closed": fail_closed_events,
    "gate-crossing": gate_crossing_events,
    "fleet-signal": fleet_signal_events,
    "repository-update": repository_update_events,
    "schema-drift": schema_drift_events,
    "knowledge-ingestion": knowledge_ingestion_events,
}


# ---------------------------------------------------------------------------
# Delivery of one event — the isolation boundary lives in the caller
# ---------------------------------------------------------------------------

WITHHELD_CLASS = "scrub-withheld"


def withheld_event(config: Dict[str, Any], event_class: str,
                   event_id: str) -> Dict[str, Any]:
    """A fixed notice for an alert the scrubber refused (change:
    alert-delivery-reliability). It carries the class and event id only,
    never any of the refused text, so it cannot itself be refused."""
    msg = Message(
        severity=severity_for(WITHHELD_CLASS),
        headline="Atlas held back one alert",
        meaning="A %s alert was not sent because its text matched the "
                "secret filter. Nothing from it was sent." % rec(event_class),
        facts=[("Event", mono(event_id))],
        next_action="read it in the ledger on the Pi: %s" % mono(
            "python3 telegram/atlas_telegram.py status"))
    return message_event(msg, "withheld:%s" % event_id, WITHHELD_CLASS,
                         _utc_now(),
                         int(config.get("message_max_chars", 3500)), None)


def deliver_event(connection: sqlite3.Connection, config: Dict[str, Any],
                  token: str, chat_id: str, event: Dict[str, str],
                  poster: Optional[Callable[..., Tuple[int, str]]] = None,
                  tier: Optional[str] = None) -> str:
    """Scrub → send → record. Returns the terminal status. Any transport
    failure is turned into a recorded 'failed' outcome, not an exception."""
    event_id = event["event_id"]
    event_class = event["event_class"]
    created_at = event["created_at"]
    window = int(config.get("coalesce_window_seconds", 3600))

    if ledger_seen_recent(connection, event_id, window):
        return STATUS_SUPPRESSED
    if connection.execute("SELECT 1 FROM pending_send WHERE event_id = ?",
                          (event_id,)).fetchone():
        return STATUS_QUEUED  # already waiting for a retry: never twice

    max_chars = int(config.get("message_max_chars", 3500))
    text = (event["text"] or "")[:max_chars]
    # HTML bodies are sized by the renderer and are NEVER sliced here —
    # a post-render cut can split a tag/entity and 400 the send. An
    # oversized HTML body (renderer contract breach) demotes to plain.
    html = event.get("html") if config.get("parse_mode") == "HTML" else None
    if html and len(html) > max_chars:
        html = None
    try:
        assert_sendable(text)
        if html:
            assert_sendable(html)
    except ScrubRefusal as refusal:
        ledger_record(connection, event_id, event_class, created_at,
                      _utc_now(), STATUS_SCRUB_REFUSED, 0, str(refusal),
                      rewrite=event.get("rewrite"),
                      rewrite_ms=event.get("rewrite_ms"))
        if event_class != WITHHELD_CLASS:
            deliver_event(connection, config, token, chat_id,
                          withheld_event(config, event_class, event_id),
                          poster=poster, tier=TIER_INSTANT)
        return STATUS_SCRUB_REFUSED

    hold = rate_limited_until(connection)
    if hold is not None:
        # A 429 is in force: queue without touching Telegram.
        result = {"delivered": False, "attempts": 0, "status": 429,
                  "detail": "held: rate limited",
                  "retry_after": max(hold - _now_epoch(), 1.0)}
        fallback_note = None
    else:
        result, fallback_note = send_with_fallback(
            config, token, chat_id, text, html, event.get("buttons") or [],
            poster=poster)
        if result.get("status") == 429:
            set_rate_limit(connection, result)

    if result["delivered"]:
        ledger_record(connection, event_id, event_class, created_at,
                      _utc_now(), STATUS_DELIVERED, result["attempts"],
                      fallback_note, tier=tier,
                      rewrite=event.get("rewrite"),
                      rewrite_ms=event.get("rewrite_ms"), text=text,
                      message_id=result.get("message_id"))
        return STATUS_DELIVERED
    if is_transient(result) and _queueable(event):
        queue_send(connection, event, text, html, tier, result)
        ledger_record(connection, event_id, event_class, created_at,
                      _utc_now(), STATUS_QUEUED, result["attempts"],
                      result["detail"], tier=tier,
                      rewrite=event.get("rewrite"),
                      rewrite_ms=event.get("rewrite_ms"))
        return STATUS_QUEUED
    ledger_record(connection, event_id, event_class, created_at, _utc_now(),
                  STATUS_FAILED, result["attempts"], result["detail"],
                  tier=tier, rewrite=event.get("rewrite"),
                  rewrite_ms=event.get("rewrite_ms"))
    return STATUS_FAILED


# ---------------------------------------------------------------------------
# Durable retry queue (change: alert-delivery-reliability)
# ---------------------------------------------------------------------------
# A message that fails for a transient reason (network, 5xx, 429) is kept
# with its rendered text, HTML and buttons, and resent as-is by the next
# scan or health run: never rewritten again, never re-rendered. Digest
# events are not queued: their lines already wait durably in pending_churn
# and pending_signal, which clear only on delivery.

def is_transient(result: Dict[str, Any]) -> bool:
    """A failure a later run may fix: no HTTP status (network) or a
    status in TRANSIENT_STATUSES."""
    if result.get("delivered"):
        return False
    status = result.get("status")
    return status is None or status in TRANSIENT_STATUSES


def _queueable(event: Dict[str, Any]) -> bool:
    """Digests and briefing parts own their catch-up: their content waits
    in its own durable state, so the queue must not hold a second copy."""
    return not (event.get("digest_range_ids")
                or event.get("digest_signal_ids")
                or event.get("no_queue"))


def _next_attempt(result: Dict[str, Any], now: float) -> float:
    if result.get("status") == 429:
        return now + float(result.get("retry_after")
                           or DEFAULT_RETRY_AFTER_SECONDS)
    return now + QUEUE_BACKOFF_SECONDS


def queue_send(connection: sqlite3.Connection, event: Dict[str, Any],
               text: str, html: Optional[str], tier: Optional[str],
               result: Dict[str, Any]) -> None:
    now = _now_epoch()
    connection.execute(
        "INSERT OR IGNORE INTO pending_send (event_id, event_class, "
        "created_at, first_attempt_at, next_attempt_at, attempts, text, "
        "html, buttons, tier) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (event["event_id"], event["event_class"], event["created_at"], now,
         _next_attempt(result, now), int(result.get("attempts") or 1),
         text, html, json.dumps([list(b) for b in
                                 (event.get("buttons") or [])]), tier))
    connection.commit()


HANDED_OVER = (STATUS_DELIVERED, STATUS_QUEUED, STATUS_SUPPRESSED,
               STATUS_SCRUB_REFUSED)


def send_alert(msg: "Message", event_class: str,
               event_id: Optional[str] = None,
               config: Optional[Dict[str, Any]] = None,
               poster: Optional[Callable[..., Tuple[int, str]]] = None
               ) -> bool:
    """The one send path for senders outside the scan: the probe, the
    upgrade job, the health watch and the unit failure notifier (change:
    alert-delivery-reliability). Ledger, scrubber, withheld notice and
    retry queue all apply. The default event id hashes the rendered text,
    so an identical message inside the coalescing window is not resent.
    True when the message is handed over: delivered, queued for retry,
    a duplicate, or refused with its withheld notice sent. Those are all
    final for the caller. Raises FatalTelegramError on bad config or
    credentials."""
    config = config or load_config()
    token, chat_id = resolve_credentials(config)
    max_chars = int(config.get("message_max_chars", 3500))
    _lexicon, glosses = voice_maps(config)
    if event_id is None:
        digest = hashlib.sha256(
            render_plain(msg, max_chars, glosses).encode("utf-8"))
        event_id = "%s:%s" % (event_class, digest.hexdigest()[:16])
    event = message_event(msg, event_id, event_class, _utc_now(), max_chars,
                          glosses)
    try:
        connection = open_store(resolve(config["db"]))
        try:
            status = deliver_event(connection, config, token, chat_id,
                                   event, poster=poster, tier=TIER_INSTANT)
        finally:
            connection.close()
    except sqlite3.Error as exc:
        # A locked or broken store is not handed over: the caller keeps
        # its own retry (the probe's state, the upgrade job's pending slot).
        print("telegram: store unavailable: %s" % redact(str(exc)),
              file=sys.stderr)
        return False
    return status in HANDED_OVER


def rate_limited_until(connection: sqlite3.Connection) -> Optional[float]:
    """Epoch until which Telegram asked us to stop, or None."""
    row = connection.execute(
        "SELECT value FROM meta WHERE key = 'rate_limited_until'").fetchone()
    try:
        until = float(row[0]) if row else None
    except ValueError:
        return None
    return until if until is not None and until > _now_epoch() else None


def set_rate_limit(connection: sqlite3.Connection,
                   result: Dict[str, Any]) -> None:
    until = _next_attempt(result, _now_epoch())
    connection.execute(
        "INSERT INTO meta (key, value) VALUES ('rate_limited_until', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (repr(until),))
    connection.commit()


def late_prefix(created_at: str) -> Tuple[str, str]:
    """(plain, html) line naming when a late message's event was
    detected, so a retried alert never reads as current."""
    line = "Late send. Detected " + fmt_time(created_at)
    return (_strip_mono(line) + "\n\n",
            "<i>" + _html_spans(line) + "</i>\n\n")


def flush_pending_sends(connection: sqlite3.Connection,
                        config: Dict[str, Any], token: str, chat_id: str,
                        poster: Optional[Callable[..., Tuple[int, str]]]
                        = None) -> Dict[str, int]:
    """Retry queued messages in order. Drops rows past the 24 h window as
    failed. Stops at the first 429 and defers the rest of the queue by
    its retry_after. Never raises for a send failure."""
    counts = {"delivered": 0, "requeued": 0, "expired": 0, "failed": 0}
    now = _now_epoch()
    held = rate_limited_until(connection) is not None
    rows = connection.execute(
        "SELECT id, event_id, event_class, created_at, first_attempt_at, "
        "next_attempt_at, attempts, text, html, buttons, tier "
        "FROM pending_send ORDER BY id").fetchall()
    for (row_id, event_id, event_class, created_at, first_at, next_at,
         attempts, text, html, buttons, tier) in rows:
        if now - first_at > QUEUE_MAX_AGE_SECONDS:
            connection.execute("DELETE FROM pending_send WHERE id = ?",
                               (row_id,))
            ledger_record(connection, event_id, event_class, created_at,
                          _utc_now(), STATUS_FAILED, attempts,
                          "retry window expired")
            counts["expired"] += 1
            continue
        if held or next_at > now:
            continue
        plain_pre, html_pre = late_prefix(created_at)
        result, note = send_with_fallback(
            config, token, chat_id, plain_pre + text,
            (html_pre + html) if html else None,
            [tuple(b) for b in json.loads(buttons or "[]")], poster=poster)
        attempts += int(result.get("attempts") or 1)
        if result["delivered"]:
            connection.execute("DELETE FROM pending_send WHERE id = ?",
                               (row_id,))
            ledger_record(connection, event_id, event_class, created_at,
                          _utc_now(), STATUS_DELIVERED, attempts,
                          "late: retried from queue" + (
                              "; " + note if note else ""), tier=tier,
                          text=plain_pre + text,
                          message_id=result.get("message_id"))
            counts["delivered"] += 1
            continue
        if not is_transient(result):
            connection.execute("DELETE FROM pending_send WHERE id = ?",
                               (row_id,))
            ledger_record(connection, event_id, event_class, created_at,
                          _utc_now(), STATUS_FAILED, attempts,
                          result["detail"], tier=tier)
            counts["failed"] += 1
            continue
        next_at = _next_attempt(result, now)
        connection.execute(
            "UPDATE pending_send SET attempts = ?, next_attempt_at = ? "
            "WHERE id = ?", (attempts, next_at, row_id))
        connection.commit()
        counts["requeued"] += 1
        if result.get("status") == 429:
            # Rate limited: nothing else goes out until retry_after.
            set_rate_limit(connection, result)
            held = True
    connection.commit()
    return counts


def send_with_fallback(config: Dict[str, Any], token: str, chat_id: str,
                       text: str, html: Optional[str],
                       buttons: List[Tuple[str, str]],
                       poster: Optional[Callable[..., Tuple[int, str]]] = None
                       ) -> Tuple[Dict[str, Any], Optional[str]]:
    """Send HTML with its buttons. Rejected formatting must never
    suppress a message: an HTTP 400 resends once as the untagged
    structured text (never the HTML source) with the same buttons, and a
    400 on that resend sends once more without buttons. Returns the
    final result and a note naming the fallback taken, if any."""
    buttons = list(buttons or [])
    if not html:
        result = send_message(config, token, chat_id, text, poster=poster,
                              buttons=buttons)
        attempts = result["attempts"]
        note = None
    else:
        result = send_message(config, token, chat_id, html, poster=poster,
                              parse_mode="HTML", buttons=buttons)
        attempts = result["attempts"]
        note = None
        if not result["delivered"] and result.get("status") == 400:
            result = send_message(config, token, chat_id, text,
                                  poster=poster, buttons=buttons)
            attempts += result["attempts"]
            note = "html-400-fallback: delivered as plain text"
    if (not result["delivered"] and result.get("status") == 400
            and buttons):
        result = send_message(config, token, chat_id, text, poster=poster)
        attempts += result["attempts"]
        note = ((note + "; ") if note else "") + "buttons dropped after 400"
    result["attempts"] = attempts
    return result, (note if result["delivered"] else None)


def seed_watermarks(config: Dict[str, Any],
                    connection: sqlite3.Connection) -> Dict[str, Any]:
    """Advance every enabled class's watermark to the current source max
    WITHOUT sending anything. Run once at deploy time so the first
    scheduled scan does not replay historical events as an alert flood.
    Only seeds classes that have no watermark yet (idempotent, safe to
    re-run — it never rolls a watermark backward)."""
    seeded: Dict[str, Any] = {}
    for event_class, spec in config["classes"].items():
        if not spec.get("enabled"):
            continue
        adapter = _ADAPTERS.get(event_class)
        if adapter is None:
            continue
        if watermark_get(connection, event_class) is not None:
            seeded[event_class] = "already-seeded"
            continue
        # Seed ctx carries NO store connection: backlog churn must not
        # land in pending_churn (seeding skips history, not digests it).
        ctx = {"config": config, "spec": spec, "connection": None}
        _events, new_wm = adapter(resolve(spec["source_db"]), None, ctx)
        if new_wm:
            watermark_set(connection, event_class, new_wm)
            seeded[event_class] = {"seeded_to": new_wm, "skipped": len(_events)}
        else:
            seeded[event_class] = "no-source-yet"
    return seeded


# ---------------------------------------------------------------------------
# Plain-English rewrite hook (change: plain-english-alerts)
# ---------------------------------------------------------------------------

def _plain_input(event_class: str, msg: "Message") -> Dict[str, Any]:
    """The model's input for one message, as plain strings. Time facts
    carry the reader's local time and go in as details."""
    time_facts = [f for f in msg.facts if _TIME_OPEN in f[1]]
    facts = [[_strip_mono(l), _strip_mono(v)] for l, v in msg.facts
             if _TIME_OPEN not in v]
    details = [_strip_mono(d) for d in msg.details]
    details += ["%s: %s" % (_strip_mono(l), _strip_mono(v))
                for l, v in time_facts]
    return {"class": event_class,
            "headline": _strip_mono(msg.headline),
            "meaning": _strip_mono(msg.meaning) if msg.meaning else None,
            "facts": facts,
            "body": [_strip_mono(b) for b in msg.body],
            "details": details,
            "next_action": (_strip_mono(msg.next_action)
                            if msg.next_action else None)}


def _rewritten_message(msg: "Message", reply: Dict[str, Any]) -> "Message":
    """The template with the model's headline and meaning. Facts, body
    lines and the Next line stay code-owned (change:
    rewrite-judge-lockdown). The originals go to the fold."""
    details = list(msg.details) + ["Original: " + _strip_mono(msg.headline)]
    if msg.meaning and reply.get("meaning"):
        details.append("Original meaning: " + _strip_mono(msg.meaning))
    return Message(
        severity=msg.severity, headline=rec(reply["headline"]),
        meaning=rec(reply["meaning"]) if reply.get("meaning")
        else msg.meaning,
        facts=list(msg.facts), body=list(msg.body), details=details,
        next_action=msg.next_action, buttons=list(msg.buttons))


def apply_rewrite(connection: sqlite3.Connection, config: Dict[str, Any],
                  event: Dict[str, Any], deadline: Optional[float] = None,
                  runner: Optional[Callable[..., Any]] = None) -> None:
    """Replace the wording of one paged event with the checked rewrite, in
    place. Sets `event["rewrite"]` to `used`, `cached` or `fallback:<reason>`
    and leaves the template untouched on any failure. Never raises for a
    model, parse or check failure."""
    if not event.get("message"):
        return  # not a house-layout message (a CLI test alert)
    rcfg = config.get("rewrite") or {}
    started = time.monotonic()
    try:
        msg = Message.from_dict(event["message"])
        max_chars = int(config.get("message_max_chars", 3500))
        inp = _plain_input(event["event_class"], msg)
        terms = (config.get("voice") or {}).get("alert_terms") or {}
        reply, cached = plain_rewrite.rewrite(
            inp, terms, rcfg, connection, runner, deadline,
            created_at=_utc_now(), max_chars=max_chars)
        new = _rewritten_message(msg, reply)
        _lexicon, glosses = voice_maps(config)
        event["html"] = render_html(new, max_chars, glosses)
        event["text"] = render_plain(new, max_chars, glosses)
        event["rewrite"] = "cached" if cached else "used"
    except plain_rewrite.RewriteFailure as failure:
        note = failure.reason + (": " + failure.detail if failure.detail
                                 else "")
        event["rewrite"] = "fallback:" + redact(note)[:150]
    event["rewrite_ms"] = int((time.monotonic() - started) * 1000)


def notify_scan(config: Dict[str, Any], token: str, chat_id: str,
                connection: sqlite3.Connection,
                poster: Optional[Callable[..., Tuple[int, str]]] = None,
                rewrite_runner: Optional[Callable[..., Any]] = None
                ) -> Dict[str, Any]:
    """Scan every enabled class, deliver new events, advance watermarks.
    Per-event failures are isolated: one bad event or a Telegram outage
    never aborts the scan or touches core Atlas state."""
    summary: Dict[str, Any] = {"run_id": run_id(), "classes": {}}
    # Wall-clock budget for model calls in this scan (change:
    # plain-english-alerts): once spent, the rest send from templates.
    budget_end = time.monotonic() + float(
        (config.get("rewrite") or {}).get("scan_budget_seconds", 180))
    for event_class, spec in config["classes"].items():
        if not spec.get("enabled"):
            continue
        if spec.get("delivery_only"):
            # A tier-registry entry for a class another adapter emits (the
            # fleet-signal queue emits econ-code, narrative-cluster and
            # watchlist). It carries a tier and nothing else.
            continue
        adapter = _ADAPTERS.get(event_class)
        if adapter is None:
            summary["classes"][event_class] = {"error": "no adapter"}
            continue
        source_db = resolve(spec["source_db"])
        wm = watermark_get(connection, event_class)
        counts: Dict[str, Any] = {"delivered": 0, "suppressed": 0, "failed": 0,
                  "scrub-refused": 0, "error": 0}
        ctx = {"config": config, "spec": spec, "connection": connection}
        try:
            events, new_wm = adapter(source_db, wm, ctx)
        except Exception as exc:  # noqa: BLE001  (adapter is isolated from the scan)
            summary["classes"][event_class] = {
                "error": redact(str(exc))[:200]}
            continue
        # Land the adapter's pending_churn / pending_signal inserts now: an
        # open write transaction would hold the store locked across the
        # model rewrite, and the health watch, probe and upgrade job write
        # here too (change: alert-delivery-reliability).
        connection.commit()
        # Delivery tier (changes: pulse-briefing, rotation-signal-gate).
        # Only instant classes page. A briefing-tier class records its
        # events as briefed and surfaces through the pulse briefing; a
        # shadow-tier class records and is carried nowhere, so a new class
        # accrues measurement before it can ever page. A class with no
        # registered tier delivers nothing at all: drift between the class
        # list and the registry fails closed rather than paging by default.
        # Flipping the tier value is the whole rollback for one class.
        for event in events:
            # Tier is resolved PER EVENT, not per adapter: one adapter can
            # emit several registered classes (the fleet-signal queue emits
            # econ-code, narrative-cluster and watchlist), and each has to
            # be demotable on its own evidence.
            tier = event_tier(config, spec, event["event_class"])
            non_paging_status = NON_PAGING_STATUS.get(
                tier, STATUS_UNREGISTERED)
            if non_paging_status is not None:
                ledger_record(connection, event["event_id"],
                              event["event_class"], event["created_at"],
                              None, non_paging_status, 0, None,
                              tier=tier or STATUS_UNREGISTERED)
                ledger_collapsed_members(
                    connection, event, non_paging_status, None, 0, None,
                    tier=tier or STATUS_UNREGISTERED)
                counts[non_paging_status] = counts.get(
                    non_paging_status, 0) + 1
                continue
            try:
                if not ledger_seen_recent(
                        connection, event["event_id"],
                        int(config.get("coalesce_window_seconds", 3600))):
                    apply_rewrite(connection, config, event, budget_end,
                                  rewrite_runner)
                status = deliver_event(connection, config, token, chat_id,
                                       event, poster=poster, tier=tier)
                ledger_collapsed_members(
                    connection, event, status, _utc_now(), 0, None,
                    tier=tier)
                counts[status] = counts.get(status, 0) + 1
                if (status == STATUS_DELIVERED
                        and event.get("digest_range_ids")):
                    # Pending churn clears ONLY once its digest was in a
                    # delivered message (never dropped, auditable).
                    connection.executemany(
                        "DELETE FROM pending_churn WHERE range_id = ?",
                        [(rid,) for rid in event["digest_range_ids"]])
                if (status == STATUS_DELIVERED
                        and event.get("digest_signal_ids")):
                    # Same contract for fleet signal digest lines.
                    connection.executemany(
                        "DELETE FROM pending_signal WHERE event_row_id = ?",
                        [(rid,) for rid in event["digest_signal_ids"]])
                connection.commit()
            except Exception as exc:  # noqa: BLE001  (never let one event break the loop)
                counts["error"] += 1
                ledger_record(connection, event["event_id"],
                              event["event_class"], event["created_at"],
                              _utc_now(), STATUS_FAILED, 0,
                              redact(str(exc)))
                ledger_collapsed_members(
                    connection, event, STATUS_FAILED, _utc_now(), 0,
                    redact(str(exc)))
        if new_wm and new_wm != wm:
            watermark_set(connection, event_class, new_wm)
        else:
            connection.commit()  # land pending churn even when wm is unchanged
        summary["classes"][event_class] = counts
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

SCAN_HEARTBEAT_KEY = "last_scan_completed"


def mark_scan_completed(connection: sqlite3.Connection) -> None:
    """Heartbeat the health watch reads (change: alert-delivery-
    reliability): the scan cannot report that it is not running."""
    connection.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCAN_HEARTBEAT_KEY, _utc_now()))
    connection.commit()


def _cmd_scan(config: Dict[str, Any]) -> int:
    token, chat_id = resolve_credentials(config)  # validate before any state
    connection = open_store(resolve(config["db"]))
    try:
        try:
            flushed: Any = flush_pending_sends(connection, config, token,
                                               chat_id)
        except Exception as exc:  # noqa: BLE001  (the queue never blocks the scan)
            flushed = {"error": redact(str(exc))[:200]}
        summary = notify_scan(config, token, chat_id, connection)
        summary["retry_queue"] = flushed
        mark_scan_completed(connection)
        # The pulse briefing rides the same scan (change: pulse-briefing):
        # once per day at the configured hour, weekly on its weekday, gated
        # by durable edition watermarks. Isolated like everything else.
        try:
            import atlas_briefing
            summary["briefing"] = atlas_briefing.run_briefing(
                config, token, chat_id, connection)
        except Exception as exc:  # noqa: BLE001  (never let the briefing break the scan)
            summary["briefing"] = {"status": "error",
                                   "error": redact(str(exc))[:200]}
    finally:
        connection.close()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _health_sender(config: Dict[str, Any]
                   ) -> Callable[["Message", str, str], bool]:
    def send(msg: "Message", event_class: str, event_id: str) -> bool:
        return send_alert(msg, event_class, event_id=event_id, config=config)
    return send


def _cmd_health(config: Dict[str, Any]) -> int:
    """One health-watch run (change: alert-delivery-reliability): retry
    the queue, then check the gateway, the scan heartbeat, the LLM and
    the unit failure streaks."""
    import atlas_health
    token, chat_id = resolve_credentials(config)
    try:
        connection = open_store(resolve(config["db"]))
    except sqlite3.Error as exc:
        print("health: store unavailable, skipping this tick: %s"
              % redact(str(exc)), file=sys.stderr)
        return 0
    try:
        try:
            flushed: Any = flush_pending_sends(connection, config, token,
                                               chat_id)
        except Exception as exc:  # noqa: BLE001  (the queue never blocks the checks)
            flushed = {"error": redact(str(exc))[:200]}
        try:
            summary = atlas_health.run_health(connection, config,
                                              _health_sender(config))
        except sqlite3.Error as exc:
            print("health: store busy, skipping this tick: %s"
                  % redact(str(exc)), file=sys.stderr)
            return 0
        summary["retry_queue"] = flushed
    finally:
        connection.close()
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def _cmd_unit_failed(config: Dict[str, Any], unit: str,
                     system: bool) -> int:
    """Run by atlas-notify-failure@<unit> through OnFailure=."""
    import atlas_health
    resolve_credentials(config)
    outcome = "unrecorded"
    for wait in (0, 5, 15, 30):  # a busy store must not lose the page
        time.sleep(wait)
        try:
            connection = open_store(resolve(config["db"]))
            try:
                atlas_health.open_health(connection)
                outcome = atlas_health.record_unit_failure(
                    connection, unit, system, _utc_now(),
                    _health_sender(config))
            finally:
                connection.close()
            break
        except sqlite3.Error as exc:
            print("unit-failed: store busy: %s" % redact(str(exc)),
                  file=sys.stderr)
    print(json.dumps({"unit": unit, "outcome": outcome}, sort_keys=True))
    return 1 if outcome == "unrecorded" else 0


def _cmd_test(config: Dict[str, Any], event_class: str) -> int:
    if event_class not in _ADAPTERS:
        raise FatalTelegramError("unknown class %r" % event_class)
    token, chat_id = resolve_credentials(config)  # validate before any state
    connection = open_store(resolve(config["db"]))
    try:
        msg = Message(severity=severity_for("test"),
                      headline="Telegram delivery test",
                      meaning="Atlas can reach this chat. Class: %s."
                              % event_class)
        event = message_event(msg, "test:%s:%s" % (event_class, run_id()),
                              event_class, _utc_now(),
                              int(config.get("message_max_chars", 3500)),
                              None)
        status = deliver_event(connection, config, token, chat_id, event)
    finally:
        connection.close()
    print(json.dumps({"class": event_class, "status": status},
                     indent=2, sort_keys=True))
    return 0 if status == STATUS_DELIVERED else 1


def _cmd_init(config: Dict[str, Any]) -> int:
    connection = open_store(resolve(config["db"]))
    try:
        seeded = seed_watermarks(config, connection)
    finally:
        connection.close()
    print(json.dumps({"seeded": seeded}, indent=2, sort_keys=True))
    return 0


def _cmd_status(config: Dict[str, Any]) -> int:
    db = resolve(config["db"])
    if not os.path.exists(db):
        print(json.dumps({"store": "absent", "db": db}))
        return 0
    connection = open_store(db)
    try:
        rows = connection.execute(
            "SELECT event_class, status, COUNT(*) FROM events "
            "GROUP BY event_class, status ORDER BY event_class, status"
        ).fetchall()
        wm = connection.execute(
            "SELECT source, value, updated_at FROM watermarks").fetchall()
        rewrite = rewrite_status(connection)
    finally:
        connection.close()
    print(json.dumps(
        {"ledger": [{"class": c, "status": s, "count": n} for c, s, n in rows],
         "rewrite": rewrite,
         "watermarks": [{"source": s, "value": v, "updated_at": u}
                        for s, v, u in wm]},
        indent=2, sort_keys=True))
    return 0


REWRITE_WINDOW_DAYS = 28


def rewrite_status(connection: sqlite3.Connection,
                   days: int = REWRITE_WINDOW_DAYS) -> Dict[str, Any]:
    """How the plain-English pass fared in the last `days` days: used,
    cached, fallbacks by reason, and the median latency it added."""
    since = (datetime.datetime.now(tz=datetime.timezone.utc)
             - datetime.timedelta(days=days)).isoformat()
    rows = connection.execute(
        "SELECT rewrite, rewrite_ms FROM events WHERE rewrite IS NOT NULL "
        "AND created_at >= ?", (since,)).fetchall()
    used = sum(1 for r, _ms in rows if r == "used")
    cached = sum(1 for r, _ms in rows if r == "cached")
    reasons: Dict[str, int] = {}
    for note, _ms in rows:
        if note.startswith("fallback:"):
            reason = note[len("fallback:"):].split(":", 1)[0]
            reasons[reason] = reasons.get(reason, 0) + 1
    times = sorted(ms for note, ms in rows
                   if ms is not None and note in ("used", "cached"))
    median = (times[len(times) // 2] if len(times) % 2 else
              (times[len(times) // 2 - 1] + times[len(times) // 2]) // 2
              ) if times else None
    return {"window_days": days, "used": used, "cached": cached,
            "fallback": reasons, "median_ms": median}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Atlas outbound Telegram operational notifier")
    parser.add_argument("--config", default=CONFIG_FILE)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="seed watermarks to now (no sends) — run once "
                                "at deploy so the first scan skips backlog")
    sub.add_parser("scan", help="deliver new events for all enabled classes")
    test = sub.add_parser("test", help="send one test alert of a class")
    test.add_argument("--class", dest="event_class", required=True)
    sub.add_parser("status", help="show ledger + watermark summary")
    sub.add_parser("health", help="retry queued sends, then check the "
                                  "gateway, scan heartbeat, LLM and units")
    failed = sub.add_parser("unit-failed",
                            help="page one unit failure (OnFailure=)")
    failed.add_argument("unit")
    failed.add_argument("--system", action="store_true",
                        help="the unit is a system unit")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        if args.command == "init":
            return _cmd_init(config)
        if args.command == "scan":
            return _cmd_scan(config)
        if args.command == "test":
            return _cmd_test(config, args.event_class)
        if args.command == "status":
            return _cmd_status(config)
        if args.command == "health":
            return _cmd_health(config)
        if args.command == "unit-failed":
            return _cmd_unit_failed(config, args.unit, args.system)
    except FatalTelegramError as exc:
        print("fatal: %s" % redact(str(exc)), file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
