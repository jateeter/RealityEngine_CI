#!/usr/bin/env bash
# Unit tests for containerized preflight port check before image builds (CI#819).
# shellcheck disable=SC2034,SC2329
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
LISTENER_PID=""
cleanup() {
  [ -n "$LISTENER_PID" ] && kill -KILL "$LISTENER_PID" 2>/dev/null || true
  rm -rf "$TMP"
}
trap cleanup EXIT

PASS=0; FAIL=0
check() {
  if [ "$1" = "$2" ]; then
    echo "  PASS: $3"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $3 (expected '$2', got '$1')"; FAIL=$((FAIL + 1))
  fi
}
check_contains() {
  if grep -Fq "$2" <<<"$1"; then
    echo "  PASS: $3"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $3 (missing '$2')"; echo "        output: $1"; FAIL=$((FAIL + 1))
  fi
}

free_port() {
  python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'
}
start_listener() {
  local port="$1"
  python3 -c 'import socket,sys,time
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
s.bind(("127.0.0.1",int(sys.argv[1]))); s.listen(); time.sleep(300)' "$port" >/dev/null 2>&1 &
  LISTENER_PID=$!
  local i=0
  while [ "$i" -lt 50 ]; do
    python3 -c 'import socket,sys; s=socket.socket(); s.settimeout(0.1); sys.exit(s.connect_ex(("127.0.0.1",int(sys.argv[1]))))' "$port" 2>/dev/null && return 0
    sleep 0.1; i=$((i + 1))
  done
  echo "Listener failed to bind :$port" >&2; return 1
}

# shellcheck source=../lib/containerized-lane.sh
. "$CI_DIR/scripts/lib/containerized-lane.sh"

RUN_ID="test-preflight"
RUN_DIR="$TMP/run"
REPORT_DIR="$RUN_DIR/reports"
RELEASE_IMAGES_FILE="$TMP/images.json"
CONTAINERIZED_SKIP_DOCKER_CHECK=1
repo_root() { printf '%s\n' "$CI_DIR"; }
LOG_OUT="$TMP/log.txt"
log() { printf '%s\n' "$*" | tee -a "$LOG_OUT" >/dev/null; }
step() { printf '== %s ==\n' "$*" | tee -a "$LOG_OUT" >/dev/null; }
BUILD_CALLED=0
run_cmd() { BUILD_CALLED=1; return 0; }

echo "containerized preflight port check (#819)"
P_FREE="$(free_port)"
CONTAINERIZED_PREFLIGHT_PORTS="$P_FREE"

: > "$LOG_OUT"
set +e; containerized_preflight_ports "$CI_DIR"; rc=$?; set -e
check "$rc" 0 "free port passes preflight"

start_listener "$P_FREE"
: > "$LOG_OUT"
BUILD_CALLED=0
set +e; containerized_build_images; rc=$?; set -e
check "$rc" 1 "held port refuses before image build"
check "$BUILD_CALLED" 0 "build step is not invoked when port preflight fails"
out="$(cat "$LOG_OUT")"
check_contains "$out" "$P_FREE" "failure output names the busy port"
check_contains "$out" "./stopUniverse.sh --keep-ollama" "failure output names stopUniverse.sh --keep-ollama"

NOOP_STOP="$TMP/noop-stop.sh"
printf '#!/usr/bin/env bash\nexit 0\n' > "$NOOP_STOP"
chmod +x "$NOOP_STOP"
: > "$LOG_OUT"
set +e; RE_CONTAINERIZED_STOP_NATIVE=true RE_STOP_UNIVERSE_CMD="$NOOP_STOP" containerized_preflight_ports "$CI_DIR"; rc=$?; set -e
check "$rc" 1 "RE_CONTAINERIZED_STOP_NATIVE=true still fails if port remains busy"

KILL_STOP="$TMP/kill-stop.sh"
cat > "$KILL_STOP" <<SH
#!/usr/bin/env bash
kill -TERM "$LISTENER_PID" 2>/dev/null || true
wait "$LISTENER_PID" 2>/dev/null || true
SH
chmod +x "$KILL_STOP"
: > "$LOG_OUT"
set +e; RE_CONTAINERIZED_STOP_NATIVE=true RE_STOP_UNIVERSE_CMD="$KILL_STOP" containerized_preflight_ports "$CI_DIR"; rc=$?; set -e
LISTENER_PID=""
check "$rc" 0 "RE_CONTAINERIZED_STOP_NATIVE=true stops blocker and passes re-check"

echo ""
echo "containerized-preflight: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
