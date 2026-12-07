"""Screener snapshot bookkeeping (change: subnet-screener): the table, the
rows of one pass from one chain read and one provider panel, the chain and
provider cross-check, and the retention prune. Store only: no network.

`atlas_live` imports every name back; import from there."""

from __future__ import annotations

import datetime
import math
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple

from atlas_live_base import FatalLiveError
from atlas_live_codec import EXPECTED_DEFAULTS, _ITEM_PALLET, decode_by_codec
from atlas_live_gate import ROOT_NETUID

SCREENER_PROVIDER = "taoswap"
SCREENER_OPERATION = "poll_screener"
SCREENER_OK = "ok"
SCREENER_CONFLICTING = "conflicting"
SCREENER_CHAIN_ONLY = "chain-only"
SCREENER_UNIVERSE_ITEM = "SubnetworkN"

# Every chain map one pass reads, at one finalized block. Balances are raw
# u64 in rao (1e9 per unit).
SCREENER_MAP_ITEMS: Dict[str, str] = {
    "SubnetworkN": "u16",
    "SubnetTAO": "u64",
    "SubnetAlphaIn": "u64",
    "SubnetAlphaOut": "u64",
    "SubnetProtocolAlpha": "u64",
    "AlphaBurned": "u64",
    "SubnetMovingPrice": "i96f32",
    "SwapBalancer": "perquintill",
    "SubnetAlphaOutEmission": "u64",
    "MinerBurned": "u96f32",
    "SubnetEmissionEnabled": "bool",
    "NetworkRegistrationAllowed": "bool",
    "SubtokenEnabled": "bool",
    "FirstEmissionBlockNumber": "u64",
    "SubnetMechanism": "u16",
    "TransferToggle": "bool",
    "SubnetEpochConsensus": "epoch_consensus",
    "NetworkRegisteredAt": "u64",
    "SubnetOwner": "account_id",
    "SubnetIdentitiesV3": "identity_name",
}

# Stored column -> chain item. `first_emission_set` (presence of
# FirstEmissionBlockNumber), `refund_block` (a plain value, the same on
# every row of a pass) and `name` are built apart.
_CHAIN_COLUMNS: Tuple[Tuple[str, str], ...] = (
    ("tao_reserve_rao", "SubnetTAO"),
    ("alpha_reserve_rao", "SubnetAlphaIn"),
    ("alpha_out_rao", "SubnetAlphaOut"),
    ("protocol_alpha_rao", "SubnetProtocolAlpha"),
    ("alpha_burned_rao", "AlphaBurned"),
    ("moving_price", "SubnetMovingPrice"),
    ("quote_weight", "SwapBalancer"),
    ("alpha_out_emission_rao", "SubnetAlphaOutEmission"),
    ("miner_burned", "MinerBurned"),
    ("emission_enabled", "SubnetEmissionEnabled"),
    ("registration_allowed", "NetworkRegistrationAllowed"),
    ("subtoken_enabled", "SubtokenEnabled"),
    ("mechanism", "SubnetMechanism"),
    ("transfers_enabled", "TransferToggle"),
    ("consensus", "SubnetEpochConsensus"),
    ("registered_at_block", "NetworkRegisteredAt"),
    ("owner", "SubnetOwner"),
)


def _number(value: Any) -> Optional[float]:
    """A finite provider number, else absent. A bool is not a number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _whole(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _flag(value: Any) -> Optional[int]:
    return int(value) if isinstance(value, bool) else None


def _gamma_total(value: Any) -> Optional[float]:
    """Sum of a subnet's gamma emission shares. No list is absent; an
    empty list is zero; a share that is not a number fails the sum."""
    if not isinstance(value, list):
        return None
    shares = [_number(share.get("share")) if isinstance(share, dict)
              else None for share in value]
    return None if None in shares else float(sum(shares))


# Stored column -> (field of the validated panel row, cast). The field is
# the name a health event gives when every row lacks it.
_PROVIDER_COLUMNS: Tuple[Tuple[str, str, Callable[[Any], Any]], ...] = (
    ("tao_in_emission", "tao_in_emission", _number),
    ("excess_tao_emission", "excess_tao_emission", _number),
    ("weight_owner", "emission_weights.owner", _number),
    ("weight_validator", "emission_weights.validator", _number),
    ("weight_miner", "emission_weights.miner", _number),
    ("gamma_share_total", "gamma_emission_shares", _gamma_total),
    ("root_proportion", "root_proportion", _number),
    ("locked_alpha", "conviction.total_locked", _number),
    ("locked_perpetual_alpha", "conviction.total_locked_perpetual", _number),
    ("lock_block", "conviction.as_of_block", _whole),
    ("king_is_owner", "conviction.king_is_owner", _flag),
    ("prune_rank", "dereg.prune_rank", _whole),
    ("is_immune", "dereg.is_immune", _flag),
)
# Fields a real panel leaves empty on some rows by design: a subnet with no
# lock has no top holder, and an immune subnet has no prune rank. They are
# still reported when EVERY row lacks them.

# Cross-checked items: (name, chain column, divisor that brings the chain
# value to the provider's unit, panel field). Pool reserves and emission
# are whole units at the provider and rao on the chain; protocol alpha is
# rao at both.
SCREENER_CROSS_CHECK: Tuple[Tuple[str, str, float, str], ...] = (
    ("pool_tao", "tao_reserve_rao", 1e9, "root_in_pool"),
    ("pool_alpha", "alpha_reserve_rao", 1e9, "alpha_in_pool"),
    ("moving_price", "moving_price", 1.0, "moving_price_tao"),
    ("protocol_alpha", "protocol_alpha_rao", 1.0, "alpha_chain_owned"),
    ("alpha_emission", "alpha_out_emission_rao", 1e9, "alpha_out_emission"),
)

SCREENER_COLUMNS: Tuple[str, ...] = (
    ("observed_at", "block_number", "panel_block", "netuid", "name",
     "status", "conflict")
    + tuple(column for column, _ in _CHAIN_COLUMNS)
    + ("first_emission_set", "refund_block")
    + tuple(column for column, _, _ in _PROVIDER_COLUMNS))

_COLUMN_TYPES = {
    "observed_at": "TEXT NOT NULL", "block_number": "INTEGER NOT NULL",
    "netuid": "INTEGER NOT NULL", "name": "TEXT",
    "status": "TEXT NOT NULL", "conflict": "TEXT", "consensus": "TEXT",
    "owner": "TEXT", "moving_price": "REAL", "quote_weight": "REAL",
    "miner_burned": "REAL", "tao_in_emission": "REAL",
    "excess_tao_emission": "REAL", "weight_owner": "REAL",
    "weight_validator": "REAL", "weight_miner": "REAL",
    "gamma_share_total": "REAL", "root_proportion": "REAL",
    "locked_alpha": "REAL", "locked_perpetual_alpha": "REAL",
}

# One row per subnet per pass, raw inputs only (design D3). Amounts keep
# the unit of their source and the column name states it. The composer
# reads 30 days of passes by netuid, hence the index.
SCREENER_SCHEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS screener_snapshot (\n"
    "    id INTEGER PRIMARY KEY,\n"
    + "".join("    %s %s,\n" % (column, _COLUMN_TYPES.get(column, "INTEGER"))
              for column in SCREENER_COLUMNS)[:-2]
    + "\n);\n"
    "CREATE INDEX IF NOT EXISTS screener_snapshot_netuid\n"
    "    ON screener_snapshot (netuid, observed_at);\n")


def ensure_screener_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(SCREENER_SCHEMA_SQL)


def screener_tolerances(scfg: Dict[str, Any]) -> Dict[str, float]:
    """The configured tolerance of every cross-checked item. A missing or
    bad one stops the pass: no built-in value stands in for it."""
    configured = scfg.get("tolerances") or {}
    out: Dict[str, float] = {}
    for name, _, _, _ in SCREENER_CROSS_CHECK:
        value = _number(configured.get(name))
        if value is None or value < 0:
            raise FatalLiveError("screener.tolerances.%s is not a number of "
                                 "0 or more" % name)
        out[name] = value
    return out


def _dig(row: Dict[str, Any], path: str) -> Any:
    value: Any = row
    for key in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _chain_value(maps: Dict[str, Any], item: str, netuid: int) -> Any:
    """One subnet's decoded value of one item. A failed item or a failed
    decode is absent. An unset key is the declared runtime default, and
    absent when the item has none."""
    if item in (maps.get("failed_items") or {}) or netuid in (
            (maps.get("failures") or {}).get(item) or {}):
        return None
    values = (maps.get("values") or {}).get(item) or {}
    if netuid in values:
        return values[netuid]
    default = EXPECTED_DEFAULTS.get((_ITEM_PALLET[item], item))
    if default is None:
        return None
    return decode_by_codec(SCREENER_MAP_ITEMS[item], "0x" + default)


def screener_deviation(chain: float, provider: float) -> float:
    """Relative difference of two values, 0 to 1, over the larger one."""
    if chain == provider:
        return 0.0
    return abs(chain - provider) / max(abs(chain), abs(provider))


def build_screener_rows(maps: Dict[str, Any], refund_block: Optional[int],
                        panel_rows: Optional[List[Dict[str, Any]]],
                        tolerances: Dict[str, float]) -> Dict[str, Any]:
    """The rows of one pass, one per registered non-root subnet.

    `maps` is a `read_subnet_maps` result over `SCREENER_MAP_ITEMS`.
    `panel_rows` is the validated panel, or None when the panel is not
    usable: every row is then chain-only. A subnet the panel does not list
    is chain-only too. A chain-only row holds no provider value and is not
    cross-checked. The stored value of a cross-checked item is the chain
    value.

    Returns {rows, max_deviation, unlisted, missing_fields}."""
    by_netuid = {row.get("netuid"): row for row in panel_rows or []
                 if isinstance(row, dict)}
    present = (maps.get("values") or {}).get("FirstEmissionBlockNumber") or {}
    first_failed = ("FirstEmissionBlockNumber" in (
        maps.get("failed_items") or {}))
    first_failures = (maps.get("failures") or {}).get(
        "FirstEmissionBlockNumber") or {}
    names = (maps.get("values") or {}).get("SubnetIdentitiesV3") or {}
    rows: List[Dict[str, Any]] = []
    unlisted: List[int] = []
    max_deviation: Dict[str, Optional[float]] = {
        name: None for name, _, _, _ in SCREENER_CROSS_CHECK}
    for netuid in sorted(n for n in (maps.get("values") or {}).get(
            SCREENER_UNIVERSE_ITEM) or {} if n != ROOT_NETUID):
        panel = by_netuid.get(netuid)
        row: Dict[str, Any] = {"netuid": netuid, "conflict": None,
                               "refund_block": refund_block}
        for column, item in _CHAIN_COLUMNS:
            row[column] = _chain_value(maps, item, netuid)
        row["first_emission_set"] = (
            None if first_failed or netuid in first_failures
            else int(netuid in present))
        row["name"] = names.get(netuid) or (
            panel.get("name") if panel else None) or None
        if panel is None:
            row["status"] = SCREENER_CHAIN_ONLY
            for column, _, _ in _PROVIDER_COLUMNS:
                row[column] = None
            if panel_rows is not None:
                unlisted.append(netuid)
            rows.append(row)
            continue
        for column, path, cast in _PROVIDER_COLUMNS:
            row[column] = cast(_dig(panel, path))
        conflicts: List[str] = []
        for name, column, divisor, field in SCREENER_CROSS_CHECK:
            provider = _number(panel.get(field))
            if row[column] is None or provider is None:
                continue  # nothing to compare; the input is already absent
            chain = row[column] / divisor
            deviation = screener_deviation(chain, provider)
            if max_deviation[name] is None or deviation > max_deviation[name]:
                max_deviation[name] = deviation
            if deviation > tolerances[name]:
                conflicts.append("%s: chain %r, provider %r"
                                 % (name, chain, provider))
        row["status"] = SCREENER_CONFLICTING if conflicts else SCREENER_OK
        row["conflict"] = "; ".join(conflicts) or None
        rows.append(row)

    # A field no full row holds as a usable value: the provider dropped
    # it or changed its type.
    full = [row for row in rows if row["status"] != SCREENER_CHAIN_ONLY]
    missing = [path for column, path, _ in _PROVIDER_COLUMNS
               if full and all(row[column] is None for row in full)]
    missing += [field for _, _, _, field in SCREENER_CROSS_CHECK
                if full and all(_number(by_netuid[row["netuid"]].get(field))
                                is None for row in full)]
    return {"rows": rows, "max_deviation": max_deviation,
            "unlisted": unlisted, "missing_fields": missing}


def record_screener_rows(connection: sqlite3.Connection, observed_at: str,
                         block_number: int, panel_block: Optional[int],
                         rows: List[Dict[str, Any]]) -> int:
    """Insert the rows of one pass. The caller commits. A chain-only row
    carries no panel block: the panel was not used for it."""
    statement = "INSERT INTO screener_snapshot (%s) VALUES (%s)" % (
        ", ".join(SCREENER_COLUMNS), ", ".join("?" * len(SCREENER_COLUMNS)))
    for row in rows:
        stored = dict(row, observed_at=observed_at, block_number=block_number,
                      panel_block=(None if row["status"]
                                   == SCREENER_CHAIN_ONLY else panel_block))
        connection.execute(statement,
                           [stored[column] for column in SCREENER_COLUMNS])
    return len(rows)


def prune_screener_snapshot(connection: sqlite3.Connection,
                            retention_days: int,
                            now: Optional[datetime.datetime] = None) -> int:
    """Delete the passes older than `retention_days`, except the first pass
    of each UTC day, which is kept forever. The caller commits. Every row
    of a pass has the same `observed_at`, in UTC."""
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    cutoff = (moment - datetime.timedelta(days=retention_days)).isoformat()
    cursor = connection.execute(
        "DELETE FROM screener_snapshot WHERE observed_at < ? "
        "AND observed_at NOT IN (SELECT MIN(observed_at) "
        "FROM screener_snapshot WHERE observed_at < ? "
        "GROUP BY substr(observed_at, 1, 10))", (cutoff, cutoff))
    return cursor.rowcount
