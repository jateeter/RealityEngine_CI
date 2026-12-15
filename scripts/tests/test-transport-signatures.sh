#!/usr/bin/env bash
# Unit tests for scripts/check-transport-signatures.py (owner, 2026-12-14: the
# transport profile's signature list is an asset library entry of the
# localAssetStorageStack lifecycle).
#
# Offline. Builds a fixture workspace in a temp directory: this checkout's
# profile, the sibling library entry and every site the gate reads
# (check-transport-signatures.py --sites), then breaks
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
RUST_REL=RealityEngine_Rust/src/tls.rs
SCALA_RE_REL=RealityEngine_Scala/src/main/scala/com/realityengine/tls/LaneTls.scala
SCALA_PE_REL=RealityEngine_Scala/perception-engine/src/main/scala/com/realityengine/tls/LaneTls.scala
# Every file the gate reads (RealityEngine_CI#1059), from the gate itself.
SITES=()
while IFS= read -r rel; do SITES+=("$rel"); done < <(python3 "$CI_DIR/scripts/check-transport-signatures.py" --sites)
fixture() {
  rm -rf "$TMP/ws"
  mkdir -p "$TMP/ws/RealityEngine_CI/scripts" "$TMP/ws/RealityEngine_CI/config" "$(dirname "$TMP/ws/$ENTRY_REL")"
  cp "$CI_DIR/scripts/check-transport-signatures.py" "$TMP/ws/RealityEngine_CI/scripts/"
  cp "$CI_DIR/config/transport-profile.json" "$TMP/ws/RealityEngine_CI/config/"
  cp "$WS/$ENTRY_REL" "$TMP/ws/$ENTRY_REL"
  local rel src
  for rel in "${SITES[@]}"; do
    src="$WS/$rel"
    [[ "$rel" == RealityEngine_CI/* ]] && src="$CI_DIR/${rel#RealityEngine_CI/}"
    mkdir -p "$(dirname "$TMP/ws/$rel")"
    cp "$src" "$TMP/ws/$rel"
  done
}
run() { RE_WORKSPACE="$TMP/ws" python3 "$TMP/ws/RealityEngine_CI/scripts/check-transport-signatures.py" 2>&1; }
expect_fail() {
  local name="$1" pattern="$2" out
  if out="$(run)"; then bad "$name: the gate passed"; elif grep -q -- "$pattern" <<<"$out"; then ok "$name"; else bad "$name: no '$pattern' in: $out"; fi
}

for rel in "$ENTRY_REL" "${SITES[@]}"; do
  [[ "$rel" == RealityEngine_CI/* ]] && continue
  if [[ ! -f "$WS/$rel" ]]; then
    echo "  skip: $rel is not checked out beside RealityEngine_CI"
    exit 0
  fi
done

fixture
if out="$(run)"; then ok "the committed profile, library and engines agree"; else bad "committed state: $out"; fi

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
sed -i.bak 's/ecdsa_secp256r1_sha256:ecdsa_secp384r1_sha384/ecdsa_secp384r1_sha384:ecdsa_secp256r1_sha256/' "$TMP/ws/$RUST_REL"
expect_fail "a Rust list that is not the entry" "RealityEngine_Rust"

fixture
sed -i.bak 's/:rsa_pkcs1_sha512"/"/' "$TMP/ws/$SCALA_PE_REL"
expect_fail "a Scala PE list that is not the entry" "perception-engine"

fixture
sed -i.bak 's/^PROFILE_SIGALGS = "ECDSA+SHA256:/PROFILE_SIGALGS = "ECDSA+SHA384:/' "$TMP/ws/RealityEngine_CI/scripts/lib/tls_front.py"
expect_fail "a Go lane front list that is not the entry" "tls_front.py PROFILE_SIGALGS"

fixture
sed -i.bak 's/val SignatureSchemes: String =/val Schemes: String =/' "$TMP/ws/$SCALA_RE_REL"
expect_fail "a Scala RE without the constant" "LaneTls.SignatureSchemes not found"

fixture
python3 - "$TMP/ws/RealityEngine_CI/config/transport-profile.json" <<'EOF'
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["tls"]["signatureAlgorithms"]["version"] = "0.0.1"; json.dump(d, open(p, "w"))
EOF
expect_fail "a profile version the library does not carry" "version"

fixture
rm "$TMP/ws/$ENTRY_REL"
expect_fail "a missing library entry" "missing"

fixture
sed -i.bak "s/^export const PROFILE_SIGALGS = 'ECDSA+SHA256:/export const PROFILE_SIGALGS = 'ECDSA+SHA384:/" \
  "$TMP/ws/RealityEngine_Manager/perception-engine/backend/src/laneTls.ts"
expect_fail "a TypeScript PE list that is not the entry" "TypeScript PE laneTls.ts"

fixture
sed -i.bak 's/^PROFILE_SIGALGS = "ECDSA+SHA256:/PROFILE_SIGALGS = "ed25519:/' "$TMP/ws/localAIStack/services/api/core/lane_tls.py"
expect_fail "a localAIStack list that is not the entry" "localAIStack"

fixture
sed -i.bak '/ClientSignatureAlgorithms/d' "$TMP/ws/localOpenClawStack/docker/browser/cdp-proxy-tls.conf"
expect_fail "an nginx conf that sets only one of its two lists" "1 of 2"

fixture
sed -i.bak 's/SignatureAlgorithms ECDSA+SHA256:/SignatureAlgorithms ECDSA+SHA1:ECDSA+SHA256:/' "$TMP/ws/localAssetStorageStack/dokieli/nginx.conf"
expect_fail "an nginx list that is not the entry" "dokieli nginx"

fixture
sed -i.bak '/^PROFILE_SIGALGS = /d' "$TMP/ws/RealityEngine_CI/scripts/lib/obs_front_conf.py"
expect_fail "a CI site without its constant" "obs_front_conf.py PROFILE_SIGALGS"

fixture
rm "$TMP/ws/localLangChainStack/lane_tls.py"
expect_fail "a sibling site that is not checked out" "localLangChainStack/lane_tls.py is missing"

printf '\n  %d passed, %d failed\n' "$PASS" "$FAIL"
[[ "$FAIL" -eq 0 ]]
