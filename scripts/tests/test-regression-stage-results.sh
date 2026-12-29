#!/usr/bin/env bash
# Unit tests for stage results in the regression report (RealityEngine_CI#350).
#
# summary.md listed nine fixed sections, while regression-test.sh runs about
# twenty stages. On 2026-10-01 export-parity and reset-contract failed; every
# listed section read `passed`, so the issue filer had no failing stage to name
# and filed the run as "Regression failure: unspecified", as it had every night
# since 2026-09-11.
#
# This drives the real run_stage, the real regression-report.py and the real
# issue-filer parser end to end over a fabricated run directory.
#
# run_stage is eval'd from regression-test.sh and calls stubs defined here.
# shellcheck disable=SC2034,SC2329
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REPORT="$CI_DIR/scripts/regression-report.py"
FILER="$CI_DIR/scripts/lib/regression-issue-filer.mjs"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PASS=0; FAIL=0
check() { if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1)); else echo "  FAIL: $3"; echo "        expected: $2"; echo "        actual:   $1"; FAIL=$((FAIL+1)); fi; }

signature() {  # <summary.md> -> the issue filer's failure signature
  node --input-type=module -e "
    import { readFileSync } from 'node:fs';
    import { parseFailingStages, failureSignature } from '$FILER';
    console.log(failureSignature(parseFailingStages(readFileSync('$1', 'utf8'))));"
}

# A run directory whose section reports all pass, as on 2026-10-01.
make_run() {
  local dir="$1"
  mkdir -p "$dir/reports" "$dir/responses/trajectory-parity" "$dir/responses/universal-vectors"
  echo '{"runId":"test-run","status":"failed","builds":[]}' > "$dir/manifest.json"
  echo '{"ok":true,"status":"passed","failures":[]}' > "$dir/reports/service-inventory.json"
  echo '{"ok":true,"status":"passed","failures":[]}' > "$dir/responses/trajectory-parity/trajectory-summary.json"
  echo '{"ok":true,"status":"passed","failures":[]}' > "$dir/responses/universal-vectors/summary.json"
  echo '{"ok":true,"status":"passed","failures":[]}' > "$dir/reports/mcp-smoke.json"
}
report() { python3 "$REPORT" --run-dir "$1" --history-dir "$TMP/history" >/dev/null; }

echo "run_stage records every outcome"
RUN_DIR="$TMP/run-stage"
eval "$(sed -n '/^run_stage() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
log() { :; }
STAGE_FAILURES=()
run_stage "export-parity" false
run_stage "trajectory-parity" true
check "$(cat "$RUN_DIR/reports/stage-results.tsv")" "$(printf 'export-parity\tfailed\t1\texit 1\ntrajectory-parity\tpassed\t0\t')" \
  "one line per stage: name, outcome, exit, reason"
check "${STAGE_FAILURES[*]}" "export-parity" "STAGE_FAILURES still collects the failure"

echo "run_stage records what a stage that exited 0 actually did (#1214)"
RUN_DIR="$TMP/run-outcomes"; mkdir -p "$RUN_DIR/reports"
STAGE_FAILURES=()
skips() { echo '{"status":"skipped","reason":"not requested; pass --arbiter-sweep"}' > "$RUN_DIR/reports/arbiter-sweep-skipped.json"; }
not_applicable() { echo '{"result":"not-applicable","reason":"no lifecycle starter key in the dev secrets home"}' > "$RUN_DIR/reports/frame-starter.json"; }
hollow_restart() { echo '{"result":"pass","notEvaluated":["restart: cpp-1 store not found","restart: go-1 store not found"],"skippedLegs":["restart: cpp-1 store not found","restart: go-1 store not found"]}' > "$RUN_DIR/reports/kline-boundaries.json"; }
# frame-starter, redeploy and snapshots list static scope notes in notEvaluated
# on every clean pass (v003-native-20261227T170700Z); those are not skipped legs.
static_notes() { echo '{"result":"pass","notEvaluated":["store off: RE_SNAPSHOT_STORE=off is a boot setting"]}' > "$RUN_DIR/reports/redeploy.json"; }
not_evaluable() { echo '{"result":"not-evaluable","reason":"RE_TLS off"}' > "$RUN_DIR/reports/sandbox.json"; }
full_pass() { echo '{"result":"pass","notEvaluated":[]}' > "$RUN_DIR/reports/snapshots.json"; }
fails_after_skip_report() { echo '{"status":"skipped","reason":"x"}' > "$RUN_DIR/reports/local-ai-skipped.json"; return 4; }
run_stage "arbiter-sweep" skips
run_stage "frame-starter" not_applicable
run_stage "kline-boundaries" hollow_restart
run_stage "sandbox" not_evaluable
run_stage "snapshots" full_pass
run_stage "redeploy" static_notes
run_stage "local-ai" fails_after_skip_report
col() { awk -F'\t' -v n="$1" -v c="$2" '$1 == n {print $c}' "$RUN_DIR/reports/stage-results.tsv"; }
check "$(col arbiter-sweep 2) | $(col arbiter-sweep 4)" "skipped | not requested; pass --arbiter-sweep" "a skipped stage reads skipped, with its reason"
check "$(col frame-starter 2) | $(col frame-starter 4)" "not-applicable | no lifecycle starter key in the dev secrets home" \
  "a stage whose report says not-applicable reads not-applicable"
check "$(col kline-boundaries 2)" "partial" "a pass with parts not evaluated reads partial (#1198's restart leg)"
check "$(col kline-boundaries 4)" "not evaluated: restart: cpp-1 store not found; restart: go-1 store not found" "and names them"
check "$(col sandbox 2)" "not-evaluable" "a not-evaluable stage reads not-evaluable"
check "$(col snapshots 2)" "passed" "a full pass still reads passed"
check "$(col redeploy 2)" "passed" "static scope notes in notEvaluated alone still read passed (review on #1220)"
check "$(col local-ai 2) | $(col local-ai 3)" "failed | 4" "a non-zero exit is failed, whatever the stage wrote"
check "${STAGE_FAILURES[*]}" "local-ai" "only the non-zero exit fails the run; the manifest judges the rest"
check "$(grep -c passed "$RUN_DIR/reports/stage-results.tsv")" 2 "only the two full passes read passed"

echo "the report and the manifest carry the outcomes"
make_run "$TMP/r7"
cp "$RUN_DIR/reports/"* "$TMP/r7/reports/"
report "$TMP/r7"
check "$(grep -c '^- kline-boundaries: `partial` (not evaluated: restart: cpp-1' "$TMP/r7/summary.md")" 1 "summary.md shows partial with its reason"
check "$(python3 -c 'import json,sys; s=json.load(open(sys.argv[1]))["stages"]; print(s["frame-starter"]["status"], s["kline-boundaries"]["status"])' "$TMP/r7/reports/regression-status.json")" \
  "not-applicable partial" "regression-status.json records them as such"
MAN=$(python3 - "$CI_DIR/scripts/release-manifest.py" "$TMP/r7/reports/regression-status.json" <<'PY'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("rm", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
stages = json.load(open(sys.argv[2]))["stages"]
base = {"runId": "r7", "profile": "local", "status": "completed", "stageResults": stages}
bare = m.lane_problems("E1", dict(base, omissions={}), "local")
named = m.lane_problems("E1", dict(base, omissions={"frame-starter": "E1 limit", "kline-boundaries": "E1 limit"}), "local")
hit = lambda ps, n: any(f"stage {n} is" in p for p in ps)
print(hit(bare, "frame-starter"), hit(bare, "kline-boundaries"), hit(named, "frame-starter"), hit(named, "kline-boundaries"))
PY
)
check "$MAN" "True True False False" "release-manifest refuses an unnamed not-applicable or partial stage, and accepts it named as an omission"

echo "the 2026-10-01 run"
make_run "$TMP/r1"
printf '%s\t%s\t%s\n' service-inventory passed 0 export-parity failed 1 trajectory-parity passed 0 \
  reset-contract failed 1 mcp passed 0 > "$TMP/r1/reports/stage-results.tsv"
report "$TMP/r1"
check "$(grep -c '^- export-parity: `failed`$' "$TMP/r1/summary.md")" 1 "export-parity has its own Results line"
check "$(grep -c '^- reset-contract: `failed`$' "$TMP/r1/summary.md")" 1 "reset-contract has its own Results line"
check "$(grep -c '^- trajectory-parity:' "$TMP/r1/summary.md")" 0 "a stage with a named section is not listed twice"
check "$(signature "$TMP/r1/summary.md")" "export-parity, reset-contract" "the filer names the stages, not 'unspecified'"
check "$(python3 -c 'import json,sys; print(",".join(json.load(open(sys.argv[1]))["failingSections"]))' "$TMP/r1/reports/regression-status.json")" \
  "export-parity,reset-contract" "regression-status.json failingSections agrees"

echo "a failed stage overrides its section's report"
make_run "$TMP/r2"
printf '%s\t%s\t%s\n' mcp failed 2 > "$TMP/r2/reports/stage-results.tsv"
report "$TMP/r2"
check "$(grep -c '^- MCP: `failed`$' "$TMP/r2/summary.md")" 1 "MCP reads failed when its stage exited non-zero"
check "$(signature "$TMP/r2/summary.md")" "mcp" "and keeps its existing signature"

echo "unchanged where nothing new is known"
make_run "$TMP/r3"
report "$TMP/r3"
check "$(sed -n '/^## Results/,/^## Comparison/p' "$TMP/r3/summary.md" | grep -c '^- ')" 9 \
  "a run with no stage-results.tsv shows the nine sections, as before"
make_run "$TMP/r4"
printf '%s\t%s\t%s\n' export-parity passed 0 mcp passed 0 > "$TMP/r4/reports/stage-results.tsv"
report "$TMP/r4"
check "$(signature "$TMP/r4/summary.md")" "unspecified" "all stages passing: no failing stage to name"

echo "comparison sees stage transitions"
CMP=$(python3 - "$REPORT" <<'PY'
import importlib.util, json, sys
spec = importlib.util.spec_from_file_location("rr", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
cur  = {"stages": {"export-parity": {"status": "passed"}, "reset-contract": {"status": "failed"}}}
prev = {"stages": {"export-parity": {"status": "failed"}, "reset-contract": {"status": "failed"}}}
r = m.compare_runs(cur, prev, "prev")
print(json.dumps([[c["section"] for c in r["changes"]],
                  [f["failure"] for f in r["newFailures"]],
                  [f["failure"] for f in r["resolvedFailures"]]]))
PY
)
check "$CMP" '[["stage:export-parity"], [], ["export-parity"]]' "a fixed stage is a change and a resolved failure; an ongoing one is neither"

echo "the pr544-1639 run: arbiter passed, arbiter-sweep skipped"
make_run "$TMP/r5"
printf '%s\t%s\t%s\n' arbiter-sweep passed 0 arbiter passed 0 mqtt-yuma passed 0 > "$TMP/r5/reports/stage-results.tsv"
echo '{"status":"passed","failures":[],"lane":"local"}' > "$TMP/r5/reports/arbiter.json"
echo '{"status":"skipped","reason":"not requested; pass --arbiter-sweep"}' > "$TMP/r5/reports/arbiter-sweep-skipped.json"
report "$TMP/r5"
check "$(grep -c '^- Arbiter conformance: `passed`$' "$TMP/r5/summary.md")" 1 "Arbiter conformance reads arbiter.json, not not-run"
check "$(grep -c '^- arbiter-sweep: `skipped` (not requested; pass --arbiter-sweep)$' "$TMP/r5/summary.md")" 1 \
  "a stage that wrote <name>-skipped.json reads skipped, not passed, with its reason"
check "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["stages"]["arbiter-sweep"]["reason"])' "$TMP/r5/reports/regression-status.json")" \
  "not requested; pass --arbiter-sweep" "and keeps the skip reason"
check "$(signature "$TMP/r5/summary.md")" "unspecified" "a skip is not a failure to file"

echo "a skipped arbiter, and a failed stage that also wrote a skip report"
make_run "$TMP/r6"
printf '%s\t%s\t%s\n' arbiter passed 0 local-ai failed 1 > "$TMP/r6/reports/stage-results.tsv"
echo '{"status":"skipped","reason":"no contended cells"}' > "$TMP/r6/reports/arbiter-skipped.json"
echo '{"status":"skipped","reason":"hosted profile"}' > "$TMP/r6/reports/local-ai-skipped.json"
report "$TMP/r6"
check "$(grep -c '^- Arbiter conformance: `skipped`$' "$TMP/r6/summary.md")" 1 "a lane without contended cells reads skipped"
check "$(grep -c '^- local-ai: `failed`$' "$TMP/r6/summary.md")" 1 "a non-zero exit stays failed whatever report it left"

echo "a follower that differs fails the run and blocks the release (#842)"
make_run "$TMP/rf"
printf '%s\t%s\t%s\n' service-inventory passed 0 trajectory-parity passed 0 > "$TMP/rf/reports/stage-results.tsv"
mkdir -p "$TMP/rf/reports/follower-rust" "$TMP/rf/reports/follower-go"
echo '{"follower":"rust-1","stages":{"trajectory":"differs","arbiter":"agrees","export":"not-compared"}}' \
  > "$TMP/rf/reports/follower-rust/summary.json"
echo '{"follower":"go-1","stages":{"trajectory":"agrees","arbiter":"agrees","export":"not-compared"}}' \
  > "$TMP/rf/reports/follower-go/summary.json"
printf 'rust-1\t1\ngo-1\t0\n' > "$TMP/rf/reports/follower-results.tsv"
report "$TMP/rf"
check "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["failingSections"])' "$TMP/rf/reports/regression-status.json")" \
  "['follower:rust-1']" "the differing follower is a failing section; the agreeing one is not"
check "$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1]))["followers"]["rust-1"]; print(d["laneExit"], d["stages"]["trajectory"])' "$TMP/rf/reports/regression-status.json")" \
  "1 differs" "the follower is recorded, apart from the voters' sections"
check "$(sed -n '/^## Results/,/^## Comparison/p' "$TMP/rf/summary.md" | grep -c '^- Follower rust-1: `failed`$')" "1" \
  "## Results has a top-level line for the blocking follower"
check "$(sed -n '/^## Results/,/^## Comparison/p' "$TMP/rf/summary.md" | grep -c '^- Follower go-1: `passed`$')" "1" \
  "and a passing one for the follower that agrees"
check "$(sed -n '/^## Results/,/^## Comparison/p' "$TMP/rf/summary.md" | grep -A2 '^- ISRE/OSRE trajectory parity: `passed`$' | grep 'rust-1')" \
  '  - Follower rust-1 (non-voting; blocks the release): `differs`' "the follower's verdict is shown under the voters' trajectory result"
check "$(grep -c '^- ISRE/OSRE trajectory parity: `passed`$' "$TMP/rf/summary.md")" "1" \
  "the voters' own result is untouched: a follower never breaks a quorum"
check "$(grep -c '^## Followers (non-voting; block the release)' "$TMP/rf/summary.md")" "1" "summary.md has its own follower section"
check "$(grep -c '  - trajectory differs' "$TMP/rf/summary.md")" "1" "each follower stage is listed"
check "$(signature "$TMP/rf/summary.md")" "follower-rust-1" "the issue filer names the blocking follower"

echo "the gate (lib/follower_gate.py)"
GATE="$CI_DIR/scripts/lib/follower_gate.py"
gate_case() {  # gate_case <dir> <rust summary stages json> <rust lane exit>
  mkdir -p "$1/reports/follower-rust"
  echo "{\"follower\":\"rust-1\",\"stages\":$2}" > "$1/reports/follower-rust/summary.json"
  printf 'rust-1\t%s\n' "$3" > "$1/reports/follower-results.tsv"
}
gate_case "$TMP/g1" '{"trajectory":"agrees","export":"agrees"}' 0
python3 "$GATE" check "$TMP/g1" >/dev/null; check "$?" "0" "every stage agrees: the run passes"
gate_case "$TMP/g2" '{"trajectory":"agrees","export":"unsupported"}' 0
python3 "$GATE" check "$TMP/g2" >/dev/null && st=0 || st=$?; check "$st" "1" "unsupported fails the run"
gate_case "$TMP/g3" '{}' 3
python3 "$GATE" check "$TMP/g3" >/dev/null && st=0 || st=$?; check "$st" "1" "an unavailable lane (exit 3) fails the run"
gate_case "$TMP/g4" '{"trajectory":"agrees","export":"not-compared"}' 0
python3 "$GATE" check "$TMP/g4" >/dev/null && st=0 || st=$?; check "$st" "0" "not-compared (voters split, or skipped) is not the follower's failure in a run"
python3 "$GATE" check "$TMP/g4" --strict >/dev/null && st=0 || st=$?; check "$st" "1" "but is no agreement on record for a release"
python3 "$GATE" check "$TMP/g1" --require rust-1,go-1 >/dev/null && st=0 || st=$?; check "$st" "1" "a release refuses a required follower that never ran"

echo ""
echo "native build-only leaves runtime ports and services untouched"
eval "$(sed -n '/^prepare_docker() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
step() { :; }
start_docker_daemon() { echo called >> "$TMP/docker-called"; return 1; }
BUILD=true; START=false; LIVE_TESTS=false; CONTAINERIZED=false; PROFILE=local
prepare_docker
check "$(test -e "$TMP/docker-called" && echo called || echo untouched)" untouched "native build-only never reaches Docker/runtime preflight"
CONTAINERIZED=true
if (prepare_docker); then STATUS=0; else STATUS=$?; fi
check "$STATUS" 1 "containerized build still requires Docker"
check "$(cat "$TMP/docker-called")" called "containerized build reaches its existing Docker prerequisite"
rm "$TMP/docker-called"
CONTAINERIZED=false; START=true; LIVE_TESTS=true
if (prepare_docker); then STATUS=0; else STATUS=$?; fi
check "$STATUS" 1 "runtime lane still enforces its Docker prerequisite"
check "$(cat "$TMP/docker-called")" called "runtime lane still enters preflight"

echo ""
echo "a per-instance stage fails when any instance fails"
# run_openclaw and run_mqtt_yuma ran one command per instance in a loop and
# returned the loop's status, so a failing instance read as a passed stage
# (run 20261113T230047Z: all three openclaw-integration and mqtt-yuma reports
# failed, both stages passed).
eval "$(sed -n '/^run_openclaw() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
eval "$(sed -n '/^run_mqtt_yuma() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh")"
repo_root() { echo "$TMP/ci"; }
registry_instance_lines() { printf '%s\n' 'cpp-1|cpp|https://pe-1' 'lsp-1|lsp|https://pe-2' 'scala-1|scala|https://pe-3'; }
mqtt_bridges() { :; }
write_mqtt_skip_report() { :; }
REPORT_DIR="$TMP/stage-status"; RUN_ID=t; OPENCLAW_FLAG=--openclaw
MQTT_SKIP_REASON=""; MQTT_BROKER_URL="mqtt://broker.test:1883"; MQTT_MAPPINGS=""
run_cmd() { case "$1" in *-lsp-1) return 1 ;; *) return 0 ;; esac; }
if run_openclaw; then STATUS=0; else STATUS=$?; fi
check "$STATUS" 1 "openclaw fails when one instance fails"
if run_mqtt_yuma; then STATUS=0; else STATUS=$?; fi
check "$STATUS" 1 "mqtt-yuma fails when one instance fails"
run_cmd() { return 0; }
if run_openclaw; then STATUS=0; else STATUS=$?; fi
check "$STATUS" 0 "openclaw passes when every instance passes"
if run_mqtt_yuma; then STATUS=0; else STATUS=$?; fi
check "$STATUS" 0 "mqtt-yuma passes when every instance passes"

echo "  $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
