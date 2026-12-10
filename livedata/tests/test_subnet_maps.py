"""Netuid-keyed subnet map reads (change: mining-triage): twox128 derivation
self-tested against the pinned live-verified gate keys, SCALE codecs with
their declared scales, Identity key layout, batched single-block reads, and
the empty-versus-wrong-prefix distinction.

Two of these are regressions for errors made during on-device verification on
2026-08-07. Both returned plausible wrong answers rather than failing, which
is the dangerous kind: a U96F32 read at 2^64 gave 0.0 for every subnet, and a
twox64-concat key layout gave an empty map for every netuid."""

import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_HERE))

import atlas_live as al  # noqa: E402

# Pinned against live Finney 2026-07-28, already in livedata/config.json.
PINNED = {
    "EmissionGateBar":
        "0x658faa385070e074c85bf6b568cf05557c9b0d2964cc73e7519676c3cc4d5df9",
    "EmissionBarQuantile":
        "0x658faa385070e074c85bf6b568cf0555a772007dde2ed63e0f21b5f9d7f16650",
    "EmissionGateExponent":
        "0x658faa385070e074c85bf6b568cf055588c70e8dd0cf4af3aeb977ba2eee1df4",
    "EmissionBarRank":
        "0x658faa385070e074c85bf6b568cf0555d33bd686290d014475513443305882be",
}

CONFIG = {"gate_signal": {"storage_keys": PINNED}}


def u16_hex(value):
    return "0x" + int(value).to_bytes(2, "little").hex()


def u96f32_hex(value):
    return "0x" + int(round(value * 2 ** 32)).to_bytes(16, "little").hex()


def _vec_u8(text):
    raw = text.encode("utf-8")
    count = len(raw)
    prefix = (bytes([count << 2]) if count < 64
              else ((count << 2) | 0b01).to_bytes(2, "little"))
    return prefix + raw


def identity_hex(*fields):
    """A SubnetIdentityV3 payload: consecutive Vec<u8> fields, of which only
    the first (subnet_name) is ever decoded."""
    return "0x" + b"".join(_vec_u8(f) for f in fields).hex()


def vec_u16_hex(values):
    count = len(values)
    if count < 64:
        prefix = bytes([count << 2])
    elif count < 2 ** 14:
        prefix = ((count << 2) | 0b01).to_bytes(2, "little")
    else:
        prefix = ((count << 2) | 0b10).to_bytes(4, "little")
    body = b"".join(int(v).to_bytes(2, "little") for v in values)
    return "0x" + (prefix + body).hex()


class KeyDerivation(unittest.TestCase):

    def test_reproduces_every_pinned_gate_key(self):
        """The self-test that makes derived keys trustworthy for free."""
        for item, expected in PINNED.items():
            self.assertEqual(al.storage_prefix(al.SUBTENSOR_PALLET, item),
                             expected, item)

    def test_verify_passes_against_real_config(self):
        checked = al.verify_key_derivation(CONFIG)
        self.assertEqual(set(checked), set(PINNED))

    def test_mismatch_raises_and_blocks_derived_reads(self):
        bad = {"gate_signal": {"storage_keys": {"EmissionGateBar": "0xdead"}}}
        with self.assertRaises(al.FatalLiveError):
            al.verify_key_derivation(bad)

    def test_no_pinned_keys_is_a_fault_not_a_pass(self):
        with self.assertRaises(al.FatalLiveError):
            al.verify_key_derivation({"gate_signal": {"storage_keys": {}}})

    def test_map_key_uses_identity_two_byte_tail(self):
        """REGRESSION 2026-08-07: a twox64-concat tail returned null for every
        netuid and was indistinguishable from an empty map."""
        prefix = al.storage_prefix(al.SUBTENSOR_PALLET, "MinerBurned")
        key = al.storage_key_identity_u16(al.SUBTENSOR_PALLET,
                                          "MinerBurned", 19)
        tail = bytes.fromhex(key[2:])[len(bytes.fromhex(prefix[2:])):]
        self.assertEqual(len(tail), 2)
        self.assertEqual(int.from_bytes(tail, "little"), 19)


class Codecs(unittest.TestCase):

    def test_u96f32_uses_two_to_the_32(self):
        self.assertAlmostEqual(al.decode_u96f32(u96f32_hex(0.3456)),
                               0.3456, places=9)
        self.assertAlmostEqual(al.decode_u96f32(u96f32_hex(1.0)), 1.0)

    def test_u96f32_read_at_the_wrong_scale_is_not_silently_returned(self):
        """REGRESSION 2026-08-07: decoding MinerBurned at 2^64 returned 0.0
        for every subnet, which read as a clean result."""
        payload = u96f32_hex(0.3456)
        self.assertAlmostEqual(al.decode_u96f32(payload), 0.3456, places=9)
        # The 2^64 reading of the same bytes is the bug being guarded.
        self.assertLess(al.decode_u64f64(payload), 1e-9)
        self.assertNotAlmostEqual(al.decode_u64f64(payload), 0.3456, places=6)

    def test_i96f32_decodes_positive_and_negative(self):
        # SubnetMovingPrice is I96F32 (change: live-data-correctness).
        raw = int(0.0123 * 2 ** 32)
        self.assertAlmostEqual(al.decode_i96f32(
            "0x" + raw.to_bytes(16, "little").hex()), 0.0123, places=9)
        neg = (-raw) & ((1 << 128) - 1)
        self.assertAlmostEqual(al.decode_i96f32(
            "0x" + neg.to_bytes(16, "little").hex()), -0.0123, places=9)
        self.assertAlmostEqual(al.decode_by_codec(
            "i96f32", "0x" + raw.to_bytes(16, "little").hex()), 0.0123,
            places=9)

    def test_i96f32_rejects_wrong_length(self):
        with self.assertRaises(ValueError):
            al.decode_i96f32("0x" + "00" * 8)

    def test_u96f32_rejects_wrong_length(self):
        with self.assertRaises(ValueError):
            al.decode_u96f32("0x0102")

    def test_compact_single_byte_form(self):
        self.assertEqual(al._decode_compact(bytes([4 << 2]), 0), (4, 1))

    def test_compact_two_byte_form_carries_256(self):
        payload = bytes.fromhex(vec_u16_hex([0] * 256)[2:])
        self.assertEqual(al._decode_compact(payload, 0), (256, 2))

    def test_compact_four_byte_form(self):
        raw = ((70000 << 2) | 0b10).to_bytes(4, "little")
        self.assertEqual(al._decode_compact(raw, 0), (70000, 4))

    def test_compact_rejects_truncated_payload(self):
        with self.assertRaises(ValueError):
            al._decode_compact(bytes([0b01]), 0)

    def test_vec_u16_round_trips_a_full_metagraph(self):
        values = [i % 65535 for i in range(256)]
        self.assertEqual(al.decode_vec_u16(vec_u16_hex(values)), values)

    def test_vec_u16_small_form(self):
        self.assertEqual(al.decode_vec_u16(vec_u16_hex([7, 0, 9])), [7, 0, 9])

    def test_vec_u16_rejects_length_mismatch(self):
        good = vec_u16_hex([1, 2, 3])
        with self.assertRaises(ValueError):
            al.decode_vec_u16(good[:-4])

    def test_identity_name_reads_the_leading_field_only(self):
        # subnet_name followed by a second Vec<u8> field (github_repo), which
        # must be ignored rather than concatenated.
        payload = identity_hex("Apex", "https://github.com/x/y")
        self.assertEqual(al.decode_identity_name(payload), "Apex")

    def test_identity_name_survives_a_struct_that_grows(self):
        payload = identity_hex("Apex", "a", "b", "c", "d")
        self.assertEqual(al.decode_identity_name(payload), "Apex")

    def test_identity_name_empty_is_empty_not_an_error(self):
        self.assertEqual(al.decode_identity_name(identity_hex("")), "")

    def test_identity_name_keeps_non_ascii(self):
        for name in ("hoτfloaτ", "404—GEN"):
            self.assertEqual(al.decode_identity_name(identity_hex(name)), name)

    def test_identity_logo_url_is_the_seventh_field(self):
        payload = identity_hex("Apex", "repo", "contact", "url", "discord",
                               "words", "https://example.org/logo.png", "more")
        self.assertEqual(al.decode_identity_logo_url(payload),
                         "https://example.org/logo.png")
        self.assertEqual(al.decode_by_codec("identity_logo_url", payload),
                         "https://example.org/logo.png")

    def test_identity_logo_url_survives_a_struct_that_grows(self):
        payload = identity_hex("Apex", "", "", "", "", "", "https://a.b/c",
                               "more", "newer", "newest")
        self.assertEqual(al.decode_identity_logo_url(payload), "https://a.b/c")

    def test_identity_logo_url_empty_is_empty_not_an_error(self):
        payload = identity_hex("Apex", "", "", "", "", "", "", "")
        self.assertEqual(al.decode_identity_logo_url(payload), "")

    def test_identity_logo_url_refuses_a_struct_that_ends_before_it(self):
        with self.assertRaises(ValueError):
            al.decode_identity_logo_url(identity_hex("Apex", "repo"))
        good = identity_hex("Apex", "", "", "", "", "", "https://a.b/c")
        with self.assertRaises(ValueError):
            al.decode_identity_logo_url(good[:-4])

    def test_identity_name_rejects_a_truncated_payload(self):
        good = identity_hex("Apex")
        with self.assertRaises(ValueError):
            al.decode_identity_name(good[:-4])

    def test_identity_name_does_not_raise_on_bad_utf8(self):
        """One subnet's malformed bytes must not blind the whole map read."""
        raw = bytes([2 << 2]) + bytes([0xFF, 0xFE])
        self.assertIsInstance(al.decode_identity_name("0x" + raw.hex()), str)

    def test_codec_registry_carries_the_new_codecs(self):
        self.assertAlmostEqual(
            al.decode_by_codec("u96f32", u96f32_hex(0.5)), 0.5, places=9)
        self.assertEqual(al.decode_by_codec("vec_u16", vec_u16_hex([1])), [1])
        self.assertEqual(
            al.decode_by_codec("identity_name", identity_hex("Apex")), "Apex")
        self.assertIs(al.decode_by_codec("bool", "0x01"), True)
        self.assertIs(al.decode_by_codec("bool", "0x00"), False)

    def test_bool_map_codec_rejects_neither_encoding(self):
        with self.assertRaises(ValueError):
            al.decode_by_codec("bool", "0x02")

    def test_identity_map_is_read_at_the_same_block_as_the_rest(self):
        self.assertEqual(al.SUBNET_MAP_ITEMS["SubnetIdentitiesV3"],
                         "identity_name")


class KeyLayout(unittest.TestCase):
    """REGRESSION 2026-08-12: SubnetIdentitiesV3 is Blake2_128Concat while
    every other map read on the same pallet is Identity. Assuming one hasher
    per pallet fail-closed the entire chain read, which cost the board a
    pass."""

    def test_identity_tail_is_the_bare_netuid(self):
        self.assertEqual(al._netuid_from_tail((19).to_bytes(2, "little")), 19)

    def test_blake2_concat_tail_is_recovered(self):
        key = al.storage_key_blake2_concat_u16(
            al.SUBTENSOR_PALLET, "SubnetIdentitiesV3", 44)
        prefix = al.storage_prefix(al.SUBTENSOR_PALLET, "SubnetIdentitiesV3")
        tail = bytes.fromhex(key[len(prefix):])
        self.assertEqual(len(tail), 18)
        self.assertEqual(al._netuid_from_tail(tail), 44)

    def test_twox64_concat_tail_is_recovered(self):
        raw = (7).to_bytes(2, "little")
        tail = al.xxh64(raw, 0).to_bytes(8, "little") + raw
        self.assertEqual(al._netuid_from_tail(tail), 7)

    def test_a_tail_of_the_right_length_but_wrong_hash_is_rejected(self):
        raw = (7).to_bytes(2, "little")
        with self.assertRaises(al.FatalLiveError):
            al._netuid_from_tail(b"\x00" * 16 + raw)

    def test_an_unrecognised_tail_length_is_rejected(self):
        with self.assertRaises(al.FatalLiveError):
            al._netuid_from_tail(b"\x01" * 7)

    def test_concat_map_enumerates_and_decodes_end_to_end(self):
        rpc = FakeChain(tables())
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"], out.get("error"))
        self.assertEqual(out["values"]["SubnetIdentitiesV3"][1], "Apex")


# The hasher is a property of the item, not of the pallet: the mining maps
# are Identity while SubnetIdentitiesV3 is Blake2_128Concat and the
# mechanism maps are Twox64Concat. The fake serves each in its declared
# layout, because serving them all as Identity is exactly the assumption
# that broke the live read on 2026-08-12.
def _key_for(item, netuid):
    return al.storage_key(al._ITEM_PALLET[item], item,
                          int(netuid).to_bytes(2, "little"))


def bool_hex(value):
    return "0x01" if value else "0x00"


class FakeChain:
    """Stub RPC serving derived keys, so the tests exercise the real
    derivation rather than a hand-written key table."""

    def __init__(self, tables, block="0xabc", number=8789861,
                 fail_method=None, drop_query_item=None, points=None,
                 fail_after=None):
        self.tables = tables
        self.block = block
        self.number = number
        self.fail_method = fail_method
        self.drop_query_item = drop_query_item
        # Point-read entries served by full key: {key: payload}.
        self.points = points or {}
        # Fail `fail_method` only after this many successful calls to it.
        self.fail_after = fail_after
        self.calls = []

    def __call__(self, method, params):
        self.calls.append(method)
        if method == self.fail_method and (
                self.fail_after is None
                or self.calls.count(method) > self.fail_after):
            return {"ok": False, "error": "stubbed %s failure" % method}
        if method == "chain_getFinalizedHead":
            return {"ok": True, "result": self.block}
        if method == "chain_getHeader":
            return {"ok": True, "result": {"number": hex(self.number)}}
        if method == "state_getKeysPaged":
            prefix = params[0]
            keys = []
            for item, rows in self.tables.items():
                item_prefix = al.storage_prefix(al._ITEM_PALLET[item], item)
                if item_prefix != prefix:
                    continue
                for netuid in sorted(rows):
                    keys.append(_key_for(item, netuid))
            return {"ok": True, "result": keys}
        if method == "state_queryStorageAt":
            wanted = set(params[0])
            changes = []
            for item, rows in self.tables.items():
                if item == self.drop_query_item:
                    continue
                for netuid, payload in rows.items():
                    key = _key_for(item, netuid)
                    if key in wanted:
                        changes.append([key, payload])
            for key in wanted:
                if key in self.points:
                    changes.append([key, self.points[key]])
            return {"ok": True,
                    "result": [{"block": self.block, "changes": changes}]}
        return {"ok": False, "error": "unexpected method %s" % method}


def u64_hex(value):
    return "0x" + int(value).to_bytes(8, "little").hex()


def tables(burn=None, network_n=None, incentive=None, collateral=None,
           identity=None, emission=None, extra=None):
    base = {
        # Written for every live subnet; an empty batch fails the item.
        "SubnetAlphaOutEmission": {1: u64_hex(10 ** 9), 8: u64_hex(10 ** 9)},
        "SubnetTAO": {1: u64_hex(25_000 * 10 ** 9),
                      8: u64_hex(9_000 * 10 ** 9)},
        "SubnetAlphaIn": {1: u64_hex(3_000_000 * 10 ** 9),
                          8: u64_hex(1_000_000 * 10 ** 9)},
    }
    base.update(extra or {})
    return dict(base, **{
        "MinerBurned": burn if burn is not None else {
            1: u96f32_hex(0.3456), 8: u96f32_hex(0.0)},
        "SubnetworkN": network_n if network_n is not None else {
            1: u16_hex(256), 8: u16_hex(256)},
        "Incentive": incentive if incentive is not None else {
            1: vec_u16_hex([100, 0, 50, 0]), 8: vec_u16_hex([1, 2])},
        "CollateralLockShare": collateral if collateral is not None else {},
        "SubnetIdentitiesV3": identity if identity is not None else {
            1: identity_hex("Apex", "https://github.com/macrocosm-os/apex"),
            8: identity_hex("deprecated", "")},
        "SubnetEmissionEnabled": emission if emission is not None else {
            1: bool_hex(True), 8: bool_hex(True)},
    })


class ReadSubnetMaps(unittest.TestCase):

    def test_single_block_read_decodes_every_item(self):
        rpc = FakeChain(tables())
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"])
        self.assertEqual(out["block_hash"], "0xabc")
        self.assertEqual(out["block_number"], 8789861)
        self.assertAlmostEqual(out["values"]["MinerBurned"][1], 0.3456,
                               places=6)
        self.assertEqual(out["values"]["SubnetworkN"][1], 256)
        self.assertEqual(out["values"]["Incentive"][(1, 0)], [100, 0, 50, 0])
        self.assertEqual(out["values"]["SubnetIdentitiesV3"][1], "Apex")
        self.assertEqual(out["values"]["SubnetIdentitiesV3"][8], "deprecated")
        self.assertIs(out["values"]["SubnetEmissionEnabled"][1], True)
        self.assertIs(out["values"]["SubnetEmissionEnabled"][8], True)
        self.assertEqual(out.get("failed_items"), {})

    def test_every_value_shares_one_block(self):
        rpc = FakeChain(tables())
        al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertEqual(rpc.calls.count("chain_getFinalizedHead"), 1)
        self.assertNotIn("state_getStorage", rpc.calls)

    def test_batched_not_one_call_per_key(self):
        rpc = FakeChain(tables())
        al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertLessEqual(rpc.calls.count("state_queryStorageAt"), 2)

    def test_dormant_map_is_reported_empty_not_failed(self):
        rpc = FakeChain(tables())
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"])
        self.assertIn("CollateralLockShare", out["empty_items"])
        self.assertEqual(out["values"]["CollateralLockShare"], {})

    def test_empty_control_map_invalidates_the_whole_read(self):
        """An empty control is the signature of a wrong prefix, not of an
        empty chain, so it must not be reported as data."""
        rpc = FakeChain(tables(burn={}))
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertFalse(out["ok"])
        self.assertIn("control map", out["error"])

    def test_unexpected_key_layout_fails_closed(self):
        rpc = FakeChain(tables())
        real = rpc.__call__

        def bad(method, params):
            out = real(method, params)
            if method == "state_getKeysPaged" and out.get("result"):
                out["result"] = [k + "00" * 8 for k in out["result"]]
            return out

        out = al.read_subnet_maps(CONFIG, rpc=bad)
        self.assertFalse(out["ok"])
        # Padding an Identity key to concat width makes it a concat candidate
        # whose hash cannot match, so it is refused on the hash rather than
        # on the length. Either way the read fails closed.
        self.assertIn("layout", out["error"])

    def test_one_bad_payload_does_not_lose_the_others(self):
        broken = {1: u96f32_hex(0.5), 8: "0xdeadbeef", 19: u96f32_hex(0.1)}
        rpc = FakeChain(tables(burn=broken))
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"])
        self.assertIn(1, out["values"]["MinerBurned"])
        self.assertIn(19, out["values"]["MinerBurned"])
        self.assertNotIn(8, out["values"]["MinerBurned"])
        self.assertIn(8, out["failures"]["MinerBurned"])

    def test_head_failure_fails_closed(self):
        rpc = FakeChain(tables(), fail_method="chain_getFinalizedHead")
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertFalse(out["ok"])

    def test_batched_read_failure_fails_closed(self):
        rpc = FakeChain(tables(), fail_method="state_queryStorageAt")
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertFalse(out["ok"])

    def test_derivation_fault_blocks_before_any_network_call(self):
        # Returned as a failed read (and audited), never raised past the
        # caller (change: mining-board-accuracy).
        rpc = FakeChain(tables())
        bad = {"gate_signal": {"storage_keys": {"EmissionGateBar": "0xno"}}}
        out = al.read_subnet_maps(bad, rpc=rpc)
        self.assertFalse(out["ok"])
        self.assertIn("self-test", out["error"])
        self.assertEqual(rpc.calls, [])

    def test_absent_switch_entry_is_missing_not_failed(self):
        """A subnet with no SubnetEmissionEnabled key is off-by-default at
        the watch layer; the map read itself just omits it."""
        rpc = FakeChain(tables(emission={1: bool_hex(True)}))
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"])
        self.assertIs(out["values"]["SubnetEmissionEnabled"][1], True)
        self.assertNotIn(8, out["values"]["SubnetEmissionEnabled"])
        self.assertNotIn("SubnetEmissionEnabled", out.get("failures") or {})
        self.assertEqual(out.get("failed_items"), {})

    def test_empty_switch_batch_fails_the_item_not_the_read(self):
        rpc = FakeChain(tables(emission={}))
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"])
        self.assertIn("SubnetEmissionEnabled", out["empty_items"])
        self.assertEqual(out["failed_items"]["SubnetEmissionEnabled"],
                         "empty batch")
        self.assertEqual(out["values"]["SubnetEmissionEnabled"], {})
        self.assertIn(1, out["values"]["MinerBurned"])
        self.assertIn(1, out["values"]["SubnetworkN"])

    def test_short_switch_batch_fails_the_item_not_the_read(self):
        rpc = FakeChain(tables(), drop_query_item="SubnetEmissionEnabled")
        out = al.read_subnet_maps(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"])
        self.assertEqual(out["failed_items"]["SubnetEmissionEnabled"],
                         "short batch")
        self.assertEqual(out["values"]["SubnetEmissionEnabled"], {})
        self.assertIn(1, out["values"]["MinerBurned"])
        self.assertIn("CollateralLockShare", out["empty_items"])


if __name__ == "__main__":
    unittest.main()


class DenseCoverage(unittest.TestCase):
    """Dense per-subnet maps (change: live-data-correctness, audit A13): a
    registered subnet with no key is a failed read, never the default."""

    def read(self, items, **table_extra):
        rpc = FakeChain(tables(extra=table_extra))
        return al.read_subnet_maps(CONFIG, items=items, rpc=rpc)

    def test_coverage_table_is_pinned(self):
        # Measured at spec 486, block 9430798. A change here is deliberate.
        self.assertEqual(al.SUBNET_MAP_COVERAGE, {
            "SubnetworkN": "all", "Burn": "all", "ImmunityPeriod": "all",
            "MaxAllowedUids": "all", "NetworkRegistrationAllowed": "all",
            "SubnetTAO": "all", "SubnetAlphaIn": "all",
            "SubnetAlphaOut": "all", "SubnetOwner": "non-root",
            "SubnetOwnerHotkey": "non-root", "MinerBurned": "non-root",
            "SwapBalancer": "non-root",
            # Spec 498, block 9673055 (change: subnet-screener).
            "SubnetMechanism": "all"})
        for item in al.SUBNET_MAP_COVERAGE:
            self.assertIn((al.SUBTENSOR_PALLET, item) if item != "SwapBalancer"
                          else ("Swap", item), al._DECLARED_READS, item)

    def test_missing_owner_key_is_a_per_netuid_failure(self):
        out = self.read({"SubnetOwner": "account_id"},
                        SubnetOwner={1: "0x" + "11" * 32})
        self.assertTrue(out["ok"])
        self.assertEqual(out["failures"]["SubnetOwner"],
                         {8: al.DENSE_MISSING})
        self.assertNotIn(8, out["values"]["SubnetOwner"])

    def test_truncated_key_list_is_caught(self):
        # The enumeration returns one Burn key for two registered subnets:
        # `requested` drops with it, so only the universe can catch it.
        out = self.read({"Burn": "u64"}, Burn={1: u64_hex(10 ** 9)})
        self.assertEqual(out["failed_items"], {})
        self.assertEqual(out["failures"]["Burn"], {8: al.DENSE_MISSING})

    def test_root_is_not_expected_in_a_non_root_map(self):
        out = al.read_subnet_maps(CONFIG, items={"SubnetOwner": "account_id"},
                                  rpc=FakeChain(tables(
                                      network_n={0: u16_hex(64),
                                                 1: u16_hex(256)},
                                      extra={"SubnetOwner": {
                                          1: "0x" + "11" * 32}})))
        self.assertNotIn("SubnetOwner", out["failures"])

    def test_sparse_item_absence_stays_unset(self):
        out = self.read({"SubnetIdentitiesV3": "identity_name"})
        out2 = al.read_subnet_maps(
            CONFIG, items={"SubnetIdentitiesV3": "identity_name"},
            rpc=FakeChain(tables(identity={1: identity_hex("Apex", "")})))
        self.assertNotIn("SubnetIdentitiesV3", out["failures"])
        self.assertNotIn("SubnetIdentitiesV3", out2["failures"])
        self.assertNotIn(8, out2["values"]["SubnetIdentitiesV3"])

    def test_short_query_fails_any_item(self):
        # MinerBurned is not in the fail-empty set; a query that answers
        # fewer keys than were enumerated still fails it.
        rpc = FakeChain(tables(), drop_query_item="MinerBurned")
        out = al.read_subnet_maps(CONFIG, items={"MinerBurned": "u96f32",
                                                 "SubnetworkN": "u16"},
                                  rpc=rpc)
        self.assertEqual(out["failed_items"]["MinerBurned"], "short batch")
        self.assertEqual(out["values"]["MinerBurned"], {})

    def test_empty_universe_fails_a_dense_read(self):
        rpc = FakeChain(tables(network_n={}))
        out = al.read_subnet_maps(CONFIG, items={"Burn": "u64"}, rpc=rpc)
        self.assertFalse(out["ok"])


class ScreenerMaps(unittest.TestCase):
    """The screener's chain maps (change: subnet-screener): every item is
    read at one block, and the maps that hold a key for every subnet fail
    a subnet whose key is missing."""

    def read(self, **kw):
        from test_screener import BLOCK, chain_tables
        rpc = FakeChain(chain_tables(**kw), number=BLOCK)
        return rpc, al.read_subnet_maps(CONFIG, dict(al.SCREENER_MAP_ITEMS),
                                        rpc=rpc)

    def test_every_item_is_read_at_one_block(self):
        rpc, out = self.read()
        self.assertTrue(out["ok"])
        self.assertEqual(rpc.calls.count("chain_getFinalizedHead"), 1)
        self.assertNotIn("state_getStorage", rpc.calls)
        self.assertEqual((out["failures"], out["failed_items"]), ({}, {}))
        for item in al.SCREENER_MAP_ITEMS:
            self.assertEqual(sorted(n for n in out["values"][item] if n),
                             [1, 2], item)
        # AlphaBurned is in another pallet, behind a Twox64Concat key.
        self.assertEqual(al._ITEM_PALLET["AlphaBurned"], "AlphaAssets")
        self.assertEqual(out["values"]["AlphaBurned"][2], 7 * 10 ** 9)
        self.assertEqual(out["values"]["SubnetMechanism"][0], 1)

    def test_a_missing_dense_key_fails_that_subnet(self):
        dense = ("SubnetTAO", "SubnetAlphaIn", "SubnetAlphaOut",
                 "NetworkRegistrationAllowed", "SubnetMechanism",
                 "SubnetOwner", "MinerBurned", "SwapBalancer")
        for item in dense:
            self.assertIn(item, al.SUBNET_MAP_COVERAGE)
        _, out = self.read(unset={(item, 2) for item in dense})
        for item in dense:
            self.assertEqual(out["failures"][item], {2: al.DENSE_MISSING},
                             item)
            self.assertNotIn(2, out["values"][item])

    def test_a_missing_sparse_key_is_unset_not_failed(self):
        _, out = self.read(unset={("AlphaBurned", 2),
                                  ("SubnetProtocolAlpha", 2),
                                  ("TransferToggle", 2)})
        self.assertEqual(out["failures"], {})
        self.assertNotIn(2, out["values"]["AlphaBurned"])


class ReadRegistrationBlocks(unittest.TestCase):
    """`NetworkRegisteredAt` per netuid (change: signal-statistics-ties): the
    occupant key that keeps a reused netuid from joining two subnets'
    prices into one series."""

    def reg_tables(self, rows):
        return {"NetworkRegisteredAt": {n: u64_hex(b) for n, b in
                                        rows.items()}}

    def test_decodes_every_netuid_at_one_block(self):
        rpc = FakeChain(self.reg_tables({82: 9155260, 4: 1411451}))
        out = al.read_registration_blocks(CONFIG, rpc=rpc)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["values"], {82: 9155260, 4: 1411451})
        self.assertEqual(out["block_number"], 8789861)
        self.assertEqual(out["default_block"], 0)

    def test_empty_map_fails_closed(self):
        out = al.read_registration_blocks(
            CONFIG, rpc=FakeChain({"NetworkRegisteredAt": {}}))
        self.assertFalse(out["ok"])
        self.assertIn("NetworkRegisteredAt", out["error"])

    def test_short_batch_fails_closed(self):
        rpc = FakeChain(self.reg_tables({82: 1, 4: 2}),
                        drop_query_item="NetworkRegisteredAt")
        out = al.read_registration_blocks(CONFIG, rpc=rpc)
        self.assertFalse(out["ok"])

    def test_rpc_failure_fails_closed(self):
        rpc = FakeChain(self.reg_tables({82: 1}),
                        fail_method="state_queryStorageAt")
        self.assertFalse(al.read_registration_blocks(CONFIG, rpc=rpc)["ok"])

    def test_undecodable_value_fails_closed(self):
        rpc = FakeChain({"NetworkRegisteredAt": {82: "0x0102"}})
        self.assertFalse(al.read_registration_blocks(CONFIG, rpc=rpc)["ok"])
