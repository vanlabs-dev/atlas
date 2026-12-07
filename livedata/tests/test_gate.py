"""Emission-gate poll (change: gate-crossing-signal): U64F64 decode and
bounds, null-storage semantics (assumed-default / gate-inactive),
fail-closed RPC handling, share-universe normalization (emission-disabled
INCLUDED), hysteresis + confirmation, and lifecycle guards (first-seed
silent, absence clears, reactivation re-seeds, restart no-replay)."""

import datetime
import os
import sqlite3
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import atlas_live as al  # noqa: E402

# Live-observed encodings (Finney, 2026-07-28).
THETA_HEX = "0x3bd5bbc8102b5e020000000000000000"   # ~0.0092494
Q_075_HEX = "0x00000000000000c00000000000000000"   # 0.75
H_3_HEX = "0x" + (3 * 2 ** 64).to_bytes(16, "little").hex()
Q_BAD_HEX = "0x" + (2 * 2 ** 64).to_bytes(16, "little").hex()  # q = 2.0


def rank_hex(value):
    """SCALE u16, 2 bytes little-endian (change: network-drift-443)."""
    return "0x" + int(value).to_bytes(2, "little").hex()


RANK_32_HEX = rank_hex(32)
RANK_64_HEX = rank_hex(64)
RANK_0_HEX = rank_hex(0)
BOOL_TRUE_HEX = "0x01"
BOOL_FALSE_HEX = "0x00"

KEYS = {
    "EmissionGateBar": "0xbar",
    "EmissionBarQuantile": "0xquantile",
    "EmissionGateExponent": "0xexponent",
    "EmissionBarRank": "0xrank",
}

SWITCH_KEY = "0xtradingswitch"


def watch_items():
    return [
        {"item": "EmissionBarRank", "source": "gate-poll", "codec": "u16",
         "default": 32, "governs": "bar selection"},
        {"item": "EmissionBarQuantile", "source": "gate-poll",
         "codec": "u64f64", "default": 0.61, "governs": "q-mass threshold"},
        {"item": "EmissionGateExponent", "source": "gate-poll",
         "codec": "u64f64", "default": 3.0, "governs": "gate sharpness"},
        {"item": "BasketTradingEnabled", "source": "independent",
         "key": SWITCH_KEY, "codec": "bool", "default": False,
         "governs": "network switch for swap_basket"},
    ]


def make_config(watch_enabled=False, **gate_over):
    gate = {
        "enabled": True,
        "rpc_endpoints": ["https://rpc.invalid"],
        "storage_keys": dict(KEYS),
        "assumed_defaults": {"EmissionBarQuantile": 0.61,
                             "EmissionGateExponent": 3.0,
                             "EmissionBarRank": 32},
        "hysteresis_pct": 10,
        "confirm_polls": 2,
        "absence_clear_polls": 3,
        "rpc_timeout_seconds": 5,
        "above_count_tolerance": 0,
    }
    gate.update(gate_over)
    return {
        "providers": {}, "db": "unused", "output_dir": "unused",
        "request_timeout_seconds": 5,
        "retry": {"default_attempts": 1, "retry_on_status": [],
                  "never_retry_on_status": [], "jitter_seconds": [0, 0]},
        "operations": {}, "gate_signal": gate,
        "chain_params": {"enabled": watch_enabled, "items": watch_items()},
    }


FAKE_BLOCK = int("0x84f1c1", 16)


def fake_rpc(storage, head="0x" + "ab" * 32, number="0x84f1c1",
             fail=None):
    """storage: {pinned_key: hex_or_None}. fail: method name to fail."""
    def rpc(method, params):
        if method == fail:
            return {"ok": False, "error": "boom"}
        if method == "chain_getFinalizedHead":
            return {"ok": True, "result": head, "endpoint": "fake"}
        if method == "chain_getHeader":
            return {"ok": True, "result": {"number": number},
                    "endpoint": "fake"}
        if method == "state_getStorage":
            return {"ok": True, "result": storage.get(params[0]),
                    "endpoint": "fake"}
        raise AssertionError("unexpected method %s" % method)
    return rpc


def health_rows(conn):
    return conn.execute(
        "SELECT category, detail FROM integration_health").fetchall()


class DecodeTests(unittest.TestCase):
    def test_valid_values(self):
        self.assertAlmostEqual(al.decode_u64f64(Q_075_HEX), 0.75)
        self.assertAlmostEqual(al.decode_u64f64(H_3_HEX), 3.0)
        self.assertAlmostEqual(al.decode_u64f64(THETA_HEX),
                               0.009249393, places=6)

    def test_malformed_inputs_raise(self):
        for junk in ("0x1234", "0xzz", "nothex", None, 7):
            with self.assertRaises((ValueError, TypeError)):
                al.decode_u64f64(junk)

    # --- per-item codecs (change: network-drift-443) -------------------

    def test_u16_round_trip(self):
        for value in (0, 1, 32, 64, 65535):
            self.assertEqual(al.decode_u16(rank_hex(value)), value)

    def test_bool_round_trip(self):
        self.assertIs(al.decode_bool(BOOL_TRUE_HEX), True)
        self.assertIs(al.decode_bool(BOOL_FALSE_HEX), False)

    def test_codecs_are_not_interchangeable(self):
        # The whole point of a declared codec: a fixed-point payload fed to
        # the integer decoder must fail loudly, not decode to nonsense.
        with self.assertRaises(ValueError):
            al.decode_u16(Q_075_HEX)
        with self.assertRaises(ValueError):
            al.decode_u64f64(RANK_32_HEX)
        with self.assertRaises(ValueError):
            al.decode_bool(RANK_32_HEX)

    def test_bool_rejects_correct_length_non_boolean(self):
        # Length checking alone would pass 0x02.
        with self.assertRaises(ValueError):
            al.decode_bool("0x02")

    def test_codec_dispatch(self):
        self.assertEqual(al.decode_by_codec("u16", RANK_32_HEX), 32)
        self.assertIs(al.decode_by_codec("bool", BOOL_TRUE_HEX), True)
        self.assertAlmostEqual(al.decode_by_codec("u64f64", Q_075_HEX), 0.75)
        with self.assertRaises(ValueError):
            al.decode_by_codec("nonesuch", RANK_32_HEX)

    def test_param_value_text_is_canonical(self):
        self.assertEqual(al.param_value_text(True), "true")
        self.assertEqual(al.param_value_text(False), "false")
        self.assertEqual(al.param_value_text(32), "32")
        self.assertEqual(al.param_value_text(0.75), "0.75")


class PollGateStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config()

    def poll(self, storage, **kw):
        return al.poll_gate_state(self.conn, self.config,
                                  rpc=fake_rpc(storage, **kw))

    def test_valid_poll_persists_with_reference_block(self):
        state = self.poll({"0xbar": THETA_HEX, "0xquantile": Q_075_HEX,
                           "0xexponent": None})
        self.assertTrue(state["ok"] and state["gate_active"])
        row = self.conn.execute(
            "SELECT gate_active, theta, q, q_provenance, h, h_provenance, "
            "block_number FROM gate_state").fetchone()
        self.assertEqual(row[0], 1)
        self.assertAlmostEqual(row[1], 0.009249393, places=6)
        self.assertEqual((row[2], row[3]), (0.75, "explicit"))
        self.assertEqual((row[4], row[5]), (3.0, "assumed-default"))
        self.assertEqual(row[6], int("0x84f1c1", 16))

    def test_null_theta_persists_gate_inactive(self):
        state = self.poll({"0xbar": None, "0xquantile": None,
                           "0xexponent": None})
        self.assertTrue(state["ok"])
        self.assertFalse(state["gate_active"])
        row = self.conn.execute(
            "SELECT gate_active, theta, q, q_provenance FROM gate_state"
        ).fetchone()
        self.assertEqual(row[0], 0)
        self.assertIsNone(row[1])
        self.assertEqual((row[2], row[3]), (0.61, "assumed-default"))

    def test_out_of_bounds_persists_nothing(self):
        state = self.poll({"0xbar": THETA_HEX, "0xquantile": Q_BAD_HEX,
                           "0xexponent": None})
        self.assertFalse(state["ok"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_state").fetchone()[0], 0)
        self.assertIn("validation-failure",
                      [r[0] for r in health_rows(self.conn)])

    def test_rpc_failure_fails_closed(self):
        state = al.poll_gate_state(
            self.conn, self.config,
            rpc=fake_rpc({}, fail="chain_getFinalizedHead"))
        self.assertFalse(state["ok"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_state").fetchone()[0], 0)
        self.assertIn("provider-failure",
                      [r[0] for r in health_rows(self.conn)])

    def test_storage_read_failure_fails_closed(self):
        state = al.poll_gate_state(
            self.conn, self.config,
            rpc=fake_rpc({}, fail="state_getStorage"))
        self.assertFalse(state["ok"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_state").fetchone()[0], 0)

    def test_parameter_change_is_visible(self):
        self.poll({"0xbar": THETA_HEX, "0xquantile": None,
                   "0xexponent": None})
        self.poll({"0xbar": THETA_HEX, "0xquantile": Q_075_HEX,
                   "0xexponent": None})
        provenances = [r[0] for r in self.conn.execute(
            "SELECT q_provenance FROM gate_state ORDER BY id")]
        self.assertEqual(provenances, ["assumed-default", "explicit"])

    # --- rank / bar mode (change: network-drift-443) -------------------

    def test_rank_explicit_sets_rank_mode(self):
        state = self.poll({"0xbar": THETA_HEX, "0xrank": RANK_64_HEX})
        self.assertEqual((state["rank"], state["rank_provenance"]),
                         (64, "explicit"))
        self.assertEqual(state["bar_mode"], al.GATE_MODE_RANK)
        row = self.conn.execute(
            "SELECT rank, rank_provenance, bar_mode FROM gate_state"
        ).fetchone()
        self.assertEqual(row, (64, "explicit", "rank"))

    def test_null_rank_uses_assumed_default(self):
        state = self.poll({"0xbar": THETA_HEX, "0xrank": None})
        self.assertEqual((state["rank"], state["rank_provenance"]),
                         (32, "assumed-default"))
        # Mode is derived from the EFFECTIVE rank, default included.
        self.assertEqual(state["bar_mode"], al.GATE_MODE_RANK)

    def test_zero_rank_is_q_mass_mode(self):
        state = self.poll({"0xbar": THETA_HEX, "0xrank": RANK_0_HEX})
        self.assertEqual(state["rank"], 0)
        self.assertEqual(state["bar_mode"], al.GATE_MODE_QMASS)

    def test_malformed_rank_persists_nothing(self):
        # A U64F64 payload where a u16 is expected must fail loudly.
        state = self.poll({"0xbar": THETA_HEX, "0xrank": Q_075_HEX})
        self.assertFalse(state["ok"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_state").fetchone()[0], 0)
        self.assertIn("validation-failure",
                      [r[0] for r in health_rows(self.conn)])

    def test_bar_params_are_handed_to_the_watch(self):
        state = self.poll({"0xbar": THETA_HEX, "0xquantile": Q_075_HEX,
                           "0xrank": RANK_64_HEX})
        self.assertEqual(state["bar_params"]["EmissionBarRank"],
                         (64, "explicit"))
        self.assertEqual(state["bar_params"]["EmissionBarQuantile"],
                         (0.75, "explicit"))
        self.assertEqual(state["bar_params"]["EmissionGateExponent"],
                         (3.0, "assumed-default"))

    def test_prev_theta_is_carried_forward(self):
        first = self.poll({"0xbar": THETA_HEX})
        self.assertIsNone(first["prev_theta"])
        other = "0x" + int(0.005 * 2 ** 64).to_bytes(16, "little").hex()
        second = self.poll({"0xbar": other})
        self.assertAlmostEqual(second["prev_theta"], 0.009249393, places=6)


def chain_maps(subnets, root=True):
    """Decoded share maps as `read_subnet_maps` returns them. Each subnet is
    (netuid, price, burn) with optional keys: started (first-emission block
    set), subtoken, reg, switch."""
    values = {item: {} for item in al.SHARE_MAP_ITEMS}
    if root:
        values["SubnetworkN"][0] = 64
        values["NetworkRegistrationAllowed"][0] = True
    for spec in subnets:
        n, price, burn = spec[0], spec[1], spec[2]
        opts = spec[3] if len(spec) > 3 else {}
        values["SubnetworkN"][n] = 256
        values["NetworkRegistrationAllowed"][n] = opts.get("reg", True)
        if opts.get("started", True):
            values["FirstEmissionBlockNumber"][n] = 100
        if opts.get("subtoken", True):
            values["SubtokenEnabled"][n] = True
        if price is not None:
            values["SubnetMovingPrice"][n] = price
        if burn is not None:
            values["MinerBurned"][n] = burn
        if "switch" in opts:
            values["SubnetEmissionEnabled"][n] = opts["switch"]
    return values


def panel(*rows):
    return [dict(row) for row in rows]


def subnet(netuid, price, burn=None, enabled=True):
    return {"netuid": netuid, "moving_price_tao": price,
            "emission_miner_burn": burn, "emission_is_enabled": enabled}


def maps_reader(values=None, failures=None, failed_items=None, ok=True,
                error="boom", calls=None):
    """Stand-in for read_subnet_maps: serves decoded share maps."""
    def read(_config, items, rpc=None, block=None, connection=None):
        if calls is not None:
            calls.append((sorted(items), block))
        if not ok:
            return {"ok": False, "error": error}
        return {"ok": True, "block_hash": block[0] if block else None,
                "block_number": block[1] if block else None,
                "values": values if values is not None else {},
                "failures": failures or {}, "failed_items":
                    failed_items or {}, "empty_items": []}
    return read


def panel_reader(rows, **kw):
    """Chain maps carrying the same prices, burns and switches as a list
    of panel rows, so a scenario reads the same from the chain."""
    specs = []
    for row in rows:
        if row["netuid"] == 0:
            continue
        burn = row.get("emission_miner_burn")
        specs.append((row["netuid"], row.get("moving_price_tao"),
                      0.0 if burn is None else burn / 100.0,
                      {"switch": bool(row.get("emission_is_enabled", True))}))
    return maps_reader(chain_maps(specs), **kw)


class DemandShareTests(unittest.TestCase):
    """Chain-native demand shares (change: live-data-correctness)."""

    def test_universe_matches_the_chain_rule(self):
        out = al.chain_demand_shares(chain_maps([
            (1, 0.010, 0.0),
            (2, 0.010, 0.0, {"switch": False}),   # disabled stays IN
            (3, 0.020, 0.5),                      # weight halved
            (36, 0.010, 0.0, {"started": False, "subtoken": False}),
            (40, 0.010, 0.0, {"reg": False}),
        ]))
        self.assertTrue(out["ok"])
        shares = out["shares"]
        self.assertEqual(sorted(shares), [1, 2, 3])
        self.assertNotIn(0, shares)
        self.assertAlmostEqual(sum(shares.values()), 1.0)
        self.assertAlmostEqual(shares[1], shares[2])
        self.assertAlmostEqual(shares[3], shares[1])
        self.assertIs(out["enabled"][2], False)
        self.assertIs(out["enabled"][1], True)  # absent switch: default on

    def test_subnet_outside_the_universe_gets_no_share(self):
        # SN36 on 2026-11-04: no first-emission block, subtoken off.
        out = al.chain_demand_shares(chain_maps([
            (1, 0.01, 0.0),
            (36, 0.5, 0.0, {"started": False, "subtoken": False})]))
        self.assertEqual(out["shares"], {1: 1.0})

    def test_missing_burn_fails_the_shares(self):
        out = al.chain_demand_shares(
            chain_maps([(1, 0.01, 0.0), (2, 0.01, None)]),
            failures={"MinerBurned": {2: al.DENSE_MISSING}})
        self.assertFalse(out["ok"])
        self.assertIn("MinerBurned", out["reason"])
        self.assertIn("2", out["reason"])

    def test_failed_item_fails_the_shares(self):
        out = al.chain_demand_shares(
            chain_maps([(1, 0.01, 0.0)]),
            failed_items={"SubnetMovingPrice": "short batch"})
        self.assertFalse(out["ok"])

    def test_burn_is_a_fraction_and_clamped(self):
        out = al.chain_demand_shares(chain_maps([
            (1, 0.01, 1.0), (2, 0.01, 0.75), (3, 0.01, 0.0)]))
        self.assertAlmostEqual(out["shares"][1], 0.0)
        self.assertAlmostEqual(out["shares"][2], 0.25 / 1.25)

    def test_zero_price_stays_with_zero_weight(self):
        out = al.chain_demand_shares(chain_maps([
            (1, 0.01, 0.0), (2, None, 0.0)]))
        self.assertEqual(out["shares"], {1: 1.0, 2: 0.0})

    def test_all_burned_falls_back_to_price_shares(self):
        out = al.chain_demand_shares(chain_maps([
            (1, 0.01, 1.0), (2, 0.03, 1.0)]))
        self.assertAlmostEqual(out["shares"][1], 0.25)
        self.assertAlmostEqual(out["shares"][2], 0.75)

    def test_nothing_normalizable(self):
        out = al.chain_demand_shares(chain_maps([(1, 0.0, 0.0),
                                                 (2, None, 0.0)]))
        self.assertFalse(out["ok"])

    def test_unreadable_switch_is_unknown_not_a_failure(self):
        out = al.chain_demand_shares(
            chain_maps([(1, 0.01, 0.0)]),
            failures={"SubnetEmissionEnabled": {1: "bad"}})
        self.assertTrue(out["ok"])
        self.assertIsNone(out["enabled"][1])


class GateSideTests(unittest.TestCase):
    THETA = 0.010

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "live.db")
        self.conn = al.open_store(self.db)
        self.addCleanup(self.conn.close)
        self.gcfg = {"hysteresis_pct": 10, "confirm_polls": 2,
                     "absence_clear_polls": 3}

    def step(self, shares, conn=None):
        return al.update_gate_sides(conn or self.conn, self.gcfg,
                                    self.THETA, shares,
                                    {n: True for n in shares}, 100)

    def event_count(self):
        return self.conn.execute(
            "SELECT COUNT(*) FROM gate_events").fetchone()[0]

    def test_first_observation_seeds_silently(self):
        events = self.step({1: 0.020, 2: 0.002})
        self.assertEqual(events, [])
        sides = dict(self.conn.execute(
            "SELECT netuid, side FROM gate_sides"))
        self.assertEqual(sides, {1: "above", 2: "below"})

    def test_wobble_inside_band_never_flips(self):
        self.step({1: 0.020})
        for share in (0.0101, 0.0095, 0.0104, 0.0092):  # inside ±10%
            self.assertEqual(self.step({1: share}), [])
        self.assertEqual(self.event_count(), 0)

    def test_confirmed_crossing_records_one_event(self):
        self.step({1: 0.020})
        self.assertEqual(self.step({1: 0.005}), [])  # 1st poll: pending
        events = self.step({1: 0.005})               # 2nd poll: confirmed
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["direction"], "fell-below")
        self.assertEqual(self.event_count(), 1)
        # No replay while it stays below.
        self.assertEqual(self.step({1: 0.005}), [])
        self.assertEqual(self.event_count(), 1)

    def test_bounce_resets_confirmation(self):
        self.step({1: 0.020})
        self.step({1: 0.005})            # pending fell-below (1)
        self.step({1: 0.020})            # back above: pending resets
        self.assertEqual(self.step({1: 0.005}), [])  # pending restarts at 1
        self.assertEqual(self.event_count(), 0)

    def test_restart_does_not_replay(self):
        self.step({1: 0.020})
        self.step({1: 0.005})
        self.step({1: 0.005})            # crossing recorded
        self.conn.close()
        reopened = al.open_store(self.db)
        self.addCleanup(reopened.close)
        self.conn = reopened
        self.assertEqual(self.step({1: 0.005}, conn=reopened), [])
        self.assertEqual(self.event_count(), 1)

    def test_absence_clears_and_reappearance_reseeds(self):
        self.step({1: 0.020, 2: 0.002})
        for _ in range(3):               # absence_clear_polls misses
            self.step({1: 0.020})
        self.assertIsNone(self.conn.execute(
            "SELECT 1 FROM gate_sides WHERE netuid = 2").fetchone())
        # Reappearance on the OTHER side of the bar: silent re-seed.
        events = self.step({1: 0.020, 2: 0.030})
        self.assertEqual(events, [])
        self.assertEqual(self.conn.execute(
            "SELECT side FROM gate_sides WHERE netuid = 2").fetchone()[0],
            "above")
        self.assertEqual(self.event_count(), 0)


class GatePassTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config()
        self.panel_rows = panel(subnet(1, 0.020), subnet(2, 0.002))

    def run_pass(self, storage, panel_status="ok"):
        def run_op(_conn, _config, _ledger, op_name, **_kw):
            self.assertEqual(op_name, "subnets_taoswap")
            if panel_status != "ok":
                return {"status": panel_status}
            return {"status": "ok", "block_reference": FAKE_BLOCK,
                    "values": {"subnets": self.panel_rows}}
        return al.run_gate_pass(self.conn, self.config, ledger=None,
                                rpc=fake_rpc(storage), run_op=run_op,
                                read_maps=panel_reader(self.panel_rows))

    def test_kill_switch_is_inert(self):
        self.config["gate_signal"]["enabled"] = False
        summary = al.run_gate_pass(self.conn, self.config, ledger=None)
        self.assertEqual(summary, {"status": "disabled"})
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_state").fetchone()[0], 0)

    def test_inactive_gate_produces_no_events(self):
        summary = self.run_pass({"0xbar": None})
        self.assertEqual(summary["status"], "ok")
        self.assertFalse(summary["gate_active"])
        self.assertEqual(summary["events_recorded"], 0)

    def test_activation_reseeds_silently(self):
        self.run_pass({"0xbar": None})                    # inactive
        summary = self.run_pass({"0xbar": THETA_HEX})     # activates
        self.assertEqual(summary["events_recorded"], 0)   # silent re-seed
        self.assertEqual(summary["sides_tracked"], 2)

    def test_panel_outage_does_not_stop_crossings(self):
        # Shares come from the chain (change: live-data-correctness).
        self.config["gate_signal"]["confirm_polls"] = 1
        theta = "0x" + int(0.15 * 2 ** 64).to_bytes(16, "little").hex()
        self.panel_rows = panel(subnet(1, 0.30), subnet(2, 0.30))
        self.run_pass({"0xbar": theta})                  # seeds: 0.5, 0.5
        self.panel_rows = panel(subnet(1, 0.30), subnet(2, 0.01))
        summary = self.run_pass({"0xbar": theta},
                                panel_status="live-unavailable")
        self.assertEqual(summary["panel"], "live-unavailable")
        self.assertEqual(summary["events_recorded"], 1)
        self.assertNotIn("panel_snapshot_rows", summary)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM panel_snapshot").fetchone()[0], 2)

    def test_failed_chain_share_read_records_nothing(self):
        def run_op(*_a, **_kw):
            raise AssertionError("no panel call without shares")
        summary = al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=fake_rpc({"0xbar": THETA_HEX}), run_op=run_op,
            read_maps=maps_reader(ok=False, error="batched read failed"))
        self.assertEqual(summary["shares"], "unavailable")
        self.assertEqual(summary["events_recorded"], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_sides").fetchone()[0], 0)
        self.assertIn("share-read-failed",
                      [r[0] for r in health_rows(self.conn)])

    def test_missing_burn_fails_the_pass_closed(self):
        values = chain_maps([(1, 0.02, 0.0), (2, 0.002, None)])
        summary = al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=fake_rpc({"0xbar": THETA_HEX}),
            run_op=lambda *a, **k: {"status": "ok",
                                    "values": {"subnets": []}},
            read_maps=maps_reader(values, failures={
                "MinerBurned": {2: al.DENSE_MISSING}}))
        self.assertEqual(summary["events_recorded"], 0)
        self.assertIn("MinerBurned", summary["share_error"])

    def test_share_read_is_pinned_and_feeds_the_switch_watch(self):
        # With the chain-param watch on, the switch watch must reuse the
        # share read: fake_rpc raises on any map read of its own.
        self.config = make_config(watch_enabled=True)
        calls = []
        def run_op(*_a, **_kw):
            return {"status": "ok", "block_reference": FAKE_BLOCK,
                    "values": {"subnets": self.panel_rows}}
        values = chain_maps([(1, 0.02, 0.0, {"switch": True}),
                             (2, 0.002, 0.0, {"switch": False})])
        summary = al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=fake_rpc({"0xbar": THETA_HEX}), run_op=run_op,
            read_maps=maps_reader(values, calls=calls))
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], ("0x" + "ab" * 32, int("0x84f1c1", 16)))
        self.assertEqual(self.conn.execute(
            "SELECT value FROM chain_params WHERE item = "
            "'SubnetEmissionEnabled[2]' ORDER BY id DESC LIMIT 1"
        ).fetchone()[0], "false")


# ---------------------------------------------------------------------------
# Chain-parameter watch (change: network-drift-443)
# ---------------------------------------------------------------------------

class ChainParamWatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        # Bound late: the restart test swaps self.conn, and the replacement
        # must be the one that gets closed or Windows keeps the file locked.
        self.addCleanup(lambda: self.conn.close())
        self.config = make_config(watch_enabled=True)

    def watch(self, storage, bar_params=None, **kw):
        return al.run_chain_param_watch(
            self.conn, self.config, rpc=fake_rpc(storage, **kw),
            bar_params=bar_params)

    def values(self, item):
        return [r[0] for r in self.conn.execute(
            "SELECT value FROM chain_params WHERE item = ? ORDER BY id",
            (item,))]

    def transitions(self):
        return self.conn.execute(
            "SELECT item, prev_value, new_value FROM chain_param_events "
            "ORDER BY id").fetchall()

    def test_disabled_watch_is_inert(self):
        self.config["chain_params"]["enabled"] = False
        result = al.run_chain_param_watch(self.conn, self.config)
        self.assertEqual(result, {"status": "disabled"})
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM chain_params").fetchone()[0], 0)

    def test_first_observation_seeds_without_transition(self):
        result = self.watch({SWITCH_KEY: None},
                            bar_params={"EmissionBarRank":
                                        (32, "assumed-default")})
        self.assertIn("EmissionBarRank", result["observed"])
        self.assertIn("BasketTradingEnabled", result["observed"])
        self.assertEqual(result["transitions"], [])
        self.assertEqual(self.transitions(), [])

    def test_value_change_records_a_transition(self):
        self.watch({SWITCH_KEY: None})
        result = self.watch({SWITCH_KEY: BOOL_TRUE_HEX})
        self.assertEqual(
            [(t["item"], t["prev_value"], t["new_value"])
             for t in result["transitions"]],
            [("BasketTradingEnabled", "false", "true")])
        self.assertEqual(
            self.transitions(),
            [("BasketTradingEnabled", "false", "true")])

    def test_immunity_period_change_records_a_transition(self):
        # change: registration-knob-watch. The shipped item, read as a
        # plain u64 on its pinned key: 120 days -> 60 days.
        shipped = {spec["item"]: spec for spec in
                   al.load_config()["chain_params"]["items"]}
        item = dict(shipped["NetworkImmunityPeriod"])
        self.config["chain_params"]["items"] = [item]
        key = item["key"]
        self.watch({key: "0x" + (864000).to_bytes(8, "little").hex()})
        result = self.watch({key: "0x" + (432000).to_bytes(8, "little").hex()})
        self.assertEqual(
            [(t["item"], t["prev_value"], t["new_value"])
             for t in result["transitions"]],
            [("NetworkImmunityPeriod", "864000", "432000")])
        self.assertEqual(self.values("NetworkImmunityPeriod"),
                         ["864000", "432000"])

    def test_subnet_limit_change_records_a_transition(self):
        # The shipped item, read as a plain u16 on its pinned key: the
        # 2026-11-23 root change, 128 -> 160.
        shipped = {spec["item"]: spec for spec in
                   al.load_config()["chain_params"]["items"]}
        item = dict(shipped["SubnetLimit"])
        self.config["chain_params"]["items"] = [item]
        key = item["key"]
        self.watch({key: "0x" + (128).to_bytes(2, "little").hex()})
        result = self.watch({key: "0x" + (160).to_bytes(2, "little").hex()})
        self.assertEqual(
            [(t["item"], t["prev_value"], t["new_value"])
             for t in result["transitions"]],
            [("SubnetLimit", "128", "160")])

    def test_provenance_only_change_is_not_a_transition(self):
        # Governance pinning the switch to the value it already had by
        # default changes nothing economically.
        self.watch({SWITCH_KEY: None})            # assumed-default
        result = self.watch({SWITCH_KEY: BOOL_FALSE_HEX})  # explicit
        self.assertEqual(result["transitions"], [])
        self.assertEqual(self.transitions(), [])
        provenances = [r[0] for r in self.conn.execute(
            "SELECT provenance FROM chain_params "
            "WHERE item = 'BasketTradingEnabled' ORDER BY id")]
        self.assertEqual(provenances, ["assumed-default", "explicit"])

    def test_bar_params_recorded_without_a_second_read(self):
        reads = []

        def counting_rpc(method, params):
            if method == "state_getStorage":
                reads.append(params[0])
                return {"ok": True, "result": None, "endpoint": "fake"}
            if method == "chain_getFinalizedHead":
                return {"ok": True, "result": "0xhead", "endpoint": "fake"}
            return {"ok": True, "result": {"number": "0x1"},
                    "endpoint": "fake"}

        al.run_chain_param_watch(
            self.conn, self.config, rpc=counting_rpc,
            bar_params={"EmissionBarRank": (32, "explicit"),
                        "EmissionBarQuantile": (0.75, "explicit"),
                        "EmissionGateExponent": (3.0, "assumed-default")},
            block_hash="0xhead", block_number=7)
        # Only the independent item is read from storage.
        self.assertEqual(reads, [SWITCH_KEY])
        self.assertEqual(self.values("EmissionBarRank"), ["32"])

    def test_gate_params_skipped_when_gate_poll_did_not_run(self):
        result = self.watch({SWITCH_KEY: None}, bar_params=None)
        self.assertEqual(result["observed"], ["BasketTradingEnabled"])
        self.assertIn("EmissionBarRank", result["skipped"])

    def test_watch_runs_without_a_supplied_block(self):
        # Gate kill-switch path: the watch obtains its own head.
        result = self.watch({SWITCH_KEY: BOOL_TRUE_HEX})
        self.assertEqual(result["observed"], ["BasketTradingEnabled"])
        self.assertEqual(self.values("BasketTradingEnabled"), ["true"])

    def test_one_unreadable_item_does_not_blind_the_rest(self):
        result = self.watch({}, bar_params={"EmissionBarRank":
                                            (32, "explicit")},
                            fail="state_getStorage")
        self.assertEqual(result["observed"], ["EmissionBarRank"])
        self.assertIn("BasketTradingEnabled", result["skipped"])
        self.assertIn("provider-failure",
                      [r[0] for r in health_rows(self.conn)])

    def test_malformed_independent_item_is_isolated(self):
        result = self.watch({SWITCH_KEY: "0x02"},
                            bar_params={"EmissionBarRank":
                                        (32, "explicit")})
        self.assertEqual(result["observed"], ["EmissionBarRank"])
        self.assertIn("BasketTradingEnabled", result["skipped"])
        self.assertIn("validation-failure",
                      [r[0] for r in health_rows(self.conn)])

    def test_no_re_emission_across_restart(self):
        self.watch({SWITCH_KEY: None})
        self.watch({SWITCH_KEY: BOOL_TRUE_HEX})     # one transition
        self.conn.close()
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        result = self.watch({SWITCH_KEY: BOOL_TRUE_HEX})
        self.assertEqual(result["transitions"], [])
        self.assertEqual(len(self.transitions()), 1)


# ---------------------------------------------------------------------------
# Storm suppression, attribution, and the rank invariant
# (change: network-drift-443)
# ---------------------------------------------------------------------------

class BarRepricingTests(unittest.TestCase):
    """The spec-441 bar reset on 2026-08-03 dropped theta ~14.5% in one
    poll and pushed four subnets across the bar in a single pass. Their
    demand had not moved; the bar came down onto them. Those four alerts
    were paged as demand events, and misinformed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config(watch_enabled=True, confirm_polls=1)
        # Four subnets parked just above a falling bar, one far below.
        self.panel_rows = panel(subnet(49, 0.0086), subnet(67, 0.0089),
                                subnet(79, 0.0094), subnet(81, 0.0086),
                                subnet(9, 0.0002))

    def run_pass(self, storage):
        def run_op(_conn, _config, _ledger, _op, **_kw):
            return {"status": "ok", "block_reference": FAKE_BLOCK,
                    "values": {"subnets": self.panel_rows}}
        return al.run_gate_pass(self.conn, self.config, ledger=None,
                                rpc=fake_rpc(storage), run_op=run_op,
                                read_maps=panel_reader(self.panel_rows))

    @staticmethod
    def theta_hex(value):
        return "0x" + int(value * 2 ** 64).to_bytes(16, "little").hex()

    def test_bar_parameter_change_reseeds_instead_of_storming(self):
        # Pass 1: high bar, rank 32 -> everyone below, sides seeded.
        self.run_pass({"0xbar": self.theta_hex(0.30),
                       "0xrank": RANK_32_HEX})
        # Pass 2: governance moves the rank AND the bar drops onto the four.
        summary = self.run_pass({"0xbar": self.theta_hex(0.0073),
                                 "0xrank": RANK_64_HEX})
        self.assertEqual(summary["reseeded"], ["EmissionBarRank"])
        self.assertEqual(summary["events_recorded"], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM gate_events").fetchone()[0], 0)
        # Sides were re-seeded, not left stale.
        self.assertEqual(summary["sides_tracked"], 5)
        above = self.conn.execute(
            "SELECT COUNT(*) FROM gate_sides WHERE side = 'above'"
        ).fetchone()[0]
        self.assertEqual(above, 4)
        # The transition itself is durable and reportable.
        self.assertEqual(self.conn.execute(
            "SELECT item, prev_value, new_value FROM chain_param_events"
        ).fetchall(), [("EmissionBarRank", "32", "64")])

    def test_ordinary_crossing_still_pages_and_carries_prev_theta(self):
        self.run_pass({"0xbar": self.theta_hex(0.30),
                       "0xrank": RANK_32_HEX})      # all below
        # Bar unchanged in parameter terms; subnet demand moves instead.
        self.panel_rows = panel(subnet(49, 0.90), subnet(67, 0.0089),
                                subnet(79, 0.0094), subnet(81, 0.0086),
                                subnet(9, 0.0002))
        summary = self.run_pass({"0xbar": self.theta_hex(0.30),
                                 "0xrank": RANK_32_HEX})
        self.assertNotIn("reseeded", summary)
        self.assertEqual(summary["events_recorded"], 1)
        row = self.conn.execute(
            "SELECT netuid, direction, theta, prev_theta FROM gate_events"
        ).fetchone()
        self.assertEqual((row[0], row[1]), (49, "rose-above"))
        # prev_theta lets a reader tell a moved bar from a moved share.
        self.assertAlmostEqual(row[2], row[3], places=9)


class RankInvariantTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config()
        # Three of five shares sit at or above theta = 0.15.
        self.panel_rows = panel(subnet(1, 0.30), subnet(2, 0.30),
                                subnet(3, 0.30), subnet(4, 0.05),
                                subnet(5, 0.05))

    def run_pass(self, rank):
        def run_op(_conn, _config, _ledger, _op, **_kw):
            return {"status": "ok", "block_reference": FAKE_BLOCK,
                    "values": {"subnets": self.panel_rows}}
        theta = "0x" + int(0.15 * 2 ** 64).to_bytes(16, "little").hex()
        return al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=fake_rpc({"0xbar": theta, "0xrank": rank_hex(rank)}),
            run_op=run_op, read_maps=panel_reader(self.panel_rows))

    def categories(self):
        return [r[0] for r in health_rows(self.conn)]

    def test_agreeing_count_is_silent(self):
        summary = self.run_pass(3)
        self.assertEqual(summary["above_count"], 3)
        self.assertNotIn("invariant-divergence", self.categories())
        self.assertEqual(self.conn.execute(
            "SELECT above_count FROM gate_state ORDER BY id DESC LIMIT 1"
        ).fetchone()[0], 3)

    def test_diverging_count_raises_a_health_event(self):
        summary = self.run_pass(32)
        self.assertEqual(summary["above_count"], 3)
        self.assertIn("invariant-divergence", self.categories())
        # Information, not an error: the pass still persisted.
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(summary["sides_tracked"], 5)

    def test_no_check_in_q_mass_mode(self):
        summary = self.run_pass(0)
        self.assertIsNone(summary["above_count"])
        self.assertNotIn("invariant-divergence", self.categories())


# ---------------------------------------------------------------------------
# network-drift-452: the netuid-keyed watch mechanism, and the boundary-
# tolerant rank cross-check. No netuid-keyed item is configured at spec 469,
# so the mechanism is exercised with a fixture item.
# ---------------------------------------------------------------------------

# The four gate keys as pinned in the shipped config (verified against live
# Finney 2026-07-28 / 2026-08-06). The derivation self-test needs real keys.
REAL_GATE_KEYS = {
    "EmissionGateBar":
        "0x658faa385070e074c85bf6b568cf05557c9b0d2964cc73e7519676c3cc4d5df9",
    "EmissionBarQuantile":
        "0x658faa385070e074c85bf6b568cf0555a772007dde2ed63e0f21b5f9d7f16650",
    "EmissionGateExponent":
        "0x658faa385070e074c85bf6b568cf055588c70e8dd0cf4af3aeb977ba2eee1df4",
    "EmissionBarRank":
        "0x658faa385070e074c85bf6b568cf0555d33bd686290d014475513443305882be",
}
KEYED_ITEM = "CollateralLockShare"
KEYED_KEY = al.storage_key_identity_u16("SubtensorModule", KEYED_ITEM, 1)


def keyed_item(key=KEYED_KEY):
    return {"item": KEYED_ITEM, "source": "independent", "key": key,
            "hasher": "identity", "netuid": 1, "codec": "u16",
            "default": 0, "governs": "fixture netuid-keyed item"}


class WatchFixtureMixin:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(lambda: self.conn.close())
        self.config = make_config(watch_enabled=True,
                                  storage_keys=dict(REAL_GATE_KEYS))

    def watch(self, storage):
        return al.run_chain_param_watch(self.conn, self.config,
                                        rpc=fake_rpc(storage))

    def rows(self, item):
        return self.conn.execute(
            "SELECT value, provenance FROM chain_params WHERE item = ? "
            "ORDER BY id", (item,)).fetchall()

    def transitions(self):
        return self.conn.execute(
            "SELECT item, prev_value, new_value FROM chain_param_events "
            "ORDER BY id").fetchall()

    def categories(self):
        return [r[0] for r in health_rows(self.conn)]


class NetuidKeyedWatchTests(WatchFixtureMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.config["chain_params"]["items"].append(keyed_item())

    def test_derived_key_matches_the_declared_hasher(self):
        # identity: the raw LE u16 straight after the prefix.
        prefix = al.storage_prefix("SubtensorModule", KEYED_ITEM)
        self.assertEqual(KEYED_KEY, prefix + "0100")
        self.assertEqual(al.derived_watch_key(keyed_item()), KEYED_KEY)

    def test_explicit_read_and_value_transition(self):
        self.watch({SWITCH_KEY: None, KEYED_KEY: "0x0010"})
        self.assertEqual(self.rows(KEYED_ITEM), [("4096", "explicit")])
        result = self.watch({SWITCH_KEY: None, KEYED_KEY: "0x0008"})
        self.assertEqual(
            [(t["item"], t["prev_value"], t["new_value"])
             for t in result["transitions"]],
            [(KEYED_ITEM, "4096", "2048")])

    def test_pinned_key_that_does_not_derive_blocks_the_read(self):
        wrong = al.storage_key_blake2_concat_u16("SubtensorModule",
                                                 KEYED_ITEM, 1)
        self.config["chain_params"]["items"][-1] = keyed_item(key=wrong)
        reads = []

        def rpc(method, params):
            reads.append((method, params[0] if params else None))
            return fake_rpc({SWITCH_KEY: None, wrong: "0x0010"})(
                method, params)

        result = al.run_chain_param_watch(self.conn, self.config, rpc=rpc)
        self.assertIn(KEYED_ITEM, result["skipped"])
        self.assertIn("BasketTradingEnabled", result["observed"])
        self.assertIn("validation-failure", self.categories())
        self.assertNotIn(("state_getStorage", wrong), reads)
        self.assertEqual(self.rows(KEYED_ITEM), [])

    def test_failed_prefix_self_test_blinds_only_derived_items(self):
        self.config["gate_signal"]["storage_keys"] = dict(KEYS)  # fakes
        result = self.watch({SWITCH_KEY: None, KEYED_KEY: "0x0010"})
        self.assertIn(KEYED_ITEM, result["skipped"])
        self.assertIn("BasketTradingEnabled", result["observed"])
        self.assertIn("validation-failure", self.categories())

    def test_unknown_hasher_is_fatal(self):
        item = keyed_item()
        item["hasher"] = "twox64concat"
        with self.assertRaises(al.FatalLiveError):
            al.derived_watch_key(item)


# change: root-weight-drift. The cap as shipped: a plain u16 on its own
# pinned key, replacing RootWeightsCap[ROOT] at spec 469.
SHIPPED_ITEMS = {spec["item"]: spec
                 for spec in al.load_config()["chain_params"]["items"]}
BASKET_CAP_KEY = SHIPPED_ITEMS["BasketConcentrationCap"]["key"]
RETIRED_ITEMS = ("RootWeightSettingEnabled", "RootWeightsCap")


class BasketConcentrationCapWatchTests(WatchFixtureMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.config["chain_params"]["items"].append(
            dict(SHIPPED_ITEMS["BasketConcentrationCap"]))

    def test_shipped_item_is_plain_u16_with_default_4096(self):
        spec = SHIPPED_ITEMS["BasketConcentrationCap"]
        self.assertEqual(spec["source"], "independent")
        self.assertEqual(spec["codec"], "u16")
        self.assertEqual(spec["default"], 4096)
        self.assertNotIn("hasher", spec)

    def test_plain_key_read_decodes_u16(self):
        reads = []

        def rpc(method, params):
            if method == "state_getStorage":
                reads.append(params[0])
            return fake_rpc({SWITCH_KEY: None, BASKET_CAP_KEY: "0x0010"})(
                method, params)

        al.run_chain_param_watch(self.conn, self.config, rpc=rpc)
        self.assertIn(BASKET_CAP_KEY, reads)
        self.assertEqual(self.rows("BasketConcentrationCap"),
                         [("4096", "explicit")])

    def test_null_read_is_assumed_default_4096(self):
        result = self.watch({SWITCH_KEY: None, BASKET_CAP_KEY: None})
        self.assertEqual(self.rows("BasketConcentrationCap"),
                         [("4096", "assumed-default")])
        self.assertEqual(result["transitions"], [])

    def test_first_observation_seeds_silently(self):
        result = self.watch({SWITCH_KEY: None, BASKET_CAP_KEY: "0x0008"})
        self.assertIn("BasketConcentrationCap", result["observed"])
        self.assertEqual(result["transitions"], [])
        self.assertEqual(self.transitions(), [])

    def test_value_change_records_a_transition(self):
        self.watch({SWITCH_KEY: None, BASKET_CAP_KEY: "0x0010"})
        result = self.watch({SWITCH_KEY: None, BASKET_CAP_KEY: "0x0008"})
        self.assertEqual(
            [(t["item"], t["prev_value"], t["new_value"])
             for t in result["transitions"]],
            [("BasketConcentrationCap", "4096", "2048")])


class RetiredRootItemTests(unittest.TestCase):
    """Spec 469 retired both items. The watch drops them silently and
    leaves their stored history alone (change: root-weight-drift)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(lambda: self.conn.close())

    def test_shipped_watch_has_no_retired_item(self):
        for item in RETIRED_ITEMS:
            self.assertNotIn(item, SHIPPED_ITEMS)
            self.assertNotIn(item, al.KNOB_ITEMS)

    def test_watch_reads_no_retired_key_and_keeps_history(self):
        self.conn.execute(
            "INSERT INTO chain_params (item, value, provenance, observed_at, "
            "block_number) VALUES ('RootWeightsCap', '4096', 'explicit', "
            "'2026-09-01T00:00:00Z', 1)")
        self.conn.commit()
        config = al.load_config()
        config["chain_params"]["enabled"] = True
        retired_prefixes = [
            "0x" + (al.twox128("SubtensorModule") + al.twox128(item)).hex()
            for item in RETIRED_ITEMS]
        reads = []

        def rpc(method, params):
            if method == "state_getStorage":
                reads.append(params[0])
            return fake_rpc({})(method, params)

        result = al.run_chain_param_watch(self.conn, config, rpc=rpc)
        self.assertTrue(reads)
        for key in reads:
            self.assertFalse(key.startswith(tuple(retired_prefixes)), key)
        for item in RETIRED_ITEMS:
            self.assertNotIn(item, result.get("observed", []))
        self.assertEqual(self.conn.execute(
            "SELECT item, value FROM chain_params WHERE item IN (?, ?)",
            RETIRED_ITEMS).fetchall(), [("RootWeightsCap", "4096")])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM chain_param_events").fetchone()[0], 0)


class RankInvariantToleranceTests(RankInvariantTests):
    """Tolerance one: the Nth subnet sits on a bar the chain fixed at an
    earlier block, so a count of N plus or minus one is the boundary
    condition, not disagreement."""

    def setUp(self):
        super().setUp()
        self.config = make_config(above_count_tolerance=1)

    def test_diverging_count_raises_a_health_event(self):
        summary = self.run_pass(32)
        self.assertEqual(summary["above_count"], 3)
        self.assertIn("invariant-divergence", self.categories())

    def test_boundary_subnet_does_not_raise(self):
        for rank in (2, 4):
            self.run_pass(rank)
        self.assertNotIn("invariant-divergence", self.categories())
        self.assertEqual([r[0] for r in self.conn.execute(
            "SELECT above_count FROM gate_state ORDER BY id")], [3, 3])

    def test_two_off_still_raises(self):
        self.run_pass(5)
        self.assertIn("invariant-divergence", self.categories())


class PinCheckTests(unittest.TestCase):
    """Exact rank check at the latest theta pin (change:
    live-data-correctness)."""

    PIN = 360 * 26_000            # 9,360,000
    THETA = 0.15

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config(above_count_tolerance=1)
        self.calls = []

    def pin_rpc(self, block, rank=3, fail_hash=False):
        theta = "0x" + int(self.THETA * 2 ** 64).to_bytes(16, "little").hex()
        def rpc(method, params):
            if method == "chain_getFinalizedHead":
                return {"ok": True, "result": "0xhead", "endpoint": "fake"}
            if method == "chain_getHeader":
                return {"ok": True, "result": {"number": hex(block)},
                        "endpoint": "fake"}
            if method == "chain_getBlockHash":
                if fail_hash:
                    return {"ok": False, "error": "pruned"}
                return {"ok": True, "result": "0xh%d" % params[0]}
            if method == "state_getStorage":
                key, at = params
                if key == "0xbar":
                    return {"ok": True, "result": theta}
                if key == "0xrank":
                    return {"ok": True, "result": rank_hex(rank)}
                return {"ok": True, "result": None}
            raise AssertionError("unexpected %s" % method)
        return rpc

    def gate(self, block, shares_at_pin, rank=3, maps_ok=True, **kw):
        head = chain_maps([(n, p, 0.0) for n, p in
                           [(1, 0.30), (2, 0.30), (3, 0.30), (4, 0.05),
                            (5, 0.05)]])
        at_pin = chain_maps([(n, p, 0.0)
                             for n, p in enumerate(shares_at_pin, 1)])
        def read(_config, items, rpc=None, block=None, connection=None):
            self.calls.append(block)
            if block[0] != "0xhead":
                if not maps_ok:
                    return {"ok": False, "error": "state pruned"}
                values = at_pin
            else:
                values = head
            return {"ok": True, "values": values, "failures": {},
                    "failed_items": {}, "empty_items": []}
        return al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=self.pin_rpc(block, rank=rank, **kw),
            run_op=lambda *a, **k: {"status": "live-unavailable"},
            read_maps=read)

    def categories(self):
        return [r[0] for r in health_rows(self.conn)]

    def test_exact_count_at_the_pin_is_silent(self):
        # Three prices, normalized, put the third share exactly on theta.
        summary = self.gate(self.PIN + 10, [0.35, 0.35, 0.15, 0.10, 0.05])
        self.assertEqual(summary["pin_check"]["status"], "checked")
        self.assertEqual(summary["pin_check"]["count"], 3)
        self.assertIn(("0xh%d" % (self.PIN - 1), self.PIN - 1), self.calls)
        self.assertNotIn("pin-check-divergence", self.categories())
        self.assertEqual(self.conn.execute(
            "SELECT pin_block, pin_above_count, pin_status FROM gate_state "
            "ORDER BY id DESC LIMIT 1").fetchone(), (self.PIN, 3, "checked"))

    def test_off_by_one_at_the_pin_is_reported(self):
        summary = self.gate(self.PIN + 10, [0.36, 0.36, 0.14, 0.09, 0.05])
        self.assertEqual(summary["pin_check"]["status"], "divergent")
        self.assertIn("pin-check-divergence", self.categories())

    def test_fewer_positive_than_n_expects_all_positive(self):
        summary = self.gate(self.PIN + 10, [0.85, 0.15, 0.0, 0.0, 0.0])
        self.assertEqual(summary["pin_check"]["expected"], 2)
        self.assertEqual(summary["pin_check"]["status"], "checked")

    def test_pruned_state_is_a_skip(self):
        summary = self.gate(self.PIN + 10, [0.35, 0.35, 0.15, 0.10, 0.05],
                           maps_ok=False)
        self.assertEqual(summary["pin_check"]["status"], "skipped")
        self.assertNotIn("pin-check-divergence", self.categories())
        self.assertTrue(self.conn.execute(
            "SELECT pin_status FROM gate_state ORDER BY id DESC LIMIT 1"
        ).fetchone()[0].startswith("skipped: state before the pin"))
        summary = self.gate(self.PIN + 10, [0.35, 0.35, 0.15, 0.10, 0.05],
                           fail_hash=True)
        self.assertEqual(summary["pin_check"]["status"], "skipped")

    def test_pass_too_far_from_the_pin_skips(self):
        summary = self.gate(self.PIN + 300, [0.36, 0.36, 0.14, 0.09, 0.05])
        self.assertEqual(summary["pin_check"]["status"], "skipped")
        self.assertEqual(len(self.calls), 1)   # head read only

    def test_q_mass_mode_skips(self):
        summary = self.gate(self.PIN + 10, [0.36, 0.36, 0.14, 0.09, 0.05],
                           rank=0)
        self.assertEqual(summary["pin_check"]["status"], "skipped")

    def test_migration_is_idempotent(self):
        path = os.path.join(self.tmp.name, "old.db")
        old = sqlite3.connect(path)
        old.execute("CREATE TABLE gate_state (id INTEGER PRIMARY KEY, "
                    "observed_at TEXT NOT NULL, block_hash TEXT, "
                    "block_number INTEGER, gate_active INTEGER NOT NULL, "
                    "theta REAL, q REAL NOT NULL, q_provenance TEXT NOT NULL,"
                    " h REAL NOT NULL, h_provenance TEXT NOT NULL, "
                    "endpoint TEXT NOT NULL)")
        old.commit()
        old.close()
        for _ in range(2):
            conn = al.open_store(path)
            cols = {r[1] for r in conn.execute("PRAGMA table_info(gate_state)")}
            conn.close()
        self.assertTrue({"pin_block", "pin_above_count", "pin_status"}
                        <= cols)


# ---------------------------------------------------------------------------
# pulse-briefing: panel snapshot, daily vitals, zero-price gap, hovering
# ---------------------------------------------------------------------------

def rich_subnet(netuid, price, **over):
    row = subnet(netuid, price)
    row.update({
        "alpha_price_tao": price, "emission_percent": 1.5,
        "emission_evolution_d_1": 0.1, "emission_evolution_d_30": -0.4,
        "inflow": 10.0, "outflow": 4.0, "volume_24h": 99.0,
        "holders_count": 1200, "market_cap": 5000.0, "active_miners": 7,
        "name": "sub%d" % netuid,
        "dereg": {"is_immune": False, "risk_level": "high",
                  "prune_rank": 3, "immunity_end_block": None},
        "conviction": {"is_contested": True, "takeover_eligible": False,
                       "king_is_owner": True},
    })
    row.update(over)
    return row


class PanelSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config()

    def run_pass(self, rows):
        def run_op(_conn, _config, _ledger, _op, **_kw):
            return {"status": "ok", "block_reference": FAKE_BLOCK,
                    "values": {"subnets": rows}}
        theta = "0x" + int(0.15 * 2 ** 64).to_bytes(16, "little").hex()
        return al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=fake_rpc({"0xbar": theta, "0xrank": rank_hex(2)}),
            run_op=run_op, read_maps=panel_reader(rows))

    def test_snapshot_row_per_subnet_with_share(self):
        summary = self.run_pass([rich_subnet(0, 1.0), rich_subnet(1, 0.30),
                                 rich_subnet(2, 0.10)])
        self.assertEqual(summary["panel_snapshot_rows"], 2)
        rows = self.conn.execute(
            "SELECT netuid, share, holders_count, dereg_risk_level, "
            "conviction_is_contested, king_is_owner, name "
            "FROM panel_snapshot ORDER BY netuid").fetchall()
        self.assertEqual([r[0] for r in rows], [1, 2])
        self.assertAlmostEqual(rows[0][1], 0.75)
        self.assertEqual(rows[0][2:], (1200, "high", 1, 1, "sub1"))

    def test_missing_fields_persist_null_not_zero(self):
        self.run_pass([subnet(1, 0.30)])  # bare row: no panel extras
        row = self.conn.execute(
            "SELECT holders_count, inflow, dereg_risk_level, "
            "conviction_is_contested, emission_is_enabled "
            "FROM panel_snapshot WHERE netuid = 1").fetchone()
        self.assertEqual(row, (None, None, None, None, 1))

    def test_retention_prunes_in_the_same_pass(self):
        old = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.timedelta(days=200)).isoformat()
        self.conn.execute(
            "INSERT INTO panel_snapshot (observed_at, netuid) VALUES (?, 1)",
            (old,))
        self.conn.commit()
        self.run_pass([rich_subnet(1, 0.30)])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM panel_snapshot").fetchone()[0], 1)


class PanelCheckTests(unittest.TestCase):
    """The panel is checked against the chain before any snapshot row
    (change: live-data-correctness, audit A14)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config(panel_max_lag_blocks=300)

    def run_pass(self, rows, panel_block, chain_subnets=None):
        def run_op(*_a, **_kw):
            out = {"status": "ok", "values": {"subnets": rows}}
            if panel_block is not None:
                out["block_reference"] = panel_block
            return out
        specs = chain_subnets or [(r["netuid"], r["moving_price_tao"], 0.0)
                                  for r in rows if r["netuid"]]
        theta = "0x" + int(0.15 * 2 ** 64).to_bytes(16, "little").hex()
        return al.run_gate_pass(
            self.conn, self.config, ledger=None,
            rpc=fake_rpc({"0xbar": theta, "0xrank": rank_hex(2)}),
            run_op=run_op, read_maps=maps_reader(chain_maps(specs)))

    def snapshot_rows(self):
        return self.conn.execute(
            "SELECT netuid, block_number, panel_block, share "
            "FROM panel_snapshot ORDER BY netuid").fetchall()

    def categories(self):
        return [r[0] for r in health_rows(self.conn)]

    def test_current_complete_panel_stores_both_blocks_and_chain_share(self):
        # The panel prices differ from the chain's: the share is the chain's.
        rows = [subnet(1, 0.99), subnet(2, 0.01)]
        summary = self.run_pass(rows, FAKE_BLOCK - 7,
                                chain_subnets=[(1, 0.03, 0.0),
                                               (2, 0.01, 0.0)])
        self.assertEqual(summary["panel_lag_blocks"], 7)
        got = self.snapshot_rows()
        self.assertEqual([(r[0], r[1], r[2]) for r in got],
                         [(1, FAKE_BLOCK, FAKE_BLOCK - 7),
                          (2, FAKE_BLOCK, FAKE_BLOCK - 7)])
        self.assertAlmostEqual(got[0][3], 0.75)

    def test_lagging_panel_writes_nothing(self):
        summary = self.run_pass([subnet(1, 0.3), subnet(2, 0.1)],
                                FAKE_BLOCK - 301)
        self.assertEqual(summary["panel"], "panel-lagging")
        self.assertEqual(self.snapshot_rows(), [])
        self.assertIn("panel-lagging", self.categories())

    def test_panel_without_a_block_writes_nothing(self):
        summary = self.run_pass([subnet(1, 0.3), subnet(2, 0.1)], None)
        self.assertEqual(summary["panel"], "panel-lagging")
        self.assertEqual(self.snapshot_rows(), [])

    def test_short_panel_writes_nothing(self):
        summary = self.run_pass([subnet(0, 1.0), subnet(1, 0.3)],
                                FAKE_BLOCK, chain_subnets=[
                                    (1, 0.3, 0.0), (2, 0.1, 0.0)])
        self.assertEqual(summary["panel"], "panel-short")
        self.assertEqual(self.snapshot_rows(), [])
        self.assertIn("panel-short", self.categories())

    def test_panel_check_does_not_stop_events(self):
        summary = self.run_pass([subnet(1, 0.3)], None,
                                chain_subnets=[(1, 0.3, 0.0),
                                               (2, 0.1, 0.0)])
        self.assertEqual(summary["status"], "ok")
        self.assertIn("events_recorded", summary)

    def test_snapshot_migration_is_idempotent(self):
        path = os.path.join(self.tmp.name, "old.db")
        old = sqlite3.connect(path)
        old.execute("CREATE TABLE panel_snapshot (id INTEGER PRIMARY KEY, "
                    "observed_at TEXT NOT NULL, block_number INTEGER, "
                    "netuid INTEGER NOT NULL, share REAL)")
        old.execute("INSERT INTO panel_snapshot (observed_at, netuid) "
                    "VALUES ('2026-11-01', 1)")
        old.commit()
        old.close()
        for _ in range(2):
            conn = al.open_store(path)
            cols = {r[1] for r in conn.execute(
                "PRAGMA table_info(panel_snapshot)")}
            kept = conn.execute(
                "SELECT COUNT(*) FROM panel_snapshot").fetchone()[0]
            conn.close()
        self.assertIn("panel_block", cols)
        self.assertEqual(kept, 1)


class VitalsTests(unittest.TestCase):
    """Vitals keyed on the provider data date (change:
    live-data-correctness, audit A18)."""

    TODAY = datetime.date(2026, 8, 31)        # expected date 2026-08-30

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.config = make_config()
        self.calls = []

    def vitals(self, date="2026-08-30", stats_status="ok", price_status="ok",
               fresh=True, staked=7417081.7, today=None):
        def run_op(_conn, _config, _ledger, op, **_kw):
            self.calls.append(op)
            freshness = "fresh" if fresh else "aged-upstream"
            if op == "network_stats_taoswap":
                return {"status": stats_status, "freshness_status": freshness,
                        "values": {
                    "date": date, "total_staked_tao": staked,
                    "root_stake_tao": 5385758.8,
                    "subnets_stake_tao": 2028542.6,
                    "subnets_share_pct": 27.35, "available_tao": 3830803.3,
                    "subnet_reg_cost_tao": 583.49,
                    "total_accounts": 2296264, "new_accounts_today": 862}}
            return {"status": price_status, "freshness_status": freshness,
                    "values": {"tao_usd": 198.59, "close_date": date}}
        return al.run_vitals_daily(self.conn, self.config, ledger=None,
                                   run_op=run_op, today=today or self.TODAY)

    def rows(self):
        return self.conn.execute(
            "SELECT date, total_staked_tao, subnets_share_pct, tao_usd "
            "FROM network_vitals ORDER BY date").fetchall()

    def health(self):
        return [r[0] for r in health_rows(self.conn)]

    def test_one_row_per_day(self):
        self.assertEqual(self.vitals()["status"], "ok")
        self.assertEqual(self.vitals()["status"], "current")
        self.assertEqual(self.rows(),
                         [("2026-08-30", 7417081.7, 27.35, 198.59)])

    def test_expected_date_stored_makes_no_call(self):
        self.vitals()
        self.calls.clear()
        self.assertEqual(self.vitals()["status"], "current")
        self.assertEqual(self.calls, [])

    def test_lagging_provider_is_retried_not_replaced(self):
        # 2026-08-29 already stored; the provider still serves it.
        self.vitals(date="2026-08-29", today=datetime.date(2026, 8, 30))
        result = self.vitals(date="2026-08-29", staked=1.0)
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(self.rows()[0][1], 7417081.7)    # not replaced
        # The next pass fetches again and the new date lands.
        self.assertEqual(self.vitals()["status"], "ok")
        self.assertEqual([r[0] for r in self.rows()],
                         ["2026-08-29", "2026-08-30"])

    def test_aged_response_writes_nothing_one_event_per_date(self):
        self.assertEqual(self.vitals(fresh=False)["status"], "aged")
        self.assertEqual(self.vitals(fresh=False)["status"], "aged")
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.health().count("vitals-aged"), 1)
        # A new expected date may record its own event.
        self.vitals(fresh=False, today=datetime.date(2026, 9, 1))
        self.assertEqual(self.health().count("vitals-aged"), 2)

    def test_failed_fetch_persists_nothing(self):
        result = self.vitals(price_status="live-unavailable")
        self.assertEqual(result["status"], "live-unavailable")
        self.assertEqual(self.rows(), [])
        self.assertIn("provider-failure", self.health())
        # The day is not marked current, so recovery can still write.
        self.assertEqual(self.vitals()["status"], "ok")


class ZeroShareGapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        self.gcfg = make_config()["gate_signal"]

    def side_row(self, netuid):
        return self.conn.execute(
            "SELECT side, miss_count FROM gate_sides WHERE netuid = ?",
            (netuid,)).fetchone()

    def test_zero_share_is_a_gap_not_a_crossing(self):
        al.update_gate_sides(self.conn, self.gcfg, 0.15, {1: 0.30},
                             {1: True}, 100)             # seeds above
        events = al.update_gate_sides(self.conn, self.gcfg, 0.15,
                                      {1: 0.0}, {1: True}, 101)
        self.assertEqual(events, [])
        self.assertEqual(self.side_row(1), ("above", 1))

    def test_zero_share_counts_toward_absence(self):
        al.update_gate_sides(self.conn, self.gcfg, 0.15, {1: 0.30},
                             {1: True}, 100)
        for block in (101, 102, 103):
            al.update_gate_sides(self.conn, self.gcfg, 0.15, {1: 0.0},
                                 {1: True}, block)
        self.assertIsNone(self.side_row(1))  # cleared at the threshold

    def test_zero_share_never_seeds(self):
        al.update_gate_sides(self.conn, self.gcfg, 0.15, {1: 0.0},
                             {1: True}, 100)
        self.assertIsNone(self.side_row(1))


class HoveringTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = al.open_store(os.path.join(self.tmp.name, "live.db"))
        self.addCleanup(self.conn.close)
        cfg = make_config(confirm_polls=1, hover_crossings=1,
                          hover_window_days=7)
        self.gcfg = cfg["gate_signal"]

    def cross(self, share):
        return al.update_gate_sides(self.conn, self.gcfg, 0.15, {1: share},
                                    {1: True}, 100)

    def flag(self):
        return self.conn.execute(
            "SELECT COALESCE(hovering, 0) FROM gate_sides WHERE netuid = 1"
        ).fetchone()[0]

    def annotations(self):
        return [r[0] for r in self.conn.execute(
            "SELECT hovering FROM gate_events ORDER BY id")]

    def test_flag_sets_after_threshold_and_annotates_later_crossings(self):
        self.cross(0.30)                 # seed above
        self.cross(0.05)                 # crossing 1: within threshold
        self.assertEqual(self.flag(), 0)
        self.cross(0.30)                 # crossing 2: > 1 in window, flags
        self.assertEqual(self.flag(), 1)
        events = self.cross(0.05)        # crossing 3: annotated
        self.assertTrue(events[0]["hovering"])
        self.assertEqual(self.annotations(), [0, 0, 1])

    def test_flag_clears_after_a_quiet_window(self):
        self.test_flag_sets_after_threshold_and_annotates_later_crossings()
        old = (datetime.datetime.now(datetime.timezone.utc)
               - datetime.timedelta(days=10)).isoformat()
        self.conn.execute("UPDATE gate_events SET observed_at = ?", (old,))
        self.conn.commit()
        self.cross(0.05)                 # steady side, no crossing
        self.assertEqual(self.flag(), 0)
        events = self.cross(0.30)        # next crossing: unannotated
        self.assertFalse(events[0]["hovering"])


# ---------------------------------------------------------------------------
# The gate-crossing durability guard (change: rotation-signal-gate)
# ---------------------------------------------------------------------------

class CrossingDurabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.conn = al.open_store(os.path.join(self.tmp, "live.db"))
        self.addCleanup(self.conn.close)
        self.cfg = make_config(durability_window_hours=48)

    def add(self, netuid, direction, hours_ago):
        when = (datetime.datetime.now(datetime.timezone.utc)
                - datetime.timedelta(hours=hours_ago)).isoformat()
        cursor = self.conn.execute(
            "INSERT INTO gate_events (observed_at, netuid, direction, share, "
            "theta, prev_side, block_number, eligibility) "
            "VALUES (?, ?, ?, 0.1, 0.09, 'below', 1, 'pending')",
            (when, netuid, direction))
        self.conn.commit()
        return cursor.lastrowid

    def state(self, event_id):
        return self.conn.execute(
            "SELECT eligibility FROM gate_events WHERE id = ?",
            (event_id,)).fetchone()[0]

    def test_window_elapses_to_eligible(self):
        event_id = self.add(1, "rose-above", 50)
        counts = al.resolve_crossing_eligibility(self.conn, self.cfg)
        self.assertEqual(counts["eligible"], 1)
        self.assertEqual(self.state(event_id), "eligible")

    def test_fresh_crossing_stays_pending(self):
        event_id = self.add(1, "rose-above", 1)
        al.resolve_crossing_eligibility(self.conn, self.cfg)
        self.assertEqual(self.state(event_id), "pending")

    def test_reversal_inside_the_window_blocks_both(self):
        first = self.add(1, "rose-above", 50)
        second = self.add(1, "fell-below", 40)
        al.resolve_crossing_eligibility(self.conn, self.cfg)
        self.assertEqual(self.state(first), "reversed")
        self.assertEqual(self.state(second), "reversed")

    def test_reversal_outside_the_window_does_not_block(self):
        first = self.add(1, "rose-above", 100)
        self.add(1, "fell-below", 10)
        al.resolve_crossing_eligibility(self.conn, self.cfg)
        self.assertEqual(self.state(first), "eligible")

    def test_a_second_pass_preserves_a_settled_reversal(self):
        first = self.add(1, "rose-above", 50)
        self.add(1, "fell-below", 40)
        al.resolve_crossing_eligibility(self.conn, self.cfg)
        al.resolve_crossing_eligibility(self.conn, self.cfg)
        self.assertEqual(self.state(first), "reversed")

    def test_other_netuids_do_not_reverse_each_other(self):
        first = self.add(1, "rose-above", 50)
        self.add(2, "fell-below", 40)
        al.resolve_crossing_eligibility(self.conn, self.cfg)
        self.assertEqual(self.state(first), "eligible")

    def test_pre_existing_crossings_are_eligible_after_migration(self):
        self.conn.execute(
            "INSERT INTO gate_events (observed_at, netuid, direction, share, "
            "theta, prev_side, block_number) "
            "VALUES (?, 9, 'rose-above', 0.1, 0.09, 'below', 1)",
            (datetime.datetime.now(datetime.timezone.utc).isoformat(),))
        self.conn.execute("UPDATE gate_events SET eligibility = NULL "
                          "WHERE netuid = 9")
        self.conn.commit()
        # A store from before the guard has had no migration counted.
        self.conn.execute("PRAGMA user_version=0")
        self.conn.close()
        reopened = al.open_store(os.path.join(self.tmp, "live.db"))
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.execute(
            "SELECT eligibility FROM gate_events WHERE netuid = 9"
        ).fetchone()[0], "eligible")

    def test_new_crossings_are_recorded_pending(self):
        gcfg = make_config(confirm_polls=1)["gate_signal"]
        al.update_gate_sides(self.conn, gcfg, 0.15, {1: 0.30}, {1: True}, 100)
        al.update_gate_sides(self.conn, gcfg, 0.15, {1: 0.05}, {1: True}, 101)
        self.assertEqual(self.conn.execute(
            "SELECT eligibility FROM gate_events ORDER BY id DESC LIMIT 1"
        ).fetchone()[0], "pending")

if __name__ == "__main__":
    unittest.main()
