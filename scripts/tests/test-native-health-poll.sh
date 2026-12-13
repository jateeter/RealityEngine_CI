#!/usr/bin/env bash
# Unit tests for startUniverse.sh's _poll_native_health launcher handling. No
# engines, no network: the function is extracted from startUniverse.sh and run
# against stubbed health checks and stand-in launchers.
#
# An engine's start.sh has its own health wait and stops its engine when that
# expires. The poll used to carry on regardless, so a launcher that had already
# given up read as a slow engine until the outer window ran out (the Scala RE
# killed mid-load on the full corpus, 2026-12-13). These pin:
#   a launcher that exits non-zero ends the poll at once, naming its status
#   a launcher that exits 0 leaves the poll running until the engine answers
#   with no launcher given, the poll is what it was
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PASS=0; FAIL=0
assert_eq() {
  if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1))
  else echo "  FAIL: $3"; echo "        expected: $2"; echo "        actual:   $1"; FAIL=$((FAIL+1)); fi
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# The function as startUniverse.sh defines it, verbatim.
sed -n '/^_poll_native_health() {/,/^}/p' "$CI_DIR/startUniverse.sh" > "$TMP/poll.sh"
[ -s "$TMP/poll.sh" ] || { echo "could not extract _poll_native_health"; exit 1; }

# Stubs: healthy once $TMP/healthy exists; sleep shortened so a test takes ~1s.
cat > "$TMP/stubs.sh" <<EOF
lane_curl_get() { [ -f "$TMP/healthy" ]; }
ok()   { echo "OK \$*"; }
warn() { echo "WARN \$*"; }
sleep() { command sleep 0.05; }
_native_health_attempts() { echo 40; }
EOF

run() {  # run SCRIPT: a bash snippet using the function; prints its output and status
  bash -c "source '$TMP/stubs.sh'; source '$TMP/poll.sh'; $1" 2>&1; echo "rc=$?"
}

echo "launcher exits non-zero before the engine answers"
rm -f "$TMP/healthy"; echo "fatal: Scala Reality Engine failed to become healthy" > "$TMP/launcher.log"
out=$(run "bash -c 'exit 3' & p=\$!; _poll_native_health u 'scala-1 RE ready' '' \$p '$TMP/launcher.log'")
assert_eq "$(grep -c 'launcher exited 3' <<<"$out")" "1" "names the launcher's exit status"
assert_eq "$(grep -c 'failed to become healthy' <<<"$out")" "1" "shows the tail of the launcher's log"
assert_eq "$(tail -1 <<<"$out")" "rc=1" "fails"
assert_eq "$(grep -o '\.' <<<"$(grep -v WARN <<<"$out")" | wc -l | tr -d ' ')" "1" "stops at once rather than waiting out the window"

echo "launcher exits 0, engine answers later"
rm -f "$TMP/healthy"
out=$(run "bash -c 'exit 0' & p=\$!; ( command sleep 0.3; touch '$TMP/healthy' ) & _poll_native_health u 'cpp-1 RE ready' '' \$p")
assert_eq "$(grep -c 'OK cpp-1 RE ready' <<<"$out")" "1" "keeps polling and reports ready"
assert_eq "$(tail -1 <<<"$out")" "rc=0" "succeeds"

echo "the same launcher, collected earlier, polled again for the PE"
rm -f "$TMP/healthy"
out=$(run "bash -c 'exit 0' & p=\$!; command sleep 0.1; wait \$p; ( command sleep 0.2; touch '$TMP/healthy' ) & _poll_native_health u 'cpp-1 PE ready' '' \$p")
assert_eq "$(tail -1 <<<"$out")" "rc=0" "an already-collected launcher is not read as a failure"

echo "no launcher given"
rm -f "$TMP/healthy"
out=$(run "_poll_native_health u 'lsp-1 RE ready' 5")
assert_eq "$(grep -c 'did not respond after 10s' <<<"$out")" "1" "times out as before"
assert_eq "$(tail -1 <<<"$out")" "rc=1" "fails"
touch "$TMP/healthy"
out=$(run "_poll_native_health u 'lsp-1 RE ready'")
assert_eq "$(tail -1 <<<"$out")" "rc=0" "succeeds when healthy"

echo "Scala's start.sh gets the orchestrator's window"
line=$(sed -n '/^spawn_scala_instance() {/,/^}/p' "$CI_DIR/startUniverse.sh" | grep -c 'RE_HEALTH_ATTEMPTS="${RE_HEALTH_ATTEMPTS:-$(( $(_native_health_attempts) \* 2 ))}"')
assert_eq "$line" "1" "spawn_scala_instance passes RE_HEALTH_ATTEMPTS, twice the 2s attempts in 1s polls"

echo
echo "Results: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
