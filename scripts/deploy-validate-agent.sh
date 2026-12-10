#!/usr/bin/env bash
# =============================================================================
# deploy-validate-agent.sh — local deployment-validation agent for the
# RealityEngine universe. Validates BOTH the containerized (Docker) footprint
# and the native local-process footprint (Scala/Manager/CPP/LSP). OpenClaw and
# localAIStack are validated containerized-only.
#
# What it does, in one cycle:
#   Phase 0  Preflight        docker/compose, .env, certs, sibling repos, gh auth
#   Phase 1  Full deploy      ./startUniverse.sh [--fresh] (Docker AI path)
#   Phase 2  Health gate      poll every public Docker endpoint
#   Phase 3  Restart matrix   CONTAINERIZED lane — stop→start→re-health each
#                             Docker unit via compose service recreate (RE/Scala,
#                             Manager Viz+PE) or its repo scripts/start.sh
#                             (localAIStack, OpenClaw — containerized only).
#   Phase 3N Native lane      LOCAL-PROCESS lane — start→health→restart→stop each
#                             native runtime via its own start.sh on ports the
#                             OS reports free, so it coexists with the Docker
#                             stack and with a running native universe:
#                             Scala, CPP, LSP (claimed per run), Manager backend
#                             (3011). CPP/LSP have no container image, so
#                             native is their only lane.
#   Phase 4  Operational tests bash scripts/run-all-tests.sh --deployment
#   Phase 5  Summary          populated roadmap status table + manifest
#
# On any failure it records a finding and (with --create-issues) opens or
# updates ONE deduplicated GitHub issue in the repo that owns the failure.
# When gh is unavailable/offline it writes an issue DRAFT to
# .deploy-validate/issues/ instead, so a cycle never blocks on the network.
#
# Usage:
#   scripts/deploy-validate-agent.sh [--fresh] [--footprint=docker|native|both]
#                                    [--restart-only] [--no-deploy]
#                                    [--skip-tests] [--openclaw|--no-openclaw]
#                                    [--create-issues] [--dry-run]
#                                    [--cycle=N] [--interval=SECONDS] [--help]
#
#   --fresh           Clean build: startUniverse rebuilds all images --no-cache
#                     and wipes the perception_sources volume.
#   --footprint=...   Which lanes to validate (default: both):
#                       docker  containerized restart matrix only (Phase 3)
#                       native  local-process lane only (Phase 3N)
#                       both    both lanes. OpenClaw + localAIStack are always
#                               containerized only, regardless of this flag.
#   --restart-only    Skip the full deploy; assume the stack is up and only run
#                     the per-unit restart matrix + tests.
#   --no-deploy       Skip Phase 1 entirely (health-gate the current stack).
#   --skip-tests      Skip Phase 4 operational tests.
#   --openclaw / --no-openclaw   Include / exclude the OpenClaw unit. OpenClaw is
#                     included by default (deployed via startUniverse --openclaw,
#                     health-gated, restarted, and exercised by the test gate).
#                     Pass --no-openclaw to skip it.
#   --create-issues   File/refresh GitHub issues on failure (needs gh + network).
#   --dry-run         Plan only — delegates to startUniverse.sh --dry-run, lists
#                     the restart matrix and test gate, starts nothing.
#   --cycle=N         Repeat the whole workflow N times (default 1).
#   --interval=S      Seconds to wait between cycles (default 0).
#   --help            This message.
#
# Environment:
#   DEPLOYMENT_MACHINE_CORPUS=regression|standard-deployment|full
#     Default is `regression`. standard-deployment boots 12 machines and none of
#     them is one the RAG/session deployment gates assert on, so those gates
#     failed against a universe that never contained what they test. The
#     regression corpus adds the ring (propagation), the contended trio (the
#     only machines that make the arbiter run), the escalation trio (the only
#     machines that dispatch an escalation), and localAIStack's RAG trio.
#                     Machine corpus passed to startUniverse during deployment
#                     validation (default: standard-deployment).
#   DEPLOYMENT_POST_START_FULL_CORPUS=off|seed
#                     Optional full corpus seed after stack completion
#                     (default: off).
# =============================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CI_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
WS="$(cd "$CI_DIR/.." && pwd)"

SCALA_DIR="$WS/RealityEngine_Scala"
MGR_DIR="$WS/RealityEngine_Manager"
MACHINES_DIR="$WS/RealityEngine_Machines"
# CPP_DIR/LSP_DIR were referenced by phase_native_lane but never assigned. Under
# `set -u` that aborted the run at the first CPP line — taking Phase 4 and the
# Phase 5 summary with it, and skipping the two runtimes for which native is the
# *only* lane. The agent reported exit 1 with no summary and no roadmap status.
CPP_DIR="$WS/RealityEngine_CPP"
LSP_DIR="$WS/RealityEngine_LSP"
LAS_DIR="$WS/localAIStack"
OCS_DIR="$WS/localOpenClawStack"

# The CI docker-compose.yml requires these for build contexts. Export them so
# direct `docker compose` calls in the restart matrix interpolate the same way
# startUniverse.sh does.
#
# MACHINES_DIR stays the *repository* — it is what `$MACHINES_DIR/node_modules`
# and the repo-presence checks mean. The RE's machine volume is a different
# question and now reads MACHINE_CORPUS_DIR, resolved per compose call by
# corpus_dir() below.
export SCALA_DIR MGR_DIR MACHINES_DIR

# The corpus this deployment actually selected, from the stamp startUniverse
# writes. Resolved fresh at each call rather than once at the top, because the
# stamp does not exist until Phase 1 has deployed.
#
# Without this the restart matrix recreated `reality-engine` with the full
# 1,328-machine repo mounted, discarding whatever corpus had just been
# materialized — so --machine-corpus was honoured by the materializer and
# silently dropped by the container (#328). Three deployment gates then failed
# against a universe that never held the machines they assert on.
corpus_dir() {
  local sel="$CI_DIR/.universe-engine-selection" stamped=""
  [ -f "$sel" ] && stamped="$(sed -n 's/^MACHINE_CORPUS_ACTIVE_DIR=//p' "$sel" | tail -1)"
  if [ -n "$stamped" ] && [ -d "$stamped/machines" ]; then
    printf '%s' "$stamped"
  else
    printf '%s' "$MACHINES_DIR"
  fi
}

# The OpenClaw agent profile the deploy resolved from its machine corpus. The
# restart matrix used to run `scripts/start.sh` bare, which defaults to `full`,
# so a regression deploy (21 machines, 15 agents) came back from its restart
# carrying all 1,322 agents. The security audit then needed ~120s against a 45s
# budget and the restart was failed (localOpenClawStack#51). Same shape as
# corpus_dir() above: the deploy's choice has to survive the restart.
stamped_agent_profile() {
  local sel="$CI_DIR/.universe-engine-selection"
  [ -f "$sel" ] && sed -n 's/^AGENT_PROFILE=//p' "$sel" | tail -1
}

# The HealthKit bridge token the deploy enabled, unless it ran with
# --no-healthkit-token (then empty, and the PE stays unauthenticated as deployed).
deploy_healthkit_token() {
  [ -n "${HEALTHKIT_BRIDGE_TOKEN:-}" ] && { printf '%s' "$HEALTHKIT_BRIDGE_TOKEN"; return; }
  # shellcheck source=lib/healthkit-token.sh
  . "$CI_DIR/scripts/lib/healthkit-token.sh"
  healthkit_token_read "$CI_DIR"
}

STATE_DIR="$CI_DIR/.deploy-validate"
ISSUE_DIR="$STATE_DIR/issues"
RUN_TS="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_LOG="$STATE_DIR/run-$RUN_TS.log"
ROADMAP_OUT="$STATE_DIR/roadmap-status.md"

# ── Flags ───────────────────────────────────────────────────────────────────
FRESH=false
FOOTPRINT="both"         # docker | native | both
DO_DEPLOY=true
RESTART_ONLY=false
DO_TESTS=true
OPENCLAW="yes"           # yes | no | auto — default includes OpenClaw explicitly
CREATE_ISSUES=false
DRY_RUN=false
CYCLES=1
INTERVAL=0
DOCKER_LANE_BLOCKERS=""  # set per cycle by run_cycle — see native_proxy_blockers
DOCKER_LANE_REFUSED=false

# ── Colours / logging ───────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'
_log() { echo -e "$*" | tee -a "$RUN_LOG" >&2; }
ok()   { _log "${GREEN}✓${NC} $*"; }
info() { _log "${YELLOW}ℹ${NC} $*"; }
warn() { _log "${RED}⚠${NC} $*"; }
hdr()  { _log "\n${CYAN}${BOLD}─── $* ───${NC}"; }

# ── Result accumulation:  "STATUS|phase|label|owner_repo|note" ──────────────
declare -a RESULTS=()
record() { RESULTS+=("$1|$2|$3|${4:-}|${5:-}"); }
PASS_N=0; FAIL_N=0; SKIP_N=0

print_usage() { sed -n '2,52p' "$0" | sed 's/^# \{0,1\}//'; }

for arg in "$@"; do
  case "$arg" in
    --fresh)          FRESH=true ;;
    --footprint=*)    FOOTPRINT="${arg#*=}" ;;
    --restart-only)   RESTART_ONLY=true; DO_DEPLOY=false ;;
    --no-deploy)      DO_DEPLOY=false ;;
    --skip-tests)     DO_TESTS=false ;;
    --openclaw)       OPENCLAW=yes ;;
    --no-openclaw)    OPENCLAW=no ;;
    --create-issues)  CREATE_ISSUES=true ;;
    --dry-run)        DRY_RUN=true ;;
    --cycle=*)        CYCLES="${arg#*=}" ;;
    --interval=*)     INTERVAL="${arg#*=}" ;;
    --help|-h)        print_usage; exit 0 ;;
    *) echo "Unknown argument: $arg"; print_usage; exit 2 ;;
  esac
done

case "$FOOTPRINT" in docker|native|both) ;; *) echo "Bad --footprint=$FOOTPRINT (docker|native|both)"; exit 2 ;; esac

# FRESH is the string "true"/"false", so ${FRESH:+...} would wrongly trigger on
# "false" (non-empty). Derive explicit flag/label strings keyed on the value.
FRESH_FLAG=""; FRESH_LABEL=""
if [ "$FRESH" = true ]; then FRESH_FLAG="--fresh"; FRESH_LABEL=" (--fresh clean build)"; fi

mkdir -p "$STATE_DIR" "$ISSUE_DIR"

# ── Single-instance lock ────────────────────────────────────────────────────
# Two concurrent runs collide on the buildx/compose lock and race image/volume
# teardown (esp. with --fresh). mkdir is atomic, so it is a safe lock primitive.
LOCK_DIR="$STATE_DIR/.lock"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  _other="$(cat "$LOCK_DIR/pid" 2>/dev/null || echo '?')"
  if [ "$_other" != "?" ] && kill -0 "$_other" 2>/dev/null; then
    echo "Another deploy-validate-agent is already running (pid $_other). Aborting." >&2
    exit 3
  fi
  # Stale lock from a crashed run — reclaim it.
  rm -rf "$LOCK_DIR"; mkdir "$LOCK_DIR"
fi
echo "$$" > "$LOCK_DIR/pid"
trap 'rm -rf "$LOCK_DIR"' EXIT INT TERM

: > "$RUN_LOG"

# ── HTTP poll helper (TLS-insensitive; RE/PE use self-signed certs) ─────────
poll() {
  local url="$1" label="$2" max="${3:-30}" flags="${4:--skf}"
  local n=0
  while [ "$n" -lt "$max" ]; do
    curl $flags --max-time 4 "$url" >/dev/null 2>&1 && { ok "$label"; return 0; }
    n=$((n+1)); sleep 2
  done
  warn "$label — no response after $((max*2))s ($url)"
  return 1
}

# =============================================================================
# Issue routing — failures map to the repo that owns the failing unit.
# =============================================================================
owner_repo() {  # owner_repo <unit-key>  ->  jateeter/<repo>
  case "$1" in
    reality-engine|re|scala)       echo "RealityEngine_Scala" ;;
    manager|visualizer|pe)         echo "RealityEngine_Manager" ;;
    cpp)                           echo "RealityEngine_CPP" ;;
    lsp)                           echo "RealityEngine_LSP" ;;
    localai|localai-api|infra-localai) echo "localAIStack" ;;
    openclaw)                      echo "localOpenClawStack" ;;
    tests|machines|corpus)         echo "RealityEngine_Machines" ;;
    *)                             echo "RealityEngine_CI" ;;   # orchestration default
  esac
}
GH_OWNER="jateeter"

gh_ready() {
  command -v gh >/dev/null 2>&1 || return 1
  gh auth status >/dev/null 2>&1 || return 1
  return 0
}

# Open or refresh a single deduplicated issue per (repo, unit). The marker line
# makes the issue idempotent across cycles: we search for it and comment rather
# than spawn duplicates.
file_issue() {
  local unit="$1" phase="$2" label="$3" note="$4"
  local repo; repo="$(owner_repo "$unit")"
  # The dedup key, and it must be VISIBLE text.
  #
  # This was an HTML comment: `<!-- deploy-validate-agent:unit:phase -->`.
  # GitHub's `in:body` search does not index HTML comments, so the lookup below
  # matched nothing on every run and a fresh issue was filed each cycle.
  # Measured before the fix, on RealityEngine_Machines:
  #
  #   search for the exact marker   ->  0 results
  #   the same string as plain text ->  8 results
  #   open issues with that title   ->  8
  #
  # Twelve duplicates across four repos, and the 6-hourly schedule was adding
  # roughly four a day. A dedup key the search engine cannot see is not a dedup
  # key. This one is rendered in the issue footer where search can reach it.
  local marker="deploy-validate-agent-key: ${unit}/${phase}"
  local title="[deploy-validate] ${phase}: ${label}"
  local body
  body="$(cat <<EOF
**Detected by** \`deploy-validate-agent.sh\` on $(date -u +%FT%TZ)
**Cycle phase:** ${phase}
**Failing unit:** \`${unit}\`  →  routed to \`${GH_OWNER}/${repo}\`

## What failed
${label}

## Detail
${note:-No additional detail captured.}

## Reproduce
\`\`\`bash
cd ${CI_DIR}
scripts/deploy-validate-agent.sh ${FRESH_FLAG:+$FRESH_FLAG }--restart-only   # focused re-run
# or full cycle:
scripts/deploy-validate-agent.sh ${FRESH_FLAG}
\`\`\`

Run log: \`${RUN_LOG}\`

---
<sub>${marker}</sub>
EOF
)"

  if [ "$CREATE_ISSUES" = false ]; then
    return 0
  fi

  if gh_ready; then
    # Dedup: find an open issue carrying our marker for this unit+phase.
    local existing
    # Quoted so the phrase matches as a unit; the key is visible text, so
    # `in:body` can actually find it. Falls back to a title match, because a
    # dedup that silently files a duplicate is the failure mode being fixed.
    existing="$(gh issue list -R "$GH_OWNER/$repo" --state open --search "\"$marker\" in:body" \
                  --json number --jq '.[0].number' 2>/dev/null || true)"
    if [ -z "$existing" ] || [ "$existing" = "null" ]; then
      existing="$(gh issue list -R "$GH_OWNER/$repo" --state open --limit 100 \
                    --json number,title \
                    --jq "[.[] | select(.title == \"$title\")] | .[0].number" 2>/dev/null || true)"
    fi
    if [ -n "$existing" ] && [ "$existing" != "null" ]; then
      gh issue comment -R "$GH_OWNER/$repo" "$existing" \
        --body "$(printf 'Recurred on %s (cycle phase %s).\n\n%s' "$(date -u +%FT%TZ)" "$phase" "$note")" >/dev/null 2>&1 \
        && info "Updated existing issue $GH_OWNER/$repo#$existing" \
        || warn "Could not comment on $GH_OWNER/$repo#$existing"
    else
      local url err
      # Labels are best-effort. `--label` makes `gh issue create` fail outright
      # when a label is absent from the target repo ("could not add label:
      # 'deployment' not found"), and neither of these exists in most repos
      # here. That failure used to be swallowed by 2>/dev/null and the finding
      # was lost entirely — no issue, and no draft either, because the draft
      # fallback below only fires when gh is *unavailable*. An agent whose one
      # job is to not lose findings must not lose them when gh works.
      err="$(mktemp)"
      url="$(gh issue create -R "$GH_OWNER/$repo" --title "$title" --body "$body" \
               --label "deployment,validation-agent" 2>"$err" || true)"
      if [ -z "$url" ]; then
        # Retry unlabelled before giving up — the labels carry no information the
        # body does not already have.
        url="$(gh issue create -R "$GH_OWNER/$repo" --title "$title" --body "$body" \
                 2>>"$err" || true)"
      fi
      if [ -n "$url" ]; then
        ok "Filed issue: $url"
      else
        # Every path failed: fall through to a draft rather than drop it.
        local draft="$ISSUE_DIR/${repo}__${unit}__${phase}.md"
        { echo "# $title"; echo "# repo: $GH_OWNER/$repo"; echo ""; echo "$body"; } > "$draft"
        warn "gh issue create failed for $repo ($(tr -d '\n' < "$err" | cut -c1-120)) — wrote draft: $draft"
      fi
      rm -f "$err"
    fi
  else
    # Offline / unauthenticated fallback: write a draft so the cycle never blocks.
    local draft="$ISSUE_DIR/${repo}__${unit}__${phase}.md"
    { echo "# $title"; echo "# repo: $GH_OWNER/$repo"; echo ""; echo "$body"; } > "$draft"
    warn "gh unavailable — wrote issue draft: $draft"
  fi
}

# Central failure handler: log, record, and (maybe) file an issue.
fail() {  # fail <unit> <phase> <label> <note>
  warn "FAIL [$2] $3"
  record FAIL "$2" "$3" "$(owner_repo "$1")" "$4"
  FAIL_N=$((FAIL_N+1))
  file_issue "$1" "$2" "$3" "$4"
}
pass() { ok "$3"; record PASS "$2" "$3" "" ""; PASS_N=$((PASS_N+1)); }
skip() { info "SKIP $3 — $4"; record SKIP "$2" "$3" "" "$4"; SKIP_N=$((SKIP_N+1)); }

# =============================================================================
# Phase 0 · Preflight
# =============================================================================
phase_preflight() {
  hdr "Phase 0 · Preflight"
  docker info >/dev/null 2>&1 \
    && pass orchestration preflight "Docker daemon reachable" \
    || { fail orchestration preflight "Docker daemon not running" "Start Docker Desktop"; return 1; }
  docker compose version >/dev/null 2>&1 \
    && pass orchestration preflight "docker compose v2 present" \
    || { fail orchestration preflight "docker compose v2 missing" "Install Docker Desktop >= 3.x"; return 1; }
  [ -f "$CI_DIR/.env" ] \
    && pass orchestration preflight ".env present" \
    || { fail orchestration preflight ".env missing" "cp .env.example .env and configure"; return 1; }
  local missing=""
  for f in certs/server.crt certs/server.key certs/ca.crt certs/keystore.p12; do
    [ -f "$CI_DIR/$f" ] || missing="$missing $f"
  done
  [ -z "$missing" ] \
    && pass orchestration preflight "TLS certs present" \
    || fail orchestration preflight "Missing TLS certs:$missing" "Run certs/generate-dev-certs.sh"
  # Six CI compose services and four localAIStack services declare
  # `driver: loki`. Without it they fail to create, and that used to surface as
  # eleven health findings filed against six repos (RealityEngine_CI#362).
  local loki
  loki=$(loki_driver_state)
  [ "$loki" = true ] \
    && pass orchestration preflight "Loki Docker logging driver enabled" \
    || fail orchestration preflight "Loki Docker logging driver not ready ($loki)" \
            "sudo bash scripts/setup-loki-driver.sh"
  for d in "$SCALA_DIR:scala" "$MGR_DIR:manager" "$MACHINES_DIR:machines" "$LAS_DIR:localai"; do
    local p="${d%%:*}" k="${d##*:}"
    [ -d "$p" ] && pass "$k" preflight "Sibling repo present: ${p##*/}" \
                || fail "$k" preflight "Sibling repo missing: ${p##*/}" "Clone it as a sibling of RealityEngine_CI"
  done
  if [ "$CREATE_ISSUES" = true ]; then
    gh_ready && ok "gh authenticated — issues will be filed on GitHub" \
             || warn "gh not authenticated/offline — failures will be written as drafts to $ISSUE_DIR"
  fi
  return 0
}

# =============================================================================
# Docker-lane blockers — a native universe holding the TLS-proxy ports.
# =============================================================================
# Prints one line per TLS-proxy port held by a native process from this
# workspace. com.docker.backend is skipped: it is Docker's own port proxy, and
# `docker compose down` frees what it holds (see phase_deploy for why it must
# never be killed).
native_proxy_blockers() {
  local proxy_ports="3001 3004 5001 5173"
  for _port in $proxy_ports; do
    local _pid _exe _cwd
    _pid="$(lsof -ti ":$_port" -sTCP:LISTEN 2>/dev/null | head -1)"
    [ -n "$_pid" ] || continue
    _exe="$(ps -o comm= -p "$_pid" 2>/dev/null)"
    case "$_exe" in *com.docker*|*Docker*) continue ;; esac
    _cwd="$(lsof -a -p "$_pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
    case "$_cwd" in
      "$WS"/*) printf '  :%s  pid %s  %s  (%s)\n' "$_port" "$_pid" "$_exe" "$_cwd" ;;
    esac
  done
}

# One orchestration finding for a blocked Docker lane, whichever phase meets it
# first. Refusing the deploy was not enough on its own: run_cycle ignored the
# refusal and went on to health-gate and restart the Docker stack it had just
# declined to start. Those probes go through the TLS proxy, which cannot bind,
# so every one of them failed and was filed against the runtime it named —
# RealityEngine_Scala#118 (RE :5001 unhealthy) and #119 (RE container did not
# come back after restart) are that, not a Scala defect.
refuse_docker_lane() {  # refuse_docker_lane <phase>
  [ "$DOCKER_LANE_REFUSED" = true ] && return 0
  DOCKER_LANE_REFUSED=true
  fail orchestration "$1" \
    "a native universe holds the TLS-proxy ports; the Docker lane cannot bind them" \
    "$(printf "Stop the native universe first:\n  cd %s && ./stopUniverse.sh\n\nHolders:\n%s" "$CI_DIR" "$DOCKER_LANE_BLOCKERS")"
  warn "Refusing the Docker lane: the TLS proxy would fail to bind, and every"
  warn "service behind it would be reported unhealthy when none of them is."
  printf '%s\n' "$DOCKER_LANE_BLOCKERS" | while IFS= read -r _l; do [ -n "$_l" ] && warn "$_l"; done
}

# =============================================================================
# Phase 1 · Full deploy (Docker AI path)
# =============================================================================
phase_deploy() {
  hdr "Phase 1 · Full deploy via startUniverse.sh${FRESH_LABEL}"
  local oc_flag=""
  case "$OPENCLAW" in yes) oc_flag="--openclaw" ;; no) oc_flag="--no-openclaw" ;; esac
  if [ "$DRY_RUN" = true ]; then
    info "Dry-run: ./startUniverse.sh --dry-run ${FRESH_FLAG:+$FRESH_FLAG }$oc_flag --machine-corpus=${DEPLOYMENT_MACHINE_CORPUS:-regression}"
    ( cd "$CI_DIR" && bash ./startUniverse.sh --dry-run $FRESH_FLAG $oc_flag "--machine-corpus=${DEPLOYMENT_MACHINE_CORPUS:-regression}" ) \
      && pass orchestration deploy "startUniverse dry-run plan coherent" \
      || fail orchestration deploy "startUniverse dry-run failed preflight" "See $RUN_LOG"
    return 0
  fi
  # startUniverse.sh's port-conflict preflight runs BEFORE its own orphan
  # cleanup, so a previously-running universe makes it die on the RE ports
  # (3001/3004/3005/5001/5173). Tear the existing DOCKER stack down first —
  # but Docker-natively.
  #
  # DO NOT use `stopUniverse.sh --all` here. It delegates to
  # RealityEngine_Manager/stop.sh and runs _sweep_native_ports, both of which
  # `kill -KILL` whatever holds ports 3001/5173/5001. When the containerized
  # stack is up, *all of those ports are bound by a single PID —
  # `com.docker.backend`*, Docker Desktop's port proxy. SIGKILLing it takes the
  # whole daemon down deterministically (this is why earlier --fresh runs died
  # with "Docker daemon not running" right after teardown). `docker compose
  # down` frees the ports by removing the containers and never touches the
  # Docker backend process.
  # …and a NATIVE universe holds the same ports, which the paragraph above does
  # not cover. `docker compose down` frees only what Docker bound. When
  # startUniverse.sh has been run natively, RealityEngine_Manager's visualizer
  # backend owns :3001 as an ordinary node process, the TLS proxy cannot bind
  # it, and the proxy never starts.
  #
  # That is the whole of RealityEngine_Manager#126, #125 and #127. The TLS proxy
  # is the single front door for every https:// health probe in this script —
  # RE :5001, PE :3004, Visualizer :3001/:5173 — so one unbound port reports
  # five services unhealthy, none of which is. Across twenty archived runs the
  # correlation is exact: every run where the proxy started has zero health
  # failures, and every run where it failed to bind :3001 has five. In those
  # runs `reality-engine-perception-backend` reached "Started" every time.
  #
  # Detected and reported, never killed. The paragraph above explains why a
  # blunt kill is dangerous — when the containers are up, all these ports belong
  # to one PID, com.docker.backend, and SIGKILLing it takes the daemon down. So
  # this looks at *what* holds the port and only refuses when the holder is a
  # native process from this workspace.
  if [ -n "$DOCKER_LANE_BLOCKERS" ]; then
    refuse_docker_lane deploy
    return 1
  fi

  info "Pre-deploy teardown (docker compose down: CI, localAIStack, OpenClaw)..."
  ( cd "$CI_DIR" && docker compose down --remove-orphans ) >>"$RUN_LOG" 2>&1 || true
  if [ -f "$LAS_DIR/docker-compose.yml" ]; then
    ( cd "$LAS_DIR" && docker compose down --remove-orphans ) >>"$RUN_LOG" 2>&1 || true
  fi
  if [ -f "$OCS_DIR/docker-compose.yml" ]; then
    ( cd "$OCS_DIR" && docker compose down --remove-orphans ) >>"$RUN_LOG" 2>&1 || true
  fi
  sleep 2
  # From here on this phase has stopped the CI, localAIStack and OpenClaw
  # stacks. If it fails before startUniverse.sh finishes, none of them is
  # running because of that, not because any of them is broken.
  DEPLOY_TORE_DOWN=true
  if docker info >/dev/null 2>&1; then
    ok "Docker daemon healthy after teardown"
  else
    DEPLOY_FAILED=true
    fail orchestration deploy "Docker daemon down after compose-down teardown" \
      "Unexpected — compose down should not affect the daemon; investigate Docker Desktop"
    return 1
  fi
  # The Docker lane publishes its own instance registry (scala-1/cpp-1/lsp-1,
  # the engine-* containers). Remove a stale /tmp/re-registry/re-registry.json
  # left by a prior native run first, so nothing between here and that publish
  # can resolve dead native endpoints (a stale registry => false "live stack down").
  rm -f "${RE_REGISTRY_FILE:-/tmp/re-registry/re-registry.json}" 2>/dev/null || true
  local machine_corpus="${DEPLOYMENT_MACHINE_CORPUS:-regression}"
  local post_start_full_corpus="${DEPLOYMENT_POST_START_FULL_CORPUS:-off}"
  local args=( --warn-only "--machine-corpus=$machine_corpus" "--post-start-full-corpus=$post_start_full_corpus" )
  [ "$FRESH" = true ] && args+=( --fresh )
  [ -n "$oc_flag" ] && args+=( "$oc_flag" )
  info "Running: ./startUniverse.sh ${args[*]}"
  if ( cd "$CI_DIR" && bash ./startUniverse.sh "${args[@]}" ) >>"$RUN_LOG" 2>&1; then
    pass orchestration deploy "startUniverse.sh completed"
  else
    DEPLOY_FAILED=true
    fail orchestration deploy "startUniverse.sh exited non-zero" "Inspect tail of $RUN_LOG"
    return 1
  fi
  # Surface any integration warnings the orchestrator recorded.
  if [ -f /tmp/universe-manifest.json ]; then
    local w; w="$(python3 -c "import json;print(json.load(open('/tmp/universe-manifest.json')).get('warns',0))" 2>/dev/null || echo 0)"
    [ "${w:-0}" -gt 0 ] && warn "startUniverse recorded $w integration warning(s) — see $RUN_LOG"
  fi
  return 0
}

# =============================================================================
# Phase 2 · Health gate — public Docker endpoints
# =============================================================================
BLOCKED_WHY="Docker lane blocked by a native universe (orchestration finding)"

container_running() { docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$1"; }

# A failed probe while the Docker lane is blocked is a finding only when the
# container it names is running. The refused deploy started nothing, so an
# absent container is the blocked lane again, not a defect in the stack it
# belongs to: RealityEngine_LSP#166 and localAIStack#136 (2026-10-24) were
# filed that way while a native universe held the proxy ports. A container
# that is running and does not answer is still filed.
# probe_unit <unit> <url> <label> <timeout> <container> <pass-msg> <fail-msg> [poll flags]
probe_unit() {
  local unit="$1" url="$2" label="$3" t="$4" ctr="$5" ok_msg="$6" bad_msg="$7"
  if poll "$url" "$label" "$t" "${@:8}"; then
    pass "$unit" health "$ok_msg"
  elif [ -n "$DOCKER_LANE_BLOCKERS" ] && ! container_running "$ctr"; then
    skip "$unit" health "$label" "$BLOCKED_WHY; $ctr not running"
  else
    fail "$unit" health "$bad_msg" "docker logs $ctr"
  fi
}

# engine_pair_health <runtime> <re-port> <pe-port>
engine_pair_health() {
  local rt="$1" re="$2" pe="$3"
  probe_unit "$rt" "http://localhost:$re/api/health" "$rt RE container (:$re)" 20 "re-engine-$rt-re" \
    "$rt RE container healthy (:$re)" "$rt RE container unhealthy (:$re)" "-sf"
  probe_unit "$rt" "http://localhost:$pe/api/health" "$rt PE container (:$pe)" 20 "re-engine-$rt-pe" \
    "$rt PE container healthy (:$pe)" "$rt PE container unhealthy (:$pe)" "-sf"
}

phase_health() {
  hdr "Phase 2 · Health gate (public Docker endpoints)"
  # A deploy that tore the stacks down and then failed started nothing, so
  # every probe below would fail and be filed against the service it names.
  # That is how localOpenClawStack#39 (gateway :18789) and localAIStack#86
  # (API :4000, Qdrant :4333) were filed: in all three runs startUniverse.sh
  # stopped at its port preflight after this agent's own teardown, and the
  # restart matrix in the same runs brought the gateway back healthy. The one
  # finding is the deploy failure, already filed against orchestration.
  if [ "$DEPLOY_FAILED" = true ] && [ "$DEPLOY_TORE_DOWN" = true ]; then
    local why="deploy failed after teardown; nothing was started (orchestration finding)"
    skip reality-engine health "RE API (:5001)" "$why"
    skip manager health "PE API (:3004)" "$why"
    skip manager health "Visualizer backend (:3001)" "$why"
    skip manager health "Visualizer UI (:5173)" "$why"
    skip localai health "localAIStack API (:4000)" "$why"
    skip localai health "Qdrant (:4333)" "$why"
    [ "$OPENCLAW" != "no" ] && skip openclaw health "OpenClaw gateway (:18789)" "$why"
    local rt
    for rt in scala cpp lsp rust go; do skip "$rt" health "$rt RE+PE containers" "$why"; done
    return 0
  fi
  # With the Docker lane blocked, the RE/PE/Visualizer probes measure nothing
  # Docker owns: :5001/:3004 go through a proxy that never bound, and
  # :3001/:5173 answer from the native universe's Manager — a pass there would
  # be credited to containers that are not running. Skipped, not failed; the
  # blocked lane is reported once, as an orchestration finding.
  if [ -n "$DOCKER_LANE_BLOCKERS" ]; then
    refuse_docker_lane health
    skip reality-engine health "RE API (:5001)" "$BLOCKED_WHY"
    skip manager health "PE API (:3004)" "$BLOCKED_WHY"
    skip manager health "Visualizer backend (:3001)" "$BLOCKED_WHY"
    skip manager health "Visualizer UI (:5173)" "$BLOCKED_WHY"
  else
  poll "https://localhost:5001/api/health" "RE API (:5001)" 20      && pass reality-engine health "RE API healthy"          || fail reality-engine health "RE API unhealthy (:5001)" "docker logs reality-engine-app"
  poll "https://localhost:3004/api/health" "PE API (:3004)" 20      && pass manager health "PE API healthy"                 || fail manager health "PE API unhealthy (:3004)" "docker logs reality-engine-perception-backend"
  poll "http://localhost:3001/health" "Visualizer backend (:3001)" 15 && pass manager health "Visualizer backend healthy"  || fail manager health "Visualizer backend unhealthy (:3001)" "docker logs reality-engine-visualizer-backend"
  poll "http://localhost:5173/" "Visualizer UI (:5173)" 15         && pass manager health "Visualizer UI reachable"        || fail manager health "Visualizer UI unreachable (:5173)" "docker logs reality-engine-visualizer-frontend"
  fi
  # The engine trio the instance registry lists (scala-1/cpp-1/lsp-1), plain
  # HTTP on their own ports — not behind the TLS proxy, so a native universe
  # blocking the proxy does not block these. They, localAI and the gateway may
  # still be up from an earlier Docker deploy, so they are probed; probe_unit
  # skips what a blocked lane never started.
  engine_pair_health scala 6101 6100
  engine_pair_health cpp   6301 6300
  engine_pair_health lsp   6601 6600
  # Voters since 2026-12-09 (owner, #839).
  engine_pair_health rust  6901 6900
  engine_pair_health go    6951 6950
  probe_unit localai "http://localhost:4000/health" "localAIStack API (:4000)" 15 localai_api \
    "localAIStack API healthy" "localAIStack API unhealthy (:4000)"
  probe_unit localai "http://localhost:4333/collections" "Qdrant (:4333)" 15 localai_qdrant \
    "Qdrant reachable" "Qdrant unreachable (:4333)"
  if [ "$OPENCLAW" != "no" ]; then
    if curl -sf --max-time 4 "http://localhost:18789/healthz" >/dev/null 2>&1; then
      pass openclaw health "OpenClaw gateway healthy (:18789)"
    elif [ -n "$DOCKER_LANE_BLOCKERS" ]; then
      # Natively it is a LaunchAgent, in Docker a compose service; either way the
      # refused deploy did not start it.
      skip openclaw health "OpenClaw gateway (:18789)" "$BLOCKED_WHY; not started"
    else
      [ "$OPENCLAW" = "yes" ] && fail openclaw health "OpenClaw gateway unhealthy (:18789)" "docker logs openclaw-gateway" \
                              || skip openclaw health "OpenClaw gateway" "not started (auto mode)"
    fi
  fi
}

# =============================================================================
# Phase 3 · Restart matrix — stop→start→re-health each deployable unit.
# Docker footprint: RE/Manager restart via compose service recreate; the
# localAIStack and OpenClaw repos restart via their own scripts/start.sh.
# =============================================================================
# The bare `- NAME` entries in a compose service's environment list: values the
# service takes from the shell that runs `docker compose`, not from the file.
compose_passthrough_names() {  # <service> [compose-file]
  python3 - "$1" "${2:-$CI_DIR/docker-compose.yml}" <<'PYEOF'
import re
import sys

svc, path = sys.argv[1], sys.argv[2]
in_services = in_svc = in_env = False
svc_indent = env_indent = -1
for raw in open(path, encoding="utf-8"):
    line = raw.rstrip("\n")
    body = line.strip()
    if not body or body.startswith("#"):
        continue
    indent = len(line) - len(line.lstrip(" "))
    if indent == 0:
        in_services, in_svc, in_env = body == "services:", False, False
        continue
    if not in_services:
        continue
    if in_svc and indent <= svc_indent:
        in_svc = in_env = False
    if not in_svc:
        if body == f"{svc}:":
            in_svc, svc_indent = True, indent
        continue
    if in_env and indent <= env_indent:
        in_env = False
    if not in_env:
        if body == "environment:":
            in_env, env_indent = True, indent
        continue
    m = re.match(r"-\s*([A-Za-z_][A-Za-z0-9_]*)\s*$", body)
    if m:
        print(m.group(1))
PYEOF
}

# NAME=VALUE for each pass-through variable of <svc...>, read from the running
# container — what the deployment actually gave it.
#
# startUniverse.sh exports these (TRIGGERS_ENABLED, TRIGGER_DISPATCH_MODE, the
# ACP_* defaults, HEALTHKIT_BRIDGE_TOKEN) in its own shell. This one never had
# them, so a recreate brought the PE back with compose's empty values: trigger
# dispatch off, and every Phase 4 suite that dispatches failed against a PE that
# could not ("the seed produced no envelopes", RealityEngine_Machines#126).
# Carrying them from the container keeps a restart a restart, whatever the
# deployment chose, and follows the compose file instead of a copied list.
deployed_passthrough_env() {  # <svc...>
  local svc cid name names env_dump
  for svc in "$@"; do
    cid="$(cd "$CI_DIR" && docker compose ps -q "$svc" 2>/dev/null | head -1)"
    [ -n "$cid" ] || continue
    names="$(compose_passthrough_names "$svc")"
    [ -n "$names" ] || continue
    env_dump="$(docker inspect "$cid" --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null)" || continue
    while IFS= read -r name; do
      [ -n "$name" ] || continue
      printf '%s\n' "$env_dump" | grep -m1 "^${name}=" || true
    done <<< "$names"
  done
}

# The host address the deploy registered under, read back from the instance
# registry startUniverse.sh wrote. visualizer-backend's ALLOWED_ORIGINS is built
# from it, and this shell never had it: a recreate without it would come back
# allowing localhost only.
deployed_host_ip() {
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("host",""))' \
    "${RE_REGISTRY_FILE:-/tmp/re-registry/re-registry.json}" 2>/dev/null || true
}

restart_compose_service() {  # <unit> <health-url> <label> <svc...>
  local unit="$1" url="$2" label="$3"; shift 3
  local svcs=( "$@" ) build=() carried=() kv
  [ "$FRESH" = true ] && build=( --build )
  info "Restarting $label (compose: ${svcs[*]})..."
  while IFS= read -r kv; do
    [ -n "$kv" ] && carried+=( "$kv" )
  done < <(deployed_passthrough_env "${svcs[@]}")
  # The PE container takes HEALTHKIT_BRIDGE_TOKEN from the caller's environment
  # (docker-compose.yml). startUniverse.sh resolved it at deploy; this shell
  # never had it, so a recreated PE came back with ingest auth off and accepted
  # any token (run 20261002T133256Z: tokenConfigured=false after the restart).
  # Passed on this command only — exported, it would reach Phase 4's suites —
  # and after the carried values, so the resolved token is the one that holds.
  ( cd "$CI_DIR" && env ${carried[@]+"${carried[@]}"} \
      MACHINE_CORPUS_DIR="$(corpus_dir)" HEALTHKIT_BRIDGE_TOKEN="$(deploy_healthkit_token)" \
      HOST_IP="$(deployed_host_ip)" \
      docker compose up -d --force-recreate --no-deps ${build[@]+"${build[@]}"} "${svcs[@]}" ) >>"$RUN_LOG" 2>&1 \
    || { fail "$unit" restart "$label recreate failed" "docker compose up ${svcs[*]}"; return 1; }
  # Recreating a backend gives it a NEW container IP, but the nginx tls-proxy
  # resolves upstream hostnames once and caches the IP — so the public endpoint
  # (RE :5001, PE :3004, Viz :3001/:5173) 502s on the stale upstream until the
  # proxy re-resolves. Recreate the tls-proxy so it picks up the new IPs before
  # we health-check the public URL.
  ( cd "$CI_DIR" && MACHINE_CORPUS_DIR="$(corpus_dir)" docker compose up -d --force-recreate --no-deps tls-proxy ) >>"$RUN_LOG" 2>&1 || true
  poll "$url" "$label back up" 30 && pass "$unit" restart "$label restarted cleanly" \
                                  || fail "$unit" restart "$label did not return healthy after restart" "$url"
}

restart_repo_script() {  # <unit> <health-url> <label> <repo-dir> [start.sh args...]
  local unit="$1" url="$2" label="$3" dir="$4"; shift 4
  if [ ! -x "$dir/scripts/start.sh" ]; then
    skip "$unit" restart "$label" "$dir/scripts/start.sh not found"; return 0
  fi
  info "Restarting $label via ${dir##*/}/scripts/start.sh..."
  [ -x "$dir/scripts/stop.sh" ] && ( cd "$dir" && bash scripts/stop.sh ) >>"$RUN_LOG" 2>&1 || true
  if ( cd "$dir" && bash scripts/start.sh "$@" ) >>"$RUN_LOG" 2>&1; then
    poll "$url" "$label back up" 30 && pass "$unit" restart "$label restarted cleanly" \
                                    || fail "$unit" restart "$label unhealthy after start.sh" "$url"
  else
    fail "$unit" restart "$label scripts/start.sh failed" "See $RUN_LOG"
  fi
}

skip_engine_restarts() {  # <why>
  local rt
  for rt in scala cpp lsp rust go; do skip "$rt" restart "$rt RE+PE containers" "$1"; done
}

phase_restart_matrix() {
  hdr "Phase 3 · Restart matrix — CONTAINERIZED lane (per-unit)"
  if [ -n "$DOCKER_LANE_BLOCKERS" ]; then
    # Recreating these would start containers whose tls-proxy cannot bind, then
    # poll through it — the whole of RealityEngine_Scala#119.
    refuse_docker_lane restart
    local why="Docker lane blocked by a native universe (orchestration finding)"
    skip reality-engine restart "RE API (Scala container)" "$why"
    skip manager restart "Manager PE+Visualizer containers" "$why"
    skip_engine_restarts "$why"
  elif [ "$DEPLOY_FAILED" = true ] && [ "$DEPLOY_TORE_DOWN" = true ]; then
    # restart_compose_service recreates one service with --no-deps and then the
    # tls-proxy. nginx/tls-proxy.conf names every upstream statically with no
    # resolver, so nginx refuses to start while any of them is absent
    # (`host not found in upstream "grafana"`), and after a torn-down, failed
    # deploy all of them are. Both public endpoints then stay dark and the
    # failure is filed against the runtime: that is what Scala#119 and
    # Manager#127 recorded on 2026-09-12/13. The deploy failure is the finding.
    local why="deploy failed after teardown; the stack a --no-deps restart needs is not up (orchestration finding)"
    skip reality-engine restart "RE API (Scala container)" "$why"
    skip manager restart "Manager PE+Visualizer containers" "$why"
    skip_engine_restarts "$why"
  else
    restart_compose_service reality-engine "https://localhost:5001/api/health" "RE API (Scala container)" reality-engine
    restart_compose_service manager "https://localhost:3004/api/health" "Manager PE+Visualizer containers" \
        perception-engine-backend perception-engine-frontend visualizer-backend visualizer-frontend
    # Each runtime's RE and PE together: the PE holds the RE's URL, so a lone RE
    # recreate would test a pairing the deployment never has.
    # The five voters (QUORUM_CONTRACT.md, #839), each by its PE's compose port.
    local rt pe_port label
    for rt in scala:6100:Scala cpp:6300:C++ lsp:6600:LSP rust:6900:Rust go:6950:Go; do
      IFS=: read -r rt pe_port label <<< "$rt"
      restart_compose_service "$rt" "http://localhost:$pe_port/api/health" "$label RE+PE containers" \
          "engine-$rt-re" "engine-$rt-pe"
    done
  fi
  restart_repo_script localai "http://localhost:4000/health" "localAIStack" "$LAS_DIR"
  if [ "$OPENCLAW" = "yes" ] || { [ "$OPENCLAW" = "auto" ] && curl -sf --max-time 3 http://localhost:18789/healthz >/dev/null 2>&1; }; then
    local profile; profile="$(stamped_agent_profile)"
    if [ -z "$profile" ]; then
      warn "No AGENT_PROFILE stamped by startUniverse.sh; restarting OpenClaw with its default"
      restart_repo_script openclaw "http://localhost:18789/healthz" "OpenClaw gateway" "$OCS_DIR"
    else
      info "OpenClaw restarts with the deploy's agent profile: $profile"
      # A manifest profile resolves against the corpus the deploy materialised from.
      local full_dir; full_dir="$(sed -n 's/^FULL_MACHINES_DIR=//p' "$CI_DIR/.universe-engine-selection" 2>/dev/null | tail -1)"
      [ -n "$full_dir" ] && export OPENCLAW_CORPUS_MACHINES_ROOT="$full_dir/machines"
      restart_repo_script openclaw "http://localhost:18789/healthz" "OpenClaw gateway" "$OCS_DIR" \
        "--agent-profile=$profile"
    fi
  else
    skip openclaw restart "OpenClaw restart" "gateway not active"
  fi
}

# =============================================================================
# Phase 3N · Native runtime lane — local processes via each repo's start.sh.
# Validates start → health → restart-in-place → stop for the Scala/Manager/
# CPP/LSP runtimes. Runs on OS-assigned free ports + a dedicated "dv" instance
# id so it collides with neither the Docker stack (RE :5001, Viz :3001/:5173)
# nor a native universe's deterministic allocation (5100+, 5300+, 5600+).
# CPP/LSP have no container image — native is their only deployment lane.
# OpenClaw + localAIStack are intentionally excluded (containerized only).
# =============================================================================
have() { command -v "$1" >/dev/null 2>&1; }
resolve_sbt() {
  have sbt && { echo sbt; return 0; }
  local c
  for c in "$HOME/.sdkman/candidates/sbt/current/bin/sbt" /opt/homebrew/opt/sbt/bin/sbt; do
    [ -x "$c" ] && { echo "$c"; return 0; }
  done
  return 1
}
node_ok() { have node && node -e 'process.exit(+process.versions.node.split(".")[0]>=25?0:1)' 2>/dev/null; }
prereq_scala() { resolve_sbt >/dev/null 2>&1; }
prereq_cpp()   { have make && { have c++ || have g++ || have clang++; }; }
prereq_lsp()   { have sbcl && { [ -f "$WS/RealityEngine_LSP/quicklisp/setup.lisp" ] || [ -f "$HOME/quicklisp/setup.lisp" ]; }; }

DV_INST="dv"   # validation instance id — keeps PID files off the canonical band

# shellcheck source=scripts/allocate-ports.sh
source "$CI_DIR/scripts/allocate-ports.sh"
source "$CI_DIR/scripts/lib/loki-driver.sh"
# Node is established here, never inherited from the terminal: an interactive
# run on the shell's nvm default (25.5) failed the Manager suites (#126).
source "$CI_DIR/scripts/lib/node-env.sh"
establish_node || warn "Node ${RE_NODE_VERSION} could not be established via nvm"

# native_runtime <unit> <repo-dir> <prereq-fn> <label>
native_runtime() {
  local unit="$1" dir="$2" prereq="$3" label="$4"
  [ -d "$dir" ] || { skip "$unit" native "$label" "repo not found at $dir"; return 0; }
  [ -x "$dir/start.sh" ] || { skip "$unit" native "$label" "start.sh missing"; return 0; }
  if ! "$prereq"; then skip "$unit" native "$label" "toolchain prerequisites not installed"; return 0; fi

  # Ports the OS reports free, never a fixed pair.
  #
  # The lane used 5101/5100, 5301/5300 and 5601/5600, described as off-band.
  # They are not: they are instance 1 of each runtime in startUniverse's
  # deterministic allocation, so whenever a native universe was up the lane
  # started its validation engine onto ports that universe already held. Scala's
  # start.sh refused (`fatal: port 5100 is already in use`) and the lane filed
  # RealityEngine_Scala#120 against it. C++ carried on past the same collision,
  # and the poll then got an answer from the universe's engine and recorded
  # "native start + health OK" for a process it never started. The runtime that
  # refused was reported broken; the one that did not was reported healthy.
  # Neither result measured the engine under test.
  local re_port pe_port
  if ! _claim_free_port; then
    fail orchestration native "$label: no free port for the validation instance" "see $RUN_LOG"; return 0
  fi
  re_port="$_RE_ALLOCATED_PORT"
  if ! _claim_free_port; then
    fail orchestration native "$label: no free port for the validation instance" "see $RUN_LOG"; return 0
  fi
  pe_port="$_RE_ALLOCATED_PORT"

  # Scala builds its jar via sbt; forward a resolved sbt path so start.sh finds it.
  local -a env_extra=()
  [ "$unit" = scala ] && env_extra=( "SBT=$(resolve_sbt 2>/dev/null || echo sbt)" )

  # Load the corpus the Docker lane actually deployed, not the whole repo.
  #
  # The native lane inherited the exported MACHINES_DIR — the full 1,328-machine
  # RealityEngine_Machines tree — while Phase 1 deployed
  # --machine-corpus=standard-deployment (12). Scala then spent longer than the
  # 45s RE budget loading legal-services machines and was recorded as a start
  # failure; C++ and LSP happened to fit. That is a lane comparing two different
  # deployments and calling the slower one broken.
  #
  # startUniverse stamps the materialised corpus root it booted from, so use it
  # when present and fall back to the repo otherwise.
  local native_machines_dir; native_machines_dir="$(corpus_dir)"

  _native_start() {
    ( cd "$dir" && env INSTANCE_ID="$DV_INST" REALITY_ENGINE_PORT="$re_port" \
        PERCEPTION_ENGINE_PORT="$pe_port" RE_LOAD_MACHINES=1 \
        MACHINES_DIR="$native_machines_dir" ${env_extra[@]+"${env_extra[@]}"} \
        bash start.sh ) >>"$RUN_LOG" 2>&1
  }
  _native_stop() { ( cd "$dir" && bash stop.sh --instance="$DV_INST" ) >>"$RUN_LOG" 2>&1 || true; }

  info "Native $label: start on RE=:$re_port PE=:$pe_port (instance $DV_INST)..."
  _native_stop                       # clean any prior validation instance first
  _native_start || true              # some start.sh background the engine and return
  local re_ok=false pe_ok=false
  poll "http://localhost:$re_port/api/health" "$label RE (:$re_port)" 45 "-sf" && re_ok=true
  poll "http://localhost:$pe_port/api/health" "$label PE (:$pe_port)" 30 "-sf" && pe_ok=true

  if [ "$re_ok" = true ] && [ "$pe_ok" = true ]; then
    pass "$unit" native "$label native start + health OK"
    info "Native $label: restart-in-place check..."
    _native_stop
    if _native_start && poll "http://localhost:$re_port/api/health" "$label RE after restart" 45 "-sf"; then
      pass "$unit" native "$label native restart OK"
    else
      fail "$unit" native "$label failed to come back after restart" "see $RUN_LOG"
    fi
  else
    fail "$unit" native "$label native start failed (RE=$re_ok PE=$pe_ok)" "tail of $RUN_LOG"
  fi
  _native_stop                       # always tear the validation instance down
}

# Manager native is the Visualizer backend only; it has no RE/PE ports of its
# own — it points at the running RE/PE. Validate the backend on an off-band
# port with the frontend (hardcoded :5173) disabled so it coexists with Docker.
native_manager() {
  local unit="manager" dir="$MGR_DIR" port=3011
  local label="Manager Visualizer backend (native)"
  [ -d "$dir" ] || { skip "$unit" native "$label" "repo not found"; return 0; }
  [ -x "$dir/start.sh" ] || { skip "$unit" native "$label" "start.sh missing"; return 0; }
  if ! node_ok; then skip "$unit" native "$label" "node >= 25 not available (nvm/install)"; return 0; fi
  local re="https://localhost:5001" pe="https://localhost:3004"

  _mgr_start() {
    ( cd "$dir" && bash start.sh --port "$port" --no-frontend --no-seed --re "$re" --pe "$pe" ) >>"$RUN_LOG" 2>&1
  }
  _mgr_stop() { ( cd "$dir" && bash stop.sh ) >>"$RUN_LOG" 2>&1 || true; rm -f "$dir/.manager-pids" 2>/dev/null || true; }

  info "Native $label on :$port → RE $re  PE $pe ..."
  _mgr_stop
  if _mgr_start && poll "http://localhost:$port/health" "$label (:$port)" 30 "-sf"; then
    pass "$unit" native "$label native start + health OK"
    _mgr_stop
    if _mgr_start && poll "http://localhost:$port/health" "$label after restart" 30 "-sf"; then
      pass "$unit" native "$label native restart OK"
    else
      fail "$unit" native "$label failed to come back after restart" "see $RUN_LOG"
    fi
  else
    fail "$unit" native "$label native start failed" "tail of $RUN_LOG"
  fi
  _mgr_stop
}

phase_native_lane() {
  hdr "Phase 3N · Native runtime lane — LOCAL processes (OS-assigned free ports)"
  info "Native runtimes claim free ports + instance '$DV_INST' to coexist with the Docker stack and a native universe."
  native_runtime scala "$SCALA_DIR" prereq_scala "Scala RE/PE (native)"
  native_manager
  native_runtime cpp "$CPP_DIR" prereq_cpp "C++ RE/PE (native)"
  native_runtime lsp "$LSP_DIR" prereq_lsp "LSP RE/PE (native)"
  info "CPP/LSP have no container image — native is their only deployment lane."
}

# =============================================================================
# Phase 4 · Operational tests (strict deployment gate)
# =============================================================================
phase_tests() {
  hdr "Phase 4 · Operational tests (run-all-tests.sh --deployment)"
  if [ "$DRY_RUN" = true ]; then
    ( cd "$CI_DIR" && bash scripts/run-all-tests.sh --list ) >>"$RUN_LOG" 2>&1 || true
    skip tests tests "Operational test gate" "dry-run — listed only"
    return 0
  fi
  if ( cd "$CI_DIR" && bash scripts/run-all-tests.sh --deployment ) >>"$RUN_LOG" 2>&1; then
    pass tests tests "Deployment test gate passed (unit + e2e, no skips)"
  else
    fail tests tests "Deployment test gate failed" "Inspect per-suite output in $RUN_LOG"
  fi
}

# =============================================================================
# Phase 5 · Summary + populated roadmap
# =============================================================================
phase_summary() {
  hdr "Phase 5 · Summary"
  local entry st ph lb own nt
  for entry in ${RESULTS[@]+"${RESULTS[@]}"}; do
    IFS='|' read -r st ph lb own nt <<< "$entry"
    case "$st" in
      PASS) ok   "[$ph] $lb" ;;
      FAIL) warn "[$ph] $lb  →  $own  ${nt:+($nt)}" ;;
      SKIP) info "[$ph] $lb  — $nt" ;;
    esac
  done
  _log "\n${BOLD}Totals:${NC} ${GREEN}${PASS_N} passed${NC}, ${RED}${FAIL_N} failed${NC}, ${YELLOW}${SKIP_N} skipped${NC}"

  # Write a populated roadmap-status table for the report.
  {
    echo "# RealityEngine Deployment Validation — Run Status"
    echo ""
    echo "- Run: \`$RUN_TS\`  ·  Footprint: \`$FOOTPRINT\`  ·  Fresh build: \`$FRESH\`  ·  OpenClaw: \`$OPENCLAW\`  ·  Dry-run: \`$DRY_RUN\`"
    echo "- Totals: **$PASS_N passed**, **$FAIL_N failed**, **$SKIP_N skipped**"
    echo ""
    echo "| Phase | Check | Status | Owner repo (on failure) | Note |"
    echo "|---|---|---|---|---|"
    for entry in ${RESULTS[@]+"${RESULTS[@]}"}; do
      IFS='|' read -r st ph lb own nt <<< "$entry"
      echo "| $ph | $lb | $st | ${own:-—} | ${nt:-} |"
    done
    echo ""
    if [ "$FAIL_N" -eq 0 ]; then
      echo "**Result: ✅ deployment validated — all phases nominal.**"
    else
      echo "**Result: ❌ $FAIL_N failing check(s).** Issues filed/drafted under \`$ISSUE_DIR\` (or GitHub when authenticated)."
    fi
  } > "$ROADMAP_OUT"
  ok "Roadmap status written: $ROADMAP_OUT"
  _log "Run log: $RUN_LOG"
}

run_cycle() {
  RESULTS=(); PASS_N=0; FAIL_N=0; SKIP_N=0
  phase_preflight || { phase_summary; return 1; }
  # Measured once per cycle, before any Docker phase: deploy, health and the
  # restart matrix all need the same answer, and --restart-only / --no-deploy
  # reach the Docker phases without passing through phase_deploy at all.
  DOCKER_LANE_BLOCKERS=""; DOCKER_LANE_REFUSED=false
  DEPLOY_FAILED=false; DEPLOY_TORE_DOWN=false
  if [ "$DRY_RUN" = false ] && [ "$FOOTPRINT" != native ]; then
    DOCKER_LANE_BLOCKERS="$(native_proxy_blockers)"
  fi
  [ "$DO_DEPLOY" = true ] && phase_deploy
  # Health-gate the Docker public stack whenever the docker footprint is in play
  # (native Manager points at it too) or a deploy/restart just ran.
  if [ "$DRY_RUN" = false ] && { [ "$DO_DEPLOY" = true ] || [ "$RESTART_ONLY" = true ] || [ "$FOOTPRINT" != native ]; }; then
    phase_health
  fi
  if [ "$DRY_RUN" = false ]; then
    [ "$FOOTPRINT" != native ] && phase_restart_matrix    # containerized lane
    [ "$FOOTPRINT" != docker ] && phase_native_lane       # local-process lane
  fi
  [ "$DO_TESTS" = true ] && phase_tests
  phase_summary
  [ "$FAIL_N" -eq 0 ]
}

# ── Main loop ───────────────────────────────────────────────────────────────
overall_rc=0
for (( c=1; c<=CYCLES; c++ )); do
  [ "$CYCLES" -gt 1 ] && hdr "Cycle $c / $CYCLES"
  run_cycle || overall_rc=1
  if [ "$c" -lt "$CYCLES" ] && [ "$INTERVAL" -gt 0 ]; then
    info "Sleeping ${INTERVAL}s before next cycle..."
    sleep "$INTERVAL"
  fi
done
exit "$overall_rc"
