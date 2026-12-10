"""Chain storage keys and SCALE values: the declared reads, key derivation
(xxHash, twox128, blake2) and the decoders. Pure: no network, no store.

Split out of atlas_live.py unchanged (change: split-large-modules).
`atlas_live` imports every name back; import from there."""

from __future__ import annotations

import collections
import hashlib
from typing import Any, Dict, List, Optional, Tuple

from atlas_live_base import (
    FatalLiveError,
)

def _payload_bytes(hex_payload: str) -> bytes:
    if not isinstance(hex_payload, str) or not hex_payload.startswith("0x"):
        raise ValueError("not a 0x hex payload")
    return bytes.fromhex(hex_payload[2:])


def decode_u64f64(hex_payload: str) -> float:
    """Decode a SCALE U64F64 storage payload (16 bytes little-endian,
    value = raw / 2^64). Raises ValueError on any malformed input."""
    data = _payload_bytes(hex_payload)
    if len(data) != 16:
        raise ValueError("expected 16 bytes, got %d" % len(data))
    return int.from_bytes(data, "little") / float(2 ** 64)


def decode_u16(hex_payload: str) -> int:
    """Decode a SCALE u16 storage payload (2 bytes little-endian).
    Raises ValueError on any malformed input. Deliberately NOT
    interchangeable with decode_u64f64: a fixed-point payload is 16 bytes
    and fails the length check loudly rather than decoding to nonsense."""
    data = _payload_bytes(hex_payload)
    if len(data) != 2:
        raise ValueError("expected 2 bytes, got %d" % len(data))
    return int.from_bytes(data, "little")


def decode_bool(hex_payload: str) -> bool:
    """Decode a SCALE bool storage payload (1 byte, 0x00 or 0x01).
    A correct-length byte that is neither encoding is rejected — length
    checking alone would pass it."""
    data = _payload_bytes(hex_payload)
    if len(data) != 1:
        raise ValueError("expected 1 byte, got %d" % len(data))
    if data[0] not in (0, 1):
        raise ValueError("not a SCALE bool: 0x%02x" % data[0])
    return data[0] == 1


# Codec is a property of the storage item, never inferred from the payload:
# a length-based guess is unambiguous today and silently wrong for the first
# item that shares a length with another codec.
_CODECS = {"u64f64": decode_u64f64, "u16": decode_u16, "bool": decode_bool}


def decode_by_codec(codec: str, hex_payload: str) -> Any:
    """Decode a storage payload with the item's declared codec."""
    decoder = _CODECS.get(codec)
    if decoder is None:
        raise ValueError("unknown codec %r" % codec)
    return decoder(hex_payload)


# ---------------------------------------------------------------------------
# Storage-key derivation (change: mining-triage)
#
# The gate poll reads plain items on PINNED keys. A netuid-keyed map cannot be
# pinned per subnet at 129 subnets x 4 items, so the prefix is derived. That
# needs twox128, which needs xxh64, which is not installed on the device — so
# it is implemented here and SELF-TESTED against the three gate keys that were
# verified against live Finney on 2026-07-28. A derivation that reproduces all
# three is correct; one that does not must block every derived read, because a
# wrong prefix returns an empty key set that is indistinguishable from a map
# that is genuinely empty.
# ---------------------------------------------------------------------------

SUBTENSOR_PALLET = "SubtensorModule"

_XXH_M = (1 << 64) - 1
_XXH_P1 = 11400714785074694791
_XXH_P2 = 14029467366897019727
_XXH_P3 = 1609587929392839161
_XXH_P4 = 9650029242287828579
_XXH_P5 = 2870177450012600261


def _xxh_rotl(value: int, bits: int) -> int:
    return ((value << bits) | (value >> (64 - bits))) & _XXH_M


def _xxh_round(acc: int, chunk: int) -> int:
    acc = (acc + chunk * _XXH_P2) & _XXH_M
    return (_xxh_rotl(acc, 31) * _XXH_P1) & _XXH_M


def _xxh_merge(acc: int, value: int) -> int:
    acc ^= _xxh_round(0, value)
    return (acc * _XXH_P1 + _XXH_P4) & _XXH_M


def xxh64(data: bytes, seed: int = 0) -> int:
    """XXH64 over `data`. Substrate's twox hashers are built from this."""
    length = len(data)
    index = 0
    if length >= 32:
        v1 = (seed + _XXH_P1 + _XXH_P2) & _XXH_M
        v2 = (seed + _XXH_P2) & _XXH_M
        v3 = seed & _XXH_M
        v4 = (seed - _XXH_P1) & _XXH_M
        while index + 32 <= length:
            v1 = _xxh_round(v1, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
            v2 = _xxh_round(v2, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
            v3 = _xxh_round(v3, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
            v4 = _xxh_round(v4, int.from_bytes(data[index:index + 8],
                                               "little"))
            index += 8
        acc = (_xxh_rotl(v1, 1) + _xxh_rotl(v2, 7)
               + _xxh_rotl(v3, 12) + _xxh_rotl(v4, 18)) & _XXH_M
        for value in (v1, v2, v3, v4):
            acc = _xxh_merge(acc, value)
    else:
        acc = (seed + _XXH_P5) & _XXH_M

    acc = (acc + length) & _XXH_M
    while index + 8 <= length:
        acc ^= _xxh_round(0, int.from_bytes(data[index:index + 8], "little"))
        acc = (_xxh_rotl(acc, 27) * _XXH_P1 + _XXH_P4) & _XXH_M
        index += 8
    if index + 4 <= length:
        acc ^= (int.from_bytes(data[index:index + 4], "little")
                * _XXH_P1) & _XXH_M
        acc = (_xxh_rotl(acc, 23) * _XXH_P2 + _XXH_P3) & _XXH_M
        index += 4
    while index < length:
        acc ^= (data[index] * _XXH_P5) & _XXH_M
        acc = (_xxh_rotl(acc, 11) * _XXH_P1) & _XXH_M
        index += 1

    acc ^= acc >> 33
    acc = (acc * _XXH_P2) & _XXH_M
    acc ^= acc >> 29
    acc = (acc * _XXH_P3) & _XXH_M
    acc ^= acc >> 32
    return acc


def twox128(name: str) -> bytes:
    """Substrate twox128: xxh64 at seeds 0 and 1, each little-endian."""
    raw = name.encode("utf-8")
    return (xxh64(raw, 0).to_bytes(8, "little")
            + xxh64(raw, 1).to_bytes(8, "little"))


# Every storage item Atlas reads (change: runtime-upgrade-pipeline). The
# probe (atlas_probe.py) checks each entry against live runtime metadata, so
# a renamed or removed item fails loudly instead of reading as a default.
# Value types are the metadata names that scale_meta.type_name resolves:
# FixedU128<U64> is U64F64 and FixedU128<U32> is U96F32.
ChainRead = collections.namedtuple("ChainRead",
                                   "pallet item hashers value_type")

CHAIN_READS: Tuple[ChainRead, ...] = tuple(
    ChainRead(SUBTENSOR_PALLET, item, hashers, value_type)
    for item, hashers, value_type in (
        ("EmissionGateBar", (), "FixedU128<U64>"),
        ("EmissionBarQuantile", (), "FixedU128<U64>"),
        ("EmissionGateExponent", (), "FixedU128<U64>"),
        ("EmissionBarRank", (), "u16"),
        ("BasketConcentrationCap", (), "u16"),
        ("BasketTradingEnabled", (), "bool"),
        ("BasketClaimRowDustCapTao", (), "u64"),
        ("BasketClaimRowDustBps", (), "u16"),
        ("BasketClaimSliceDustTao", (), "u64"),
        # Subnet registration rules (change: registration-knob-watch).
        # Root changed the first two on 2026-10-14 with no runtime upgrade.
        ("NetworkImmunityPeriod", (), "u64"),
        ("NetworkLockReductionInterval", (), "u64"),
        ("NetworkRateLimit", (), "u64"),
        # Root raised it 128 -> 160 on 2026-11-23 with no runtime upgrade.
        ("SubnetLimit", (), "u16"),
        # Plain values the corpus states as live (audit WP13): conviction
        # rates, childkey rules and the commit-reveal version. Types and
        # defaults confirmed against live metadata at spec 486, block
        # 9434728.
        ("MaturityRate", (), "u64"),
        ("UnlockRate", (), "u64"),
        ("StakeThreshold", (), "u64"),
        ("PendingChildKeyCooldown", (), "u64"),
        ("MaxChildkeyTake", (), "PerU16"),
        ("MinChildkeyTake", (), "PerU16"),
        ("TxChildkeyTakeRateLimit", (), "u64"),
        ("CKBurn", (), "u64"),
        ("CommitRevealWeightsVersion", (), "u16"),
        ("SubnetworkN", ("identity",), "u16"),
        ("Incentive", ("identity",), "Vec<PerU16>"),
        ("MinerBurned", ("identity",), "FixedU128<U32>"),
        ("CollateralLockShare", ("identity",), "u16"),
        ("SubnetIdentitiesV3", ("blake2_128concat",), "SubnetIdentityV3"),
        ("SubnetEmissionEnabled", ("identity",), "bool"),
        # Mining screen chain snapshot (change: mining-board-accuracy).
        # Hashers and value types confirmed against live metadata at spec
        # 470, block 9142816. Balances are raw u64 in rao (1e9 per unit).
        ("SubnetAlphaOutEmission", ("identity",), "AlphaBalance"),
        ("SubnetOwnerCut", (), "u16"),
        ("OwnerCutEnabled", ("identity",), "bool"),
        ("MechanismCountCurrent", ("twox64concat",), "MechId"),
        ("MechanismEmissionSplit", ("twox64concat",), "Vec<u16>"),
        ("SubnetOwner", ("identity",), "AccountId32"),
        ("SubnetOwnerHotkey", ("identity",), "AccountId32"),
        ("OwnedHotkeys", ("blake2_128concat",), "Vec<AccountId32>"),
        ("Uids", ("identity", "blake2_128concat"), "u16"),
        ("SubnetTAO", ("identity",), "TaoBalance"),
        ("SubnetAlphaIn", ("identity",), "AlphaBalance"),
        ("SubnetAlphaOut", ("identity",), "AlphaBalance"),
        ("SubnetProtocolAlpha", ("identity",), "AlphaBalance"),
        ("Burn", ("identity",), "TaoBalance"),
        ("ImmunityPeriod", ("identity",), "u16"),
        ("MaxAllowedUids", ("identity",), "u16"),
        # Subnet hyperparameters for live_hyperparams (change:
        # livedata-metagraphed-gaps). Declarations read from the subtensor
        # source at spec 487, unchanged since 486.
        ("Tempo", ("identity",), "u16"),
        ("Kappa", ("identity",), "u16"),
        ("Rho", ("identity",), "u16"),
        ("MinAllowedWeights", ("identity",), "u16"),
        ("MaxWeightsLimit", ("identity",), "u16"),
        ("WeightsSetRateLimit", ("identity",), "u64"),
        ("ActivityCutoff", ("identity",), "u16"),
        ("AdjustmentInterval", ("identity",), "u16"),
        ("AdjustmentAlpha", ("identity",), "u64"),
        ("MinBurn", ("identity",), "TaoBalance"),
        ("MaxBurn", ("identity",), "TaoBalance"),
        ("MinDifficulty", ("identity",), "u64"),
        ("MaxDifficulty", ("identity",), "u64"),
        ("Difficulty", ("identity",), "u64"),
        ("BondsMovingAverage", ("identity",), "u64"),
        ("BondsPenalty", ("identity",), "u16"),
        ("CommitRevealWeightsEnabled", ("identity",), "bool"),
        ("RevealPeriodEpochs", ("twox64concat",), "u64"),
        ("LiquidAlphaOn", ("blake2_128concat",), "bool"),
        ("Yuma3On", ("blake2_128concat",), "bool"),
        ("WeightsVersionKey", ("identity",), "u64"),
        ("MaxAllowedValidators", ("identity",), "u16"),
        ("TargetRegistrationsPerInterval", ("identity",), "u16"),
        ("NetworkRegistrationAllowed", ("identity",), "bool"),
        ("NetworkPowRegistrationAllowed", ("identity",), "bool"),
        ("ServingRateLimit", ("identity",), "u64"),
        ("TransferToggle", ("identity",), "bool"),
        ("AlphaSigmoidSteepness", ("identity",), "i16"),
        ("MinAllowedUids", ("identity",), "u16"),
        # Miner-activity and consensus context for the mining screen
        # (change: mining-economics-model). Hashers, value types and
        # defaults read from live metadata at spec 486, block 9423151.
        ("SubnetEpochConsensus", ("identity",), "EpochConsensus"),
        ("NullPruningTarget", ("identity",), "u16"),
        ("ValidatorPermit", ("identity",), "Vec<bool>"),
        ("LastUpdate", ("identity",), "Vec<u64>"),
        ("Weights", ("identity", "identity"), "Vec<(u16, u16)>"),
        ("BlockAtRegistration", ("identity", "identity"), "u64"),
        ("Axons", ("identity", "blake2_128concat"), "AxonInfo"),
        # Registration block per netuid, the occupant key for signal price
        # vectors (change: signal-statistics-ties). Identity hasher, u64,
        # ValueQuery default 0; read from live metadata at spec 486, block
        # 9423920. Netuid 0 (root) has no entry and reads as block 0.
        ("NetworkRegisteredAt", ("identity",), "u64"),
        # Gate demand-share inputs and the chain's emit-to filters (change:
        # live-data-correctness), per subtensor v486 get_subnets_to_emit_to
        # and get_shares. Identity hasher; value types and defaults read
        # from live metadata at spec 486, block 9430842. An unset moving
        # price is zero; an unset subtoken flag is false; the first-emission
        # block is only checked for presence.
        ("SubnetMovingPrice", ("identity",), "FixedI128<U32>"),
        ("FirstEmissionBlockNumber", ("identity",), "u64"),
        ("SubtokenEnabled", ("identity",), "bool"),
        # Screener inputs (change: subnet-screener). Hashers, value types
        # and defaults read from live metadata at spec 498, block 9673049.
        # A subnet with mechanism 0 counts as price 1 in the root regime
        # sum; the refund block decides the dissolution divisor.
        ("SubnetMechanism", ("identity",), "u16"),
        ("TaoInRefundDeploymentBlock", (), "u64"),
    )) + (
        # Balancer is a struct with one Perquintill field, the quote weight.
        ChainRead("Swap", "SwapBalancer", ("twox64concat",), "Balancer"),
        # Burned alpha per subnet, in rao (change: subnet-screener).
        ChainRead("AlphaAssets", "AlphaBurned", ("twox64concat",),
                  "AlphaBalance"),
    )

# The runtime default of every chain read whose unset value Atlas
# substitutes (change: upgrade-sandbox-scope), as SCALE bytes in hex, read
# from live metadata at spec 486, finalized block 9421838. The probe checks
# each against the live metadata default, so a runtime that moves a default
# fails loudly. Every code constant and configured default for these items
# must equal this table (livedata/tests/test_chain_reads.py).
EXPECTED_DEFAULTS: Dict[Tuple[str, str], str] = {
    (SUBTENSOR_PALLET, "EmissionBarQuantile"):
        "00285c8fc2f5289c0000000000000000",  # 0.61, U64F64
    (SUBTENSOR_PALLET, "EmissionGateExponent"):
        "00000000000000000300000000000000",  # 3.0, U64F64
    (SUBTENSOR_PALLET, "EmissionBarRank"): "2000",  # 32
    (SUBTENSOR_PALLET, "BasketConcentrationCap"): "0010",  # 4096
    (SUBTENSOR_PALLET, "BasketTradingEnabled"): "00",  # false
    (SUBTENSOR_PALLET, "NetworkImmunityPeriod"): "80c6130000000000",
    (SUBTENSOR_PALLET, "NetworkLockReductionInterval"): "c089010000000000",
    (SUBTENSOR_PALLET, "NetworkRateLimit"): "201c000000000000",  # 7200
    (SUBTENSOR_PALLET, "SubnetLimit"): "8000",  # 128
    (SUBTENSOR_PALLET, "MaturityRate"): "d2430e0000000000",  # 934866
    (SUBTENSOR_PALLET, "UnlockRate"): "d2430e0000000000",  # 934866
    (SUBTENSOR_PALLET, "StakeThreshold"): "0000000000000000",  # 0
    (SUBTENSOR_PALLET, "PendingChildKeyCooldown"): "201c000000000000",  # 7200
    (SUBTENSOR_PALLET, "MaxChildkeyTake"): "142e",  # 11796 (18%)
    (SUBTENSOR_PALLET, "MinChildkeyTake"): "0000",  # 0
    (SUBTENSOR_PALLET, "TxChildkeyTakeRateLimit"): "c04b030000000000",  # 216000
    (SUBTENSOR_PALLET, "CKBurn"): "0000000000000000",  # 0
    (SUBTENSOR_PALLET, "CommitRevealWeightsVersion"): "0400",  # 4
    (SUBTENSOR_PALLET, "CollateralLockShare"): "0000",  # 0
    (SUBTENSOR_PALLET, "SubnetEmissionEnabled"): "01",  # true
    (SUBTENSOR_PALLET, "SubnetOwnerCut"): "142e",  # 11796
    (SUBTENSOR_PALLET, "SubnetOwner"): "00" * 32,  # the all-zero account
    # Mining context (change: mining-economics-model), spec 486, block
    # 9423151. An unset consensus entry is Yuma; an unset vector is empty.
    (SUBTENSOR_PALLET, "SubnetEpochConsensus"): "00",  # Yuma
    (SUBTENSOR_PALLET, "ValidatorPermit"): "00",  # empty Vec<bool>
    (SUBTENSOR_PALLET, "LastUpdate"): "00",  # empty Vec<u64>
    (SUBTENSOR_PALLET, "Weights"): "00",  # empty Vec<(u16, u16)>
    # Signal registration key (change: signal-statistics-ties), spec 486,
    # block 9423920. An unset entry is block 0.
    (SUBTENSOR_PALLET, "NetworkRegisteredAt"): "00" * 8,
    # Gate share inputs (change: live-data-correctness), spec 486, block
    # 9430842.
    (SUBTENSOR_PALLET, "SubnetMovingPrice"): "00" * 16,  # 0.0, I96F32
    (SUBTENSOR_PALLET, "SubtokenEnabled"): "00",  # false
    # Screener inputs (change: subnet-screener), spec 498, block 9673049.
    (SUBTENSOR_PALLET, "SubnetProtocolAlpha"): "00" * 8,  # 0 rao
    # Unset on a subnet that has not started: 2 of 134 at that block.
    (SUBTENSOR_PALLET, "SubnetAlphaOutEmission"): "00" * 8,  # 0 rao
    ("AlphaAssets", "AlphaBurned"): "00" * 8,  # 0 rao
    (SUBTENSOR_PALLET, "SubnetMechanism"): "0000",  # 0
    (SUBTENSOR_PALLET, "TransferToggle"): "01",  # true
    (SUBTENSOR_PALLET, "TaoInRefundDeploymentBlock"): "00" * 8,  # block 0
}


def expected_default(item: str, pallet: str = "") -> bytes:
    """The declared runtime default of one chain read, as SCALE bytes."""
    return bytes.fromhex(EXPECTED_DEFAULTS[(pallet or SUBTENSOR_PALLET,
                                            item)])


_DECLARED_READS = {(read.pallet, read.item) for read in CHAIN_READS}
_READ_BY_ITEM = {(read.pallet, read.item): read for read in CHAIN_READS}
# Item names are unique across the declared pallets, so the map reader can
# find an item's pallet from its name alone.
_ITEM_PALLET = {read.item: read.pallet for read in CHAIN_READS}


def storage_prefix(pallet: str, item: str) -> str:
    """Hex prefix for every entry of a storage item. Refuses an item that
    CHAIN_READS does not declare, so no read escapes the probe."""
    if (pallet, item) not in _DECLARED_READS:
        raise FatalLiveError("storage item %s.%s is not declared in "
                             "CHAIN_READS" % (pallet, item))
    return "0x" + (twox128(pallet) + twox128(item)).hex()


def storage_key_identity_u16(pallet: str, item: str, netuid: int) -> str:
    """Storage key for a netuid-keyed map using the Identity hasher: the key
    tail is the raw u16, with no twox64 concat. Confirmed by enumerating each
    prefix and observing 2-byte tails; an assumed twox64-concat layout returns
    null for every netuid and looks exactly like an empty map."""
    return storage_prefix(pallet, item) + int(netuid).to_bytes(
        2, "little").hex()


def storage_key_blake2_concat_u16(pallet: str, item: str,
                                  netuid: int) -> str:
    """Storage key for a netuid-keyed map using Blake2_128Concat: a 16-byte
    blake2b digest of the encoded key, then the raw u16. `SubnetIdentitiesV3`
    uses this while the mining maps on the same pallet use Identity, so the
    hasher is a property of the item and is never assumed."""
    raw = int(netuid).to_bytes(2, "little")
    return (storage_prefix(pallet, item)
            + hashlib.blake2b(raw, digest_size=16).digest().hex() + raw.hex())


# Hashers a netuid-keyed WATCHED item may declare (change: network-drift-452).
# The hasher is a property of the item, never assumed: `SubnetIdentitiesV3`
# is Blake2_128Concat while the mining maps on the same pallet are Identity.
WATCH_HASHERS = {
    "identity": storage_key_identity_u16,
    "blake2_128concat": storage_key_blake2_concat_u16,
}


_KEY_HASHERS = {
    "identity": lambda raw: raw,
    "blake2_128concat": lambda raw: (
        hashlib.blake2b(raw, digest_size=16).digest() + raw),
    "twox64concat": lambda raw: xxh64(raw, 0).to_bytes(8, "little") + raw,
}


def storage_key(pallet: str, item: str, *keys: bytes) -> str:
    """Full storage key of one map entry, built from the item's DECLARED
    hashers in CHAIN_READS. Each element of `keys` is one SCALE-encoded key
    (a u16 netuid, a 32-byte account). A key count that does not match the
    declared hashers is refused rather than guessed at."""
    read = _READ_BY_ITEM.get((pallet, item))
    if read is None:
        raise FatalLiveError("storage item %s.%s is not declared in "
                             "CHAIN_READS" % (pallet, item))
    if len(keys) != len(read.hashers):
        raise FatalLiveError("%s.%s takes %d key(s), got %d"
                             % (pallet, item, len(read.hashers), len(keys)))
    return storage_prefix(pallet, item) + "".join(
        _KEY_HASHERS[hasher](key).hex()
        for hasher, key in zip(read.hashers, keys))


def derived_watch_key(spec: Dict[str, Any]) -> Optional[str]:
    """Derive the storage key of a netuid-keyed watched item from its
    declared hasher and netuid. Returns None for a plain pinned item (no
    `hasher`). The caller compares the result to the item's pinned `key`;
    a mismatch blocks the read, because a wrong key returns null and null
    is indistinguishable from an unset default."""
    hasher = spec.get("hasher")
    if not hasher:
        return None
    derive = WATCH_HASHERS.get(hasher)
    if derive is None:
        raise FatalLiveError("chain_params item %r declares unknown hasher %r"
                             % (spec.get("item"), hasher))
    netuid = spec.get("netuid")
    if not isinstance(netuid, int) or isinstance(netuid, bool):
        raise FatalLiveError("chain_params item %r declares hasher %r but "
                             "no integer netuid" % (spec.get("item"), hasher))
    return derive(SUBTENSOR_PALLET, str(spec.get("item")), netuid)


def verify_key_derivation(config: Dict[str, Any]) -> Dict[str, str]:
    """Self-test the derivation against the pinned, live-verified gate keys.
    Raises FatalLiveError on any mismatch so no derived-key read is attempted.
    Free: the pinned keys are already in config and cost no network call."""
    pinned = ((config.get("gate_signal") or {}).get("storage_keys") or {})
    if not pinned:
        raise FatalLiveError("no pinned storage keys to self-test against")
    checked: Dict[str, str] = {}
    for item, expected in sorted(pinned.items()):
        derived = storage_prefix(SUBTENSOR_PALLET, item)
        if derived != expected:
            raise FatalLiveError(
                "storage-key derivation self-test failed for %s: derived %s "
                "does not match the pinned live-verified key" % (item,
                                                                 derived))
        checked[item] = derived
    return checked


def decode_u96f32(hex_payload: str) -> float:
    """Decode a SCALE U96F32 storage payload (16 bytes little-endian,
    value = raw / 2^32). The scale is the whole point: reading a U96F32 at
    2^64 returns 0.0 for every realistic value, which looks like a clean
    result rather than an error."""
    data = _payload_bytes(hex_payload)
    if len(data) != 16:
        raise ValueError("expected 16 bytes, got %d" % len(data))
    return int.from_bytes(data, "little") / float(2 ** 32)


def decode_i96f32(hex_payload: str) -> float:
    """Decode a SCALE I96F32 storage payload (16 bytes little-endian,
    two's complement, value = raw / 2^32), the type of SubnetMovingPrice."""
    data = _payload_bytes(hex_payload)
    if len(data) != 16:
        raise ValueError("expected 16 bytes, got %d" % len(data))
    return int.from_bytes(data, "little", signed=True) / float(2 ** 32)


def _decode_compact(data: bytes, offset: int = 0) -> Tuple[int, int]:
    """SCALE compact integer. Returns (value, bytes_consumed)."""
    if offset >= len(data):
        raise ValueError("compact prefix past end of payload")
    flag = data[offset] & 0b11
    if flag == 0:
        return data[offset] >> 2, 1
    if flag == 1:
        if offset + 2 > len(data):
            raise ValueError("truncated two-byte compact")
        return int.from_bytes(data[offset:offset + 2], "little") >> 2, 2
    if flag == 2:
        if offset + 4 > len(data):
            raise ValueError("truncated four-byte compact")
        return int.from_bytes(data[offset:offset + 4], "little") >> 2, 4
    width = (data[offset] >> 2) + 4
    if offset + 1 + width > len(data):
        raise ValueError("truncated big-integer compact")
    return int.from_bytes(data[offset + 1:offset + 1 + width], "little"), \
        1 + width


def decode_vec_u16(hex_payload: str) -> List[int]:
    """Decode a SCALE Vec<u16>: compact length prefix then that many
    little-endian u16 values. A 256-element vector needs the two-byte compact
    form, so all encoded forms must round-trip."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    expected = offset + 2 * count
    if len(data) != expected:
        raise ValueError("Vec<u16> length mismatch: prefix says %d values "
                         "(%d bytes) but payload is %d bytes"
                         % (count, expected, len(data)))
    return [int.from_bytes(data[offset + 2 * i:offset + 2 * i + 2], "little")
            for i in range(count)]


def decode_identity_name(hex_payload: str) -> str:
    """Decode the LEADING `subnet_name: Vec<u8>` field of a SubnetIdentityV3.

    The struct carries further fields (repo, contact, url, description and
    so on); only the first is read, because only the first is the name and
    the trailing layout is free to grow without breaking this decode. The
    name is operator-written free text: it is data, never an instruction,
    and it is decoded with replacement rather than raising, so one subnet's
    malformed bytes cannot blind the whole map read.
    """
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if offset + count > len(data):
        raise ValueError("subnet_name length prefix says %d bytes but only "
                         "%d remain" % (count, len(data) - offset))
    return data[offset:offset + count].decode("utf-8", "replace")


# The place of `logo_url` among the Vec<u8> fields of a SubnetIdentityV3:
# subnet_name, github_repo, subnet_contact, subnet_url, discord,
# description, logo_url, additional (the arguments of `set_subnet_identity`,
# snapshots/499/pallets.json).
_IDENTITY_LOGO_FIELD = 6


def decode_identity_logo_url(hex_payload: str) -> str:
    """Decode the `logo_url: Vec<u8>` field of a SubnetIdentityV3 (change:
    subnet-logos).

    The six fields before it are stepped over by their length prefixes and
    whatever follows is ignored, so the struct may grow at its end. The
    address is owner-written free text: it is data, never an instruction,
    and the caller must check it before any use. A payload that ends before
    the field is refused.
    """
    data = _payload_bytes(hex_payload)
    offset = 0
    for index in range(_IDENTITY_LOGO_FIELD + 1):
        count, used = _decode_compact(data, offset)
        offset += used
        if offset + count > len(data):
            raise ValueError("identity field %d length prefix says %d bytes "
                             "but only %d remain"
                             % (index, count, len(data) - offset))
        if index == _IDENTITY_LOGO_FIELD:
            return data[offset:offset + count].decode("utf-8", "replace")
        offset += count
    raise AssertionError("unreachable")


def decode_u8(hex_payload: str) -> int:
    """Decode a SCALE u8 (`MechId`)."""
    data = _payload_bytes(hex_payload)
    if len(data) != 1:
        raise ValueError("expected 1 byte, got %d" % len(data))
    return data[0]


def decode_account_id(hex_payload: str) -> str:
    """Decode an AccountId32 to its 0x hex form. Kept as hex, not SS58: it
    is a key for further reads, never shown as an address."""
    data = _payload_bytes(hex_payload)
    if len(data) != 32:
        raise ValueError("expected 32 bytes, got %d" % len(data))
    return "0x" + data.hex()


def decode_vec_account_id(hex_payload: str) -> List[str]:
    """Decode a SCALE Vec<AccountId32>: compact length, then 32 bytes each."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    expected = offset + 32 * count
    if len(data) != expected:
        raise ValueError("Vec<AccountId32> length mismatch: prefix says %d "
                         "accounts (%d bytes) but payload is %d bytes"
                         % (count, expected, len(data)))
    return ["0x" + data[offset + 32 * i:offset + 32 * (i + 1)].hex()
            for i in range(count)]


PERQUINTILL_ONE = 10 ** 18


def decode_perquintill(hex_payload: str) -> float:
    """Decode a Perquintill (u64 over 1e18) to a 0..1 fraction. Also the
    whole of a swap `Balancer`, whose only field is its quote weight."""
    data = _payload_bytes(hex_payload)
    if len(data) != 8:
        raise ValueError("expected 8 bytes, got %d" % len(data))
    raw = int.from_bytes(data, "little")
    if raw > PERQUINTILL_ONE:
        raise ValueError("Perquintill %d exceeds one" % raw)
    return raw / float(PERQUINTILL_ONE)


_CODECS["u96f32"] = decode_u96f32
_CODECS["i96f32"] = decode_i96f32
_CODECS["vec_u16"] = decode_vec_u16
_CODECS["identity_name"] = decode_identity_name
_CODECS["identity_logo_url"] = decode_identity_logo_url
_CODECS["u8"] = decode_u8
_CODECS["account_id"] = decode_account_id
_CODECS["vec_account_id"] = decode_vec_account_id
_CODECS["perquintill"] = decode_perquintill


# Epoch consensus variants by SCALE index (`EpochConsensus`, ps/lib.rs:559,
# spec 486). Any other index is refused, never read as Yuma.
EPOCH_CONSENSUS = {0: "Yuma", 1: "Null"}


def decode_epoch_consensus(hex_payload: str) -> str:
    """Decode the `EpochConsensus` enum to its variant name."""
    data = _payload_bytes(hex_payload)
    if len(data) != 1:
        raise ValueError("expected 1 byte, got %d" % len(data))
    if data[0] not in EPOCH_CONSENSUS:
        raise ValueError("unknown EpochConsensus index %d" % data[0])
    return EPOCH_CONSENSUS[data[0]]


def decode_vec_bool(hex_payload: str) -> List[bool]:
    """Decode a SCALE Vec<bool>. A byte other than 0 or 1 is refused."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if len(data) != offset + count:
        raise ValueError("Vec<bool> length mismatch: prefix says %d, "
                         "payload holds %d" % (count, len(data) - offset))
    body = data[offset:]
    if any(b > 1 for b in body):
        raise ValueError("Vec<bool> holds a byte other than 0 or 1")
    return [b == 1 for b in body]


def decode_vec_u64(hex_payload: str) -> List[int]:
    """Decode a SCALE Vec<u64>."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if len(data) != offset + 8 * count:
        raise ValueError("Vec<u64> length mismatch: prefix says %d values "
                         "but payload is %d bytes" % (count, len(data)))
    return [int.from_bytes(data[offset + 8 * i:offset + 8 * i + 8], "little")
            for i in range(count)]


def decode_vec_u16_pairs(hex_payload: str) -> List[Tuple[int, int]]:
    """Decode a SCALE Vec<(u16, u16)> (a weight row: target uid, weight)."""
    data = _payload_bytes(hex_payload)
    count, offset = _decode_compact(data, 0)
    if len(data) != offset + 4 * count:
        raise ValueError("Vec<(u16, u16)> length mismatch: prefix says %d "
                         "pairs but payload is %d bytes" % (count, len(data)))
    out = []
    for i in range(count):
        at = offset + 4 * i
        out.append((int.from_bytes(data[at:at + 2], "little"),
                    int.from_bytes(data[at + 2:at + 4], "little")))
    return out


def decode_axon_block(hex_payload: str) -> int:
    """The serving block of an `AxonInfo`, its leading u64, and nothing
    else. The address, port and protocol that follow are never decoded,
    so they cannot be stored or returned."""
    data = _payload_bytes(hex_payload)
    if len(data) < 8:
        raise ValueError("AxonInfo shorter than its block field")
    return int.from_bytes(data[:8], "little")


_CODECS["epoch_consensus"] = decode_epoch_consensus
_CODECS["vec_bool"] = decode_vec_bool
_CODECS["vec_u64"] = decode_vec_u64
_CODECS["vec_u16_pairs"] = decode_vec_u16_pairs
_CODECS["axon_block"] = decode_axon_block
def decode_u64(hex_payload: str) -> int:
    """Decode a SCALE u64 storage payload (8 bytes little-endian)."""
    data = _payload_bytes(hex_payload)
    if len(data) != 8:
        raise ValueError("expected 8 bytes, got %d" % len(data))
    return int.from_bytes(data, "little")


_CODECS["u64"] = decode_u64


def decode_i16(hex_payload: str) -> int:
    """Decode a SCALE i16 storage payload (2 bytes little-endian, signed)."""
    data = _payload_bytes(hex_payload)
    if len(data) != 2:
        raise ValueError("expected 2 bytes, got %d" % len(data))
    return int.from_bytes(data, "little", signed=True)


_CODECS["i16"] = decode_i16
