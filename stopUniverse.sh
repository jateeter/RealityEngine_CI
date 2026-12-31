#!/bin/bash
# =============================================================================
# stopUniverse.sh — CI companion to startUniverse.sh
#
# Reads .universe-engine-selection stamped by startUniverse.sh and stops
# the correct engine stack.  Pass --all to tear down every engine at once.
#
# Usage:
#   ./stopUniverse.sh [--re-engine=ai|cpp|lsp] [--pe-engine=ai|cpp|lsp]
#                     [--all]
#                     [--instance=<id>]   stop one registry instance by id
#                     [--engines-only]    stop all native instances; leave Docker up
#                     [--keep-docker]     leave the Docker stacks running
#                     [--keep-ollama]     leave the host Ollama running
#                     [--purge-klines]    remove the instances' K-line and ISRE stores
#                     [--purge-isre]      remove the instances' ISRE composition stores
#                     [--keep-klines]     the default; accepted for older callers
#                     [--keep-isre]       the default; accepted for older callers
#                     [--stop-orphans]    also stop unregistered engines holding native UUID locks (#636)
#                     [--help]
#
# A full teardown stops everything the universe uses: the native instances, the
# CI, localAIStack and OpenClaw Docker stacks (Qdrant, Redis, ...), the native
# OpenClaw gateway, the regression lane's release install (compose project
# re-regression), and the host Ollama, whoever started it. --stop-docker was the
# opt-in for the Docker part; it is the default now and still accepted.
# =============================================================================
set -e
set -o pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAS_DIR="$CI_DIR/../localAIStack"
CPP_DIR="$CI_DIR/../RealityEngine_CPP"
LSP_DIR="$CI_DIR/../RealityEngine_LSP"
# Absent from this file entirely, so `--all` stopped CPP, LSP, OpenClaw and
# Manager and silently omitted Scala — even with ENGINES=cpp:2,lsp:1,scala:1
# stamped in .universe-engine-selection (#322).
SCALA_DIR="$CI_DIR/../RealityEngine_Scala"
OCS_DIR="$CI_DIR/../localOpenClawStack"
LCS_DIR="$CI_DIR/../localLangChainStack"
MCP_HTTP_PID_FILE="${MCP_HTTP_PID_FILE:-/tmp/realityengine-mcp-http.pid}"
OPENAPI_SWAGGER_PID_FILE="${OPENAPI_SWAGGER_PID_FILE:-/tmp/realityengine-openapi-swagger.pid}"
BRIDGE_METRICS_PID_FILE="${BRIDGE_METRICS_PID_FILE:-/tmp/realityengine-bridge-metrics.pid}"
# Ollama's TLS front on the lane (localAIStack#172; scripts/lib/lane-tls.sh).
LANE_OLLAMA_FRONT_PID_FILE="${LANE_OLLAMA_FRONT_PID_FILE:-/tmp/realityengine-ollama-tls-front.pid}"
MANAGER_UNIVERSE_PID_FILE="${MANAGER_UNIVERSE_PID_FILE:-/tmp/manager_universe.pid}"
OLLAMA_UNIVERSE_PID_FILE="${OLLAMA_UNIVERSE_PID_FILE:-/tmp/ollama_universe.pid}"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
ok()   { echo -e "${GREEN}✓${NC} $*"; }
info() { echo -e "${YELLOW}ℹ${NC} $*"; }
warn() { echo -e "${RED}⚠${NC} $*"; }

# A teardown step that did not do its job.
#
# `warn` was used for these and the script then printed `ok` for the same
# operation anyway — "⚠ CI compose down returned non-zero" followed immediately
# by "✓ CI compose down complete" — and exited 0 regardless (#322). A teardown
# that reports success for work it did not perform is worse than one that fails
# loudly: the next startUniverse.sh inherits a partially-live world it believes
# is clean, and any parity result from that run is suspect.
#
# Recorded as well as printed, so the summary and the exit status can say what
# survived.
STOP_FAILURES=()
fail() { echo -e "${RED}✗${NC} $*"; STOP_FAILURES+=("$*"); }

RE_ENGINE=""
PE_ENGINE=""
STOP_ALL=false
STOP_INSTANCE=""
ENGINES_ONLY=false
STOP_DOCKER=true    # --keep-docker leaves the Docker stacks running
STOP_OLLAMA=true    # --keep-ollama leaves the host Ollama running
STOP_ORPHANS=false  # --stop-orphans stops unregistered lock-holding engines (#636)
# A stop keeps the instances' K-line and ISRE stores (owner, 2026-12-29,
# RealityEngine_CI#1215): the "removed on stop until release-v0.0.3" window
# (owner, 2026-12-02) closed with that release, and engines read the store on
# demand after the corpus loads, never at boot, so a large store no longer
# delays health. --purge-klines (or RE_PURGE_KLINES=1) removes the K-line and
# ISRE stores, --purge-isre (RE_PURGE_ISRE=1) the ISRE stores only; a store
# whose instance is still running is always kept. The archive
# ($RE_KLINE_ARCHIVE_DIR) is never touched; export to it first to keep history.
PURGE_KLINES=false
case "${RE_PURGE_KLINES:-}" in 1|true|yes) PURGE_KLINES=true ;; esac
PURGE_ISRE=false
case "${RE_PURGE_ISRE:-}" in 1|true|yes) PURGE_ISRE=true ;; esac
case "${RE_PURGE_KLINES:-}" in 1|true|yes) PURGE_ISRE=true ;; esac

for arg in "$@"; do
  case "$arg" in
    --re-engine=*)   RE_ENGINE="${arg#*=}" ;;
    --pe-engine=*)   PE_ENGINE="${arg#*=}" ;;
    --all)           STOP_ALL=true ;;
    --instance=*)    STOP_INSTANCE="${arg#*=}" ;;
    --engines-only)  ENGINES_ONLY=true ;;
    --stop-docker)   STOP_DOCKER=true ;;
    --keep-docker)   STOP_DOCKER=false ;;
    --keep-ollama)   STOP_OLLAMA=false ;;
    --purge-klines)  PURGE_KLINES=true; PURGE_ISRE=true ;;
    --purge-isre)    PURGE_ISRE=true ;;
    --keep-klines)   PURGE_KLINES=false; PURGE_ISRE=false ;;
    --keep-isre)     PURGE_ISRE=false ;;
    --stop-orphans)  STOP_ORPHANS=true ;;
    --help|-h)
      cat <<'USAGE'
Usage: ./stopUniverse.sh [--re-engine=ai|cpp|lsp] [--pe-engine=ai|cpp|lsp]
                         [--all] [--instance=<id>] [--engines-only]
                         [--keep-docker] [--keep-ollama] [--purge-klines]
                         [--purge-isre] [--stop-orphans]

Without flags, stops everything the universe uses: the engines recorded in the
instance registry and .universe-engine-selection, the CI, localAIStack and
OpenClaw Docker stacks, the native OpenClaw gateway, the regression lane's
release install (re-regression) and the host Ollama.
--all tears down every engine regardless of the stamp.
--instance=<id>  Stop one specific registry instance (e.g. scala-1, cpp-2)
--engines-only   Stop all native engine instances; leave everything else up
--keep-docker    Leave the Docker stacks, the gateway and re-regression running
--keep-ollama    Leave the host Ollama running (the app, brew service or serve)
--purge-klines   Remove the instances' K-line stores, and their ISRE stores
                 with them. A stop keeps both by default (owner, 2026-12-29,
                 #1215); a store whose instance is still running elsewhere is
                 always kept, and the K-line archive is never touched.
                 Also RE_PURGE_KLINES=1.
--purge-isre     Remove only the instances' ISRE composition stores.
                 Also RE_PURGE_ISRE=1.
--keep-klines, --keep-isre
                 The default now; accepted for older callers. Either one also
                 cancels an earlier --purge-klines / --purge-isre.
--stop-docker    The default; accepted for older callers
USAGE
      exit 0 ;;
    *) echo "Unknown argument: $arg"; exit 2 ;;
  esac
done

# Read the stamp written by startUniverse.sh
STAMPED_RE_ENGINE=""
STAMPED_PE_ENGINE=""
STAMPED_ENGINES=""
STAMPED_MULTI_ENGINE_MODE="false"
STAMPED_OPENCLAW="auto"
STAMPED_OCS_NATIVE_UNLOADED="false"
if [ -f "$CI_DIR/.universe-engine-selection" ]; then
  while IFS='=' read -r k v; do
    case "$k" in
      RE_ENGINE)           STAMPED_RE_ENGINE="$v" ;;
      PE_ENGINE)           STAMPED_PE_ENGINE="$v" ;;
      ENGINES)             STAMPED_ENGINES="$v" ;;
      MULTI_ENGINE_MODE)   STAMPED_MULTI_ENGINE_MODE="$v" ;;
      OPENCLAW)            STAMPED_OPENCLAW="$v" ;;
      OCS_NATIVE_UNLOADED) STAMPED_OCS_NATIVE_UNLOADED="$v" ;;
    esac
  done < "$CI_DIR/.universe-engine-selection"
fi
# The stamp can say OPENCLAW=no over a universe that started OpenClaw: a start
# refused before its preflight passed used to leave its own stamp behind
# (scripts/lib/universe-stamp.sh). The universe manifest is written only by a
# start that finished, so it wins when it records OpenClaw as started.
source "$CI_DIR/scripts/lib/universe-stamp.sh"
_stamped_openclaw="$STAMPED_OPENCLAW"
STAMPED_OPENCLAW="$(universe_openclaw_stamp "$STAMPED_OPENCLAW" "${UNIVERSE_MANIFEST:-/tmp/universe-manifest.json}")"
[ "$_stamped_openclaw" = "$STAMPED_OPENCLAW" ] || \
  info "OpenClaw: the stamp says it was not started, the universe manifest says it was — stopping it"
RE_ENGINE="${RE_ENGINE:-${STAMPED_RE_ENGINE:-ai}}"
PE_ENGINE="${PE_ENGINE:-${STAMPED_PE_ENGINE:-ai}}"

# startUniverse.sh sources .env *after* defaulting the port bases, so .env wins
# and the engines bind where it says. Teardown never read it, so it swept the
# defaults instead: on a host that sets SCALA_PE_BASE=5100 — which .env.example
# recommends, to dodge macOS AirPlay on 5000 — this swept 5000/5001, warned that
# AirPlay held a port it had no business touching, and left the actual Scala
# engine running on 5100/5101 for the next start to collide with.
#
# This MUST stay above the registry helpers below. registry.sh resolves
# RE_REGISTRY_FILE and RE_REGISTRY_PORT into REGISTRY_FILE/REGISTRY_PORT at
# source time, not at call time, so sourcing it first freezes both to their
# defaults and .env can no longer be read — the same defaults-over-.env bug
# this block exists to fix, one layer down. A deployment that relocates the
# registry then has its shim survive teardown on the port nothing swept.
# shellcheck source=/dev/null
[ -f "$CI_DIR/.env" ] && source "$CI_DIR/.env" || true

# Source registry helpers for multi-engine teardown. REGISTRY_FILE here is only
# the fallback for a checkout with no registry.sh; when it is present it derives
# its own from RE_REGISTRY_FILE, which .env may now set.
REGISTRY_FILE="${REGISTRY_FILE:-/tmp/re-registry/re-registry.json}"
[ -f "$CI_DIR/scripts/registry.sh" ] && source "$CI_DIR/scripts/registry.sh" || true

# ── The current instance registry drives teardown ────────────────────────────
#
# The instance registry is the view of what this host is running: every native
# instance with its PIDs and ports, and the shim serving it. Teardown used to
# decide what to stop from .universe-engine-selection instead, a stamp written
# into the checkout that started the universe. A universe started from anywhere
# else (the regression harness starts it from a run worktree) left no stamp
# here, so the registered instances were never stopped and the script still
# printed "Universe shutdown complete" — six engines on free ports and the shim
# outlived it (opt3-1456, 2026-10-05). Ports were never the problem: the sweep
# below knew only the deterministic ones, but the PIDs were recorded all along.
#
# Read once, before anything is stopped: stop_all_engines removes the file.
REG_IDS=()
REG_PIDS=()
REG_PORTS=()
_snapshot_instance_registry() {
  [ -s "$REGISTRY_FILE" ] || return 0
  local kind value
  while read -r kind value; do
    case "$kind" in
      id)   REG_IDS+=("$value") ;;
      pid)  REG_PIDS+=("$value") ;;
      port) REG_PORTS+=("$value") ;;
    esac
  done < <(python3 - "$REGISTRY_FILE" <<'PYEOF' 2>/dev/null || true
import json, sys
reg = json.load(open(sys.argv[1]))
for inst in reg.get('instances', []):
    print('id', inst['id'])
    for k in ('pid_re', 'pid_pe'):
        if inst.get(k): print('pid', int(inst[k]))
    for p in inst.get('pid_fronts') or []:
        print('pid', int(p))
    for k in ('re_port', 'pe_port'):
        if inst.get(k): print('port', int(inst[k]))
shim = (reg.get('services') or {}).get('registry') or {}
if shim.get('port'): print('port', int(shim['port']))
PYEOF
)
}

# What a listener on a registered port may be, when its PID was not the one
# recorded (a wrapper's child, or a PID file overwritten by a later start).
# Anything else on that port is reported rather than killed: a registry left
# over from a universe long gone can name a free port something unrelated has
# since taken.
_ENGINE_LISTENER_PATTERN='reality_engine_server|perception_engine_server|reality-engine-lsp|reality-engine\.jar|perception-engine\.jar|http\.server'

_term_and_wait() {
  local pid="$1" label="$2"
  [ -z "$pid" ] && return 0
  if ! kill -0 "$pid" 2>/dev/null; then
    info "$label (PID $pid) already exited"
    return 0
  fi
  kill -TERM "$pid" 2>/dev/null || true
  local waited=0
  while kill -0 "$pid" 2>/dev/null && [ "$waited" -lt 10 ]; do
    sleep 1; waited=$((waited+1))
  done
  if kill -0 "$pid" 2>/dev/null; then
    warn "$label (PID $pid) did not exit after ${waited}s — sending SIGKILL"
    kill -KILL "$pid" 2>/dev/null || true
    sleep 0.5
  fi
}

# Kill any process still listening on the given port (last-resort cleanup).
# Used after normal stop sequences to ensure ports are free for the next start.
_kill_port() {
  local port="$1"
  local pid pcmd
  pid=$(lsof -ti ":$port" -sTCP:LISTEN 2>/dev/null | head -1 || true)
  [ -z "$pid" ] && return 0
  # Never force-kill protected processes (issue #41). The Docker daemon/proxy
  # (com.docker.backend) holds *published container ports* (e.g. 5001) on behalf
  # of containers; killing it crashes Docker Desktop and corrupts the container
  # store, leaving unremovable ghost containers. macOS Control Center holds :5000
  # (AirPlay). Stop the owning container/app instead of nuking the port holder.
  pcmd=$(ps -o command= -p "$pid" 2>/dev/null || true)
  case "$pcmd" in
    *com.docker*|*Docker.app*|*ControlCenter*)
      warn "Port $port held by protected process (PID $pid: ${pcmd%% *}) — NOT killing; stop the owning container/app instead"
      return 0 ;;
  esac
  warn "Port $port still held by PID $pid after stop — force-killing"
  kill -KILL "$pid" 2>/dev/null || true
}

_stop_pid_file() {
  local pid_file="$1" label="$2"
  [ -f "$pid_file" ] || return 0
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [ -n "$pid" ]; then
    _term_and_wait "$pid" "$label"
    ok "$label stopped"
  fi
  rm -f "$pid_file"
}

stop_api_surface_services() {
  _stop_pid_file "$MCP_HTTP_PID_FILE" "MCP HTTP gateway"
  _stop_pid_file "$OPENAPI_SWAGGER_PID_FILE" "OpenAPI Swagger portal"
  _stop_pid_file "$BRIDGE_METRICS_PID_FILE" "AI bridge metrics exporter"
  # The front belongs to the universe whatever --keep-ollama says: it holds the
  # lane's certificate, and Ollama itself is left as it was.
  _stop_pid_file "$LANE_OLLAMA_FRONT_PID_FILE" "Ollama TLS front"
}

# Sweep all native engine ports and kill any survivors.
_sweep_native_ports() {
  local _cpp_re=$(( ${CPP_PE_BASE:-5300} + 1 ))
  local _cpp_pe=${CPP_PE_BASE:-5300}
  local _lsp_re=$(( ${LSP_PE_BASE:-5600} + 1 ))
  local _lsp_pe=${LSP_PE_BASE:-5600}
  local _sc_re=$(( ${SCALA_PE_BASE:-5000} + 1 ))
  local _sc_pe=${SCALA_PE_BASE:-5000}
  # The registry shim outlives the engines it advertises: it is a bare
  # python3 http.server, so nothing in the engine teardown reaches it and the
  # next start finds :5999 already bound.
  for _p in $_cpp_re $_cpp_pe $_lsp_re $_lsp_pe $_sc_re $_sc_pe "${REGISTRY_PORT:-5999}"; do
    _kill_port "$_p"
  done
  _sweep_registered_ports
}

# The ports the instance registry recorded. Under --free-ports these are the
# only ports the universe used; the deterministic sweep above never sees them.
_sweep_registered_ports() {
  local _p pid pcmd
  for _p in ${REG_PORTS[@]+"${REG_PORTS[@]}"}; do
    pid=$(lsof -ti ":$_p" -sTCP:LISTEN 2>/dev/null | head -1 || true)
    [ -z "$pid" ] && continue
    pcmd=$(ps -o command= -p "$pid" 2>/dev/null || true)
    if printf '%s' "$pcmd" | grep -qE "$_ENGINE_LISTENER_PATTERN"; then
      warn "Registered port $_p still held by PID $pid after stop — force-killing"
      kill -KILL "$pid" 2>/dev/null || true
    else
      fail "Registered port $_p is held by PID $pid (${pcmd%% *}), not an engine or the shim — left running"
    fi
  done
}

# Every PID the instance registry recorded must be gone. A teardown that reports
# success over a live engine hands the next universe a world it believes is
# clean (#322).
_verify_registered_pids_gone() {
  local pid
  sleep 0.5
  for pid in ${REG_PIDS[@]+"${REG_PIDS[@]}"}; do
    if kill -0 "$pid" 2>/dev/null; then
      fail "Registered engine PID $pid is still running"
    fi
  done
}

# Engines still live after the teardown that this instance registry did not list.
# Every RE instance holds its UUID's lock (<clock>/<uuid>.lock) for its life, so
# the locks find an engine whatever port it took and whether or not an instance
# registry still records it. Reported, not killed: another universe may be
# running alongside this one with instances of its own (#637). What this used to
# miss is exactly that case: a start over a free-port universe had replaced the
# instance registry, and the teardown reported every native instance stopped
# while all six engines of the older universe ran on.
_report_unregistered_live_instances() {
  local key uuid pid pcmd label n=0
  while read -r key uuid pid; do
    [ -n "$pid" ] || continue
    case " ${REG_PIDS[*]-} " in *" $pid "*) continue ;; esac
    pcmd=$(ps -o command= -p "$pid" 2>/dev/null || true)
    printf '%s' "$pcmd" | grep -qE "$_ENGINE_LISTENER_PATTERN|sbcl" || continue
    label=""
    [ -n "$key" ] && [ "$key" != "-" ] && label=" [$key]"
    if [ "$STOP_ORPHANS" = true ]; then
      [ "$n" -eq 0 ] && info "Stopping unregistered live instance(s) holding locks (--stop-orphans):"
      _term_and_wait "$pid" "orphan instance $uuid${label}"
    else
      [ "$n" -eq 0 ] && warn "Engine instances still running that this instance registry does not list (another universe's, or one whose instance registry was replaced):"
      warn "  instance $uuid — PID $pid${label} ${pcmd:0:140}"
    fi
    n=$((n + 1))
  done < <(instance_uuid_live_named 2>/dev/null || true)
  if [ "$n" -gt 0 ] && [ "$STOP_ORPHANS" != true ]; then
    info "Stop them from the checkout that started them, by PID, or with ./stopUniverse.sh --stop-orphans; their PEs are the matching perception processes."
  fi
}

stop_instance() {
  local id="$1"
  local entry
  if ! entry=$(registry_get "$id" 2>/dev/null); then
    warn "Instance '$id' not in registry — attempting PID file fallback"
    local pid_re_file="/tmp/re-${id}.pid" pid_pe_file="/tmp/pe-${id}.pid"
    if [ -f "$pid_re_file" ]; then
      _term_and_wait "$(cat "$pid_re_file" 2>/dev/null || true)" "$id RE"
    fi
    if [ -f "$pid_pe_file" ]; then
      _term_and_wait "$(cat "$pid_pe_file" 2>/dev/null || true)" "$id PE"
    fi
    return
  fi
  local pid_re pid_pe
  pid_re=$(echo "$entry" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('pid_re') or '')" 2>/dev/null || true)
  pid_pe=$(echo "$entry" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('pid_pe') or '')" 2>/dev/null || true)
  _term_and_wait "$pid_pe" "$id PE"
  _term_and_wait "$pid_re" "$id RE"
  # A Go follower on the TLS lane serves through lib/tls_front.py fronts of its
  # own (scripts/engine-instance.sh, RealityEngine_CI#963).
  local pid_front
  for pid_front in $(echo "$entry" | python3 -c "import json,sys; print(' '.join(str(p) for p in json.load(sys.stdin).get('pid_fronts') or []))" 2>/dev/null || true); do
    _term_and_wait "$pid_front" "$id TLS front"
  done
  registry_remove "$id" 2>/dev/null || true
  ok "Stopped instance: $id"
}

stop_all_engines() {
  if [ ! -f "$REGISTRY_FILE" ]; then
    info "No registry found — no native instances to stop"
    return
  fi
  info "Stopping all registered native engine instances..."
  while IFS= read -r _id; do
    stop_instance "$_id"
  done < <(registry_ids 2>/dev/null)
  registry_stop_server 2>/dev/null || true
  rm -f "$REGISTRY_FILE"
  # startUniverse.sh wrote the shim's address here; with the shim gone it names
  # a dead port, and scripts/lib/registry-url.sh would hand it to every
  # consumer ahead of the :5999 default.
  rm -f "$CI_DIR/.universe-registry-url"
  ok "Every instance in the instance registry stopped"
}

# A worktree is the same compose project as the main checkout, so `compose down`
# here would stop the operator's stack when it runs from somewhere else (#479).
# Stopping should not fail on that, so it skips by name instead of refusing.
source "$CI_DIR/scripts/lib/stack-owner.sh"
foreign_stack() {
  local label="$1" here="$2" pattern="$3" there
  [ "${RE_TAKE_OVER_STACKS:-0}" = 1 ] && return 1
  there=$(stack_foreign_owner "$here" "$pattern")
  [ -n "$there" ] || return 1
  warn "$label: running from $there, not $here — left running (RE_TAKE_OVER_STACKS=1 stops it anyway)"
  return 0
}

stop_openclaw_stack() {
  local stamp="${1:-auto}" native_unloaded="${2:-false}"
  if [ "$stamp" = "no" ]; then
    info "OpenClaw: was not started — skipping"
  elif [ "$STOP_DOCKER" = true ] && foreign_stack "OpenClaw" "$OCS_DIR" "$STACK_OWNER_OPENCLAW_PATTERN"; then
    :
  elif [ "$STOP_DOCKER" = true ] && [ -d "$OCS_DIR" ] && [ -f "$OCS_DIR/docker-compose.yml" ]; then
    info "Stopping OpenClaw stack..."
    # The native gateway first: it attaches to the browser sidecar (#592).
    if launchctl print "gui/$(id -u)/org.realityengine.openclaw-gateway" >/dev/null 2>&1; then
      (cd "$OCS_DIR" && ./scripts/native-gateway.sh down) || fail "native OpenClaw gateway did not stop"
    fi
    if (cd "$OCS_DIR" && env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE docker compose down 2>&1); then
      ok "OpenClaw stopped"
    else
      fail "OpenClaw compose down failed — containers may still be running"
    fi
  elif [ "$STOP_DOCKER" = false ]; then
    info "OpenClaw: leaving its gateway and Docker containers running (--keep-docker)"
  else
    info "OpenClaw: not found at $OCS_DIR — nothing to stop"
  fi
  if [ "$native_unloaded" = "true" ] && [ "$STOP_ALL" != true ]; then
    local _plist="$HOME/Library/LaunchAgents/ai.openclaw.gateway.plist"
    if [ -f "$_plist" ]; then
      info "Reloading native openclaw-gateway (launchd)..."
      if launchctl load "$_plist" 2>&1; then
        ok "Native openclaw-gateway restored"
      else
        fail "launchctl load failed — the native gateway was NOT restored"
      fi
    else
      warn "Native openclaw-gateway plist not found — cannot restore"
    fi
  fi
}

stop_native_engine() {
  local engine_dir="$1" engine_name="$2"
  if [ -x "$engine_dir/stop.sh" ]; then
    info "Stopping $engine_name engine via $engine_dir/stop.sh..."
    if (cd "$engine_dir" && ./stop.sh); then
      ok "$engine_name engine stopped"
    else
      fail "$engine_name stop.sh failed — the engine may still be running"
    fi
  else
    warn "$engine_dir/stop.sh missing or not executable — skipping"
  fi
}

stop_manager_native() {
  if [ -f "$MANAGER_UNIVERSE_PID_FILE" ]; then
    local pid; pid="$(cat "$MANAGER_UNIVERSE_PID_FILE" 2>/dev/null || true)"
    if [ -n "$pid" ] && ps -p "$pid" >/dev/null 2>&1; then
      info "Stopping Manager native process (PID $pid)..."
      kill -TERM "$pid" 2>/dev/null || true
      sleep 1
      ok "Manager native stopped"
    fi
    rm -f "$MANAGER_UNIVERSE_PID_FILE"
  fi
  # Also delegate to Manager's own stop.sh if it exists
  if [ -d "$CI_DIR/../RealityEngine_Manager" ] && \
     [ -x "$CI_DIR/../RealityEngine_Manager/stop.sh" ]; then
    info "Running RealityEngine_Manager/stop.sh..."
    (cd "$CI_DIR/../RealityEngine_Manager" && ./stop.sh 2>/dev/null) || true
  fi
}

# Once per teardown. A multi-engine stamp also carries RE_ENGINE=ai, so the
# selection loop and the multi-engine line below both asked for it, and Manager,
# OpenClaw and the Docker notices ran twice, the second time finding nothing.
AI_STACK_STOPPED=false
stop_ai_stack() {
  [ "$AI_STACK_STOPPED" = true ] && return 0
  AI_STACK_STOPPED=true
  stop_api_surface_services
  stop_openclaw_stack "$STAMPED_OPENCLAW" "$STAMPED_OCS_NATIVE_UNLOADED"
  stop_openclaw_gateway_services
  stop_manager_native

  if [ "$STOP_DOCKER" = true ]; then
    info "Stopping RealityEngine CI Docker stack..."
    if [ -f "$CI_DIR/docker-compose.yml" ]; then
      # MACHINES_DIR is a *required* interpolation in docker-compose.yml
      # (`${MACHINES_DIR:?…}`), so Compose aborts during config parsing before
      # stopping a single container when it is unset. startUniverse.sh defaults
      # it; this script never mentioned it, so teardown of the CI stack failed
      # 100% of the time and left all four containers up and healthy (#322).
      #
      # Same default as the start path, so the two cannot drift apart.
      # Errors are no longer sent to /dev/null: the `2>/dev/null` is what
      # reduced a specific interpolation error to a bare "returned non-zero".
      if (cd "$CI_DIR" && MACHINES_DIR="${MACHINES_DIR:-$CI_DIR/../RealityEngine_Machines}" docker compose down --remove-orphans 2>&1); then
        ok "CI compose down complete"
      else
        fail "CI compose down failed — containers may still be running"
      fi
    fi

    if foreign_stack "localAIStack" "$LAS_DIR" "$STACK_OWNER_LOCALAI_PATTERN"; then
      :
    elif [ -d "$LAS_DIR" ] && [ -f "$LAS_DIR/docker-compose.yml" ]; then
      info "Stopping localAIStack..."
      # --remove-orphans: the lane starts it with docker-compose.tls.yml, whose
      # overlay-only services (qdrant-front, #1062) a base-file down would leave running.
      (cd "$LAS_DIR" && docker compose down --remove-orphans 2>/dev/null) || warn "localAIStack compose down returned non-zero"
      ok "localAIStack stopped"
    fi
    stop_regression_release_install
    stop_asset_stack
    stop_langchain_stack
  else
    info "Docker stacks: leaving containers running (--keep-docker)"
  fi

  stop_host_ollama
}

# The regression lane's release install (compose project re-regression, E1)
# publishes the same host ports as the dev universe (Qdrant on 4333, the
# instance registry on 5999, ...) and outlived every teardown, because nothing
# here knew it. It is stopped with its containers removed and its volumes kept,
# as `realityengine down` would; the lane installs it again on its next run.
# The asset storage stack. --assets leaves its directory in .universe-assets,
# but in the CI checkout that started the universe: a regression run's is its
# run worktree, so a stop from the operator checkout finds no stamp (#1170).
# A running stack is found by its compose project then, and stopped too
# (owner, 2026-12-25), as stop_langchain_stack does. Its containers stop; its
# volumes stay, so a pod's documents, accounts and the lifecycle's frames
# survive to the next universe, at the same addresses.
ASSETS_PROJECT="${ASSETS_PROJECT:-${RE_COMPOSE_PREFIX:-}localassetstoragestack}"
stop_asset_stack() {
  local stamp="$CI_DIR/.universe-assets" dir="" ids
  if [ -f "$stamp" ]; then
    dir="$(cat "$stamp")"
  else
    ids="$(docker ps -q --filter "label=com.docker.compose.project=$ASSETS_PROJECT" 2>/dev/null || true)"
    [ -n "$ids" ] || return 0
    dir="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' \
      "$(printf '%s\n' "$ids" | head -1)" 2>/dev/null || true)"
    info "Asset storage stack running with no stamp here (started from ${dir:-another checkout})"
  fi
  if [ -n "$dir" ] && [ -d "$dir" ] && [ -f "$dir/docker-compose.yml" ]; then
    info "Stopping the asset storage stack ($dir)..."
    # Its own compose project, whatever COMPOSE_PROJECT_NAME this run has.
    if (cd "$dir" && env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE docker compose down 2>&1); then ok "Asset storage stopped (volumes kept)"
    else fail "asset storage compose down failed — containers may still be running"; fi
  elif [ ! -f "$stamp" ]; then
    # Its checkout is gone (a pruned run worktree): down by project name.
    info "Stopping the asset storage stack (project $ASSETS_PROJECT)..."
    if env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE docker compose -p "$ASSETS_PROJECT" down 2>&1; then ok "Asset storage stopped (volumes kept)"
    else fail "asset storage compose down failed — containers may still be running"; fi
  fi
  rm -f "$stamp"
  # The lifecycle's address for the PEs' frame starters goes with the stack;
  # the starter keys stay, as a key once issued is kept (#972).
  rm -f "${RE_SECRETS_DIR:-$HOME/.reality-engine/secrets}/RealityEngine_CI/lifecycle-starter.url"
}

stop_langchain_stack() {
  local stamp="$CI_DIR/.universe-langchain" dir
  [ "$STOP_DOCKER" = false ] && { info "LangChain stack: leaving containers running (--keep-docker)"; return 0; }
  dir="$LCS_DIR"
  if [ -f "$stamp" ]; then
    dir="$(cat "$stamp")"
  elif [ -z "$(docker ps -q --filter "label=com.docker.compose.project=${RE_COMPOSE_PREFIX:-}locallangchainstack" 2>/dev/null || true)" ]; then
    return 0
  fi
  if [ -d "$dir" ] && [ -f "$dir/docker-compose.yml" ]; then
    info "Stopping localLangChainStack ($dir)..."
    if (cd "$dir" && env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE docker compose down 2>&1); then
      ok "localLangChainStack stopped"
    else
      fail "localLangChainStack compose down failed — containers may still be running"
    fi
  fi
  rm -f "$stamp"
}

REGRESSION_RELEASE_PROJECT="${REGRESSION_RELEASE_PROJECT:-re-regression}"
stop_regression_release_install() {
  local ids dir state
  ids="$(docker ps -aq --filter "label=com.docker.compose.project=$REGRESSION_RELEASE_PROJECT" 2>/dev/null || true)"
  [ -n "$ids" ] || return 0
  dir="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' \
    "$(printf '%s\n' "$ids" | head -1)" 2>/dev/null || true)"
  info "Stopping the regression lane's release install ($REGRESSION_RELEASE_PROJECT${dir:+, $dir})..."
  # Its OpenClaw gateway is the shared LaunchAgent, pointed at that install.
  state="$(plutil -extract EnvironmentVariables.OPENCLAW_STATE_DIR raw \
    "$HOME/Library/LaunchAgents/org.realityengine.openclaw-gateway.plist" 2>/dev/null || true)"
  if [ -n "$dir" ] && [ -n "$state" ] && [ "${state#"$dir"/}" != "$state" ]; then
    launchctl bootout "gui/$(id -u)/org.realityengine.openclaw-gateway" 2>/dev/null || true
    ok "OpenClaw gateway of $REGRESSION_RELEASE_PROJECT unloaded"
  fi
  if docker compose -p "$REGRESSION_RELEASE_PROJECT" down --remove-orphans >/dev/null 2>&1; then
    ok "$REGRESSION_RELEASE_PROJECT stopped (its volumes are kept)"
  else
    # Without its compose files, by label: the containers, then the network.
    # shellcheck disable=SC2086  # the ids, split on purpose
    docker rm -f $ids >/dev/null 2>&1 || true
    # shellcheck disable=SC2046  # the network ids, split on purpose
    docker network rm $(docker network ls -q --filter "label=com.docker.compose.project=$REGRESSION_RELEASE_PROJECT") \
      >/dev/null 2>&1 || true
    if [ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$REGRESSION_RELEASE_PROJECT" 2>/dev/null)" ]; then
      fail "$REGRESSION_RELEASE_PROJECT containers are still present"
    else
      ok "$REGRESSION_RELEASE_PROJECT stopped (its volumes are kept)"
    fi
  fi
}

# The host Ollama, whoever started it: the universe (`ollama serve`, PID file),
# the Ollama app, or a Homebrew service. Each is stopped the way it restarts
# from: an app or a launchd job killed by PID comes straight back.
OLLAMA_PORT="${OLLAMA_PORT:-11434}"
# The app's process name and the launchd jobs that run Ollama; a test sets them
# to names that match nothing.
OLLAMA_APP_NAME="${OLLAMA_APP_NAME:-Ollama}"
OLLAMA_LAUNCHD_LABELS="${OLLAMA_LAUNCHD_LABELS-homebrew.mxcl.ollama sh.brew.ollama com.ollama.ollama}"
OLLAMA_LAUNCHD_DYNAMIC="${OLLAMA_LAUNCHD_DYNAMIC:-true}"
OPENCLAW_GATEWAY_PORT="${OPENCLAW_GATEWAY_PORT:-18789}"
OPENCLAW_LAUNCHD_LABELS="${OPENCLAW_LAUNCHD_LABELS-org.realityengine.openclaw-gateway ai.openclaw.gateway}"
OPENCLAW_PROCESS_MATCH="${OPENCLAW_PROCESS_MATCH:-openclaw}"

_launchd_label_for_pid() {
  local target_pid="$1"
  [ "$(uname -s)" = Darwin ] || return 0
  launchctl list 2>/dev/null | awk -v p="$target_pid" '$1 == p && $3 != "" && $3 != "-" {print $3; exit}'
}

stop_openclaw_gateway_services() {
  local pid waited label dyn_label cmd
  if [ "$STOP_ALL" != true ] && { [ "$STAMPED_OPENCLAW" = "no" ] || [ "$STOP_DOCKER" != true ]; }; then
    return 0
  fi
  if [ "$(uname -s)" = Darwin ]; then
    for label in $OPENCLAW_LAUNCHD_LABELS; do
      launchctl bootout "gui/$(id -u)/$label" >/dev/null 2>&1 || true
    done
  fi
  waited=0
  while pid="$(lsof -nP -tiTCP:"$OPENCLAW_GATEWAY_PORT" -sTCP:LISTEN 2>/dev/null | head -1)" && [ -n "$pid" ]; do
    cmd="$(ps -o command= -p "$pid" 2>/dev/null || ps -o comm= -p "$pid" 2>/dev/null || true)"
    case "$cmd" in
      *"$OPENCLAW_PROCESS_MATCH"*|*"openclaw"*|*"OpenClaw"*) ;;
      *) warn "Port $OPENCLAW_GATEWAY_PORT is held by PID $pid, which is not OpenClaw — left running"; return 0 ;;
    esac
    if [ "$waited" -eq 0 ] && [ "$(uname -s)" = Darwin ] && [ "$OLLAMA_LAUNCHD_DYNAMIC" = true ]; then
      dyn_label="$(_launchd_label_for_pid "$pid" || true)"
      [ -n "$dyn_label" ] && launchctl bootout "gui/$(id -u)/$dyn_label" >/dev/null 2>&1 || true
    fi
    [ "$waited" -eq 2 ] && kill -TERM "$pid" 2>/dev/null
    [ "$waited" -ge 10 ] && { fail "OpenClaw gateway (PID $pid) still holds :$OPENCLAW_GATEWAY_PORT"; return 0; }
    sleep 1; waited=$((waited + 1))
  done
  if [ "$STOP_ALL" = true ]; then
    ok "OpenClaw gateway stopped (:$OPENCLAW_GATEWAY_PORT is free)"
  fi
}

stop_host_ollama() {
  local pid waited dyn_label
  if [ "$STOP_OLLAMA" != true ]; then
    info "Ollama: leaving it running (--keep-ollama)"
    rm -f "$OLLAMA_UNIVERSE_PID_FILE"
    return 0
  fi
  if [ -f "$OLLAMA_UNIVERSE_PID_FILE" ]; then
    pid="$(cat "$OLLAMA_UNIVERSE_PID_FILE" 2>/dev/null || true)"
    [ -n "$pid" ] && _term_and_wait "$pid" "Ollama (started by startUniverse.sh)"
    rm -f "$OLLAMA_UNIVERSE_PID_FILE"
  fi
  if [ "$(uname -s)" = Darwin ]; then
    if pgrep -xq "$OLLAMA_APP_NAME" 2>/dev/null; then
      osascript -e "quit app \"$OLLAMA_APP_NAME\"" >/dev/null 2>&1 || true
    fi
    local label
    for label in $OLLAMA_LAUNCHD_LABELS; do
      launchctl bootout "gui/$(id -u)/$label" >/dev/null 2>&1 || true
    done
  fi
  # A plain `ollama serve` (or an app that did not quit) still holding the port.
  waited=0
  while pid="$(lsof -nP -tiTCP:"$OLLAMA_PORT" -sTCP:LISTEN 2>/dev/null | head -1)" && [ -n "$pid" ]; do
    case "$(ps -o comm= -p "$pid" 2>/dev/null)" in
      *ollama*|*Ollama*) ;;
      *) warn "Port $OLLAMA_PORT is held by PID $pid, which is not Ollama — left running"; return 0 ;;
    esac
    if [ "$waited" -eq 0 ] && [ "$(uname -s)" = Darwin ] && [ "$OLLAMA_LAUNCHD_DYNAMIC" = true ]; then
      dyn_label="$(_launchd_label_for_pid "$pid" || true)"
      [ -n "$dyn_label" ] && launchctl bootout "gui/$(id -u)/$dyn_label" >/dev/null 2>&1 || true
    fi
    [ "$waited" -eq 3 ] && kill -TERM "$pid" 2>/dev/null
    [ "$waited" -ge 15 ] && { fail "Ollama (PID $pid) still holds :$OLLAMA_PORT"; return 0; }
    sleep 1; waited=$((waited + 1))
  done
  ok "Ollama stopped (:$OLLAMA_PORT is free)"
}

# ── Manifest cross-check (Phase 6 observability) ──────────────────────────────
MANIFEST="${UNIVERSE_MANIFEST:-/tmp/universe-manifest.json}"
if [ -f "$MANIFEST" ]; then
  _m_started=$(python3 -c "import json; print(json.load(open('$MANIFEST')).get('started_at','?'))" 2>/dev/null || echo "?")
  _m_ollama=$(python3 -c "import json; print(json.load(open('$MANIFEST')).get('ollama_started_by_universe', False))" 2>/dev/null || echo "False")
  info "Manifest: universe started at $_m_started"
  # Warn if manifest shows openclaw_started but container is gone
  _m_ocs=$(python3 -c "import json; print(json.load(open('$MANIFEST')).get('openclaw_started', False))" 2>/dev/null || echo "False")
  # The gateway is the LaunchAgent by default (#592), so no container is named
  # for it; the stack's own containers are what may still be up.
  if [ "$_m_ocs" = "True" ] && ! docker ps --format "{{.Names}}" 2>/dev/null | grep -q "openclaw" \
     && ! launchctl print "gui/$(id -u)/org.realityengine.openclaw-gateway" >/dev/null 2>&1; then
    info "Manifest: openclaw_started=True; its gateway and containers are already stopped"
  fi
fi

echo "════════════════════════════════════════════════════════════════════"
echo "  Universe Teardown  [RealityEngine_CI]"
echo "════════════════════════════════════════════════════════════════════"
# Name what was launched. A multi-engine universe stamps RE_ENGINE=ai beside
# ENGINES=cpp:1,lsp:1,scala:1, and the header printed only the former, so a
# three-engine teardown announced itself as the single ai pair.
if [ "$STAMPED_MULTI_ENGINE_MODE" = "true" ] && [ -n "$STAMPED_ENGINES" ]; then
  info "Engine selection: ENGINES=$STAMPED_ENGINES  --all=$STOP_ALL"
elif [ -f "$CI_DIR/.universe-engine-selection" ]; then
  info "Engine selection: RE_ENGINE=$RE_ENGINE  PE_ENGINE=$PE_ENGINE  --all=$STOP_ALL"
else
  info "Engine selection: no stamp in this checkout (RE_ENGINE=$RE_ENGINE PE_ENGINE=$PE_ENGINE); native instances come from the instance registry  --all=$STOP_ALL"
fi
[ -n "$STOP_INSTANCE" ] && info "  --instance=$STOP_INSTANCE"
[ "$ENGINES_ONLY" = true ] && info "  --engines-only"
_snapshot_instance_registry
if [ "${#REG_IDS[@]}" -gt 0 ]; then
  info "Instance registry $REGISTRY_FILE: ${REG_IDS[*]}"
fi
echo ""

# ── K-line stores (kept by default, owner 2026-12-29 #1215; --purge-klines) ──
# After the engines are down, so no store is open. instance_uuids.py keeps any
# store whose instance lock is held or whose UUID a starting universe leases.
purge_kline_stores() {
  if [ "$PURGE_KLINES" != true ]; then
    info "K-line stores: kept (the default; --purge-klines removes them)"
    return 0
  fi
  local out
  if ! out=$(python3 "$CI_DIR/scripts/lib/instance_uuids.py" purge-klines 2>&1); then
    fail "K-line stores: purge failed: $out"
    return 0
  fi
  local removed kept
  removed=$(printf '%s\n' "$out" | grep -c '^removed ' || true)
  kept=$(printf '%s\n' "$out" | grep -c '^kept ' || true)
  if [ "$kept" -gt 0 ]; then
    ok "K-line stores: removed $removed (--purge-klines), kept $kept still in use"
  else
    ok "K-line stores: removed $removed (--purge-klines)"
  fi
}

purge_isre_stores() {
  if [ "$PURGE_ISRE" != true ]; then
    info "ISRE stores: kept (the default; --purge-isre removes them)"
    return 0
  fi
  local out
  if ! out=$(python3 "$CI_DIR/scripts/lib/instance_uuids.py" purge-isre 2>&1); then
    fail "ISRE stores: purge failed: $out"
    return 0
  fi
  local removed kept
  removed=$(printf '%s\n' "$out" | grep -c '^removed ' || true)
  kept=$(printf '%s\n' "$out" | grep -c '^kept ' || true)
  if [ "$kept" -gt 0 ]; then
    ok "ISRE stores: removed $removed (--purge-isre), kept $kept still in use"
  else
    ok "ISRE stores: removed $removed (--purge-isre)"
  fi
}

# ── Per-instance stop ──────────────────────────────────────────────────────
# Stop only the recorded owned provider, while its native PE is still available
# to confirm Source retirement. An externally attached provider has no receipt.
source "$CI_DIR/scripts/lib/bacnet-provider.sh"
if [ -z "$STOP_INSTANCE" ]; then
  bacnet_stop_managed || fail "Owned BACnet provider retirement unconfirmed"
fi

if [ -n "$STOP_INSTANCE" ]; then
  stop_instance "$STOP_INSTANCE"
  echo ""
  ok "Instance $STOP_INSTANCE stopped"
  # Only remove the stamp when the registry is fully empty; leave it while other instances remain
  _remaining=$(registry_ids 2>/dev/null | grep -c . || echo 0)
  if [ "$_remaining" -eq 0 ]; then
    rm -f "$CI_DIR/.universe-engine-selection"
    ok "All instances stopped — stamp removed"
  else
    info "$_remaining instance(s) still registered — stamp retained for remaining teardown"
  fi
  exit 0
fi

# ── Engines-only: stop all native instances, leave Docker up ───────────────
if [ "$ENGINES_ONLY" = true ]; then
  stop_api_surface_services
  stop_all_engines
  _sweep_native_ports
  _verify_registered_pids_gone
  _report_unregistered_live_instances
  purge_kline_stores
  purge_isre_stores
  rm -f "$CI_DIR/.universe-engine-selection"
  echo ""
  if [ "${#STOP_FAILURES[@]}" -gt 0 ]; then
    echo -e "${RED}✗${NC} Native engine teardown INCOMPLETE — ${#STOP_FAILURES[@]} step(s) failed:"
    for _f in "${STOP_FAILURES[@]}"; do echo "    - $_f"; done
    exit 1
  fi
  ok "Native engine instances stopped (Docker infrastructure still running)"
  exit 0
fi

# ── Full teardown ──────────────────────────────────────────────────────────

# Stop the native instances first. The instance registry listing any is reason
# enough: the stamp is only present in the checkout that started the universe.
if [ "${#REG_IDS[@]}" -gt 0 ] || [ "$STAMPED_MULTI_ENGINE_MODE" = "true" ] || [ "$STOP_ALL" = true ]; then
  stop_all_engines
fi

if [ "$STOP_ALL" = true ]; then
  stop_native_engine "$CPP_DIR" "CPP"
  stop_native_engine "$LSP_DIR" "LSP"
  # Scala was missing here. Two paths partially covered for it and both have
  # gaps: stop_all_engines() only reaches registry-tracked instances and returns
  # early when the registry file is gone, and _sweep_native_ports() is a
  # kill -KILL with no graceful stop that declines to act on exactly Scala's
  # default ports — 5000 is macOS Control Center (AirPlay) and 5001 is
  # com.docker.backend, both on the protected-process denylist (#322).
  stop_native_engine "$SCALA_DIR" "Scala"
  stop_ai_stack
else
  need_ai=false; need_cpp=false; need_lsp=false; need_scala=false
  # `STAMPED_ENGINES` is read out of .universe-engine-selection and was then
  # never used — the script recorded exactly which engines it started
  # (`ENGINES=cpp:2,lsp:1,scala:1`) and decided what to stop from RE_ENGINE and
  # PE_ENGINE instead, which name a single RE/PE pair and cannot express a
  # multi-engine universe. That is why Scala was missed: the answer was already
  # in the file and nothing read it (#322).
  #
  # Both sources are consulted. The stamp says what was launched; RE_ENGINE and
  # PE_ENGINE cover a universe started before the stamp existed.
  for engine in "$RE_ENGINE" "$PE_ENGINE" ${STAMPED_ENGINES//,/ }; do
    case "${engine%%:*}" in
      ai)    need_ai=true ;;
      cpp)   need_cpp=true ;;
      lsp)   need_lsp=true ;;
      scala) need_scala=true ;;
    esac
  done
  $need_cpp   && stop_native_engine "$CPP_DIR" "CPP"
  $need_lsp   && stop_native_engine "$LSP_DIR" "LSP"
  $need_scala && stop_native_engine "$SCALA_DIR" "Scala"
  $need_ai    && stop_ai_stack
  # Multi-engine mode uses Docker only for infrastructure
  [ "$STAMPED_MULTI_ENGINE_MODE" = "true" ] && stop_ai_stack
fi

_sweep_native_ports
_verify_registered_pids_gone
_report_unregistered_live_instances
purge_kline_stores
purge_isre_stores

rm -f "$CI_DIR/.universe-engine-selection"
echo ""
# Gated, and the exit status with it. This was an unconditional `ok` plus an
# implicit exit 0, so a caller could not tell a clean teardown from one that
# left containers and an engine running (#322).
if [ "${#STOP_FAILURES[@]}" -gt 0 ]; then
  # `echo`, not `fail` — the summary is a report ABOUT the failures, not another
  # one. Using fail() here appended the summary line to the list it was
  # summarising, so the report listed itself.
  echo -e "${RED}✗${NC} Universe shutdown INCOMPLETE — ${#STOP_FAILURES[@]} step(s) failed:"
  for _f in "${STOP_FAILURES[@]}"; do echo "    - $_f"; done
  echo ""
  echo "  Processes or containers from those steps are probably still running."
  echo "  Starting a universe on top of them will produce results that look"
  echo "  clean and are not."
  exit 1
fi
ok "Universe shutdown complete"
