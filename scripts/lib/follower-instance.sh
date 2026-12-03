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
        *) echo "follower_spec: a follower runtime is rust or go (got '$1')" >&2; return 2 ;;
    esac
}

follower_build() {
    local runtime="$1" repo="$2" ci_dir="$3"
    case "$runtime" in
        rust) (cd "$repo" && cargo build --release --quiet) ;;
        go)   # shellcheck source=go-toolchain.sh
              source "$ci_dir/scripts/lib/go-toolchain.sh"; go_build_engines "$repo" ;;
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

    local re_log="$FS_LOG_DIR/$FS_ID.log" pe_log="$FS_LOG_DIR/$FS_ID-pe.log"
    nohup env ${tls_env[@]+"${tls_env[@]}"} ${bind_env[@]+"${bind_env[@]}"} INSTANCE_ID="$FS_ID" INSTANCE_UUID="$FS_UUID" \
        INSTANCE_CLOCK_DIR="$clock_dir" INSTANCE_KLINE_DIR="$kline_dir" MACHINES_DIR="$FS_CORPUS" \
        VECTOR_DIMENSION="$FS_WIDTH" REALITY_ENGINE_PORT="$re_listen" \
        "$FS_REPO/$FOLLOWER_RE_BIN" > "$re_log" 2>&1 &
    FS_RE_PID=$!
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
        exec nohup env ${tls_env[@]+"${tls_env[@]}"} ${bind_env[@]+"${bind_env[@]}"} INSTANCE_ID="$FS_ID" PERCEPTION_ENGINE_PORT="$pe_listen" \
            RE_URL="$scheme://127.0.0.1:$FS_PORT" MACHINES_DIR="$FS_CORPUS" \
            INSTANCE_ISRE_DIR="$isre_dir" VECTOR_DIMENSION="$FS_WIDTH" \
            "$FS_REPO/$FOLLOWER_PE_BIN"
    ) > "$pe_log" 2>&1 &
    FS_PE_PID=$!
    [ "$pe_listen" = "$FS_PE_PORT" ] || _follower_front "$FS_PE_PORT" "$pe_listen" "$FS_LOG_DIR/$FS_ID-pe-front.log"
    FS_PE_URL="$scheme://$url_host:$FS_PE_PORT"
    _follower_wait "$FS_PE_PID" "$scheme://127.0.0.1:$FS_PE_PORT" || { _follower_fail "$FS_ID's PE did not start" "$pe_log"; return 1; }
    # Recorded for the transport probe: the hop behind a front.
    FS_RE_LISTEN="$re_listen"; FS_PE_LISTEN="$pe_listen"
    return 0
}
