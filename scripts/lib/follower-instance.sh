# shellcheck shell=bash disable=SC2034  # FOLLOWER_* and FS_* are the caller's outputs
# One follower instance (rust | go) built and started as an RE+PE pair: the
# single copy of the build and launch that the follower lane
# (scripts/follower-conformance.sh), the universe's --engines=…,rust:N,go:N and
# the launch hook (scripts/engine-instance.sh) all use (RealityEngine_CI#963).
# A follower never votes (docs/QUORUM_CONTRACT.md section 1); what this starts
# is registered, or not, by the caller.
#
# The caller sources lib/lane-tls.sh and, on a RE_TLS=on lane, has run
# lane_tls_init: the follower serves the lane's TLS with an instance
# certificate, as the voters do, and is never started in plaintext there.
#
#   follower_spec RUNTIME
#       FOLLOWER_REPO_NAME FOLLOWER_RE_BIN FOLLOWER_PE_BIN FOLLOWER_FRONTED
#       FOLLOWER_PE_BASE (the PE's fixed port; the RE's is one above)
#   follower_build RUNTIME REPO CI_DIR
#       build through CI (BUILD_CONTROL_CONTRACT.md)
#   follower_provenance RUNTIME CI_DIR
#       refuse a stale build (verify-build-provenance.py); RE_SKIP_PROVENANCE=1
#       skips the check, and the result then does not certify
#   follower_stop_pids PID...
#       TERM, then KILL whatever is left after 10 s
#   follower_start
#       in:  FS_ID FS_RUNTIME FS_REPO FS_CI_DIR FS_CORPUS FS_WIDTH FS_PORT
#            FS_PE_PORT FS_UUID FS_HOST FS_LOG_DIR, and optionally FS_PE_UUID
#            (the PE's own clock participant, CI#600) and FS_URL_HOST (the
#            host its URLs name; default FS_HOST)
#       out: FS_RE_PID FS_PE_PID FS_FRONT_PIDS FS_RE_URL FS_PE_URL
#       Returns 1, having stopped whatever it started, when either half does
#       not answer /api/health. Processes are detached (nohup), so a caller
#       that wants them gone on exit stops them itself.
#   follower_localai_slice ID RUNTIME RE_URL PE_URL UUID REGISTRY OUT_DIR [HOST]
#       bring a follower into localAIStack's slice as the voters hold it (#969)

follower_spec() {
    case "$1" in
        rust) FOLLOWER_REPO_NAME=RealityEngine_Rust
              FOLLOWER_RE_BIN=target/release/reality-engine
              FOLLOWER_PE_BIN=target/release/perception-engine
              FOLLOWER_PE_BASE=5800 FOLLOWER_FRONTED=false ;;
        # Go cannot restrict TLS 1.3 suites, so on the lane each listener stays
        # on loopback behind lib/tls_front.py, which serves the profile on the
        # public port (RealityEngine_GO#6; TRANSPORT_SECURITY.md, Go services).
        # Off the lane there is no front: it binds every interface itself
        # (RE_BIND_HOST, RealityEngine_GO; #968) and is published at the host.
        go)   FOLLOWER_REPO_NAME=RealityEngine_GO
              FOLLOWER_RE_BIN=bin/reality-engine
              FOLLOWER_PE_BIN=bin/perception-engine
              FOLLOWER_PE_BASE=5850 FOLLOWER_FRONTED=true ;;
        # Manager's TypeScript PE: PE-only follower since #839 (#842). Paired
        # with a disposable companion C++ RE so its PE pushes never collide with
        # a voter's RE.
        ts)   FOLLOWER_REPO_NAME=RealityEngine_Manager
              FOLLOWER_RE_BIN=""
              FOLLOWER_PE_BIN=perception-engine/backend/dist/server.js
              FOLLOWER_PE_BASE=3004 FOLLOWER_FRONTED=false ;;
        *) echo "follower_spec: a follower runtime is rust, go, or ts (got '$1')" >&2; return 2 ;;
    esac
}

follower_build() {
    local runtime="$1" repo="$2" ci_dir="$3"
    case "$runtime" in
        rust) (cd "$repo" && cargo build --release --quiet) ;;
        go)   # shellcheck source=go-toolchain.sh
              source "$ci_dir/scripts/lib/go-toolchain.sh"; go_build_engines "$repo" ;;
        ts)   (cd "$repo/perception-engine/backend" && { [ -d node_modules ] || npm ci --silent; } && npm run build >/dev/null) ;;
        *)    false ;;
    esac || { echo "follower_build: $runtime build failed in $repo" >&2; return 1; }
}

follower_provenance() {  # follower_provenance RUNTIME CI_DIR
    local runtime="$1" ci_dir="$2"
    if [ "${RE_SKIP_PROVENANCE:-}" = 1 ]; then
        echo "RE_SKIP_PROVENANCE=1: $runtime build provenance not checked; this result does not certify"
    else
        python3 "$ci_dir/scripts/verify-build-provenance.py" --repos "$runtime" || return 1
    fi
}

# follower_universe_corpus CI_DIR: the machine directory the running universe
# booted, from the .universe-engine-selection stamp startUniverse.sh writes.
# Prints it, or prints why not and returns 1. A universe started any other way
# (a release install) has no stamp, so the caller names the corpus instead.
follower_universe_corpus() {
    local stamp="$1/.universe-engine-selection" root
    [ -f "$stamp" ] || { echo "no .universe-engine-selection stamp; name the universe's corpus with --corpus"; return 1; }
    _stamp_field() { sed -n "s/^$1=//p" "$stamp" | tail -1; }
    if [ "$(_stamp_field POST_START_FULL_CORPUS)" = true ]; then root="$(_stamp_field FULL_MACHINES_DIR)"
    else root="$(_stamp_field MACHINE_CORPUS_ACTIVE_DIR)"; fi
    [ -n "$root" ] || { echo "the stamp names no corpus; pass --corpus"; return 1; }
    echo "$root/machines"
}

_follower_listening() {
    python3 -c 'import socket,sys; socket.create_connection(("127.0.0.1", int(sys.argv[1])), 2).close()' "$1" 2>/dev/null
}

_follower_free_port() {
    python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'
}

# _follower_wait PID URL: until URL/api/health answers, or PID exits (~300 s).
_follower_wait() {
    local pid="$1" url="$2" curl_cmd=(curl)
    if lane_tls_enabled; then
        curl_cmd=("$(lane_curl)" --tlsv1.3 --cacert "$LANE_TLS_CA" --cert "$LANE_TLS_HARNESS_CERT" --key "$LANE_TLS_HARNESS_KEY")
    fi
    local _
    for _ in $(seq 1 600); do
        kill -0 "$pid" 2>/dev/null || return 1
        "${curl_cmd[@]}" -sf --max-time 2 -o /dev/null "$url/api/health" && return 0
        sleep 0.5
    done
    return 1
}

follower_stop_pids() {  # follower_stop_pids PID...: TERM, then KILL what is left after 10 s
    local p alive _
    [ $# -gt 0 ] || return 0
    kill "$@" 2>/dev/null || true
    for _ in $(seq 1 20); do
        alive=false
        for p in "$@"; do kill -0 "$p" 2>/dev/null && alive=true; done
        $alive || return 0
        sleep 0.5
    done
    kill -9 "$@" 2>/dev/null || true
}

follower_start() {
    FS_RE_PID=""; FS_PE_PID=""; FS_FRONT_PIDS=(); FS_RE_URL=""; FS_PE_URL=""
    follower_spec "$FS_RUNTIME" || return 2
    local lib="$FS_CI_DIR/scripts/lib" scheme=http url_host="${FS_URL_HOST:-$FS_HOST}"
    lane_tls_enabled && scheme=https
    local port
    for port in "$FS_PORT" "$FS_PE_PORT"; do
        if _follower_listening "$port"; then
            echo "follower_start: $FS_ID: port $port is already serving" >&2; return 1
        fi
    done
    local clock_dir kline_dir isre_dir
    clock_dir="$(python3 "$lib/instance_uuids.py" clock-dir)"
    # Its ACS signing key and the per-call policy it votes by (SURFACE_SPEC
    # 1.7.0, RealityEngine_CI#1175).
    local acs_key_file acs_policy="${RE_ACS_POLICY_PATH:-$FS_CI_DIR/config/acs-mcp-policy.json}"
    acs_key_file="$(python3 "$lib/acs_keys.py" ensure "$FS_UUID")" || { echo "follower_start: $FS_ID: ACS key failed" >&2; return 1; }
    # The K-line and ISRE composition store parents (#603), beside the clock.
    kline_dir="$(dirname "$clock_dir")/klines"; isre_dir="$(dirname "$clock_dir")/isre"
    mkdir -p "$kline_dir" "$isre_dir" "$FS_LOG_DIR"

    local tls_env=()
    if lane_tls_enabled; then
        lane_tls_issue_instance "$FS_ID" "$FS_UUID" "$FS_HOST" || {
            echo "follower_start: $FS_ID's certificate could not be issued" >&2; return 1; }
        tls_env=(RE_TLS_CERT="$INST_TLS_CERT" RE_TLS_KEY="$INST_TLS_KEY" RE_TLS_CA="$INST_TLS_CA" RE_TLS_CRL="$INST_TLS_CRL")
    fi
    # A fronted follower listens on loopback ports of its own; its front takes
    # the public one. Off the lane there is no front and it listens where asked.
    local re_listen="$FS_PORT" pe_listen="$FS_PE_PORT" bind_env=()
    if lane_tls_enabled && [ "$FOLLOWER_FRONTED" = true ]; then
        re_listen="$(_follower_free_port)"; pe_listen="$(_follower_free_port)"
    elif [ "$FOLLOWER_FRONTED" = true ]; then
        # A fronted runtime binds loopback by default. With no front off the
        # lane it binds every interface, as rust-1 does, so localAI's
        # containers reach it at the host address (#968). Go refuses a
        # non-loopback bind with lane TLS on, so this never applies there.
        bind_env=(RE_BIND_HOST=0.0.0.0)
    fi
    _follower_front() {  # PUBLIC UPSTREAM LOG
        # The front serves every interface, as rust-1 does: localAI's containers
        # reach the follower at the host IP, which its certificate names (#892).
        nohup env ${tls_env[@]+"${tls_env[@]}"} python3 "$lib/tls_front.py" \
            --listen "0.0.0.0:$1" --upstream "127.0.0.1:$2" > "$3" 2>&1 &
        FS_FRONT_PIDS+=("$!")
    }
    _follower_fail() {
        echo "follower_start: $1; see $2" >&2
        tail -5 "$2" >&2 2>/dev/null || true
        follower_stop_pids ${FS_PE_PID:+"$FS_PE_PID"} ${FS_RE_PID:+"$FS_RE_PID"} ${FS_FRONT_PIDS[@]+"${FS_FRONT_PIDS[@]}"}
        return 1
    }

    # Outbound too (RealityEngine_GO#76): a fronted runtime on the lane reaches
    # its peers through an egress relay on loopback, which opens the TLS at the
    # profile with the instance's certificate. Its RE and PE share it.
    if lane_tls_enabled && [ "$FOLLOWER_FRONTED" = true ]; then
        local egress_port; egress_port="$(_follower_free_port)"
        nohup env ${tls_env[@]+"${tls_env[@]}"} python3 "$lib/tls_front.py" --egress \
            --listen "127.0.0.1:$egress_port" > "$FS_LOG_DIR/$FS_ID-egress.log" 2>&1 &
        FS_FRONT_PIDS+=("$!")
        tls_env+=(RE_TLS_EGRESS="127.0.0.1:$egress_port")
    fi

    local re_log="$FS_LOG_DIR/$FS_ID.log" pe_log="$FS_LOG_DIR/$FS_ID-pe.log"
    local ts_ws_root=""
    if [ "$FS_RUNTIME" = ts ]; then
        ts_ws_root="$(dirname "$FS_CI_DIR")"
        [ -d "$ts_ws_root/RealityEngine_CPP" ] || ts_ws_root="$(dirname "$FS_REPO")"
        if [ ! -d "$ts_ws_root/RealityEngine_CPP" ]; then
            local common_dir
            common_dir="$(git -C "$FS_CI_DIR" rev-parse --git-common-dir 2>/dev/null || true)"
            case "$common_dir" in
                /*) ts_ws_root="$(cd "$common_dir/../.." 2>/dev/null && pwd || true)" ;;
                ?*) ts_ws_root="$(cd "$FS_CI_DIR/$common_dir/../.." 2>/dev/null && pwd || true)" ;;
            esac
        fi
        local cpp_re="$ts_ws_root/RealityEngine_CPP/bin/reality_engine_server"
        [ -x "$cpp_re" ] || { echo "follower_start: companion C++ RE not built at $cpp_re" >&2; return 1; }
        nohup env ${tls_env[@]+"${tls_env[@]}"} INSTANCE_ID="$FS_ID" INSTANCE_UUID="$FS_UUID" \
            INSTANCE_CLOCK_DIR="$clock_dir" INSTANCE_KLINE_DIR="$kline_dir" \
            INSTANCE_ACS_KEY_FILE="$acs_key_file" RE_ACS_POLICY_PATH="$acs_policy" \
            RE_LOAD_MACHINES=1 ARBITRATION_REGISTRY="$ts_ws_root/RealityEngine_Machines/domains/arbitration-registry.json" \
            "$cpp_re" "$re_listen" "$FS_CORPUS" "$FS_WIDTH" > "$re_log" 2>&1 &
        FS_RE_PID=$!
    else
        nohup env ${tls_env[@]+"${tls_env[@]}"} ${bind_env[@]+"${bind_env[@]}"} INSTANCE_ID="$FS_ID" INSTANCE_UUID="$FS_UUID" \
            INSTANCE_CLOCK_DIR="$clock_dir" INSTANCE_KLINE_DIR="$kline_dir" MACHINES_DIR="$FS_CORPUS" \
            INSTANCE_ACS_KEY_FILE="$acs_key_file" RE_ACS_POLICY_PATH="$acs_policy" \
            VECTOR_DIMENSION="$FS_WIDTH" REALITY_ENGINE_PORT="$re_listen" \
            "$FS_REPO/$FOLLOWER_RE_BIN" > "$re_log" 2>&1 &
        FS_RE_PID=$!
    fi
    [ "$re_listen" = "$FS_PORT" ] || _follower_front "$FS_PORT" "$re_listen" "$FS_LOG_DIR/$FS_ID-front.log"
    FS_RE_URL="$scheme://$url_host:$FS_PORT"
    _follower_wait "$FS_RE_PID" "$scheme://127.0.0.1:$FS_PORT" || { _follower_fail "$FS_ID did not start" "$re_log"; return 1; }

    # Its PE, driving its RE. It interns the RE's machines as it boots, so it
    # is started once the RE answers. It gets the environment startUniverse.sh
    # gives the voters' PEs (lib/pe-env.sh): trigger dispatch, the integrations
    # configuration, ACP/OpenClaw, the HealthKit token when the universe has
    # one, localAI, and an MQTT client id of its own.
    # shellcheck source=pe-env.sh
    source "$lib/pe-env.sh"
    # shellcheck source=healthkit-token.sh
    source "$lib/healthkit-token.sh"
    local hk_token
    hk_token="$(healthkit_token_read "$FS_CI_DIR" 2>/dev/null || true)"
    if [ "$FS_RUNTIME" = ts ]; then
        local ts_data="$FS_LOG_DIR/$FS_ID-data"
        mkdir -p "$ts_data"
        (
            pe_env_defaults "$FS_CI_DIR/config/integrations.json"
            [ -n "$hk_token" ] && export HEALTHKIT_BRIDGE_TOKEN="$hk_token"
            export LOCAL_AI_API_URL="${LOCAL_AI_API_URL:-$scheme://localhost:4000}"
            export LOCAL_AI_MACHINES_DIR="${LOCAL_AI_MACHINES_DIR:-$ts_ws_root/localAIStack/data/machines}"
            export MQTT_CLIENT_ID; MQTT_CLIENT_ID="$(mqtt_client_id "$FS_ID" "$FS_UUID")"
            export MQTT_BROKER_HOST=""
            export MQTT_BROKER_URL=""
            export ARBITRATION_REGISTRY="$ts_ws_root/RealityEngine_Machines/domains/arbitration-registry.json"
            export PE_SOURCE_BOOTSTRAP="off"
            if [ -n "${FS_PE_UUID:-}" ]; then
                export PE_INSTANCE_UUID="$FS_PE_UUID" INSTANCE_CLOCK_DIR="$clock_dir"
            fi
            if [ -n "${FS_REGISTRY_URL:-}" ]; then
                export RE_REGISTRY_URL="$FS_REGISTRY_URL"
            fi
            exec nohup env ${tls_env[@]+"${tls_env[@]}"} INSTANCE_ID="$FS_ID" \
                PORT="$pe_listen" HOST="0.0.0.0" \
                REALITY_ENGINE_URL="$scheme://127.0.0.1:$FS_PORT" \
                DATA_PATH="$ts_data" VECTOR_DIMENSION="$FS_WIDTH" \
                INSTANCE_ISRE_DIR="$isre_dir" \
                node "$FS_REPO/$FOLLOWER_PE_BIN"
        ) > "$pe_log" 2>&1 &
        FS_PE_PID=$!
    else
        (
            pe_env_defaults "$FS_CI_DIR/config/integrations.json"
            [ -n "$hk_token" ] && export HEALTHKIT_BRIDGE_TOKEN="$hk_token"
            export LOCAL_AI_API_URL="${LOCAL_AI_API_URL:-$scheme://localhost:4000}"
            export LOCAL_AI_MACHINES_DIR="${LOCAL_AI_MACHINES_DIR:-$FS_CI_DIR/../localAIStack/data/machines}"
            export MQTT_CLIENT_ID; MQTT_CLIENT_ID="$(mqtt_client_id "$FS_ID" "$FS_UUID")"
            export MQTT_BROKER_HOST=""
            # The PE's own clock participant (CI#600) when the caller allocated one.
            if [ -n "${FS_PE_UUID:-}" ]; then
                export PE_INSTANCE_UUID="$FS_PE_UUID" INSTANCE_CLOCK_DIR="$clock_dir"
            fi
            if [ -n "${FS_REGISTRY_URL:-}" ]; then
                export RE_REGISTRY_URL="$FS_REGISTRY_URL"
            fi
            exec nohup env ${tls_env[@]+"${tls_env[@]}"} ${bind_env[@]+"${bind_env[@]}"} INSTANCE_ID="$FS_ID" PERCEPTION_ENGINE_PORT="$pe_listen" \
                RE_URL="$scheme://127.0.0.1:$FS_PORT" MACHINES_DIR="$FS_CORPUS" \
                INSTANCE_ISRE_DIR="$isre_dir" VECTOR_DIMENSION="$FS_WIDTH" \
                "$FS_REPO/$FOLLOWER_PE_BIN"
        ) > "$pe_log" 2>&1 &
        FS_PE_PID=$!
    fi
    [ "$pe_listen" = "$FS_PE_PORT" ] || _follower_front "$FS_PE_PORT" "$pe_listen" "$FS_LOG_DIR/$FS_ID-pe-front.log"
    FS_PE_URL="$scheme://$url_host:$FS_PE_PORT"
    _follower_wait "$FS_PE_PID" "$scheme://127.0.0.1:$FS_PE_PORT" || { _follower_fail "$FS_ID's PE did not start" "$pe_log"; return 1; }
    if [ "$FS_RUNTIME" = ts ]; then
        local curl_boot=(curl)
        if lane_tls_enabled; then
            curl_boot=("$(lane_curl)" --tlsv1.3 --cacert "$LANE_TLS_CA" --cert "$LANE_TLS_HARNESS_CERT" --key "$LANE_TLS_HARNESS_KEY")
        fi
        "${curl_boot[@]}" -sf --max-time 60 -X POST -H 'Content-Type: application/json' -d '{}' \
            "$scheme://127.0.0.1:$FS_PE_PORT/api/sources/bootstrap-from-machines" >/dev/null \
            || { _follower_fail "$FS_ID's PE source bootstrap failed" "$pe_log"; return 1; }
    fi
    # Recorded for the transport probe: the hop behind a front.
    FS_RE_LISTEN="$re_listen"; FS_PE_LISTEN="$pe_listen"
    return 0
}

# follower_localai_slice ID RUNTIME RE_URL PE_URL UUID REGISTRY OUT_DIR [HOST]
#   Brings a follower into localAIStack's slice (`localai/*` machines and
#   sensors) as the voters hold it (#969). localAIStack declares its slice in
#   every engine its instance registry names, once, from its API's startup
#   hooks. A follower that joins later (the follower lane, the launch hook
#   engine-instance.sh add) is in no registry localAI read, so without this it
#   lacks the slice and every comparison reports that stimulus as an engine
#   difference. This runs the same hooks, in the same order, inside the localAI
#   API container ($LOCALAI_CONTAINER, default localai_api), against an
#   instance registry naming the follower alone; then aligns the follower PE's
#   localai/* sources with the voters' (REGISTRY lists them). Reports land in
#   OUT_DIR. HOST is the address localAI's containers reach the follower at on
#   the lane, the host IP its certificate names (default: RE_URL's host; the
#   follower lane publishes its URLs at 127.0.0.1, which a container cannot
#   reach). The caller exports PYTHONPATH to scripts/lib (re_tls) and, on a
#   RE_TLS=on lane, has run lane_tls_init.
#   Returns 0 when the follower's slice equals a voter's, 1 when it differs or
#   a step failed, 2 when no localAI container runs (no slice to bring).
follower_localai_slice() {
    local id="$1" runtime="$2" re_url="$3" pe_url="$4" uuid="$5" registry="$6" out="$7" host="${8:-}"
    local container="${LOCALAI_CONTAINER:-localai_api}" rc=0
    if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$container"; then
        echo "  no $container container; $id holds no localai/* slice" >&2
        return 2
    fi
    mkdir -p "$out"
    echo "  registering localAIStack's machines and sensors in $id" >&2
    python3 - "$out/localai-follower-registry.json" "$re_url" "$pe_url" "$uuid" "$id" "$runtime" "$host" <<'PY' || return 1
import json, sys, urllib.parse
dst, re_url, pe_url, uuid, fid, runtime, host_ip = sys.argv[1:]
re, pe = urllib.parse.urlsplit(re_url), urllib.parse.urlsplit(pe_url)
port, pe_port, scheme = re.port, pe.port, re.scheme
# On the lane localAI verifies the follower by name: its certificate names the
# host IP. Off the lane the container reaches the host directly.
host = f"{scheme}://{host_ip or re.hostname}" if scheme == "https" else f"{scheme}://host.docker.internal"
json.dump({"instances": [{"id": fid, "runtime": runtime, "role": "follower",
                          "re_url": f"{host}:{port}", "pe_url": f"{host}:{pe_port}",
                          "instance_uuid": uuid, "status": "running"}]},
          open(dst, "w"))
PY
    docker cp "$out/localai-follower-registry.json" "$container:/tmp/$id-follower-registry.json" >/dev/null || return 1
    # main.py's lifespan sequence (localAIStack services/api/main.py).
    # LOCALAI_INSTANCE_UUID is cleared for this process only. Since localAIStack#140
    # localAI is a clock participant that holds an exclusive lock on <uuid>.lock
    # for the life of its API process, so a second process with the same UUID is
    # refused at every write ("lock is held by another live process") and the
    # follower got no localai/* slice. Cleared, the process mints a clock of its
    # own, not persisted. The slice's writes then carry that participant, not the
    # universe localAI's, which no follower stage measures yet (clock-causality
    # is voters-only).
    if ! docker exec -w /app -e "RE_REGISTRY_URL=file:///tmp/$id-follower-registry.json" \
        -e LOCALAI_INSTANCE_UUID= \
        "$container" python -c '
import json
from core import reality_bridge as r
steps = {"sensors": r.register_sensors(), "rag_machine": r.import_machine_if_missing(),
         "session_machines": r.import_session_machines(), "health_machine": r.import_health_machines(),
         "carekit_machine": r.import_carekit_machine(), "domain_machines": r.import_domain_machines(),
         "topology": r.bind_graph_topology()}
print(json.dumps(steps))
  ' > "$out/localai-slice.json" 2> "$out/localai-slice.log"; then
      echo "follower_localai_slice: the localAI registration failed; see $out/localai-slice.log" >&2
      rc=1
    fi
    # The machines arrived after the follower's PE interned at boot. Whether the voters
    # interned them depends on the universe's history, not on a rule: a fresh
    # universe's PE bootstrap runs before localAI registers them, while a later
    # bootstrap (the visualizer's Load Machines does one) interns them too. So
    # the follower follows what the voters hold: it interns them only when a voter holds
    # localai/* test sources.
    if python3 - "$registry" <<'PY'
import json, sys, urllib.request
import re_tls; re_tls.install_lane_opener()
voter = next(i for i in json.load(open(sys.argv[1]))["instances"] if i.get("role") != "follower")
sources = json.load(urllib.request.urlopen(voter["pe_url"] + "/api/sources", timeout=30))["sources"]
sys.exit(0 if any(s.get("type") == "test" and str(s.get("name", "")).startswith("localai/")
                  for s in sources) else 1)
PY
    then
      if ! python3 - "$pe_url" > "$out/localai-bootstrap.json" <<'PY'
import sys, urllib.request
import re_tls; re_tls.install_lane_opener()
req = urllib.request.Request(sys.argv[1] + "/api/sources/bootstrap-from-machines", data=b"{}",
                             headers={"Content-Type": "application/json"}, method="POST")
sys.stdout.write(urllib.request.urlopen(req, timeout=120).read().decode())
PY
      then
        echo "follower_localai_slice: $id's PE bootstrap failed" >&2; rc=1
      fi
    fi
    # The bootstrap interns every localAI machine; the voters hold only what their
    # history interned (27 of rust-1's 43 localai/* sources on 20261104T232450Z,
    # where trajectory then differed at cell 7452, agent_activity_classifier's
    # input, on that stimulus alone). So the follower drops each localai/* source
    # the voters do not hold. One the voters hold and the follower lacks cannot be
    # copied (no route creates a test source with its interned sequence) and is named.
    python3 - "$registry" "$pe_url" "$out/localai-reconcile.json" "$id" <<'PY' ||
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
      { echo "follower_localai_slice: aligning $id's localai/* sources with the voters failed" >&2; rc=1; }
    python3 - "$registry" "$re_url" "$pe_url" "$out/localai-slice.json" "$id" <<'PY' || rc=1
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
sys.exit(0 if theirs == ours else 1)
PY
    return "$rc"
}
