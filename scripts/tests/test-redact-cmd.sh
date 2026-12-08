#!/usr/bin/env bash
# Unit tests for redact_cmd: the command echo in the run log and the manifest.
#
# Run 20261203T013652Z printed `env ... HEALTHKIT_BRIDGE_TOKEN=<64 hex> ...` in
# full, because run_cmd and run_repo_cmd echoed "$*". This drives the real
# run_cmd and redact_cmd, eval'd from regression-test.sh.
# shellcheck disable=SC2016,SC2034,SC2329
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PASS=0; FAIL=0
check() { if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1)); else echo "  FAIL: $3"; echo "        expected: $2"; echo "        actual:   $1"; FAIL=$((FAIL+1)); fi; }

log() { printf '%s\n' "$*"; }
eval "$(sed -n '/^redact_cmd() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
eval "$(sed -n '/^run_cmd() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
dump_log_tail() { :; }

TOKEN="0000000000000000000000000000000000000000000000000000000000c0ffee"

check "$(redact_cmd env PE_BASE_URL=https://h:1 HEALTHKIT_BRIDGE_TOKEN="$TOKEN" DEVELOPMENT_TEAM=X bash run.sh)" \
  "env PE_BASE_URL=https://h:1 HEALTHKIT_BRIDGE_TOKEN=<redacted> DEVELOPMENT_TEAM=X bash run.sh" \
  "a token assignment is redacted, the rest kept in order"
check "$(redact_cmd env PE_BASE_URL=https://h:1 PIM_TOKEN="$TOKEN" bash run.sh)" \
  "env PE_BASE_URL=https://h:1 PIM_TOKEN=<redacted> bash run.sh" \
  "PIM_TOKEN is also redacted when passed in command arguments"
check "$(redact_cmd env ADMIN_TOKEN=a REGISTRAR_SECRET=b DB_PASSWORD=c OPENAI_API_KEY=d node x.js)" \
  "env ADMIN_TOKEN=<redacted> REGISTRAR_SECRET=<redacted> DB_PASSWORD=<redacted> OPENAI_API_KEY=<redacted> node x.js" \
  "TOKEN, SECRET, PASSWORD and API_KEY names are all redacted"
check "$(redact_cmd env RE_TLS_KEY=/p/key.pem NODE_EXTRA_CA_CERTS=/p/ca.crt cmd --token-file f)" \
  "env RE_TLS_KEY=/p/key.pem NODE_EXTRA_CA_CERTS=/p/ca.crt cmd --token-file f" \
  "paths and flags that only mention a secret are kept"
check "$(redact_cmd env HEALTHKIT_BRIDGE_TOKEN= cmd)" "env HEALTHKIT_BRIDGE_TOKEN= cmd" \
  "an empty assignment shows as empty"
check "$(redact_cmd)" "" "no arguments is an empty line, under set -u"
check "$(redact_cmd echo 'a b' c)" "echo a b c" "arguments join with one space, as \$* did"

LOG_DIR="$TMP"; EXECUTE=true
out="$(run_cmd "probe" env HEALTHKIT_BRIDGE_TOKEN="$TOKEN" sh -c 'printf %s "$HEALTHKIT_BRIDGE_TOKEN"')"
check "$(printf '%s' "$out" | grep -c "$TOKEN" || true)" "0" "run_cmd's echo does not carry the token"
check "$(cat "$TMP/probe.log")" "$TOKEN" "the command itself still runs with the real value"

bridge_fn="$(sed -n '/^run_healthkit_bridge() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
bridge_run_cmd="$(printf '%s\n' "$bridge_fn" | sed -n '/run_cmd "healthkit-bridge-device"/,/e2e_device\.sh/p')"
check "$(printf '%s\n' "$bridge_run_cmd" | grep -cE 'HEALTHKIT_BRIDGE_TOKEN=|PIM_TOKEN=' || true)" \
  "0" "run_healthkit_bridge exports tokens outside the run_cmd command line (#810)"
check "$(printf '%s\n' "$bridge_fn" | grep -c 'bridge token leaked' || true)" \
  "1" "run_healthkit_bridge verifies the device log does not contain the bridge token (#810)"

echo ""
echo "redact_cmd: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
