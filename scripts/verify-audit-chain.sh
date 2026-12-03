#!/bin/bash
# =============================================================================
# verify-audit-chain.sh
#
# PE->RE->PE semantic audit-chain e2e (roadmap milestone M5).
#
# Drives the Fall Detection confirmed-fall input sequence through every RE
# instance in the runtime registry and asserts the emitted
# re:SequenceObservation records join back to the corpus ABox IRIs with no
# name matching, per RealityEngine_Machines docs/SEMANTIC_AUDIT_CONTRACT.md:
#
#   1. a completed observation for fall-confirmed exists, ending at
#      #step-fall-conf-v6 / #out-fall-conf-out with actionCode
#      emergency-dispatch
#   2. every IRI on that record shares the machine's ABox base
#   3. no escalation action is dispatched from a determination that
#      contradicts re:EscalationDetermination (explicit non-RED status;
#      an unstated status is open-world consistent and only counted)
#
# Uses the dense `vector` input form — the one shape accepted by every
# engine (see RealityEngine_LSP#18 for the sparse/domain-vector gap).
#
# Usage:
#   ./scripts/verify-audit-chain.sh [--machine "Fall Detection"] [--warn-only]
#
# Env:
#   RE_REGISTRY_URL   registry endpoint (default: scripts/lib/registry-url.sh —
#                     .universe-registry-url, then :5999)
#   MACHINES_DIR      corpus checkout (default sibling RealityEngine_Machines)
#   FALL_INPUT_OFFSET input region offset (default 3813 — Fall Detection)
#   VECTOR_DIMENSION  dense vector length (default 7680)
#
# Exit: 0 chain verified (or skipped with --warn-only), 1 broken chain.
# =============================================================================
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/lib/registry-url.sh
source "$CI_DIR/scripts/lib/registry-url.sh"
REGISTRY_URL="$(registry_url)"
#
# MACHINES_REPO, not a corpus. This resolves repository-level artifacts —
# scripts/ and semantics/ — which a materialised corpus does not contain: it
# holds machines/ and a manifest, nothing else. Pointing this at a selected
# corpus breaks it outright.
#
# The distinction is documented in docs/MACHINES_DIR_SWEEP.md: MACHINES_DIR has
# meant the repo root, the machines/ directory, and localAIStack's own machines
# in different places, and four separate defects came out of it. MACHINES_DIR is
# still accepted here so existing callers and CI workflows keep working.
MACHINES_REPO="${MACHINES_REPO:-${MACHINES_DIR:-$(cd "$CI_DIR/.." && pwd)/RealityEngine_Machines}}"
MACHINES_DIR="$MACHINES_REPO"   # retained: existing references below
MACHINE_NAME="Fall Detection"
WARN_ONLY=false

while [ $# -gt 0 ]; do
  case "$1" in
    --machine) MACHINE_NAME="$2"; shift 2 ;;
    --warn-only) WARN_ONLY=true; shift ;;
    --help) sed -n '2,32p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

fail() {
  if [ "$WARN_ONLY" = true ]; then
    echo "audit-chain: WARN $1"
    exit 0
  fi
  echo "audit-chain: FAIL $1" >&2
  exit 1
}

# shellcheck source=lib/lane-get.sh
. "$CI_DIR/scripts/lib/lane-get.sh"
registry_json="$(lane_get "$REGISTRY_URL" -f --max-time 5 || true)"
if [ -z "$registry_json" ]; then
  fail "registry unreachable at $REGISTRY_URL"
fi

set +e
REGISTRY_JSON="$registry_json" CI_DIR="$CI_DIR" python3 - "$MACHINE_NAME" "$MACHINES_DIR" <<'PYEOF'
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

machine_name, machines_dir = sys.argv[1], sys.argv[2]
registry = json.loads(os.environ["REGISTRY_JSON"])
instances = [i for i in registry.get("instances", []) if i.get("re_url") and i.get("role") != "follower"]
if not instances:
    print("audit-chain: no registry instances")
    raise SystemExit(1)

offset = int(os.environ.get("FALL_INPUT_OFFSET", "3813"))
dimension = int(os.environ.get("VECTOR_DIMENSION", "7680"))
# Confirmed fall: motion onset -> sustained -> severe -> post-impact stillness
# onset -> sustained -> very-sustained.
TICKS = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2), (3, 3)]
ESCALATION_ACTIONS = {"emergency-dispatch", "urgent-intervention"}


sys.path.insert(0, os.path.join(os.environ.get("CI_DIR", "."), "scripts", "lib"))
from re_tls import tls_context  # noqa: E402

_TLS = tls_context()


def call(url, payload=None, timeout=120):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout, context=_TLS) as resp:
        return json.loads(resp.read())


expected = None
manifest_path = os.path.join(machines_dir, "semantics", "abox-manifest.json")
if os.path.exists(manifest_path):
    with open(manifest_path) as handle:
        manifest = json.load(handle)
    for entry in manifest.get("machines", {}).values():
        if entry.get("name") == machine_name:
            expected = str(entry.get("iri", "")).split("#")[0]
            break

failures = []
unmeasurable = []
for inst in instances:
    label = inst.get("id") or inst.get("engine") or inst["re_url"]
    re_url = inst["re_url"].rstrip("/")
    try:
        # Snapshot the buffer BEFORE driving, and measure only what this drive
        # added.
        #
        # POST /api/reset does not clear the semantic audit ring buffer on any
        # runtime, so the buffer is cumulative across every drive the process
        # has served. Measured: three consecutive runs of this script left lsp
        # and scala reporting the confirmed-fall path three times over, counts
        # climbing 14 -> 28 -> 42, and cpp reporting 89 observations of which
        # thirteen were repeats of fall-conf-v1 left by unrelated earlier
        # pushes. The invariant still held every time, so the failure was not
        # that the gate went red — it was that the numbers it printed described
        # the process's whole history while reading as one drive's result.
        #
        # Records are compared whole rather than by index: the buffer is a ring
        # and evicts under pressure, so "everything after position N" stops
        # being meaningful exactly when the buffer is busiest.
        try:
            seen_before = {
                json.dumps(r, sort_keys=True)
                for r in (call(f"{re_url}/api/audit/semantics?limit=1000").get("records") or [])
            }
        except (urllib.error.URLError, OSError, ValueError):
            seen_before = set()

        for motion, stillness in TICKS:
            vector = [0.0] * dimension
            vector[offset] = float(motion)
            vector[offset + 1] = float(stillness)
            call(f"{re_url}/api/perceive", {
                "vector": vector,
                "matchAlgorithm": "equals",
                "includeMachineResults": False,
                "includePerceptualSpace": False,
            })
        audit = call(f"{re_url}/api/audit/semantics?limit=1000")
        audit = {
            "records": [
                r for r in (audit.get("records") or [])
                if json.dumps(r, sort_keys=True) not in seen_before
            ]
        }
    except (urllib.error.URLError, OSError, ValueError) as exc:
        # Unreachable is not an incomplete chain. The engine produced no
        # evidence either way, so it is reported separately rather than as a
        # semantic-audit finding against the runtime.
        unmeasurable.append(f"{label}: audit surface unreachable ({exc})")
        continue

    records = audit.get("records", [])
    mine = [r for r in records if r.get("machineName") == machine_name]
    completed = [r for r in mine
                 if r.get("completed") in (True, "true")
                 and r.get("sequenceId") == "fall-confirmed"]
    if not completed:
        failures.append(f"{label}: no completed fall-confirmed observation "
                        f"({len(mine)} records for '{machine_name}')")
        continue
    rec = completed[-1]

    # Invariant 1 — the chain terminates at the corpus's confirmed-fall step.
    if not str(rec.get("stepIri")).endswith("#step-fall-conf-v6"):
        failures.append(f"{label}: terminal stepIri is {rec.get('stepIri')}")
    if not str(rec.get("determinationIri")).endswith("#out-fall-conf-out"):
        failures.append(f"{label}: determinationIri is {rec.get('determinationIri')}")
    if rec.get("actionCode") != "emergency-dispatch":
        failures.append(f"{label}: actionCode is {rec.get('actionCode')}")

    # Invariant 2 — every IRI on the record shares the machine's ABox base.
    bases = {str(rec.get(key)).split("#")[0]
             for key in ("machineIri", "sequenceIri", "stepIri", "determinationIri")}
    if len(bases) != 1:
        failures.append(f"{label}: IRI bases disagree: {sorted(bases)}")
    elif expected and bases != {expected}:
        failures.append(f"{label}: IRI base {bases.pop()} != corpus manifest {expected}")

    # Invariant 3 — no escalation action is dispatched from a determination
    # that contradicts re:EscalationDetermination.  The axiom is open-world:
    # an unstated RAG status is not a contradiction (a reasoner infers RED),
    # so only an explicit non-RED value is a violation.  Unstated statuses are
    # reported as a data-quality count, not a failure.
    unstated = 0
    for r in records:
        if r.get("actionCode") not in ESCALATION_ACTIONS:
            continue
        rag = r.get("ragStatus")
        if rag is None or rag == "":
            unstated += 1
        elif rag != "RED":
            failures.append(f"{label}: {r.get('actionCode')} dispatched from "
                            f"ragStatus={rag} "
                            f"({r.get('machineName')}/{r.get('sequenceId')})")
            break

    steps = [r["stepId"] for r in mine if r.get("sequenceId") == "fall-confirmed"]
    note = f"; {unstated} escalation determination(s) with no stated RAG status" if unstated else ""
    print(f"audit-chain: {label}: {len(mine)} observation(s); "
          f"confirmed-fall path {' -> '.join(steps)}{note}")

if unmeasurable:
    for line in unmeasurable:
        print(f"audit-chain: UNMEASURABLE — {line}")
    print("audit-chain: UNMEASURABLE — the chain could not be read on every "
          "runtime, so no completeness verdict can be formed. This is a harness "
          "or availability finding, not an incomplete audit chain.")
    raise SystemExit(1)

if failures:
    for line in failures:
        print(f"audit-chain: {line}")
    raise SystemExit(1)
measured = len(instances) - len(unmeasurable)
print(f"audit-chain: OK ({measured} engine(s) produced a complete, "
      f"corpus-joined evidence chain)")
PYEOF
status=$?
set -e
if [ $status -ne 0 ]; then
  fail "audit chain not established — see the verdict above (incomplete and UNMEASURABLE are different findings)"
fi
