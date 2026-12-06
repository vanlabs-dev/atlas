#!/usr/bin/env bash
# Plan 20260711T065352Z-0190074a item 5: nftables default-deny inbound.
# THREE-GATED (lockout prevention):
#   apply   = install + write config + `nft -c` syntax gate + arm 3-min
#             dead-man flush timer + non-persistent load.
#             >>> then verify a NEW SSH connection from another machine <<<
#   confirm = disarm dead-man, reload ruleset, enable boot persistence.
#   If the new connection fails: `sudo nft delete table inet filter` from
#   the open session, or wait <=3 minutes for the dead-man timer.
# The ruleset owns only `table inet filter`. It never flushes the whole
# ruleset, because that would also wipe the tables Docker creates
# (audit WP14, B5). SSH and the dashboard accept the LAN only. Published
# container ports (DNAT) accept the LAN and the Docker bridges only.
#   render  = print the ruleset (no privilege; used by the tests).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

ITEM="05-nftables"
CONF="/etc/nftables.conf"
DEADMAN_UNIT="atlas-nft-deadman"
LAN="192.168.0.0/24"
DOCKER_NETS="172.16.0.0/12"
ITEM_ACTION="${1:-}"

render_config() {
  cat <<NFTEOF
#!/usr/sbin/nft -f
# Atlas hardening item 5 (plan $PLAN_RUN_ID): default-deny inbound.
# Owns table inet filter only; Docker's tables are left alone.
table inet filter
delete table inet filter
table inet filter {
  chain input {
    type filter hook input priority 0; policy drop;
    iif "lo" accept
    ct state established,related accept
    ct state invalid drop
    ip saddr $LAN tcp dport 22 accept
    ip saddr $LAN tcp dport 8480 accept
    ip protocol icmp accept
    meta l4proto ipv6-icmp accept
  }
  chain forward {
    type filter hook forward priority 0; policy accept;
    ct state established,related accept
    ct status dnat ip saddr != { $LAN, $DOCKER_NETS } drop
    ct status dnat meta nfproto ipv6 drop
  }
  chain output {
    type filter hook output priority 0; policy accept;
  }
}
NFTEOF
}

write_config() {
  render_config | priv tee "$CONF" >/dev/null
}

config_current() {
  [ -f "$CONF" ] && [ "$(cat "$CONF")" = "$(render_config)" ]
}

ruleset_active() {
  # capture then match: grep -q on a pipe SIGPIPEs nft under `set -o pipefail`
  local rs; rs="$(priv nft list ruleset 2>/dev/null || true)"
  grep -q "policy drop" <<<"$rs"
}

case "${1:-}" in
  render)
    render_config
    ;;
  check)
    echo "nftables installed: $(dpkg -s nftables >/dev/null 2>&1 && echo yes || echo no)"
    echo "config present: $([ -f "$CONF" ] && echo yes || echo no)"
    echo "config current: $(config_current && echo yes || echo no)"
    echo "default-deny ruleset active: $(ruleset_active && echo yes || echo no)"
    echo "nftables.service enabled: $(unit_enabled nftables.service)"
    audit "$ITEM" check ok "inspected"
    ;;
  apply)
    if config_current && ruleset_active \
        && [ "$(unit_enabled nftables.service)" = "enabled" ]; then
      ok "$ITEM" apply "already-compliant"; exit 0
    fi
    if ! dpkg -s nftables >/dev/null 2>&1; then
      priv env DEBIAN_FRONTEND=noninteractive apt-get update -qq
      priv env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nftables \
        || die "$ITEM" apply "apt-get install nftables failed"
    fi
    write_config
    priv nft -c -f "$CONF" || die "$ITEM" apply "nft syntax check rejected $CONF"
    # dead-man: auto-flush in 3 minutes unless confirm disarms it
    priv systemctl stop "$DEADMAN_UNIT.timer" 2>/dev/null || true
    priv systemd-run --on-active=3m --unit="$DEADMAN_UNIT" /usr/sbin/nft delete table inet filter \
      || die "$ITEM" apply "could not arm dead-man timer; NOT loading ruleset"
    priv nft -f "$CONF" || { priv systemctl stop "$DEADMAN_UNIT.timer" 2>/dev/null || true; \
                             die "$ITEM" apply "nft load failed; dead-man disarmed"; }
    ok "$ITEM" apply "ruleset loaded NON-PERSISTENTLY; dead-man flush in 3m"
    echo ""
    echo ">>> GATE: open a NEW SSH connection from another machine NOW."
    echo ">>> If it works:  bash $0 confirm   (within 3 minutes)"
    echo ">>> If it fails:  sudo nft delete table inet filter   (or wait for the timer)"
    ;;
  confirm)
    priv systemctl stop "$DEADMAN_UNIT.timer" 2>/dev/null || true
    priv systemctl reset-failed "$DEADMAN_UNIT.service" 2>/dev/null || true
    priv nft -f "$CONF" || die "$ITEM" confirm "reload of $CONF failed"
    priv systemctl enable nftables.service
    ok "$ITEM" confirm "dead-man disarmed; ruleset persisted (enabled at boot)"
    ;;
  verify)
    ruleset_active || die "$ITEM" verify "default-deny ruleset not active"
    [ "$(unit_enabled nftables.service)" = "enabled" ] || die "$ITEM" verify "nftables.service not enabled"
    RS="$(priv nft list ruleset 2>/dev/null || true)"
    grep -q "ip saddr $LAN tcp dport 22 accept" <<<"$RS" || die "$ITEM" verify "LAN SSH allow rule missing"
    config_current || die "$ITEM" verify "$CONF differs from the rendered ruleset"
    ok "$ITEM" verify "default-deny active with LAN SSH allowed; persistent at boot"
    ;;
  rollback)
    priv nft delete table inet filter 2>/dev/null || true
    priv systemctl disable nftables.service 2>/dev/null || true
    ok "$ITEM" rollback "inet filter table deleted, service disabled (config left at $CONF)"
    ;;
  *) echo "usage: $0 render|check|apply|confirm|verify|rollback" >&2; exit 2 ;;
esac
