"""The screener snapshot pass (change: subnet-screener): one row per
registered non-root subnet from one chain read and one provider panel, the
cross-check, chain-only rows when the panel is unusable, absent inputs, and
the retention rule. The chain is a stub that serves derived keys, so every
value goes through the real key derivation and the real decoders."""

import datetime
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
sys.path.insert(0, os.path.dirname(_HERE))

import atlas_live as al  # noqa: E402
from test_subnet_maps import (PINNED, FakeChain, bool_hex,  # noqa: E402
                              identity_hex, u16_hex, u64_hex, u96f32_hex)

BLOCK = 9_672_765
RAO = 10 ** 9
OWNER = "0x" + "11" * 32
REFUND_KEY = al.storage_key(al.SUBTENSOR_PALLET, "TaoInRefundDeploymentBlock")
TOLERANCES = {"pool_tao": 0.05, "pool_alpha": 0.05, "moving_price": 0.01,
              "protocol_alpha": 0.01, "alpha_emission": 0.001}


def i96f32_hex(value):
    return "0x" + int(round(value * 2 ** 32)).to_bytes(
        16, "little", signed=True).hex()


def perquintill_hex(value):
    return "0x" + int(round(value * 10 ** 18)).to_bytes(8, "little").hex()


def make_config(**screener):
    block = {"enabled": True, "panel_max_lag_blocks": 30,
             "tolerances": dict(TOLERANCES), "max_gap_blocks": 14400,
             "retention_days": 90}
    block.update(screener)
    return {"gate_signal": {"storage_keys": PINNED}, "screener": block}


def chain_tables(netuids=(1, 2), unset=(), **over):
    """Chain storage for the screener items. Every subnet holds the same
    values: 1,000 TAO and 20,000 alpha in the pool, price 0.05. `unset`
    names (item, netuid) pairs to leave out; `over` replaces whole items
    or adds netuid payloads with {item: {netuid: payload}}."""
    per_subnet = {
        "SubnetworkN": u16_hex(256),
        "SubnetTAO": u64_hex(1_000 * RAO),
        "SubnetAlphaIn": u64_hex(20_000 * RAO),
        "SubnetAlphaOut": u64_hex(50_000 * RAO),
        "SubnetProtocolAlpha": u64_hex(5 * RAO),
        "AlphaBurned": u64_hex(7 * RAO),
        "SubnetMovingPrice": i96f32_hex(0.05),
        "SwapBalancer": perquintill_hex(0.5),
        "SubnetAlphaOutEmission": u64_hex(RAO),
        "MinerBurned": u96f32_hex(0.25),
        "SubnetEmissionEnabled": bool_hex(True),
        "NetworkRegistrationAllowed": bool_hex(True),
        "SubtokenEnabled": bool_hex(True),
        "FirstEmissionBlockNumber": u64_hex(5_000_000),
        "SubnetMechanism": u16_hex(1),
        "TransferToggle": bool_hex(False),
        "SubnetEpochConsensus": "0x01",
        "NetworkRegisteredAt": u64_hex(4_500_000),
        "SubnetOwner": OWNER,
        "SubnetIdentitiesV3": identity_hex("Subnet"),
    }
    out = {item: {n: payload for n in netuids if (item, n) not in unset}
           for item, payload in per_subnet.items()}
    # The root network holds a key in the maps that cover every subnet.
    for item in ("SubnetworkN", "SubnetTAO", "SubnetAlphaIn",
                 "SubnetAlphaOut", "NetworkRegistrationAllowed",
                 "SubnetMechanism"):
        out[item][0] = per_subnet[item]
    for item, rows in over.items():
        out[item].update(rows)
    return out


def panel_row(netuid, **over):
    """One validated panel row that agrees with `chain_tables`."""
    row = {
        "netuid": netuid, "name": "Panel name",
        "root_in_pool": 1_000.0, "alpha_in_pool": 20_000.0,
        "moving_price_tao": 0.05, "alpha_chain_owned": 5 * RAO,
        "alpha_out_emission": 1.0,
        "tao_in_emission": 0.01, "excess_tao_emission": 0.002,
        "emission_weights": {"owner": 0.18, "validator": 0.41,
                             "miner": 0.41},
        "gamma_emission_shares": [{"netuid": 51, "share": 0.05},
                                  {"netuid": 53, "share": 0.03}],
        "root_proportion": 0.12,
        "conviction": {"total_locked": 900.0,
                       "total_locked_perpetual": 600.0,
                       "as_of_block": BLOCK - 20, "king_is_owner": True},
        "dereg": {"prune_rank": 12, "is_immune": False},
    }
    row.update(over)
    return row


class ScreenerPassTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.conn.row_factory = None
        self.config = make_config()
        self.panel_calls = 0

    def run_pass(self, tables=None, rows=None, panel_block=BLOCK - 7,
                 panel_status="ok", chain=None, points=None):
        if rows is None:
            rows = [panel_row(1), panel_row(2)]

        def run_op(_conn, _config, _ledger, op_name, **_kw):
            self.assertEqual(op_name, "subnets_taoswap")
            self.panel_calls += 1
            if panel_status != "ok":
                return {"status": panel_status,
                        "error": {"category": "provider-failure",
                                  "message": "HTTP 503"}}
            return {"status": "ok", "block_reference": panel_block,
                    "values": {"subnets": [{"netuid": 0, "name": "root"}]
                               + rows}}
        chain = chain or FakeChain(
            tables or chain_tables(), number=BLOCK,
            points={REFUND_KEY: u64_hex(6_000_000)}
            if points is None else points)
        return al.run_screener_pass(self.conn, self.config, ledger=None,
                                    rpc=chain, run_op=run_op)

    def stored(self, columns="*", where="1 = 1"):
        cursor = self.conn.execute(
            "SELECT %s FROM screener_snapshot WHERE %s ORDER BY id"
            % (columns, where))
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def health(self):
        return self.conn.execute(
            "SELECT provider, operation, category, detail "
            "FROM integration_health").fetchall()

    # -- An hourly pass stores one row per subnet ------------------------

    def test_normal_pass_stores_one_row_per_non_root_subnet(self):
        summary = self.run_pass()
        self.assertEqual(summary["status"], "ok")
        self.assertEqual((summary["rows"], summary["conflicting"],
                          summary["chain_only"]), (2, 0, 0))
        rows = self.stored()
        self.assertEqual([row["netuid"] for row in rows], [1, 2])
        self.assertEqual(len({row["observed_at"] for row in rows}), 1)
        self.assertEqual({row["block_number"] for row in rows}, {BLOCK})
        self.assertEqual({row["panel_block"] for row in rows}, {BLOCK - 7})
        self.assertEqual({row["status"] for row in rows}, {"ok"})
        self.assertEqual(self.health(), [])

    def test_chain_and_provider_columns_of_a_full_row(self):
        self.run_pass()
        row = self.stored(where="netuid = 1")[0]
        self.assertEqual(row["tao_reserve_rao"], 1_000 * RAO)
        self.assertEqual(row["alpha_reserve_rao"], 20_000 * RAO)
        self.assertEqual(row["alpha_out_rao"], 50_000 * RAO)
        self.assertEqual(row["protocol_alpha_rao"], 5 * RAO)
        self.assertEqual(row["alpha_burned_rao"], 7 * RAO)
        self.assertAlmostEqual(row["moving_price"], 0.05, places=8)
        self.assertAlmostEqual(row["quote_weight"], 0.5)
        self.assertEqual(row["alpha_out_emission_rao"], RAO)
        self.assertAlmostEqual(row["miner_burned"], 0.25, places=8)
        self.assertEqual((row["emission_enabled"],
                          row["registration_allowed"],
                          row["subtoken_enabled"], row["first_emission_set"],
                          row["transfers_enabled"]), (1, 1, 1, 1, 0))
        self.assertEqual(row["mechanism"], 1)
        self.assertEqual(row["consensus"], "Null")
        self.assertEqual(row["registered_at_block"], 4_500_000)
        self.assertEqual(row["owner"], OWNER)
        self.assertEqual(row["refund_block"], 6_000_000)
        self.assertEqual(row["name"], "Subnet")
        self.assertEqual((row["tao_in_emission"], row["excess_tao_emission"]),
                         (0.01, 0.002))
        self.assertEqual((row["weight_owner"], row["weight_validator"],
                          row["weight_miner"]), (0.18, 0.41, 0.41))
        self.assertAlmostEqual(row["gamma_share_total"], 0.08)
        self.assertEqual(row["root_proportion"], 0.12)
        self.assertEqual((row["locked_alpha"], row["locked_perpetual_alpha"],
                          row["lock_block"]), (900.0, 600.0, BLOCK - 20))
        self.assertEqual((row["king_is_owner"], row["prune_rank"],
                          row["is_immune"]), (1, 12, 0))

    def test_switch_off_reads_nothing_and_stores_nothing(self):
        self.config["screener"]["enabled"] = False

        def no_call(*_args, **_kw):
            raise AssertionError("no read while the screener is off")
        summary = al.run_screener_pass(self.conn, self.config, ledger=None,
                                       rpc=no_call, run_op=no_call)
        self.assertEqual(summary, {"status": "disabled"})
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name = "
            "'screener_snapshot'").fetchone()[0], 0)

    # -- A pass without the chain stores nothing -------------------------

    def test_failed_chain_read_stores_nothing(self):
        self.run_pass()
        before = self.stored()
        summary = self.run_pass(chain=FakeChain(
            chain_tables(), number=BLOCK + 300,
            fail_method="state_queryStorageAt"))
        self.assertEqual(summary["status"], "live-unavailable")
        self.assertEqual(self.stored(), before)
        self.assertEqual(self.panel_calls, 1)  # no panel call after a fault
        provider, operation, category, detail = self.health()[-1]
        self.assertEqual((provider, operation, category),
                         ("finney-rpc", "poll_screener", "chain-read-failed"))
        self.assertIn("state_queryStorageAt", detail)

    def test_lost_universe_stores_nothing(self):
        summary = self.run_pass(chain=FakeChain(
            chain_tables(), number=BLOCK, drop_query_item="SubnetworkN"))
        self.assertEqual(summary["status"], "live-unavailable")
        self.assertIn("SubnetworkN", summary["error"])
        self.assertEqual(self.stored(), [])

    # -- An unusable panel gives chain-only rows -------------------------

    def assert_all_chain_only(self):
        rows = self.stored()
        self.assertEqual([row["netuid"] for row in rows], [1, 2])
        for row in rows:
            self.assertEqual(row["status"], "chain-only")
            self.assertIsNone(row["panel_block"])
            self.assertIsNone(row["conflict"])
            self.assertEqual(row["tao_reserve_rao"], 1_000 * RAO)
            for column, _, _ in al._PROVIDER_COLUMNS:
                self.assertIsNone(row[column], column)

    def test_failed_panel_call_gives_chain_only_rows(self):
        summary = self.run_pass(panel_status="live-unavailable")
        self.assertEqual((summary["status"], summary["panel"],
                          summary["chain_only"]),
                         ("ok", "live-unavailable", 2))
        self.assert_all_chain_only()
        self.assertEqual(
            self.health(),
            [("taoswap", "poll_screener", "live-unavailable",
              "panel call failed: HTTP 503")])

    def test_panel_behind_the_chain_gives_chain_only_rows(self):
        summary = self.run_pass(panel_block=BLOCK - 31)
        self.assertEqual((summary["panel"], summary["panel_lag_blocks"]),
                         ("panel-lagging", 31))
        self.assert_all_chain_only()
        category, detail = self.health()[0][2:]
        self.assertEqual(category, "panel-lagging")
        self.assertIn("limit 30", detail)

    def test_panel_at_the_lag_limit_is_used(self):
        summary = self.run_pass(panel_block=BLOCK - 30)
        self.assertEqual((summary["panel"], summary["chain_only"]),
                         ("ok", 0))

    def test_panel_with_no_block_is_not_used(self):
        self.run_pass(panel_block=None)
        self.assert_all_chain_only()

    def test_a_subnet_the_panel_does_not_list_is_chain_only(self):
        summary = self.run_pass(tables=chain_tables(netuids=(1, 2, 3)))
        self.assertEqual((summary["rows"], summary["chain_only"],
                          summary["panel"]), (3, 1, "panel-short"))
        status = {row["netuid"]: (row["status"], row["panel_block"])
                  for row in self.stored()}
        self.assertEqual(status, {1: ("ok", BLOCK - 7), 2: ("ok", BLOCK - 7),
                                  3: ("chain-only", None)})
        self.assertEqual(self.health(), [
            ("taoswap", "poll_screener", "panel-short",
             "panel does not list netuid(s) 3")])

    def test_chain_only_row_is_not_cross_checked(self):
        # A panel that is too old disagrees with the chain everywhere.
        summary = self.run_pass(
            panel_block=BLOCK - 500,
            rows=[panel_row(1, root_in_pool=1.0), panel_row(2)])
        self.assertEqual(summary["conflicting"], 0)
        self.assertEqual(set(summary["max_deviation"].values()), {None})

    # -- Chain and provider values are cross-checked ---------------------

    def test_values_inside_the_tolerance_are_ok_and_chain_is_stored(self):
        summary = self.run_pass(rows=[panel_row(1, root_in_pool=1_040.0),
                                      panel_row(2)])
        self.assertEqual(summary["conflicting"], 0)
        row = self.stored(where="netuid = 1")[0]
        self.assertEqual((row["status"], row["tao_reserve_rao"]),
                         ("ok", 1_000 * RAO))
        self.assertAlmostEqual(summary["max_deviation"]["pool_tao"],
                               40 / 1040)
        self.assertEqual(summary["max_deviation"]["alpha_emission"], 0.0)

    def test_each_cross_checked_item_can_conflict(self):
        cases = {
            "pool_tao": ("root_in_pool", 1_100.0, "tao_reserve_rao",
                         1_000 * RAO),
            "pool_alpha": ("alpha_in_pool", 18_000.0, "alpha_reserve_rao",
                           20_000 * RAO),
            "moving_price": ("moving_price_tao", 0.051, "moving_price",
                             None),
            "protocol_alpha": ("alpha_chain_owned", 5.2 * RAO,
                               "protocol_alpha_rao", 5 * RAO),
            "alpha_emission": ("alpha_out_emission", 0.99,
                               "alpha_out_emission_rao", RAO),
        }
        self.assertEqual(sorted(cases),
                         sorted(name for name, _, _, _
                                in al.SCREENER_CROSS_CHECK))
        for name, (field, provider, column, chain) in cases.items():
            with self.subTest(item=name):
                self.conn.execute("DROP TABLE IF EXISTS screener_snapshot")
                summary = self.run_pass(rows=[panel_row(1, **{field: provider}),
                                              panel_row(2)])
                self.assertEqual(summary["conflicting"], 1)
                row = self.stored(where="netuid = 1")[0]
                self.assertEqual(row["status"], "conflicting")
                self.assertTrue(row["conflict"].startswith(name + ": chain "))
                self.assertIn("provider %r" % float(provider),
                              row["conflict"])
                if chain is not None:
                    self.assertEqual(row[column], chain)  # the chain value
                self.assertEqual(summary["conflicts"], {1: row["conflict"]})
                self.assertEqual(self.stored(where="netuid = 2")[0]["status"],
                                 "ok")

    def test_units_rao_against_whole_units(self):
        # The pool is whole units at the provider and rao on the chain;
        # protocol alpha is rao at both. Equal amounts must not conflict,
        # and a provider value in the wrong unit must.
        deviation = self.run_pass()["max_deviation"]
        for name in ("pool_tao", "pool_alpha", "protocol_alpha",
                     "alpha_emission"):
            self.assertEqual(deviation[name], 0.0, name)
        self.assertLess(deviation["moving_price"], 1e-8)
        summary = self.run_pass(rows=[
            panel_row(1, root_in_pool=float(1_000 * RAO)),
            panel_row(2, alpha_chain_owned=5.0)])
        self.assertEqual(sorted(summary["conflicts"]), [1, 2])
        self.assertIn("pool_tao", summary["conflicts"][1])
        self.assertIn("protocol_alpha", summary["conflicts"][2])

    # -- A failed or absent input is stored as absent --------------------

    def test_decode_failure_is_stored_as_absent(self):
        summary = self.run_pass(tables=chain_tables(
            SubnetTAO={2: "0x01"}))
        self.assertEqual(summary["conflicting"], 0)
        by_netuid = {row["netuid"]: row for row in self.stored()}
        self.assertIsNone(by_netuid[2]["tao_reserve_rao"])
        self.assertEqual(by_netuid[2]["status"], "ok")
        self.assertEqual(by_netuid[2]["alpha_reserve_rao"], 20_000 * RAO)
        self.assertEqual(by_netuid[1]["tao_reserve_rao"], 1_000 * RAO)

    def test_missing_dense_key_is_absent_not_the_default(self):
        # SubnetOwner has a declared default (the zero account), but the
        # map holds a key for every subnet: a missing key is a failed read.
        self.run_pass(tables=chain_tables(unset={("SubnetOwner", 2),
                                                 ("SubnetMechanism", 2)}))
        row = self.stored(where="netuid = 2")[0]
        self.assertIsNone(row["owner"])
        self.assertIsNone(row["mechanism"])

    def test_unset_sparse_item_is_its_declared_default(self):
        sparse = ("SubnetProtocolAlpha", "AlphaBurned", "SubnetMovingPrice",
                  "SubnetAlphaOutEmission", "SubnetEmissionEnabled",
                  "SubtokenEnabled", "TransferToggle",
                  "SubnetEpochConsensus", "NetworkRegisteredAt",
                  "FirstEmissionBlockNumber", "SubnetIdentitiesV3")
        self.run_pass(
            tables=chain_tables(unset={(item, 2) for item in sparse}),
            rows=[panel_row(1), panel_row(
                2, moving_price_tao=0.0, alpha_chain_owned=0,
                alpha_out_emission=0.0, name=None)])
        row = self.stored(where="netuid = 2")[0]
        self.assertEqual(row["status"], "ok")
        self.assertEqual((row["protocol_alpha_rao"], row["alpha_burned_rao"],
                          row["moving_price"], row["alpha_out_emission_rao"]),
                         (0, 0, 0.0, 0))
        self.assertEqual((row["emission_enabled"], row["subtoken_enabled"],
                          row["transfers_enabled"], row["consensus"],
                          row["registered_at_block"],
                          row["first_emission_set"]),
                         (1, 0, 1, "Yuma", 0, 0))
        self.assertIsNone(row["name"])
        for item in sparse:
            if item not in ("FirstEmissionBlockNumber", "SubnetIdentitiesV3"):
                self.assertIn((al._ITEM_PALLET[item], item),
                              al.EXPECTED_DEFAULTS, item)

    def test_name_falls_back_to_the_panel(self):
        self.run_pass(tables=chain_tables(
            unset={("SubnetIdentitiesV3", 2)}))
        self.assertEqual([row["name"] for row in self.stored()],
                         ["Subnet", "Panel name"])

    def test_provider_field_absent_from_one_row_is_absent(self):
        self.run_pass(rows=[panel_row(1, emission_weights=None,
                                      conviction=None, dereg=None,
                                      gamma_emission_shares=None,
                                      tao_in_emission="0.01"),
                            panel_row(2, gamma_emission_shares=[])])
        one, two = self.stored()
        for column in ("weight_owner", "weight_validator", "weight_miner",
                       "gamma_share_total", "locked_alpha",
                       "locked_perpetual_alpha", "lock_block",
                       "king_is_owner", "prune_rank", "is_immune",
                       "tao_in_emission"):
            self.assertIsNone(one[column], column)
        self.assertEqual(two["gamma_share_total"], 0.0)
        self.assertEqual(self.health(), [])

    def test_a_field_of_the_wrong_type_in_every_row_is_reported(self):
        summary = self.run_pass(rows=[panel_row(1, root_proportion="0.12"),
                                      panel_row(2, root_proportion="0.12")])
        self.assertEqual(summary["missing_fields"], ["root_proportion"])

    def test_provider_field_absent_from_every_row_is_a_health_event(self):
        summary = self.run_pass(rows=[
            panel_row(1, excess_tao_emission=None, alpha_chain_owned=None),
            panel_row(2, excess_tao_emission=None, alpha_chain_owned=None)])
        self.assertEqual(summary["missing_fields"],
                         ["excess_tao_emission", "alpha_chain_owned"])
        self.assertEqual({row["excess_tao_emission"]
                          for row in self.stored()}, {None})
        self.assertEqual(self.health(), [
            ("taoswap", "poll_screener", "provider-field-missing",
             "absent from every panel row: excess_tao_emission, "
             "alpha_chain_owned")])
        self.assertIsNone(summary["max_deviation"]["protocol_alpha"])

    def test_unset_refund_block_is_the_declared_default(self):
        self.run_pass(points={})
        self.assertEqual({row["refund_block"] for row in self.stored()}, {0})
        self.assertEqual(self.health(), [])

    def test_undecodable_refund_block_is_absent(self):
        summary = self.run_pass(points={REFUND_KEY: "0x01"})
        self.assertEqual(summary["status"], "ok")
        self.assertEqual({row["refund_block"] for row in self.stored()},
                         {None})
        self.assertEqual(self.health()[0][2], "chain-read-failed")
        self.assertIn("TaoInRefundDeploymentBlock", self.health()[0][3])

    def test_a_missing_tolerance_stops_the_pass(self):
        del self.config["screener"]["tolerances"]["pool_alpha"]
        with self.assertRaises(al.FatalLiveError) as caught:
            self.run_pass()
        self.assertIn("pool_alpha", str(caught.exception))

    # -- Snapshot history is kept by a stated rule ------------------------

    def test_old_hourly_pass_is_deleted_and_first_of_day_is_kept(self):
        al.ensure_screener_schema(self.conn)
        now = datetime.datetime.now(datetime.timezone.utc)
        old_day = (now - datetime.timedelta(days=100)).replace(
            hour=0, minute=15, second=0, microsecond=0)
        edge_day = (now - datetime.timedelta(days=89)).replace(
            hour=0, minute=15, second=0, microsecond=0)
        stamps = [old_day, old_day.replace(hour=1), old_day.replace(hour=23),
                  edge_day, edge_day.replace(hour=1)]
        for stamp in stamps:
            for netuid in (1, 2):
                self.conn.execute(
                    "INSERT INTO screener_snapshot (observed_at, "
                    "block_number, netuid, status) VALUES (?, 1, ?, 'ok')",
                    (stamp.isoformat(), netuid))
        self.conn.commit()
        summary = self.run_pass()
        self.assertEqual(summary["pruned"], 4)
        kept = sorted({row["observed_at"] for row in self.stored()})
        self.assertEqual(kept[:3], [old_day.isoformat(), edge_day.isoformat(),
                                    edge_day.replace(hour=1).isoformat()])
        self.assertEqual(len(kept), 4)
        self.assertEqual(len(self.stored(
            where="observed_at = '%s'" % old_day.isoformat())), 2)
        # A second pass finds nothing more to delete.
        self.assertEqual(self.run_pass()["pruned"], 0)


class ScreenerSchemaTests(unittest.TestCase):
    def test_table_has_the_design_columns_and_the_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = al.open_store(os.path.join(tmp, "live.db"))
            try:
                al.ensure_screener_schema(conn)
                columns = [row[1] for row in conn.execute(
                    "PRAGMA table_info(screener_snapshot)")]
                index = conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type = 'index' "
                    "AND tbl_name = 'screener_snapshot'").fetchall()
            finally:
                conn.close()
        self.assertEqual(columns, ["id"] + list(al.SCREENER_COLUMNS))
        for column in (
                "observed_at", "block_number", "panel_block", "netuid",
                "name", "status", "conflict", "tao_reserve_rao",
                "alpha_reserve_rao", "alpha_out_rao", "protocol_alpha_rao",
                "alpha_burned_rao", "moving_price", "quote_weight",
                "alpha_out_emission_rao", "miner_burned", "emission_enabled",
                "registration_allowed", "subtoken_enabled",
                "first_emission_set", "mechanism", "transfers_enabled",
                "consensus", "registered_at_block", "owner",
                "tao_in_emission", "excess_tao_emission", "weight_owner",
                "weight_validator", "weight_miner", "gamma_share_total",
                "root_proportion", "locked_alpha", "locked_perpetual_alpha",
                "lock_block", "king_is_owner", "prune_rank", "is_immune"):
            self.assertIn(column, columns)
        self.assertEqual(len(index), 1)
        self.assertIn("(netuid, observed_at)", index[0][0])

    def test_every_map_item_is_a_declared_read(self):
        declared = {read.item for read in al.CHAIN_READS}
        self.assertEqual(sorted(set(al.SCREENER_MAP_ITEMS) - declared), [])
        for _, item in al._CHAIN_COLUMNS:
            self.assertIn(item, al.SCREENER_MAP_ITEMS)

    def test_deviation_is_relative_to_the_larger_value(self):
        self.assertEqual(al.screener_deviation(0.0, 0.0), 0.0)
        self.assertEqual(al.screener_deviation(0.0, 5.0), 1.0)
        self.assertAlmostEqual(al.screener_deviation(95.0, 100.0), 0.05)
        self.assertAlmostEqual(al.screener_deviation(100.0, 95.0), 0.05)


if __name__ == "__main__":
    unittest.main()
