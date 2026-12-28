#!/usr/bin/env bash
# install.sh's closing step, "Checking the services", follows the install (#1201).
#
# The release-v0.0.3 clean install reported three false failures and checked no
# engine: the step probed plain http on a TLS install, probed the OpenClaw
# gateway the release no longer starts, and skipped every engine when the
# instance registry fetch failed. This runs that step alone against a fake
# install, with curl replaced by a stub that records each call and answers from
# a list of live URLs, so it needs neither a network nor a running install.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
S="$CI_DIR/install.sh"
PASS=0; FAIL=0
check() { if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1)); else echo "  FAIL: $3 (expected '$2', got '$1')"; FAIL=$((FAIL+1)); fi; }
has() { if grep -qF -- "$2" "$1"; then echo yes; else echo no; fi; }

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
step8="$T/step8.sh"
sed -n '/^# ── 8\. Check it/,$p' "$S" > "$step8"
check "$([ -s "$step8" ] && echo found)" found "install.sh has its closing step"

# curl stub: logs its arguments, writes the registry for -o, fails unless the
# URL (its last argument) is listed in $T/live.
mkdir -p "$T/bin"
cat > "$T/bin/curl" <<'STUB'
#!/usr/bin/env bash
echo "curl $*" >> "$STUB_DIR/calls"
url="${*: -1}"; out=""
while [ $# -gt 0 ]; do [ "$1" = -o ] && out="$2"; shift; done
grep -qxF -- "$url" "$STUB_DIR/live" || exit 7
case "$url" in */re-registry.json) [ -n "$out" ] && cp "$STUB_DIR/registry.json" "$out" ;; esac
exit 0
STUB
chmod +x "$T/bin/curl"

# run NAME TLS(on|off) OPENCLAW(on|off) CLI_HAS_URLS(yes|no) LIVE...
run() {
  local name="$1" tls="$2" oc="$3" urls="$4"; shift 4
  local d="$T/$name"; mkdir -p "$d/re" "$d/work"; : > "$d/calls"
  printf '%s\n' "$@" > "$d/live"
  local s=http; [ "$tls" = on ] && s=https
  cat > "$d/re/.env" <<EOF
RE_TLS=$tls
RE_PORT_REGISTRY=6001
RE_PORT_LOCALAI=6002
RE_PORT_MANAGER_UI=6003
RE_PORT_LANGCHAIN=6004
RE_PORT_OPENCLAW=6005
EOF
  cat > "$d/registry.json" <<EOF
{"instances": [
  {"id": "cpp-1", "re_url": "$s://localhost:7001", "pe_url": "$s://localhost:7002"},
  {"id": "go-1",  "re_url": "$s://localhost:7011", "pe_url": "$s://localhost:7012"}]}
EOF
  { echo '#!/bin/bash'; echo 'case "$1" in'
    [ "$urls" = yes ] && echo '  urls) echo "CLI-URLS $*" ;;'
    echo '  *) exit 1 ;;'; echo 'esac'; } > "$d/realityengine"
  chmod +x "$d/realityengine"
  # The helpers install.sh defines before step 8, reduced to what it uses.
  # json_get reads the plist-style dotted path with python (plutil is macOS only).
  cat > "$d/harness.sh" <<EOF
set -euo pipefail
B=""; G=""; Y=""; R=""; N=""
step() { echo "== \$*"; }
ok()   { echo "OK \$*"; }
json_get() { python3 -c 'import json,sys
d=json.load(open(sys.argv[1]))
try:
    for k in sys.argv[2].split("."): d=d[int(k)] if k.isdigit() else d[k]
    print(d)
except (KeyError, IndexError): pass' "\$1" "\$2"; }
RE_DIR="$d/re"; WORK="$d/work"; LOG="$d/log"; RE="$d/realityengine"
RELEASE_TAG=release-test; INSTALL_DIR=""; OPENCLAW_MODE=$oc
EOF
  cat "$step8" >> "$d/harness.sh"
  local rc=0
  # /bin/bash where it exists: install.sh runs on the stock macOS bash 3.2.
  local sh=bash; [ -x /bin/bash ] && sh=/bin/bash
  PATH="$T/bin:$PATH" STUB_DIR="$d" "$sh" "$d/harness.sh" > "$d/out" 2>&1 || rc=$?
  echo "$rc" > "$d/rc"
}

echo "install.sh closing check: TLS install, OpenClaw off, everything up"
TLS_LIVE=(https://localhost:6001/re-registry.json https://localhost:7001/api/health https://localhost:7002/api/health
  https://localhost:7011/api/health https://localhost:7012/api/health https://localhost:6003
  https://localhost:6002/health https://localhost:6004/healthz)
run tls-up on off no "${TLS_LIVE[@]}"
d="$T/tls-up"
check "$(cat "$d/rc")" 0 "exits 0 when every service answers"
check "$(has "$d/calls" "https://localhost:6001/re-registry.json")" yes "instance registry probed over https on the install's port"
check "$(has "$d/calls" "--cacert $d/re/pki/ca/ca.crt --cert $d/re/pki/issued/harness/cert.pem --key $d/re/pki/issued/harness/key.pem")" yes \
  "mTLS probes present the install CA and harness certificate"
check "$(grep -c '/api/health' "$d/calls")" 4 "every engine RE and PE in the instance registry is checked"
check "$(has "$d/out" "OK go-1 PE")" yes "an engine's PE is reported by name"
check "$(has "$d/calls" "6005")" no "the OpenClaw gateway is not probed when OpenClaw is off"
check "$(has "$d/calls" "https://localhost:6004/healthz")" yes "the A2A agent is probed instead"
check "$(has "$d/calls" "http://")" no "nothing is probed over plain http on a TLS install"
check "$(has "$d/out" "https://localhost:6002")" yes "the summary prints localAI's https address"
check "$(has "$d/out" "OpenClaw")" no "the summary does not list the OpenClaw gateway"

echo "install.sh closing check: OpenClaw on"
run oc-on on on no "${TLS_LIVE[@]}" https://localhost:6005/healthz
check "$(cat "$T/oc-on/rc")" 0 "exits 0 with the gateway up"
check "$(has "$T/oc-on/calls" "https://localhost:6005/healthz")" yes "the gateway is probed when OpenClaw is on"

echo "install.sh closing check: instance registry down"
run reg-down on off no "${TLS_LIVE[@]:1}"
check "$(cat "$T/reg-down/rc")" 1 "exits 1"
check "$(has "$T/reg-down/out" "the engines were not checked")" yes "says the engines were not checked"

echo "install.sh closing check: an engine down"
run eng-down on off no "${TLS_LIVE[@]:0:4}" "${TLS_LIVE[@]:5}"
check "$(cat "$T/eng-down/rc")" 1 "exits 1"
check "$(has "$T/eng-down/out" "go-1 PE (https://localhost:7012/api/health)")" yes "names the engine that did not answer"
check "$(has "$T/eng-down/out" "1 service(s) did not answer")" yes "counts it"

echo "install.sh closing check: plain-http install"
run plain off off no http://localhost:6001/re-registry.json http://localhost:7001/api/health http://localhost:7002/api/health \
  http://localhost:7011/api/health http://localhost:7012/api/health https://localhost:6003 http://localhost:6002/health \
  http://localhost:6004/healthz
check "$(cat "$T/plain/rc")" 0 "exits 0"
check "$(has "$T/plain/calls" "--cert")" no "no client certificate without TLS"

echo "install.sh closing check: a CLI with the urls command"
run cli-urls on off yes "${TLS_LIVE[@]}"
check "$(has "$T/cli-urls/out" "CLI-URLS urls")" yes "the summary is the CLI's own urls output"

echo ""
echo "install-closing-check: $PASS passed, $FAIL failed"
if [ "$FAIL" -ne 0 ]; then for f in "$T"/*/out; do echo "--- $f"; cat "$f"; done; fi
[ "$FAIL" -eq 0 ]
