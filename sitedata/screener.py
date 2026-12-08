"""Screener metrics, flags and change list (change: subnet-screener).

Pure functions: no store, no socket, no clock. `build` turns the raw rows
that compose.py reads into the three record lists of the screener board.
Every formula, with its inputs, units and subtensor source lines, is in
docs/screener-metrics.md.

A figure that cannot be given is None and carries one reason from
`REASONS`. Percentages are 0 to 100.
"""

import datetime
import difflib
import math
import os
import re
import statistics
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "common"))

from atlas_chain import BLOCKS_PER_DAY  # noqa: E402  (7,200: the chain's day)

RAO = 1e9
SWAP_FEE = 33 / 65535            # Swap.FeeRate default
# The validator slot of the default split, (1 - 11796/65535) / 2. Root's
# baseline share of a subnet's emission is this times its root proportion.
DEFAULT_VALIDATOR_SHARE = (1 - 11796 / 65535) / 2
OWNER_SHARE_DEFAULT = 0.18       # a share above this is off the default
OWNER_SHARE_STEP = 0.005         # a smaller rise is provider float noise
MINER_BURN_FLAG = 0.5
NEW_SUBNET_BLOCKS = 90 * BLOCKS_PER_DAY
UNLOCK_WINDOW_BLOCKS = 30 * BLOCKS_PER_DAY
TRADE_SIZES = (10, 100, 1000)    # TAO
WINDOWS = (7, 30)                # days
REFERENCE_SLACK_HOURS = 6

CONFLICTING = "conflicting"
INPUT_MISSING = "input-missing"
HISTORY_SHORT = "history-short"
HISTORY_GAP = "history-gap"
SUBNET_NEW = "subnet-new"
GATE_INACTIVE = "gate-inactive"
POOL_TOO_SMALL = "pool-too-small"
REASONS = (CONFLICTING, INPUT_MISSING, HISTORY_SHORT, HISTORY_GAP,
           SUBNET_NEW, GATE_INACTIVE, POOL_TOO_SMALL)

# State flag on a row -> its kind in the change list.
FLAG_KINDS = {
    "flag_owner_share": "owner-share-high",
    "flag_gamma": "gamma-diverted",
    "flag_miner_burn": "miner-burn-high",
    "flag_emission_off": "emission-off",
    "flag_registration_off": "registration-off",
    "flag_transfers_off": "transfers-off",
    "flag_null_consensus": "null-consensus",
    "flag_new": "new-subnet",
    "flag_contested": "contested",
}
CHANGE_KINDS = tuple(FLAG_KINDS.values()) + (
    "owner-share-rose", "owner-changed", "registered", "renamed",
    "gate-rose-above", "gate-fell-below")

# The rename rule (design D5). Both lists are tuned from the names seen on
# the chain; a wrong call costs one missed or one extra change entry.
PLACEHOLDER_NAMES = frozenset((
    "unknown", "forsale", "onsale", "sale", "tbd", "tba", "none", "null",
    "na", "test", "testing", "reserved", "unnamed", "untitled",
    "placeholder", "available", "empty", "default", "parked"))
GENERIC_WORDS = frozenset((
    "subnet", "sn", "ai", "network", "protocol", "labs", "lab", "the",
    "io", "tao", "bittensor"))
RENAME_RATIO = 0.6               # at or above: a spelling fix, not a rename

# Columns of the narrow history rows compose.py reads, in order.
HISTORY_COLUMNS = ("observed_at", "block_number", "netuid", "status",
                   "tao_reserve_rao", "alpha_reserve_rao", "quote_weight",
                   "tao_in_emission", "excess_tao_emission",
                   "registered_at_block")

# The reason field of every figure group of a row.
REASON_FIELDS = (
    ("alpha_price_reason", "change_7d_reason", "change_30d_reason",
     "drawdown_reason")
    + tuple("slip_%d_reason" % size for size in TRADE_SIZES)
    + ("flow_7d_reason", "flow_30d_reason", "sell_supply_reason",
       "chain_buys_reason", "gate_reason", "dereg_reason",
       "liquidation_reason", "lock_reason"))

Figure = Tuple[Optional[float], Optional[str]]


def _time(text: str) -> datetime.datetime:
    return datetime.datetime.fromisoformat(text)


def reference_time(times: Iterable[str], latest: str, hours: float,
                   slack_hours: float = REFERENCE_SLACK_HOURS
                   ) -> Tuple[Optional[str], Optional[str]]:
    """The pass a figure over `hours` compares the latest pass with: the
    newest pass at least `hours` older than `latest`. Returns (time, None),
    or (None, reason): no pass is that old (history too short), or the
    newest one is more than `slack_hours` older than that (a gap)."""
    target = _time(latest) - datetime.timedelta(hours=hours)
    older = [t for t in times if _time(t) <= target]
    if not older:
        return None, HISTORY_SHORT
    newest = max(older, key=_time)
    if _time(newest) < target - datetime.timedelta(hours=slack_hours):
        return None, HISTORY_GAP
    return newest, None


def alpha_price(tao_rao: Optional[int], alpha_rao: Optional[int],
                quote_weight: Optional[float]) -> Optional[float]:
    """Alpha price in TAO from the pool: (w1 / w2) x (y / x), with y the
    pool TAO, x the pool alpha, w2 the quote weight and w1 = 1 - w2."""
    if tao_rao is None or not alpha_rao or quote_weight is None \
            or not 0 < quote_weight < 1:
        return None
    return (1 - quote_weight) / quote_weight * (tao_rao / alpha_rao)


def buy_slippage(pool_tao: float, quote_weight: float, size: float,
                 fee: float = SWAP_FEE) -> Optional[float]:
    """Price paid for a buy of `size` TAO over the spot price, minus 1.
    None when the size is over half the pool."""
    if size > pool_tao / 2:
        return None
    exponent = quote_weight / (1 - quote_weight)
    out = 1 - (pool_tao / (pool_tao + size * (1 - fee))) ** exponent
    # alpha out is `out` x pool alpha; the pool alpha cancels against spot.
    return size * exponent / (out * pool_tao) - 1


def sell_slippage(pool_tao: float, quote_weight: float, size: float,
                  fee: float = SWAP_FEE) -> Optional[float]:
    """Share of value lost on a sell of the alpha worth `size` TAO at
    spot: 1 minus the TAO received over `size`. None when the size is over
    half the pool."""
    if size > pool_tao / 2:
        return None
    exponent = (1 - quote_weight) / quote_weight
    sold = size / (exponent * pool_tao)   # alpha sold over pool alpha
    received = pool_tao * (1 - (1 / (1 + sold * (1 - fee))) ** exponent)
    return 1 - received / size


def net_flow_pct(points: Sequence[Tuple[int, Optional[float],
                                        Optional[float]]],
                 max_gap_blocks: int) -> Figure:
    """Change in pool TAO that the chain did not add, as a percentage of
    the pool at the start of the window.

    `points` are the passes of the window, oldest first: (block, pool TAO,
    TAO the chain adds per block, or None when the pass has no sample).
    Between two samples the chain's TAO is their mean times the blocks
    between them; a window end without a sample uses the nearest one. An
    estimate: the chain's emission moves each block."""
    start, then = points[0][0], points[0][1]
    end, now = points[-1][0], points[-1][1]
    if then is None or now is None or then <= 0:
        return None, INPUT_MISSING
    held = [(block, rate) for block, _, rate in points if rate is not None]
    if not held:
        return None, HISTORY_GAP
    gaps = [held[0][0] - start, end - held[-1][0]]
    chain = held[0][1] * gaps[0] + held[-1][1] * gaps[1]
    for (block_a, rate_a), (block_b, rate_b) in zip(held, held[1:]):
        gaps.append(block_b - block_a)
        chain += (rate_a + rate_b) / 2 * (block_b - block_a)
    if max(gaps) > max_gap_blocks:
        return None, HISTORY_GAP
    return (now - then - chain) / then * 100, None


def root_share(validator: float, root_proportion: float) -> float:
    """Root's share of a subnet's alpha emission: its baseline, capped at
    the validator slot."""
    return min(validator, DEFAULT_VALIDATOR_SHARE * root_proportion)


def liquid_share(owner: float, validator: float, miner: float,
                 miner_burned: float, gamma: float, root: float) -> float:
    """Share of alpha emission that goes to classes that can sell it: the
    owner slot, the miner slot after miner burn, the validator slot less
    root's share, and gamma shares."""
    return owner + miner * (1 - miner_burned) + (validator - root) + gamma


def unlock_30d(decaying: float, unlock_rate: float) -> float:
    """Alpha that decaying locks release in 30 days."""
    return decaying * (1 - math.exp(-UNLOCK_WINDOW_BLOCKS / unlock_rate))


def circulating_alpha(row: Dict[str, Any]) -> Optional[float]:
    """Alpha outside the pool less protocol alpha less burned alpha."""
    parts = [row.get(key) for key in ("alpha_out_rao", "protocol_alpha_rao",
                                      "alpha_burned_rao")]
    if None in parts:
        return None
    return (parts[0] - parts[1] - parts[2]) / RAO


def liquidation_ratio(row: Dict[str, Any], price: Optional[float]) -> Figure:
    """TAO a holder receives per alpha when the subnet is dissolved, over
    the spot price. The pool TAO is shared over alpha outside the pool
    less burned alpha, plus the pool alpha when the subnet was registered
    after the refund deployment block."""
    needed = [row.get(key) for key in (
        "tao_reserve_rao", "alpha_out_rao", "alpha_burned_rao",
        "alpha_reserve_rao", "registered_at_block", "refund_block")]
    if None in needed or price is None:
        return None, INPUT_MISSING
    pool, out, burned, reserve, registered, refund = needed
    claims = out - burned + (reserve if registered > refund else 0)
    if claims <= 0 or price <= 0:
        return None, INPUT_MISSING  # a zero divisor is no input
    return pool / claims / price, None


def root_margin(rows: Sequence[Dict[str, Any]]) -> Figure:
    """Sum of the chain moving price over the subnets the chain emits to,
    minus 1. A subnet with mechanism 0 counts as price 1. At or below 0
    the chain recycles all root alpha. Chain values only, so a row that
    failed the provider cross-check still counts."""
    total = 0.0
    for row in rows:
        gates = [row.get(key) for key in ("first_emission_set",
                                          "subtoken_enabled",
                                          "registration_allowed")]
        if None in gates:
            return None, INPUT_MISSING
        if not all(gates):
            continue
        price = 1.0 if row.get("mechanism") == 0 else row.get("moving_price")
        if row.get("mechanism") is None or price is None:
            return None, INPUT_MISSING
        total += price
    return total - 1, None


def flags(row: Dict[str, Any]) -> Dict[str, Optional[bool]]:
    """The nine state flags of one stored row. A flag whose input is
    absent is None, never False. A conflicting row has no flag."""
    def test(value: Any, predicate: Any) -> Optional[bool]:
        return None if value is None else bool(predicate(value))

    if row.get("status") == CONFLICTING:
        return dict.fromkeys(FLAG_KINDS)
    block, registered = row.get("block_number"), row.get("registered_at_block")
    contested = test(row.get("king_is_owner"), lambda king: not king)
    if contested is None and row.get("locked_alpha") == 0:
        contested = False  # no lock exists, so no holder can contest
    return {
        "flag_owner_share": test(row.get("weight_owner"),
                                 lambda v: v > OWNER_SHARE_DEFAULT),
        "flag_gamma": test(row.get("gamma_share_total"), lambda v: v > 0),
        "flag_miner_burn": test(row.get("miner_burned"),
                                lambda v: v > MINER_BURN_FLAG),
        "flag_emission_off": test(row.get("emission_enabled"),
                                  lambda v: not v),
        "flag_registration_off": test(row.get("registration_allowed"),
                                      lambda v: not v),
        "flag_transfers_off": test(row.get("transfers_enabled"),
                                   lambda v: not v),
        "flag_null_consensus": test(row.get("consensus"),
                                    lambda v: v == "Null"),
        "flag_new": (None if block is None or registered is None
                     else block - registered < NEW_SUBNET_BLOCKS),
        "flag_contested": contested,
    }


def _name_words(name: Optional[str]) -> List[str]:
    """A name as lower-case words of letters and digits."""
    return re.findall(r"[^\W_]+", (name or "").lower())


def _generic(word: str) -> bool:
    return word in GENERIC_WORDS or re.fullmatch(r"v?\d+", word) is not None


def renamed(old: Optional[str], new: Optional[str]) -> bool:
    """True when a subnet's name changed in a significant way.

    Not a rename: an absent name, a change of case, spacing or punctuation,
    one placeholder for another, a shared word that is not generic, one
    name inside the other, or a spelling fix. A change between a
    placeholder and a real name is a rename in both directions."""
    old_words, new_words = _name_words(old), _name_words(new)
    old_flat, new_flat = "".join(old_words), "".join(new_words)
    if not old_flat or not new_flat or old_flat == new_flat:
        return False
    old_core = [w for w in old_words if not _generic(w)]
    new_core = [w for w in new_words if not _generic(w)]
    old_parked = not old_core or old_flat in PLACEHOLDER_NAMES
    new_parked = not new_core or new_flat in PLACEHOLDER_NAMES
    if old_parked or new_parked:
        return old_parked != new_parked
    if set(old_core) & set(new_core):
        return False
    # Generic words are left out of the two tests below: "Foo Network" to
    # "Bar Network" must not pass as a spelling fix.
    short, long = sorted(("".join(old_core), "".join(new_core)), key=len)
    if len(short) >= 3 and short in long:
        return False
    return difflib.SequenceMatcher(None, short, long).ratio() < RENAME_RATIO


def changes(latest: Sequence[Dict[str, Any]],
            older: Sequence[Dict[str, Any]],
            gate_events: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What changed between two passes, as change list entries.

    A flag entry needs the flag present in both passes. A netuid with no
    older row, or with another registration block, gives the one entry
    `registered`: its older row is another subnet. An owner share rise
    under `OWNER_SHARE_STEP` gives no entry. A `renamed` entry carries the
    earlier name. No entry holds an address."""
    before = {row["netuid"]: row for row in older}
    out: List[Dict[str, Any]] = []
    same_subnet = set()

    def entry(row: Dict[str, Any], kind: str, **fields: Any) -> None:
        out.append(dict({"netuid": row["netuid"], "name": row.get("name"),
                         "kind": kind, "state": None, "from_value": None,
                         "to_value": None, "at": None,
                         "previous_name": None}, **fields))

    for row in latest:
        old = before.get(row["netuid"])
        registered = row.get("registered_at_block")
        if old is None:
            entry(row, "registered")
            continue
        if registered is None or old.get("registered_at_block") is None:
            continue  # which subnet held the netuid is not known
        if registered != old["registered_at_block"]:
            entry(row, "registered")
            continue
        same_subnet.add(row["netuid"])
        now_flags, old_flags = flags(row), flags(old)
        for flag, kind in FLAG_KINDS.items():
            if None not in (now_flags[flag], old_flags[flag]) \
                    and now_flags[flag] != old_flags[flag]:
                entry(row, kind, state="set" if now_flags[flag] else "cleared")
        # The owner and the name are stored on every row, a conflicting
        # one included.
        if None not in (row.get("owner"), old.get("owner")) \
                and row["owner"] != old["owner"]:
            entry(row, "owner-changed")
        if renamed(old.get("name"), row.get("name")):
            entry(row, "renamed", previous_name=old["name"])
        if CONFLICTING in (row.get("status"), old.get("status")):
            continue
        share, old_share = row.get("weight_owner"), old.get("weight_owner")
        if None not in (share, old_share) \
                and share - old_share >= OWNER_SHARE_STEP:
            entry(row, "owner-share-rose", from_value=old_share * 100,
                  to_value=share * 100)
    names = {row["netuid"]: row for row in latest}
    for event in gate_events:
        if event["netuid"] in same_subnet:
            entry(names[event["netuid"]], "gate-" + event["direction"],
                  at=event["observed_at"])
    return sorted(out, key=lambda e: (e["netuid"], e["kind"], e["at"] or ""))


def _percent(value: Optional[float]) -> Optional[float]:
    return None if value is None else value * 100


def _price_then(item: Optional[Sequence[Any]], registered: int
                ) -> Tuple[Optional[float], Optional[str]]:
    """Price of one history row, when it is a row of the same subnet."""
    if item is None:
        return None, HISTORY_GAP
    if item[9] != registered:
        return None, SUBNET_NEW
    price = alpha_price(item[4], item[5], item[6])
    return price, None if price is not None else INPUT_MISSING


def build(src: Dict[str, Any]) -> Dict[str, Any]:
    """The screener board's records from compose.screener_raw output:
    {generated_at, network, rows, changes}. `changes` is None when no
    comparison pass exists. Field names are the source names of
    sitedata/allowlist.json."""
    latest: List[Dict[str, Any]] = sorted(src["latest"],
                                          key=lambda row: row["netuid"])
    latest_at: str = latest[0]["observed_at"]
    block_now: int = latest[0]["block_number"]
    max_gap = int(src["max_gap_blocks"])

    # History rows (HISTORY_COLUMNS) per subnet, oldest first.
    history: Dict[int, List[Sequence[Any]]] = {}
    for item in src.get("history") or []:
        history.setdefault(item[2], []).append(item)
    for items in history.values():
        items.sort(key=lambda item: item[1])
    clock = {at: _time(at) for at in
             {item[0] for item in src.get("history") or []} | {latest_at}}
    reference = {days: reference_time(clock, latest_at, days * 24)
                 for days in WINDOWS}
    day_ago = clock[latest_at] - datetime.timedelta(hours=24)

    # One price per subnet and UTC day: the first screener pass of the day,
    # else the first panel pass, kept when the row is the same subnet.
    panel_days: Dict[int, Dict[str, Tuple[int, float]]] = {}
    for at, block, netuid, price in src.get("panel_daily") or []:
        if price is not None and block is not None:
            panel_days.setdefault(netuid, {}).setdefault(at[:10],
                                                         (block, price))
    chain_days: Dict[int, Dict[str, Sequence[Any]]] = {}
    for item in src.get("daily") or []:
        chain_days.setdefault(item[2], {}).setdefault(item[0][:10], item)

    def daily_prices(netuid: int, registered: int) -> List[float]:
        prices = {day: price for day, (block, price)
                  in panel_days.get(netuid, {}).items() if block > registered}
        for day, item in chain_days.get(netuid, {}).items():
            price, _ = _price_then(item, registered)
            if price is not None:
                prices[day] = price
        return list(prices.values())

    def past_price(netuid: int, registered: int, days: int
                   ) -> Tuple[Optional[float], Optional[str], Optional[str]]:
        """(price `days` ago, its source, the reason when absent)."""
        if block_now - registered < days * BLOCKS_PER_DAY:
            return None, None, SUBNET_NEW
        when, reason = reference[days]
        if when is not None:
            item = next((item for item in history.get(netuid, [])
                         if item[0] == when), None)
            price, reason = _price_then(item, registered)
            return price, "chain" if price is not None else None, reason
        panel = (src.get("panel_refs") or {}).get(str(days))
        if reason != HISTORY_SHORT or not panel:
            return None, None, reason
        if panel.get("observed_at") is None:
            return None, None, panel.get("reason") or HISTORY_SHORT
        for panel_netuid, block, price in panel.get("rows") or []:
            if panel_netuid == netuid:
                if block is None or price is None or price <= 0:
                    return None, None, INPUT_MISSING
                if block <= registered:
                    return None, None, SUBNET_NEW
                return price, "provider", None
        return None, None, HISTORY_GAP

    def flow(netuid: int, registered: int, days: int) -> Figure:
        if block_now - registered < days * BLOCKS_PER_DAY:
            return None, SUBNET_NEW
        when, reason = reference[days]
        if when is None:
            return None, reason
        window = [item for item in history.get(netuid, [])
                  if clock[item[0]] >= clock[when]]
        if not window or window[0][0] != when or window[-1][0] != latest_at:
            return None, HISTORY_GAP
        if window[0][9] != registered:
            return None, SUBNET_NEW
        points = []
        for _, block, _, status, tao, _, _, tao_in, excess, _ in window:
            sample = status == "ok" and None not in (tao_in, excess)
            points.append((block, None if tao is None else tao / RAO,
                           tao_in + excess if sample else None))
        return net_flow_pct(points, max_gap)

    gate = src.get("gate")
    shares = {netuid: share for netuid, share in src.get("shares") or []}

    rows: List[Dict[str, Any]] = []
    for row in latest:
        netuid = row["netuid"]
        out: Dict[str, Any] = {"netuid": netuid, "name": row.get("name"),
                               "status": row.get("status")}
        out.update(flags(row))
        if row.get("status") == CONFLICTING:
            out.update(dict.fromkeys(REASON_FIELDS, CONFLICTING))
            rows.append(out)
            continue
        registered = row.get("registered_at_block")

        # Price trend.
        pool = (None if row.get("tao_reserve_rao") is None
                else row["tao_reserve_rao"] / RAO)
        weight = row.get("quote_weight")
        price = alpha_price(row.get("tao_reserve_rao"),
                            row.get("alpha_reserve_rao"), weight)
        out["pool_tao"] = pool
        out["alpha_price"] = price
        if price is None:
            out["alpha_price_reason"] = INPUT_MISSING
        for days in WINDOWS:
            key = "change_%dd" % days
            then, source, reason = (
                (None, None, INPUT_MISSING)
                if price is None or registered is None
                else past_price(netuid, registered, days))
            if then is not None:
                out[key + "_pct"] = (price / then - 1) * 100
            out[key + "_source"] = source
            out[key + "_reason"] = reason
        if price is None or registered is None:
            out["drawdown_reason"] = INPUT_MISSING
        else:
            seen = daily_prices(netuid, registered)
            if seen:
                out["drawdown_pct"] = (price / max(seen + [price]) - 1) * 100
            else:
                out["drawdown_reason"] = HISTORY_SHORT

        # Slippage for fixed sizes.
        usable = pool is not None and pool > 0 and weight is not None \
            and 0 < weight < 1
        for size in TRADE_SIZES:
            if not usable:
                out["slip_%d_reason" % size] = INPUT_MISSING
            elif size > pool / 2:
                out["slip_%d_reason" % size] = POOL_TOO_SMALL
            else:
                out["buy_%d_pct" % size] = _percent(
                    buy_slippage(pool, weight, size))
                out["sell_%d_pct" % size] = _percent(
                    sell_slippage(pool, weight, size))

        # Net flow, an estimate.
        for days in WINDOWS:
            out["flow_%dd_pct" % days], out["flow_%dd_reason" % days] = (
                (None, INPUT_MISSING) if registered is None
                else flow(netuid, registered, days))

        # Structural sell supply against chain buys.
        owner, validator, miner = (row.get("weight_owner"),
                                   row.get("weight_validator"),
                                   row.get("weight_miner"))
        inputs = (owner, validator, miner, row.get("miner_burned"),
                  row.get("gamma_share_total"), row.get("root_proportion"),
                  row.get("alpha_out_emission_rao"), price)
        if None in inputs or not usable:
            out["sell_supply_reason"] = INPUT_MISSING
        else:
            root = root_share(validator, row["root_proportion"])
            liquid = liquid_share(owner, validator, miner,
                                  row["miner_burned"],
                                  row["gamma_share_total"], root)
            supply = (row["alpha_out_emission_rao"] / RAO * BLOCKS_PER_DAY
                      * liquid * price)
            out.update(sell_supply_tao=supply,
                       sell_supply_pct=supply / pool * 100,
                       liquid_share_pct=liquid * 100,
                       root_share_pct=root * 100)
        samples = [item[8] for item in history.get(netuid, [])
                   if clock[item[0]] > day_ago and item[3] == "ok"
                   and item[8] is not None and item[9] == registered]
        if not samples or not usable:
            out["chain_buys_reason"] = INPUT_MISSING
        else:
            buys = statistics.fmean(samples) * BLOCKS_PER_DAY
            out.update(chain_buys_tao=buys, chain_buys_pct=buys / pool * 100)

        # Gate ratio, from the latest stored gate pass.
        share = shares.get(netuid)
        if gate is not None and not gate.get("gate_active"):
            out["gate_reason"] = GATE_INACTIVE
        elif gate is None or share is None or not gate.get("theta"):
            out["gate_reason"] = INPUT_MISSING
        else:
            out["gate_ratio"] = share / gate["theta"]

        # Deregistration risk. An immune subnet has no prune rank.
        immune = row.get("is_immune")
        out["prune_rank"] = row.get("prune_rank")
        out["immune"] = None if immune is None else bool(immune)
        if immune is None:
            out["dereg_reason"] = INPUT_MISSING
        out["liquidation_ratio"], out["liquidation_reason"] = (
            liquidation_ratio(row, price))

        # Lock profile. Lock totals are provider figures at `lock_block`.
        circulating = circulating_alpha(row)
        locked, perpetual = (row.get("locked_alpha"),
                             row.get("locked_perpetual_alpha"))
        if None in (circulating, locked, perpetual, src.get("unlock_rate")) \
                or circulating <= 0:
            out["lock_reason"] = INPUT_MISSING  # a zero divisor is no input
        else:
            out.update(
                locked_pct=locked / circulating * 100,
                perpetual_pct=perpetual / circulating * 100,
                unlock_30d_pct=unlock_30d(
                    locked - perpetual, src["unlock_rate"])
                / circulating * 100,
                lock_block=row.get("lock_block"))

        out["owner_share_pct"] = _percent(owner)
        out["miner_burn_pct"] = _percent(row.get("miner_burned"))
        out["gamma_share_pct"] = _percent(row.get("gamma_share_total"))
        rows.append(out)

    week = [row["change_7d_pct"] for row in rows if "change_7d_pct" in row]
    median = statistics.median(week) if week else None
    for row in rows:
        if "change_7d_pct" in row:
            row["vs_median_7d_pct"] = row["change_7d_pct"] - median
    month = [row["change_30d_pct"] for row in rows if "change_30d_pct" in row]

    margin, margin_reason = root_margin(latest)
    older = src.get("older")
    panel_blocks = [row["panel_block"] for row in latest
                    if row.get("panel_block") is not None]
    network = {
        "block_number": block_now,
        "panel_block": max(panel_blocks) if panel_blocks else None,
        "subnet_count": len(latest),
        "subnet_limit": src.get("subnet_limit"),
        "subnet_limit_block": src.get("subnet_limit_block"),
        "conflicting_count": sum(1 for row in latest
                                 if row.get("status") == CONFLICTING),
        "chain_only_count": sum(1 for row in latest
                                if row.get("status") == "chain-only"),
        "root_margin": margin,
        "root_margin_reason": margin_reason,
        "breadth_pct": (sum(1 for value in month if value > 0)
                        / len(month) * 100 if month else None),
        "breadth_reason": None if month else HISTORY_SHORT,
        "median_7d_pct": median,
        "tao_usd": src.get("tao_usd"),
        "tao_usd_date": src.get("tao_usd_date"),
        "bar": gate.get("theta") if gate else None,
        "bar_mode": gate.get("bar_mode") if gate else None,
        "bar_block": gate.get("block_number") if gate else None,
        "bar_active": bool(gate.get("gate_active")) if gate else None,
        "changes_since": older[0]["observed_at"] if older else None,
        "changes_reason": None if older else (src.get("older_reason")
                                              or HISTORY_SHORT),
    }
    return {"generated_at": latest_at, "network": network, "rows": rows,
            "changes": changes(latest, older, src.get("gate_events") or [])
            if older else None}
