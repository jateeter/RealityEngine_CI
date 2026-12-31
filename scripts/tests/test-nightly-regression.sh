#!/usr/bin/env bash
# Unit tests for scripts/nightly-regression.sh and
# scripts/install-nightly-regression-agent.sh. Changes nothing outside a scratch
# directory: the installer runs without --execute under a scratch HOME, the
# wrapper's functions are sourced alone (NIGHTLY_SOURCE_ONLY=1), and the two
# wrapper runs exercised end to end (paused, foreign workspace) stop before any
# clone, network call or regression.
set -uo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
INSTALLER="$CI_DIR/scripts/install-nightly-regression-agent.sh"
WRAPPER="$CI_DIR/scripts/nightly-regression.sh"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL + 1)); echo "  FAIL $1"; }

SCRATCH="$(mktemp -d)"
trap 'rm -rf "$SCRATCH"' EXIT
mkdir -p "$SCRATCH/home"

field() {
  python3 - "$1" "$2" <<'PY'
import plistlib, sys, json
v = plistlib.load(open(sys.argv[1], "rb"))
for k in sys.argv[2].split("."):
    v = v[int(k)] if isinstance(v, list) else v.get(k)
print(json.dumps(v) if isinstance(v, (list, dict, bool)) or v is None else v)
PY
}
render() { HOME="$SCRATCH/home" NIGHTLY_BASH=/opt/homebrew/bin/bash bash "$INSTALLER" "$@" 2>"$SCRATCH/stderr"; }

echo "install-nightly-regression-agent.sh"
if render > "$SCRATCH/p.plist"; then ok "dry run exits 0"; else bad "dry run exits 0"; fi
grep -q 'dry run, nothing changed' "$SCRATCH/stderr" && ok "dry run says it changed nothing" || bad "dry run says it changed nothing"
[ ! -e "$SCRATCH/home/Library/LaunchAgents" ] && [ ! -e "$SCRATCH/home/workspace" ] && ok "dry run writes no plist and clones nothing" || bad "dry run wrote something"
P="$SCRATCH/p.plist"
[ "$(field "$P" Label)" = org.energyos.realityengine.nightly-regression ] && ok "label" || bad "label: $(field "$P" Label)"
[ "$(field "$P" ProgramArguments.0)" = /opt/homebrew/bin/bash ] && ok "runs bash 5 directly, no login shell" || bad "argv[0]: $(field "$P" ProgramArguments.0)"
[ "$(field "$P" ProgramArguments.1)" = "$SCRATCH/home/workspace/re-nightly/RealityEngine_CI/scripts/nightly-regression.sh" ] \
  && ok "runs the nightly workspace's own copy" || bad "argv[1]: $(field "$P" ProgramArguments.1)"
[ "$(field "$P" StartCalendarInterval.Hour)" = 1 ] && [ "$(field "$P" StartCalendarInterval.Minute)" = 0 ] && ok "nightly at 01:00 by default" || bad "default time"
case "$(field "$P" EnvironmentVariables.PATH)" in *nvm*|*sdkman*|*Coursier*) bad "PATH names a Node or JDK" ;; *) ok "PATH names no Node or JDK" ;; esac
grep -q 'pmset repeat wakeorpoweron MTWRFSU 00:55:00' "$SCRATCH/stderr" && ok "wake hint five minutes before" || bad "wake hint: $(grep pmset "$SCRATCH/stderr")"
render --hour 0 --minute 0 > "$SCRATCH/p0.plist"
grep -q 'MTWRFSU 23:55:00' "$SCRATCH/stderr" && ok "wake hint wraps past midnight" || bad "midnight wake hint"
render --hour 2 --minute 30 > "$SCRATCH/p2.plist"
[ "$(field "$SCRATCH/p2.plist" StartCalendarInterval.Hour)" = 2 ] && [ "$(field "$SCRATCH/p2.plist" StartCalendarInterval.Minute)" = 30 ] && ok "--hour/--minute" || bad "--hour/--minute"
if render --hour 24 >/dev/null; then bad "refuses 24:00"; else ok "refuses 24:00"; fi
if render --minute x >/dev/null; then bad "refuses a non-number"; else ok "refuses a non-number"; fi
render --remove >/dev/null; grep -q 'dry run' "$SCRATCH/stderr" && ok "--remove without --execute changes nothing" || bad "--remove dry run"

echo "nightly-regression.sh: functions"
(
  # shellcheck source=../nightly-regression.sh
  NIGHTLY_SOURCE_ONLY=1 . "$WRAPPER"
  mapfile -t repos < <(pinned_repos "$CI_DIR/scripts/regression-test.sh")
  want="$(sed -n '/^REPOS=(/,/^)/p' "$CI_DIR/scripts/regression-test.sh" | grep -cE '^  [A-Za-z]')"
  [ "${#repos[@]}" = "$want" ] && [ "$want" -gt 0 ] && echo "ok:pinned_repos reads all $want of regression-test.sh's REPOS" || echo "bad:pinned_repos read ${#repos[@]}, want $want"
  printf '%s\n' "${repos[@]}" | grep -qx RealityEngine_CI && printf '%s\n' "${repos[@]}" | grep -qx localLangChainStack \
    && echo "ok:pinned_repos has first and last" || echo "bad:pinned_repos lost an entry"
  printf '%s\n' "${repos[@]}" | grep -q '#' && echo "bad:a comment leaked into REPOS" || echo "ok:no comment leaks"
  w="$SCRATCH/ws"
  check_workspace "$w/new" >/dev/null && echo "ok:a new workspace is accepted" || echo "bad:new workspace refused"
  mkdir -p "$w/empty" && check_workspace "$w/empty" >/dev/null && echo "ok:an empty workspace is accepted" || echo "bad:empty refused"
  mkdir -p "$w/marked/x" && touch "$w/marked/.re-nightly-workspace" && check_workspace "$w/marked" >/dev/null && echo "ok:a marked workspace is accepted" || echo "bad:marked refused"
  mkdir -p "$w/operator/RealityEngine_CI" && ! check_workspace "$w/operator" >/dev/null && echo "ok:an unmarked, non-empty workspace is refused" || echo "bad:operator workspace accepted"
  touch "$w/file" && ! check_workspace "$w/file" >/dev/null && echo "ok:a file is refused" || echo "bad:file accepted"
  STATE="$SCRATCH/rec" WORKSPACE="$SCRATCH/recws" RUN_ID=r1 STARTED=t record completed 1 >/dev/null
  python3 -c 'import json,sys; assert json.load(open(sys.argv[1]))["status"]=="failed"' "$SCRATCH/rec/latest.json" 2>/dev/null \
    && echo "ok:a non-zero exit with no stage results is recorded as failed" || echo "bad:exit 1 recorded as $(cat "$SCRATCH/rec/latest.json")"
  mkdir -p "$SCRATCH/recws/RealityEngine_CI/.regression-tests/runs/r2/reports"
  printf 'a\tpassed\t0\nb\tskipped\t0\n' > "$SCRATCH/recws/RealityEngine_CI/.regression-tests/runs/r2/reports/stage-results.tsv"
  STATE="$SCRATCH/rec" WORKSPACE="$SCRATCH/recws" RUN_ID=r2 STARTED=t record completed 0 >/dev/null
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["status"]=="completed" and d["stages"]=={"passed":1,"skipped":1}, d' "$SCRATCH/rec/latest.json" 2>/dev/null \
    && echo "ok:a clean run is completed, with its stage counts" || echo "bad:clean run recorded as $(cat "$SCRATCH/rec/latest.json")"
) | while IFS= read -r line; do
  case "$line" in ok:*) echo "  ok   ${line#ok:}" ;; bad:*) echo "  FAIL ${line#bad:}" ;; esac
done > "$SCRATCH/fn.out"
cat "$SCRATCH/fn.out"
PASS=$((PASS + $(grep -c '^  ok' "$SCRATCH/fn.out"))); FAIL=$((FAIL + $(grep -c '^  FAIL' "$SCRATCH/fn.out")))

echo "nightly-regression.sh: runs that stop before any work"
S="$SCRATCH/state1"; mkdir -p "$S"; echo "certification window 01-28" > "$S/PAUSED"
if RE_NIGHTLY_STATE="$S" RE_NIGHTLY_WORKSPACE="$SCRATCH/ws1" bash "$WRAPPER" --run-id t-paused >/dev/null 2>&1; then ok "paused run exits 0"; else bad "paused run exit"; fi
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["status"]=="skipped" and "certification window" in d["reason"], d' "$S/latest.json" 2>/dev/null \
  && ok "paused run recorded as skipped, with the reason" || bad "paused record: $(cat "$S/latest.json" 2>/dev/null)"
[ ! -e "$SCRATCH/ws1" ] && ok "paused run clones nothing" || bad "paused run touched the workspace"
grep -q '"t-paused"' "$S/history.jsonl" && ok "history line written" || bad "history line"

S="$SCRATCH/state2"; mkdir -p "$SCRATCH/ws2/RealityEngine_CI"
RE_NIGHTLY_STATE="$S" RE_NIGHTLY_WORKSPACE="$SCRATCH/ws2" bash "$WRAPPER" --run-id t-foreign >/dev/null 2>&1; rc=$?
[ "$rc" = 2 ] && ok "a foreign workspace exits 2" || bad "foreign workspace exit $rc"
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["status"]=="error" and "refusing" in d["reason"], d' "$S/latest.json" 2>/dev/null \
  && ok "recorded as error, naming the refusal" || bad "foreign record: $(cat "$S/latest.json" 2>/dev/null)"
[ ! -e "$SCRATCH/ws2/.re-nightly-workspace" ] && [ -z "$(ls -A "$SCRATCH/ws2/RealityEngine_CI")" ] && ok "the foreign workspace is untouched" || bad "foreign workspace changed"
if RE_NIGHTLY_STATE="$SCRATCH/state3" RE_NIGHTLY_WORKSPACE="$SCRATCH/ws3" bash "$WRAPPER" --run-id 'bad id' >/dev/null 2>&1; then bad "refuses a bad run id"; else ok "refuses a bad run id"; fi

echo "ownership"
mkdir -p "$SCRATCH/ows/RealityEngine_CI/.regression-tests/runs/r9"
printf 'sleep 30\n' > "$SCRATCH/ows/RealityEngine_CI/.regression-tests/runs/r9/engine.sh"
while IFS= read -r line; do
  case "$line" in ok:*) ok "${line#ok:}" ;; bad:*) bad "${line#bad:}" ;; esac
done < <(
  set --
  NIGHTLY_SOURCE_ONLY=1 . "$WRAPPER"
  WORKSPACE="$SCRATCH/ows"
  sleep 30 & p=$!
  nightly_owned "$p" && echo "bad:a process outside the run worktrees counted as the nightly's" \
    || echo "ok:a process outside the nightly's run worktrees is not its own"
  kill "$p"
  bash "$WORKSPACE/RealityEngine_CI/.regression-tests/runs/r9/engine.sh" & p=$!
  nightly_owned "$p" && echo "ok:a process from a nightly run worktree is the nightly's own" \
    || echo "bad:a run-worktree process was not the nightly's"
  kill "$p"
)
grep -q '^own_universes_stop$' "$WRAPPER" && [ "$(grep -c '^own_universes_stop$' "$WRAPPER")" = 2 ] \
  && ok "the wrapper stops its own universe before and after the run" || bad "own_universes_stop not called twice"

grep -q 'NIGHTLY_ENV="$STATE/nightly.env"' "$WRAPPER" && ! grep -qE 'source "\$NIGHTLY_ENV"|\. "\$NIGHTLY_ENV"' "$WRAPPER" \
  && ok "nightly.env is parsed as KEY=VALUE, never sourced" || bad "nightly.env handling"

grep -q 'RE_CI_SUBNET:=10.211.0.0/16' "$WRAPPER" && grep -q 'export RE_CI_SUBNET LOCALAI_SUBNET' "$WRAPPER" \
  && ok "the nightly's stacks take their own subnets" || bad "nightly subnets"

echo "compose project prefix"
grep -q 'export RE_COMPOSE_PREFIX="$COMPOSE_PREFIX"' "$WRAPPER" && grep -q 'RE_NIGHTLY_COMPOSE_PREFIX:-nightly-' "$WRAPPER" \
  && ok "the wrapper exports RE_COMPOSE_PREFIX (default nightly-)" || bad "wrapper does not set the compose prefix"
grep -qx 'name: ${RE_COMPOSE_PREFIX:-}realityengine_ci' "$CI_DIR/docker-compose.yml" \
  && ok "CI's compose project honours RE_COMPOSE_PREFIX" || bad "docker-compose.yml has no prefix-aware name"
grep -q 'CI_COMPOSE_PROJECT="${RE_COMPOSE_PREFIX:-}realityengine_ci"' "$CI_DIR/startUniverse.sh" && ! grep -q '"realityengine_ci-${_svc}' "$CI_DIR/startUniverse.sh" \
  && ok "startUniverse verifies the prefixed image names" || bad "startUniverse still names realityengine_ci images literally"

echo "test-nightly-regression: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
