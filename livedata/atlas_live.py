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
from typing import Any, Dict, List, Optional, Tuple

# The code below was split out of this file (change: split-large-modules).
# Every name is imported back, so `atlas_live.<name>` still works for the
# servers, the jobs and the tests. atlas_live_base puts common/ on sys.path.
from atlas_live_base import (
    _MODULE_DIR, _REPO_ROOT, LIVEDATA_VERSION, CONFIG_FILE,  # noqa: F401
    ENV_FILE, RETENTION_FILE, USER_AGENT, SCHEMA_SQL,  # noqa: F401
    META_LAST_LIVE_SPEC, META_LAST_LIVE_SPEC_BLOCK,  # noqa: F401
    META_LAST_LIVE_SPEC_OBSERVED, META_GATE_ACTIVE,  # noqa: F401
    META_VITALS_DATE, META_VITALS_AGED_FOR, FatalLiveError,  # noqa: F401
    _ahv, write_private, _parse_iso, run_id,  # noqa: F401
    _SECRET_VALUES, register_secret, redact, redact_tree,  # noqa: F401
    load_env, provider_key, load_config, resolve,  # noqa: F401
    _add_gate_columns, MIGRATIONS, open_store, health_event,  # noqa: F401
    audit_call, cache_put, meta_get, meta_set,  # noqa: F401
    record_spec_observation, cache_get, _window_start,  # noqa: F401
    QuotaLedger,  # noqa: F401
)
from atlas_live_postprocess import (
    SCHEMAS_DIR, _SCHEMA_CACHE, load_schema, _type_ok,  # noqa: F401
    validate_schema, _epoch_iso, _pp_price_spot_coingecko,  # noqa: F401
    _pp_price_daily_taoswap, _CONVICTION_KEYS,  # noqa: F401
    _SUBNET_SCALAR_KEYS, _pp_subnets_taoswap,  # noqa: F401
    _pp_metagraph_taoswap, _pp_blocks_taoswap,  # noqa: F401
    _pp_portfolio_balance_taoswap,  # noqa: F401
    _pp_portfolio_pnl_apy_taoswap, _pp_validators_taoswap,  # noqa: F401
    _BASE58, SS58_PREFIX, valid_ss58, _list_limit, _as_float,  # noqa: F401
    _date_iso, _identity_name, _pp_subnet_validators_taoswap,  # noqa: F401
    _pp_validator_detail_taoswap, _RAO, _EVENT_DATA_CHARS,  # noqa: F401
    _tao, _newest, _pp_account_ledger_taoswap,  # noqa: F401
    _pp_account_transactions_taoswap, _event_rows,  # noqa: F401
    _pp_events_taoswap, _pp_block_events_taoswap,  # noqa: F401
    _pp_subnet_detail_taoswap, _pp_network_stats_taoswap,  # noqa: F401
    _pp_subnets_taostats, _pp_subnet_metrics_taostats,  # noqa: F401
    _pp_metagraph_taostats, _pp_chain_head_taostats,  # noqa: F401
    _pp_subnet_identity_taostats, POSTPROCESSORS,  # noqa: F401
)
from atlas_live_codec import (
    _payload_bytes, decode_u64f64, decode_u16, decode_bool,  # noqa: F401
    _CODECS, decode_by_codec, SUBTENSOR_PALLET, _XXH_M,  # noqa: F401
    _XXH_P1, _XXH_P2, _XXH_P3, _XXH_P4, _XXH_P5, _xxh_rotl,  # noqa: F401
    _xxh_round, _xxh_merge, xxh64, twox128, ChainRead,  # noqa: F401
    CHAIN_READS, EXPECTED_DEFAULTS, expected_default,  # noqa: F401
    _DECLARED_READS, _READ_BY_ITEM, _ITEM_PALLET,  # noqa: F401
    storage_prefix, storage_key_identity_u16,  # noqa: F401
    storage_key_blake2_concat_u16, WATCH_HASHERS,  # noqa: F401
    _KEY_HASHERS, storage_key, derived_watch_key,  # noqa: F401
    verify_key_derivation, decode_u96f32, decode_i96f32,  # noqa: F401
    _decode_compact, decode_vec_u16, decode_identity_name,  # noqa: F401
    decode_identity_logo_url, _IDENTITY_LOGO_FIELD,  # noqa: F401
    decode_u8, decode_account_id, decode_vec_account_id,  # noqa: F401
    PERQUINTILL_ONE, decode_perquintill, EPOCH_CONSENSUS,  # noqa: F401
    decode_epoch_consensus, decode_vec_bool, decode_vec_u64,  # noqa: F401
    decode_vec_u16_pairs, decode_axon_block, decode_u64,  # noqa: F401
    decode_i16,  # noqa: F401
)
from atlas_live_gate import (
    GATE_PROVIDER, GATE_OPERATION, GATE_ABOVE, GATE_BELOW,  # noqa: F401
    GATE_FELL_BELOW, GATE_ROSE_ABOVE, _GATE_ITEMS,  # noqa: F401
    GATE_MODE_RANK, GATE_MODE_QMASS, ROOT_NETUID,  # noqa: F401
    resolve_crossing_eligibility, SHARE_MAP_ITEMS,  # noqa: F401
    _SHARE_REQUIRED, chain_demand_shares, update_gate_sides,  # noqa: F401
    _SNAPSHOT_PANEL_FIELDS, check_panel,  # noqa: F401
    record_panel_snapshot,  # noqa: F401
)

from atlas_live_screener import (
    SCREENER_PROVIDER, SCREENER_OPERATION, SCREENER_OK,  # noqa: F401
    SCREENER_CONFLICTING, SCREENER_CHAIN_ONLY,  # noqa: F401
    SCREENER_UNIVERSE_ITEM, SCREENER_MAP_ITEMS, _CHAIN_COLUMNS,  # noqa: F401
    _number, _whole, _flag, _gamma_total, _PROVIDER_COLUMNS,  # noqa: F401
    SCREENER_CROSS_CHECK, SCREENER_COLUMNS, _COLUMN_TYPES,  # noqa: F401
    SCREENER_SCHEMA_SQL, ensure_screener_schema,  # noqa: F401
    screener_tolerances, _dig, _chain_value, screener_deviation,  # noqa: F401
    build_screener_rows, record_screener_rows,  # noqa: F401
    prune_screener_snapshot,  # noqa: F401
)

import atlas_bounds  # noqa: E402  (shared plumbing: standard library only)
import atlas_store  # noqa: E402
from atlas_time import utc_now as _utc_now  # noqa: E402

# The most one provider or RPC reply may hold. A larger reply fails the
# read; it is never parsed in part.
MAX_BODY_BYTES = 32 * 1024 * 1024
# An error reply is kept for diagnosis only, so it may be cut.
MAX_ERROR_BODY_BYTES = 64 * 1024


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
    # 135 of 135 at spec 498, block 9673055 (change: subnet-screener). An
    # unset mechanism would read as 0, which counts as price 1 in the root
    # regime sum.
    "SubnetMechanism": "all",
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
# Screener snapshot pass (change: subnet-screener)
# ---------------------------------------------------------------------------


def run_screener_pass(connection: sqlite3.Connection, config: Dict[str, Any],
                      ledger: QuotaLedger, rpc: Optional[Any] = None,
                      run_op: Optional[Any] = None,
                      env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """One screener pass: every screener chain map at one finalized block,
    then the TaoSwap panel, then one stored row per registered non-root
    subnet. Inert when `screener.enabled` is off.

    The chain decides whether the pass is stored. A failed chain read
    stores nothing. A panel that failed or trails the chain block by more
    than `screener.panel_max_lag_blocks` gives chain-only rows; a subnet
    the panel does not list is chain-only on its own. Every case but a
    current and complete panel records a health event."""
    scfg = config.get("screener") or {}
    if not scfg.get("enabled"):
        return {"status": "disabled"}
    tolerances = screener_tolerances(scfg)
    run_op = run_op or run_operation
    rpc = _recorder(config, rpc)
    ensure_screener_schema(connection)

    maps = read_subnet_maps(config, dict(SCREENER_MAP_ITEMS), rpc=rpc,
                            connection=connection)
    error = None
    if not maps.get("ok"):
        error = maps.get("error") or "chain read failed"
    elif SCREENER_UNIVERSE_ITEM in maps.get("failed_items", {}):
        error = "%s %s" % (SCREENER_UNIVERSE_ITEM,
                           maps["failed_items"][SCREENER_UNIVERSE_ITEM])
    elif maps.get("block_number") is None:
        error = "finalized block has no number"
    if error:
        health_event(connection, CHAIN_PROVIDER, SCREENER_OPERATION,
                     "chain-read-failed", error)
        return {"status": "live-unavailable", "error": redact(error)}
    block_number = maps["block_number"]

    # A plain value, read at the same block. Unset is the declared
    # default; a failed read leaves the column absent on every row.
    refund = read_point_values(
        config, "TaoInRefundDeploymentBlock", "u64",
        {"refund": storage_key(SUBTENSOR_PALLET,
                               "TaoInRefundDeploymentBlock")},
        (maps["block_hash"], block_number), rpc=rpc, connection=connection)
    refund_block: Optional[int] = None
    if refund.get("ok") and not refund["failures"]:
        refund_block = refund["values"].get("refund", int.from_bytes(
            expected_default("TaoInRefundDeploymentBlock"), "little"))
    else:
        health_event(connection, CHAIN_PROVIDER, SCREENER_OPERATION,
                     "chain-read-failed", "TaoInRefundDeploymentBlock: %s"
                     % (refund.get("error") or refund.get("failures")))

    summary: Dict[str, Any] = {"status": "ok", "block_number": block_number,
                               "panel": "ok", "panel_block": None}
    panel_rows: Optional[List[Dict[str, Any]]] = None
    panel_fault: Optional[str] = None
    panel = run_op(connection, config, ledger, "subnets_taoswap",
                   interactive=False, env=env)
    if panel.get("status") != "ok":
        summary["panel"] = "live-unavailable"
        panel_fault = "panel call failed: %s" % (
            (panel.get("error") or {}).get("message") or panel.get("status"))
    else:
        panel_check = check_panel(scfg, panel, block_number, maps["values"])
        summary["panel_lag_blocks"] = panel_check["lag"]
        if panel_check.get("category") == "panel-lagging":
            summary["panel"] = "panel-lagging"
            panel_fault = panel_check["detail"]
        else:
            panel_rows = panel["values"]["subnets"]
            summary["panel_block"] = panel_check["block"]

    built = build_screener_rows(maps, refund_block, panel_rows, tolerances)
    if built["unlisted"]:
        summary["panel"] = "panel-short"
        panel_fault = "panel does not list netuid(s) %s" % ", ".join(
            str(netuid) for netuid in built["unlisted"])
    if panel_fault:
        health_event(connection, SCREENER_PROVIDER, SCREENER_OPERATION,
                     summary["panel"], panel_fault)
    if built["missing_fields"]:
        health_event(connection, SCREENER_PROVIDER, SCREENER_OPERATION,
                     "provider-field-missing",
                     "absent from every panel row: %s"
                     % ", ".join(built["missing_fields"]))
        summary["missing_fields"] = built["missing_fields"]

    rows = built["rows"]
    record_screener_rows(connection, _utc_now(), block_number,
                         summary["panel_block"], rows)
    summary["pruned"] = prune_screener_snapshot(
        connection, int(scfg["retention_days"]))
    connection.commit()
    summary["rows"] = len(rows)
    for status in (SCREENER_CONFLICTING, SCREENER_CHAIN_ONLY):
        summary[status.replace("-", "_")] = sum(
            1 for row in rows if row["status"] == status)
    summary["conflicts"] = {row["netuid"]: row["conflict"] for row in rows
                            if row["conflict"]}
    summary["max_deviation"] = built["max_deviation"]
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


def _cmd_poll_screener() -> int:
    config = load_config()
    env = load_env()
    connection = open_store(resolve(config["db"]))
    try:
        summary = run_screener_pass(connection, config,
                                    QuotaLedger(connection, config), env=env)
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
    sub.add_parser("poll-screener",
                   help="one screener pass: every subnet's pool, emission "
                        "and lock inputs from finney RPC at a finalized "
                        "block, cross-checked against the TaoSwap panel, "
                        "one stored row per subnet (inert unless "
                        "screener.enabled)")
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
        if args.command == "poll-screener":
            return _cmd_poll_screener()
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
