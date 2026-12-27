#!/usr/bin/env bash
# Unit tests for scripts/lib/step_ratio_gate.py, the corpus sweep's per-runtime
# step-cost gate (RealityEngine_CI#1167).
#
# The sweep found Scala at 3.1x and lsp at 3.8x the fastest runtime's per-step
# push time only because someone read the log. These pin when the gate fails:
# a ratio over the ceiling held for a whole window, above the absolute floor;
# and when it must not: one slow iteration, a large ratio of small times, or
# the gate turned off.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

python3 - "$CI_DIR/scripts/lib" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
import step_ratio_gate as G

def record(**ms_per_step):
    """An iteration record whose runtimes took 10 steps at the given ms/step."""
    return {"stepBreakdown": {rt: {"steps": 10, "push": ms * 10 / 1000.0}
                              for rt, ms in ms_per_step.items()}}

def run(gate, rows):
    readings = [gate.observe(i, r) for i, r in enumerate(rows, start=1)]
    return readings

failures = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)

# Reading one record.
r = record(cpp=100, lsp=300, go=50)
check("ms/step from push and steps", G.push_ms_per_step(r) == {"cpp": 100.0, "lsp": 300.0, "go": 50.0})
check("ratio to the fastest", G.ratios_to_fastest(G.push_ms_per_step(r)) == {"cpp": 2.0, "lsp": 6.0, "go": 1.0})
check("a runtime with no steps is left out",
      G.push_ms_per_step({"stepBreakdown": {"cpp": {"steps": 0, "push": 1.0}}}) == {})
check("one runtime has no ratio", G.ratios_to_fastest({"cpp": 10.0}) == {})

# A sustained breach fails, and names the runtime and where it started.
gate = G.StepRatioGate(ceiling=3.5, floor_ms=50, window=5)
readings = run(gate, [record(cpp=100, go=100, lsp=400)] * 6)
check("breach needs a full window", readings[3]["breaching"] == [] and readings[4]["breaching"] == ["lsp"])
check("sustained breach fails the gate", gate.failed and set(gate.breaches) == {"lsp"})
check("breach records first position and count",
      gate.breaches["lsp"]["firstPosition"] == 5 and gate.breaches["lsp"]["iterations"] == 2)
check("summary verdict fail with worst ratio",
      gate.summary()["verdict"] == "fail" and gate.summary()["worstMedianRatio"]["lsp"] == 4.0)

# One slow iteration in the window does not fail it: the median holds.
gate = G.StepRatioGate(ceiling=3.5, floor_ms=50, window=5)
run(gate, [record(cpp=100, lsp=200)] * 4 + [record(cpp=100, lsp=2000)] + [record(cpp=100, lsp=200)] * 4)
check("a single spike does not fail", not gate.failed and gate.summary()["verdict"] == "pass")

# A large ratio of small times does not fail: the floor holds.
gate = G.StepRatioGate(ceiling=3.5, floor_ms=50, window=5)
run(gate, [record(cpp=5, lsp=40)] * 8)
check("under the floor does not fail", not gate.failed and gate.worst["lsp"] == 8.0)

# The same times above the floor do.
gate = G.StepRatioGate(ceiling=3.5, floor_ms=50, window=5)
run(gate, [record(cpp=20, lsp=160)] * 5)
check("over the floor fails", gate.failed)

# Ceiling 0 turns it off, but the ratios are still recorded.
gate = G.StepRatioGate(ceiling=0, floor_ms=50, window=5)
run(gate, [record(cpp=100, lsp=1000)] * 6)
check("ceiling 0 is off", not gate.failed and gate.summary()["verdict"] == "off"
      and gate.summary()["worstMedianRatio"]["lsp"] == 10.0)

# Run 20261224T143824Z's own numbers (RealityEngine_CI#1167, from the table):
# lsp at 172 vs 5 ms with 3 machines, and Scala at ~3.1x from position 960.
gate = G.StepRatioGate()
run(gate, [record(cpp=5, go=7, rust=6, scala=23, lsp=172)] * 5)
check("default gate catches the old lsp fixed cost", gate.failed and "lsp" in gate.breaches)

if failures:
    print(f"\n{len(failures)} failure(s)")
    sys.exit(1)
print("\nstep ratio gate: all cases pass")
PYEOF
