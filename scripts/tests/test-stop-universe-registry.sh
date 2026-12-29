#!/usr/bin/env bash
# stopUniverse.sh is driven by the current instance registry, not by the stamp.
#
# A universe started from a regression run worktree leaves its
# .universe-engine-selection stamp there. Teardown from the main checkout found
# no stamp, never stopped the instances the instance registry listed, and
# printed "Universe shutdown complete" over six live engines on free ports and
# a live shim (opt3-1456, 2026-10-05).
#
# Sandboxed: stopUniverse.sh runs from a scratch CI directory with no stamp, no
# .env and no sibling repos; the instance registry, every PID file and every
# port base point into the sandbox, and --re-engine/--pe-engine=cpp keep the
# AI-stack, Manager and Ollama steps out of it. Where a case runs the full
# teardown, the host Ollama it would stop is a listener on a free port, the app
# and launchd names match nothing, the release install's compose project does
# not exist, and the sibling stacks are absent from the sandbox. The "engines"
# are local listeners on free ports.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
# A file, not an array: the listeners are started inside $(...), whose
# assignments never reach this shell.
LISTENERS="$TMP/listeners"
cleanup() {
  local p
  if [ -f "$LISTENERS" ]; then
    while read -r p; do kill -KILL "$p" 2>/dev/null || true; done < "$LISTENERS"
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT

PASS=0; FAIL=0
check() { if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1)); else echo "  FAIL: $3 (expected '$2', got '$1')"; FAIL=$((FAIL+1)); fi; }

SANDBOX="$TMP/ci"
mkdir -p "$SANDBOX/scripts/lib" "$TMP/registry"
cp "$CI_DIR/stopUniverse.sh" "$SANDBOX/"
cp "$CI_DIR/scripts/registry.sh" "$SANDBOX/scripts/"
cp "$CI_DIR/scripts/lib/stack-owner.sh" "$SANDBOX/scripts/lib/"
cp "$CI_DIR/scripts/lib/universe-stamp.sh" "$SANDBOX/scripts/lib/"
cp "$CI_DIR/scripts/lib/bacnet-provider.sh" "$SANDBOX/scripts/lib/"
cp "$CI_DIR/scripts/lib/instance_uuids.py" "$SANDBOX/scripts/lib/"
# Instance locks are read from here, never from the operator's ~/.reality-engine.
STATE="$TMP/instance-state"; mkdir -p "$STATE/clock"

free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }

# An engine-shaped listener (its command line names http.server, as the shim's does).
engine_listener() {  # <port> -> pid
  python3 -m http.server --bind 127.0.0.1 "$1" >/dev/null 2>&1 &
  echo "$!" >> "$LISTENERS"; echo "$!"
}
# A listener that is neither an engine nor the shim.
other_listener() {  # <port> -> pid
  python3 -c 'import socket,sys,time; s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(("127.0.0.1",int(sys.argv[1]))); s.listen(); time.sleep(600)' "$1" >/dev/null 2>&1 &
  echo "$!" >> "$LISTENERS"; echo "$!"
}
wait_listening() {  # <port>
  local n=0
  while ! lsof -ti ":$1" -sTCP:LISTEN >/dev/null 2>&1 && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n+1)); done
}
alive() { kill -0 "$1" 2>/dev/null && echo yes || echo no; }

REG="$TMP/registry/re-registry.json"
run_stop_with() {  # [stopUniverse.sh args...]
  env BACNET_OWNERSHIP_FILE="$TMP/bacnet-no-owned-provider.json" RE_REGISTRY_FILE="$REG" RE_REGISTRY_PID_FILE="$TMP/registry-server.pid" \
      UNIVERSE_MANIFEST="$TMP/universe-manifest.json" RE_INSTANCE_STATE_DIR="$STATE" INSTANCE_CLOCK_DIR="$STATE/clock" \
      RE_REGISTRY_PORT="$(free_port)" \
      CPP_PE_BASE="$(free_port)" LSP_PE_BASE="$(free_port)" SCALA_PE_BASE="$(free_port)" \
      MCP_HTTP_PID_FILE="$TMP/mcp.pid" OPENAPI_SWAGGER_PID_FILE="$TMP/swagger.pid" \
      BRIDGE_METRICS_PID_FILE="$TMP/metrics.pid" \
      MANAGER_UNIVERSE_PID_FILE="$TMP/manager.pid" OLLAMA_UNIVERSE_PID_FILE="$TMP/ollama.pid" \
      OLLAMA_PORT="${OLLAMA_PORT_UNDER_TEST:-$(free_port)}" OLLAMA_APP_NAME="no-such-app-$$" \
      OLLAMA_LAUNCHD_LABELS="" OPENCLAW_GATEWAY_PORT="${OPENCLAW_GATEWAY_PORT_UNDER_TEST:-$(free_port)}" \
      OPENCLAW_LAUNCHD_LABELS="" REGRESSION_RELEASE_PROJECT="no-such-project-$$" \
      bash "$SANDBOX/stopUniverse.sh" "$@" 2>&1
}
run_stop() { run_stop_with --re-engine=cpp --pe-engine=cpp; }

echo "no stamp, free ports: the instance registry's instances and shim are stopped"
P1=$(free_port); P2=$(free_port); P3=$(free_port); P4=$(free_port); PS=$(free_port)
R1=$(engine_listener "$P1"); E1=$(engine_listener "$P2")
R2=$(engine_listener "$P3"); E2=$(engine_listener "$P4")
SHIM=$(engine_listener "$PS")   # a shim no PID file knows about
for p in "$P1" "$P2" "$P3" "$P4" "$PS"; do wait_listening "$p"; done
cat > "$REG" <<JSON
{"host":"127.0.0.1",
 "instances":[
  {"id":"cpp-1","runtime":"cpp","re_port":$P1,"pe_port":$P2,"pid_re":$R1,"pid_pe":$E1},
  {"id":"lsp-1","runtime":"lsp","re_port":$P3,"pe_port":$P4,"pid_re":$R2,"pid_pe":$E2}],
 "services":{"registry":{"url":"http://127.0.0.1:$PS","port":$PS}}}
JSON
check "$([ -e "$SANDBOX/.universe-engine-selection" ] && echo stamp || echo none)" none "the sandbox has no stamp"
set +e; out=$(run_stop); rc=$?; set -e
check "$rc" 0 "teardown exits 0"
check "$(grep -c 'Instance registry .*: cpp-1 lsp-1' <<<"$out")" 1 "names the instances it read from the instance registry"
check "$(grep -c 'Stopped instance: cpp-1' <<<"$out")" 1 "stops cpp-1 without a stamp"
check "$(grep -c 'Stopped instance: lsp-1' <<<"$out")" 1 "stops lsp-1 without a stamp"
check "$(alive "$R1")$(alive "$E1")$(alive "$R2")$(alive "$E2")" nononono "every registered PID is gone"
check "$(alive "$SHIM")" no "the shim on its free port is gone"
check "$([ -e "$REG" ] && echo present || echo removed)" removed "the instance registry file is removed"
check "$(grep -c 'Universe shutdown complete' <<<"$out")" 1 "and only then reports a complete shutdown"

echo "a registered port held by something that is not an engine is reported, not killed"
P5=$(free_port); P6=$(free_port)
OTHER=$(other_listener "$P6"); wait_listening "$P6"
cat > "$REG" <<JSON
{"host":"127.0.0.1",
 "instances":[{"id":"scala-1","runtime":"scala","re_port":$P5,"pe_port":$P6,"pid_re":null,"pid_pe":null}],
 "services":{}}
JSON
set +e; out=$(run_stop); rc=$?; set -e
check "$rc" 1 "teardown exits 1"
check "$(grep -q "Registered port $P6 is held by PID $OTHER" <<<"$out" && echo named)" named "names the port and its holder"
check "$(alive "$OTHER")" yes "and leaves it running"
check "$(grep -c 'Universe shutdown INCOMPLETE' <<<"$out")" 1 "and does not report a complete shutdown"

echo "no instance registry: nothing registered to stop"
rm -f "$REG"
set +e; out=$(run_stop); rc=$?; set -e
check "$rc" 0 "teardown exits 0"
check "$(grep -c 'Stopped instance' <<<"$out")" 0 "stops no instance"

echo "an engine holding its instance lock that the instance registry does not list (#637)"
# The older universe a free-port start orphaned: its instance registry was
# replaced, so nothing registered names it, but its RE still holds its UUID's
# lock. Reported, never killed -- it may be another universe running alongside.
LOCKED_UUID=01a10000-0000-7000-8000-000000000637
python3 -c '
import fcntl, os, sys, time  # an engine-shaped command line: http.server
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)
fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
open(sys.argv[2], "w").close()
time.sleep(600)' "$STATE/clock/$LOCKED_UUID.lock" "$TMP/locked" >/dev/null 2>&1 &
ORPHAN=$!; echo "$ORPHAN" >> "$LISTENERS"
n=0; while [ ! -f "$TMP/locked" ] && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n+1)); done
P7=$(free_port); P8=$(free_port)
R3=$(engine_listener "$P7"); E3=$(engine_listener "$P8")
for p in "$P7" "$P8"; do wait_listening "$p"; done
cat > "$REG" <<JSON
{"host":"127.0.0.1",
 "instances":[{"id":"cpp-1","runtime":"cpp","re_port":$P7,"pe_port":$P8,"pid_re":$R3,"pid_pe":$E3}],
 "services":{}}
JSON
set +e; out=$(run_stop); rc=$?; set -e
check "$rc" 0 "teardown exits 0: the registered instances did stop"
check "$(alive "$R3")$(alive "$E3")" nono "the registered instance is gone"
check "$(grep -c "instance $LOCKED_UUID — PID $ORPHAN" <<<"$out")" 1 "the unregistered live instance is named, by UUID and PID"
check "$(alive "$ORPHAN")" yes "and left running"
kill "$ORPHAN" 2>/dev/null || true; wait "$ORPHAN" 2>/dev/null || true

echo "a multi-engine stamp: the header names its engines, and the AI stack stops once"
# The stamp of a --engines universe carries RE_ENGINE=ai beside ENGINES=, so the
# header announced the single ai pair and Manager's stop ran twice. A stub
# Manager stop.sh in the sandbox counts its calls; OPENCLAW=no keeps OpenClaw
# out of it. No flags: the full default teardown, Docker and Ollama included.
mkdir -p "$TMP/RealityEngine_Manager"
printf '#!/usr/bin/env bash\necho "STUB MANAGER STOP"\n' > "$TMP/RealityEngine_Manager/stop.sh"
chmod +x "$TMP/RealityEngine_Manager/stop.sh"
printf 'RE_ENGINE=ai\nPE_ENGINE=ai\nENGINES=cpp:1,lsp:1,scala:1\nMULTI_ENGINE_MODE=true\nOPENCLAW=no\n' \
  > "$SANDBOX/.universe-engine-selection"
set +e; out=$(run_stop_with); rc=$?; set -e
check "$rc" 0 "teardown exits 0"
check "$(grep -c 'Engine selection: ENGINES=cpp:1,lsp:1,scala:1' <<<"$out")" 1 "the header names the engines launched"
check "$(grep -c 'RE_ENGINE=ai' <<<"$out")" 0 "and not the ai pair the stamp also carries"
check "$(grep -c 'STUB MANAGER STOP' <<<"$out")" 1 "Manager is stopped once, not twice"
check "$([ -e "$SANDBOX/.universe-engine-selection" ] && echo present || echo removed)" removed "the stamp is removed"
check "$(grep -c 'leaving containers running' <<<"$out")" 0 "the Docker stacks are stopped by default"
check "$(grep -c 'Ollama stopped' <<<"$out")" 1 "the host Ollama is stopped by default"

echo "--keep-docker --keep-ollama leave both running"
printf 'RE_ENGINE=ai\nPE_ENGINE=ai\nENGINES=cpp:1\nMULTI_ENGINE_MODE=true\nOPENCLAW=no\n' \
  > "$SANDBOX/.universe-engine-selection"
set +e; out=$(run_stop_with --keep-docker --keep-ollama); rc=$?; set -e
check "$rc" 0 "teardown exits 0"
check "$(grep -c 'leaving containers running (--keep-docker)' <<<"$out")" 1 "the Docker stacks are left"
check "$(grep -c 'Ollama: leaving it running (--keep-ollama)' <<<"$out")" 1 "Ollama is left"

echo "a listener on the Ollama port that is not Ollama is never killed"
OP=$(free_port); NOT_OLLAMA=$(other_listener "$OP"); wait_listening "$OP"
printf 'RE_ENGINE=ai\nPE_ENGINE=ai\nENGINES=cpp:1\nMULTI_ENGINE_MODE=true\nOPENCLAW=no\n' \
  > "$SANDBOX/.universe-engine-selection"
set +e; out=$(OLLAMA_PORT_UNDER_TEST="$OP" run_stop_with); rc=$?; set -e
check "$rc" 0 "teardown exits 0"
check "$(alive "$NOT_OLLAMA")" yes "the other process still runs"
check "$(grep -c "Port $OP is held by PID $NOT_OLLAMA, which is not Ollama" <<<"$out")" 1 "and is named, not killed"

echo "no stamp: the header says the instance registry decides"
set +e; out=$(run_stop); rc=$?; set -e
check "$(grep -c 'no stamp in this checkout' <<<"$out")" 1 "the header says there is no stamp here"

echo "K-line stores are kept on stop (owner, 2026-12-29, #1215); --purge-klines removes them, except one in use"
KL="$STATE/klines"
FREE_U=01a00000-0000-7000-8000-000000000001
LOCKED_U=01a00000-0000-7000-8000-000000000002
LEASED_U=01a00000-0000-7000-8000-000000000003
reset_klines() {
  rm -rf "$KL"; mkdir -p "$KL/$FREE_U" "$KL/$LOCKED_U" "$KL/$LEASED_U" "$KL/not-a-uuid"
  for u in "$FREE_U" "$LOCKED_U" "$LEASED_U"; do echo '{}' > "$KL/$u/manifest.json"; done
  echo note > "$KL/README"
}
reset_klines
# An engine still running elsewhere holds its instance lock.
python3 -c 'import fcntl,sys,time; f=open(sys.argv[1],"w"); fcntl.lockf(f,fcntl.LOCK_EX); time.sleep(600)' \
  "$STATE/clock/$LOCKED_U.lock" >/dev/null 2>&1 &
echo "$!" >> "$LISTENERS"
for _ in $(seq 1 50); do RE_INSTANCE_STATE_DIR="$STATE" INSTANCE_CLOCK_DIR="$STATE/clock" \
  python3 "$CI_DIR/scripts/lib/instance_uuids.py" holder "$LOCKED_U" >/dev/null 2>&1 && break; sleep 0.1; done
# A universe being started leases its UUID before its engine locks it.
python3 -c 'import json,sys,time; json.dump({"instances":{},"leases":{sys.argv[2]:{"owner":int(sys.argv[3]),"at":time.time()}}},open(sys.argv[1],"w"))' \
  "$STATE/instance-uuids.json" "$LEASED_U" "$$"
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only); rc=$?; set -e
check "$rc" 0 "engines-only stop exits 0"
check "$([ -d "$KL/$FREE_U" ] && [ -d "$KL/$LOCKED_U" ] && [ -d "$KL/$LEASED_U" ] && echo kept || echo removed)" kept "a stop keeps every K-line store by default (#1215)"
check "$(grep -c 'K-line stores: kept (the default; --purge-klines removes them)' <<<"$out")" 1 "the stop says it kept them"

reset_klines
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only --purge-klines); rc=$?; set -e
check "$rc" 0 "engines-only --purge-klines exits 0"
check "$([ -d "$KL/$FREE_U" ] && echo kept || echo removed)" removed "--purge-klines removes an idle instance's store"
check "$([ -d "$KL/$LOCKED_U" ] && echo kept || echo removed)" kept "a store whose instance lock is held is kept"
check "$([ -d "$KL/$LEASED_U" ] && echo kept || echo removed)" kept "a store whose UUID a starting universe leases is kept"
check "$([ -d "$KL/not-a-uuid" ] && [ -f "$KL/README" ] && echo kept || echo removed)" kept "anything not a UUID store is left alone"
check "$(grep -c 'K-line stores: removed 1 (--purge-klines), kept 2 still in use' <<<"$out")" 1 "the stop says what it removed and kept"

reset_klines
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only --purge-klines --keep-klines); rc=$?; set -e
check "$rc" 0 "--keep-klines is still accepted"
check "$([ -d "$KL/$FREE_U" ] && echo kept || echo removed)" kept "--keep-klines after --purge-klines keeps every store"
reset_klines
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(RE_PURGE_KLINES=1 run_stop_with --engines-only); set -e
check "$([ -d "$KL/$FREE_U" ] && echo kept || echo removed)" removed "RE_PURGE_KLINES=1 removes an idle store"

echo "ISRE composition stores are kept on stop; --purge-isre removes them, except one in use"
ISRE="$STATE/isre"
reset_isre() {
  rm -rf "$ISRE"; mkdir -p "$ISRE/$FREE_U" "$ISRE/$LOCKED_U" "$ISRE/$LEASED_U" "$ISRE/not-a-uuid"
  for u in "$FREE_U" "$LOCKED_U" "$LEASED_U"; do echo '{}' > "$ISRE/$u/segment-0.jsonl"; done
  echo note > "$ISRE/README"
}
reset_isre
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only); rc=$?; set -e
check "$rc" 0 "engines-only stop exits 0"
check "$([ -d "$ISRE/$FREE_U" ] && echo kept || echo removed)" kept "a stop keeps every ISRE store by default (#1215)"

reset_isre
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only --purge-isre); rc=$?; set -e
check "$rc" 0 "engines-only --purge-isre exits 0"
check "$([ -d "$ISRE/$FREE_U" ] && echo kept || echo removed)" removed "--purge-isre removes an idle instance's ISRE store"
check "$([ -d "$ISRE/$LOCKED_U" ] && echo kept || echo removed)" kept "an ISRE store whose instance lock is held is kept"
check "$([ -d "$ISRE/$LEASED_U" ] && echo kept || echo removed)" kept "an ISRE store whose UUID a starting universe leases is kept"
check "$([ -d "$ISRE/not-a-uuid" ] && [ -f "$ISRE/README" ] && echo kept || echo removed)" kept "anything not a UUID ISRE store is left alone"
check "$(grep -c 'ISRE stores: removed 1 (--purge-isre), kept 2 still in use' <<<"$out")" 1 "the stop says what ISRE stores it removed and kept"

reset_isre
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only --purge-klines); set -e
check "$([ -d "$ISRE/$FREE_U" ] && echo kept || echo removed)" removed "--purge-klines removes the ISRE stores too"
reset_isre
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(run_stop_with --engines-only --purge-klines --keep-isre); set -e
check "$([ -d "$ISRE/$FREE_U" ] && echo kept || echo removed)" kept "--purge-klines --keep-isre keeps the ISRE stores"
reset_isre
printf '{"host":"127.0.0.1","instances":[],"services":{}}' > "$REG"
set +e; out=$(RE_PURGE_ISRE=1 run_stop_with --engines-only); set -e
check "$([ -d "$ISRE/$FREE_U" ] && echo kept || echo removed)" removed "RE_PURGE_ISRE=1 removes an idle ISRE store"

echo "launchd defaults and OpenClaw gateway teardown (#817)"
check "$(grep -c '^OLLAMA_LAUNCHD_LABELS=.*sh\.brew\.ollama' "$CI_DIR/stopUniverse.sh")" 1 "default OLLAMA_LAUNCHD_LABELS includes sh.brew.ollama"
check "$(grep -c '^OPENCLAW_LAUNCHD_LABELS=.*ai\.openclaw\.gateway' "$CI_DIR/stopUniverse.sh")" 1 "default OPENCLAW_LAUNCHD_LABELS includes ai.openclaw.gateway"
check "$(grep -c '^OPENCLAW_LAUNCHD_LABELS=.*org\.realityengine\.openclaw-gateway' "$CI_DIR/stopUniverse.sh")" 1 "default OPENCLAW_LAUNCHD_LABELS includes org.realityengine.openclaw-gateway"

GW_OTHER=$(free_port); NOT_OC=$(other_listener "$GW_OTHER"); wait_listening "$GW_OTHER"
printf 'RE_ENGINE=ai\nPE_ENGINE=ai\nENGINES=cpp:1\nMULTI_ENGINE_MODE=true\nOPENCLAW=no\n' \
  > "$SANDBOX/.universe-engine-selection"
set +e; out=$(OPENCLAW_GATEWAY_PORT_UNDER_TEST="$GW_OTHER" run_stop_with --all); rc=$?; set -e
check "$rc" 0 "--all teardown exits 0 when an unrelated listener holds the gateway port"
check "$(alive "$NOT_OC")" yes "unrelated listener on gateway port stays running"
check "$(grep -c "Port $GW_OTHER is held by PID $NOT_OC, which is not OpenClaw" <<<"$out")" 1 "unrelated listener on gateway port is warned, not killed"

GW_OC=$(free_port); FAKE_OC=$(other_listener "$GW_OC"); wait_listening "$GW_OC"
printf 'RE_ENGINE=ai\nPE_ENGINE=ai\nENGINES=cpp:1\nMULTI_ENGINE_MODE=true\nOPENCLAW=no\n' \
  > "$SANDBOX/.universe-engine-selection"
set +e; out=$(OPENCLAW_GATEWAY_PORT_UNDER_TEST="$GW_OC" OPENCLAW_PROCESS_MATCH=python run_stop_with --all); rc=$?; set -e
check "$rc" 0 "--all teardown stops an OpenClaw-matched gateway listener"
check "$(alive "$FAKE_OC")" no "OpenClaw-matched listener on gateway port is stopped"
check "$(grep -c "OpenClaw gateway stopped (:$GW_OC is free)" <<<"$out")" 1 "reports gateway port free"

echo "unregistered lock-holding engine reports its instance key and --stop-orphans stops it (#636)"
ORPHAN_UUID=01a10000-0000-7000-8000-000000000636
cat > "$STATE/instance-uuids.json" <<JSON
{"version":1,"instances":{"native/cpp-2":"$ORPHAN_UUID"}}
JSON
rm -f "$TMP/locked-636"
python3 -c '
import fcntl, os, sys, time  # an engine-shaped command line: http.server
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)
fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
open(sys.argv[2], "w").close()
time.sleep(600)' "$STATE/clock/$ORPHAN_UUID.lock" "$TMP/locked-636" >/dev/null 2>&1 &
ORPHAN2=$!; echo "$ORPHAN2" >> "$LISTENERS"
n=0; while [ ! -f "$TMP/locked-636" ] && [ "$n" -lt 50 ]; do sleep 0.1; n=$((n+1)); done
rm -f "$REG"
set +e; out=$(run_stop); rc=$?; set -e
check "$rc" 0 "default stop exits 0 with unregistered lock holder"
check "$(grep -c "instance $ORPHAN_UUID — PID $ORPHAN2 \[native/cpp-2\]" <<<"$out")" 1 "annotates unregistered lock holder with instance key [native/cpp-2]"
check "$(alive "$ORPHAN2")" yes "default stop leaves orphan alive (#637)"
set +e; out=$(run_stop_with --re-engine=cpp --pe-engine=cpp --stop-orphans); rc=$?; set -e
check "$rc" 0 "--stop-orphans exits 0"
check "$(alive "$ORPHAN2")" no "--stop-orphans stops the unregistered lock-holding engine (#636)"

echo ""
echo "stop-universe-registry: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
