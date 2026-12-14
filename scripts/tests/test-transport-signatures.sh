#!/usr/bin/env bash
# Unit tests for scripts/check-transport-signatures.py (owner, 2026-12-14: the
# transport profile's signature list is an asset library entry of the
# localAssetStorageStack lifecycle).
#
# Offline. Builds a fixture workspace in a temp directory: this checkout's
# profile, the sibling library entry and the sibling LSP tls.lisp, then breaks
# one thing per case and asserts the gate goes red and names it.
#
# Usage: bash scripts/tests/test-transport-signatures.sh
set -uo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WS="${RE_WORKSPACE:-$(dirname "$CI_DIR")}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PASS=0
FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }

ENTRY_REL=localAssetStorageStack/lifecycle/library/transport-profile/signature-algorithms.json
LSP_REL=RealityEngine_LSP/src/tls.lisp
CPP_REL=RealityEngine_CPP/src/http.cpp
fixture() {
  rm -rf "$TMP/ws"
  mkdir -p "$TMP/ws/RealityEngine_CI/scripts" "$TMP/ws/RealityEngine_CI/config" \
    "$(dirname "$TMP/ws/$ENTRY_REL")" "$(dirname "$TMP/ws/$LSP_REL")" "$(dirname "$TMP/ws/$CPP_REL")"
  cp "$CI_DIR/scripts/check-transport-signatures.py" "$TMP/ws/RealityEngine_CI/scripts/"
  cp "$CI_DIR/config/transport-profile.json" "$TMP/ws/RealityEngine_CI/config/"
  cp "$WS/$ENTRY_REL" "$TMP/ws/$ENTRY_REL"
  cp "$WS/$LSP_REL" "$TMP/ws/$LSP_REL"
  cp "$WS/$CPP_REL" "$TMP/ws/$CPP_REL"
}
run() { RE_WORKSPACE="$TMP/ws" python3 "$TMP/ws/RealityEngine_CI/scripts/check-transport-signatures.py" 2>&1; }
expect_fail() {
  local name="$1" pattern="$2" out
  if out="$(run)"; then bad "$name: the gate passed"; elif grep -q -- "$pattern" <<<"$out"; then ok "$name"; else bad "$name: no '$pattern' in: $out"; fi
}

if [[ ! -f "$WS/$ENTRY_REL" || ! -f "$WS/$LSP_REL" || ! -f "$WS/$CPP_REL" ]]; then
  echo "  skip: localAssetStorageStack, RealityEngine_LSP and RealityEngine_CPP must be checked out beside RealityEngine_CI"
  exit 0
fi

fixture
if out="$(run)"; then ok "the committed profile, library and LSP agree"; else bad "committed state: $out"; fi

fixture
python3 - "$TMP/ws/$ENTRY_REL" <<'EOF'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["openssl"] = d["openssl"].replace("ed25519:", "")
d["iana"].remove("ed25519"); json.dump(d, open(p, "w"))
EOF
expect_fail "a library edit the profile does not name" "sha256"

fixture
sed -i.bak 's/ECDSA+SHA256:ECDSA+SHA384/ECDSA+SHA384:ECDSA+SHA256/' "$TMP/ws/$LSP_REL"
expect_fail "an LSP list that is not the entry" "RealityEngine_LSP"

fixture
sed -i.bak 's/ed25519:rsa_pss_rsae_sha256/rsa_pss_rsae_sha256:ed25519/' "$TMP/ws/$CPP_REL"
expect_fail "a C++ list that is not the entry" "RealityEngine_CPP"

fixture
python3 - "$TMP/ws/RealityEngine_CI/config/transport-profile.json" <<'EOF'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["tls"]["signatureAlgorithms"]["version"] = "0.0.1"; json.dump(d, open(p, "w"))
EOF
expect_fail "a profile version the library does not carry" "version"

fixture
rm "$TMP/ws/$ENTRY_REL"
expect_fail "a missing library entry" "missing"

printf '\n  %d passed, %d failed\n' "$PASS" "$FAIL"
[[ "$FAIL" -eq 0 ]]
