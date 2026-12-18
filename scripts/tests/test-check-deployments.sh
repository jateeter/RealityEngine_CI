#!/usr/bin/env bash
# Offline unit tests for scripts/check-deployments.sh (RealityEngine_CI#1083):
#   1. Verifies check-deployments.sh passes on the pinned RealityEngine_Machines checkout.
#   2. Verifies a synthetic PRODUCTION deployment passes cleanly and lists pre-deployment domains.
#   3. Seeds a 1-byte drift on the PRODUCTION deployed runtime machine and asserts check-deployments.sh fails.
set -euo pipefail

CI_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
MACHINES_DIR="${MACHINES_DIR:-$CI_DIR/../RealityEngine_Machines}"
PASS=0
FAIL=0

assert_eq() {
  if [ "$1" = "$2" ]; then
    echo "  PASS: $3"
    PASS=$((PASS + 1))
  else
    echo "  FAIL: $3 (expected '$2', got '$1')"
    FAIL=$((FAIL + 1))
  fi
}

assert_contains() {
  case "$1" in
    *"$2"*)
      echo "  PASS: $3"
      PASS=$((PASS + 1))
      ;;
    *)
      echo "  FAIL: $3 (missing '$2')"
      echo "        actual: $1"
      FAIL=$((FAIL + 1))
      ;;
  esac
}

echo "1. Pinned RealityEngine_Machines checkout"
OUT="$(bash "$CI_DIR/scripts/check-deployments.sh" --machines "$MACHINES_DIR" 2>&1)"
RC=$?
assert_eq "$RC" "0" "check-deployments.sh exits 0 on pinned RealityEngine_Machines"
assert_contains "$OUT" "deployments: OK" "reports OK summary"

echo "2. Synthetic PRODUCTION deployment + pre-deployment domain + seeded drift"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

python3 - "$MACHINES_DIR" "$TMP" <<'PY'
import hashlib, json, shutil, sys
from pathlib import Path

src_machines = Path(sys.argv[1])
repo = Path(sys.argv[2])

# Reuse real scripts from RealityEngine_Machines so we test the real code path.
shutil.copytree(src_machines / "scripts/domain-approval", repo / "scripts/domain-approval")
for helper in ("factory_paths.py", "voting_set.py", "engine_tls.py"):
    if (src_machines / "scripts" / helper).is_file():
        shutil.copy2(src_machines / "scripts" / helper, repo / "scripts" / helper)
# Minimal corpus_contract.py stub (real corpus_contract.py has its own contract suite).
(repo / "scripts/corpus_contract.py").write_text("def validate(repo):\n    return None\n")

(repo / "domains").mkdir(parents=True)
(repo / "domains/domain-manifest.json").write_text(json.dumps({
    "domains": {
        "unit": {"status": "accepted"},
        "predeploy": {"status": "accepted"},
    }
}))

m1 = repo / "machines/domains/unit/One.json"
m1.parent.mkdir(parents=True)
m1.write_text(json.dumps({
    "version": "1.0.0",
    "machine": {
        "id": "One", "name": "One",
        "metadata": {"category": "unit"},
        "sequences": [{"id": "s1"}],
        "perceptualMapping": {"output": {"offset": 0, "length": 1}},
    },
}))

other = repo / "machines/domains/predeploy/Other.json"
other.parent.mkdir(parents=True)
other.write_text(json.dumps({
    "version": "1.0.0",
    "machine": {
        "id": "Other", "name": "Other",
        "metadata": {"category": "predeploy"},
        "sequences": [{"id": "s1"}],
        "perceptualMapping": {"output": {"offset": 1, "length": 1}},
    },
}))

sys.path.insert(0, str(repo / "scripts/domain-approval"))
import deployment

payload_path, manifest = deployment.package(repo, "unit", "1.0.0", "PRODUCTION", m1.parent, write=True)
ev_path = repo / "machine_factory/domains/unit/deployments/1.0.0/approval-evidence.json"
ev_path.write_text(json.dumps({
    "schemaVersion": "1.0.0",
    "state": "APPROVED_MERGED",
    "domain": "unit",
    "version": "1.0.0",
    "candidateMachines": {"domains/unit/One.json": deployment.filehash(m1)},
}))
deployment.deploy(repo, payload_path, ev_path, waiver_path=None, write=True, production_verifier=lambda r: None)
PY

set +e
OUT_CLEAN="$(bash "$CI_DIR/scripts/check-deployments.sh" --machines "$TMP" 2>&1)"
RC_CLEAN=$?
set -e
assert_eq "$RC_CLEAN" "0" "clean synthetic PRODUCTION deployment passes"
assert_contains "$OUT_CLEAN" "VERIFIED             unit 1.0.0" "lists verified PRODUCTION deployment"
assert_contains "$OUT_CLEAN" "predeploy" "lists pre-deployment domain without failing"

# Seed a 1-byte drift on the deployed PRODUCTION machine.
printf '\n' >> "$TMP/machines/domains/unit/One.json"
set +e
OUT_DRIFT="$(bash "$CI_DIR/scripts/check-deployments.sh" --machines "$TMP" 2>&1)"
RC_DRIFT=$?
set -e
if [ "$RC_DRIFT" -ne 0 ]; then
  echo "  PASS: seeded PRODUCTION drift exits non-zero ($RC_DRIFT)"
  PASS=$((PASS + 1))
else
  echo "  FAIL: seeded PRODUCTION drift unexpectedly exited 0"
  FAIL=$((FAIL + 1))
fi
assert_contains "$OUT_DRIFT" "Deployed runtime has drifted" "reports drift diagnostic"

echo "Summary: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
