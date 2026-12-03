#!/usr/bin/env bash
# follower-conformance.sh: the follower lane (RealityEngine_CI#607, #837; tier
# R2/R3 of docs/RUST_VALIDATION_WORKFLOW.md, the pattern every follower takes).
#
# Builds one follower (--follower rust | go), starts it as an RE+PE pair beside
# a running universe on the same corpus and width, and holds it against the
# three voters: the RE parity stages (machine-set, engine-process, export,
# engine-config --no-step, arbitration-retention) and the stages that push
# through each instance's PE (trajectory, pe-step-contract, reset-contract,
# escalation-dispatch, arbiter, metrics-parity), the runtime snapshot and
# K-line stages (snapshots, kline-boundaries: RealityEngine_CI#287, #603, the
# RE and PE halves), and mqtt-yuma, which tests each PE's bridge against a live
# broker.
# A follower is a conformance follower (docs/QUORUM_CONTRACT.md section 1): it
# never votes, and it is never written into the universe's instance registry.
# The lane writes its own copies under --out.
#
# Each stage runs twice, through the stage's own comparison
# (scripts/lib/followers.py):
#   1. the voters alone. This is the verdict; if they disagree there is nothing
#      to follow, and the follower is `not-compared` for that stage.
#   2. the voters plus the follower as one more instance. Passing is `agrees`;
#      failing is `differs`, and the stage's report names the difference.
# A stage whose essential route the follower answers with SURFACE_SPEC.md's
# ruled 501 `unsupported` is reported as `unsupported` and not run jointly.
#
# Every stage resets every voter it reads, as it does in the regression run.
# Do not point this at a universe whose state you want to keep.
#
# Followers (instance id, repository, build, ports):
#   rust  rust-1  RealityEngine_Rust  cargo build --release   RE 5801, PE 5800
#   go    go-1    RealityEngine_GO    go build (scripts/lib/go-toolchain.sh)
#                                     ports from the OS (--free-ports, owner
#                                     2026-11-22; 5851/5850 only when pinned)
# On a RE_TLS=on lane go-1's two listeners serve TLS 1.3 + mTLS on loopback
# ports of their own, each behind lib/tls_front.py on the public port, which
# holds the profile's suites (RealityEngine_GO#6). A follower that cannot serve
# the lane's TLS is `unavailable` there, never run in plaintext.
#
# Never a vote. Since 2026-11-22 a follower that does not agree blocks the
# release (#842); that gate reads this lane's verdicts. Exit status:
#   0  at least one stage agrees and none differs
#   1  a stage differs, the build is stale (provenance), or the follower would
#      not start
#   3  unavailable: no universe, no corpus, or nothing was compared
#
# Usage:
#   scripts/follower-conformance.sh [--follower rust|go] [--repo DIR]
#       [--registry URL|FILE] [--corpus DIR] [--port N] [--pe-port N]
#       [--out DIR] [--no-build] [--mqtt-broker-url URL|none]
#
#   --follower default rust. --rust-repo DIR is kept as --follower rust --repo DIR.
#   --corpus   the machine directory the universe booted. Default: read from
#              the .universe-engine-selection stamp startUniverse.sh writes.
#              A universe started any other way (a release install) has no
#              stamp, so name it.
#   --pe-port  the follower's Perception Engine. It drives the follower's RE.
#   --mqtt-broker-url  the broker mqtt-yuma tests every PE against. Default:
#              the live Yuma broker, as regression-test.sh uses; `none` skips
#              the stage. A broker that does not answer a TCP connect within
#              10s is a skip with its reason, never a failure.
set -euo pipefail
if [ "${BASH_VERSINFO[0]}" -lt 4 ]; then
  echo "follower-conformance.sh needs bash 4+ (Homebrew's /opt/homebrew/bin/bash on a Mac)" >&2
  exit 2
fi

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FOLLOWER=rust
F_REPO=""
REGISTRY=""
CORPUS=""
PORT=""
PE_PORT=""
OUT=""
BUILD=true
MQTT_BROKER_URL="${MQTT_BROKER_URL:-mqtt://yuma.lateraledge.cloud:1883}"

while [ $# -gt 0 ]; do
  case "$1" in
    --follower) FOLLOWER="$2"; shift 2 ;;
    --repo) F_REPO="$2"; shift 2 ;;
    --rust-repo) FOLLOWER=rust; F_REPO="$2"; shift 2 ;;
    --registry) REGISTRY="$2"; shift 2 ;;
    --corpus) CORPUS="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --pe-port) PE_PORT="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --no-build) BUILD=false; shift ;;
    --mqtt-broker-url) MQTT_BROKER_URL="$2"; shift 2 ;;
    -h|--help) sed -n '2,60p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "follower-conformance.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done

# --- the follower ------------------------------------------------------------
# RUNTIME names it in instance data and file names; ID is its one instance.
case "$FOLLOWER" in
  rust) RUNTIME=rust; ID=rust-1; REPO_NAME=RealityEngine_Rust
        RE_BIN=target/release/reality-engine; PE_BIN=target/release/perception-engine
        PORT="${PORT:-5801}"; PE_PORT="${PE_PORT:-5800}"; SERVES_TLS=true; FRONTED=false ;;
  go)   RUNTIME=go; ID=go-1; REPO_NAME=RealityEngine_GO
        RE_BIN=bin/reality-engine; PE_BIN=bin/perception-engine
        PORT="${PORT:-free}"; PE_PORT="${PE_PORT:-free}"
        # Go cannot restrict TLS 1.3 suites, so on the lane each listener stays
        # on loopback behind lib/tls_front.py, which serves the profile on the
        # public port (RealityEngine_GO#6; TRANSPORT_SECURITY.md, Go services).
        SERVES_TLS=true; FRONTED=true ;;
  *) echo "follower-conformance.sh: --follower takes rust or go (got '$FOLLOWER')" >&2; exit 2 ;;
esac
F_REPO="${F_REPO:-$CI_DIR/../$REPO_NAME}"
free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'; }
[ "$PORT" != free ] || PORT="$(free_port)"
[ "$PE_PORT" != free ] || PE_PORT="$(free_port)"

OUT="${OUT:-$CI_DIR/test-results/follower-$RUNTIME/$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$OUT"
LIB="$CI_DIR/scripts/lib"
# Its inline Python reaches the engines through re_tls's opener.
export PYTHONPATH="$LIB${PYTHONPATH:+:$PYTHONPATH}"

# --- the lane's TLS ----------------------------------------------------------
# With RE_TLS=on (the universe's lane, #668, #729) every call verifies against
# the lane CA and presents the harness certificate, and the follower serves
# TLS 1.3 with an instance certificate from the lane PKI, as the voters do.
# shellcheck source=lib/lane-tls.sh
source "$LIB/lane-tls.sh"
say() { printf '\n== %s\n' "$*"; }
unavailable() { echo "follower-conformance: $ID unavailable: $*" >&2; exit 3; }
if lane_tls_enabled && [ "$SERVES_TLS" = false ]; then
  unavailable "the lane serves TLS (RE_TLS=on) and $ID cannot yet (RealityEngine_GO#6); it is never run in plaintext on a TLS lane"
fi
SCHEME=http
CURL=(curl)
if lane_tls_enabled; then
  lane_tls_init native || { echo "follower-conformance: RE_TLS=on but the lane PKI is unusable" >&2; exit 1; }
  CURL=("$(lane_curl)" --tlsv1.3 --cacert "$RE_HARNESS_TLS_CA" --cert "$RE_HARNESS_TLS_CERT" --key "$RE_HARNESS_TLS_KEY")
  SCHEME=https
fi

# --- the universe ------------------------------------------------------------
if [ -z "$REGISTRY" ]; then
  # shellcheck source=lib/registry-url.sh
  source "$LIB/registry-url.sh"
  REGISTRY="$(registry_url)"
fi
case "$REGISTRY" in
  http://*|https://*)
    "${CURL[@]}" -sf --max-time 10 "$REGISTRY" > "$OUT/universe-registry.json" ||
      unavailable "no instance registry at $REGISTRY; start a universe first" ;;
  *) [ -f "$REGISTRY" ] || unavailable "no instance registry file $REGISTRY"
     cp "$REGISTRY" "$OUT/universe-registry.json" ;;
esac
VOTER_URLS="$(python3 - "$OUT/universe-registry.json" <<'PY'
import json, sys
doc = json.load(open(sys.argv[1]))
for i in doc.get("instances", []):
    if i.get("role") != "follower" and i.get("re_url"):
        print(i["re_url"].rstrip("/"))
PY
)"
[ -n "$VOTER_URLS" ] || unavailable "the instance registry lists no voting engine"

if [ -z "$CORPUS" ]; then
  stamp="$CI_DIR/.universe-engine-selection"
  [ -f "$stamp" ] || unavailable "no .universe-engine-selection stamp; name the universe's corpus with --corpus"
  field() { sed -n "s/^$1=//p" "$stamp" | tail -1; }
  if [ "$(field POST_START_FULL_CORPUS)" = true ]; then root="$(field FULL_MACHINES_DIR)"
  else root="$(field MACHINE_CORPUS_ACTIVE_DIR)"; fi
  [ -n "$root" ] || unavailable "the stamp names no corpus; pass --corpus"
  CORPUS="$root/machines"
fi
[ -d "$CORPUS" ] || unavailable "corpus directory $CORPUS does not exist"

# The width the voters run at. The follower seeds at it, as startUniverse.sh seeds them.
WIDTH=""
for url in $VOTER_URLS; do
  WIDTH="$("${CURL[@]}" -sf --max-time 10 "$url/api/config" |
    python3 -c 'import json,sys; print(json.load(sys.stdin).get("eventDimension",""))' 2>/dev/null)" || WIDTH=""
  [ -n "$WIDTH" ] && break
done
[ -n "$WIDTH" ] || unavailable "no voter reported eventDimension on GET /api/config"

# --- the build ---------------------------------------------------------------
[ -d "$F_REPO" ] || unavailable "no $REPO_NAME checkout at $F_REPO; pass --repo"
F_REPO="$(cd "$F_REPO" && pwd)"
say "build: $F_REPO"
if $BUILD; then
  case "$RUNTIME" in
    rust) (cd "$F_REPO" && cargo build --release --quiet) ;;
    go) # shellcheck source=lib/go-toolchain.sh
        source "$LIB/go-toolchain.sh"; go_build_engines "$F_REPO" ;;
  esac || { echo "follower-conformance: $ID build failed" >&2; exit 1; }
fi
if [ "${RE_SKIP_PROVENANCE:-}" = 1 ]; then
  echo "RE_SKIP_PROVENANCE=1: build provenance not checked; this result does not certify"
else
  python3 "$CI_DIR/scripts/verify-build-provenance.py" --repos "$RUNTIME" || exit 1
fi

# --- start the follower as $ID ------------------------------------------------
say "start $ID on :$PORT (RE) and :$PE_PORT (PE), corpus $CORPUS, eventDimension $WIDTH"
listening() { python3 -c 'import socket,sys; socket.create_connection(("127.0.0.1", int(sys.argv[1])), 2).close()' "$1" 2>/dev/null; }
if listening "$PORT"; then
  unavailable "port $PORT is already serving; stop it or pass --port"
fi
if listening "$PE_PORT"; then
  unavailable "port $PE_PORT is already serving; stop it or pass --pe-port"
fi
UUID="$(python3 "$LIB/instance_uuids.py" allocate native "$ID" $$)"
CLOCK_DIR="$(python3 "$LIB/instance_uuids.py" clock-dir)"
# The K-line and ISRE composition store parents (#603), beside the clock.
KLINE_DIR="$(dirname "$CLOCK_DIR")/klines"; ISRE_DIR="$(dirname "$CLOCK_DIR")/isre"
mkdir -p "$KLINE_DIR" "$ISRE_DIR"
# The voters' host address: the follower's certificate names it, so localAI's
# containers can reach it by it and verify the name.
HOST_IP="$(python3 -c 'import json,sys,urllib.parse
i=[x for x in json.load(open(sys.argv[1]))["instances"] if x.get("role")!="follower"][0]
print(urllib.parse.urlsplit(i["re_url"]).hostname)' "$OUT/universe-registry.json")"
TLS_ENV=()
if lane_tls_enabled; then
  lane_tls_issue_instance "$ID" "$UUID" "$HOST_IP" || { echo "follower-conformance: $ID's certificate could not be issued" >&2; exit 1; }
  TLS_ENV=(RE_TLS_CERT="$INST_TLS_CERT" RE_TLS_KEY="$INST_TLS_KEY" RE_TLS_CA="$INST_TLS_CA" RE_TLS_CRL="$INST_TLS_CRL")
fi
# A fronted follower listens on loopback ports of its own; its front takes the
# public one. Off the lane there is no front and it listens where asked.
RE_LISTEN="$PORT"; PE_LISTEN="$PE_PORT"; FRONT_PIDS=()
if lane_tls_enabled && [ "$FRONTED" = true ]; then
  RE_LISTEN="$(free_port)"; PE_LISTEN="$(free_port)"
fi
front() {  # front PUBLIC UPSTREAM LOG: the profile on PUBLIC, relayed to UPSTREAM
  # The front serves every interface, as rust-1 does: localAI's containers reach
  # the follower at HOST_IP, which its certificate names (#892). The Go listener
  # behind it stays on loopback.
  env "${TLS_ENV[@]}" python3 "$LIB/tls_front.py" --listen "0.0.0.0:$1" --upstream "127.0.0.1:$2" > "$3" 2>&1 &
  FRONT_PIDS+=("$!")
}
env ${TLS_ENV[@]+"${TLS_ENV[@]}"} INSTANCE_UUID="$UUID" INSTANCE_CLOCK_DIR="$CLOCK_DIR" INSTANCE_KLINE_DIR="$KLINE_DIR" MACHINES_DIR="$CORPUS" \
  VECTOR_DIMENSION="$WIDTH" REALITY_ENGINE_PORT="$RE_LISTEN" \
  "$F_REPO/$RE_BIN" > "$OUT/$ID.log" 2>&1 &
F_PID=$!
PE_PID=""
trap 'kill "$F_PID" ${PE_PID:+"$PE_PID"} ${FRONT_PIDS[@]+"${FRONT_PIDS[@]}"} 2>/dev/null || true; wait "$F_PID" ${PE_PID:+"$PE_PID"} ${FRONT_PIDS[@]+"${FRONT_PIDS[@]}"} 2>/dev/null || true' EXIT
[ "$RE_LISTEN" = "$PORT" ] || front "$PORT" "$RE_LISTEN" "$OUT/$ID-front.log"
F_URL="$SCHEME://127.0.0.1:$PORT"
started=false
for _ in $(seq 1 600); do
  kill -0 "$F_PID" 2>/dev/null || break
  if "${CURL[@]}" -sf --max-time 2 -o /dev/null "$F_URL/api/health"; then started=true; break; fi
  sleep 0.5
done
if ! $started; then
  echo "follower-conformance: $ID did not start; see $OUT/$ID.log" >&2
  tail -5 "$OUT/$ID.log" >&2 || true
  exit 1
fi
grep -m2 'reality-engine:' "$OUT/$ID.log" || true

# Its PE, driving its RE. It interns the RE's machines as it boots, so it is
# started once the RE is answering. It gets the environment startUniverse.sh
# gives the voters' PEs (scripts/lib/pe-env.sh): trigger dispatch, the
# integrations configuration, ACP/OpenClaw, the HealthKit token when the
# universe has one, localAI, and an MQTT client id of its own. escalation-dispatch,
# metrics-parity and mqtt-yuma read it.
# shellcheck source=scripts/lib/pe-env.sh
source "$LIB/pe-env.sh"
# shellcheck source=scripts/lib/healthkit-token.sh
source "$LIB/healthkit-token.sh"
HK_TOKEN="$(healthkit_token_read "$CI_DIR" 2>/dev/null || true)"
(
  pe_env_defaults "$CI_DIR/config/integrations.json"
  [ -n "$HK_TOKEN" ] && export HEALTHKIT_BRIDGE_TOKEN="$HK_TOKEN"
  export LOCAL_AI_API_URL="${LOCAL_AI_API_URL:-$SCHEME://localhost:4000}"
  export LOCAL_AI_MACHINES_DIR="${LOCAL_AI_MACHINES_DIR:-$CI_DIR/../localAIStack/data/machines}"
  export MQTT_CLIENT_ID; MQTT_CLIENT_ID="$(mqtt_client_id "$ID" "$UUID")"
  export MQTT_BROKER_HOST=""
  exec env ${TLS_ENV[@]+"${TLS_ENV[@]}"} PERCEPTION_ENGINE_PORT="$PE_LISTEN" RE_URL="$F_URL" MACHINES_DIR="$CORPUS" \
    INSTANCE_ISRE_DIR="$ISRE_DIR" \
    VECTOR_DIMENSION="$WIDTH" \
    "$F_REPO/$PE_BIN"
) > "$OUT/$ID-pe.log" 2>&1 &
PE_PID=$!
[ "$PE_LISTEN" = "$PE_PORT" ] || front "$PE_PORT" "$PE_LISTEN" "$OUT/$ID-pe-front.log"
F_PE_URL="$SCHEME://127.0.0.1:$PE_PORT"
started=false
for _ in $(seq 1 600); do
  kill -0 "$PE_PID" 2>/dev/null || break
  if "${CURL[@]}" -sf --max-time 2 -o /dev/null "$F_PE_URL/api/health"; then started=true; break; fi
  sleep 0.5
done
if ! $started; then
  echo "follower-conformance: $ID's PE did not start; see $OUT/$ID-pe.log" >&2
  tail -5 "$OUT/$ID-pe.log" >&2 || true
  exit 1
fi
grep -m2 'perception-engine:' "$OUT/$ID-pe.log" || true

# On the lane, probe the follower's listeners against the transport profile
# while they are up (<runtime>-re-pe; recorded with transport-probe.py --apply).
if lane_tls_enabled; then
  # A fronted follower's own listeners are probed too, as the hop behind the
  # fronts (<runtime>-front-to-<runtime>): their findings are the deficiency's.
  inner=""
  if [ "$FRONTED" = true ]; then
    inner="$(printf ', "%s-front-to-%s": [{"url": "https://127.0.0.1:%s", "path": "/api/health"}, {"url": "https://127.0.0.1:%s", "path": "/api/state"}]' \
      "$RUNTIME" "$RUNTIME" "$RE_LISTEN" "$PE_LISTEN")"
  fi
  printf '{"%s-re-pe": [{"url": "%s", "path": "/api/health"}, {"url": "%s", "path": "/api/state"}]%s}\n' \
    "$RUNTIME" "$F_URL" "$F_PE_URL" "$inner" > "$OUT/transport-probe-endpoints.json"
  if ! python3 "$CI_DIR/scripts/transport-probe.py" --lane native --only-endpoints \
      --endpoints "$OUT/transport-probe-endpoints.json" --report "$OUT/transport-probe-$RUNTIME.json" \
      > "$OUT/transport-probe.log" 2>&1; then
    echo "follower-conformance: $ID's listeners failed the transport probe; see $OUT/transport-probe.log" >&2
    exit 1
  fi
  tail -2 "$OUT/transport-probe.log"
fi

# --- the localAI slice -------------------------------------------------------
# localAIStack declares its machines and sensors (`localai/*`) in every engine
# its instance registry names, once, from its API's startup hooks. The follower joins
# after that and is in no registry localAI reads, so without this step the
# voters hold a slice the follower does not, and every stage reports that
# stimulus as an engine difference. The lane runs the same hooks, in the same
# order, inside the localAI API container, against an instance registry naming
# the follower alone.
LOCALAI_CONTAINER="${LOCALAI_CONTAINER:-localai_api}"
if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$LOCALAI_CONTAINER"; then
  say "localAI slice: registering localAIStack's machines and sensors in $ID"
  python3 - "$OUT/localai-follower-registry.json" "$PORT" "$PE_PORT" "$UUID" "$SCHEME" "$HOST_IP" "$ID" "$RUNTIME" <<'PY'
import json, sys
dst, port, pe_port, uuid, scheme, host_ip, fid, runtime = sys.argv[1:]
# On the lane localAI verifies the follower by name: its certificate names the host IP.
host = f"https://{host_ip}" if scheme == "https" else "http://host.docker.internal"
json.dump({"instances": [{"id": fid, "runtime": runtime, "role": "follower",
                          "re_url": f"{host}:{port}", "pe_url": f"{host}:{pe_port}",
                          "instance_uuid": uuid, "status": "running"}]},
          open(dst, "w"))
PY
  docker cp "$OUT/localai-follower-registry.json" "$LOCALAI_CONTAINER:/tmp/$RUNTIME-follower-registry.json" >/dev/null
  # main.py's lifespan sequence (localAIStack services/api/main.py).
  # LOCALAI_INSTANCE_UUID is cleared for this process only. Since localAIStack#140
  # localAI is a clock participant that holds an exclusive lock on <uuid>.lock
  # for the life of its API process, so a second process with the same UUID is
  # refused at every write ("lock is held by another live process") and the
  # follower got no localai/* slice. Cleared, the process mints a clock of its
  # own, not persisted. The slice's writes then carry that participant, not the
  # universe localAI's, which no follower stage measures yet (clock-causality
  # is voters-only).
  if ! docker exec -w /app -e "RE_REGISTRY_URL=file:///tmp/$RUNTIME-follower-registry.json" \
      -e LOCALAI_INSTANCE_UUID= \
      "$LOCALAI_CONTAINER" python -c '
import json
from core import reality_bridge as r
steps = {"sensors": r.register_sensors(), "rag_machine": r.import_machine_if_missing(),
         "session_machines": r.import_session_machines(), "health_machine": r.import_health_machines(),
         "carekit_machine": r.import_carekit_machine(), "domain_machines": r.import_domain_machines(),
         "topology": r.bind_graph_topology()}
print(json.dumps(steps))
' > "$OUT/localai-slice.json" 2> "$OUT/localai-slice.log"; then
    echo "follower-conformance: the localAI registration failed; see $OUT/localai-slice.log" >&2
  fi
  # The machines arrived after the follower's PE interned at boot. Whether the voters
  # interned them depends on the universe's history, not on a rule: a fresh
  # universe's PE bootstrap runs before localAI registers them, while a later
  # bootstrap (the visualizer's Load Machines does one) interns them too. So
  # the follower follows what the voters hold: it interns them only when a voter holds
  # localai/* test sources.
  if python3 - "$OUT/universe-registry.json" <<'PY'
import json, sys, urllib.request
import re_tls; re_tls.install_lane_opener()
voter = next(i for i in json.load(open(sys.argv[1]))["instances"] if i.get("role") != "follower")
sources = json.load(urllib.request.urlopen(voter["pe_url"] + "/api/sources", timeout=30))["sources"]
sys.exit(0 if any(s.get("type") == "test" and str(s.get("name", "")).startswith("localai/")
                  for s in sources) else 1)
PY
  then
    "${CURL[@]}" -sf --max-time 120 -X POST "$F_PE_URL/api/sources/bootstrap-from-machines" \
      -H 'Content-Type: application/json' -d '{}' > "$OUT/localai-bootstrap.json" ||
      echo "follower-conformance: $ID's PE bootstrap failed" >&2
  fi
  # The bootstrap interns every localAI machine; the voters hold only what their
  # history interned (27 of rust-1's 43 localai/* sources on 20261104T232450Z,
  # where trajectory then differed at cell 7452, agent_activity_classifier's
  # input, on that stimulus alone). So the follower drops each localai/* source
  # the voters do not hold. One the voters hold and the follower lacks cannot be
  # copied (no route creates a test source with its interned sequence) and is named.
  python3 - "$OUT/universe-registry.json" "$F_PE_URL" "$OUT/localai-reconcile.json" "$ID" <<'PY' ||
import json, sys, urllib.request
import re_tls; re_tls.install_lane_opener()
registry, pe_url, report, fid = sys.argv[1:]
def localai(pe):
    sources = json.load(urllib.request.urlopen(pe + "/api/sources", timeout=30))["sources"]
    return {(s.get("type"), s.get("name", "")): s for s in sources
            if str(s.get("name", "")).startswith("localai/")}
voters = [i for i in json.load(open(registry))["instances"] if i.get("role") != "follower"]
held = {v["id"]: set(localai(v["pe_url"])) for v in voters}
theirs = set.intersection(*held.values())
split = sorted({k for keys in held.values() for k in keys} - theirs)
ours = localai(pe_url)
dropped = []
for key in sorted(set(ours) - theirs):
    req = urllib.request.Request(f"{pe_url}/api/sources/{ours[key]['id']}", method="DELETE")
    urllib.request.urlopen(req, timeout=30).read()
    dropped.append(list(key))
missing = sorted(theirs - set(ours))
json.dump({"dropped": dropped, "missing": [list(k) for k in missing],
           "votersSplit": [list(k) for k in split]}, open(report, "w"), indent=2)
print(f"  {fid}: dropped {len(dropped)} localai/* source(s) the voters do not hold")
for key in missing:
    print(f"  {fid} lacks {key[0]} {key[1]}, which every voter holds")
for key in split:
    print(f"  the voters do not agree on {key[0]} {key[1]}; {fid} keeps it only if all hold it")
PY
    echo "follower-conformance: aligning $ID's localai/* sources with the voters failed" >&2
  python3 - "$OUT/universe-registry.json" "$F_URL" "$F_PE_URL" "$OUT/localai-slice.json" "$ID" <<'PY'
import json, sys, urllib.request
import re_tls; re_tls.install_lane_opener()
registry, re_url, pe_url, steps, fid = sys.argv[1:]
def slice_of(re, pe):
    get = lambda u: json.load(urllib.request.urlopen(u, timeout=30))
    machines = get(re + "/api/machines")
    machines = machines.get("machines", machines) if isinstance(machines, dict) else machines
    sources = get(pe + "/api/sources")["sources"]
    return (sorted(m["name"] for m in machines if str(m.get("name", "")).startswith("localai/")),
            sorted((s.get("type"), s.get("name", "")) for s in sources
                   if str(s.get("name", "")).startswith("localai/")))
voter = next(i for i in json.load(open(registry))["instances"] if i.get("role") != "follower")
theirs, ours = slice_of(voter["re_url"], voter["pe_url"]), slice_of(re_url, pe_url)
# The hooks log to stdout; their results are the last line.
lines = open(steps).read().strip().splitlines()
print(f"  steps {lines[-1] if lines else '(none)'}")
print(f"  {voter['id']}: {len(theirs[0])} machines, {len(theirs[1])} sources; "
      f"{fid}: {len(ours[0])} machines, {len(ours[1])} sources"
      + ("" if theirs == ours else " — the slices differ; stages will report it"))
PY
else
  say "localAI slice: no $LOCALAI_CONTAINER container; $ID holds no localai/* slice"
fi

# The lane's own instance data: the universe's, plus the follower.
python3 - "$OUT/universe-registry.json" "$OUT/follower-registry.json" "$F_URL" "$F_PE_URL" "$UUID" "$ID" "$RUNTIME" <<'PY'
import json, sys
src, dst, url, pe_url, uuid, fid, runtime = sys.argv[1:]
doc = json.load(open(src))
doc.setdefault("instances", []).append({
    "id": fid, "runtime": runtime, "role": "follower",
    "re_url": url, "pe_url": pe_url,
    "instance_uuid": uuid, "status": "running"})
json.dump(doc, open(dst, "w"), indent=2)
PY
python3 "$LIB/followers.py" split "$OUT/follower-registry.json" \
  "$OUT/voters-registry.json" "$OUT/joint-registry.json" >/dev/null

# --- the stages --------------------------------------------------------------
# stage name | essential routes (METHOD path, `probe` for a parameter) | command
# The routes are the ones without which the stage measures nothing; a route the
# stage only reads on the side (engine-process's /api/runtime/vector-space) is
# not one, and the width is passed in instead. `pe:` marks a PE route.
# Only a GET is asked live. Any other method is read from the follower's own
# recorded surface status (followers.py probe): the probe never sends it, so it
# never pushes, resets, captures or enables anything on the follower.
declare -A ROUTES=(
  [machine-set]="GET /api/machines"
  [engine-process]="POST /api/engine/process|GET /api/engine/config/transitionsInhibited"
  [machine-output]="GET /api/machines|POST /api/machines/probe/process"
  [export]="GET /api/machines/probe/export"
  [engine-config]="GET /api/engine/config"
  [arbitration-retention]="GET /api/arbitration"
  [trajectory]="pe:POST /api/push|pe:GET /api/sources|GET /api/engine/isre-history|GET /api/engine/osre-history"
  [pe-step-contract]="pe:POST /api/push"
  [reset-contract]="pe:POST /api/reset|pe:GET /api/sources|pe:POST /api/sources/bootstrap-from-machines"
  [escalation-dispatch]="pe:POST /api/push|pe:GET /api/metrics|pe:GET /api/dispatch/ledger"
  [arbiter]="GET /api/arbitration|pe:GET /api/sources/contention|pe:POST /api/sensors/probe"
  [metrics-parity]="pe:GET /api/metrics"
  [snapshots]="POST /api/runtime/snapshot|GET /api/runtime/snapshots|POST /api/runtime/restore|POST /api/runtime/snapshots/nearest"
  [kline-boundaries]="GET /api/klines|GET /api/klines/open|pe:GET /api/isre-composition"
  [mqtt-yuma]="pe:POST /api/mqtt/enable|pe:GET /api/mqtt/status|pe:POST /api/mqtt/disable"
)
# mqtt-yuma runs last: it leaves each PE holding the broker's sensors, which
# every instance then holds alike.
STAGES=(machine-set engine-process machine-output export engine-config arbitration-retention
        trajectory pe-step-contract reset-contract
        escalation-dispatch arbiter metrics-parity snapshots kline-boundaries mqtt-yuma)

# escalation-dispatch requires a RED escalation on the corpora that carry the
# escalation trio, as regression-test.sh does.
# A stage that cannot run here is skipped with its reason (SKIP), never run:
# a stage script that answers not-applicable exits 0 on both runs, which would
# read as `agrees`.
declare -A SKIP=()
EXPECT_ESCALATION=()
UNIVERSE_CORPUS=""
if [ -f "$CI_DIR/.universe-engine-selection" ]; then
  UNIVERSE_CORPUS="$(sed -n 's/^MACHINE_CORPUS=//p' "$CI_DIR/.universe-engine-selection" | tail -1)"
  # A manifest-backed corpus (regression, extension, ...) boots as
  # MACHINE_CORPUS=standard-deployment with the manifest naming the set
  # (regression-test.sh: config/<name>-corpus.txt, MACHINE_CORPUS_BOOT), so the
  # boot label alone reads a regression universe as standard-deployment. The
  # manifest's name is the corpus. By basename, not run-all-tests.sh's
  # booted_corpus_name: a regression run stamps the main checkout's
  # config/<name>-corpus.txt while CI_DIR is the run's worktree.
  _manifest="$(sed -n 's/^MACHINE_CORPUS_MANIFEST=//p' "$CI_DIR/.universe-engine-selection" | tail -1)"
  _manifest="$(basename "${_manifest:-none}")"
  case "$_manifest" in *-corpus.txt) UNIVERSE_CORPUS="${_manifest%-corpus.txt}" ;; esac
fi
case "$UNIVERSE_CORPUS" in
  regression|extension|full) EXPECT_ESCALATION=(--expect-escalation) ;;
  # The K-line boundaries are the corpus's, as regression-test.sh gates them.
  *) SKIP[kline-boundaries]="corpus '${UNIVERSE_CORPUS:-unknown}' is not a K-line corpus (regression, extension or full)" ;;
esac

# The broker is tested if it is there and skipped, with the reason, if it does
# not answer a TCP connect within 10s (regression-test.sh's rule).
MQTT_SKIP=""
case "$MQTT_BROKER_URL" in
  ""|none|off|skip) MQTT_SKIP="no broker (--mqtt-broker-url none)" ;;
  *) if ! why="$(python3 - "$MQTT_BROKER_URL" <<'PY'
import socket, sys, urllib.parse
url = sys.argv[1]
u = urllib.parse.urlparse(url if "://" in url else f"mqtt://{url}")
try:
    socket.create_connection((u.hostname, u.port or 1883), timeout=10).close()
except Exception as exc:
    print(f"{u.hostname}:{u.port or 1883}: {exc.__class__.__name__}: {exc}")
    sys.exit(1)
PY
)"; then MQTT_SKIP="broker $MQTT_BROKER_URL not responding within 10s ($why)"; fi ;;
esac
[ -z "$MQTT_SKIP" ] || SKIP[mqtt-yuma]="$MQTT_SKIP"

# mqtt_yuma <registry> <report>: test-mqtt-yuma.sh on every PE the instance data
# names, then disable every bridge it enabled and delete the mqtt: sensors it
# registered, so no bridge pushes into a later run and a later lane run starts
# its follower from the voters' state as it was (regression-test.sh mutes the
# bridges the same way). Fails if any PE fails.
mqtt_yuma() {
  local registry="$1" report="$2" failed=0 id url
  python3 "$LIB/mqtt_sensors.py" snapshot "$registry" "${report%.json}.before.json"
  while IFS='|' read -r id url; do
    if ! bash "$CI_DIR/scripts/test-mqtt-yuma.sh" --pe-url "$url" \
        --broker-url "$MQTT_BROKER_URL" --report-json "${report%.json}.$id.json"; then
      echo "FAIL mqtt-yuma: $id"; failed=1
    fi
  done < <(python3 -c 'import json,sys
for i in json.load(open(sys.argv[1]))["instances"]:
    if i.get("pe_url"): print(i["id"] + "|" + i["pe_url"])' "$registry")
  python3 "$LIB/mqtt_sensors.py" restore "$registry" "${report%.json}.before.json"
  return "$failed"
}

run_stage() {  # run_stage <stage> <registry> <report>
  local stage="$1" registry="$2" report="$3"
  case "$stage" in
    machine-set) python3 "$CI_DIR/scripts/regression-machine-set-parity.py" \
      --registry "$registry" --out "$report" ;;
    engine-process) python3 "$CI_DIR/scripts/regression-engine-process-parity.py" \
      --registry "$registry" --machines "$CORPUS" --universal-dimension "$WIDTH" --out "$report" ;;
    machine-output) python3 "$CI_DIR/scripts/regression-machine-output-parity.py" \
      --registry "$registry" --corpus "$CORPUS" --out "$report" ;;
    export) python3 "$CI_DIR/scripts/regression-export-parity.py" \
      --registry "$registry" --machines 24 --out "$report" ;;
    engine-config) python3 "$CI_DIR/scripts/regression-engine-config-parity.py" \
      --registry "$registry" --json "$report" --no-step ;;
    arbitration-retention) python3 "$CI_DIR/scripts/regression-arbitration-retention.py" \
      --registry "$registry" --out "$report" ;;
    # The three below run as regression-test.sh runs them: the corpus's own
    # interned stimulus, and reset-contract leaving the trajectory to its stage.
    trajectory) python3 "$CI_DIR/scripts/regression-trajectory-parity.py" \
      --registry "$registry" --out "$report" ;;
    pe-step-contract) python3 "$CI_DIR/scripts/regression-pe-step-contract.py" \
      --registry "$registry" --machines "$CORPUS" --out "$report" ;;
    reset-contract) python3 "$CI_DIR/scripts/regression-reset-contract.py" \
      --registry "$registry" --skip-trajectory --out "$report" ;;
    # The four below were run by hand beside the lane until 2026-11-01; each is
    # invoked as regression-test.sh invokes it.
    escalation-dispatch) python3 "$CI_DIR/scripts/regression-escalation-dispatch.py" \
      --registry "$registry" --out "$report" "${EXPECT_ESCALATION[@]}" ;;
    arbiter) python3 "$CI_DIR/scripts/regression-arbiter.py" \
      --registry "$registry" --contributions "$CI_DIR/config/arbiter-contributions.json" \
      --machines "$CI_DIR/../RealityEngine_Machines" --lane local --out "$report" ;;
    metrics-parity) RE_REGISTRY_URL="file://$registry" \
      bash "$CI_DIR/scripts/verify-metrics-parity.sh" ;;
    # The two below as regression-test.sh runs them, with the follower's own
    # repository beside the voters' for kline-boundaries' fresh-engine restart.
    # --corpus and --repo are for snapshots' Qdrant leg (#900): a fresh RE per
    # runtime, the follower's included, on the run's https Qdrant.
    snapshots) python3 "$CI_DIR/scripts/regression-snapshots.py" \
      --registry "$registry" --corpus "$CORPUS" \
      --repo "cpp=$CI_DIR/../RealityEngine_CPP" --repo "lsp=$CI_DIR/../RealityEngine_LSP" \
      --repo "scala=$CI_DIR/../RealityEngine_Scala" --repo "$RUNTIME=$F_REPO" \
      --out "$report" ;;
    kline-boundaries) python3 "$CI_DIR/scripts/regression-kline-boundaries.py" \
      --registry "$registry" --machines "$CI_DIR/../RealityEngine_Machines" \
      --corpus "$CORPUS" --corpus "$CI_DIR/../localAIStack/data/machines" \
      --repo "cpp=$CI_DIR/../RealityEngine_CPP" --repo "lsp=$CI_DIR/../RealityEngine_LSP" \
      --repo "scala=$CI_DIR/../RealityEngine_Scala" --repo "$RUNTIME=$F_REPO" \
      --out "$report" ;;
    mqtt-yuma) mqtt_yuma "$registry" "$report" ;;
  esac
}

declare -A VERDICT
for stage in "${STAGES[@]}"; do
  say "$stage"
  if [ -n "${SKIP[$stage]:-}" ]; then
    VERDICT[$stage]=not-compared
    echo "skipped: ${SKIP[$stage]}"
    continue
  fi
  unsupported=()
  IFS='|' read -r -a routes <<< "${ROUTES[$stage]}"
  for route in "${routes[@]}"; do
    base="$F_URL" layer=re
    case "$route" in pe:*) base="$F_PE_URL" layer=pe; route="${route#pe:}" ;; esac
    read -r method path <<< "$route"
    said="$(python3 "$LIB/followers.py" probe "$base" "$method" "$path" "$F_REPO" "$layer")" \
      || unavailable "the essential-route probe failed on $method $path"
    case "$said" in
      unsupported) unsupported+=("$method $path") ;;
      unrecorded) unavailable "$REPO_NAME's recorded surface has no $layer $method $path; re-record it" ;;
    esac
  done
  voters_exit=0
  run_stage "$stage" "$OUT/voters-registry.json" "$OUT/$stage.voters.json" \
    > "$OUT/$stage.voters.log" 2>&1 || voters_exit=$?
  joint_exit=0
  if [ "$voters_exit" -eq 0 ] && [ ${#unsupported[@]} -eq 0 ]; then
    # The voters ran this stage's history twice by now and the follower once;
    # a width a stage grew is brought level first (followers.py align-width).
    python3 "$LIB/followers.py" align-width "$OUT/voters-registry.json" "$F_URL" \
      > "$OUT/$stage.align.log" 2>&1 || echo "width: $(tail -1 "$OUT/$stage.align.log")"
    run_stage "$stage" "$OUT/joint-registry.json" "$OUT/$stage.joint.json" \
      > "$OUT/$stage.joint.log" 2>&1 || joint_exit=$?
  fi
  VERDICT[$stage]="$(python3 "$LIB/followers.py" verdict "$voters_exit" "$joint_exit" "${unsupported[@]}")"
  echo "voters: exit $voters_exit; $ID: ${VERDICT[$stage]}${unsupported:+ (${unsupported[*]})}"
  case "${VERDICT[$stage]}" in
    differs) grep -E 'FAIL|✗' "$OUT/$stage.joint.log" | head -5 || true ;;
    not-compared) grep -E 'FAIL|✗|QUORUM' "$OUT/$stage.voters.log" | head -3 || true ;;
  esac
done

# --- the result --------------------------------------------------------------
python3 - "$OUT/summary.json" "$UUID" "$CORPUS" "$WIDTH" "$ID" \
  "$(for s in "${STAGES[@]}"; do printf '%s=%s ' "$s" "${VERDICT[$s]}"; done)" <<'PY'
import json, sys
out, uuid, corpus, width, fid, pairs = sys.argv[1:]
stages = dict(p.split("=", 1) for p in pairs.split())
json.dump({"follower": fid, "instanceUuid": uuid, "corpus": corpus,
           "eventDimension": int(width), "stages": stages}, open(out, "w"), indent=2)
PY
say "$ID against the voters"
for stage in "${STAGES[@]}"; do printf '  %-21s %s\n' "$stage" "${VERDICT[$stage]}"; done
echo "reports: $OUT"

verdicts=" ${VERDICT[*]} "
if [[ "$verdicts" == *" differs "* ]]; then exit 1; fi
if [[ "$verdicts" != *" agrees "* ]]; then
  echo "follower-conformance: no stage compared $ID; this is not a pass" >&2
  exit 3
fi
exit 0
