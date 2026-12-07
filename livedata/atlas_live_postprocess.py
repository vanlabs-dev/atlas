"""Pinned-schema validation and the per-operation post-processors: typed
values and provenance from a provider reply. Pure: no network, no store.

Split out of atlas_live.py unchanged (change: split-large-modules).
`atlas_live` imports every name back; import from there."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from atlas_live_base import (
    _MODULE_DIR, FatalLiveError,
)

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
    "king", "total_locked", "total_locked_perpetual",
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
    # Screener cross-check (change: subnet-screener). In rao, unlike the
    # whole-unit pool fields above.
    ("alpha_chain_owned", "alpha_chain_owned"),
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
        # Emission split and gamma shares (change: subnet-screener), as
        # 0-1 fractions. An absent field stays absent, never zero.
        weights = row.get("emission_weights")
        item["emission_weights"] = {
            key: weights.get(key) for key in ("owner", "validator", "miner")
        } if isinstance(weights, dict) else None
        gamma = row.get("gamma_emission_shares")
        item["gamma_emission_shares"] = [
            {"netuid": share.get("netuid"), "share": share.get("share")}
            for share in gamma if isinstance(share, dict)
        ] if isinstance(gamma, list) else None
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
