#!/usr/bin/env bash
# A host IP inside a Docker network's subnet is refused at startUniverse
# preflight (#974). The networks are a fixture shaped like
# `docker network inspect`, so the result does not depend on this host's Docker.
set -euo pipefail
[ -z "${TRACE:-}" ] || set -x

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CHECK="$CI_DIR/scripts/lib/host_ip_docker_subnets.py"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fails=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; [ -z "${2:-}" ] || echo "       $2"; fails=$((fails + 1)); }
same() { # name want got
  if [ "$2" = "$3" ]; then pass "$1"; else fail "$1" "want: $2 / got: $3"; fi
}

echo "host IP vs Docker network subnets"

# The networks on the Mac where #974 was found, plus an IPv6 one and one
# without IPAM config (host/none networks have none).
cat > "$T/nets.json" <<'EOF'
[
  {"Name": "bridge", "IPAM": {"Config": [{"Subnet": "172.17.0.0/16"}]}},
  {"Name": "realityengine_ci_reality-network", "IPAM": {"Config": [{"Subnet": "172.19.0.0/16"}]}},
  {"Name": "reality-engine", "IPAM": {"Config": [{"Subnet": "172.20.0.0/16", "Gateway": "172.20.0.1"}]}},
  {"Name": "localai_net", "IPAM": {"Config": [{"Subnet": "172.21.0.0/16"}, {"Subnet": "fd00:21::/64"}]}},
  {"Name": "host", "IPAM": {"Config": []}},
  {"Name": "none", "IPAM": null}
]
EOF

run() { # host-ip → "rc|stdout"
  local out rc=0
  out=$(python3 -I "$CHECK" "$1" --networks-json "$T/nets.json" 2>&1) || rc=$?
  printf '%s|%s' "$rc" "$out"
}

got=$(run 172.20.10.2)
same "hotspot 172.20.10.2 collides with reality-engine" "3|reality-engine 172.20.0.0/16" "$got"

got=$(run 192.168.1.3)
same "LAN 192.168.1.3 is clear" "0|" "$got"

got=$(run 172.18.0.5)
same "172.18.0.5 (no network there) is clear" "0|" "$got"

got=$(run fd00:21::7)
same "an IPv6 host IP is checked against IPv6 subnets" "3|localai_net fd00:21::/64" "$got"

got=$(run not-an-ip)
same "a non-IP host is exit 2, not a verdict" 2 "${got%%|*}"

got=$(python3 -I "$CHECK" 172.20.10.2 --networks-json "$T/missing.json" 2>&1; echo "rc=$?")
case "$got" in *rc=2) pass "unreadable networks are exit 2, not clear" ;; *) fail "unreadable networks" "got: $got" ;; esac

# startUniverse refuses on 3, warns on 2, and survives set -e either way.
# shellcheck disable=SC2016  # the literal shell text in startUniverse.sh
wiring='host_ip_docker_subnets.py" "$HOST_IP" 2>&1) || _subnet_rc=$?'
if grep -qF "$wiring" "$CI_DIR/startUniverse.sh"; then pass "startUniverse captures the status under set -e"; else fail "startUniverse wiring"; fi

[ "$fails" -eq 0 ] || { echo "$fails failure(s)"; exit 1; }
echo "all passed"
