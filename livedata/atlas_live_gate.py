"""Gate bookkeeping from values already read: demand shares, the sides
ledger and the panel snapshot. Store only: no network.

Split out of atlas_live.py unchanged (change: split-large-modules).
`atlas_live` imports every name back; import from there."""

from __future__ import annotations

import datetime
import sqlite3
from typing import Any, Dict, List, Optional

from atlas_live_base import _parse_iso
from atlas_live_codec import expected_default
from atlas_time import utc_now as _utc_now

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
