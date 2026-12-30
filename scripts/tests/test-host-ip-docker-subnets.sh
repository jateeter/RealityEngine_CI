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
if grep -qF "check_host_ip_docker_subnets preflight" "$CI_DIR/startUniverse.sh"; then pass "startUniverse checks subnets at preflight"; else fail "missing preflight check"; fi
if grep -qF "check_host_ip_docker_subnets post-stack" "$CI_DIR/startUniverse.sh"; then pass "startUniverse re-checks subnets after stacks are up (#984)"; else fail "missing post-stack check"; fi

# Pinned suite subnets (10.203–10.208/16) stay clear of hotspot 172.20.10.2 (#984).
cat > "$T/pinned.json" <<'EOF'
[
  {"Name": "reality-engine", "IPAM": {"Config": [{"Subnet": "10.203.0.0/16"}]}},
  {"Name": "localopenclawstack_default", "IPAM": {"Config": [{"Subnet": "10.204.0.0/16"}]}},
  {"Name": "localai_net", "IPAM": {"Config": [{"Subnet": "10.205.0.0/16"}]}},
  {"Name": "locallangchainstack_default", "IPAM": {"Config": [{"Subnet": "10.206.0.0/16"}]}},
  {"Name": "realityengine_ci_reality-network", "IPAM": {"Config": [{"Subnet": "10.207.0.0/16"}]}},
  {"Name": "realityengine", "IPAM": {"Config": [{"Subnet": "10.208.0.0/16"}]}}
]
EOF
got=$(python3 -I "$CHECK" 172.20.10.2 --networks-json "$T/pinned.json" 2>&1; echo "rc=$?")
same "hotspot 172.20.10.2 is clear of all pinned 10.203-10.208 stack subnets" "rc=0" "$got"

echo "bounded _publish_if_up retry (#984)"
# shellcheck source=scripts/lib/publish_service.sh
source "$CI_DIR/scripts/lib/publish_service.sh"

# 1. Fails twice, succeeds on attempt 3 -> publishes service and exits 0.
_probes=0; _clock=100; _published=""; _warns=""; _fails=""
_t_probe_retry() { _probes=$((_probes + 1)); [ "$_probes" -ge 3 ]; }
_t_set() { _published="$1=$2"; }
_t_warn() { _warns="$1"; }
_t_fail() { _fails="$1"; return 1; }
_t_sleep() { _clock=$((_clock + $1)); }
_t_now() { printf '%s' "$_clock"; }

rc=0
PUBLISH_WARN_ONLY=false _publish_probe_fn=_t_probe_retry _publish_set_fn=_t_set \
  _publish_warn_fn=_t_warn _publish_fail_fn=_t_fail _publish_sleep_fn=_t_sleep _publish_now_fn=_t_now \
  publish_service_if_up "localai_api" "https://localhost:4000" "https://localhost:4000/health" 10 2 || rc=$?
same "retry succeeds on attempt 3 (rc)" "0" "$rc"
same "retry publishes service once healthy" "localai_api=https://localhost:4000" "$_published"
same "retry probed 3 times" "3" "$_probes"

# 2. Never responds in strict mode -> fails non-zero, does not publish, names service.
_probes=0; _clock=100; _published=""; _warns=""; _fails=""
_t_probe_never() { _probes=$((_probes + 1)); return 1; }
rc=0
PUBLISH_WARN_ONLY=false _publish_probe_fn=_t_probe_never _publish_set_fn=_t_set \
  _publish_warn_fn=_t_warn _publish_fail_fn=_t_fail _publish_sleep_fn=_t_sleep _publish_now_fn=_t_now \
  publish_service_if_up "localai_api" "https://localhost:4000" "https://localhost:4000/health" 6 2 || rc=$?
same "strict expiry exits non-zero" "1" "$rc"
same "strict expiry does not publish" "" "$_published"
case "$_fails" in *localai_api*6s*) pass "strict expiry names service and window" ;; *) fail "strict expiry message" "got: $_fails" ;; esac

# 3. Never responds under --warn-only -> warns loudly and exits 0, does not publish.
_probes=0; _clock=100; _published=""; _warns=""; _fails=""
rc=0
PUBLISH_WARN_ONLY=true _publish_probe_fn=_t_probe_never _publish_set_fn=_t_set \
  _publish_warn_fn=_t_warn _publish_fail_fn=_t_fail _publish_sleep_fn=_t_sleep _publish_now_fn=_t_now \
  publish_service_if_up "localai_api" "https://localhost:4000" "https://localhost:4000/health" 6 2 || rc=$?
same "warn-only expiry exits 0" "0" "$rc"
same "warn-only expiry does not publish" "" "$_published"
case "$_warns" in *localai_api*6s*) pass "warn-only expiry warns loudly naming service" ;; *) fail "warn-only message" "got: $_warns" ;; esac

[ "$fails" -eq 0 ] || { echo "$fails failure(s)"; exit 1; }
echo "all passed"
