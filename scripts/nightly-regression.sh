#!/usr/bin/env bash
# nightly-regression.sh: the scheduled full live regression of origin/main, on
# a workspace of its own (owner, 2026-12-30). The long runs go to the more
# capable Mac (the Mac Studio, the one the test iPhone is attached to), nightly
# and on demand; scripts/install-nightly-regression-agent.sh owns its plist.
#
#   scripts/nightly-regression.sh                      # sync, preflight, run
#   scripts/nightly-regression.sh --dry-run            # sync and preflight only
#   scripts/nightly-regression.sh --run-id ID -- ARGS  # ARGS go to regression-test.sh
#
# What a run is: every repository regression-test.sh pins (its REPOS list,
# read from the script, never restated here) is cloned into the nightly
# workspace (RE_NIGHTLY_WORKSPACE, default ~/workspace/re-nightly) and reset to
# origin/main. Then the local lane runs from that workspace's CI with the
# release-candidate settings:
#
#   RE_FREE_PORTS=true RE_TLS=on RE_ACS_VOTE_ORCHESTRATOR=on
#   regression-test.sh --execute --no-openclaw --keep-runs 2
#
# The workspace is the wrapper's alone. It holds a marker file, and a directory
# that is not empty and has no marker is refused, so an operator's checkout,
# with its branches and uncommitted work, is never reset.
#
# A run is skipped, and the skip recorded, never failed, when:
#   - $RE_NIGHTLY_STATE/PAUSED exists (its text is the reason): pause the
#     nightly for a certification window, when the machine must stay as
#     INSTALL.md leaves it;
#   - a universe or another regression is already running on the machine: a
#     regression run, startUniverse.sh, or any held engine instance lock
#     (instance_uuids.py live). Its Docker preflight would tear the other one
#     down.
#
# Compose projects carry RE_NIGHTLY_COMPOSE_PREFIX (default nightly-) through
# RE_COMPOSE_PREFIX, so the nightly never tears down or removes the images of
# an operator workspace's stacks on the same Mac.
#
# Results: each run's log is $RE_NIGHTLY_STATE/logs/<run-id>.log; latest.json is
# the last outcome and history.jsonl has one line per attempt: run id, status
# (completed, failed, skipped, error), each pinned repository's commit, stage
# counts and the failed stages' names. The run directory itself is the
# regression's, under the workspace's RealityEngine_CI/.regression-tests/runs/.
#
# The runtime is set here, not inherited from a login shell (the lessons in
# deploy-validate-scheduled.sh): bash 5, Node from CI's .nvmrc through
# scripts/lib/node-env.sh, a JDK from sdkman's `current` link if it exists, else
# from Coursier (RE_NIGHTLY_JVM, default temurin:25), and sbt from sdkman or
# Coursier.
if [ "${BASH_VERSINFO[0]:-0}" -lt 5 ] && [ -x /opt/homebrew/bin/bash ]; then
  exec /opt/homebrew/bin/bash "$0" "$@"
fi
set -uo pipefail

WORKSPACE="${RE_NIGHTLY_WORKSPACE:-$HOME/workspace/re-nightly}"
STATE="${RE_NIGHTLY_STATE:-$HOME/.reality-engine/nightly}"

# The agent runs this file from the nightly workspace's own CI clone, and the
# sync below resets that clone. bash reads a script as it runs, so run from a
# private copy: the reset can then change the file without changing the run.
if [ -z "${NIGHTLY_RUNNING_COPY:-}" ] && [ "${NIGHTLY_SOURCE_ONLY:-0}" != 1 ]; then
  mkdir -p "$STATE"
  cp "$0" "$STATE/.nightly-regression.running.sh"
  NIGHTLY_RUNNING_COPY="$0" exec /usr/bin/env bash "$STATE/.nightly-regression.running.sh" "$@"
fi
REMOTE_BASE="${RE_NIGHTLY_REMOTE_BASE:-https://github.com/jateeter}"
KEEP_RUNS="${RE_NIGHTLY_KEEP_RUNS:-2}"
JVM="${RE_NIGHTLY_JVM:-temurin:25}"
COMPOSE_PREFIX="${RE_NIGHTLY_COMPOSE_PREFIX:-nightly-}"
MARKER=".re-nightly-workspace"
DRY_RUN=false
RUN_ID=""
EXTRA=()

usage() { sed -n '2,12p' "${NIGHTLY_RUNNING_COPY:-$0}" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN=true ;;
    --run-id) RUN_ID="${2:?--run-id needs a value}"; shift ;;
    --run-id=*) RUN_ID="${1#*=}" ;;
    --) shift; EXTRA=("$@"); break ;;
    -h|--help) usage; exit 0 ;;
    *) echo "nightly-regression: unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

[ -n "$RUN_ID" ] || RUN_ID="nightly-$(date -u +%Y%m%dT%H%M%SZ)"
case "$RUN_ID" in *[!A-Za-z0-9._-]*) echo "nightly-regression: bad --run-id '$RUN_ID'" >&2; exit 2 ;; esac

# ── Functions (sourced alone by the unit test: NIGHTLY_SOURCE_ONLY=1) ────────

log() { printf '%s nightly: %s\n' "$(date -u +%H:%M:%SZ)" "$*"; }

# The repositories regression-test.sh pins, from its REPOS=( ... ) list.
pinned_repos() {
  sed -n '/^REPOS=(/,/^)/p' "$1" | sed -e 's/#.*//' -e '1d' -e '$d' | awk 'NF {print $1}'
}

# The workspace must be the wrapper's: new, empty, or marked.
check_workspace() {
  local ws="$1"
  if [ -e "$ws" ] && [ ! -d "$ws" ]; then
    echo "$ws exists and is not a directory"; return 1
  fi
  if [ -d "$ws" ] && [ ! -f "$ws/$MARKER" ] && [ -n "$(ls -A "$ws" 2>/dev/null)" ]; then
    echo "$ws is not empty and has no $MARKER: refusing to reset a workspace the nightly did not create"; return 1
  fi
  return 0
}

# What else holds the machine. Prints one line per holder; empty means free.
# A process is the nightly's own when it runs from one of its run worktrees.
# An engine left up by an earlier nightly is stopped by own_universes_stop,
# never counted as somebody else's use of the machine: the regression leaves
# its universe up when it exits, so counting it would skip every later night.
nightly_owned() {  # nightly_owned PID
  case "$(ps -o command= -p "$1" 2>/dev/null)" in
    *"$WORKSPACE/RealityEngine_CI/.regression-tests/runs/"*) return 0 ;;
  esac
  return 1
}

machine_holders() {
  local ci="$1" self="$$" pid rest
  pgrep -fl 'scripts/regression-test\.sh' 2>/dev/null | awk -v s="$self" '$1 != s {print "regression run: " $0}'
  pgrep -fl 'startUniverse\.sh' 2>/dev/null | awk '{print "startUniverse: " $0}'
  if [ -f "$ci/scripts/lib/instance_uuids.py" ]; then
    python3 "$ci/scripts/lib/instance_uuids.py" live 2>/dev/null | while read -r uuid pid rest; do
      [ -n "$pid" ] || continue
      nightly_owned "$pid" || echo "engine instance lock held: $uuid $pid $rest"
    done
  fi
}

# Stop every universe a nightly run started and left up: the run worktree's own
# stopUniverse.sh knows its engines, stacks and instance registry. Ollama, a
# host service, stays; K-line stores stay (the next run purges its own).
own_universes_stop() {
  local d stopped=0
  for d in "$CI"/.regression-tests/runs/*/worktrees/RealityEngine_CI; do
    [ -x "$d/stopUniverse.sh" ] || continue
    [ -n "$(pgrep -f "${d%/worktrees/RealityEngine_CI}/" 2>/dev/null)" ] || continue
    log "stopping the universe of nightly run $(basename "${d%/worktrees/RealityEngine_CI}")"
    (cd "$d" && bash ./stopUniverse.sh --stop-docker --keep-ollama) >>"$LOG" 2>&1 \
      || log "warning: stopUniverse.sh in $d returned non-zero"
    stopped=1
  done
  [ "$stopped" = 1 ] || log "no nightly universe left running"
}

record() {  # record STATUS [RC]
  local status="$1" rc="${2:-}"
  mkdir -p "$STATE"
  python3 - "$STATE" "$RUN_ID" "$status" "$rc" "$WORKSPACE" "$STARTED" "${SKIP_REASON:-}" <<'PY'
import json, os, sys, time
state, run_id, status, rc, ws, started, reason = sys.argv[1:8]
run_dir = os.path.join(ws, "RealityEngine_CI", ".regression-tests", "runs", run_id)
rec = {"runId": run_id, "status": status, "startedAt": started,
       "finishedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
       "host": os.uname().nodename, "workspace": ws}
if rc != "":
    rec["exit"] = int(rc)
if reason:
    rec["reason"] = reason
heads = os.path.join(state, "heads", run_id + ".json")
if os.path.exists(heads):
    rec["commits"] = json.load(open(heads))
tsv = os.path.join(run_dir, "reports", "stage-results.tsv")
if os.path.exists(tsv):
    counts, failed = {}, []
    for line in open(tsv):
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 2:
            continue
        counts[parts[1]] = counts.get(parts[1], 0) + 1
        if parts[1] == "failed":
            failed.append(parts[0])
    rec["stages"] = counts
    rec["failedStages"] = failed
    rec["runDir"] = run_dir
if status == "completed" and (rec.get("failedStages") or rec.get("exit", 0) != 0):
    # A non-zero exit is a failure even when no stage recorded one: the run
    # can stop before its first stage (validate-machines, a build).
    rec["status"] = "failed"
with open(os.path.join(state, "latest.json"), "w") as f:
    json.dump(rec, f, indent=2)
with open(os.path.join(state, "history.jsonl"), "a") as f:
    f.write(json.dumps(rec) + "\n")
print(json.dumps({k: rec.get(k) for k in ("runId", "status", "stages", "failedStages")}))
PY
}

[ "${NIGHTLY_SOURCE_ONLY:-0}" = 1 ] && return 0 2>/dev/null

# ── Run ──────────────────────────────────────────────────────────────────────

STARTED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
mkdir -p "$STATE/logs" "$STATE/heads"
LOG="$STATE/logs/$RUN_ID.log"
exec > >(tee -a "$LOG") 2>&1
log "run $RUN_ID on $(hostname), workspace $WORKSPACE"

if [ -f "$STATE/PAUSED" ]; then
  SKIP_REASON="paused: $(head -c 300 "$STATE/PAUSED" | tr '\n' ' ')"
  log "SKIP: $SKIP_REASON"; record skipped; exit 0
fi

if ! msg="$(check_workspace "$WORKSPACE")"; then
  log "ERROR: $msg"; SKIP_REASON="$msg"; record error 2; exit 2
fi

# CI first: its regression-test.sh says what else to clone.
sync_repo() {
  local repo="$1" dir="$WORKSPACE/$1"
  if [ ! -d "$dir/.git" ]; then
    git clone -q "$REMOTE_BASE/$repo.git" "$dir" || return 1
  fi
  git -C "$dir" fetch -q --prune origin || return 1
  git -C "$dir" checkout -q -B main origin/main || return 1
  git -C "$dir" reset -q --hard origin/main || return 1
  # Untracked files go; ignored ones (the run history, builds) stay.
  git -C "$dir" clean -q -fd || return 1
}

mkdir -p "$WORKSPACE"
touch "$WORKSPACE/$MARKER"
CI="$WORKSPACE/RealityEngine_CI"
sync_repo RealityEngine_CI || { SKIP_REASON="sync failed: RealityEngine_CI"; log "ERROR: $SKIP_REASON"; record error 1; exit 1; }

holders="$(machine_holders "$CI")"
if [ -n "$holders" ]; then
  SKIP_REASON="machine busy: $(head -3 <<< "$holders" | tr '\n' ';')"
  log "SKIP: the machine is in use; a regression's Docker preflight would tear it down:"
  printf '  %s\n' "$holders"
  record skipped; exit 0
fi

mapfile -t REPOS < <(pinned_repos "$CI/scripts/regression-test.sh")
[ "${#REPOS[@]}" -gt 0 ] || { SKIP_REASON="no REPOS list in regression-test.sh"; log "ERROR: $SKIP_REASON"; record error 1; exit 1; }
for repo in "${REPOS[@]}"; do
  [ "$repo" = RealityEngine_CI ] && continue
  sync_repo "$repo" || { SKIP_REASON="sync failed: $repo"; log "ERROR: $SKIP_REASON"; record error 1; exit 1; }
done
python3 - "$WORKSPACE" "$STATE/heads/$RUN_ID.json" "${REPOS[@]}" <<'PY'
import json, subprocess, sys
ws, out, repos = sys.argv[1], sys.argv[2], sys.argv[3:]
heads = {r: subprocess.run(["git", "-C", f"{ws}/{r}", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() for r in repos}
json.dump(heads, open(out, "w"), indent=2)
PY
log "synced ${#REPOS[@]} repositories to origin/main (CI $(git -C "$CI" rev-parse --short HEAD))"

# Runtime.
# shellcheck source=lib/node-env.sh
. "$CI/scripts/lib/node-env.sh"
establish_node 2>/dev/null || log "WARNING: could not select Node $RE_NODE_VERSION via nvm"
if [ -d "$HOME/.sdkman/candidates/java/current" ]; then
  export JAVA_HOME="$HOME/.sdkman/candidates/java/current"
elif command -v coursier >/dev/null 2>&1; then
  JAVA_HOME="$(coursier java-home --jvm "$JVM" 2>/dev/null)" && export JAVA_HOME
fi
[ -n "${JAVA_HOME:-}" ] && export PATH="$JAVA_HOME/bin:$PATH"
for d in "$HOME/.sdkman/candidates/sbt/current/bin" "$HOME/Library/Application Support/Coursier/bin"; do
  [ -d "$d" ] && export PATH="$PATH:$d"
done
# The Machines semantic gates (reference: ROBOT on PATH, rdflib + pyshacl in a
# venv named by PYSHACL_PYTHON / QUDT_PYTHON). An operator gets these from
# ~/.zshenv, which this wrapper does not read; without them validate-machines
# refuses a corpus validation that skipped its gates, and the run stops there.
SEM_PY="${RE_NIGHTLY_SEMANTICS_PYTHON:-$HOME/.venvs/realityengine-semantics/bin/python}"
if [ -x "$SEM_PY" ]; then
  export PYSHACL_PYTHON="${PYSHACL_PYTHON:-$SEM_PY}" QUDT_PYTHON="${QUDT_PYTHON:-$SEM_PY}"
fi
[ -x "$HOME/.local/bin/robot" ] && export PATH="$PATH:$HOME/.local/bin"
# The HealthKit bridge's tests need XCTest, and the device leg xcodebuild and
# devicectl: Xcode, not the Command Line Tools. When xcode-select names the
# Tools (the Studio's did: changing it needs sudo), DEVELOPER_DIR picks Xcode
# for this run only.
# The harness runs its steps in `bash -lc`, where /etc/profile's path_helper
# floats /usr/local/bin and /Library/Frameworks ahead of Homebrew, so on the
# Studio `python3` was 3.10 and the Ollama TLS front (Python 3.15 ssl) refused
# to start (studio-20261230c). That Mac's ~/.bash_profile restores a Python
# 3.15 venv and Homebrew OpenSSL first when RE_HOST_VENV names one.
if [ -z "${RE_HOST_VENV:-}" ] && [ -x "$HOME/.reality-engine/venv-py315/bin/python3" ]; then
  export RE_HOST_VENV="$HOME/.reality-engine/venv-py315"
fi
XCODE_DEV="${RE_NIGHTLY_XCODE:-/Applications/Xcode.app}/Contents/Developer"
if [ -z "${DEVELOPER_DIR:-}" ] && [ -d "$XCODE_DEV" ] \
   && [ "$(xcode-select -p 2>/dev/null)" != "$XCODE_DEV" ]; then
  export DEVELOPER_DIR="$XCODE_DEV"
fi
log "runtime: bash $BASH_VERSION, node $(node --version 2>/dev/null || echo none), java $("${JAVA_HOME:-/nonexistent}/bin/java" -version 2>&1 | head -1 || echo none), sbt $(command -v sbt || echo none)"
log "semantics: robot $(command -v robot || echo none), PYSHACL_PYTHON ${PYSHACL_PYTHON:-unset}"
log "xcode: ${DEVELOPER_DIR:-$(xcode-select -p 2>/dev/null || echo none)}"
login_py="$(bash -lc 'python3 --version' 2>/dev/null || echo none)"
log "login-shell python3: $login_py (RE_HOST_VENV ${RE_HOST_VENV:-unset})"
case "$login_py" in
  "Python 3.1"[5-9]*) ;;
  *) log "warning: a login shell's python3 is not 3.15+; lane TLS fronts will refuse to start" ;;
esac

if [ "$DRY_RUN" = true ]; then
  log "dry run: synced and preflighted, regression not started"; record skipped; exit 0
fi

# Its own compose projects (owner, 2026-12-30). Every stack's compose file names
# its project ${RE_COMPOSE_PREFIX:-}<name>, so with the prefix the nightly's
# containers, volumes, networks and built images are nightly-localaistack-...,
# and the Docker preflight's `down --rmi local` cannot reach an operator
# workspace's projects on the same Mac. Fixed container_names (localai_*,
# reality-engine-*) are still global, so the two workspaces never run at once:
# the busy check above skips the night instead.
export RE_COMPOSE_PREFIX="$COMPOSE_PREFIX"
log "compose projects: prefix '$RE_COMPOSE_PREFIX'"
# And its own subnets (#984 pins every stack's network in 10.203-10.210): an
# operator stack left up must not make the nightly's network creation fail on
# an overlapping pool. localAssetStorageStack's network has the fixed name
# reality-engine whatever the project, so it keeps its pin.
: "${RE_CI_SUBNET:=10.211.0.0/16}" "${LOCALAI_SUBNET:=10.212.0.0/16}" \
  "${LANGCHAIN_SUBNET:=10.213.0.0/16}" "${OPENCLAW_SUBNET:=10.214.0.0/16}" \
  "${RE_RELEASE_SUBNET:=10.215.0.0/16}"
export RE_CI_SUBNET LOCALAI_SUBNET LANGCHAIN_SUBNET OPENCLAW_SUBNET RE_RELEASE_SUBNET

# Owner-local settings for this Mac, outside every checkout (the workspace
# clones carry no .env): e.g. DEVELOPMENT_TEAM, which the healthkit-bridge
# device leg signs the app with (studio-20261230f skipped it without one).
# KEY=VALUE lines only; nothing is executed. Must not be group/world readable.
NIGHTLY_ENV="$STATE/nightly.env"
if [ -f "$NIGHTLY_ENV" ]; then
  if [ -n "$(find "$NIGHTLY_ENV" \( -perm -040 -o -perm -004 \) 2>/dev/null)" ]; then
    log "warning: $NIGHTLY_ENV is readable by others; not loaded (chmod 600 it)"
  else
    while IFS= read -r line || [ -n "$line" ]; do
      case "$line" in ''|'#'*) continue ;; esac
      if [[ "$line" =~ ^([A-Z_][A-Z0-9_]*)=(.*)$ ]]; then
        export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
        log "nightly.env: ${BASH_REMATCH[1]} set"
      else
        log "warning: nightly.env line ignored (not KEY=VALUE)"
      fi
    done < "$NIGHTLY_ENV"
  fi
fi

# An earlier nightly's universe (the busy check above does not count it).
own_universes_stop

cd "$CI" || exit 1
caffeinate -dimsu env RE_FREE_PORTS=true RE_TLS=on RE_ACS_VOTE_ORCHESTRATOR=on \
  bash ./scripts/regression-test.sh --execute --no-openclaw --keep-runs "$KEEP_RUNS" --run-id "$RUN_ID" "${EXTRA[@]}"
rc=$?
log "regression-test.sh exited $rc"
# The regression leaves its universe up; the nightly hands the machine back.
own_universes_stop
record completed "$rc"
exit "$rc"
