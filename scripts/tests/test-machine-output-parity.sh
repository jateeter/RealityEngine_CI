#!/usr/bin/env bash
# Unit tests for scripts/regression-machine-output-parity.py (#678): what is
# compared, and what is left out. No engine is started.
#
# Usage: bash scripts/tests/test-machine-output-parity.sh
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

python3 - "$CI_DIR/scripts/regression-machine-output-parity.py" <<'PY'
import importlib.util, sys

spec = importlib.util.spec_from_file_location("mop", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

passed = failed = 0
def check(label, got, want):
    global passed, failed
    if got == want:
        passed += 1; print(f"  PASS: {label}")
    else:
        failed += 1; print(f"  FAIL: {label}: expected {want!r}, got {got!r}")

def body(vector, merged, **extra):
    pick = {"id": extra.pop("id", "x"), "timestamp": extra.pop("ts", 1), "vector": vector,
            "metadata": extra.pop("metadata", {"combinedFrom": 2, "sources": ["a-out", "b-out"]})}
    return {"machineOutput": pick, "mergedOutput": merged}

base = m.comparable_step(body([1, 0], [1, 1]))
check("ids and timestamps are left out",
      m.same(base, m.comparable_step(body([1, 0], [1, 1], id="other", ts=99))), True)
check("a different pick differs",
      m.same(base, m.comparable_step(body([0, 1], [1, 1]))), False)
check("a different fold differs",
      m.same(base, m.comparable_step(body([1, 0], [1, 0]))), False)
check("the pick's metadata is compared",
      m.same(base, m.comparable_step(body([1, 0], [1, 1], metadata={"combinedFrom": 2, "sources": ["b-out", "a-out"]}))), False)
check("a clock is left out",
      m.same(m.comparable_step({"machineOutput": {"vector": [1], "clock": {"instance": "u1", "lamport": 3, "step": 2}}}),
             m.comparable_step({"machineOutput": {"vector": [1], "clock": {"instance": "u2", "lamport": 9, "step": 2}}})), True)
check("but the clock's step is compared",
      m.same(m.comparable_step({"machineOutput": {"vector": [1], "clock": {"step": 2}}}),
             m.comparable_step({"machineOutput": {"vector": [1], "clock": {"step": 3}}})), False)
check("numbers compare within tolerance", m.same([1.0, 0.1 + 0.2], [1, 0.3]), True)
check("a boolean is not a number", m.same([True], [1]), False)

same_runs = {"cpp-1": [base, base], "lsp-1": [base, base], "scala-1": [base, base]}
check("three runtimes agreeing: no difference", m.first_difference(same_runs), None)
split = dict(same_runs, **{"lsp-1": [base, m.comparable_step(body([0, 1], [1, 1]))]})
check("a 2-1 split is a difference at its step", m.first_difference(split), 1)
short = dict(same_runs, **{"scala-1": [base]})
check("a run that stopped early differs where it stops", m.first_difference(short), 1)

print(f"machine-output-parity: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
PY
