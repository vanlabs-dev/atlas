#!/usr/bin/env python3
"""Atlas live-data MCP server — fail-closed current Bittensor data.

Tools (ATLAS-TOOL-002/003/004, ATLAS-LIVE-001…008; gates of 2026-07-12,
widened 2026-07-15 for rich TaoSwap surfaces):

- live_price          — TAO/USD: CoinGecko spot + TaoSwap daily close,
                        cross-checked (5% tolerance); NEVER TaoStats (Q30)
- live_subnets        — TaoSwap subnet aggregates incl. emission_miner_burn
                        (0-100%), root_proportion, moving price, excess TAO,
                        flows, conviction/ownership; optional TaoStats
                        protocol params per netuid
- live_metagraph      — DEFAULT TaoSwap keyless metagraph (incentive /
                        emission / stake per neuron); optional source=taostats
- live_network_stats  — TaoSwap network snapshot
- live_chain_head     — TaoStats chain head incl. spec_version (conviction
                        enactment watch). Optional source=taoswap for block
                        head only (no spec_version).
- live_portfolio      — TaoSwap portfolio balance + PnL/APY for a coldkey (ss58 or aliases SECURE/5FART/CRUSTY)
- live_burn_leaderboard — TaoSwap miner-incentive burn ranking (0-100%)
- live_validators     - TaoSwap validators: all, one subnet, or one hotkey
- live_hyperparams    - subnet hyperparameters, chain storage first at one
                        finalized block; TaoSwap fills unset items and
                        cross-checks set ones
- live_account        - TaoSwap ledger and transfers of one coldkey
- live_events         - TaoSwap chain events, newest or for one block
- live_chain_params   - network-wide watched chain parameters, latest stored
                        hourly reading per item with block; no provider call
- live_status         — integration health, per-provider quota, last calls

Every success carries the full ATLAS-LIVE-003 metadata envelope; every
failure is a structured `live-unavailable` — a cached value is returned
ONLY on explicit `include_last_known: true`, labelled historical
(ATLAS-LIVE-004). Secrets never appear in any output (ATLAS-API-008).

Hermes registration (stdio MCP server, alongside atlas-kb/atlas-repo):
    command: python3
    args:    [<repo>/livedata/atlas_live_server.py]
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import secrets as secretsmod
from typing import Any, Dict, List, Optional

_MODULE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_MODULE_DIR)
sys.path.insert(0, _MODULE_DIR)

import atlas_live as al  # noqa: E402
sys.path.insert(0, os.path.join(_REPO_ROOT, "inventory"))
import atlas_redact  # noqa: E402  (shared redaction rules; re/typing only)

SERVER_NAME = "atlas-live"
SERVER_VERSION = "0.2.1"
PROTOCOL_VERSION = "2025-06-18"
# Largest leaderboard a call may ask for. A cap, not a subnet count: it sits
# above the chain's SubnetLimit (128 until root raised it to 160 on
# 2026-11-23), so a full list is never cut short.
MAX_LIMIT = 256
SUPPORTED_PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")

PARSE_ERROR = -32700
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

AUDIT_FILE_NAME = "tool-audit.jsonl"
AUDIT_MAX_BYTES = 5 * 1024 * 1024

_LAST_KNOWN = {
    "include_last_known": {
        "type": "boolean",
        "description": "if the live call fails, also return the last "
                       "known value as a clearly labelled historical "
                       "snapshot (default false)"},
}

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "live_price",
        "description": (
            "CURRENT TAO/USD price, live from providers: CoinGecko spot "
            "+ TaoSwap daily close, cross-checked. Each value carries "
            "its own provider and timestamp — cite them. Values marked "
            "conflicting MUST be reported as disagreeing, never "
            "averaged."),
        "inputSchema": {"type": "object", "properties": dict(_LAST_KNOWN),
                        "additionalProperties": False},
    },
    {
        "name": "live_subnets",
        "description": (
            "CURRENT Bittensor subnet state (TaoSwap, keyless): alpha "
            "price + moving_price, stake/pools, emission_percent, "
            "emission_miner_burn (0-100 percent of miner incentive "
            "withheld), emission_ema_percent, excess_tao_emission*, "
            "root_proportion, flows, active_miners, identity/github, "
            "dereg risk, and conviction/ownership status. Optional "
            "netuid filter; set include_protocol_params for TaoStats "
            "on-chain params (quota-budgeted)."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "netuid": {"type": "integer", "minimum": 0},
                "include_protocol_params": {"type": "boolean"},
            }),
            "additionalProperties": False,
        },
    },
    {
        "name": "live_metagraph",
        "description": (
            "CURRENT neuron detail for one subnet. DEFAULT source is "
            "TaoSwap (keyless): hotkeys, coldkeys, stake, incentive, "
            "emission, dividends, vtrust, daily rewards, validator/owner "
            "flags — sorted by emission desc. Optional source=taostats "
            "(quota-budgeted, thinner fields). Requires netuid."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "netuid": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1,
                          "maximum": 64},
                "source": {"type": "string",
                           "enum": ["taoswap", "taostats"],
                           "description": "default taoswap (keyless)"},
            }),
            "required": ["netuid"],
            "additionalProperties": False,
        },
    },
    {
        "name": "live_network_stats",
        "description": (
            "CURRENT network-wide staking snapshot (TaoSwap): total/"
            "root/subnet stake, accounts, registration cost. Daily "
            "cadence — report its date."),
        "inputSchema": {"type": "object", "properties": dict(_LAST_KNOWN),
                        "additionalProperties": False},
    },
    {
        "name": "live_chain_head",
        "description": (
            "CURRENT chain head. DEFAULT source=taostats (quota-budgeted): "
            "block number, timestamp, and runtime spec_version — "
            "spec_version >= 425 means conviction-based subnet ownership "
            "is enacted. source=taoswap is keyless block metadata only "
            "(no spec_version)."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "source": {"type": "string",
                           "enum": ["taostats", "taoswap"],
                           "description": "default taostats (has "
                                          "spec_version)"},
            }),
            "additionalProperties": False,
        },
    },
    {
        "name": "live_portfolio",
        "description": (
            "CURRENT coldkey portfolio from TaoSwap (keyless): balance "
            "history snapshot (rank, value_change, held_netuids, per-subnet "
            "holdings) and/or PnL+APY. account may be an ss58 coldkey OR a "
            "configured alias (SECURE, 5FART, CRUSTY). kind="
            "balance|pnl|both (default both). Public addresses only."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "account": {
                    "type": "string",
                    "description": "ss58 coldkey OR wallet alias "
                                   "(SECURE / 5FART / CRUSTY)",
                },
                "kind": {
                    "type": "string",
                    "enum": ["balance", "pnl", "both"],
                    "description": "default both",
                },
            }),
            "required": ["account"],
            "additionalProperties": False,
        },
    },
    {
        "name": "live_burn_leaderboard",
        "description": (
            "CURRENT miner-incentive burn ranking from one TaoSwap "
            "/v2/subnets/ call (keyless). emission_miner_burn is 0-100 "
            "percent. Useful filters: min_burn, max_burn, only_enabled, "
            "exclude_full_burn (drop 100% burn parked subnets), limit "
            "(default 25). Also returns top zero-burn high-emission "
            "subnets for contrast."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "limit": {"type": "integer", "minimum": 1,
                          "maximum": MAX_LIMIT},
                "min_burn": {"type": "number", "minimum": 0,
                             "maximum": 100},
                "max_burn": {"type": "number", "minimum": 0,
                             "maximum": 100},
                "only_enabled": {"type": "boolean",
                                 "description": "only emission_is_enabled "
                                                "subnets"},
                "exclude_full_burn": {
                    "type": "boolean",
                    "description": "drop subnets with burn == 100 "
                                   "(default false)"},
            }),
            "additionalProperties": False,
        },
    },
    {
        "name": "live_validators",
        "description": (
            "CURRENT validators from TaoSwap (keyless). No argument: every "
            "validator ranked by total stake. netuid: that subnet's "
            "validators ranked by stake weight, with uid, vtrust and "
            "dividends. hotkey: one validator with its subnets and top "
            "delegators. take and apy are percent (0-100). limit caps "
            "each list (default 15, max 64); the answer states the cap "
            "and the total count."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "netuid": {"type": "integer", "minimum": 0},
                "hotkey": {"type": "string",
                           "description": "ss58 validator hotkey"},
                "limit": {"type": "integer", "minimum": 1,
                          "maximum": 64},
            }),
            "additionalProperties": False,
        },
    },
    {
        "name": "live_account",
        "description": (
            "One coldkey's on-chain history from TaoSwap (keyless), "
            "newest first. kind=ledger: every TAO and alpha movement "
            "(transfers, buys, sells, moves) with a total count. "
            "kind=transfers: stake transfers and TAO transfers. "
            "kind=both (default). account is an ss58 coldkey or a "
            "configured alias (SECURE, 5FART, CRUSTY). limit caps each "
            "list (default 20, max 50). Amounts in TAO."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "account": {"type": "string",
                            "description": "ss58 coldkey OR wallet alias"},
                "kind": {"type": "string",
                         "enum": ["ledger", "transfers", "both"],
                         "description": "default both"},
                "limit": {"type": "integer", "minimum": 1,
                          "maximum": 50},
            }),
            "required": ["account"],
            "additionalProperties": False,
        },
    },
    {
        "name": "live_events",
        "description": (
            "Chain events from TaoSwap (keyless): section, method, "
            "extrinsic index and data (provider text, cut at 200 "
            "characters). No block: the newest events. block: that "
            "block's events with their total count. limit caps the "
            "list (default 20, max 50). Events carry block numbers, "
            "not times."),
        "inputSchema": {
            "type": "object",
            "properties": dict(_LAST_KNOWN, **{
                "block": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1,
                          "maximum": 50},
            }),
            "additionalProperties": False,
        },
    },
    {
        "name": "live_hyperparams",
        "description": (
            "One subnet's hyperparameters, CHAIN FIRST: each value is read "
            "from Finney storage at one finalized block (cite the block). "
            "Items the chain does not store come from TaoSwap and say so; "
            "set items are cross-checked against TaoSwap. Per item: "
            "status chain | taoswap | conflicting (report BOTH values, "
            "never pick) | unavailable. Units are chain-native: burns in "
            "rao, rate limits in blocks, kappa/rho u16-normalized."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "netuid": {"type": "integer", "minimum": 0},
            },
            "required": ["netuid"],
            "additionalProperties": False,
        },
    },
    {
        "name": "live_chain_params",
        "description": (
            "Network-wide chain parameters Atlas watches (emission gate "
            "bar, subnet registration rules, conviction rates, childkey "
            "rules, commit-reveal version, basket switches): the latest "
            "value each hourly pass read from Finney storage, with its "
            "block, read time and provenance (explicit = stored on chain; "
            "assumed-default = not stored, the runtime default applies). "
            "Makes NO provider calls. Cite the block. Per-subnet values "
            "are in live_hyperparams."),
        "inputSchema": {"type": "object", "properties": {},
                        "additionalProperties": False},
    },
    {
        "name": "live_status",
        "description": (
            "Live-data integration health: recent health events (drift/"
            "outage/disagreement), per-provider remaining quota (local "
            "estimate vs provider-reported), last successful calls. "
            "Makes NO provider calls."),
        "inputSchema": {"type": "object", "properties": {},
                        "additionalProperties": False},
    },
]


# atlas_live.CHAIN_PROVIDER, restated so the status tool stays inside the
# sanctioned atlas_live surface (test_only_sanctioned_atlas_live_surface)
CHAIN_AUDIT_PROVIDER = "finney-rpc"


def _correlation_id() -> str:
    return secretsmod.token_hex(6)


def _utc_now() -> str:
    return datetime.datetime.now(tz=datetime.timezone.utc).isoformat()


def structured_error(category: str, message: str,
                     retry_safe: bool) -> Dict[str, Any]:
    return {
        "error": {
            "category": category,
            "component": SERVER_NAME,
            "retry_safe": retry_safe,
            "message": al.redact(message),
            "correlation_id": _correlation_id(),
        }
    }


class LiveTools:
    def __init__(self, config_path: str):
        self.config_path = config_path
        self._env: Optional[Dict[str, str]] = None

    def _context(self):
        config = al.load_config(self.config_path)
        if self._env is None:
            self._env = al.load_env()
        connection = al.open_store(
            al.resolve(config["db"], _REPO_ROOT))
        return config, connection, al.QuotaLedger(connection, config)

    def _run(self, op_name, dynamic_params=None,
             include_last_known=False):
        config, connection, ledger = self._context()
        try:
            return al.run_operation(
                connection, config, ledger, op_name,
                dynamic_params=dynamic_params,
                include_last_known=include_last_known, env=self._env)
        finally:
            connection.close()

    # -- tools ------------------------------------------------------------

    def price(self, include_last_known: bool) -> Dict[str, Any]:
        """TaoSwap + CoinGecko ONLY — no TaoStats quota is ever spent on
        price checking (Q30 refinement, spec-pinned)."""
        config, connection, ledger = self._context()
        try:
            spot = al.run_operation(connection, config, ledger,
                                    "price_spot_coingecko",
                                    include_last_known=include_last_known,
                                    env=self._env)
            daily = al.run_operation(connection, config, ledger,
                                     "price_daily_taoswap",
                                     include_last_known=include_last_known,
                                     env=self._env)
            values = []
            for result in (spot, daily):
                if result["status"] == "ok":
                    values.append(result)
            if not values:
                return {"status": "live-unavailable",
                        "providers": {"coingecko_spot": spot,
                                      "taoswap_daily": daily},
                        "message": "no price provider is reachable — "
                                   "there is NO current price to report"}
            response: Dict[str, Any] = {
                "status": "ok",
                "prices": [{
                    "provider": item["provider"],
                    "kind": item["values"]["kind"],
                    "tao_usd": item["values"]["tao_usd"],
                    "upstream_timestamp": item["upstream_timestamp"],
                    "freshness_status": item["freshness_status"],
                } for item in values],
                "partial": len(values) < 2,
                "providers_failed": [name for name, result in
                                     (("coingecko_spot", spot),
                                      ("taoswap_daily", daily))
                                     if result["status"] != "ok"],
                "note": "Cite provider + timestamp per value. The "
                        "TaoSwap value is a daily close, not spot.",
            }
            if len(values) == 2:
                first = values[0]["values"]["tao_usd"]
                second = values[1]["values"]["tao_usd"]
                mean = (first + second) / 2.0
                deviation = abs(first - second) / mean if mean else 0.0
                tolerance = config["price_tolerance_pairwise"]
                response["pairwise_deviation"] = round(deviation, 4)
                response["tolerance"] = tolerance
                response["conflicting"] = deviation > tolerance
                if response["conflicting"]:
                    al.health_event(
                        connection, "price-comparison", "live_price",
                        "provider-disagreement",
                        "spot %.4f vs daily %.4f deviates %.2f%% > %.0f%%"
                        % (first, second, deviation * 100,
                           tolerance * 100))
                    response["note"] = (
                        "PROVIDERS DISAGREE beyond tolerance — report "
                        "BOTH values with their sources; do not pick or "
                        "average (ATLAS-LIVE-005).")
            return response
        finally:
            connection.close()

    def subnets(self, netuid, include_protocol_params,
                include_last_known) -> Dict[str, Any]:
        result = self._run("subnets_taoswap",
                           dynamic_params={"netuid": netuid}
                           if netuid is not None else None,
                           include_last_known=include_last_known)
        if (result["status"] == "ok" and include_protocol_params
                and netuid is not None):
            params = self._run("subnets_taostats",
                               dynamic_params={"netuid": netuid})
            result["protocol_params"] = params
        return result

    def metagraph(self, netuid, limit, source,
                  include_last_known) -> Dict[str, Any]:
        source = (source or "taoswap").lower()
        if source == "taostats":
            # TaoStats path keeps historical limit max 25
            if limit is not None:
                limit = max(1, min(int(limit), 25))
            return self._run("metagraph_taostats",
                             dynamic_params={"netuid": netuid,
                                             "limit": limit or 10},
                             include_last_known=include_last_known)
        # TaoSwap keyless default
        if limit is not None:
            limit = max(1, min(int(limit), 64))
        return self._run("metagraph_taoswap",
                         dynamic_params={"netuid": netuid,
                                         "limit": limit or 25},
                         include_last_known=include_last_known)

    def network_stats(self, include_last_known) -> Dict[str, Any]:
        return self._run("network_stats_taoswap",
                         include_last_known=include_last_known)

    def chain_head(self, source, include_last_known) -> Dict[str, Any]:
        source = (source or "taostats").lower()
        if source == "taoswap":
            return self._run("blocks_taoswap",
                             include_last_known=include_last_known)
        return self._run("chain_head_taostats",
                         include_last_known=include_last_known)

    def portfolio(self, account: str, kind: str,
                  include_last_known: bool) -> Dict[str, Any]:
        kind = (kind or "both").lower()
        out: Dict[str, Any] = {
            "status": "ok",
            "account": account,
            "provider": "taoswap",
            "kind": kind,
            "note": "Public coldkey portfolio via TaoSwap (keyless). "
                    "Some amount fields may be in rao (1e9 rao = 1 TAO).",
        }
        failed = []
        if kind in ("balance", "both"):
            bal = self._run("portfolio_balance_taoswap",
                            dynamic_params={"account": account},
                            include_last_known=include_last_known)
            out["balance"] = bal
            if bal.get("status") != "ok":
                failed.append("balance")
        if kind in ("pnl", "both"):
            pnl = self._run("portfolio_pnl_apy_taoswap",
                            dynamic_params={"account": account},
                            include_last_known=include_last_known)
            out["pnl_apy"] = pnl
            if pnl.get("status") != "ok":
                failed.append("pnl")
        if failed and (
                (kind == "balance" and "balance" in failed)
                or (kind == "pnl" and "pnl" in failed)
                or (kind == "both" and len(failed) == 2)):
            out["status"] = "live-unavailable"
            out["message"] = "portfolio provider call(s) failed: %s" % (
                ", ".join(failed))
        elif failed:
            out["partial"] = True
            out["failed_parts"] = failed
        return out

    def chain_params(self) -> Dict[str, Any]:
        """Latest stored reading of every network-wide watched parameter
        (change: kb-battery-honesty, WP13 option A). Read-only."""
        config, connection, _ledger = self._context()
        try:
            watch = config.get("chain_params")
            if not isinstance(watch, dict) or not watch.get("items"):
                return structured_error(
                    "unavailable", "no chain_params watch is configured",
                    retry_safe=False)
            items = [item for item in watch["items"]
                     if item.get("source") in ("independent", "gate-poll")
                     and "netuid" not in item]
            params = []
            for item in items:
                row = connection.execute(
                    "SELECT value, provenance, observed_at, block_number "
                    "FROM chain_params WHERE item = ? ORDER BY id DESC "
                    "LIMIT 1", (item["item"],)).fetchone()
                entry: Dict[str, Any] = {"item": item["item"],
                                         "governs": item.get("governs")}
                if row is None:
                    entry["status"] = "not-read-yet"
                else:
                    entry.update(status="ok", value=row[0],
                                 provenance=row[1], observed_at=row[2],
                                 block_number=row[3])
                params.append(entry)
            return {
                "status": "ok",
                "watch_enabled": bool(watch.get("enabled")),
                "params": params,
                "note": "Hourly readings from the local store, not a live "
                        "call: cite each value's block and read time. "
                        "Rates are in blocks; take values are u16 "
                        "fractions of 65,535; stake is in rao.",
            }
        finally:
            connection.close()

    def status(self) -> Dict[str, Any]:
        config, connection, ledger = self._context()
        try:
            events = connection.execute(
                "SELECT timestamp, provider, operation, category, detail "
                "FROM integration_health ORDER BY id DESC LIMIT 10"
            ).fetchall()
            last_ok = connection.execute(
                "SELECT provider, max(timestamp) FROM audit WHERE "
                "validation_result = 'valid' GROUP BY provider"
            ).fetchall()
            # chain reads are audited as ok/failed, not schema-valid
            last_chain = connection.execute(
                "SELECT max(timestamp) FROM audit WHERE provider = ? AND "
                "validation_result = 'ok'", (CHAIN_AUDIT_PROVIDER,)
            ).fetchone()[0]
            return {
                "status": "ok",
                "generated_at": _utc_now(),
                "quota": {provider: ledger.usage(provider)
                          for provider in config["providers"]},
                "last_valid_call": {provider: ts
                                    for provider, ts in last_ok},
                "last_chain_read": last_chain,
                "recent_health_events": [
                    {"timestamp": ts, "provider": provider,
                     "operation": operation, "category": category,
                     "detail": detail}
                    for ts, provider, operation, category, detail
                    in events],
                "note": "window_remaining is a LOCAL estimate unless "
                        "provider_reported is present (ATLAS-LIVE-006).",
            }
        finally:
            connection.close()



    def burn_leaderboard(self, limit, min_burn, max_burn, only_enabled,
                         exclude_full_burn,
                         include_last_known) -> Dict[str, Any]:
        result = self._run("subnets_taoswap",
                           include_last_known=include_last_known)
        if result.get("status") != "ok":
            return result
        limit = max(1, min(int(limit or 25), MAX_LIMIT))
        min_burn = 0.0 if min_burn is None else float(min_burn)
        max_burn = 100.0 if max_burn is None else float(max_burn)
        rows = []
        zero_burn_high = []
        for subnet in result["values"].get("subnets") or []:
            burn = subnet.get("emission_miner_burn")
            if burn is None:
                continue
            try:
                burn_f = float(burn)
            except (TypeError, ValueError):
                continue
            em = subnet.get("emission_percent")
            try:
                em_f = float(em) if em is not None else 0.0
            except (TypeError, ValueError):
                em_f = 0.0
            entry = {
                "netuid": subnet.get("netuid"),
                "name": subnet.get("name"),
                "emission_miner_burn": burn_f,
                "emission_percent": em_f,
                "emission_is_enabled": subnet.get("emission_is_enabled"),
                "active_miners": subnet.get("active_miners"),
                "root_proportion": subnet.get("root_proportion"),
                "moving_price_tao": subnet.get("moving_price_tao"),
                "alpha_price_tao": subnet.get("alpha_price_tao"),
            }
            if burn_f == 0 and em_f > 1.0:
                zero_burn_high.append(entry)
            if only_enabled and not subnet.get("emission_is_enabled"):
                continue
            if exclude_full_burn and burn_f >= 100.0:
                continue
            if not (min_burn <= burn_f <= max_burn):
                continue
            rows.append(entry)
        rows.sort(key=lambda r: (-r["emission_miner_burn"],
                                 -r["emission_percent"]))
        zero_burn_high.sort(key=lambda r: -r["emission_percent"])
        return {
            "status": "ok",
            "provider": result.get("provider"),
            "operation": "burn_leaderboard_from_subnets_taoswap",
            "request_completed": result.get("request_completed"),
            "block_reference": result.get("block_reference"),
            "units": "emission_miner_burn and emission_percent are 0-100",
            "validation_status": result.get("validation_status"),
            "freshness_status": result.get("freshness_status"),
            "values": {
                "leaderboard": rows[:limit],
                "count": min(len(rows), limit),
                "matched": len(rows),
                "filters": {
                    "limit": limit,
                    "min_burn": min_burn,
                    "max_burn": max_burn,
                    "only_enabled": bool(only_enabled),
                    "exclude_full_burn": bool(exclude_full_burn),
                },
                "zero_burn_high_emission": zero_burn_high[:10],
                "note": "Burn is miner incentive withheld (owner/immune "
                        "hotkey), not chain buys. 100% burn usually kills "
                        "network emission share via (1 - miner_burn).",
            },
        }

    def validators(self, netuid, hotkey, limit,
                   include_last_known) -> Dict[str, Any]:
        params: Dict[str, Any] = {"limit": limit or 15}
        if hotkey is not None:
            params["hotkey"] = hotkey
            op_name = "validator_detail_taoswap"
        elif netuid is not None:
            params["netuid"] = netuid
            op_name = "subnet_validators_taoswap"
        else:
            op_name = "validators_taoswap"
        return self._run(op_name, dynamic_params=params,
                         include_last_known=include_last_known)

    def account(self, account: str, kind: str, limit,
                include_last_known) -> Dict[str, Any]:
        out: Dict[str, Any] = {"status": "ok", "account": account,
                               "provider": "taoswap", "kind": kind}
        parts = []
        if kind in ("ledger", "both"):
            parts.append(("ledger", self._run(
                "account_ledger_taoswap",
                dynamic_params={"account": account, "limit": limit or 20},
                include_last_known=include_last_known)))
        if kind in ("transfers", "both"):
            parts.append(("transfers", self._run(
                "account_transactions_taoswap",
                dynamic_params={"account": account,
                                "limit_shown": limit or 20},
                include_last_known=include_last_known)))
        failed = [name for name, result in parts
                  if result.get("status") != "ok"]
        out.update(parts)
        if len(failed) == len(parts):
            out["status"] = "live-unavailable"
            out["message"] = "account provider call(s) failed: %s" % (
                ", ".join(failed))
        elif failed:
            out["partial"] = True
            out["failed_parts"] = failed
        return out

    def events(self, block, limit, include_last_known) -> Dict[str, Any]:
        if block is not None:
            return self._run("block_events_taoswap",
                             dynamic_params={"block": block,
                                             "limit": limit or 20},
                             include_last_known=include_last_known)
        return self._run("events_taoswap",
                         dynamic_params={"limit": limit or 20},
                         include_last_known=include_last_known)

    def hyperparams(self, netuid: int) -> Dict[str, Any]:
        config, connection, ledger = self._context()
        try:
            return al.run_hyperparams(connection, config, ledger, netuid,
                                      env=self._env)
        finally:
            connection.close()

    def resolve_account(self, account_or_alias: str) -> Dict[str, Any]:
        """Resolve wallet alias from config.wallet_aliases or pass ss58."""
        raw = (account_or_alias or "").strip()
        config = al.load_config(self.config_path)
        aliases = config.get("wallet_aliases") or {}
        # allow case-insensitive alias match, skip underscore keys
        alias_map = {k.upper(): v for k, v in aliases.items()
                     if not str(k).startswith("_") and isinstance(v, dict)}
        hit = alias_map.get(raw.upper())
        if hit and hit.get("ss58"):
            return {
                "account": hit["ss58"],
                "alias": raw.upper() if raw.upper() in alias_map
                else next(k for k, v in aliases.items()
                          if isinstance(v, dict)
                          and v.get("ss58") == hit["ss58"]),
                "role": hit.get("role"),
                "ledger": hit.get("ledger"),
            }
        return {"account": raw, "alias": None}


def audit_params(params: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Tool arguments as the audit line stores them: redacted by the shared
    oracle first, then capped, so a cap can never cut a secret in half and
    hide it from the redactor (audit WP14, B10)."""
    return {key: atlas_redact.redact(str(value))[:120]
            for key, value in (params or {}).items()}


class AuditLog:
    """Append-only, size-capped, redacted call log (ATLAS-TOOL-004)."""

    def __init__(self, path: str):
        self.path = path

    def record(self, tool: str, params: Dict[str, Any],
               outcome: str) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            if (os.path.exists(self.path)
                    and os.path.getsize(self.path) > AUDIT_MAX_BYTES):
                os.replace(self.path, self.path + ".1")
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps({
                    "timestamp": _utc_now(),
                    "tool": tool,
                    "params": audit_params(params),
                    "outcome": outcome,
                }) + "\n")
        except OSError:
            pass  # auditing must never break the tool path


def _valid_ss58(account: str) -> bool:
    """Full SS58 check (base58, prefix 42, checksum): see al.valid_ss58."""
    return al.valid_ss58(account)


def _non_negative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def _int_in(value: Any, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) \
        and low <= value <= high


def handle_tool_call(tools: LiveTools, audit: AuditLog, name: str,
                     arguments: Dict[str, Any]) -> Dict[str, Any]:
    include_last_known = bool(arguments.get("include_last_known"))
    try:
        if name == "live_price":
            payload = tools.price(include_last_known)
        elif name == "live_subnets":
            netuid = arguments.get("netuid")
            if netuid is not None and (not isinstance(netuid, int)
                                       or isinstance(netuid, bool)
                                       or netuid < 0):
                payload: Dict[str, Any] = structured_error(
                    "invalid", "netuid must be a non-negative integer",
                    retry_safe=False)
            else:
                payload = tools.subnets(
                    netuid, bool(arguments.get(
                        "include_protocol_params")), include_last_known)
        elif name == "live_metagraph":
            netuid = arguments.get("netuid")
            limit = arguments.get("limit")
            source = arguments.get("source") or "taoswap"
            if not isinstance(netuid, int) or isinstance(netuid, bool) \
                    or netuid < 0:
                payload = structured_error(
                    "invalid", "netuid must be a non-negative integer",
                    retry_safe=False)
            elif source not in ("taoswap", "taostats"):
                payload = structured_error(
                    "invalid", "source must be 'taoswap' or 'taostats'",
                    retry_safe=False)
            else:
                if not isinstance(limit, int) or isinstance(limit, bool) \
                        or not 1 <= limit <= 64:
                    limit = None
                payload = tools.metagraph(netuid, limit, source,
                                          include_last_known)
        elif name == "live_network_stats":
            payload = tools.network_stats(include_last_known)
        elif name == "live_chain_head":
            source = arguments.get("source") or "taostats"
            if source not in ("taostats", "taoswap"):
                payload = structured_error(
                    "invalid", "source must be 'taostats' or 'taoswap'",
                    retry_safe=False)
            else:
                payload = tools.chain_head(source, include_last_known)
        elif name == "live_portfolio":
            account_raw = arguments.get("account")
            kind = arguments.get("kind") or "both"
            resolved = tools.resolve_account(str(account_raw or ""))
            account = resolved["account"]
            if not _valid_ss58(account or ""):
                payload = structured_error(
                    "invalid",
                    "account must be an ss58 coldkey or known alias "
                    "(SECURE, 5FART, CRUSTY)",
                    retry_safe=False)
            elif kind not in ("balance", "pnl", "both"):
                payload = structured_error(
                    "invalid", "kind must be balance|pnl|both",
                    retry_safe=False)
            else:
                payload = tools.portfolio(str(account), kind,
                                          include_last_known)
                if isinstance(payload, dict) and resolved.get("alias"):
                    payload["alias"] = resolved["alias"]
                    payload["alias_role"] = resolved.get("role")
                    payload["alias_ledger"] = resolved.get("ledger")
        elif name == "live_burn_leaderboard":
            limit = arguments.get("limit")
            min_burn = arguments.get("min_burn")
            max_burn = arguments.get("max_burn")
            only_enabled = bool(arguments.get("only_enabled"))
            exclude_full = bool(arguments.get("exclude_full_burn"))
            if limit is not None and (
                    not isinstance(limit, int)
                    or isinstance(limit, bool)
                    or not 1 <= limit <= MAX_LIMIT):
                payload = structured_error(
                    "invalid", "limit must be integer 1..%d" % MAX_LIMIT,
                    retry_safe=False)
            else:
                payload = tools.burn_leaderboard(
                    limit, min_burn, max_burn, only_enabled,
                    exclude_full, include_last_known)
        elif name == "live_validators":
            netuid = arguments.get("netuid")
            hotkey = arguments.get("hotkey")
            limit = arguments.get("limit")
            if netuid is not None and hotkey is not None:
                payload = structured_error(
                    "invalid", "give netuid or hotkey, not both",
                    retry_safe=False)
            elif netuid is not None and not _non_negative_int(netuid):
                payload = structured_error(
                    "invalid", "netuid must be a non-negative integer",
                    retry_safe=False)
            elif hotkey is not None and not _valid_ss58(hotkey):
                payload = structured_error(
                    "invalid", "hotkey must be a valid ss58 address",
                    retry_safe=False)
            elif limit is not None and not _int_in(limit, 1, 64):
                payload = structured_error(
                    "invalid", "limit must be integer 1..64",
                    retry_safe=False)
            else:
                payload = tools.validators(netuid, hotkey, limit,
                                           include_last_known)
        elif name == "live_account":
            resolved = tools.resolve_account(
                str(arguments.get("account") or ""))
            kind = arguments.get("kind") or "both"
            limit = arguments.get("limit")
            if not _valid_ss58(resolved["account"]):
                payload = structured_error(
                    "invalid", "account must be an ss58 coldkey or known "
                    "alias (SECURE, 5FART, CRUSTY)", retry_safe=False)
            elif kind not in ("ledger", "transfers", "both"):
                payload = structured_error(
                    "invalid", "kind must be ledger|transfers|both",
                    retry_safe=False)
            elif limit is not None and not _int_in(limit, 1, 50):
                payload = structured_error(
                    "invalid", "limit must be integer 1..50",
                    retry_safe=False)
            else:
                payload = tools.account(resolved["account"], kind, limit,
                                        include_last_known)
                if resolved.get("alias"):
                    payload["alias"] = resolved["alias"]
        elif name == "live_events":
            block = arguments.get("block")
            limit = arguments.get("limit")
            if block is not None and not _non_negative_int(block):
                payload = structured_error(
                    "invalid", "block must be a non-negative integer",
                    retry_safe=False)
            elif limit is not None and not _int_in(limit, 1, 50):
                payload = structured_error(
                    "invalid", "limit must be integer 1..50",
                    retry_safe=False)
            else:
                payload = tools.events(block, limit, include_last_known)
        elif name == "live_hyperparams":
            netuid = arguments.get("netuid")
            if not _non_negative_int(netuid):
                payload = structured_error(
                    "invalid", "netuid must be a non-negative integer",
                    retry_safe=False)
            else:
                payload = tools.hyperparams(netuid)
        elif name == "live_chain_params":
            payload = tools.chain_params()
        elif name == "live_status":
            payload = tools.status()
        else:
            payload = structured_error(
                "invalid", "unknown tool: %r (available: %s)"
                % (name, ", ".join(tool["name"] for tool in TOOLS)),
                retry_safe=False)
    except al.FatalLiveError as exc:
        payload = structured_error("unavailable", str(exc),
                                   retry_safe=False)
    except Exception as exc:  # noqa: BLE001  (never crash the tool path)
        payload = structured_error("internal", "unexpected failure: %s"
                                   % exc, retry_safe=True)
    audit.record(name, arguments,
                 payload.get("status", "error")
                 if "error" not in payload else
                 payload["error"]["category"])
    return payload


def handle_message(tools: LiveTools, audit: AuditLog,
                   message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = message.get("method")
    request_id = message.get("id")
    if not isinstance(method, str):
        return None
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        params = message.get("params") or {}
        requested = params.get("protocolVersion")
        version = (requested if requested in SUPPORTED_PROTOCOL_VERSIONS
                   else PROTOCOL_VERSION)
        return _result(request_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME,
                           "version": SERVER_VERSION},
        })
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": TOOLS})
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _error(request_id, INVALID_PARAMS,
                          "tools/call needs a name and an arguments "
                          "object")
        payload = handle_tool_call(tools, audit, name, arguments)
        return _result(request_id, {
            "content": [{"type": "text", "text": json.dumps(payload)}],
            "isError": "error" in payload,
        })
    if request_id is not None:
        return _error(request_id, METHOD_NOT_FOUND,
                      "method not supported: %s" % method)
    return None


def _result(request_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": code, "message": message}}


def serve(config_path: str = al.CONFIG_FILE, stdin: Any = None,
          stdout: Any = None) -> None:
    stdin = stdin if stdin is not None else sys.stdin
    stdout = stdout if stdout is not None else sys.stdout
    tools = LiveTools(config_path)
    try:
        config = al.load_config(config_path)
        audit_dir = os.path.dirname(al.resolve(config["db"], _REPO_ROOT))
    except al.FatalLiveError:
        audit_dir = os.path.join(_REPO_ROOT, "var", "livedata")
    audit = AuditLog(os.path.join(audit_dir, AUDIT_FILE_NAME))
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            response: Optional[Dict[str, Any]] = _error(
                None, PARSE_ERROR, "invalid JSON")
        else:
            response = (handle_message(tools, audit, message)
                        if isinstance(message, dict) else
                        _error(None, PARSE_ERROR,
                               "expected a JSON-RPC object"))
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


if __name__ == "__main__":
    config_file = sys.argv[sys.argv.index("--config") + 1] \
        if "--config" in sys.argv else al.CONFIG_FILE
    serve(config_file)
