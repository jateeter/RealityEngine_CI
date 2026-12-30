#!/usr/bin/env bash
# Unit tests for the fixture-status derivation in scripts/regression-arbiter.py.
#
# The stage used to hardcode `9a: asserted` and set `9b: asserted` whenever the
# replay loop had run, regardless of whether anything was measured. Run
# 20260817T035849Z reported both as asserted while one runtime emitted no
# arbitration records at all and no 9b contribution landed on any runtime
# (jateeter/RealityEngine_CI#135). These tests pin the rule that an empty result
# set can never be reported as asserted.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOOL="$CI_DIR/scripts/regression-arbiter.py"

PASS=0; FAIL=0
assert_eq() {
  if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1))
  else echo "  FAIL: $3"; echo "        expected: $2"; echo "        actual:   $1"; FAIL=$((FAIL+1)); fi
}

echo "== fixture_status: observation, not attempt =="

run_py() { python3 - "$TOOL" "$@"; }

status_of() {
  run_py <<'PYEOF' "$1" "$2"
import importlib.util, sys
spec = importlib.util.spec_from_file_location("arb", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
print(mod.fixture_status(int(sys.argv[2]), int(sys.argv[3])))
PYEOF
}

assert_eq "$(status_of 3 3)" "asserted" "every reachable runtime observed -> asserted"
assert_eq "$(status_of 2 3)" "partial"  "some runtimes observed -> partial"
assert_eq "$(status_of 0 3)" "not-run"  "no runtime observed -> not-run, never asserted"
assert_eq "$(status_of 0 0)" "not-run"  "no reachable runtimes -> not-run"
assert_eq "$(status_of 4 3)" "asserted" "more observations than expected still asserted"

echo
echo "== observed_counts: what counts as an observation =="

# The instance list arrives on stdin, so this helper cannot itself be a heredoc
# — the heredoc would be stdin and the JSON would never reach it.
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cat > "$TMP/counts.py" <<'PYEOF'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("arb", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
print(json.dumps(mod.observed_counts(json.load(sys.stdin)), sort_keys=True))
PYEOF

counts() { python3 "$TMP/counts.py" "$TOOL"; }

# The shape observed in run 20260817T035849Z: 9a on two of three runtimes, and
# 9b executed everywhere but landing no cells anywhere.
REAL_SHAPE='[
  {"instance":"cpp:cpp-1","reachable":true,"fixture9a":{},
   "fixture9b":[{"cells":{},"provider":"acp"}]},
  {"instance":"lsp:lsp-1","reachable":true,"fixture9a":{"16930":0,"16931":0},
   "fixture9b":[{"cells":{},"provider":"acp"}]},
  {"instance":"scala:scala-1","reachable":true,"fixture9a":{"16930":0,"16931":0},
   "fixture9b":[{"provider":"acp","status":"unavailable"}]}
]'
assert_eq "$(printf '%s' "$REAL_SHAPE" | counts)" \
  '{"9a": 2, "9b": 0, "reachable": 3}' \
  "the reported run: 9a seen twice, 9b never, three reachable"

# An unreachable instance is not part of the denominator: a runtime that never
# answered cannot make a fixture look partial.
UNREACHABLE='[
  {"instance":"cpp:cpp-1","reachable":false},
  {"instance":"lsp:lsp-1","reachable":true,"fixture9a":{"16930":0},
   "fixture9b":[{"cells":{"16936":1},"provider":"acp"}]}
]'
assert_eq "$(printf '%s' "$UNREACHABLE" | counts)" \
  '{"9a": 1, "9b": 1, "reachable": 1}' \
  "unreachable instances are excluded from the denominator"

# A populated cell is the observation. An empty dict is not.
POPULATED='[
  {"instance":"a","reachable":true,"fixture9a":{"16930":0},
   "fixture9b":[{"cells":{},"provider":"acp"},{"cells":{"16936":0},"provider":"acp"}]}
]'
assert_eq "$(printf '%s' "$POPULATED" | counts)" \
  '{"9a": 1, "9b": 1, "reachable": 1}' \
  "one populated case is enough for 9b to count as observed"

echo
echo "== unrankedLive: live provider-unranked fold inventory (#1248) =="

cat > "$TMP/unranked_live.py" <<'PYEOF'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("arb", sys.argv[1])
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
mode = sys.argv[2]
data = json.load(sys.stdin)
if mode == "extract":
    print(json.dumps(mod.extract_unranked_fold_providers(data)))
elif mode == "summarize":
    print(json.dumps(mod.summarize_unranked_live(data), sort_keys=True))
PYEOF

unranked_extract() { python3 "$TMP/unranked_live.py" "$TOOL" extract; }
unranked_summarize() { python3 "$TMP/unranked_live.py" "$TOOL" summarize; }

CONTENTION_PAYLOAD='{
  "folds": [
    {"cell": 50, "resolution": "declared-rule", "rule": "PRECEDENCE", "source": {"provider": "acp"}},
    {"cell": 51, "resolution": "osre-fold", "operator": "or", "source": {"provider": "sensor"}},
    {"cell": 53, "resolution": "osre-fold", "declaredRule": "PRECEDENCE", "review": "provider-unranked", "source": {"provider": "synthetic"}},
    {"cell": 55, "resolution": "osre-fold", "declaredRule": "PRECEDENCE", "review": "provider-unranked", "source": {"provider": "mqtt"}},
    {"cell": 56, "resolution": "osre-fold", "declaredRule": "PRECEDENCE", "review": "provider-unranked", "source": {"provider": "MQTT"}},
    {"cell": 57, "resolution": "osre-fold", "declaredRule": "PRECEDENCE", "review": "provider-unranked", "source": {"provider": "a2a"}}
  ]
}'
assert_eq "$(printf '%s' "$CONTENTION_PAYLOAD" | unranked_extract)" \
  '["a2a", "mqtt", "synthetic"]' \
  "extracts distinct lowercased providers only from review=provider-unranked folds"

assert_eq "$(printf '%s' '{"folds": []}' | unranked_extract)" \
  '[]' \
  "empty folds yields empty list"

assert_eq "$(printf '%s' '[]' | unranked_extract)" \
  '[]' \
  "bare empty list yields empty list"

BY_VOTER='{
  "cpp:cpp-1": ["synthetic", "mqtt"],
  "lsp:lsp-1": ["mqtt", "synthetic"],
  "scala:scala-1": ["synthetic"],
  "rust:rust-1": ["bacnet", "synthetic"],
  "go:go-1": []
}'
assert_eq "$(printf '%s' "$BY_VOTER" | unranked_summarize)" \
  '{"byInstance": {"cpp:cpp-1": ["mqtt", "synthetic"], "go:go-1": [], "lsp:lsp-1": ["mqtt", "synthetic"], "rust:rust-1": ["bacnet", "synthetic"], "scala:scala-1": ["synthetic"]}, "providers": ["bacnet", "mqtt", "synthetic"]}' \
  "summarizes union and per-voter sorted provider sets across all five voters"

echo
echo "Totals: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
