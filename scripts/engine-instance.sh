#!/usr/bin/env bash
# engine-instance.sh: start or stop one Rust or Go instance in the running
# universe and keep the published instance registry current (RealityEngine_CI#963).
#
# The launch hook. RealityEngine_Manager's Visualizer Settings call it to add a
# Rust or Go engine (RealityEngine_Manager#390), and startUniverse.sh calls it
# for --engines=…,rust:N,go:N. Manager builds and spawns nothing itself: the
# build stays CI-controlled (docs/BUILD_CONTROL_CONTRACT.md), and the instance
# is built and started by lib/follower-instance.sh, the same code the follower
# lane (follower-conformance.sh) uses.
#
# Rust and Go are voters (owner, 2026-12-09, #839; docs/QUORUM_CONTRACT.md
# section 1): an instance this hook starts is registered without a role, so
# every comparison counts it and the quorum is N-of-N over all of them. A
# runtime outside lib/voting_set.sh would be registered with "role":
# "follower" and dropped by every comparison (lib/followers.py); none is today.
# C++, LSP and Scala are started and stopped with their universe
# (startUniverse.sh --engines, stopUniverse.sh); this hook does not touch them.
#
# Usage:
#   scripts/engine-instance.sh add <rust|go> [--id ID] [--corpus DIR]
#       [--width N] [--no-build] [--json]
#   scripts/engine-instance.sh remove <id> [--purge-klines] [--json]
#
#   add     builds the runtime through CI, checks its provenance, starts it as
#           an RE+PE pair on the universe's corpus and width, and registers it.
#           ID defaults to the next free <runtime>-N. Ports follow the
#           universe's allocation: free ports under --free-ports, otherwise the
#           runtime's template (rust 5800/5801, go 5850/5851, +100 per index).
#   remove  stops a Rust or Go instance this hook or --engines started, removes it from
#           the instance registry. Its K-line store is kept (owner, 2026-12-29,
#           RealityEngine_CI#1215); --purge-klines removes it. --keep-klines,
#           the default now, is still accepted.
#   --json  prints one JSON object on stdout, {"ok": true, "instance": {...}} or
#           {"ok": false, "error": "..."}, for a caller such as Manager. The
#           progress lines go to stderr either way.
#
# The universe is read, never assumed: the instance registry file it serves
# (scripts/registry.sh), its host, its TLS lane (RE_TLS, else the voters' URL
# scheme), its allocation mode and its corpus (.universe-engine-selection).
#
# Exit status: 0 done; 1 failed (nothing is left running or registered);
# 2 usage; 3 no universe to add to.
set -euo pipefail
if [ "${BASH_VERSINFO[0]}" -lt 4 ]; then
    echo "engine-instance.sh needs bash 4+ (Homebrew's /opt/homebrew/bin/bash on a Mac)" >&2
    exit 2
fi

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIB="$CI_DIR/scripts/lib"
export PYTHONPATH="$LIB${PYTHONPATH:+:$PYTHONPATH}"

ACTION="${1:-}"; shift || true
TARGET="${1:-}"; shift || true
ID="" CORPUS="" WIDTH="" BUILD=true JSON=false KEEP_KLINES=true
while [ $# -gt 0 ]; do
    case "$1" in
        --id) ID="$2"; shift 2 ;;
        --corpus) CORPUS="$2"; shift 2 ;;
        --width) WIDTH="$2"; shift 2 ;;
        --no-build) BUILD=false; shift ;;
        --keep-klines) KEEP_KLINES=true; shift ;;
        --purge-klines) KEEP_KLINES=false; shift ;;
        --json) JSON=true; shift ;;
        -h|--help) sed -n '2,40p' "${BASH_SOURCE[0]}"; exit 0 ;;
        *) echo "engine-instance.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done

# Progress to stderr; the result to stdout.
say() { printf '%s\n' "$*" >&2; }
finish() {  # finish STATUS MESSAGE [INSTANCE-JSON]
    local status="$1" message="$2" instance="${3:-null}"
    if $JSON; then
        python3 -c 'import json,sys
ok = sys.argv[1] == "0"
out = {"ok": ok}
if ok: out["instance"] = json.loads(sys.argv[3]); out["message"] = sys.argv[2]
else: out["error"] = sys.argv[2]
print(json.dumps(out))' "$status" "$message" "$instance"
    elif [ "$status" = 0 ]; then
        echo "$message"
    else
        echo "engine-instance.sh: $message" >&2
    fi
    exit "$status"
}

case "$ACTION" in
    add)    case "$TARGET" in rust|go) ;; cpp|lsp|scala) finish 2 "$TARGET is started with its universe (startUniverse.sh --engines), not by this hook" ;;
                *) finish 2 "add takes rust or go (got '${TARGET}')" ;; esac ;;
    remove) [ -n "$TARGET" ] || finish 2 "remove takes an instance id" ;;
    *)      finish 2 "usage: engine-instance.sh add <rust|go> [...] | remove <id> [...]" ;;
esac

# shellcheck source=registry.sh
source "$CI_DIR/scripts/registry.sh"
# shellcheck source=allocate-ports.sh
source "$CI_DIR/scripts/allocate-ports.sh"
# shellcheck source=lib/lane-tls.sh
source "$LIB/lane-tls.sh"
# shellcheck source=lib/follower-instance.sh
source "$LIB/follower-instance.sh"
# shellcheck source=lib/voting_set.sh
source "$LIB/voting_set.sh"

[ -f "$REGISTRY_FILE" ] || finish 3 "no instance registry at $REGISTRY_FILE; start a universe first"

# One add or remove at a time: each reads the instance registry, picks an id or
# ports, and writes it back.
LOCK_DIR="${REGISTRY_FILE%/*}/.engine-instance.lock"
for _ in $(seq 1 120); do
    if mkdir "$LOCK_DIR" 2>/dev/null; then
        echo $$ > "$LOCK_DIR/pid"
        break
    fi
    holder="$(cat "$LOCK_DIR/pid" 2>/dev/null || true)"
    if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then
        rm -rf "$LOCK_DIR"; continue
    fi
    sleep 1
done
[ -f "$LOCK_DIR/pid" ] && [ "$(cat "$LOCK_DIR/pid")" = $$ ] || finish 1 "another engine-instance.sh is still running (lock $LOCK_DIR)"
STARTED_PIDS=()
cleanup() {
    [ "${#STARTED_PIDS[@]}" -eq 0 ] || follower_stop_pids "${STARTED_PIDS[@]}"
    rm -rf "$LOCK_DIR"
}
trap cleanup EXIT

field() {  # field KEY: a top-level field of the instance registry
    python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")' "$REGISTRY_FILE" "$1"
}

# --- remove -------------------------------------------------------------------
if [ "$ACTION" = remove ]; then
    entry="$(registry_get "$TARGET")" || finish 1 "$TARGET is not in the instance registry"
    read -r runtime uuid pids <<< "$(python3 -c 'import json,sys
e = json.loads(sys.argv[1])
pids = [e.get("pid_pe"), e.get("pid_re")] + list(e.get("pid_fronts") or [])
print(e.get("runtime") or "-", e.get("instance_uuid") or "-", ",".join(str(p) for p in pids if p))' "$entry")"
    # This hook removes what it starts: Rust and Go. C++, LSP and Scala are
    # stopped with their universe (stopUniverse.sh).
    case "$runtime" in rust|go) ;; *) finish 1 "$TARGET ($runtime) is stopped with its universe (stopUniverse.sh), not by this hook" ;; esac
    say "stopping $TARGET"
    IFS=',' read -ra kill_pids <<< "$pids"
    follower_stop_pids ${kill_pids[@]+"${kill_pids[@]}"}
    registry_remove "$TARGET"
    msg="stopped $TARGET and removed it from the instance registry"
    if ! $KEEP_KLINES && [ "$uuid" != - ]; then
        purged="$(python3 "$LIB/instance_uuids.py" purge-kline "$uuid" 2>&1)" || purged="purge failed: $purged"
        case "$purged" in
            removed*) msg="$msg; its K-line store was removed (--purge-klines)" ;;
            kept*)    msg="$msg; its K-line store is still locked and was kept" ;;
            "")       msg="$msg; it had no K-line store" ;;
            *)        msg="$msg; K-line store: $purged" ;;
        esac
    fi
    finish 0 "$msg" "$entry"
fi

# --- add ----------------------------------------------------------------------
RUNTIME="$TARGET"
follower_spec "$RUNTIME"
F_REPO="$CI_DIR/../$FOLLOWER_REPO_NAME"
[ -d "$F_REPO" ] || finish 1 "no $FOLLOWER_REPO_NAME checkout at $F_REPO"
F_REPO="$(cd "$F_REPO" && pwd)"

read -r VOTER_URL VOTER_SCHEME <<< "$(python3 -c 'import json,sys,urllib.parse
v = [i for i in json.load(open(sys.argv[1])).get("instances", []) if i.get("role") != "follower" and i.get("re_url")]
print(v[0]["re_url"].rstrip("/"), urllib.parse.urlsplit(v[0]["re_url"]).scheme) if v else print("- -")' "$REGISTRY_FILE")"
# The universe's width and lane are read from an instance already running.
[ "$VOTER_URL" != - ] || finish 3 "the instance registry lists no running engine to take the universe's width and lane from"
HOST_IP="$(field host)"; HOST_IP="${HOST_IP:-127.0.0.1}"

# The lane: RE_TLS when the caller set it, else what the voters serve.
if [ -z "${RE_TLS:-}" ]; then
    RE_TLS=off; [ "$VOTER_SCHEME" = https ] && RE_TLS=on
fi
export RE_TLS
lane_tls_init native || finish 1 "RE_TLS=on but the native lane PKI is unusable (scripts/lib/re_pki.py)"
# The allocation: what the caller set, else what the universe recorded.
if [ -z "${RE_FREE_PORTS:-}" ]; then
    RE_FREE_PORTS="$(python3 -c 'import json,sys; print("true" if (json.load(open(sys.argv[1])).get("allocation") or {}).get("mode") == "free" else "false")' "$REGISTRY_FILE")"
fi
export RE_FREE_PORTS

if [ -z "$CORPUS" ] && ! CORPUS="$(follower_universe_corpus "$CI_DIR")"; then
    finish 1 "$CORPUS"
fi
[ -d "$CORPUS" ] || finish 1 "corpus directory $CORPUS does not exist"
if [ -z "$WIDTH" ]; then
    WIDTH="$(lane_curl_get "$VOTER_URL/api/config" -sf --max-time 10 2>/dev/null |
        python3 -c 'import json,sys; print(json.load(sys.stdin).get("eventDimension",""))' 2>/dev/null || true)"
    [ -n "$WIDTH" ] || finish 1 "no voter reported eventDimension on GET /api/config; pass --width"
fi

# The id: the next <runtime>-N no instance holds.
if [ -z "$ID" ]; then
    n=1
    while registry_get "$RUNTIME-$n" >/dev/null 2>&1; do n=$((n + 1)); done
    ID="$RUNTIME-$n"
elif registry_get "$ID" >/dev/null 2>&1; then
    finish 1 "$ID is already in the instance registry"
fi
case "$ID" in "$RUNTIME"-[1-9]*) INDEX="${ID##*-}" ;; *) finish 2 "an id is <runtime>-<n> (got '$ID')" ;; esac

if $BUILD; then
    say "build: $F_REPO"
    follower_build "$RUNTIME" "$F_REPO" "$CI_DIR" >&2 || finish 1 "$ID: the $RUNTIME build failed"
fi
follower_provenance "$RUNTIME" "$CI_DIR" >&2 || finish 1 "$ID: the $RUNTIME build is not from its source (provenance); rebuild it"

ports="$(allocate_ports "$RUNTIME" "$INDEX" 2>&1)" || finish 1 "$ID: no ports: $ports"
read -r RE_PORT PE_PORT <<< "$ports"
UUID="$(python3 "$LIB/instance_uuids.py" allocate native "$ID" $$)" || finish 1 "$ID: instance UUID allocation failed"
PE_UUID="$(python3 "$LIB/instance_uuids.py" allocate native "$ID/pe" $$)" || finish 1 "$ID: PE UUID allocation failed"

say "start $ID (RE :$RE_PORT, PE :$PE_PORT), corpus $CORPUS, eventDimension $WIDTH, RE_TLS=$RE_TLS"
# shellcheck disable=SC2034  # follower_start reads them
{
    FS_ID="$ID" FS_RUNTIME="$RUNTIME" FS_REPO="$F_REPO" FS_CI_DIR="$CI_DIR" FS_CORPUS="$CORPUS"
    FS_WIDTH="$WIDTH" FS_PORT="$RE_PORT" FS_PE_PORT="$PE_PORT" FS_UUID="$UUID" FS_PE_UUID="$PE_UUID"
    FS_HOST="$HOST_IP" FS_URL_HOST="$HOST_IP" FS_LOG_DIR="${RE_FOLLOWER_LOG_DIR:-/tmp}"
}
follower_start >&2 || finish 1 "$ID did not start; see ${FS_LOG_DIR}/$ID.log and $ID-pe.log"
STARTED_PIDS=("$FS_PE_PID" "$FS_RE_PID" ${FS_FRONT_PIDS[@]+"${FS_FRONT_PIDS[@]}"})

# A voter is registered without a role; anything else as a follower.
ROLE=follower; ROLE_WORD="a follower"
if is_voting_runtime "$RUNTIME"; then ROLE=""; ROLE_WORD="a voter"; fi
registry_add "$ID" "$RUNTIME" "$FS_RE_URL" "$FS_PE_URL" "$FS_RE_PID" "$FS_PE_PID" "$UUID" "$ROLE" "$PE_UUID" >&2 ||
    finish 1 "$ID: not registered (see above)"
fronts="[$(IFS=,; echo "${FS_FRONT_PIDS[*]-}")]"
registry_set_field "$ID" pid_fronts "$fronts" || finish 1 "$ID: its front pids could not be recorded"
# Registered: from here the instance is the universe's, and stopUniverse.sh or
# `remove` stops it.
STARTED_PIDS=()
registry_set_allocation "$([ "$RE_FREE_PORTS" = true ] && echo free || echo deterministic)" 100 || true

# localAI's slice (#969): localAIStack declared its machines and sensors in the
# engines its instance registry listed when its API started. This instance
# joined after, so it is brought into the slice as the voters hold it. The
# instance stays registered either way; the result is in the message.
SLICE_DIR="${RE_FOLLOWER_LOG_DIR:-/tmp}/$ID-localai-slice"
slice_rc=0
follower_localai_slice "$ID" "$RUNTIME" "$FS_RE_URL" "$FS_PE_URL" "$UUID" "$REGISTRY_FILE" "$SLICE_DIR" "$HOST_IP" >&2 || slice_rc=$?
case "$slice_rc" in
    0) slice_note="; localAI's slice as the voters hold it" ;;
    2) slice_note="; no localAI is running, so it holds no localai/* slice" ;;
    *) slice_note="; its localAI slice differs from the voters' (see $SLICE_DIR)" ;;
esac
finish 0 "$ID started as $ROLE_WORD: RE $FS_RE_URL, PE $FS_PE_URL$slice_note" "$(registry_get "$ID")"
