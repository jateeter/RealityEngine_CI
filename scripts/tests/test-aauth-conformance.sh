#!/usr/bin/env bash
# AAUTH-03 (CI#1117): the AAuth conformance gate runs the community and profile
# vectors against the suite's implementations and fails closed.
#
# 1. The gate passes on the workspace's sibling checkouts (hosted CI checks out
#    localAssetStorageStack and localLangChainStack beside this repository).
# 2. The profile vectors reproduce from their generator byte for byte.
# 3. Fail-closed: a verifier that accepts everything, a missing implementation,
#    an adapter that crashes, a tampered vendored vector and a pending vector
#    with no AAuth item each make the gate fail.
#
# Needs node (the lifecycle adapter and the generator) and a python with
# `cryptography` (AAUTH_CRYPTO_PYTHON, default python3) for localLangChainStack.
set -uo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ROOT="${AAUTH_CONFORMANCE_ROOT:-$(dirname "$CI_DIR")}"
GATE="$CI_DIR/conformance/aauth/harness/run_vectors.py"
pass=0
fail=0
ok() { pass=$((pass + 1)); echo "  ok   $1"; }
bad() { fail=$((fail + 1)); echo "  FAIL $1"; }

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# 1. The real implementations.
if out="$(python3 "$GATE" --root "$ROOT" --report "$tmp/report.json" 2>&1)"; then
  ok "gate passes on the sibling checkouts"
else
  bad "gate on the sibling checkouts"
  echo "$out" | sed 's/^/       /'
fi
if python3 - "$tmp/report.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
assert r["claim"] == "conformant to AAuth draft 00 (self-tested)"
assert r["adapterSelection"] == "all", r["adapterSelection"]
assert set(r["adapters"]) == {"lass-jose", "llcs-capability", "ci-mission-export", "ci-mcp-requirement", "ci-front-verifier"}, r["adapters"]
assert r["vendor"]["commit"] == "5aff16d165c07efd978762e750390ced6b4a9eb7"
assert all(p["owner"].startswith("AAUTH-") for p in r["pendingProfileVectors"])
profile = [x for x in r["results"] if x["case"].startswith("profile/")]
assert profile and all(x["outcome"] == "pass" for x in profile)
PY
then ok "report: claim, all adapters, pinned commit, every profile vector graded"
else bad "report shape"; fi

# 2. Reproducible profile vectors.
if node "$CI_DIR/conformance/aauth/harness/gen_profile_vectors.mjs" --check >/dev/null 2>&1; then
  ok "profile vectors reproduce from the generator"
else
  bad "profile vectors are stale (rerun gen_profile_vectors.mjs)"
fi

# 3. Fail closed. A copy of conformance/ under a fake CI checkout, so the
#    vectors can be tampered with, and a fake workspace for the implementations.
fake_ci="$tmp/ci"
mkdir -p "$fake_ci"
cp -R "$CI_DIR/conformance" "$fake_ci/conformance"
ln -s "$CI_DIR/mcp" "$fake_ci/mcp"
ln -s "$CI_DIR/scripts" "$fake_ci/scripts"
fake_gate="$fake_ci/conformance/aauth/harness/run_vectors.py"

ws="$tmp/ws"
mkdir -p "$ws/localAssetStorageStack/lifecycle/src"
ln -s "$ROOT/localLangChainStack" "$ws/localLangChainStack"
expect_fail() { # label, pattern, gate args...
  local label="$1" pattern="$2"; shift 2
  local out
  if out="$(python3 "$@" 2>&1)"; then
    bad "$label: gate passed"
  elif grep -q -- "$pattern" <<<"$out"; then
    ok "$label"
  else
    bad "$label: failed without naming it ($pattern)"
    echo "$out" | tail -5 | sed 's/^/       /'
  fi
}

# A JWS verifier that accepts everything.
cat > "$ws/localAssetStorageStack/lifecycle/src/jose.js" <<'JS'
export function verify() { return { header: {}, payload: {} }; }
export function validatePublicJwk(jwk) { return jwk; }
export function thumbprint() { return 'x'; }
JS
expect_fail "an accept-everything verifier fails" "accepted what it must refuse" \
  "$fake_gate" --root "$ws" --adapter lass-jose

# An adapter whose library does not load.
echo "throw new Error('boom');" > "$ws/localAssetStorageStack/lifecycle/src/jose.js"
expect_fail "a crashing adapter fails" "adapter exited" "$fake_gate" --root "$ws" --adapter lass-jose

# A missing implementation is a failure, not a skip.
rm "$ws/localAssetStorageStack/lifecycle/src/jose.js"
expect_fail "a missing implementation fails" "not found" "$fake_gate" --root "$ws" --adapter lass-jose

# Selecting only adapters that grade no profile vector fails.
expect_fail "profile vectors left ungraded fail" "graded by no selected implementation" \
  "$fake_gate" --root "$ROOT" --adapter ci-mission-export

# A vendored vector changed by one byte.
v="$fake_ci/conformance/aauth/vendor/aauth-go-v0.3.0/jwk-thumbprint.json"
cp "$v" "$tmp/thumb.json"
printf ' ' >> "$v"
expect_fail "a tampered vendored vector fails" "differs from its pinned sha256" "$fake_gate" --root "$ROOT"
cp "$tmp/thumb.json" "$v"

# A pending profile vector that names no AAuth item.
pv="$fake_ci/conformance/aauth/vectors/profile-negative.json"
python3 - "$pv" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["pending"][0]["owner"] = "later"
json.dump(d, open(sys.argv[1], "w"), indent=2)
PY
expect_fail "a pending vector without an AAuth item fails" "names no AAuth item" "$fake_gate" --root "$ROOT"

echo "aauth-conformance: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
