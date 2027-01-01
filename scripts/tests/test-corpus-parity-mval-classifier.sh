#!/usr/bin/env bash
# Unit tests for non_binary_reason in scripts/regression-corpus-parity-loop.py.
#
# The sweep labels a machine that declares bitsPerElement > 1 with what its
# alphabet is (it is tested like any other since 2027-01-01). Until RealityEngine_Machines#603 the reason counted only values above 1,
# so a scalar machine (thresholds such as 0.45005) or IFRS's ternary {0, 0.5, 1}
# was reported as "all declared values 0/1" — Boolean in use — and an issue was
# filed proposing to re-declare 294 such machines as 1-bit. These pin the three
# answers apart, and that the don't care -1 is not counted as a letter.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

python3 - "$CI_DIR/scripts/regression-corpus-parity-loop.py" <<'PYEOF'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("loop", sys.argv[1])
loop = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(__import__("pathlib").Path(sys.argv[1]).parent / "lib"))
spec.loader.exec_module(loop)

def machine(bits, elements, outputs, fixtures=()):
    return {"perceptualMapping": {"input": {"offset": 0, "length": len(elements)},
                                  "output": {"offset": 8, "length": len(outputs)},
                                  "bitsPerElement": bits},
            "sequences": [{"events": [{"elements": elements,
                                       "outputEvents": [{"vector": outputs}]}]}],
            "inputSequences": [{"events": [list(f)]} for f in fixtures]}

cases = [
    ("1-bit machine is binary",
     machine(1, [{"value": 1}, {"value": 0}], [1, 0]), None),
    ("wide, Boolean in use, don't care not counted",
     machine(8, [{"value": 1, "comparatorType": "equals"}, {"value": -1}], [1, 0], [(1, 0)]),
     "bitsPerElement=8, all declared values 0/1"),
    ("IFRS ternary letter and output 0.5",
     machine(8, [{"value": 0.5, "comparatorType": "equals"}, {"value": -1}], [0.5, 0.0], [(0.5, 0.0)]),
     "bitsPerElement=8, 3 fractional declared value(s) in (0,1)"),
    ("scalar threshold only",
     machine(8, [{"value": 1, "threshold": 0.45005, "comparatorType": "threshold"}], [1]),
     "bitsPerElement=8, 1 fractional declared value(s) in (0,1)"),
    ("scalar stimulus only",
     machine(8, [{"value": 1}], [1], [(0.62,)]),
     "bitsPerElement=8, 1 fractional declared value(s) in (0,1)"),
    ("above 1 wins over fractional",
     machine(4, [{"value": 2}, {"value": 0.5}], [4, 0]),
     "bitsPerElement=4, 2 declared value(s) above 1"),
]
fail = 0
for name, m, want in cases:
    got = loop.non_binary_reason(m)
    ok = got == want
    fail += not ok
    print(f"  {'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n        expected: {want}\n        actual:   {got}"))

# Resume over a results file mixing a pre-2027-01-01 `non-binary` row (set aside,
# never tested) with current verdicts: the set-aside machine is not complete,
# and the listing is the latest verdict per tested multi-valued index.
import json, tempfile, pathlib
with tempfile.TemporaryDirectory() as d:
    results = pathlib.Path(d) / "corpus-parity-loop.jsonl"
    rows = [{"index": 1, "status": "pass"},
            {"index": 2, "status": "non-binary", "nonBinary": "bitsPerElement=8, ..."},
            {"index": 3, "status": "fail", "multiValued": "bitsPerElement=8, fractional",
             "machineFile": "a.json"},
            {"index": 3, "status": "pass", "multiValued": "bitsPerElement=8, fractional",
             "machineFile": "a.json"},
            {"index": 4, "status": "pass", "multiValued": "bitsPerElement=4, above 1",
             "machineFile": "b.json"}]
    results.write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
    resume_cases = [
        ("legacy non-binary row is not complete on resume",
         loop.completed_indices(results), {1, 3, 4}),
        ("listing is latest verdict per tested multi-valued index",
         [(m["index"], m["status"]) for m in loop.multi_valued_listing(results)],
         [(3, "pass"), (4, "pass")]),
    ]
for name, got, want in resume_cases:
    ok = got == want
    fail += not ok
    print(f"  {'PASS' if ok else 'FAIL'}: {name}" + ("" if ok else f"\n        expected: {want}\n        actual:   {got}"))
total = len(cases) + len(resume_cases)
print(f"\n{total - fail} passed, {fail} failed")
sys.exit(1 if fail else 0)
PYEOF
