"""Screener metrics, flags and change list (sitedata/screener.py).

Every figure here is checked by hand; the working is in the comment
beside it. No test opens a store or a socket, except the last class,
which reads an in-memory store through compose.screener_raw.
"""

import datetime
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITEDATA = os.path.dirname(HERE)
ROOT = os.path.dirname(SITEDATA)
sys.path.insert(0, SITEDATA)
sys.path.insert(0, os.path.join(ROOT, "livedata"))

import atlas_sitedata as site  # noqa: E402
import compose  # noqa: E402
import screener as sc  # noqa: E402

NOW = datetime.datetime(2026, 12, 8, 12, 0, tzinfo=datetime.timezone.utc)
BLOCK = 9_680_000
REGISTERED = BLOCK - 2_000_000
RAO = 10 ** 9
ADDRESS = "0x" + "ab" * 32


def at(hours: float) -> str:
    return (NOW - datetime.timedelta(hours=hours)).isoformat()


def block(hours: float) -> int:
    return BLOCK - int(hours * 300)


def row(netuid=1, hours=0, **over):
    """One stored row: pool 100,000 TAO and 2,000,000 alpha at weight 0.5
    (price 0.05), 2,400,000 alpha circulating, the default split."""
    base = {
        "observed_at": at(hours), "block_number": block(hours),
        "panel_block": block(hours) + 1, "netuid": netuid, "name": "Alpha",
        "status": "ok", "conflict": None,
        "tao_reserve_rao": 100_000 * RAO, "alpha_reserve_rao": 2_000_000 * RAO,
        "alpha_out_rao": 3_000_000 * RAO, "protocol_alpha_rao": 500_000 * RAO,
        "alpha_burned_rao": 100_000 * RAO, "moving_price": 0.05,
        "quote_weight": 0.5, "alpha_out_emission_rao": RAO,
        "miner_burned": 0.0, "emission_enabled": 1, "registration_allowed": 1,
        "subtoken_enabled": 1, "mechanism": 1, "transfers_enabled": 1,
        "consensus": "Yuma", "registered_at_block": REGISTERED,
        "owner": ADDRESS, "first_emission_set": 1,
        "refund_block": REGISTERED + 1,
        "tao_in_emission": 0.01, "excess_tao_emission": 0.02,
        "weight_owner": 0.18, "weight_validator": 0.41, "weight_miner": 0.41,
        "gamma_share_total": 0.0, "root_proportion": 0.1,
        "locked_alpha": 600_000.0, "locked_perpetual_alpha": 500_000.0,
        "lock_block": block(hours) - 20, "king_is_owner": 1,
        "prune_rank": 50, "is_immune": 0,
    }
    base.update(over)
    return base


def chain_only(netuid=1, hours=0, **over):
    absent = dict.fromkeys((
        "panel_block", "tao_in_emission", "excess_tao_emission",
        "weight_owner", "weight_validator", "weight_miner",
        "gamma_share_total", "root_proportion", "locked_alpha",
        "locked_perpetual_alpha", "lock_block", "king_is_owner",
        "prune_rank", "is_immune"))
    return row(netuid, hours, status="chain-only", **dict(absent, **over))


def hist(stored):
    """The narrow history row of one stored row."""
    return [stored[column] for column in sc.HISTORY_COLUMNS]


def source(latest, history=(), **over):
    """screener.build input: the latest pass plus older stored rows."""
    base = {
        "latest": list(latest), "older": None, "older_reason": sc.HISTORY_SHORT,
        "history": [hist(r) for r in list(history) + list(latest)],
        "daily": [], "panel_refs": {}, "panel_daily": [],
        "gate": None, "shares": [], "gate_events": [],
        "unlock_rate": 934_866.0, "subnet_limit": 160,
        "subnet_limit_block": BLOCK - 50, "tao_usd": 153.07,
        "tao_usd_date": "2026-12-07", "max_gap_blocks": 14_400,
    }
    base.update(over)
    return base


def one(latest_row, history=(), **over):
    """The board row of a one-subnet pass."""
    return sc.build(source([latest_row], history, **over))["rows"][0]


class FormulaTest(unittest.TestCase):
    def test_price_from_reserves(self):
        # 188,091 / 3,241,888 = 0.058019 at equal weights.
        self.assertAlmostEqual(
            sc.alpha_price(188_091 * RAO, 3_241_888 * RAO, 0.5), 0.05802, 5)

    def test_price_uses_the_pool_weight(self):
        # w2 = 0.25, w1 = 0.75: (0.75 / 0.25) x (100 / 1000) = 0.3.
        self.assertAlmostEqual(sc.alpha_price(100, 1000, 0.25), 0.3)

    def test_price_needs_every_input(self):
        self.assertIsNone(sc.alpha_price(None, 1000, 0.5))
        self.assertIsNone(sc.alpha_price(100, 0, 0.5))
        self.assertIsNone(sc.alpha_price(100, 1000, None))
        self.assertIsNone(sc.alpha_price(100, 1000, 1.0))

    def test_buy_at_equal_weights(self):
        # 1,000 TAO into 100,000 TAO, fee 33/65535: 999.4964 TAO reach the
        # pool, alpha out is 999.4964 / 100,999.4964 = 0.989606% of the
        # pool alpha, so the price paid is 1000 / 989.606 = 1.010503 x spot.
        self.assertAlmostEqual(sc.buy_slippage(100_000, 0.5, 1000) * 100,
                               1.05, 2)

    def test_buy_at_unequal_weights(self):
        # No fee, w2 = 0.25: alpha out is 1 - (1000/1100)^(1/3) = 3.1271%
        # of the pool alpha; spot is 3 x (y/x); paid over spot is
        # 100 / (3 x 0.031271 x 1000) = 1.06594.
        self.assertAlmostEqual(sc.buy_slippage(1000, 0.25, 100, fee=0.0),
                               0.06594, 4)

    def test_a_sell_is_not_a_buy(self):
        # Selling the alpha worth 1,000 TAO at spot (1% of the pool alpha)
        # returns 100,000 x (1 - 1 / 1.00999496) = 989.606... less the fee
        # share: 1 - 989.7 / 1000 = 1.04%.
        sell = sc.sell_slippage(100_000, 0.5, 1000) * 100
        self.assertAlmostEqual(sell, 1.04, 2)
        self.assertNotAlmostEqual(sell,
                                  sc.buy_slippage(100_000, 0.5, 1000) * 100, 3)

    def test_a_size_over_half_the_pool_has_no_figure(self):
        self.assertIsNone(sc.buy_slippage(1500, 0.5, 1000))
        self.assertIsNone(sc.sell_slippage(1500, 0.5, 1000))
        self.assertIsNotNone(sc.buy_slippage(2000, 0.5, 1000))

    def test_thirty_day_unlock(self):
        # 1000 x (1 - exp(-216000 / 934866)) = 1000 x 0.2063 = 206.
        self.assertAlmostEqual(sc.unlock_30d(1000, 934_866), 206, 0)

    def test_liquid_share_on_the_default_split(self):
        # 0.18 + 0.41 + (0.41 - 0.05) = 0.95.
        self.assertAlmostEqual(
            sc.liquid_share(0.18, 0.41, 0.41, 0.0, 0.0, 0.05), 0.95)

    def test_full_miner_burn_removes_the_miner_slot(self):
        # 0.18 + 0 + (0.41 - 0.05) = 0.54.
        self.assertAlmostEqual(
            sc.liquid_share(0.18, 0.41, 0.41, 1.0, 0.0, 0.05), 0.54)

    def test_root_share_is_capped_at_the_validator_slot(self):
        # Baseline 0.41 x 0.5 = 0.205; a 10% validator slot caps it.
        self.assertAlmostEqual(sc.root_share(0.41, 0.5), 0.205, 4)
        self.assertEqual(sc.root_share(0.1, 0.5), 0.1)

    def test_liquidation_below_spot(self):
        # 20,000 TAO over 1,000,000 alpha pays 0.02; spot is 0.05.
        stored = row(tao_reserve_rao=20_000 * RAO,
                     alpha_out_rao=1_100_000 * RAO)
        ratio, reason = sc.liquidation_ratio(stored, 0.05)
        self.assertAlmostEqual(ratio, 0.4)
        self.assertIsNone(reason)

    def test_liquidation_counts_pool_alpha_after_the_refund_block(self):
        # Registered after the refund block: the divisor gains the
        # 2,000,000 pool alpha. 30,000 / 3,000,000 = 0.01; over 0.05 = 0.2.
        stored = row(tao_reserve_rao=30_000 * RAO,
                     alpha_out_rao=1_100_000 * RAO,
                     refund_block=REGISTERED - 1)
        ratio, reason = sc.liquidation_ratio(stored, 0.05)
        self.assertAlmostEqual(ratio, 0.2)
        self.assertIsNone(reason)

    def test_liquidation_needs_the_refund_block(self):
        self.assertEqual(sc.liquidation_ratio(row(refund_block=None), 0.05),
                         (None, sc.INPUT_MISSING))

    def test_circulating_alpha(self):
        # 3,000,000 - 500,000 - 100,000.
        self.assertEqual(sc.circulating_alpha(row()), 2_400_000)
        self.assertIsNone(sc.circulating_alpha(row(alpha_burned_rao=None)))


class FlowTest(unittest.TestCase):
    def test_only_the_chain_added_tao(self):
        # 0.05 TAO a block for 7,200 blocks is 360 TAO.
        self.assertEqual(sc.net_flow_pct(
            [(0, 10_000, 0.05), (7200, 10_360, 0.05)], 14_400), (0.0, None))

    def test_the_start_of_the_window_is_the_divisor(self):
        # The chain added 500; (9,500 - 10,000 - 500) / 10,000 = -10%.
        value, reason = sc.net_flow_pct(
            [(0, 10_000, 0.05), (10_000, 9_500, 0.05)], 14_400)
        self.assertAlmostEqual(value, -10.0)
        self.assertIsNone(reason)

    def test_a_short_gap_is_bridged_with_the_mean(self):
        # Hourly, then 20 hours (6,000 blocks) between a 0.01 and a 0.03
        # sample: 0.01 x 300 + 0.02 x 6000 + 0.03 x 300 = 132 TAO.
        value, reason = sc.net_flow_pct(
            [(0, 1000, 0.01), (300, 1003, 0.01), (6300, 1123, 0.03),
             (6600, 1132, 0.03)], 14_400)
        self.assertAlmostEqual(value, 0.0)
        self.assertIsNone(reason)

    def test_a_long_gap_gives_no_figure(self):
        # 60 hours is 18,000 blocks.
        self.assertEqual(sc.net_flow_pct(
            [(0, 1000, 0.01), (18_000, 1200, 0.01)], 14_400),
            (None, sc.HISTORY_GAP))

    def test_a_window_end_without_a_sample_uses_the_nearest(self):
        # One sample of 0.01, 300 blocks from each end: 3 + 3 TAO.
        value, _ = sc.net_flow_pct(
            [(0, 1000, None), (300, 1003, 0.01), (600, 1006, None)], 14_400)
        self.assertAlmostEqual(value, 0.0)

    def test_no_sample_and_no_pool(self):
        self.assertEqual(sc.net_flow_pct(
            [(0, 1000, None), (300, 1003, None)], 14_400),
            (None, sc.HISTORY_GAP))
        self.assertEqual(sc.net_flow_pct(
            [(0, None, 0.01), (300, 1003, 0.01)], 14_400),
            (None, sc.INPUT_MISSING))


class ReferenceTest(unittest.TestCase):
    def test_the_newest_pass_old_enough(self):
        times = [at(h) for h in (0, 23, 24, 25, 26)]
        self.assertEqual(sc.reference_time(times, at(0), 24), (at(24), None))

    def test_history_too_short(self):
        self.assertEqual(sc.reference_time([at(0), at(5)], at(0), 24),
                         (None, sc.HISTORY_SHORT))

    def test_a_pass_past_the_slack_is_a_gap(self):
        # 30 hours is inside the 6-hour slack; 40 hours is not.
        self.assertEqual(sc.reference_time([at(0), at(30)], at(0), 24),
                         (at(30), None))
        self.assertEqual(sc.reference_time([at(0), at(40)], at(0), 24),
                         (None, sc.HISTORY_GAP))


class RootMarginTest(unittest.TestCase):
    def test_sum_over_the_emit_to_set(self):
        stored = [row(1, moving_price=0.6145), row(2, moving_price=0.5)]
        value, reason = sc.root_margin(stored)
        self.assertAlmostEqual(value, 0.1145)
        self.assertIsNone(reason)

    def test_mechanism_zero_counts_as_one(self):
        stored = [row(1, moving_price=0.3), row(2, mechanism=0,
                                                moving_price=0.0)]
        self.assertAlmostEqual(sc.root_margin(stored)[0], 0.3)

    def test_a_subnet_the_chain_does_not_emit_to_is_left_out(self):
        for gate in ("first_emission_set", "subtoken_enabled",
                     "registration_allowed"):
            stored = [row(1, moving_price=1.2), row(2, **{gate: 0})]
            self.assertAlmostEqual(sc.root_margin(stored)[0], 0.2, msg=gate)

    def test_a_conflicting_row_still_counts(self):
        # Chain values only: the provider cross-check does not change them.
        stored = [row(1, moving_price=0.7), row(2, status="conflicting",
                                                moving_price=0.5)]
        self.assertAlmostEqual(sc.root_margin(stored)[0], 0.2)

    def test_an_absent_input_gives_no_margin(self):
        self.assertEqual(sc.root_margin([row(1, moving_price=None)]),
                         (None, sc.INPUT_MISSING))
        self.assertEqual(sc.root_margin([row(1, subtoken_enabled=None)]),
                         (None, sc.INPUT_MISSING))


class FlagTest(unittest.TestCase):
    def test_no_flag_on_a_default_row(self):
        self.assertEqual(set(sc.flags(row()).values()), {False})
        self.assertEqual(list(sc.flags(row())), list(sc.FLAG_KINDS))

    def test_thresholds(self):
        cases = (
            ("flag_owner_share", {"weight_owner": 0.18}, False),
            ("flag_owner_share", {"weight_owner": 0.1801}, True),
            ("flag_gamma", {"gamma_share_total": 0.01}, True),
            ("flag_miner_burn", {"miner_burned": 0.5}, False),
            ("flag_miner_burn", {"miner_burned": 0.51}, True),
            ("flag_emission_off", {"emission_enabled": 0}, True),
            ("flag_registration_off", {"registration_allowed": 0}, True),
            ("flag_transfers_off", {"transfers_enabled": 0}, True),
            ("flag_null_consensus", {"consensus": "Null"}, True),
            ("flag_new", {"registered_at_block": BLOCK - 647_999}, True),
            ("flag_new", {"registered_at_block": BLOCK - 648_000}, False),
            ("flag_contested", {"king_is_owner": 0}, True),
        )
        for flag, over, expected in cases:
            self.assertIs(sc.flags(row(**over))[flag], expected, (flag, over))

    def test_no_lock_is_not_contested(self):
        stored = row(king_is_owner=None, locked_alpha=0.0)
        self.assertIs(sc.flags(stored)["flag_contested"], False)

    def test_an_absent_input_is_absent_not_false(self):
        found = sc.flags(chain_only())
        for flag in ("flag_owner_share", "flag_gamma", "flag_contested"):
            self.assertIsNone(found[flag], flag)
        # Chain inputs are still there.
        self.assertIs(found["flag_miner_burn"], False)
        self.assertIsNone(sc.flags(row(miner_burned=None))["flag_miner_burn"])

    def test_a_conflicting_row_has_no_flag(self):
        found = sc.flags(row(status="conflicting", miner_burned=0.9))
        self.assertEqual(set(found.values()), {None})


class ChangeListTest(unittest.TestCase):
    def kinds(self, latest, older, events=()):
        return [(e["netuid"], e["kind"], e["state"])
                for e in sc.changes(latest, older, list(events))]

    def test_a_flag_is_set(self):
        self.assertEqual(
            self.kinds([row(miner_burned=0.6)], [row(hours=24,
                                                     miner_burned=0.4)]),
            [(1, "miner-burn-high", "set")])

    def test_a_flag_is_cleared(self):
        self.assertEqual(
            self.kinds([row()], [row(hours=24, transfers_enabled=0)]),
            [(1, "transfers-off", "cleared")])

    def test_a_flag_absent_in_one_pass_gives_no_entry(self):
        older = [row(hours=24, status="conflicting", miner_burned=0.4)]
        self.assertEqual(self.kinds([row(miner_burned=0.6)], older), [])
        older = [chain_only(hours=24)]
        self.assertEqual(self.kinds([row(king_is_owner=0)], older), [])

    def test_a_netuid_registered_again_gives_one_entry(self):
        latest = [row(registered_at_block=BLOCK - 100, owner="0x" + "cd" * 32,
                      miner_burned=0.9, weight_owner=0.5)]
        events = [{"netuid": 1, "direction": "rose-above",
                   "observed_at": at(3)}]
        self.assertEqual(self.kinds(latest, [row(hours=24)], events),
                         [(1, "registered", None)])

    def test_a_netuid_with_no_older_row_is_registered(self):
        self.assertEqual(self.kinds([row(1), row(2)], [row(1, hours=24)]),
                         [(2, "registered", None)])

    def test_a_small_owner_share_step_gives_no_entry(self):
        self.assertEqual(self.kinds([row(weight_owner=0.182)],
                                    [row(hours=24, weight_owner=0.18)]),
                         [(1, "owner-share-high", "set")])
        self.assertEqual(self.kinds([row(weight_owner=0.202)],
                                    [row(hours=24, weight_owner=0.2)]), [])

    def test_an_owner_share_rise(self):
        found = sc.changes([row(weight_owner=0.3)],
                           [row(hours=24, weight_owner=0.2)], [])
        self.assertEqual([(e["kind"], round(e["from_value"], 6),
                           round(e["to_value"], 6)) for e in found],
                         [("owner-share-rose", 20.0, 30.0)])

    def test_owner_changed_holds_no_address(self):
        other = "0x" + "cd" * 32
        found = sc.changes([row(owner=other)], [row(hours=24)], [])
        self.assertEqual([e["kind"] for e in found], ["owner-changed"])
        text = json.dumps(found)
        self.assertNotIn(ADDRESS, text)
        self.assertNotIn(other, text)

    def test_owner_changed_is_seen_on_a_conflicting_row(self):
        latest = [row(status="conflicting", owner="0x" + "cd" * 32)]
        self.assertEqual(self.kinds(latest, [row(hours=24)]),
                         [(1, "owner-changed", None)])

    def renamed(self, old, new, **over):
        return [(e["kind"], e["previous_name"]) for e in sc.changes(
            [row(name=new, **over)], [row(hours=24, name=old)], [])
            if e["kind"] == "renamed"]

    def test_a_subnet_is_renamed(self):
        self.assertEqual(self.renamed("Alpha AI", "Beta AI"),
                         [("renamed", "Alpha AI")])
        self.assertEqual(self.renamed("Foo Network", "Bar Network"),
                         [("renamed", "Foo Network")])

    def test_a_placeholder_swapped_for_another_gives_no_entry(self):
        for old, new in (("unknown", "for sale"), ("SN 12", "Subnet 12"),
                         ("OnSale", "TBD"), ("Subnet", "Network v2")):
            self.assertEqual(self.renamed(old, new), [], (old, new))

    def test_a_shortened_name_gives_no_entry(self):
        for old, new in (("Compute Horde", "Horde"), ("Omega", "Omega Labs"),
                         ("Chutes", "Chutes.ai"), ("Gradients", "Gradient")):
            self.assertEqual(self.renamed(old, new), [], (old, new))

    def test_a_placeholder_and_a_real_name_give_an_entry(self):
        self.assertEqual(self.renamed("Nova Compute", "for sale"),
                         [("renamed", "Nova Compute")])
        self.assertEqual(self.renamed("unknown", "Nova Compute"),
                         [("renamed", "unknown")])

    def test_spacing_case_and_spelling_give_no_entry(self):
        for old, new in (("ComputeHorde", "Compute Horde"),
                         ("404-GEN", "404 gen"), ("Templar", "Tempalr")):
            self.assertEqual(self.renamed(old, new), [], (old, new))

    def test_an_absent_name_gives_no_entry(self):
        for old, new in ((None, "Chutes"), ("Chutes", None), ("", "Chutes"),
                         ("---", "Chutes")):
            self.assertEqual(self.renamed(old, new), [], (old, new))

    def test_renamed_is_seen_on_a_conflicting_row(self):
        self.assertEqual(self.renamed("Apex", "Targon", status="conflicting"),
                         [("renamed", "Apex")])

    def test_a_renamed_netuid_registered_again_is_registered_only(self):
        latest = [row(name="Targon", registered_at_block=BLOCK - 100)]
        self.assertEqual(self.kinds(latest, [row(hours=24, name="Apex")]),
                         [(1, "registered", None)])

    def test_only_a_renamed_entry_carries_the_earlier_name(self):
        found = sc.changes([row(name="Targon", miner_burned=0.6)],
                           [row(hours=24, name="Apex")], [])
        self.assertEqual([(e["kind"], e["previous_name"]) for e in found],
                         [("miner-burn-high", None), ("renamed", "Apex")])

    def test_gate_crossings_are_listed(self):
        events = [{"netuid": 1, "direction": "fell-below",
                   "observed_at": at(2)},
                  {"netuid": 9, "direction": "rose-above",
                   "observed_at": at(1)}]
        found = sc.changes([row()], [row(hours=24)], events)
        self.assertEqual([(e["kind"], e["at"]) for e in found],
                         [("gate-fell-below", at(2))])

    def test_every_kind_is_declared(self):
        latest = [row(miner_burned=0.6, owner="0x" + "cd" * 32,
                      weight_owner=0.3, name="Targon"), row(2)]
        events = [{"netuid": 1, "direction": "rose-above",
                   "observed_at": at(2)}]
        for entry in sc.changes(latest, [row(hours=24)], events):
            self.assertIn(entry["kind"], sc.CHANGE_KINDS)

    def test_nothing_changed(self):
        built = sc.build(source([row()], [row(hours=24)],
                                older=[row(hours=24)], older_reason=None))
        self.assertEqual(built["changes"], [])
        self.assertEqual(built["network"]["changes_since"], at(24))
        self.assertIsNone(built["network"]["changes_reason"])

    def test_no_comparison_pass(self):
        built = sc.build(source([row()], older=None,
                                older_reason=sc.HISTORY_GAP))
        self.assertIsNone(built["changes"])
        self.assertIsNone(built["network"]["changes_since"])
        self.assertEqual(built["network"]["changes_reason"], sc.HISTORY_GAP)


def daily_history(days, **over):
    """One stored row a day, oldest first, back to `days` days ago."""
    return [row(hours=24 * d, **over) for d in range(days, 0, -1)]


class BoardRowTest(unittest.TestCase):
    def test_board_time_is_the_pass_time(self):
        built = sc.build(source([row(1), row(2)]))
        self.assertEqual(built["generated_at"], at(0))
        self.assertEqual(built["network"]["block_number"], BLOCK)
        self.assertEqual(built["network"]["panel_block"], BLOCK + 1)
        self.assertEqual(built["network"]["subnet_count"], 2)
        self.assertEqual(built["network"]["subnet_limit"], 160)

    def test_a_full_row(self):
        history = daily_history(7)
        out = one(row(), history, daily=[hist(r) for r in history])
        self.assertEqual(out["pool_tao"], 100_000)
        self.assertAlmostEqual(out["drawdown_pct"], 0.0)
        self.assertAlmostEqual(out["alpha_price"], 0.05)
        self.assertAlmostEqual(out["buy_1000_pct"], 1.05, 2)
        self.assertAlmostEqual(out["sell_1000_pct"], 1.04, 2)
        # Emission 1 alpha a block x 7200 x liquid share x 0.05 TAO.
        # Root is 0.41000229 x 0.1 = 0.041; liquid is 1 - 0.041 = 0.959.
        self.assertAlmostEqual(out["root_share_pct"], 4.1, 3)
        self.assertAlmostEqual(out["liquid_share_pct"], 95.9, 3)
        self.assertAlmostEqual(out["sell_supply_tao"], 345.24, 2)
        self.assertAlmostEqual(out["sell_supply_pct"], 0.34524, 4)
        # Locks over 2,400,000 circulating: 600,000 locked, 500,000
        # perpetual, 100,000 decaying x 0.2063 = 20,630 unlocking.
        self.assertAlmostEqual(out["locked_pct"], 25.0)
        self.assertAlmostEqual(out["perpetual_pct"], 500 / 24, 6)
        self.assertAlmostEqual(out["unlock_30d_pct"], 0.8596, 3)
        self.assertEqual(out["lock_block"], BLOCK - 20)
        self.assertEqual(out["prune_rank"], 50)
        self.assertIs(out["immune"], False)
        # 100,000 TAO over 2,900,000 alpha is 0.034483; over 0.05 = 0.69.
        self.assertAlmostEqual(out["liquidation_ratio"], 0.6897, 4)
        self.assertAlmostEqual(out["owner_share_pct"], 18.0)
        for field in sc.REASON_FIELDS:
            if field not in ("change_30d_reason", "flow_30d_reason",
                             "gate_reason"):
                self.assertIsNone(out.get(field), field)

    def test_price_change_from_the_stored_passes(self):
        # 0.04 seven days ago, 0.05 now: +25%.
        history = daily_history(7, alpha_reserve_rao=2_500_000 * RAO)
        out = one(row(), history)
        self.assertAlmostEqual(out["change_7d_pct"], 25.0)
        self.assertEqual(out["change_7d_source"], "chain")
        self.assertIsNone(out["change_7d_reason"])

    def test_price_change_from_the_panel_history(self):
        refs = {"7": {"observed_at": at(169), "reason": None,
                      "rows": [[1, block(169), 0.04]]}}
        out = one(row(), panel_refs=refs)
        self.assertAlmostEqual(out["change_7d_pct"], 25.0)
        self.assertEqual(out["change_7d_source"], "provider")

    def test_the_panel_is_not_used_when_a_screener_pass_is_old_enough(self):
        refs = {"7": {"observed_at": at(169), "reason": None,
                      "rows": [[1, block(169), 0.01]]}}
        history = daily_history(7, alpha_reserve_rao=2_500_000 * RAO)
        out = one(row(), history, panel_refs=refs)
        self.assertEqual(out["change_7d_source"], "chain")

    def test_against_the_median(self):
        # Three subnets at -5%, -2% and +10% over 7 days: the median is -2.
        latest, history = [], []
        for netuid, then in ((1, 0.05 / 0.95), (2, 0.05 / 0.98),
                             (3, 0.05 / 1.10)):
            latest.append(row(netuid))
            history += daily_history(
                7, netuid=netuid,
                alpha_reserve_rao=int(100_000 * RAO / then))
        built = sc.build(source(latest, history))
        self.assertAlmostEqual(built["network"]["median_7d_pct"], -2.0, 6)
        self.assertAlmostEqual(built["rows"][0]["vs_median_7d_pct"], -3.0, 6)

    def test_drawdown_from_the_highest_daily_price(self):
        # Daily prices 0.08 (chain) and 0.1 (panel, a day with no screener
        # pass); 0.05 now is 50% under the high.
        high = row(hours=48, alpha_reserve_rao=1_250_000 * RAO)
        out = one(row(), daily=[hist(high)],
                  panel_daily=[[at(72), block(72), 1, 0.1]])
        self.assertAlmostEqual(out["drawdown_pct"], -50.0)
        out = one(row(), daily=[hist(high)])
        self.assertAlmostEqual(out["drawdown_pct"], -37.5)

    def test_drawdown_skips_an_earlier_subnet_on_the_netuid(self):
        earlier = row(hours=48, alpha_reserve_rao=1_250_000 * RAO,
                      registered_at_block=REGISTERED - 5)
        out = one(row(), daily=[hist(earlier)],
                  panel_daily=[[at(72), REGISTERED - 9, 1, 0.1]])
        self.assertEqual(out["drawdown_reason"], sc.HISTORY_SHORT)
        self.assertNotIn("drawdown_pct", out)

    def test_flow_over_the_stored_passes(self):
        # Seven days of daily passes at 0.03 TAO a block: the chain added
        # 0.03 x 50,400 = 1,512 TAO and the pool did not move: -1.512%.
        out = one(row(), daily_history(7))
        self.assertAlmostEqual(out["flow_7d_pct"], -1.512)
        self.assertIsNone(out["flow_7d_reason"])

    def test_chain_buys_are_averaged(self):
        # Samples of the last 24 hours average 0.02821 TAO a block:
        # x 7200 = 203 TAO a day, 0.203% of the pool. The pass 24 hours
        # ago is outside the window.
        history = [row(hours=24, excess_tao_emission=0.5),
                   row(hours=12, excess_tao_emission=0.03821)]
        out = one(row(excess_tao_emission=0.01821), history)
        self.assertAlmostEqual(out["chain_buys_tao"], 203, 0)
        self.assertAlmostEqual(out["chain_buys_pct"], 0.2031, 4)

    def test_gate_ratio(self):
        gate = {"gate_active": 1, "theta": 0.010, "bar_mode": "rank",
                "block_number": BLOCK - 40, "observed_at": at(0.1)}
        built = sc.build(source([row()], gate=gate, shares=[[1, 0.012]]))
        self.assertAlmostEqual(built["rows"][0]["gate_ratio"], 1.2)
        self.assertEqual(built["network"]["bar"], 0.010)
        self.assertEqual(built["network"]["bar_mode"], "rank")
        self.assertEqual(built["network"]["bar_block"], BLOCK - 40)

    def test_breadth(self):
        # Of three subnets with a 30-day price, two are above it.
        latest, history = [], []
        for netuid, then in ((1, 0.04), (2, 0.045), (3, 0.06)):
            latest.append(row(netuid))
            history += daily_history(
                30, netuid=netuid,
                alpha_reserve_rao=int(100_000 * RAO / then))
        latest.append(row(4, registered_at_block=BLOCK - 1000))
        built = sc.build(source(latest, history))
        self.assertAlmostEqual(built["network"]["breadth_pct"], 200 / 3)

    def test_tao_price_and_date(self):
        network = sc.build(source([row()]))["network"]
        self.assertEqual((network["tao_usd"], network["tao_usd_date"]),
                         (153.07, "2026-12-07"))


class AbsentTest(unittest.TestCase):
    def test_the_reasons_are_a_closed_set(self):
        self.assertEqual(sc.REASONS, (
            "conflicting", "input-missing", "history-short", "history-gap",
            "subnet-new", "gate-inactive", "pool-too-small"))

    def test_conflicting_row(self):
        out = one(row(status="conflicting", conflict="pool_tao: 1 vs 2",
                      miner_burned=0.9))
        self.assertEqual({k: v for k, v in out.items()
                          if v is not None and k not in sc.REASON_FIELDS},
                         {"netuid": 1, "name": "Alpha",
                          "status": "conflicting"})
        for field in sc.REASON_FIELDS:
            self.assertEqual(out[field], sc.CONFLICTING, field)

    def test_chain_only_row(self):
        out = one(chain_only(), daily_history(7))
        self.assertAlmostEqual(out["alpha_price"], 0.05)
        self.assertAlmostEqual(out["buy_100_pct"], 0.15, 2)
        self.assertAlmostEqual(out["change_7d_pct"], 0.0)
        self.assertAlmostEqual(out["liquidation_ratio"], 0.6897, 4)
        for field in ("lock_reason", "sell_supply_reason", "dereg_reason"):
            self.assertEqual(out[field], sc.INPUT_MISSING, field)
        for field in ("locked_pct", "sell_supply_tao", "immune"):
            self.assertIsNone(out.get(field), field)
        # The flow uses the samples of the stored passes beside it.
        self.assertAlmostEqual(out["flow_7d_pct"], -1.512)

    def test_history_too_short(self):
        out = one(row(), daily_history(7))
        self.assertEqual(out["change_30d_reason"], sc.HISTORY_SHORT)
        self.assertEqual(out["flow_30d_reason"], sc.HISTORY_SHORT)
        self.assertNotIn("change_30d_pct", out)
        network = sc.build(source([row()]))["network"]
        self.assertIsNone(network["breadth_pct"])
        self.assertEqual(network["breadth_reason"], sc.HISTORY_SHORT)

    def test_history_gap(self):
        # The newest pass old enough is 10 hours past the 7 days.
        out = one(row(), [row(hours=178)])
        self.assertEqual(out["change_7d_reason"], sc.HISTORY_GAP)
        self.assertEqual(out["flow_7d_reason"], sc.HISTORY_GAP)

    def test_a_sixty_hour_gap_in_the_window(self):
        history = [row(hours=h) for h in (168, 144, 120, 60, 36, 12)]
        out = one(row(), history)
        self.assertEqual(out["flow_7d_reason"], sc.HISTORY_GAP)
        self.assertIsNone(out["change_7d_reason"])

    def test_a_twenty_hour_gap_is_bridged(self):
        history = [row(hours=h) for h in (168, 148, 124, 100, 76, 52, 28, 8)]
        out = one(row(), history)
        self.assertAlmostEqual(out["flow_7d_pct"], -1.512)

    def test_netuid_registered_again(self):
        # Registered 3 days ago: the passes before belong to another subnet.
        latest = row(registered_at_block=block(72))
        history = [row(hours=24 * d, registered_at_block=(
            block(72) if d <= 3 else REGISTERED)) for d in range(30, 0, -1)]
        out = one(latest, history)
        for field in ("change_7d_reason", "change_30d_reason",
                      "flow_7d_reason", "flow_30d_reason"):
            self.assertEqual(out[field], sc.SUBNET_NEW, field)

    def test_a_reference_row_of_an_earlier_subnet_is_not_used(self):
        # Registered 7 days and 2 hours ago; the reference pass is 7 days
        # and 3 hours old.
        latest = row(registered_at_block=block(170))
        out = one(latest, [row(hours=171)])
        self.assertEqual(out["change_7d_reason"], sc.SUBNET_NEW)
        self.assertEqual(out["flow_7d_reason"], sc.SUBNET_NEW)

    def test_gate_inactive(self):
        gate = {"gate_active": 0, "theta": None, "bar_mode": None,
                "block_number": BLOCK - 40, "observed_at": at(0.1)}
        out = one(row(), gate=gate, shares=[[1, 0.012]])
        self.assertEqual(out["gate_reason"], sc.GATE_INACTIVE)
        self.assertNotIn("gate_ratio", out)
        self.assertEqual(one(row())["gate_reason"], sc.INPUT_MISSING)

    def test_pool_too_small(self):
        out = one(row(tao_reserve_rao=1500 * RAO))
        self.assertEqual(out["slip_1000_reason"], sc.POOL_TOO_SMALL)
        self.assertNotIn("buy_1000_pct", out)
        for size in (10, 100):
            self.assertIsNone(out.get("slip_%d_reason" % size))
            self.assertIsNotNone(out["buy_%d_pct" % size])
            self.assertIsNotNone(out["sell_%d_pct" % size])

    def test_an_absent_pool_value(self):
        out = one(row(tao_reserve_rao=None))
        for field in ("alpha_price_reason", "change_7d_reason",
                      "drawdown_reason", "slip_10_reason",
                      "sell_supply_reason", "liquidation_reason"):
            self.assertEqual(out[field], sc.INPUT_MISSING, field)

    def test_every_reason_is_in_the_closed_set(self):
        latest = [row(1), row(2, status="conflicting"), chain_only(3),
                  row(4, tao_reserve_rao=1500 * RAO),
                  row(5, registered_at_block=BLOCK - 10)]
        built = sc.build(source(latest, [row(1, hours=178)]))
        for out in built["rows"]:
            for field in sc.REASON_FIELDS:
                self.assertIn(out.get(field), sc.REASONS + (None,), field)


class BoardTest(unittest.TestCase):
    """The published board, through the allowlist."""

    def board(self, src):
        raw = {"mining_at": at(1), "fleet_at": at(1), "network_at": at(1),
               "now": at(0), "mining": [], "fleet": [], "counts": {},
               "activity": [], "signals": [], "vitals": [], "gate": None,
               "crossings": [], "emission": [], "emission_since": None,
               "params": [], "upgrades": [], "releases": [], "job": {},
               "screener": src}
        return site.boards(raw)

    def test_the_owner_never_reaches_the_board(self):
        other = "0x" + "cd" * 32
        built = self.board(source(
            [row(owner=other)], older=[row(hours=24)], older_reason=None))
        text = json.dumps(built["screener"])
        self.assertIn("owner-changed", text)
        self.assertNotIn(ADDRESS, text)
        self.assertNotIn(other, text)
        self.assertNotIn('"owner"', text)
        self.assertEqual(site.scrub(built), {})

    def test_a_planted_address_fails_the_scrub(self):
        for planted in (ADDRESS,
                        "5CS3g6nVJM6ouns8n9buN9CzFf2C1YDHVcVGRcxoirKs2xbV"):
            built = self.board(source([row(name=planted)]))
            self.assertEqual(list(site.scrub(built)), ["screener"], planted)

    def test_the_board_holds_no_score(self):
        fields = set(site.ALLOWLIST["screenerRow"])
        self.assertEqual([f for f in fields
                          if "score" in f.lower() or "rank" in f.lower()],
                         ["pruneRank"])

    def test_every_built_field_is_published_or_dropped_on_purpose(self):
        built = sc.build(source(
            [row(), row(2, status="conflicting")], daily_history(30),
            older=[row(hours=24, miner_burned=0.9)], older_reason=None))
        listed = {"network": "screenerNetwork", "rows": "screenerRow",
                  "changes": "screenerChange"}
        for part, kind in listed.items():
            sources = set(site.ALLOWLIST[kind].values())
            records = built[part] if part != "network" else [built[part]]
            for record in records:
                self.assertEqual(set(record) - sources, set(), kind)

    def test_changes_are_absent_not_empty_without_a_comparison_pass(self):
        data = self.board(source([row()]))["screener"]["data"]
        self.assertIsNone(data["changes"])
        self.assertEqual(data["network"]["changesReason"], "history-short")

    def test_no_board_without_a_pass(self):
        self.assertEqual(sorted(self.board(None)),
                         ["fleet", "mining", "network", "upgrades"])


class StoreReadTest(unittest.TestCase):
    """compose.screener_raw against the livedata store's own schema."""

    def store(self):
        import atlas_live as live
        conn = live.open_store(":memory:")
        conn.row_factory = __import__("sqlite3").Row
        return live, conn

    def write(self, live, conn, hours, **over):
        stored = [row(netuid, hours, **over) for netuid in (1, 2)]
        live.record_screener_rows(conn, at(hours), block(hours),
                                  block(hours) + 1, stored)

    def test_no_table_and_no_pass(self):
        live, conn = self.store()
        self.assertIsNone(compose.screener_raw(conn))
        live.ensure_screener_schema(conn)
        self.assertIsNone(compose.screener_raw(conn))

    def test_rows_reach_the_board(self):
        live, conn = self.store()
        live.ensure_screener_schema(conn)
        for hours in (192, 168, 144, 120, 96, 72, 48, 24):
            self.write(live, conn, hours, alpha_reserve_rao=2_500_000 * RAO)
        self.write(live, conn, 0)
        conn.execute(
            "INSERT INTO gate_state (observed_at, block_number, gate_active,"
            " theta, q, q_provenance, h, h_provenance, endpoint, bar_mode) "
            "VALUES (?, ?, 1, 0.01, 1, 'chain', 1, 'chain', 'e', 'rank')",
            (at(0.2), BLOCK - 60))
        conn.execute("INSERT INTO panel_snapshot (observed_at, block_number,"
                     " netuid, share, alpha_price_tao) VALUES (?, ?, 1, "
                     "0.012, 0.05)", (at(0.2), BLOCK - 60))
        conn.execute("INSERT INTO gate_events (observed_at, netuid, "
                     "direction, share, theta, prev_side) VALUES "
                     "(?, 2, 'fell-below', 0.009, 0.01, 'above')", (at(5),))
        conn.execute("INSERT INTO gate_events (observed_at, netuid, "
                     "direction, share, theta, prev_side) VALUES "
                     "(?, 2, 'rose-above', 0.011, 0.01, 'below')", (at(30),))
        for item, value in (("UnlockRate", "934866"), ("SubnetLimit", "160")):
            conn.execute("INSERT INTO chain_params (item, value, provenance,"
                         " observed_at, block_number) VALUES (?, ?, 'chain',"
                         " ?, ?)", (item, value, at(1), BLOCK - 300))
        conn.execute("INSERT INTO network_vitals (date, observed_at, tao_usd,"
                     " tao_usd_close_date) VALUES ('2026-12-08', ?, 153.07, "
                     "'2026-12-07')", (at(2),))

        src = compose.screener_raw(conn)
        self.assertEqual(json.loads(json.dumps(src)), src)
        self.assertEqual([r["netuid"] for r in src["latest"]], [1, 2])
        self.assertEqual(src["older"][0]["observed_at"], at(24))
        self.assertEqual(src["max_gap_blocks"], 14_400)
        self.assertEqual(len(src["daily"]), 18)
        built = sc.build(src)
        first, second = built["rows"]
        self.assertAlmostEqual(first["change_7d_pct"], 25.0)
        self.assertEqual(first["change_7d_source"], "chain")
        self.assertAlmostEqual(first["flow_7d_pct"], -1.512)
        self.assertAlmostEqual(first["gate_ratio"], 1.2)
        self.assertEqual(second["gate_reason"], sc.INPUT_MISSING)
        self.assertAlmostEqual(first["unlock_30d_pct"], 0.8596, 3)
        self.assertAlmostEqual(first["drawdown_pct"], 0.0)
        self.assertEqual(built["network"]["subnet_limit"], 160)
        self.assertEqual(built["network"]["subnet_limit_block"], BLOCK - 300)
        self.assertEqual(built["network"]["tao_usd_date"], "2026-12-07")
        self.assertEqual(built["network"]["changes_since"], at(24))
        # The crossing 30 hours ago is before the comparison pass.
        self.assertEqual([(e["netuid"], e["kind"], e["at"])
                          for e in built["changes"]],
                         [(2, "gate-fell-below", at(5))])

    def test_the_panel_history_fills_a_short_screener_history(self):
        live, conn = self.store()
        live.ensure_screener_schema(conn)
        self.write(live, conn, 0)
        for netuid in (1, 2):
            conn.execute("INSERT INTO panel_snapshot (observed_at, "
                         "block_number, netuid, alpha_price_tao) VALUES "
                         "(?, ?, ?, 0.04)", (at(169), block(169), netuid))
        src = compose.screener_raw(conn)
        self.assertEqual(src["panel_refs"]["7"]["observed_at"], at(169))
        self.assertIsNone(src["panel_refs"]["30"]["observed_at"])
        self.assertIsNone(src["older"])
        out = sc.build(src)["rows"][0]
        self.assertAlmostEqual(out["change_7d_pct"], 25.0)
        self.assertEqual(out["change_7d_source"], "provider")
        self.assertEqual(out["change_30d_reason"], sc.HISTORY_SHORT)
        self.assertAlmostEqual(out["drawdown_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
