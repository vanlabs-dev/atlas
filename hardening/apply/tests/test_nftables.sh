#!/usr/bin/env bash
# Static tests for items/05-nftables.sh (audit WP14, B5). No privilege:
# they read the rendered ruleset and the script, never the live firewall.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ITEM="$HERE/../items/05-nftables.sh"
TMP="$(mktemp -d)"
export ATLAS_APPLY_AUDIT_LOG="$TMP/apply-log.jsonl"
FAILURES=0

fail() { echo "FAIL: $*" >&2; FAILURES=$((FAILURES + 1)); }
pass() { echo "ok:   $*"; }

RS="$(bash "$ITEM" render)" || fail "render exited non-zero"

grep -q "flush ruleset" "$ITEM" \
    && fail "the item flushes the whole ruleset (wipes Docker's tables)" \
    || pass "no whole-ruleset flush anywhere in the item"
grep -q "^delete table inet filter$" <<<"$RS" \
    && pass "reload replaces only table inet filter" \
    || fail "ruleset does not replace its own table"
grep -q "policy drop" <<<"$RS" && pass "input default-deny" \
    || fail "input policy is not drop"
grep -q "^    ip saddr 192.168.0.0/24 tcp dport 22 accept$" <<<"$RS" \
    && pass "SSH accepts the LAN" || fail "LAN SSH rule missing"
unscoped="$(grep -E "^\s+tcp dport" <<<"$RS" || true)"
[ -z "$unscoped" ] && pass "no port is open to every source" \
    || fail "unscoped accept: $unscoped"
grep -q "ct status dnat ip saddr != { 192.168.0.0/24, 172.16.0.0/12 } drop" \
    <<<"$RS" && pass "published container ports accept the LAN and bridges only" \
    || fail "DNAT forward rule missing"
grep -q "nft delete table inet filter" "$ITEM" \
    && pass "dead-man and rollback remove only the Atlas table" \
    || fail "dead-man or rollback does not target the Atlas table"

rm -rf "$TMP"
echo
if [ "$FAILURES" -eq 0 ]; then echo "NFTABLES TESTS PASSED"; exit 0;
else echo "NFTABLES TESTS FAILED: $FAILURES"; exit 1; fi
