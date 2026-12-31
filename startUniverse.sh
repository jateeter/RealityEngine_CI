#!/bin/bash
# =============================================================================
# startUniverse.sh — CI orchestrator for the full RealityEngine environment
#
# Source repos (all must be siblings of this RealityEngine_CI directory):
#   RealityEngine_Scala    — RE API (Akka HTTP / SBT)
#   RealityEngine_Manager  — Visualizer (Node) + Perception Engine (Node)
#   RealityEngine_Machines — Machine corpus (skills) + system-wide / e2e tests
#   RealityEngine_CPP      — Native C++ runtime
#   RealityEngine_LSP      — Common Lisp runtime
#   localAIStack           — Qdrant, Redis, FastAPI RAG, Open WebUI
#   localOpenClawStack     — OpenClaw ACP xACP gateway + Open WebUI
#
# Start sequence (AI / Docker path):
#   1    Pre-flight         docker compose v2, certs, port conflicts, orphan cleanup
#   2    Ollama             native LLM runtime
#   3    Infrastructure     CI Loki + localAIStack Qdrant + Redis
#   4    RealityEngine      Scala/Akka stack built from RealityEngine_Scala
#   5    localAIStack API   FastAPI lifespan hooks register sensors + machines
#   5.5  OpenClaw           optional ACP xACP gateway (auto-detected)
#   6    Integration        verify machines, sensors, Qdrant collections
#   7    Operability        smoke-tests: perceive, RAG health, sensor write
#   8    Summary
#
# Non-AI engines short-circuit to their native start.sh:
#   --re-engine=cpp|lsp   → RealityEngine_CPP/start.sh or RealityEngine_LSP/start.sh
#
# Usage:
#   ./startUniverse.sh [--fresh]
#                      [--engines=scala:N,cpp:N,lsp:N]   # multi-engine native mode
#                      [--re-engine=ai|cpp|lsp]           # single-engine (legacy)
#                      [--pe-engine=ai|cpp|lsp]
#                      [--mqtt-broker-url=URL]
#                      [--mqtt-mappings=PATH]
#                      [--openclaw] [--no-openclaw]
#                      [--help]
# =============================================================================
set -e
set -o pipefail

# ── Repository directories ──────────────────────────────────────────────────
# CI_DIR       — this repo: config/, certs/, docker-compose.yml, nginx/
# SCALA_DIR    — RealityEngine_Scala: build.sbt, src/ (RE API source)
# MGR_DIR      — RealityEngine_Manager: visualizer/, perception-engine/ (Node.js)
# MACHINES_DIR — RealityEngine_Machines: machine corpus (skills) + all system tests
# CPP_DIR      — RealityEngine_CPP: native C++ runtime binaries
# LSP_DIR      — RealityEngine_LSP: Common Lisp runtime
# LAS_DIR      — localAIStack: Qdrant, Redis, FastAPI, Open WebUI
# OCS_DIR      — localOpenClawStack: OpenClaw gateway

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCALA_DIR="$CI_DIR/../RealityEngine_Scala"
MGR_DIR="$CI_DIR/../RealityEngine_Manager"
MACHINES_DIR="${MACHINES_DIR:-$CI_DIR/../RealityEngine_Machines}"
CPP_DIR="$CI_DIR/../RealityEngine_CPP"
LSP_DIR="$CI_DIR/../RealityEngine_LSP"
LAS_DIR="$CI_DIR/../localAIStack"
OCS_DIR="$CI_DIR/../localOpenClawStack"
LASS_DIR="$CI_DIR/../localAssetStorageStack"
LCS_DIR="$CI_DIR/../localLangChainStack"
# BACnet simulated plant/source provider; the existing fork has an extra S.
BACNET_ENABLED="${BACNET_ENABLED:-false}"
BACNET_CONNECTION_STATE=DISABLED
BACNET_MANAGED_STARTED=false
source "$CI_DIR/scripts/lib/bacnet-provider.sh"
FULL_MACHINES_DIR="$MACHINES_DIR"
CI_INTEGRATIONS_CONFIG="$CI_DIR/config/integrations.json"
CI_INTEGRATIONS_EXAMPLE="$CI_DIR/config/integrations.example.json"
MCP_HTTP_ENABLED="${MCP_HTTP_ENABLED:-true}"
OPENAPI_SWAGGER_ENABLED="${OPENAPI_SWAGGER_ENABLED:-true}"
RE_MCP_HTTP_HOST="${RE_MCP_HTTP_HOST:-127.0.0.1}"
RE_MCP_HTTP_PORT="${RE_MCP_HTTP_PORT:-7331}"
OPENAPI_SWAGGER_HOST="${OPENAPI_SWAGGER_HOST:-127.0.0.1}"
OPENAPI_SWAGGER_PORT="${OPENAPI_SWAGGER_PORT:-8088}"
MCP_HTTP_PID_FILE="${MCP_HTTP_PID_FILE:-/tmp/realityengine-mcp-http.pid}"
MCP_HTTP_LOG_FILE="${MCP_HTTP_LOG_FILE:-/tmp/realityengine-mcp-http.log}"
OPENAPI_SWAGGER_PID_FILE="${OPENAPI_SWAGGER_PID_FILE:-/tmp/realityengine-openapi-swagger.pid}"
OPENAPI_SWAGGER_LOG_FILE="${OPENAPI_SWAGGER_LOG_FILE:-/tmp/realityengine-openapi-swagger.log}"
BRIDGE_METRICS_HOST="${BRIDGE_METRICS_HOST:-0.0.0.0}"
BRIDGE_METRICS_PORT="${BRIDGE_METRICS_PORT:-7342}"
BRIDGE_METRICS_PID_FILE="${BRIDGE_METRICS_PID_FILE:-/tmp/realityengine-bridge-metrics.pid}"
BRIDGE_METRICS_LOG_FILE="${BRIDGE_METRICS_LOG_FILE:-/tmp/realityengine-bridge-metrics.log}"
BRIDGE_METRICS_LEDGER="${BRIDGE_METRICS_LEDGER:-/tmp/realityengine-openclaw-adapter-metrics.jsonl}"
PROMETHEUS_FILE_SD_DIR="${PROMETHEUS_FILE_SD_DIR:-/tmp/realityengine-prometheus-file-sd}"
MCP_HTTP_STARTED=false
OPENAPI_SWAGGER_STARTED=false
PROMETHEUS_STARTED=false
GRAFANA_STARTED=false
BRIDGE_METRICS_STARTED=false
LOCAL_AI_ENABLED="${LOCAL_AI_ENABLED:-true}"

# ── Flags ──────────────────────────────────────────────────────────────────
FRESH_START=false
FRESH_PROVIDER_CONTENT=false
MACHINE_LOAD="runtime"       # runtime | ci-seed | none
MACHINE_CORPUS="full"        # full | standard-deployment
# OpenClaw agent corpus, sized to the machine corpus unless set explicitly.
# Loading 1320 machine-behavior agents to exercise 12 machines costs time and
# memory on every start, so the agent profile follows --machine-corpus.
AGENT_PROFILE=""             # resolved from MACHINE_CORPUS unless --agent-profile given
MACHINE_CORPUS_MANIFEST="$CI_DIR/config/standard-deployment-corpus.txt"
MACHINE_CORPUS_WORK_DIR="${MACHINE_CORPUS_WORK_DIR:-/tmp/realityengine-standard-deployment-corpus}"
POST_START_FULL_CORPUS="off" # off | seed
PE_SOURCE_BOOTSTRAP="auto"   # auto | off
VALIDATE_CORPUS="once"       # once | off
MANAGER_NATIVE=false
ASSETS=no            # --assets: the dokieli asset storage stack and workflow instantiation
LANGCHAIN=no         # --langchain: localLangChainStack A2A agent service (#847)
LANGCHAIN_REFUSED=no # --no-langchain given
# A port the operator pins is kept; otherwise --free-ports picks one at start.
LANGSTACK_PORT_PINNED="${LANGSTACK_PORT:+yes}"
LANGSTACK_PORT="${LANGSTACK_PORT:-8090}"
LANGCHAIN_A2A_URL=""
LANGCHAIN_STAMP="$CI_DIR/.universe-langchain"
# K-line capture at boot, both halves (RE klineCapture, PE isreCapture; #603).
# Off unless configured (owner, 2026-11-27); turned on and off at runtime through
# /api/engine/config and PATCH /api/config whatever it was booted with.
KLINE_CAPTURE="${RE_KLINE_CAPTURE:-off}"
HEALTHKIT_TOKEN_ENABLED=true   # PE HealthKit ingest requires a bridge token by default
DRY_RUN=false
RE_ENGINE="${RE_ENGINE:-ai}"       # ai | cpp | lsp
PE_ENGINE="${PE_ENGINE:-ai}"       # ai | cpp | lsp
ENGINES=""                         # multi-engine: "scala:2,cpp:1" etc.
# Configurable native port bases — override in .env to avoid macOS AirPlay (port 5000)
# Port allocation mode. `true` claims ports the OS reports free instead of
# computing them from a base (RealityEngine_CI#278). Default deterministic —
# every existing deployment, pin and hardcoded expectation keeps working.
RE_FREE_PORTS="${RE_FREE_PORTS:-false}"
export RE_FREE_PORTS
SCALA_PE_BASE="${SCALA_PE_BASE:-5000}"
CPP_PE_BASE="${CPP_PE_BASE:-5300}"
LSP_PE_BASE="${LSP_PE_BASE:-5600}"
# Rust and Go: voters since 2026-12-09 (owner, #839), started through
# scripts/engine-instance.sh once C++, LSP and Scala are up (#963).
RUST_PE_BASE="${RUST_PE_BASE:-5800}"
GO_PE_BASE="${GO_PE_BASE:-5850}"
MQTT_BROKER_URL_OVERRIDE=""
MQTT_MAPPINGS_OVERRIDE=""
OPENCLAW="${OPENCLAW:-auto}"       # auto | yes | no
# Where the gateway runs (RealityEngine_CI#592): native is the host's openclaw
# under a LaunchAgent on 127.0.0.1 (localOpenClawStack scripts/native-gateway.sh),
# with Open WebUI and the browser sidecar in Docker; container is the
# openclaw-gateway compose service.
OPENCLAW_RUNTIME="${OPENCLAW_RUNTIME:-native}"
OCS_NATIVE_UNLOADED=false
VERSION_WARN_ONLY=false

print_usage() {
  cat <<'USAGE'
startUniverse.sh — engine-selectable CI orchestrator

  --fresh                       New universe: clear persisted perception state (PE source
                                  stores, Redis) and rebuild images no-cache. Does NOT clear
                                  ingested content (Qdrant vectors, Open WebUI) — see
                                  --fresh-provider-content
  --fresh-provider-content      Everything --fresh does, plus the Qdrant vector store.
                                  Ingested documents must be re-ingested afterwards.
  --machine-load=runtime        RE loads corpus from MACHINES_DIR at boot; CI never calls seed-machines.sh
                                  (default; sets RE_LOAD_MACHINES=1 on every native runtime wrapper)
  --machine-load=ci-seed        RE starts empty (RE_LOAD_MACHINES=0); CI calls seed-machines.sh --re-only
                                  once per RE instance after RE health, then triggers PE bootstrap
  --machine-load=none           RE starts empty; no seeding, no PE bootstrap regardless of other flags
  --machine-corpus=full         Use the full RealityEngine_Machines corpus at boot (default)
  --machine-corpus=regression   Regression default: the standard twelve, the RS ring
                                pair (propagation), the contended arbitration
                                trio (the only machines that make the arbiter run),
                                and the escalation trio (the only machines that
                                dispatch an escalation)
  --machine-corpus=standard-deployment
                                Materialize and boot from config/standard-deployment-corpus.txt
  --machine-corpus=extension    The regression corpus plus the machine-factory candidates
                                above the corpus vector budget (config/extension-corpus.json;
                                generated manifest config/extension-corpus.txt)
  --machine-corpus-manifest=PATH
                                Alternate manifest for --machine-corpus=standard-deployment
  --agent-profile=NAME          OpenClaw machine-behavior agents to load
                                  (full | regression | manifest:PATH).
                                  Default follows the deployed corpus: a bounded corpus loads
                                  manifest:<its manifest> (exactly its machines' agents), full
                                  loads 'full'.
  --post-start-full-corpus=off  Do not load the full corpus after startup (default)
  --post-start-full-corpus=seed After stack completion, seed the full corpus into RE instances
  --pe-source-bootstrap=auto    After the machine-load phase, call POST /api/sources/bootstrap-from-machines
                                  on each PE instance (default)
  --pe-source-bootstrap=off     Skip PE source materialisation entirely
  --validate-corpus=once        Validate corpus JSON before seeding in ci-seed mode (default)
  --validate-corpus=off         Skip corpus validation in ci-seed mode
  --skip-seed                   Legacy alias for --machine-load=runtime --pe-source-bootstrap=off
  --manager-native              Start Visualizer+PE via RealityEngine_Manager/start.sh
  --assets                      Start localAssetStorageStack (assets-css, assets-dokieli, the
                                lifecycle API) with the instance registry, and run Manager's
                                workflow instantiation against it (multi-engine mode;
                                localAssetStorageStack ROADMAP phase 11). Each step's agent
                                is dispatched over A2A, so --assets also starts
                                localLangChainStack (#841) and refuses --no-langchain
                                instead of Docker (points to Docker public endpoints: RE :5001, PE :3004)
  --langchain                   Start localLangChainStack (LangGraph A2A agent server, #847)
                                and record it under a2a.agents.localLangChainStack in
                                config/integrations.json (multi-engine mode)
  --no-langchain                Skip localLangChainStack startup (default)
  --engines=SPEC                Multi-engine native mode.  SPEC is a comma-separated list of
                                <runtime>:<count> pairs, e.g. --engines=scala:2,cpp:1
                                Spawns N native instances of each runtime on distinct ports.
                                Runtimes: scala, cpp, lsp, rust, go, all voters
                                (docs/QUORUM_CONTRACT.md: 5-of-5 since 2026-12-09).
                                rust and go are started after the other three by
                                scripts/engine-instance.sh, which also adds or removes one
                                in a running universe (RealityEngine_CI#963).
                                Parity needs one of each: cpp:1,lsp:1,scala:1,rust:1,go:1.
                                Infrastructure (Loki/Qdrant/Redis) still starts via Docker.
                                Registry served at http://<HOST_IP>:5999/re-registry.json (an OS-assigned
                                port under --free-ports; the address in use is
                                written to .universe-registry-url)
  --re-engine=ai|cpp|lsp        Single-engine runtime (default: ai).  Ignored when --engines= set.
  --pe-engine=ai|cpp|lsp        Single PE runtime (default: ai).  Ignored when --engines= set.
  --bacnet                      Register the BACnet simulated plant/source provider
  --bacnet-repo=PATH            Override localBACnetStack/localBACnetSstack checkout
  --bacnet-managed-config=FILE  Start explicitly configured owned TEST_ONLY provider
  --bacnet-url=HTTPS_URL        Attach its optional governed agent MCP endpoint
  --no-bacnet                   Disable BACnet provider integration
  --mqtt-broker-url=URL         MQTT broker URL for PE bridge
  --mqtt-mappings=PATH          Path to MQTT mappings JSON file
  --openclaw                    Force-start OpenClaw even if auto-detect would skip it
  --no-openclaw                 Skip OpenClaw startup; stops a running native gateway (#1137)
  --openclaw-runtime=MODE       native (default): the host's openclaw as a LaunchAgent on
                                127.0.0.1; container: the openclaw-gateway compose service
  --healthkit-token=VALUE       Pin the PE HealthKit ingest bridge token (default: reuse
                                HEALTHKIT_BRIDGE_TOKEN, else generate + persist a stable one
                                at config/.healthkit-bridge-token)
  --no-healthkit-token          Disable HealthKit ingest auth (dev mode: unauthenticated
                                ingest accepted; /status reports auth "none")
  --no-local-ai                 Skip Ollama and localAIStack API startup
  --no-mcp-http                 Skip RealityEngine MCP Streamable HTTP service startup
  --no-openapi-swagger          Skip OpenAPI/Swagger portal startup
  --warn-only                   Warn on sibling repo version mismatch instead of failing startup
  --sandbox-from=<id> --bundle=<file> [--sandbox-runtime=cpp|lsp|scala]
                                Start nothing; boot a sandboxed replica of instance <id>
                                of the running universe from a bundle of its near-misses,
                                on the K-lines' affected machines cloned from <id>; of
                                its runtime, or --sandbox-runtime's (scripts/sandbox.py up;
                                TLS lane; #605, #935).
  --kline-capture[=on|off]      Boot every engine with K-line capture on, both halves
                                (RE klineCapture, PE isreCapture). Default off, or
                                RE_KLINE_CAPTURE. Either way it is switched at runtime
                                through /api/engine/config and PATCH /api/config (#603).
  --free-ports                  Claim ports the OS reports free instead of computing
                                them from a base. Default: deterministic (#278).
  --dry-run                     Run all pre-flight checks and print the startup plan,
                                but skip all docker compose up / nohup / registry start.
                                Exits 0 on a coherent plan; non-zero if pre-flight fails.
  --help                        Show this message

Repos expected as siblings of RealityEngine_CI:
  RealityEngine_Scala    RealityEngine_Manager  RealityEngine_Machines
  RealityEngine_CPP      RealityEngine_LSP
  localAIStack           localOpenClawStack
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --fresh)                    FRESH_START=true ;;
    --fresh-provider-content)   FRESH_START=true; FRESH_PROVIDER_CONTENT=true ;;
    --machine-load=*)           MACHINE_LOAD="${arg#*=}" ;;
    --machine-corpus=*)         MACHINE_CORPUS="${arg#*=}" ;;
    --machine-corpus-manifest=*) MACHINE_CORPUS_MANIFEST="${arg#*=}" ;;
    --agent-profile=*)          AGENT_PROFILE="${arg#*=}" ;;
    --post-start-full-corpus=*) POST_START_FULL_CORPUS="${arg#*=}" ;;
    --pe-source-bootstrap=*)    PE_SOURCE_BOOTSTRAP="${arg#*=}" ;;
    --validate-corpus=*)        VALIDATE_CORPUS="${arg#*=}" ;;
    --skip-seed)                MACHINE_LOAD=runtime; PE_SOURCE_BOOTSTRAP=off ;;  # legacy alias
    --manager-native)           MANAGER_NATIVE=true ;;
    --engines=*)           ENGINES="${arg#*=}" ;;
    --re-engine=*)         RE_ENGINE="${arg#*=}" ;;
    --pe-engine=*)         PE_ENGINE="${arg#*=}" ;;
    --bacnet)             BACNET_ENABLED=true ;;
    --no-bacnet)          BACNET_ENABLED=false ;;
    --bacnet-repo=*)      BACNET_REPO_DIR="${arg#*=}" ;;
    --bacnet-managed-config=*) export BACNET_MANAGED_CONFIG="${arg#*=}"; BACNET_ENABLED=true ;;
    --bacnet-url=*)       BACNET_MCP_URL="${arg#*=}"; BACNET_ENABLED=true ;;
    --mqtt-broker-url=*)   MQTT_BROKER_URL_OVERRIDE="${arg#*=}" ;;
    --mqtt-mappings=*)     MQTT_MAPPINGS_OVERRIDE="${arg#*=}" ;;
    --openclaw)            OPENCLAW=yes ;;
    --assets)              ASSETS=yes ;;
    --langchain)           LANGCHAIN=yes ;;
    --no-langchain)        LANGCHAIN=no; LANGCHAIN_REFUSED=yes ;;
    --no-openclaw)         OPENCLAW=no ;;
    --openclaw-runtime=*)  OPENCLAW_RUNTIME="${arg#*=}" ;;
    --healthkit-token=*)   HEALTHKIT_BRIDGE_TOKEN="${arg#*=}"; HEALTHKIT_TOKEN_ENABLED=true ;;
    --no-healthkit-token)  HEALTHKIT_TOKEN_ENABLED=false ;;
    --no-local-ai)         LOCAL_AI_ENABLED=false ;;
    --no-mcp-http)         MCP_HTTP_ENABLED=false ;;
    --no-openapi-swagger)  OPENAPI_SWAGGER_ENABLED=false ;;
    --warn-only)           VERSION_WARN_ONLY=true ;;
    # RealityEngine_CI#278 step 4. Off by default: the universe starts the way
    # it always has unless this is passed.
    --free-ports)          RE_FREE_PORTS=true ;;
    --kline-capture)       KLINE_CAPTURE=on ;;
    --kline-capture=*)     KLINE_CAPTURE="${arg#*=}" ;;
    --sandbox-from=*)      SANDBOX_FROM="${arg#*=}" ;;
    --bundle=*)            SANDBOX_BUNDLE="${arg#*=}" ;;
    --sandbox-runtime=*)   SANDBOX_RUNTIME="${arg#*=}" ;;
    --dry-run)             DRY_RUN=true ;;
    --help|-h)             print_usage; exit 0 ;;
    *)                     echo "Unknown argument: $arg"; print_usage; exit 2 ;;
  esac
done

# A workflow step's agent is dispatched over A2A (RealityEngine_CI#841): with
# --assets, Manager's instantiation runs every step's clone agent on
# localLangChainStack, so --assets starts it. No other agent path is deployed.
if [ "$ASSETS" = yes ]; then
    if [ "$LANGCHAIN_REFUSED" = yes ]; then
        echo "--assets dispatches every workflow step over A2A to localLangChainStack; it cannot run with --no-langchain" >&2
        exit 2
    fi
    LANGCHAIN=yes
fi

# A sandboxed replica of one instance of the running universe (#605): no universe
# is started or touched. The replica is an RE of the source's runtime, or of
# --sandbox-runtime (a sandbox is one replica of each voter, #935), with a sandbox
# lane UUID, its own state and registry, the K-lines' affected machines cloned
# from the source as its corpus (the running corpus's domains, schemas and
# semantics beside them), and the bundle's near-misses imported read-only
# (scripts/sandbox.py).
if [ -n "${SANDBOX_FROM:-}" ]; then
    [ -n "${SANDBOX_BUNDLE:-}" ] || { echo "--sandbox-from needs --bundle=<re-kline-bundle/1 file>" >&2; exit 2; }
    [ "${RE_TLS:-off}" = on ] || { echo "a replica runs on the TLS lane only: RE_TLS=on" >&2; exit 2; }
    _sel="$CI_DIR/.universe-engine-selection"
    [ -f "$_sel" ] || { echo "no running universe ($_sel)" >&2; exit 2; }
    _corpus="$(sed -n 's/^MACHINE_CORPUS_ACTIVE_DIR=//p' "$_sel" | tail -1)"
    _registry="${RE_REGISTRY_URL:-$(cat "$CI_DIR/.universe-registry-url" 2>/dev/null)}"
    [ -n "$_registry" ] || { echo "no instance registry for the running universe" >&2; exit 2; }
    _pki() { python3 "$CI_DIR/scripts/lib/re_pki.py" paths harness | python3 -c 'import json,sys;print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
    export RE_PKI_LANE="${RE_PKI_LANE:-native}"
    export RE_HARNESS_TLS_CA="${RE_HARNESS_TLS_CA:-$(_pki ca)}"
    export RE_HARNESS_TLS_CERT="${RE_HARNESS_TLS_CERT:-$(_pki chain)}"
    export RE_HARNESS_TLS_KEY="${RE_HARNESS_TLS_KEY:-$(_pki key)}"
    exec python3 "$CI_DIR/scripts/sandbox.py" up --registry "$_registry" --from "$SANDBOX_FROM" \
        --bundle "$SANDBOX_BUNDLE" --corpus "$_corpus/machines" ${SANDBOX_RUNTIME:+--runtime "$SANDBOX_RUNTIME"}
fi

case "$RE_ENGINE"          in ai|cpp|lsp)              ;; *) echo "Bad --re-engine=$RE_ENGINE"; exit 2 ;; esac
case "$PE_ENGINE"          in ai|cpp|lsp)              ;; *) echo "Bad --pe-engine=$PE_ENGINE"; exit 2 ;; esac
case "$MACHINE_LOAD"       in runtime|ci-seed|none)    ;; *) echo "Bad --machine-load=$MACHINE_LOAD (runtime|ci-seed|none)"; exit 2 ;; esac
case "$MACHINE_CORPUS"     in full|standard-deployment|regression|extension);; *) echo "Bad --machine-corpus=$MACHINE_CORPUS (full|standard-deployment|regression|extension)"; exit 2 ;; esac
case "$POST_START_FULL_CORPUS" in off|seed)            ;; *) echo "Bad --post-start-full-corpus=$POST_START_FULL_CORPUS (off|seed)"; exit 2 ;; esac
case "$PE_SOURCE_BOOTSTRAP" in auto|off)               ;; *) echo "Bad --pe-source-bootstrap=$PE_SOURCE_BOOTSTRAP (auto|off)"; exit 2 ;; esac
case "$VALIDATE_CORPUS"    in once|off)                ;; *) echo "Bad --validate-corpus=$VALIDATE_CORPUS (once|off)"; exit 2 ;; esac

# RE_LOAD_MACHINES flag passed to every native runtime wrapper
case "$MACHINE_LOAD" in
    runtime) _RE_LOAD_MACHINES=1 ;;
    *)       _RE_LOAD_MACHINES=0 ;;
esac

# `regression` selects its own manifest so a caller names one corpus rather than
# a mode plus a path. --machine-corpus-manifest still overrides, which is how a
# one-off corpus is tried without adding a mode for it.
if [ "$MACHINE_CORPUS" = "regression" ] && [ "$MACHINE_CORPUS_MANIFEST" = "$CI_DIR/config/standard-deployment-corpus.txt" ]; then
    MACHINE_CORPUS_MANIFEST="$CI_DIR/config/regression-corpus.txt"
fi
# `extension` is the regression corpus plus the machine-factory candidates above
# the corpus vector budget (config/extension-corpus.json; RealityEngine_Machines
# GOV-SD-12). The manifest is generated: scripts/write-extension-corpus.py.
if [ "$MACHINE_CORPUS" = "extension" ] && [ "$MACHINE_CORPUS_MANIFEST" = "$CI_DIR/config/standard-deployment-corpus.txt" ]; then
    MACHINE_CORPUS_MANIFEST="$CI_DIR/config/extension-corpus.txt"
fi
# The extension manifest is composed afresh at boot, so a machine-factory
# candidate boots as it stands in its package: work in progress never needs the
# committed snapshot refreshed first, and never fails a gate (owner, 2026-11-27).
if [ "$MACHINE_CORPUS_MANIFEST" = "$CI_DIR/config/extension-corpus.txt" ]; then
    _ext_manifest="${TMPDIR:-/tmp}/realityengine-extension-corpus.txt"
    python3 "$CI_DIR/scripts/write-extension-corpus.py" --out "$_ext_manifest" >/dev/null || {
        echo "FATAL: the extension corpus could not be composed (scripts/write-extension-corpus.py --out)" >&2
        exit 1
    }
    MACHINE_CORPUS_MANIFEST="$_ext_manifest"
fi

# OpenClaw loads the agents of the corpus the engines load, unless the caller
# overrode it (owner rule 2026-10-06). A bounded corpus hands OpenClaw the very
# manifest materialised below, so the two sides cannot describe different runs.
# This was chosen by corpus *name*: standard-deployment (12 machines) and every
# --machine-corpus-manifest one-off loaded the regression profile's 15 agents.
case "$OPENCLAW_RUNTIME" in
    native|container) ;;
    *) echo "Unknown --openclaw-runtime=$OPENCLAW_RUNTIME (native | container)" >&2; exit 2 ;;
esac

if [ -z "$AGENT_PROFILE" ]; then
    case "$MACHINE_CORPUS" in
        standard-deployment|regression|extension) AGENT_PROFILE="manifest:$MACHINE_CORPUS_MANIFEST" ;;
        *)                              AGENT_PROFILE="full" ;;
    esac
fi

if [ "$MACHINE_CORPUS" = "standard-deployment" ] || [ "$MACHINE_CORPUS" = "regression" ] || [ "$MACHINE_CORPUS" = "extension" ]; then
    # localAIStack's data/machines is passed as an extra source root: the
    # regression corpus lists rag_corrective_cycle / session_rag_context /
    # session_agent_context, which localAIStack owns and the corpus repo does
    # not. Listing them beats copying them — two repos declaring one machine is
    # how a definition drifts.
    # The corpus repo's machine factory is the second extra root: the extension
    # corpus lists candidates that are not admitted, so not under machines/, and
    # are found there by basename. A manifest that names none takes nothing.
    bash "$CI_DIR/scripts/materialize-machine-corpus.sh" \
        "$FULL_MACHINES_DIR" "$MACHINE_CORPUS_MANIFEST" "$MACHINE_CORPUS_WORK_DIR" \
        "$LAS_DIR/data/machines" "$FULL_MACHINES_DIR/machine_factory/domains" \
        >/tmp/machine_corpus_materialize.log 2>&1 || {
        cat /tmp/machine_corpus_materialize.log >&2
        exit 1
    }
    MACHINES_DIR="$MACHINE_CORPUS_WORK_DIR"
    _MACHINE_CORPUS_COUNT="$(cat "$MACHINE_CORPUS_WORK_DIR/machine-count.txt" 2>/dev/null || echo "?")"
else
    _MACHINE_CORPUS_COUNT="$(find "$MACHINES_DIR/machines" -name '*.json' 2>/dev/null | wc -l | tr -d ' ')"
fi
_FULL_MACHINE_CORPUS_COUNT="$(find "$FULL_MACHINES_DIR/machines" -name '*.json' 2>/dev/null | wc -l | tr -d ' ')"

# When --engines= is specified it supersedes --re-engine / --pe-engine
MULTI_ENGINE_MODE=false
[ -n "$ENGINES" ] && MULTI_ENGINE_MODE=true
# One CA per lane (#732): the native lane's PKI for --engines, the docker
# lane's for the containerized path. Every certificate a run issues (instances,
# the instance registry, localAI, observability, the harness) comes from it, so
# mTLS between them holds. RE_LANE_SCHEME is what docker-compose.yml builds its
# in-network URLs with (PE -> RE, the instance registry).
if [ "$MULTI_ENGINE_MODE" = true ]; then UNIVERSE_PKI_LANE=native; else UNIVERSE_PKI_LANE=docker; fi
if [ "${RE_TLS:-off}" = on ]; then export RE_LANE_SCHEME=https; else export RE_LANE_SCHEME=http; fi
# The engines and Manager serve TLS 1.3 with mTLS under RE_TLS=on (wave 2 of
# #668); localAIStack does with its lane overlay (localAIStack#172) and the
# native OpenClaw gateway with OPENCLAW_TLS_DIR (localOpenClawStack#92), and
# re-mcp with its own certificate (#730), all wave 3. What is left here refuses
# a consumer that would start half on the lane.
if [ "${RE_TLS:-off}" = on ]; then
    _tls_blocked=""
    # Qdrant and Redis start on every native universe, so the overlay is needed
    # even with --no-local-ai.
    [ -f "$LAS_DIR/docker-compose.tls.yml" ] || _tls_blocked="$_tls_blocked
  localAIStack at $LAS_DIR has no docker-compose.tls.yml: update it (localAIStack#172)"
    if [ "${OPENCLAW:-auto}" != no ]; then
        # Only the native gateway serves TLS; the container gateway is not on the lane.
        [ "$OPENCLAW_RUNTIME" = native ] || _tls_blocked="$_tls_blocked
  --openclaw-runtime=native   only the native OpenClaw gateway is on the lane (localOpenClawStack#92)"
        [ ! -d "$OCS_DIR" ] || [ -f "$OCS_DIR/docker-compose.tls.yml" ] || _tls_blocked="$_tls_blocked
  localOpenClawStack at $OCS_DIR has no docker-compose.tls.yml: update it (localOpenClawStack#92), or --no-openclaw"
    fi
    if [ -n "$_tls_blocked" ]; then
        echo "RE_TLS=on: these consumers are not on the lane's TLS yet; start without them:$_tls_blocked" >&2
        exit 2
    fi
fi

# In dry-run mode skip the stamp write — nothing will actually start
if [ "$DRY_RUN" = false ]; then
# Stamp engine selection so stopUniverse.sh can tear down the right stack.
# The preflight below can still refuse this start; until it passes, a running
# universe's stamp is kept and put back on the way out
# (scripts/lib/universe-stamp.sh).
source "$CI_DIR/scripts/lib/universe-stamp.sh"
universe_stamp_stage "$CI_DIR/.universe-engine-selection"
_universe_stamp_on_exit() {
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        if [ "${BACNET_MANAGED_STARTED:-false}" = true ]; then
            bacnet_stop_managed || echo "Owned BACnet cleanup unconfirmed; inspect private receipt" >&2
        fi
        universe_stamp_abandon "$CI_DIR/.universe-engine-selection"
    fi
}
trap _universe_stamp_on_exit EXIT
cat > "$CI_DIR/.universe-engine-selection" <<EOF
RE_ENGINE=$RE_ENGINE
PE_ENGINE=$PE_ENGINE
ENGINES=$ENGINES
MULTI_ENGINE_MODE=$MULTI_ENGINE_MODE
MACHINE_CORPUS=$MACHINE_CORPUS
MACHINE_CORPUS_MANIFEST=$MACHINE_CORPUS_MANIFEST
MACHINE_CORPUS_ACTIVE_DIR=$MACHINES_DIR
FULL_MACHINES_DIR=$FULL_MACHINES_DIR
POST_START_FULL_CORPUS=$POST_START_FULL_CORPUS
OPENCLAW=$OPENCLAW
OPENCLAW_RUNTIME=$OPENCLAW_RUNTIME
AGENT_PROFILE=$AGENT_PROFILE
OCS_NATIVE_UNLOADED=$OCS_NATIVE_UNLOADED
MCP_HTTP_ENABLED=$MCP_HTTP_ENABLED
OPENAPI_SWAGGER_ENABLED=$OPENAPI_SWAGGER_ENABLED
STARTED_AT=$(date -u +%FT%TZ)
EOF
fi  # end: if [ "$DRY_RUN" = false ] stamp

# Source multi-engine helpers
# shellcheck source=scripts/registry.sh
source "$CI_DIR/scripts/registry.sh"
# Instance identity (RealityEngine_CI#296): every instance gets a UUID allocated
# by instance, never by engine type, kept across universes so its Lamport clock
# (instance UUID + a counter that never resets) carries on. Native instances
# keep their clocks here; the Docker lane mounts its own directory.
INSTANCE_CLOCK_DIR="${INSTANCE_CLOCK_DIR:-$(instance_clock_dir)}"
# The K-line store (RE) and ISRE composition store (PE) parents, each holding
# one directory per participant UUID (#603; SURFACE_SPEC "The K-line store").
# Beside the clock, the engines' own default. A stop keeps them; stopUniverse.sh
# --purge-klines removes them (owner, 2026-12-29, #1215).
INSTANCE_KLINE_DIR="${INSTANCE_KLINE_DIR:-$(dirname "$INSTANCE_CLOCK_DIR")/klines}"
INSTANCE_ISRE_DIR="${INSTANCE_ISRE_DIR:-$(dirname "$INSTANCE_CLOCK_DIR")/isre}"

# The instance registry is the only record of a universe's engine pids and, under
# --free-ports, of its ports. Starting over a universe that is still running would
# delete that record and leave its engines up, unreachable by stopUniverse.sh;
# fixed ports used to prevent it by colliding, free ports do not (#637). So a
# start refuses, naming what runs, rather than orphaning it.
refuse_live_instance_registry() {
    local live
    live=$(registry_live_engines 2>/dev/null || true)
    [ -n "$live" ] || return 0
    if [ "$DRY_RUN" = true ]; then
        add_warn "Dry-run: $REGISTRY_FILE lists running engines — a real start would refuse"
        return 0
    fi
    die "$REGISTRY_FILE lists engines that are still running:\n$(printf '%s\n' "$live" | sed 's/^/    /')\n  Starting would delete the only record of them and leave them running (RealityEngine_CI#637).\n  Stop that universe first: ./stopUniverse.sh --engines-only"
}
export INSTANCE_CLOCK_DIR INSTANCE_KLINE_DIR INSTANCE_ISRE_DIR
# Every engine reads RE_KLINE_CAPTURE (RE) and RE_ISRE_CAPTURE (PE) at boot as
# its control's initial value; the Docker lane's compose file interpolates them.
case "$KLINE_CAPTURE" in
    on|1|true)   RE_KLINE_CAPTURE=1; RE_ISRE_CAPTURE=1 ;;
    off|0|false) RE_KLINE_CAPTURE=0; RE_ISRE_CAPTURE=0 ;;
    *) die "--kline-capture takes on or off, not '$KLINE_CAPTURE'" ;;
esac
export RE_KLINE_CAPTURE RE_ISRE_CAPTURE
[ "$DRY_RUN" = true ] || mkdir -p "$INSTANCE_KLINE_DIR" "$INSTANCE_ISRE_DIR"
# shellcheck source=scripts/allocate-ports.sh
source "$CI_DIR/scripts/allocate-ports.sh"

# shellcheck source=scripts/lib/pe-env.sh
source "$CI_DIR/scripts/lib/pe-env.sh"
# The suite's one secrets home (scripts/lib/secrets-home.sh; owner, 2026-11-14).
# Resolved once and exported, so every repository this universe starts reads
# the same directory as regression-test.sh and any other build path.
source "$CI_DIR/scripts/lib/secrets-home.sh"
RE_SECRETS_DIR="$(re_secrets_dir)"
export RE_SECRETS_DIR
# localOpenClawStack's gateway token: its secrets home, else its .env for a
# checkout not yet migrated (localOpenClawStack scripts/lib/secrets-home.sh).
ocs_gateway_token() {
    local t
    t=$(grep -E '^OPENCLAW_GATEWAY_TOKEN=' "$RE_SECRETS_DIR/localOpenClawStack/secrets.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"'" || true)
    [ -n "$t" ] || t=$(grep -E '^OPENCLAW_GATEWAY_TOKEN=' "$OCS_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"'" || true)
    printf '%s' "$t"
}
configure_openclaw_acp_defaults() {
    pe_env_defaults "$CI_INTEGRATIONS_CONFIG"
}

# HealthKit ingest auth is enabled by default so the on-device iOS bridge (and
# the M5 device leg) authenticate via `Authorization: Bearer <token>`.
# Precedence: a preset HEALTHKIT_BRIDGE_TOKEN (shell/.env) wins; otherwise a
# stable token is generated once and persisted in the secrets home,
# $RE_SECRETS_DIR/RealityEngine_CI/healthkit-bridge-token (0600, outside every
# repository), so the value survives restarts and every checkout shares it — the
# paired device must be provisioned with the same token. scripts/lib/healthkit-token.sh
# owns the path, and copies a token still in the checkout without changing it. `--no-healthkit-token` opts out (dev mode:
# the PE accepts unauthenticated ingest and /status reports auth "none").
configure_healthkit_bridge_token() {
    if [ "$HEALTHKIT_TOKEN_ENABLED" = false ]; then
        unset HEALTHKIT_BRIDGE_TOKEN
        info "HealthKit ingest auth disabled (--no-healthkit-token) — PE accepts unauthenticated ingest"
        return
    fi
    if [ -z "${HEALTHKIT_BRIDGE_TOKEN:-}" ]; then
        source "$CI_DIR/scripts/lib/healthkit-token.sh"
        healthkit_token_ensure "$CI_DIR"
        HEALTHKIT_BRIDGE_TOKEN="$(healthkit_token_read "$CI_DIR")"
    fi
    export HEALTHKIT_BRIDGE_TOKEN
    ok "HealthKit ingest auth enabled (Authorization: Bearer / bridgeToken) — token in $(healthkit_token_path "$CI_DIR")"
}

ensure_ci_integrations_config() {
    bacnet_start_managed || die "Owned BACnet provider failed readiness/discovery"
    bacnet_prepare || die "BACnet provider configuration/capability probe failed"
    configure_openclaw_acp_defaults
    configure_healthkit_bridge_token
    [ -f "$CI_INTEGRATIONS_EXAMPLE" ] || die "Integration registry template missing: $CI_INTEGRATIONS_EXAMPLE"
    if [ "$DRY_RUN" = true ]; then
        info "Dry-run: would generate integration registry at $CI_INTEGRATIONS_CONFIG"
        return
    fi
    LANE_OLLAMA_FRONT_PORT="$LANE_OLLAMA_FRONT_PORT" \
    python3 - "$CI_INTEGRATIONS_EXAMPLE" "$CI_INTEGRATIONS_CONFIG" <<'PYEOF'
import json
import os
import pathlib
import sys
import urllib.parse

src = pathlib.Path(sys.argv[1])
dst = pathlib.Path(sys.argv[2])
data = json.loads(src.read_text())
for item in data.get("integrations", []):
    if item.get("id") == "bacnet-agent-control":
        selected = os.environ.get("BACNET_ENABLED", "false") == "true"
        url = os.environ.get("BACNET_MCP_URL", "") if selected else ""
        item["enabled"] = bool(url) and os.environ.get("BACNET_CONNECTION_STATE") == "CONNECTED_NOT_BACNET_QUALIFIED"
        item["serverUrl"] = url or None
        item["providerRepo"] = os.environ.get("BACNET_REPO_DIR") if selected else None
        item["connectionState"] = os.environ.get("BACNET_CONNECTION_STATE", "DISABLED")
        item["tls"] = {"minimumVersion":"TLSv1.3", "caFile":os.environ.get("BACNET_CA_FILE"),
                       "clientCertFile":os.environ.get("BACNET_CLIENT_CERT_FILE"),
                       "clientKeyFile":os.environ.get("BACNET_CLIENT_KEY_FILE")}
    if item.get("id") == "openclaw-xacp" or item.get("kind") in ("acp", "openclaw-acp"):
        item["enabled"] = os.environ.get("ACP_ENABLED", "true").lower() not in ("0", "false", "no", "off")
        item["platform"] = os.environ.get("ACP_PLATFORM", item.get("platform", "OpenClaw"))
        item["surface"] = os.environ.get("ACP_SURFACE", item.get("surface", "xACP"))
        item["gatewayUrl"] = os.environ.get("OPENCLAW_GATEWAY_URL") or os.environ.get("ACP_GATEWAY_URL", item.get("gatewayUrl", "ws://127.0.0.1:18789"))
        # The native gateway serves WSS on the lane (localOpenClawStack#92).
        if os.environ.get("RE_TLS", "off") == "on" and item["gatewayUrl"].startswith("ws:"):
            item["gatewayUrl"] = "wss:" + item["gatewayUrl"][3:]
        item["sessionKey"] = os.environ.get("OPENCLAW_ACP_SESSION") or os.environ.get("ACP_SESSION_KEY", item.get("sessionKey", "agent:main:main"))
        item["targetAgent"] = os.environ.get("ACP_TARGET_AGENT", item.get("targetAgent", "openclaw"))
        item["completionSourceMappingId"] = os.environ.get("ACP_COMPLETION_SOURCE_MAPPING_ID", "acp-openclaw-completion")

# The lane's TLS (#668): the engines reach localAI's API over https, and the
# host's Ollama through its TLS front (localAIStack#172). Only loopback
# addresses are rewritten; an external provider keeps the URL it was given.
if os.environ.get("RE_TLS", "off") == "on":
    front = os.environ.get("LANE_OLLAMA_FRONT_PORT", "11443")
    for item in data.get("integrations", []):
        url = urllib.parse.urlsplit(item.get("baseUrl") or "")
        if url.scheme != "http" or url.hostname not in ("localhost", "127.0.0.1"):
            continue
        if item.get("kind") == "localai":
            item["baseUrl"] = url._replace(scheme="https").geturl()
        elif url.port == 11434:
            item["baseUrl"] = url._replace(scheme="https", netloc=f"{url.hostname}:{front}").geturl()
dst.write_text(json.dumps(data, indent=2) + "\n")
PYEOF
    ok "Integration registry ready: $CI_INTEGRATIONS_CONFIG"
}

# localAIStack must reach every engine the instance registry lists, and reach
# them alike: engines in parity (same corpus, same progress) have to be given the
# same localAI machines and sensors, or every cross-engine comparison downstream
# reports localAI's asymmetry as an engine disagreement (RealityEngine_CI#363).
# Runs in both lanes; a registry-less deployment has nothing to compare.
verify_localai_reach() {
    [ "$LOCAL_AI_ENABLED" = true ] || return 0
    [ -s "$REGISTRY_FILE" ] || return 0
    local ids; ids=$(registry_ids 2>/dev/null || true)
    [ -n "$ids" ] || return 0
    info "localAIStack reach — every registered engine, compared across engines..."
    local id entry re pe sig sigs="" n=0 engines
    while IFS= read -r id; do
        entry=$(registry_get "$id" 2>/dev/null || true)
        re=$(echo "$entry" | python3 -c "import json,sys; print(json.load(sys.stdin).get('re_url',''))" 2>/dev/null || true)
        pe=$(echo "$entry" | python3 -c "import json,sys; print(json.load(sys.stdin).get('pe_url',''))" 2>/dev/null || true)
        # The localAI-owned slice of each engine: machines named localai/*, and
        # sensor sources named localai/* with their regions. Slot sources (a
        # `slot` name segment, e.g. localai/health/slot/pulse) appear on their
        # own schedule and are left out, as in every byte comparison (#518).
        sig=$(CI_LIB="$CI_DIR/scripts/lib" python3 - "$re" "$pe" <<'PYEOF' 2>/dev/null || echo "unreadable"
import json, os, re, sys, urllib.request
sys.path.insert(0, os.environ["CI_LIB"])
import re_tls  # the lane's mTLS when RE_TLS=on (#668); nothing otherwise
re_tls.install_lane_opener()
def get(url):
    with urllib.request.urlopen(url, timeout=5) as r:
        return json.loads(r.read().decode())
re_url, pe_url = sys.argv[1:]
machines = sorted(m.get("name", "") for m in get(f"{re_url}/api/machines").get("machines", [])
                  if str(m.get("name", "")).startswith("localai/"))
sources = sorted(f"{s.get('name')}@{(s.get('region') or {}).get('offset')}"
                 for s in get(f"{pe_url}/api/sources").get("sources", [])
                 if s.get("type") == "sensor" and str(s.get("name", "")).startswith("localai/")
                 and not re.search(r"(^|/)slot(/|$)", str(s.get("name", ""))))
print(f"{len(machines)} machines, {len(sources)} sensors | " + ",".join(machines) + " | " + ",".join(sources))
PYEOF
)
        if [ "$sig" = "unreadable" ]; then
            add_warn "localAIStack reach: $id unreadable"; warn "$id: localAI slice unreadable"
            continue
        fi
        case "$sig" in
            "0 machines, 0 sensors"*) add_warn "localAIStack did not reach $id"; warn "$id: no localAI machines or sensors" ;;
            *) ok "$id: ${sig%% |*} from localAIStack" ;;
        esac
        sigs+="$sig"$'\n'; n=$((n + 1))
    done < <(echo "$ids")
    if [ "$n" -gt 1 ]; then
        if [ "$(printf '%s' "$sigs" | sort -u | grep -c .)" -eq 1 ]; then
            ok "localAIStack slice identical on all $n engines"
        else
            add_warn "localAIStack slice differs across engines (RealityEngine_CI#363)"
            warn "localAIStack machines/sensors differ across engines:"
            printf '%s' "$sigs" | sed 's/ | .*//; s/^/    /'
        fi
    fi
    engines=$(las_get /health -sf --max-time 10 2>/dev/null \
        | python3 -c "import json,sys; print(' '.join(sorted(json.load(sys.stdin).get('bridge_engines') or [])))" 2>/dev/null || true)
    if [ "$engines" = "$(echo "$ids" | sort | tr '\n' ' ' | sed 's/ $//')" ]; then
        ok "localAIStack addresses: $engines"
    else
        add_warn "localAIStack addresses '${engines:-?}', instance registry lists '$(echo "$ids" | tr '\n' ' ')'"
        warn "localAIStack bridge_engines does not match the instance registry"
    fi
}

configure_localai_bridge_targets() {
    # RE_URL/PE_URL are localAIStack's fallback only. Whenever the instance
    # registry lists engines, localAI reads it through RE_REGISTRY_URL and
    # addresses every one of them, holding engines in parity to agree
    # (localAIStack core/engine_fanout.py, RealityEngine_CI#363); a live
    # RE_URL/PE_URL no longer wins over the registry. verify_localai_reach
    # checks the result after localAI starts.
    if [ "$MULTI_ENGINE_MODE" = true ]; then
        # The fallback follows the lane: with RE_TLS=on the instances serve
        # https and their certificates name HOST_IP, not host.docker.internal.
        local _bridge_host=host.docker.internal
        lane_tls_enabled && _bridge_host="$HOST_IP"
        _localai_bridge_urls=$(python3 - "$REGISTRY_FILE" "$(lane_tls_scheme)" "$_bridge_host" <<'PYEOF'
import json
import sys

try:
    with open(sys.argv[1]) as f:
        instances = json.load(f).get("instances", [])
    scheme, host = sys.argv[2], sys.argv[3]
    first = instances[0] if instances else {}
    re_port = first.get("re_port")
    pe_port = first.get("pe_port")
    if re_port and pe_port:
        print(f"{scheme}://{host}:{re_port} {scheme}://{host}:{pe_port}")
except Exception:
    pass
PYEOF
)
        if [ -n "$_localai_bridge_urls" ]; then
            read -r LOCALAI_RE_URL LOCALAI_PE_URL <<< "$_localai_bridge_urls"
        else
            add_warn "Could not derive localAIStack RE/PE bridge URLs from registry"
            return
        fi
    else
        LOCALAI_RE_URL="${LOCALAI_RE_URL:-https://host.docker.internal:5001}"
        LOCALAI_PE_URL="${LOCALAI_PE_URL:-https://host.docker.internal:3004}"
    fi

    export RE_URL="$LOCALAI_RE_URL"
    export PE_URL="$LOCALAI_PE_URL"
    export RE_SSL_VERIFY="${RE_SSL_VERIFY:-false}"
    info "localAIStack bridge target — RE: $RE_URL  PE: $PE_URL"
}

generate_prometheus_file_sd() {
    mkdir -p "$PROMETHEUS_FILE_SD_DIR"
    # The asset workflow's targets (localAssetStorageStack ROADMAP phase 10,
    # #723): the lifecycle's /metrics on its free host port and Manager's
    # instantiation metrics, when --assets started the stack; none otherwise.
    python3 - "$REGISTRY_FILE" \
        "$PROMETHEUS_FILE_SD_DIR/reality-engine-targets.json" \
        "$PROMETHEUS_FILE_SD_DIR/perception-engine-targets.json" \
        "$PROMETHEUS_FILE_SD_DIR/asset-workflow-targets.json" "${ASSETS_LIFECYCLE_URL:-}" <<'PYEOF'
import json
import pathlib
import sys
from urllib.parse import urlparse

registry_path = pathlib.Path(sys.argv[1])
re_path = pathlib.Path(sys.argv[2])
pe_path = pathlib.Path(sys.argv[3])
asset_path = pathlib.Path(sys.argv[4])
lifecycle_url = sys.argv[5]
asset_targets = []
if lifecycle_url:
    asset_targets = [
        {"targets": [f"host.docker.internal:{urlparse(lifecycle_url).port}"],
         "labels": {"component": "lifecycle", "__metrics_path__": "/metrics", "source": "assets"}},
        {"targets": ["host.docker.internal:3001"],
         "labels": {"component": "manager-instantiation", "__metrics_path__": "/api/instantiation/metrics", "source": "assets"}},
    ]
asset_path.write_text(json.dumps(asset_targets, indent=2) + "\n")
allowed = {"scala", "cpp", "lsp", "rust", "go"}
re_targets = []
pe_targets = []

try:
    registry = json.loads(registry_path.read_text())
except Exception:
    registry = {"instances": []}

for inst in registry.get("instances", []):
    runtime = str(inst.get("runtime", "")).lower()
    if runtime not in allowed:
        continue
    iid = inst.get("id", runtime)
    re_port = inst.get("re_port")
    pe_port = inst.get("pe_port")
    if re_port:
        re_targets.append({
            "targets": [f"host.docker.internal:{int(re_port)}"],
            "labels": {
                "runtime": runtime,
                "engine": runtime,
                "instance": iid,
                "component": "reality-engine",
                "source": "registry"
            }
        })
    if pe_port:
        pe_targets.append({
            "targets": [f"host.docker.internal:{int(pe_port)}"],
            "labels": {
                "runtime": runtime,
                "engine": runtime,
                "instance": iid,
                "component": "perception-engine",
                "source": "registry"
            }
        })

re_path.write_text(json.dumps(re_targets, indent=2) + "\n")
pe_path.write_text(json.dumps(pe_targets, indent=2) + "\n")
print(f"{len(re_targets)} RE targets, {len(pe_targets)} PE targets, {len(asset_targets)} asset-workflow targets")
PYEOF
}

start_bridge_metrics_exporter() {
    command -v node >/dev/null 2>&1 || { add_warn "Bridge metrics exporter skipped — node is not on PATH"; return 0; }
    # Lane TLS (#730): /metrics over TLS 1.3 with a lane client certificate
    # required (Prometheus presents its own), and the exporter's own calls on the
    # lane's mTLS (scripts/bridge-metrics-exporter.mjs, mcp/src/lane-tls.js).
    # Probed by name, not by its bind address: 0.0.0.0 is no certificate's name
    # (the lane checks it), and every lane certificate names localhost.
    local probe_host="$BRIDGE_METRICS_HOST"
    case "$probe_host" in 0.0.0.0|::|"[::]") probe_host=localhost ;; esac
    local url
    url="$(lane_tls_scheme)://${probe_host}:${BRIDGE_METRICS_PORT}"
    local -a bridge_env=()
    if lane_tls_enabled; then
        lane_tls_issue_instance bridge-metrics "" "$HOST_IP" || die "bridge metrics: certificate issue failed (RE_TLS=on)"
        bridge_env=(RE_TLS_CERT="$INST_TLS_CERT" RE_TLS_KEY="$INST_TLS_KEY" RE_TLS_CA="$INST_TLS_CA" RE_TLS_CRL="$INST_TLS_CRL")
    fi
    if pid_alive "$BRIDGE_METRICS_PID_FILE" && obs_get "$url/healthz" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
        BRIDGE_METRICS_STARTED=true
        ok "AI bridge metrics already running: $url/metrics"
        return 0
    fi

    local blocker
    blocker="$(port_listener_pid "$BRIDGE_METRICS_PORT")"
    if [ -n "$blocker" ]; then
        if obs_get "$url/healthz" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
            BRIDGE_METRICS_STARTED=true
            ok "AI bridge metrics reachable on existing listener: $url/metrics"
        else
            add_warn "AI bridge metrics port $BRIDGE_METRICS_PORT is in use by PID $blocker"
        fi
        return 0
    fi

    info "Starting AI bridge metrics exporter on $url/metrics..."
    # The exporter starts here, before the OpenClaw block below reads
    # _ocs_token, so it gets the env file and reads the token at scrape time.
    # Passing ${_ocs_token} here always passed an empty token: /v1/models
    # answered 401 and the model count read 0.
    (
      cd "$CI_DIR"
      BRIDGE_METRICS_HOST="$BRIDGE_METRICS_HOST" \
      BRIDGE_METRICS_PORT="$BRIDGE_METRICS_PORT" \
      BRIDGE_METRICS_LEDGER="$BRIDGE_METRICS_LEDGER" \
      OPENCLAW_GATEWAY_URL="${OPENCLAW_GATEWAY_URL:-http://127.0.0.1:${OCS_GW_PORT:-18789}}" \
      OPENCLAW_GATEWAY_TOKEN="${OPENCLAW_GATEWAY_TOKEN:-}" \
      OPENCLAW_ENV_FILE="$OCS_DIR/.env" \
      LOCALAI_API_URL="${LOCALAI_API_URL:-$(lane_tls_scheme)://localhost:4000}" \
      QDRANT_URL="${QDRANT_URL:-$(lane_tls_scheme)://localhost:4333}" \
      OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-$(lane_ollama_url host)}" \
      nohup env ${bridge_env[@]+"${bridge_env[@]}"} node scripts/bridge-metrics-exporter.mjs > "$BRIDGE_METRICS_LOG_FILE" 2>&1 &
      echo $! > "$BRIDGE_METRICS_PID_FILE"
    )
    local n=0
    while [ "$n" -lt 20 ] && ! obs_get "$url/healthz" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; do n=$((n+1)); echo -n "."; sleep 2; done
    if obs_get "$url/healthz" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
        ok "AI bridge metrics health ready$(lane_tls_enabled && echo ' (TLS 1.3, mTLS)')"
        BRIDGE_METRICS_STARTED=true
    else
        add_warn "AI bridge metrics exporter did not become healthy — see $BRIDGE_METRICS_LOG_FILE"
    fi
}

start_observability_stack() {
    local target_summary
    target_summary="$(generate_prometheus_file_sd 2>/tmp/prometheus_file_sd_err.log)" || \
        add_warn "Prometheus file_sd generation failed — $(cat /tmp/prometheus_file_sd_err.log 2>/dev/null)"
    [ -n "$target_summary" ] && info "Prometheus registry targets: $target_summary"

    start_bridge_metrics_exporter

    info "Starting Prometheus + Grafana + Promtail..."
    # shellcheck disable=SC2046  # obs_fronts prints service names, split on purpose
    (cd "$CI_DIR" && obs_compose up -d --remove-orphans --force-recreate prometheus grafana promtail \
        $(obs_fronts prometheus grafana) \
        2>/tmp/observability_start_err.log) > /dev/null || {
        add_warn "Prometheus/Grafana/Promtail startup failed — $(tail -5 /tmp/observability_start_err.log 2>/dev/null)"
        return 0
    }

    local obs_scheme
    obs_scheme="$(lane_tls_scheme)"
    if wait_container_ready "Prometheus" reality-engine-prometheus \
        "$obs_scheme://localhost:9090/-/ready" "$obs_scheme://localhost:9090" 45; then
        PROMETHEUS_STARTED=true
    else
        write_container_health_diagnostics "Prometheus" reality-engine-prometheus \
            "$obs_scheme://localhost:9090/-/ready" /tmp/realityengine-prometheus-health-diagnostics.log
        add_warn "Prometheus did not become ready — dockerHealth=$(docker_health_status reality-engine-prometheus) hostHttp=$(obs_get "$obs_scheme://localhost:9090/-/ready" -sS -o /dev/null -w '%{http_code}' --max-time 3 2>/dev/null || true) lastHealth='$(docker_last_health_output reality-engine-prometheus)' diagnostics: /tmp/realityengine-prometheus-health-diagnostics.log"
    fi

    if wait_container_ready "Grafana" reality-engine-grafana \
        "$obs_scheme://localhost:3002/api/health" "$obs_scheme://localhost:3002" 45; then
        GRAFANA_STARTED=true
    else
        write_container_health_diagnostics "Grafana" reality-engine-grafana \
            "$obs_scheme://localhost:3002/api/health" /tmp/realityengine-grafana-health-diagnostics.log
        add_warn "Grafana did not become healthy — dockerHealth=$(docker_health_status reality-engine-grafana) hostHttp=$(obs_get "$obs_scheme://localhost:3002/api/health" -sS -o /dev/null -w '%{http_code}' --max-time 3 2>/dev/null || true) lastHealth='$(docker_last_health_output reality-engine-grafana)' diagnostics: /tmp/realityengine-grafana-health-diagnostics.log"
    fi

    local promtail_status
    promtail_status="$(docker_health_status reality-engine-promtail)"
    if [ "$promtail_status" = "healthy" ] || [ "$promtail_status" = "running" ]; then
        ok "Promtail running: dockerHealth=$promtail_status"
    else
        add_warn "Promtail is not running — dockerHealth=$promtail_status; native log dashboards may show No Data"
    fi
}

validate_metrics_surfaces() {
    info "Validating RE metric surfaces..."
    set +e
    if [ "$MULTI_ENGINE_MODE" = true ] && [ -f "$REGISTRY_FILE" ]; then
        # A process substitution, not a pipe: add_warn in a piped loop ran in a
        # subshell, so a metrics surface that failed was never reported.
        while IFS='|' read -r _id _component _url; do
            _bytes=$(obs_get "$_url" -sf --max-time 4 2>/dev/null | wc -c | tr -d ' ')
            if [ "${_bytes:-0}" -gt 0 ]; then
                ok "$_id $_component metrics non-empty ($_bytes bytes)"
            else
                add_warn "$_id $_component metrics empty or unavailable at $_url"
            fi
        done < <(python3 - "$REGISTRY_FILE" <<'PYEOF'
import json
import sys
with open(sys.argv[1]) as f:
    instances = json.load(f).get("instances", [])
for inst in instances:
    iid = inst.get("id", "?")
    if inst.get("re_url"):
        print(f"{iid}|RE|{inst['re_url']}/api/metrics")
PYEOF
)
    else
        for _url in "https://localhost:5001/api/metrics"; do
            _bytes=$(curl -skf --max-time 4 "$_url" 2>/dev/null | wc -c | tr -d ' ')
            if [ "${_bytes:-0}" -gt 0 ]; then
                ok "Metrics non-empty at $_url ($_bytes bytes)"
            else
                add_warn "Metrics empty or unavailable at $_url"
            fi
        done
    fi
    set -e
}

load_full_corpus_after_stack_completion() {
    [ "$MACHINE_CORPUS" = "standard-deployment" ] || return 0
    [ "$POST_START_FULL_CORPUS" = "seed" ] || return 0
    [ "$MACHINE_LOAD" != "none" ] || { info "Full corpus post-load skipped because --machine-load=none"; return 0; }
    [ -x "$FULL_MACHINES_DIR/scripts/seed-machines.sh" ] || {
        add_warn "Full corpus post-load skipped — seed script missing at $FULL_MACHINES_DIR/scripts/seed-machines.sh"
        return 0
    }

    info "Post-start full corpus load: seeding ${_FULL_MACHINE_CORPUS_COUNT:-?} machine(s) from $FULL_MACHINES_DIR"
    if [ "$MULTI_ENGINE_MODE" = true ] && [ -f "$REGISTRY_FILE" ]; then
        while IFS= read -r _inst_id; do
            _inst_entry=$(registry_get "$_inst_id" 2>/dev/null || true)
            _re_url=$(echo "$_inst_entry" \
                | python3 -c "import json,sys; print(json.load(sys.stdin).get('re_url',''))" 2>/dev/null || true)
            _pe_url=$(echo "$_inst_entry" \
                | python3 -c "import json,sys; print(json.load(sys.stdin).get('pe_url',''))" 2>/dev/null || true)
            [ -z "$_re_url" ] && continue
            info "Full corpus seed → $_inst_id ($_re_url)..."
            bash "$FULL_MACHINES_DIR/scripts/seed-machines.sh" --re-only "$_re_url" \
                > "/tmp/corpus_full_seed_${_inst_id}.log" 2>&1 \
                && ok "Full corpus seeded ($_inst_id)" \
                || add_warn "Full corpus seed to $_inst_id completed with errors — check /tmp/corpus_full_seed_${_inst_id}.log"
            if [ "$PE_SOURCE_BOOTSTRAP" = "auto" ] && [ -n "$_pe_url" ]; then
                info "PE source refresh after full corpus → $_inst_id ($_pe_url)..."
                bash "$CI_DIR/scripts/pe-source-bootstrap.sh" "$_pe_url" \
                    >> "/tmp/corpus_full_seed_${_inst_id}.log" 2>&1 \
                    || add_warn "PE source refresh after full corpus for $_inst_id had errors"
            fi
        done < <(registry_ids 2>/dev/null)
    else
        info "Full corpus seed → Docker RE (https://localhost:5001)..."
        bash "$FULL_MACHINES_DIR/scripts/seed-machines.sh" --re-only \
            "https://localhost:5001" > /tmp/corpus_full_seed.log 2>&1 \
            && ok "Full corpus seeded (see /tmp/corpus_full_seed.log)" \
            || add_warn "Full corpus seeding completed with errors — check /tmp/corpus_full_seed.log"
        if [ "$PE_SOURCE_BOOTSTRAP" = "auto" ]; then
            info "PE source refresh after full corpus..."
            bash "$CI_DIR/scripts/pe-source-bootstrap.sh" "https://localhost:3004" \
                >> /tmp/corpus_full_seed.log 2>&1 \
                || add_warn "PE source refresh after full corpus completed with errors"
        fi
    fi
}

# ── Colours + helpers ─────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

ok()   { echo -e "${GREEN}✓${NC} $*"; }
info() { echo -e "${YELLOW}ℹ${NC} $*"; }
warn() { echo -e "${RED}⚠${NC} $*"; }
hdr()  { echo -e "\n${CYAN}${BOLD}─── $* ───${NC}"; }
die()  {
    echo -e "\n${RED}✗  FATAL:${NC} $*\n"
    # Refused before the preflight passed: the running universe's stamp stands.
    if declare -F universe_stamp_abandon >/dev/null; then
        universe_stamp_abandon "$CI_DIR/.universe-engine-selection"
    fi
    exit 1
}

WARNS=()
add_warn() { WARNS+=("$*"); }

source "$CI_DIR/scripts/lib/fresh-start.sh"
source "$CI_DIR/scripts/lib/corpus-dimension.sh"
source "$CI_DIR/scripts/lib/ollama-models.sh"
# The Manager, MCP and the bridge exporter run on Node: establish it rather than
# inherit the terminal's (RealityEngine_Machines#126).
source "$CI_DIR/scripts/lib/node-env.sh"
# Lane TLS (#668, #732): certificates per instance, and the RE_TLS switch.
source "$CI_DIR/scripts/lib/lane-tls.sh"

# localAIStack's compose, with its lane TLS overlay when the lane is on
# (localAIStack docker-compose.tls.yml, #172): Qdrant, Redis and the API on TLS
# 1.3 with mTLS, certificates from lane_tls_localai, Ollama through its TLS
# front. COMPOSE_FILE is set for this call only; CI's own compose is unaffected.
#
# localAI is a Lamport clock participant of its own (localAIStack#140, #600):
# LOCALAI_INSTANCE_UUID, allocated once per start as <lane>/localai and kept
# across universes, reaches every compose call. Its lock and marks live in its
# state directory, on the stack's state bind mount.
LOCALAI_INSTANCE_UUID="${LOCALAI_INSTANCE_UUID:-}"
localai_instance_uuid() {
    [ -n "$LOCALAI_INSTANCE_UUID" ] && return 0
    [ "$DRY_RUN" = true ] && return 0
    local lane=docker
    [ -n "$ENGINES" ] && lane=native
    LOCALAI_INSTANCE_UUID=$(instance_uuid_allocate "$lane" localai) \
        || die "localai: clock participant UUID allocation failed"
    export LOCALAI_INSTANCE_UUID
}
las_compose() {
    localai_instance_uuid
    if lane_tls_enabled; then
        COMPOSE_FILE=docker-compose.yml:docker-compose.tls.yml \
        LOCALAI_TLS_DIR="${LANE_TLS_LOCALAI_DIR:-${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/localai/tls}" \
        LOCALAI_OLLAMA_URL="$(lane_ollama_url docker)" \
            docker compose "$@"
    else
        docker compose "$@"
    fi
}

# obs_compose: CI's own compose for the observability services (loki,
# prometheus, grafana, promtail), with their lane TLS overlay when the lane is on
# (docker-compose.observability-tls.yml, #730). Only those services go through it.
obs_compose() {
    if lane_tls_enabled; then
        COMPOSE_FILE=docker-compose.yml:docker-compose.observability-tls.yml \
        OBS_TLS_DIR="${LANE_TLS_OBS_DIR:-${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/observability/tls}" \
            docker compose "$@"
    else
        docker compose "$@"
    fi
}

# obs_fronts SERVICE...: the OpenSSL fronts of these Go services when the lane
# is on (docker-compose.observability-tls.yml, #729); nothing otherwise.
obs_fronts() {
    lane_tls_enabled || return 0
    local s
    for s in "$@"; do printf '%s-front ' "$s"; done
}

# obs_get URL [curl args...]: GET a lane surface (an engine's metrics,
# Prometheus, Grafana, the bridge exporter): over the lane's mTLS when it is on,
# plain curl otherwise.
obs_get() {
    local url="$1"; shift
    if lane_tls_enabled; then lane_curl_get "$url" "$@"; else curl "$@" "$url"; fi
}

# las_get PATH [curl args...]: GET from the localAIStack API, over the lane's
# mTLS when it is on.
las_get() {
    local path="$1"; shift
    if lane_tls_enabled; then
        lane_curl_get "https://localhost:4000$path" "$@"
    else
        curl "$@" "http://localhost:4000$path"
    fi
}
establish_node || add_warn "Node ${RE_NODE_VERSION} could not be established via nvm; using $(command -v node || echo none)"


poll_http() {
    local url="$1" label="$2" max="${3:-30}" flags="${4:--sf}"
    local n=0
    while [ "$n" -lt "$max" ]; do
        if curl $flags "$url" > /dev/null 2>&1; then
            ok "$label"
            return 0
        fi
        n=$((n+1)); echo -n "."; sleep 2
    done
    echo ""; return 1
}

# poll_http for a surface on the lane's TLS (#668): verified against the lane CA,
# with the harness certificate, through a TLS 1.3-capable curl.
poll_lane() {
    local url="$1" label="$2" max="${3:-30}"
    local n=0
    while [ "$n" -lt "$max" ]; do
        if lane_curl_get "$url" -sf -o /dev/null > /dev/null 2>&1; then
            ok "$label"
            return 0
        fi
        n=$((n+1)); echo -n "."; sleep 2
    done
    echo ""; return 1
}

docker_health_status() {
    local container="$1"
    docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' \
        "$container" 2>/dev/null || echo "missing"
}

docker_last_health_output() {
    local container="$1"
    { docker inspect "$container" 2>/dev/null || echo "[]"; } | python3 -c '
import json
import sys
try:
    data = json.load(sys.stdin)
    if not data:
        print("container inspect unavailable")
        raise SystemExit(0)
    health = data[0].get("State", {}).get("Health", {})
    log = health.get("Log") or []
    if not log:
        print("no healthcheck log")
    else:
        last = log[-1]
        output = (last.get("Output") or "").strip().replace("\n", " ")
        print("exit=%s start=%s end=%s output=%s" % (
            last.get("ExitCode"),
            last.get("Start"),
            last.get("End"),
            output))
except Exception as exc:
    print("healthcheck log unavailable: %s" % exc)
'
}

write_container_health_diagnostics() {
    local label="$1" container="$2" host_url="$3" diag_file="$4"
    {
        echo "$label readiness diagnostics"
        echo "container: $container"
        echo "dockerHealth: $(docker_health_status "$container")"
        echo "hostUrl: $host_url"
        echo "hostHttp: $(curl -sS -o /dev/null -w '%{http_code}' --max-time 3 "$host_url" 2>/dev/null || true)"
        echo "lastHealthcheck: $(docker_last_health_output "$container")"
        echo
        echo "recent logs:"
        docker logs --tail 40 "$container" 2>&1 || true
    } > "$diag_file"
}

wait_container_ready() {
    local label="$1" container="$2" host_url="$3" display_url="$4" max="${5:-45}"
    local n=0 status
    while [ "$n" -lt "$max" ]; do
        status="$(docker_health_status "$container")"
        if [ "$status" = "healthy" ] && obs_get "$host_url" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
            ok "$label ready: $display_url"
            return 0
        fi
        n=$((n+1)); echo -n "."; sleep 2
    done
    echo ""
    return 1
}

pid_alive() {
    local pid_file="$1"
    [ -f "$pid_file" ] || return 1
    local pid
    pid="$(cat "$pid_file" 2>/dev/null || true)"
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

port_listener_pid() {
    local port="$1"
    lsof -ti TCP:"$port" -sTCP:LISTEN 2>/dev/null | head -1 || true
}

configure_mcp_targets() {
    if [ "$MULTI_ENGINE_MODE" = true ]; then
        export RE_REGISTRY_URL="${RE_REGISTRY_URL:-$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json}"
        unset RE_URL PE_URL REALITY_ENGINE_URL PERCEPTION_ENGINE_URL
    else
        export RE_URL="${RE_URL:-https://localhost:5001}"
        export PE_URL="${PE_URL:-https://localhost:3004}"
        export RE_MCP_INSECURE_TLS="${RE_MCP_INSECURE_TLS:-1}"
    fi
}

ensure_mcp_dependencies() {
    [ -f "$CI_DIR/mcp/package.json" ] || { add_warn "MCP package missing: $CI_DIR/mcp/package.json"; return 1; }
    if [ ! -d "$CI_DIR/mcp/node_modules/@modelcontextprotocol/sdk" ]; then
        info "Installing MCP gateway dependencies..."
        (cd "$CI_DIR/mcp" && npm install --omit=dev --no-audit --no-fund --package-lock=false > /tmp/realityengine-mcp-npm-install.log 2>&1) || {
            add_warn "MCP dependency install failed — see /tmp/realityengine-mcp-npm-install.log"
            return 1
        }
    fi
}

# mcp_probe URL [curl args]: GET the MCP gateway, over the lane's mTLS when on.
mcp_probe() {
    local u="$1"; shift
    if lane_tls_enabled; then lane_curl_get "$u" -sf --max-time 3 -o /dev/null "$@" >/dev/null 2>&1
    else curl -sf --max-time 3 -o /dev/null "$@" "$u" >/dev/null 2>&1; fi
}

start_mcp_http_service() {
    [ "$MCP_HTTP_ENABLED" = "true" ] || { info "MCP HTTP: skipped (MCP_HTTP_ENABLED=false)"; return 0; }
    command -v node >/dev/null 2>&1 || { add_warn "MCP HTTP skipped — node is not on PATH"; return 0; }
    ensure_mcp_dependencies || return 0
    configure_mcp_targets

    # Lane TLS (#730): the gateway serves TLS 1.3 with mTLS and calls the
    # engines with its own certificate (mcp/src/lane-tls.js); it is probed with
    # the harness certificate.
    local url
    url="$(lane_tls_scheme)://${RE_MCP_HTTP_HOST}:${RE_MCP_HTTP_PORT}"
    local -a mcp_tls_env=()
    if lane_tls_enabled; then
        lane_tls_issue_instance re-mcp "" "$HOST_IP" || die "re-mcp: certificate issue failed (RE_TLS=on)"
        mcp_tls_env=(RE_TLS_CERT="$INST_TLS_CERT" RE_TLS_KEY="$INST_TLS_KEY" RE_TLS_CA="$INST_TLS_CA" RE_TLS_CRL="$INST_TLS_CRL")
    fi
    if pid_alive "$MCP_HTTP_PID_FILE" && mcp_probe "$url/healthz"; then
        MCP_HTTP_STARTED=true
        ok "MCP HTTP already running: $url/mcp"
        return 0
    fi

    local blocker
    blocker="$(port_listener_pid "$RE_MCP_HTTP_PORT")"
    if [ -n "$blocker" ]; then
        if mcp_probe "$url/healthz"; then
            MCP_HTTP_STARTED=true
            ok "MCP HTTP reachable on existing listener: $url/mcp"
        else
            add_warn "MCP HTTP port $RE_MCP_HTTP_PORT is in use by PID $blocker, but /healthz did not respond"
        fi
        return 0
    fi

    local acs_key_file="${RE_ACS_MASTER_KEY_FILE:-$RE_SECRETS_DIR/RealityEngine_CI/acs-master.key}"
    if [ ! -f "$acs_key_file" ]; then
        mkdir -p "$(dirname "$acs_key_file")"
        openssl rand -hex 32 > "$acs_key_file"
        chmod 600 "$acs_key_file"
    fi
    local acs_url="${RE_MCP_ACS_URL:-$(lane_tls_scheme)://127.0.0.1:${VIZ_PORT:-3001}/api/acs}"
    info "Starting MCP HTTP gateway on $url/mcp (ACS Guardian: $acs_url)..."
    (
      cd "$CI_DIR"
      RE_REGISTRY_URL="${RE_REGISTRY_URL:-}" \
      RE_URL="${RE_URL:-}" \
      PE_URL="${PE_URL:-}" \
      RE_MCP_ACS_URL="$acs_url" \
      RE_ACS_MASTER_KEY_FILE="$acs_key_file" \
      RE_MCP_INSECURE_TLS="${RE_MCP_INSECURE_TLS:-}" \
      RE_MCP_HTTP_HOST="$RE_MCP_HTTP_HOST" \
      RE_MCP_HTTP_PORT="$RE_MCP_HTTP_PORT" \
      nohup env ${mcp_tls_env[@]+"${mcp_tls_env[@]}"} node mcp/src/http-server.js > "$MCP_HTTP_LOG_FILE" 2>&1 &
      echo $! > "$MCP_HTTP_PID_FILE"
    )
    local n=0
    while [ "$n" -lt 20 ] && ! mcp_probe "$url/healthz"; do n=$((n+1)); echo -n "."; sleep 2; done
    if mcp_probe "$url/healthz"; then
        ok "MCP HTTP health ready$(lane_tls_enabled && echo ' (TLS 1.3, mTLS)')"
        MCP_HTTP_STARTED=true
    else
        add_warn "MCP HTTP gateway did not become healthy — see $MCP_HTTP_LOG_FILE"
    fi
}

start_openapi_swagger_service() {
    [ "$OPENAPI_SWAGGER_ENABLED" = "true" ] || { info "OpenAPI Swagger: skipped (OPENAPI_SWAGGER_ENABLED=false)"; return 0; }
    [ -f "$CI_DIR/docs/openapi/index.html" ] || { add_warn "Swagger portal missing; run bash scripts/generate-openapi.sh"; return 0; }

    # Lane TLS (#730): the portal serves TLS 1.3 to the browser (server TLS: a
    # browser-facing page) with its own certificate, and its "Try it" proxy
    # presents that certificate to the engines (re_tls's lane context).
    local url
    url="$(lane_tls_scheme)://${OPENAPI_SWAGGER_HOST}:${OPENAPI_SWAGGER_PORT}"
    local -a portal_env=()
    if lane_tls_enabled; then
        lane_tls_issue_instance openapi-portal "" "$HOST_IP" || die "OpenAPI portal: certificate issue failed (RE_TLS=on)"
        portal_env=(OPENAPI_TLS_CERT="$INST_TLS_CERT" OPENAPI_TLS_KEY="$INST_TLS_KEY"
                    RE_HARNESS_TLS_CERT="$INST_TLS_CERT" RE_HARNESS_TLS_KEY="$INST_TLS_KEY")
    fi
    if pid_alive "$OPENAPI_SWAGGER_PID_FILE" && obs_get "$url/" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
        OPENAPI_SWAGGER_STARTED=true
        ok "OpenAPI Swagger already running: $url/"
        return 0
    fi

    local blocker
    blocker="$(port_listener_pid "$OPENAPI_SWAGGER_PORT")"
    if [ -n "$blocker" ]; then
        if obs_get "$url/" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
            OPENAPI_SWAGGER_STARTED=true
            ok "OpenAPI Swagger reachable on existing listener: $url/"
        else
            add_warn "OpenAPI Swagger port $OPENAPI_SWAGGER_PORT is in use by PID $blocker, but portal did not respond"
        fi
        return 0
    fi

    info "Starting OpenAPI Swagger portal on $url/..."
    (
      cd "$CI_DIR"
      RE_REGISTRY_PATH="$REGISTRY_FILE" \
      OPENAPI_SWAGGER_HOST="$OPENAPI_SWAGGER_HOST" \
      nohup env ${portal_env[@]+"${portal_env[@]}"} bash scripts/serve-openapi.sh "$OPENAPI_SWAGGER_PORT" > "$OPENAPI_SWAGGER_LOG_FILE" 2>&1 &
      echo $! > "$OPENAPI_SWAGGER_PID_FILE"
    )
    local n=0
    while [ "$n" -lt 20 ] && ! obs_get "$url/" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; do n=$((n+1)); echo -n "."; sleep 2; done
    if obs_get "$url/" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
        ok "OpenAPI Swagger portal ready$(lane_tls_enabled && echo ' (TLS 1.3)')"
        OPENAPI_SWAGGER_STARTED=true
    else
        add_warn "OpenAPI Swagger portal did not become healthy — see $OPENAPI_SWAGGER_LOG_FILE"
    fi
}

validate_mcp_and_openapi() {
    set +e
    if [ "$MCP_HTTP_ENABLED" = "true" ]; then
        local mcp_url
        mcp_url="$(lane_tls_scheme)://${RE_MCP_HTTP_HOST}:${RE_MCP_HTTP_PORT}"
        local openai_profile_status="/tmp/realityengine-openai-mcp-profile-check.json"
        if mcp_probe "$mcp_url/healthz"; then
            ok "MCP HTTP health: $mcp_url/healthz"
        else
            add_warn "MCP HTTP /healthz unavailable at $mcp_url/healthz"
        fi
        if (cd "$CI_DIR/mcp" && RE_REGISTRY_URL="${RE_REGISTRY_URL:-}" RE_URL="${RE_URL:-}" PE_URL="${PE_URL:-}" RE_MCP_INSECURE_TLS="${RE_MCP_INSECURE_TLS:-}" npm run -s list-tools >/tmp/realityengine-mcp-tools.txt 2>&1); then
            ok "MCP tool catalogue available"
        else
            add_warn "MCP tool catalogue check failed — see /tmp/realityengine-mcp-tools.txt"
        fi
        local init_body='{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"realityengine-startup","version":"1.0.0"}}}'
        local init_code
        if lane_tls_enabled; then
            init_code="$(lane_curl_get "$mcp_url/mcp" -sS --max-time 5 -o /tmp/realityengine-mcp-init.json -w '%{http_code}' -X POST -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' -d "$init_body" 2>/tmp/realityengine-mcp-init.err || echo 000)"
        else
            init_code="$(curl -sS --max-time 5 -o /tmp/realityengine-mcp-init.json -w '%{http_code}' -X POST "$mcp_url/mcp" -H 'content-type: application/json' -H 'accept: application/json, text/event-stream' -d "$init_body" 2>/tmp/realityengine-mcp-init.err || echo 000)"
        fi
        case "$init_code" in
            2*) ok "MCP Streamable HTTP initialize accepted" ;;
            *)  add_warn "MCP Streamable HTTP initialize failed (HTTP $init_code) — see /tmp/realityengine-mcp-init.json" ;;
        esac
        if (cd "$CI_DIR/mcp" && npm run -s manifest:check >/tmp/realityengine-mcp-manifest-check.txt 2>&1 && npm run -s openai-profile:check >/tmp/realityengine-openai-mcp-profile-check.txt 2>&1); then
            ok "OpenAI MCP profile matches manifest"
            python3 - "$openai_profile_status" <<'PYEOF'
import json, sys
with open(sys.argv[1], "w") as f:
    json.dump({"status": "passed", "profile": "mcp/openai-mcp-profile.json", "manifest": "mcp/manifest.json"}, f, indent=2)
PYEOF
        else
            add_warn "OpenAI MCP profile or manifest check failed — see /tmp/realityengine-openai-mcp-profile-check.txt and /tmp/realityengine-mcp-manifest-check.txt"
            python3 - "$openai_profile_status" <<'PYEOF'
import json, sys
with open(sys.argv[1], "w") as f:
    json.dump({"status": "failed", "profile": "mcp/openai-mcp-profile.json", "manifest": "mcp/manifest.json"}, f, indent=2)
PYEOF
        fi
    fi

    if [ "$OPENAPI_SWAGGER_ENABLED" = "true" ]; then
        local swagger_url
        swagger_url="$(lane_tls_scheme)://${OPENAPI_SWAGGER_HOST}:${OPENAPI_SWAGGER_PORT}"
        # Fetch, then match. `curl | grep -q` under pipefail failed whenever grep
        # matched early and exited: curl took SIGPIPE writing the rest of a
        # ~49 KB spec and the pipeline reported failure. `^openapi:` is line 1,
        # so a portal serving every spec warned "unavailable or invalid" on
        # roughly one probe in twenty (both specs in run 20261002T203945Z).
        swagger_serves() {  # <path> <extended-regex>
            local body
            body="$(obs_get "$swagger_url/$1" -sf --max-time 5)" || return 1
            grep -qE "$2" <<< "$body"
        }
        if obs_get "$swagger_url/" -sf --max-time 5 -o /dev/null >/dev/null 2>&1; then
            ok "Swagger portal available: $swagger_url/"
        else
            add_warn "Swagger portal unavailable at $swagger_url/"
        fi
        if swagger_serves cpp-re.yaml '^openapi:'; then
            ok "Swagger raw OpenAPI spec available: cpp-re.yaml"
        else
            add_warn "Swagger raw OpenAPI spec unavailable or invalid at $swagger_url/cpp-re.yaml"
        fi
        if swagger_serves scala-pe.yaml '^openapi:'; then
            ok "Swagger PE OpenAPI spec available: scala-pe.yaml"
        else
            add_warn "Swagger PE OpenAPI spec unavailable or invalid at $swagger_url/scala-pe.yaml"
        fi
        local swagger_runtime swagger_instance
        read -r swagger_runtime swagger_instance < <(python3 - "$REGISTRY_FILE" <<'PYEOF' 2>/dev/null || true
import json, sys
try:
    with open(sys.argv[1]) as f:
        registry = json.load(f)
except Exception:
    registry = {"instances": []}
for instance in registry.get("instances", []):
    runtime = instance.get("runtime")
    if runtime and instance.get("id") and instance.get("re_url") and instance.get("pe_url") and instance.get("status", "running") == "running":
        print(runtime, instance["id"])
        break
PYEOF
) || true
        if [ -n "${swagger_runtime:-}" ]; then
            # Specs list every running instance of their surface, by the
            # instance-scoped proxy route (#323); the first listed for a spec
            # is the first running instance of that spec's runtime.
            if swagger_serves "${swagger_runtime}-re.yaml" "url: ${swagger_url}/proxy/instance/${swagger_instance}/re"; then
                ok "Swagger RE spec uses same-origin instance proxy (${swagger_instance})"
            else
                add_warn "Swagger RE spec for ${swagger_runtime} does not expose same-origin proxy server"
            fi
            if swagger_serves "${swagger_runtime}-pe.yaml" "url: ${swagger_url}/proxy/instance/${swagger_instance}/pe"; then
                ok "Swagger PE spec uses same-origin instance proxy (${swagger_instance})"
            else
                add_warn "Swagger PE spec for ${swagger_runtime} does not expose same-origin proxy server"
            fi
            if obs_get "$swagger_url/proxy/instance/${swagger_instance}/re/api/health" -sf --max-time 5 -o /dev/null >/dev/null 2>&1; then
                ok "Swagger instance proxy executes against ${swagger_instance}"
            else
                add_warn "Swagger instance proxy execution failed for ${swagger_instance}"
            fi
            if obs_get "$swagger_url/proxy/${swagger_runtime}/re/api/health" -sf --max-time 5 -o /dev/null >/dev/null 2>&1; then
                ok "Swagger RE proxy executes against active ${swagger_runtime}"
            else
                add_warn "Swagger RE proxy execution failed for ${swagger_runtime}"
            fi
            if obs_get "$swagger_url/proxy/${swagger_runtime}/pe/api/health" -sf --max-time 5 -o /dev/null >/dev/null 2>&1; then
                ok "Swagger PE proxy executes against active ${swagger_runtime}"
            else
                add_warn "Swagger PE proxy execution failed for ${swagger_runtime}"
            fi
        else
            add_warn "Swagger proxy validation skipped: no active registry instance found in $REGISTRY_FILE"
        fi
    fi
    set -e
}

# ── C++ build-prerequisite validation (macOS toolchain + Boost) ────────────
# The native CPP engine builds via `make` (RealityEngine_CPP/start.sh), which
# needs two host prerequisites that have bitten us with cryptic mid-build
# "file not found" errors:
#   1. Boost headers (boost/asio.hpp)  — installed via `brew install boost`.
#   2. A COMPLETE libc++ from the active macOS SDK — the Command Line Tools'
#      bundled /usr/include/c++/v1 can be stale and missing umbrella headers
#      such as <atomic> / <cctype>.  The CPP Makefile anchors the build to the
#      SDK to dodge this, but if the SDK copy is also incomplete it still fails.
# We validate by compiling a tiny probe with the SAME flags the Makefile uses
# (SDK anchoring + Boost include), so a problem surfaces here with a clear
# remediation rather than deep inside `make`.  No-op when CPP is not selected.
validate_cpp_build_deps() {
    info "Validating C++ build prerequisites (libc++ headers + Boost)..."

    local cxx="${CXX:-c++}"
    command -v "$cxx" >/dev/null 2>&1 || cxx=g++
    command -v "$cxx" >/dev/null 2>&1 || {
        warn "No C++ compiler found on PATH."
        warn "  → Install the Xcode Command Line Tools:  xcode-select --install"
        return 1
    }

    # Boost include path (brew on macOS; rely on system path elsewhere).
    local boost_inc="" bp=""
    if command -v brew >/dev/null 2>&1; then
        bp="$(brew --prefix boost 2>/dev/null || true)"
        [ -n "$bp" ] && boost_inc="-I$bp/include"
    fi

    # macOS SDK anchoring — mirrors RealityEngine_CPP/Makefile so the probe
    # exercises exactly the include search order the real build will use.
    local sdk_flags="" sdkroot=""
    if [ "$(uname -s)" = "Darwin" ]; then
        sdkroot="$(xcrun --show-sdk-path 2>/dev/null || true)"
        [ -n "$sdkroot" ] && sdk_flags="-isysroot $sdkroot -isystem $sdkroot/usr/include/c++/v1"
    fi

    local probe errlog
    probe="$(mktemp -t re-cpp-probe.XXXXXX)" || return 1
    mv "$probe" "$probe.cpp"; probe="$probe.cpp"
    errlog="$(mktemp -t re-cpp-probe-log.XXXXXX)"
    cat > "$probe" <<'CPP'
#include <atomic>
#include <cctype>
#include <boost/asio.hpp>
int main() { std::atomic<int> a{0}; return std::isspace(' ') ? a.load() : 0; }
CPP

    # shellcheck disable=SC2086
    # sdk_flags/boost_inc are intentionally word-split.
    if "$cxx" -std=c++20 -fsyntax-only $sdk_flags $boost_inc "$probe" >"$errlog" 2>&1; then
        ok "C++ build prerequisites OK${bp:+ (Boost: $bp)}${sdkroot:+, SDK: ${sdkroot##*/}}"
        rm -f "$probe" "$errlog"
        return 0
    fi

    warn "C++ build prerequisites check FAILED — the native CPP engine will not build:"
    head -8 "$errlog" | sed 's/^/    /'
    if grep -qiE "boost/asio|boost/" "$errlog"; then
        # Platform-aware: this preflight also runs on Linux CI runners, where
        # "brew install boost" is not actionable advice.
        if [ "$(uname -s)" = "Darwin" ]; then
            warn "  → Boost headers missing.  Fix:  brew install boost"
        else
            warn "  → Boost headers missing.  Fix:  sudo apt-get install -y libboost-dev"
        fi
    fi
    if grep -qiE "'atomic'|'cctype'|<atomic>|<cctype>|file not found" "$errlog"; then
        warn "  → libc++ umbrella headers missing from the active SDK toolchain."
        warn "    Reinstall the Command Line Tools:"
        warn "      sudo rm -rf /Library/Developer/CommandLineTools && xcode-select --install"
    fi
    rm -f "$probe" "$errlog"
    return 1
}

# ── Lisp runtime-prerequisite validation (SBCL + Quicklisp) ────────────────
# The native LSP engine (RealityEngine_LSP/start.sh) needs two prerequisites:
#   1. SBCL on PATH — the Common Lisp runtime.
#   2. Quicklisp (setup.lisp) — provisions the ASDF dependencies (alexandria,
#      hunchentoot, drakma, yason, …) via ql:quickload. start.sh resolves it
#      from $LSP_DIR/quicklisp/setup.lisp first, then $HOME/quicklisp/setup.lisp;
#      we mirror that search so the check matches what start.sh will actually use.
# Without either, start.sh dies with a terse message; validating here surfaces
# the gap up front with install remediation. No-op when LSP is not selected.
validate_lsp_runtime_deps() {
    info "Validating Lisp runtime prerequisites (SBCL + Quicklisp)..."

    if ! command -v sbcl >/dev/null 2>&1; then
        warn "SBCL not found on PATH — the native LSP engine cannot run."
        warn "  → Install it:  brew install sbcl"
        return 1
    fi
    local sbcl_ver; sbcl_ver="$(sbcl --version 2>/dev/null || echo sbcl)"

    # Mirror start.sh's resolution order: repo-local first, then $HOME.
    local ql=""
    if [ -f "$LSP_DIR/quicklisp/setup.lisp" ]; then
        ql="$LSP_DIR/quicklisp/setup.lisp"
    elif [ -f "$HOME/quicklisp/setup.lisp" ]; then
        ql="$HOME/quicklisp/setup.lisp"
    fi
    if [ -z "$ql" ]; then
        warn "Quicklisp not found — the LSP engine needs it to load ASDF dependencies."
        warn "  Expected at $LSP_DIR/quicklisp/setup.lisp or $HOME/quicklisp/setup.lisp"
        warn "  → Install it:"
        warn "      curl -sSLo /tmp/quicklisp.lisp https://beta.quicklisp.org/quicklisp.lisp"
        warn "      sbcl --non-interactive --load /tmp/quicklisp.lisp --eval '(quicklisp-quickstart:install)'"
        return 1
    fi

    ok "Lisp runtime prerequisites OK ($sbcl_ver; Quicklisp: ${ql/#$HOME/~})"
    return 0
}

# ── Host IP detection ─────────────────────────────────────────────────────
HOST_IP="${HOST_IP_OVERRIDE:-$(bash "$CI_DIR/scripts/detect-host-ip.sh" 2>/dev/null || echo "127.0.0.1")}"
export HOST_IP
if [ "$HOST_IP" = "127.0.0.1" ]; then
    if [ -n "${HOST_IP_OVERRIDE:-}" ]; then
        warn "Using HOST_IP_OVERRIDE=127.0.0.1 (multi-engine URLs will be local-only)"
    else
        warn "Could not detect LAN IP — using 127.0.0.1 (multi-engine URLs will be local-only)"
    fi
fi

# ── Multi-engine spawn helpers ────────────────────────────────────────────

# Readiness budget for a natively spawned engine, in 2s attempts.
#
# Engines that load the corpus before binding their HTTP port cannot answer
# /api/health until loading finishes, so a fixed budget fails on large corpora:
# the Scala RE loads 1321 machines and was being killed at 90s despite logging
# "Machine loading complete: 1321 loaded, 0 failed" and binding successfully.
# Scale with corpus size (~1 extra second per 20 machines) and let
# NATIVE_HEALTH_ATTEMPTS override outright.
_native_health_attempts() {
    if [ -n "${NATIVE_HEALTH_ATTEMPTS:-}" ]; then
        echo "$NATIVE_HEALTH_ATTEMPTS"; return
    fi
    local machines="${_MACHINE_CORPUS_COUNT:-0}"
    case "$machines" in (*[!0-9]*|"") machines=0 ;; esac
    # 45 attempts (90s) floor, plus one attempt per 40 machines.
    echo $(( 45 + machines / 40 ))
}

# _clear_stale_pid_file PID_FILE
# Drop a leftover PID file from an earlier run whose process is already dead so
# _poll_native_health does not mistake it for the engine about to be spawned.
_clear_stale_pid_file() {
    local pid_file="${1:-}"
    [ -n "$pid_file" ] && [ -f "$pid_file" ] || return 0
    local old_pid
    old_pid=$(tr -d '[:space:]' < "$pid_file" 2>/dev/null || true)
    if ! [[ "$old_pid" =~ ^[0-9]+$ ]] || ! kill -0 "$old_pid" 2>/dev/null; then
        rm -f "$pid_file"
    fi
}

# _dump_native_health_diagnostics LABEL LAUNCHER LAUNCHER_LOG ENGINE_PID_FILE ENGINE_LOG [MODE]
# Print actionable diagnostics when a native engine dies before answering or
# exceeds its health wait (#636, #835): process liveness, log tails, JVM thread
# dump when the stalled process is a JVM, and host free memory.
_dump_native_health_diagnostics() {
    local label="${1:-}" launcher="${2:-}" launcher_log="${3:-}"
    local engine_pid_file="${4:-}" engine_log="${5:-}" mode="${6:-timeout}"
    local ep="" pcmd=""
    if [ -n "$engine_pid_file" ] && [ -f "$engine_pid_file" ]; then
        ep=$(tr -d '[:space:]' < "$engine_pid_file" 2>/dev/null || true)
    fi
    if [ "$mode" = "timeout" ]; then
        if [ -n "$launcher" ]; then
            if kill -0 "$launcher" 2>/dev/null; then
                echo "      launcher PID $launcher: alive" >&2
            else
                echo "      launcher PID $launcher: exited" >&2
            fi
        fi
        if [ -n "$ep" ] && [[ "$ep" =~ ^[0-9]+$ ]]; then
            if kill -0 "$ep" 2>/dev/null; then
                pcmd=$(ps -o pid=,ppid=,stat=,rss=,etime=,command= -p "$ep" 2>/dev/null || true)
                echo "      engine PID $ep: alive (${pcmd})" >&2
            else
                echo "      engine PID $ep: dead" >&2
            fi
        elif [ -n "$engine_pid_file" ]; then
            echo "      engine PID file not written: $engine_pid_file" >&2
        fi
    fi
    if [ -n "$launcher_log" ] && [ -f "$launcher_log" ] && [ -s "$launcher_log" ]; then
        echo "      --- tail $launcher_log ---" >&2
        tail -20 "$launcher_log" | sed 's/^/      /' >&2
    fi
    if [ -n "$engine_log" ] && [ "$engine_log" != "$launcher_log" ] && [ -f "$engine_log" ] && [ -s "$engine_log" ]; then
        echo "      --- tail $engine_log ---" >&2
        tail -40 "$engine_log" | sed 's/^/      /' >&2
    fi
    if [ "$mode" = "timeout" ]; then
        if [ -n "$ep" ] && [[ "$ep" =~ ^[0-9]+$ ]] && kill -0 "$ep" 2>/dev/null; then
            if printf '%s' "$pcmd" | grep -qi 'java'; then
                echo "      --- JVM thread dump (PID $ep) ---" >&2
                if command -v jcmd >/dev/null 2>&1; then
                    jcmd "$ep" Thread.print 2>&1 | head -200 | sed 's/^/      /' >&2 || true
                elif command -v jstack >/dev/null 2>&1; then
                    jstack "$ep" 2>&1 | head -200 | sed 's/^/      /' >&2 || true
                else
                    echo "      (neither jcmd nor jstack available)" >&2
                fi
            fi
        fi
        echo "      --- host memory ---" >&2
        if command -v free >/dev/null 2>&1; then
            free -m 2>&1 | sed 's/^/      /' >&2 || true
        elif command -v vm_stat >/dev/null 2>&1; then
            vm_stat 2>&1 | head -12 | sed 's/^/      /' >&2 || true
        fi
    fi
}

# _poll_native_health URL LABEL [MAX] [LAUNCHER_PID LAUNCHER_LOG] [ENGINE_PID_FILE ENGINE_LOG]
#
# With a launcher (an engine's own start.sh, backgrounded), a launcher that
# exits non-zero ends the wait at once, naming its exit status and the tail of
# its log (and the engine's own log when given). When ENGINE_PID_FILE is given,
# an engine process that exits after spawning (e.g. held instance lock, port
# collision, bad corpus path, OOM — #636, #835) also ends the wait immediately
# instead of polling a dead process for the full budget. On timeout, dumps
# process liveness, log tails, JVM thread dump (if Java), and free memory.
_poll_native_health() {
    local url="$1" label="$2" max="${3:-$(_native_health_attempts)}"
    local launcher="${4:-}" launcher_log="${5:-}"
    local engine_pid_file="${6:-}" engine_log="${7:-}"
    local n=0 rc ep="" saw_engine_pid=""
    while [ "$n" -lt "$max" ]; do
        if lane_curl_get "$url" -sf --max-time 2 > /dev/null 2>&1; then
            ok "$label"
            return 0
        fi
        if [ -n "$launcher" ] && ! kill -0 "$launcher" 2>/dev/null; then
            rc=0; wait "$launcher" 2>/dev/null || rc=$?
            # 127: already collected by an earlier poll, which saw it succeed.
            if [ "$rc" -ne 0 ] && [ "$rc" -ne 127 ]; then
                echo ""; warn "$label — its launcher exited $rc before it answered, after $((n*2))s"
                if declare -F _dump_native_health_diagnostics >/dev/null 2>&1; then
                    _dump_native_health_diagnostics "$label" "" "$launcher_log" "$engine_pid_file" "$engine_log" "dead"
                else
                    [ -n "$launcher_log" ] && [ -f "$launcher_log" ] && tail -5 "$launcher_log" | sed 's/^/      /' >&2
                fi
                return 1
            fi
            launcher=""
        fi
        if [ -n "$engine_pid_file" ] && [ -f "$engine_pid_file" ]; then
            ep=$(tr -d '[:space:]' < "$engine_pid_file" 2>/dev/null || true)
            if [[ "$ep" =~ ^[0-9]+$ ]]; then
                if kill -0 "$ep" 2>/dev/null; then
                    saw_engine_pid="$ep"
                elif [ "$saw_engine_pid" = "$ep" ] || [ -z "$launcher" ]; then
                    echo ""; warn "$label — engine process (PID $ep) exited before it answered, after $((n*2))s"
                    if declare -F _dump_native_health_diagnostics >/dev/null 2>&1; then
                        _dump_native_health_diagnostics "$label" "" "$launcher_log" "$engine_pid_file" "$engine_log" "dead"
                    else
                        [ -n "$engine_log" ] && [ -f "$engine_log" ] && tail -20 "$engine_log" | sed 's/^/      /' >&2
                        [ -n "$launcher_log" ] && [ -f "$launcher_log" ] && tail -5 "$launcher_log" | sed 's/^/      /' >&2
                    fi
                    return 1
                fi
            fi
        fi
        n=$((n+1)); echo -n "."; sleep 2
    done
    echo ""; warn "$label — did not respond after $((max*2))s (corpus: ${_MACHINE_CORPUS_COUNT:-?} machines; raise NATIVE_HEALTH_ATTEMPTS to extend)"
    if declare -F _dump_native_health_diagnostics >/dev/null 2>&1; then
        _dump_native_health_diagnostics "$label" "$launcher" "$launcher_log" "$engine_pid_file" "$engine_log" "timeout"
    fi
    return 1
}

spawn_scala_instance() {
    local id="$1" idx="$2"
    local ports; ports=$(allocate_ports scala "$idx") || { warn "Cannot allocate ports for $id"; return 1; }
    local re_port pe_port
    read -r re_port pe_port <<< "$ports"

    # The instance's UUID: allocated per instance, never per engine type, and
    # kept across universes so its Lamport clock carries on (#296).
    local instance_uuid
    instance_uuid=$(instance_uuid_allocate native "$id") || die "$id: instance UUID allocation failed"
    # The PE is a clock participant of its own (RealityEngine_CI#600): its own
    # UUID under <lane>/<id>/pe, recorded as pe_uuid, and its own lock.
    local pe_uuid
    pe_uuid=$(instance_uuid_allocate native "$id/pe") || die "$id: PE UUID allocation failed"
    # Its ACS signing key (SURFACE_SPEC 1.7.0, #1175): its own, kept with its UUID.
    local acs_key_file
    acs_key_file=$(python3 "$CI_DIR/scripts/lib/acs_keys.py" ensure "$instance_uuid") || die "$id: ACS key failed"
    # Its certificate (#732): issued always, handed over only with RE_TLS=on.
    lane_tls_issue_instance "$id" "$instance_uuid" "$HOST_IP" || die "$id: certificate issue failed (RE_TLS=on)"
    # localAI, Qdrant and Ollama follow the lane (localAIStack#172): each spawn
    # below passes them, as the engines' own defaults are http (Ollama: its
    # TLS front on the lane). Scala reads Ollama's address from the env only.
    local scheme; scheme=$(lane_tls_scheme)

    info "Spawning $id  (RE=$HOST_IP:$re_port  PE=$HOST_IP:$pe_port)"

    [ -x "$SCALA_DIR/start.sh" ] || die "$id: $SCALA_DIR/start.sh not found or not executable"
    _clear_stale_pid_file "$SCALA_DIR/run/reality-engine-${id}.pid"
    _clear_stale_pid_file "$SCALA_DIR/run/perception-engine-${id}.pid"

    INSTANCE_ID="$id" \
    INSTANCE_UUID="$instance_uuid" \
    PE_INSTANCE_UUID="$pe_uuid" \
    INSTANCE_ACS_KEY_FILE="$acs_key_file" \
    RE_ACS_POLICY_PATH="${RE_ACS_POLICY_PATH:-$CI_DIR/config/acs-mcp-policy.json}" \
    MQTT_CLIENT_ID="$(mqtt_client_id "$id" "$instance_uuid")" \
    INSTANCE_CLOCK_DIR="$INSTANCE_CLOCK_DIR" \
    INSTANCE_KLINE_DIR="$INSTANCE_KLINE_DIR" \
    INSTANCE_ISRE_DIR="$INSTANCE_ISRE_DIR" \
    RE_TLS_CERT="$INST_TLS_CERT" \
    RE_TLS_KEY="$INST_TLS_KEY" \
    RE_TLS_CA="$INST_TLS_CA" \
    RE_TLS_CRL="$INST_TLS_CRL" \
    LOCAL_AI_API_URL="${LOCAL_AI_API_URL:-$scheme://localhost:4000}" \
    QDRANT_URL="${QDRANT_URL:-$scheme://localhost:4333}" \
    OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-$(lane_ollama_url host)}" \
    RE_LOAD_MACHINES="$_RE_LOAD_MACHINES" \
    RE_HEALTH_ATTEMPTS="${RE_HEALTH_ATTEMPTS:-$(( $(_native_health_attempts) * 2 ))}" \
    FRESH_START="$FRESH_START" \
    HOST="0.0.0.0" \
    REALITY_ENGINE_PORT="$re_port" \
    PERCEPTION_ENGINE_PORT="$pe_port" \
    REALITY_ENGINE_URL="$scheme://$HOST_IP:$re_port" \
    MACHINES_DIR="$MACHINES_DIR/machines" \
        nohup bash "$SCALA_DIR/start.sh" \
        > "/tmp/re-${id}.log" 2>&1 &
    local pid_re=$!

    echo -n "  $id RE "
    _poll_native_health "$scheme://$HOST_IP:$re_port/api/health" "$id RE ready" "" "$pid_re" "/tmp/re-${id}.log" \
        "$SCALA_DIR/run/reality-engine-${id}.pid" "$SCALA_DIR/logs/reality-engine-${id}.log"
    echo -n "  $id PE "
    _poll_native_health "$scheme://$HOST_IP:$pe_port/api/health" "$id PE ready" "" "$pid_re" "/tmp/re-${id}.log" \
        "$SCALA_DIR/run/perception-engine-${id}.pid" "$SCALA_DIR/logs/perception-engine-${id}.log"

    # Scala start.sh backgrounds both JVMs and exits; read actual engine PIDs from disk.
    local pid_re_actual pid_pe_actual
    pid_re_actual=$(cat "$SCALA_DIR/run/reality-engine-${id}.pid" 2>/dev/null || echo "")
    pid_pe_actual=$(cat "$SCALA_DIR/run/perception-engine-${id}.pid" 2>/dev/null || echo "")

    registry_add "$id" "scala" \
        "$scheme://$HOST_IP:$re_port" \
        "$scheme://$HOST_IP:$pe_port" \
        "${pid_re_actual:-$pid_re}" "${pid_pe_actual:-}" \
        "$instance_uuid" "" "$pe_uuid" || die "$id: not registered (see above)"
}

spawn_cpp_instance() {
    local id="$1" idx="$2"
    local ports; ports=$(allocate_ports cpp "$idx") || { warn "Cannot allocate ports for $id"; return 1; }
    local re_port pe_port
    read -r re_port pe_port <<< "$ports"

    # The instance's UUID: allocated per instance, never per engine type, and
    # kept across universes so its Lamport clock carries on (#296).
    local instance_uuid
    instance_uuid=$(instance_uuid_allocate native "$id") || die "$id: instance UUID allocation failed"
    # The PE is a clock participant of its own (RealityEngine_CI#600): its own
    # UUID under <lane>/<id>/pe, recorded as pe_uuid, and its own lock.
    local pe_uuid
    pe_uuid=$(instance_uuid_allocate native "$id/pe") || die "$id: PE UUID allocation failed"
    # Its ACS signing key (SURFACE_SPEC 1.7.0, #1175): its own, kept with its UUID.
    local acs_key_file
    acs_key_file=$(python3 "$CI_DIR/scripts/lib/acs_keys.py" ensure "$instance_uuid") || die "$id: ACS key failed"
    # Its certificate (#732): issued always, handed over only with RE_TLS=on.
    lane_tls_issue_instance "$id" "$instance_uuid" "$HOST_IP" || die "$id: certificate issue failed (RE_TLS=on)"
    local scheme; scheme=$(lane_tls_scheme)

    info "Spawning $id  (RE=$HOST_IP:$re_port  PE=$HOST_IP:$pe_port)"
    [ -x "$CPP_DIR/start.sh" ] || die "$id: $CPP_DIR/start.sh not found or not executable"
    _clear_stale_pid_file "$CPP_DIR/run/reality_engine-${id}.pid"
    _clear_stale_pid_file "$CPP_DIR/run/perception_engine-${id}.pid"

    INSTANCE_ID="$id" \
    INSTANCE_UUID="$instance_uuid" \
    PE_INSTANCE_UUID="$pe_uuid" \
    INSTANCE_ACS_KEY_FILE="$acs_key_file" \
    RE_ACS_POLICY_PATH="${RE_ACS_POLICY_PATH:-$CI_DIR/config/acs-mcp-policy.json}" \
    MQTT_CLIENT_ID="$(mqtt_client_id "$id" "$instance_uuid")" \
    INSTANCE_CLOCK_DIR="$INSTANCE_CLOCK_DIR" \
    INSTANCE_KLINE_DIR="$INSTANCE_KLINE_DIR" \
    INSTANCE_ISRE_DIR="$INSTANCE_ISRE_DIR" \
    RE_TLS_CERT="$INST_TLS_CERT" \
    RE_TLS_KEY="$INST_TLS_KEY" \
    RE_TLS_CA="$INST_TLS_CA" \
    RE_TLS_CRL="$INST_TLS_CRL" \
    LOCAL_AI_API_URL="${LOCAL_AI_API_URL:-$scheme://localhost:4000}" \
    QDRANT_URL="${QDRANT_URL:-$scheme://localhost:4333}" \
    OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-$(lane_ollama_url host)}" \
    RE_LOAD_MACHINES="$_RE_LOAD_MACHINES" \
    FRESH_START="$FRESH_START" \
    REALITY_ENGINE_HOST="$HOST_IP" \
    REALITY_ENGINE_PORT="$re_port" \
    PERCEPTION_ENGINE_PORT="$pe_port" \
    MACHINES_DIR="$MACHINES_DIR/machines" \
        nohup bash "$CPP_DIR/start.sh" \
        > "/tmp/re-${id}.log" 2>&1 &
    local pid_re=$!

    echo -n "  $id RE "
    _poll_native_health "$scheme://$HOST_IP:$re_port/api/health" "$id RE ready" "" "$pid_re" "/tmp/re-${id}.log" \
        "$CPP_DIR/run/reality_engine-${id}.pid" "$CPP_DIR/logs/reality_engine-${id}.log"
    echo -n "  $id PE "
    _poll_native_health "$scheme://$HOST_IP:$pe_port/api/health" "$id PE ready" "" "$pid_re" "/tmp/re-${id}.log" \
        "$CPP_DIR/run/perception_engine-${id}.pid" "$CPP_DIR/logs/perception_engine-${id}.log"

    # CPP start.sh backgrounds the binaries and exits; read the actual engine PIDs from disk
    local pid_re_actual pid_pe_actual
    pid_re_actual=$(cat "$CPP_DIR/run/reality_engine-${id}.pid" 2>/dev/null || echo "")
    pid_pe_actual=$(cat "$CPP_DIR/run/perception_engine-${id}.pid" 2>/dev/null || echo "")

    registry_add "$id" "cpp" \
        "$scheme://$HOST_IP:$re_port" \
        "$scheme://$HOST_IP:$pe_port" \
        "${pid_re_actual:-}" "${pid_pe_actual:-}" \
        "$instance_uuid" "" "$pe_uuid" || die "$id: not registered (see above)"
}

spawn_lsp_instance() {
    local id="$1" idx="$2"
    local ports; ports=$(allocate_ports lsp "$idx") || { warn "Cannot allocate ports for $id"; return 1; }
    local re_port pe_port
    read -r re_port pe_port <<< "$ports"

    # The instance's UUID: allocated per instance, never per engine type, and
    # kept across universes so its Lamport clock carries on (#296).
    local instance_uuid
    instance_uuid=$(instance_uuid_allocate native "$id") || die "$id: instance UUID allocation failed"
    # The PE is a clock participant of its own (RealityEngine_CI#600): its own
    # UUID under <lane>/<id>/pe, recorded as pe_uuid, and its own lock.
    local pe_uuid
    pe_uuid=$(instance_uuid_allocate native "$id/pe") || die "$id: PE UUID allocation failed"
    # Its ACS signing key (SURFACE_SPEC 1.7.0, #1175): its own, kept with its UUID.
    local acs_key_file
    acs_key_file=$(python3 "$CI_DIR/scripts/lib/acs_keys.py" ensure "$instance_uuid") || die "$id: ACS key failed"
    # Its certificate (#732): issued always, handed over only with RE_TLS=on.
    lane_tls_issue_instance "$id" "$instance_uuid" "$HOST_IP" || die "$id: certificate issue failed (RE_TLS=on)"
    local scheme; scheme=$(lane_tls_scheme)

    info "Spawning $id  (RE=$HOST_IP:$re_port  PE=$HOST_IP:$pe_port)"
    [ -x "$LSP_DIR/start.sh" ] || die "$id: $LSP_DIR/start.sh not found or not executable"
    _clear_stale_pid_file "$LSP_DIR/run/reality-engine-${id}.pid"
    _clear_stale_pid_file "$LSP_DIR/run/perception-engine-${id}.pid"

    INSTANCE_ID="$id" \
    INSTANCE_UUID="$instance_uuid" \
    PE_INSTANCE_UUID="$pe_uuid" \
    INSTANCE_ACS_KEY_FILE="$acs_key_file" \
    RE_ACS_POLICY_PATH="${RE_ACS_POLICY_PATH:-$CI_DIR/config/acs-mcp-policy.json}" \
    MQTT_CLIENT_ID="$(mqtt_client_id "$id" "$instance_uuid")" \
    INSTANCE_CLOCK_DIR="$INSTANCE_CLOCK_DIR" \
    INSTANCE_KLINE_DIR="$INSTANCE_KLINE_DIR" \
    INSTANCE_ISRE_DIR="$INSTANCE_ISRE_DIR" \
    RE_TLS_CERT="$INST_TLS_CERT" \
    RE_TLS_KEY="$INST_TLS_KEY" \
    RE_TLS_CA="$INST_TLS_CA" \
    RE_TLS_CRL="$INST_TLS_CRL" \
    LOCAL_AI_API_URL="${LOCAL_AI_API_URL:-$scheme://localhost:4000}" \
    QDRANT_URL="${QDRANT_URL:-$scheme://localhost:4333}" \
    OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-$(lane_ollama_url host)}" \
    RE_LOAD_MACHINES="$_RE_LOAD_MACHINES" \
    FRESH_START="$FRESH_START" \
    REALITY_ENGINE_HOST="$HOST_IP" \
    REALITY_ENGINE_PORT="$re_port" \
    PERCEPTION_ENGINE_PORT="$pe_port" \
    MACHINES_DIR="$MACHINES_DIR/machines" \
        nohup bash "$LSP_DIR/start.sh" \
        > "/tmp/re-${id}.log" 2>&1 &
    local pid_re=$!

    echo -n "  $id RE "
    _poll_native_health "$scheme://$HOST_IP:$re_port/api/health" "$id RE ready" "" "$pid_re" "/tmp/re-${id}.log" \
        "$LSP_DIR/run/reality-engine-${id}.pid" "$LSP_DIR/logs/reality-engine-${id}.log"
    echo -n "  $id PE "
    _poll_native_health "$scheme://$HOST_IP:$pe_port/api/health" "$id PE ready" "" "$pid_re" "/tmp/re-${id}.log" \
        "$LSP_DIR/run/perception-engine-${id}.pid" "$LSP_DIR/logs/perception-engine-${id}.log"

    # LSP start.sh backgrounds sbcl and exits; read the actual engine PIDs from disk
    local pid_re_actual pid_pe_actual
    pid_re_actual=$(cat "$LSP_DIR/run/reality-engine-${id}.pid" 2>/dev/null || echo "")
    pid_pe_actual=$(cat "$LSP_DIR/run/perception-engine-${id}.pid" 2>/dev/null || echo "")

    registry_add "$id" "lsp" \
        "$scheme://$HOST_IP:$re_port" \
        "$scheme://$HOST_IP:$pe_port" \
        "${pid_re_actual:-}" "${pid_pe_actual:-}" \
        "$instance_uuid" "" "$pe_uuid" || die "$id: not registered (see above)"
}

# ── Engine-selection short-circuit ────────────────────────────────────────
# cpp/lsp engines run from their own repos without Docker or localAIStack.

run_native_engine() {
  local engine_dir="$1" engine_name="$2"
  [ -d "$engine_dir" ] || die "$engine_name repo not found at $engine_dir"
  [ -x "$engine_dir/start.sh" ] || die "$engine_dir/start.sh missing or not executable"

  if [ -n "$MQTT_BROKER_URL_OVERRIDE" ]; then
    export MQTT_BROKER_URL="$MQTT_BROKER_URL_OVERRIDE"
    # Parse host and port via Python urlparse — handles mqtt://, mqtts://, auth tokens, paths
    _mqtt_parsed=$(python3 - "$MQTT_BROKER_URL_OVERRIDE" <<'PYEOF' 2>/dev/null
import sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
default_port = 8883 if u.scheme == 'mqtts' else 1883
print(u.hostname or '')
print(u.port or default_port)
PYEOF
)
    export MQTT_BROKER_HOST=$(printf '%s\n' "$_mqtt_parsed" | sed -n '1p')
    export MQTT_BROKER_PORT=$(printf '%s\n' "$_mqtt_parsed" | sed -n '2p')
    [ -z "$MQTT_BROKER_PORT" ] && MQTT_BROKER_PORT=1883
  fi
  [ -n "$MQTT_MAPPINGS_OVERRIDE" ] && export MQTT_MAPPINGS_FILE="$MQTT_MAPPINGS_OVERRIDE"

  echo "════════════════════════════════════════════════════════════════════"
  echo "  Delegating to $engine_name engine: $engine_dir/start.sh"
  echo "  RE_ENGINE=$RE_ENGINE  PE_ENGINE=$PE_ENGINE"
  [ -n "${MQTT_BROKER_URL:-}${MQTT_BROKER_HOST:-}" ] && \
    echo "  MQTT broker: ${MQTT_BROKER_URL:-${MQTT_BROKER_HOST}:${MQTT_BROKER_PORT:-1883}}"
  echo "  Integrations config: ${INTEGRATIONS_CONFIG}"
  echo "  OpenClaw ACP: enabled=${ACP_ENABLED} gateway=${ACP_GATEWAY_URL} target=${ACP_TARGET_AGENT} mapping=${ACP_COMPLETION_SOURCE_MAPPING_ID}"
  echo "════════════════════════════════════════════════════════════════════"
  exec "$engine_dir/start.sh"
}

ensure_ci_integrations_config

if [ "$MULTI_ENGINE_MODE" = false ]; then
  if [ "$RE_ENGINE" = "cpp" ] || [ "$PE_ENGINE" = "cpp" ]; then
    validate_cpp_build_deps || die "C++ build prerequisites not satisfied (see remediation above)"
    run_native_engine "$CPP_DIR" "CPP"
  fi
  if [ "$RE_ENGINE" = "lsp" ] || [ "$PE_ENGINE" = "lsp" ]; then
    validate_lsp_runtime_deps || die "Lisp runtime prerequisites not satisfied (see remediation above)"
    run_native_engine "$LSP_DIR" "LSP"
  fi
fi

# ── AI path: Docker stack from CI repo docker-compose.yml ─────────────────
# Build contexts reference sibling repos (see docker-compose.yml):
#   reality-engine        ← RealityEngine_Scala source
#   perception-engine-*   ← RealityEngine_Manager/perception-engine/
#   visualizer-*          ← RealityEngine_Manager/visualizer/
# The CI docker-compose.yml passes SCALA_DIR and MGR_DIR as build-args
# so each service Dockerfile can COPY from the right source tree.
# Roadmap Phase 1 complete: docker-compose.yml build contexts reference
# ../RealityEngine_Scala and ../RealityEngine_Manager/*, and the RE machine
# volume mounts ${MACHINES_DIR}/machines from RealityEngine_Machines.

if [ -n "$MQTT_BROKER_URL_OVERRIDE" ]; then
  export MQTT_BROKER_URL="$MQTT_BROKER_URL_OVERRIDE"
  # Bug 4 fix: CPP from_environment() reads MQTT_BROKER_HOST/PORT, not MQTT_BROKER_URL.
  # Export them in the main body so multi-engine mode engines inherit them at boot.
  _mqtt_parsed=$(python3 - "$MQTT_BROKER_URL_OVERRIDE" <<'PYEOF' 2>/dev/null
import sys
from urllib.parse import urlparse
u = urlparse(sys.argv[1])
default_port = 8883 if u.scheme == 'mqtts' else 1883
print(u.hostname or '')
print(u.port or default_port)
PYEOF
)
  export MQTT_BROKER_HOST=$(printf '%s\n' "$_mqtt_parsed" | sed -n '1p')
  export MQTT_BROKER_PORT=$(printf '%s\n' "$_mqtt_parsed" | sed -n '2p')
  [ -z "$MQTT_BROKER_PORT" ] && MQTT_BROKER_PORT=1883
  unset _mqtt_parsed
fi
if [ -n "$MQTT_MAPPINGS_OVERRIDE" ]; then
  [ -f "$MQTT_MAPPINGS_OVERRIDE" ] || die "MQTT mappings file not found: $MQTT_MAPPINGS_OVERRIDE"
  export MQTT_MAPPINGS_FILE="$MQTT_MAPPINGS_OVERRIDE"
  export MQTT_MAPPINGS_JSON="$(cat "$MQTT_MAPPINGS_OVERRIDE")"
  info "MQTT mappings loaded inline (${#MQTT_MAPPINGS_JSON} bytes from ${MQTT_MAPPINGS_OVERRIDE##*/})"
fi

# Pass sibling repo paths to docker-compose so build contexts and volume mounts resolve correctly.
# The corpus this deployment actually selected. MACHINES_DIR has already been
# repointed at the materialized work dir above when a corpus was chosen; naming
# it separately is what lets a later `docker compose` call reproduce the same
# mount without having to know that (#328).
MACHINE_CORPUS_DIR="$MACHINES_DIR"
# FULL_MACHINES_DIR reaches compose: the Load Machines catalog mounts the full
# corpus while MACHINES_DIR is the bounded one the engines boot (Manager#256).
export SCALA_DIR MGR_DIR MACHINES_DIR MACHINE_CORPUS_DIR FULL_MACHINES_DIR PROMETHEUS_FILE_SD_DIR
export ACP_ENABLED ACP_PLATFORM ACP_SURFACE ACP_GATEWAY_URL OPENCLAW_GATEWAY_URL
export ACP_SESSION_KEY OPENCLAW_ACP_SESSION ACP_TARGET_AGENT ACP_COMPLETION_SOURCE_MAPPING_ID INTEGRATIONS_CONFIG

# =============================================================================
hdr "1 · Pre-flight"
# =============================================================================

docker compose version > /dev/null 2>&1 || \
    die "docker compose (v2) not found — install Docker Desktop >= 3.x"
COMPOSE_VER=$(docker compose version --short 2>/dev/null || echo "unknown")
ok "docker compose v$COMPOSE_VER"

# Version compatibility check — blocks startup on branch mismatch
if [ -x "$CI_DIR/scripts/validate-versions.sh" ]; then
    if [ "$VERSION_WARN_ONLY" = true ]; then
        bash "$CI_DIR/scripts/validate-versions.sh" --warn-only
    else
        bash "$CI_DIR/scripts/validate-versions.sh"
    fi
fi

# Verify required sibling repos are present
for dir_var in SCALA_DIR MGR_DIR MACHINES_DIR LAS_DIR; do
    # Indirect expansion rather than `eval dir="\$$dir_var"`. Same result
    # without handing the contents of a variable to the shell to re-parse, and
    # the assignment is now visible to static analysis — the eval form read as
    # "dir is referenced but not assigned" (SC2154), which is the exact check
    # added to lint.sh for #202, and this was its only pre-existing hit.
    dir="${!dir_var}"
    [ -d "$dir" ] || die "$dir_var not found at $dir\n  Expected sibling repos: RealityEngine_Scala, RealityEngine_Manager, RealityEngine_Machines, localAIStack"
done
ok "Sibling repos found: RealityEngine_Scala, RealityEngine_Manager, RealityEngine_Machines, localAIStack"

if docker info > /dev/null 2>&1; then
    ok "Docker daemon reachable"
elif [ "$DRY_RUN" = true ]; then
    warn "Dry-run: Docker daemon not reachable; compose startup is not validated"
else
    die "Docker daemon not running — start Docker Desktop first"
fi

# A host IP inside a Docker network's subnet is unreachable from every
# container: Docker routes that subnet to the network's bridge, so localAI
# times out calling the engines at HOST_IP (#974; a phone hotspot's
# 172.20.10.2 inside the reality-engine network's 172.20.0.0/16).
# Checked both at preflight and again after every stack creates its networks (#984).
check_host_ip_docker_subnets() {
    local phase="${1:-preflight}"
    [ "$HOST_IP" != "127.0.0.1" ] || return 0
    docker info > /dev/null 2>&1 || return 0
    local _subnet_rc=0
    local _subnet_hits=""
    _subnet_hits=$(python3 -I "$CI_DIR/scripts/lib/host_ip_docker_subnets.py" "$HOST_IP" 2>&1) || _subnet_rc=$?
    case $_subnet_rc in
        0) ;;
        3)
            local _subnet_msg="HOST_IP $HOST_IP is inside a Docker network's subnet ($phase), so containers cannot reach the host there:\n$(printf '%s\n' "$_subnet_hits" | sed 's/^/    /')\n  Join another network, set HOST_IP_OVERRIDE to a host address outside these subnets,\n  recreate the named network on a subnet outside $HOST_IP, or configure Docker Desktop\n  default-address-pools (see INSTALL.md, #974/#984)."
            if [ "$DRY_RUN" = true ]; then warn "$_subnet_msg"; else die "$_subnet_msg"; fi ;;
        *) warn "Could not check HOST_IP $HOST_IP against the Docker network subnets ($phase): $_subnet_hits" ;;
    esac
}
check_host_ip_docker_subnets preflight

[ -f "$CI_DIR/.env" ] || die ".env not found — copy .env.example and configure"
# shellcheck source=/dev/null
source "$CI_DIR/.env"
ensure_ci_integrations_config

# TLS certificates
MISSING_CERTS=""
for f in certs/server.crt certs/server.key certs/ca.crt certs/keystore.p12; do
    [ ! -f "$CI_DIR/$f" ] && MISSING_CERTS="$MISSING_CERTS $f"
done
[ -n "$MISSING_CERTS" ] && \
    die "Missing TLS cert(s):$MISSING_CERTS\n  Run:  bash $CI_DIR/certs/generate-dev-certs.sh"
openssl x509 -in "$CI_DIR/certs/server.crt" -noout -text 2>/dev/null \
    | grep -q "DNS:reality-engine" || \
    die "certs/server.crt missing SANs\n  Run:  bash $CI_DIR/certs/generate-dev-certs.sh"
ok "TLS certificates valid"

# Warn if keystore password is still the dev default
if [ "${KEYSTORE_PASSWORD:-realityengine}" = "realityengine" ]; then
    warn "KEYSTORE_PASSWORD is set to the default dev value — set a strong password in .env before sharing this environment"
fi

# Loki Docker logging driver. The state comes from loki_driver_state, which
# reads the probe's exit status: the absent-plugin case used to be captured as
# $'\n'missing, matched no branch, and was skipped silently (#362).
source "$CI_DIR/scripts/lib/loki-driver.sh"
LOKI_ENABLED=$(loki_driver_state)
LOKI_READY=false
if [ "$LOKI_ENABLED" = "missing" ]; then
    if [ "$DRY_RUN" = true ]; then
        warn "Dry-run: Loki Docker logging driver is not installed"
    else
        info "Installing Loki Docker logging driver..."
        if ! docker plugin install grafana/loki-docker-driver:latest \
                --alias loki --grant-all-permissions 2>/dev/null; then
            warn "Loki Docker driver install failed."
            warn "Plugin installation requires elevated privileges. Install it first:"
            warn "  sudo docker plugin install grafana/loki-docker-driver:latest --alias loki --grant-all-permissions"
            warn "Or run:  sudo bash $CI_DIR/scripts/setup-loki-driver.sh"
            die "Loki log driver not available"
        fi
        LOKI_READY=true
    fi
elif [ "$LOKI_ENABLED" = "false" ]; then
    if [ "$DRY_RUN" = true ]; then
        warn "Dry-run: Loki Docker logging driver is installed but disabled"
    else
        info "Enabling Loki Docker logging driver..."
        docker plugin enable loki 2>/dev/null || die "Could not enable loki plugin"
        LOKI_READY=true
    fi
elif [ "$LOKI_ENABLED" = "true" ]; then
    LOKI_READY=true
else
    die "Unrecognised Loki driver state '$LOKI_ENABLED' from 'docker plugin inspect loki' — refusing to guess"
fi
if [ "$LOKI_READY" = true ]; then
    ok "Loki Docker logging driver ready"
fi

# In multi-engine mode the Manager (ports 3001 + 5173) is started natively
# by this script. Stop any previous instance before the port conflict check
# so a restart doesn't die on its own previously-started Manager.
if [ "$DRY_RUN" = false ] && [ "$MULTI_ENGINE_MODE" = true ] && [ -x "$MGR_DIR/stop.sh" ]; then
    if [ -f "$MGR_DIR/.manager-pids" ] || \
       lsof -ti :3001 -sTCP:LISTEN >/dev/null 2>&1 || \
       lsof -ti :5173 -sTCP:LISTEN >/dev/null 2>&1; then
        info "Stopping previous Manager instance before port check..."
        "$MGR_DIR/stop.sh" --force > /dev/null 2>&1 || true
        rm -f "$MGR_DIR/.manager-pids"
        sleep 1
    fi
fi

# Block any process that would conflict with Docker port bindings
CONFLICTS=""
for port in 3001 3004 3005 5001 5173; do
    pid=$(lsof -ti ":$port" -sTCP:LISTEN 2>/dev/null | head -1 || true)
    if [ -n "$pid" ]; then
        proc=$(ps -p "$pid" -o comm= 2>/dev/null || echo "pid:$pid")
        CONFLICTS="$CONFLICTS ${port}(${proc})"
    fi
done
if [ -n "$CONFLICTS" ]; then
    if [ "$DRY_RUN" = true ]; then
        warn "Dry-run: processes currently listening on RE ports:$CONFLICTS"
    else
        die "Processes already listening on RE ports:$CONFLICTS\n  Stop them first (see RealityEngine_Manager/stop.sh)"
    fi
else
    ok "No port conflicts"
fi

# Pre-check all native engine ports before spawning begins — fail fast before partial starts
if [ "$MULTI_ENGINE_MODE" = true ]; then
    info "Pre-checking native engine ports (${ENGINES})..."
    _pf_all_ports=""
    _pf_has_cpp=false
    _pf_has_lsp=false
    IFS=',' read -ra _pf_specs <<< "$ENGINES"
    for _pf_spec in "${_pf_specs[@]}"; do
        _pf_rt=$(echo "$_pf_spec" | cut -d: -f1 | tr -d ' ')
        _pf_ct=$(echo "$_pf_spec" | cut -d: -f2 | tr -d ' ')
        _pf_ct="${_pf_ct:-1}"
        case "$_pf_rt" in
            scala) _pf_base_pe=$SCALA_PE_BASE; _pf_base_re=$(( SCALA_PE_BASE + 1 )) ;;
            cpp)   _pf_base_pe=$CPP_PE_BASE;   _pf_base_re=$(( CPP_PE_BASE + 1 )); _pf_has_cpp=true ;;
            lsp)   _pf_base_pe=$LSP_PE_BASE;   _pf_base_re=$(( LSP_PE_BASE + 1 )); _pf_has_lsp=true ;;
            rust)  _pf_base_pe=$RUST_PE_BASE;  _pf_base_re=$(( RUST_PE_BASE + 1 )) ;;
            go)    _pf_base_pe=$GO_PE_BASE;    _pf_base_re=$(( GO_PE_BASE + 1 )) ;;
            *) continue ;;
        esac
        for (( _pf_i=1; _pf_i<=_pf_ct; _pf_i++ )); do
            _pf_all_ports="$_pf_all_ports $(( _pf_base_re + (_pf_i-1)*100 )) $(( _pf_base_pe + (_pf_i-1)*100 ))"
        done
    done
    # Detect cross-runtime band collisions before any process is spawned
    _DUPE=$(printf '%s\n' $_pf_all_ports | sort -n | uniq -d)
    [ -n "$_DUPE" ] && \
        die "Cross-runtime port collision in --engines=$ENGINES — ports$(printf ' %s' $_DUPE) would be double-allocated\n  See DEPLOYMENT_CONTRACT.md § Per-Runtime Instance Limits"
    # Check host occupancy — of the template ports, which only the deterministic
    # path binds. Under --free-ports allocate_ports never touches them, so a
    # holder there is irrelevant: this refused a free-port universe because macOS
    # AirPlay holds 5000, Scala's template PE port (2026-10-06).
    if [ "$RE_FREE_PORTS" = "true" ]; then
        info "Free-port allocation: template ports are not used, so their occupancy is not checked"
        _pf_all_ports=""
    fi
    for _pf_port in $_pf_all_ports; do
        if lsof -i ":${_pf_port}" -sTCP:LISTEN >/dev/null 2>&1; then
            if [ "$DRY_RUN" = true ]; then
                add_warn "Dry-run: native engine port ${_pf_port} is already in use"
            else
                die "Native engine port ${_pf_port} already in use\n  Stop the blocking process and retry"
            fi
        fi
    done
    if [ "$DRY_RUN" = false ]; then
        ok "Native engine ports free"
    fi
    refuse_live_instance_registry

    # If any cpp instance will spawn, validate its build prerequisites up front
    # so a missing Boost / incomplete SDK libc++ fails fast rather than mid-make.
    if [ "$_pf_has_cpp" = true ]; then
        validate_cpp_build_deps || die "C++ build prerequisites not satisfied (see remediation above)"
    fi
    # Likewise validate SBCL + Quicklisp before spawning any lsp instance.
    if [ "$_pf_has_lsp" = true ]; then
        validate_lsp_runtime_deps || die "Lisp runtime prerequisites not satisfied (see remediation above)"
    fi
fi

# ── Orphan container cleanup ──────────────────────────────────────────────
# Refuse before removing anything if localAI or OpenClaw is running from a
# different checkout. A worktree is the same compose project as the main
# checkout, so the cleanup below would tear down the operator's stacks and
# recreate localAI from here (RealityEngine_CI#479). RE_TAKE_OVER_STACKS=1
# accepts that explicitly. Checked in dry-run too, since that is the cheap way
# to find out.
source "$CI_DIR/scripts/lib/stack-owner.sh"
_refuse_foreign_stack() {
    local label="$1" here="$2" pattern="$3" there
    there=$(stack_foreign_owner "$here" "$pattern")
    [ -n "$there" ] || return 0
    if [ "${RE_TAKE_OVER_STACKS:-0}" = 1 ]; then
        warn "$label is running from $there; taking it over for $here (RE_TAKE_OVER_STACKS=1)"
    elif [ "$DRY_RUN" = true ]; then
        add_warn "Dry-run: $label is running from $there, not $here — a real start would refuse"
    else
        die "$label is running from a different checkout:\n    running: $there\n    this run: $here\n  Stop it there, or set RE_TAKE_OVER_STACKS=1 to replace it with this checkout's stack"
    fi
}
_refuse_foreign_stack "localAIStack" "$LAS_DIR" "$STACK_OWNER_LOCALAI_PATTERN"
[ "$OPENCLAW" = "no" ] || \
    _refuse_foreign_stack "localOpenClawStack" "$OCS_DIR" "$STACK_OWNER_OPENCLAW_PATTERN"

# The preflight has passed: from here this start changes what runs, so its
# stamp is the one stopUniverse.sh must read.
if [ "$DRY_RUN" = false ]; then
    universe_stamp_commit "$CI_DIR/.universe-engine-selection"
fi

if [ "$DRY_RUN" = false ]; then
info "Checking for orphaned containers..."
# Use `rm -sf` (stop + remove) rather than `down` so stale compose state
# (container ID exists in compose but not in Docker) doesn't block startup.
# `down` silently fails on "No such container" and leaves the reference; `rm -sf`
# operates on names and succeeds even when compose state is partially stale.
(cd "$CI_DIR" && docker compose rm -sf 2>/dev/null) || true
(cd "$CI_DIR" && docker compose down --remove-orphans 2>/dev/null) || true

# This stack's compose project: the checkout's name unless RE_COMPOSE_PREFIX
# gives a second workspace its own (docker-compose.yml `name:`; the nightly
# regression, owner 2026-12-30). Its images are <project>-<service>.
CI_COMPOSE_PROJECT="${RE_COMPOSE_PREFIX:-}realityengine_ci"
ORPHANS=$(docker ps -a --format "{{.ID}} {{.Image}}" 2>/dev/null \
    | awk -v p="$CI_COMPOSE_PROJECT-" 'index($2, p) == 1 || /realityengine-/ {print $1}' || true)
[ -n "$ORPHANS" ] && docker rm -f $ORPHANS > /dev/null 2>&1 || true

docker rm -f \
    reality-engine-app \
    reality-engine-visualizer-backend \
    reality-engine-visualizer-frontend \
    reality-engine-perception-backend \
    reality-engine-perception-frontend \
    reality-engine-tls-proxy \
    reality-engine-loki \
    reality-engine-grafana \
    reality-engine-prometheus > /dev/null 2>&1 || true

# Prune stopped CI containers to clear any stale container IDs
docker container prune -f --filter "label=com.docker.compose.project=$CI_COMPOSE_PROJECT" \
    > /dev/null 2>&1 || true

REMAINING=$(docker ps -a --format "{{.Names}}" 2>/dev/null \
    | grep -c "reality-engine-" || true)
[ "$REMAINING" -gt 0 ] && add_warn "$REMAINING RE container(s) still present before startup" \
    || ok "RE container state clean"

# localAIStack cleanup — rm -sf clears stale compose references before down
(cd "$LAS_DIR" && docker compose rm -sf 2>/dev/null) || true
(cd "$LAS_DIR" && docker compose down --remove-orphans 2>/dev/null) || true
docker rm -f localai_qdrant localai_redis localai_loki localai_grafana localai_api localai_webui \
    > /dev/null 2>&1 || true
# Prune stopped localai_* containers to clear stale IDs before step 3
docker container prune -f --filter "label=com.docker.compose.project=localai" \
    > /dev/null 2>&1 || true
LAS_REMAINING=$(docker ps -a --format "{{.Names}}" 2>/dev/null | grep -c "^localai_" || true)
[ "$LAS_REMAINING" -gt 0 ] && add_warn "$LAS_REMAINING localai_* container(s) still present" \
    || ok "localAIStack container state clean"

# OpenClaw cleanup. --no-openclaw stops the native gateway (owner, 2026-12-21,
# #1137): the stamp then says OPENCLAW=no and stopUniverse.sh skips OpenClaw, so a
# gateway an earlier universe left running would outlive every stop and hold
# :18789 against the next regression preflight. The WebUI and browser compose
# services are still left as they are (#479).
if [ "$OPENCLAW" = "no" ]; then
    if launchctl print "gui/$(id -u)/org.realityengine.openclaw-gateway" >/dev/null 2>&1; then
        info "OpenClaw: stopping the native gateway (--no-openclaw, #1137)"
        if [ -x "$OCS_DIR/scripts/native-gateway.sh" ]; then
            (cd "$OCS_DIR" && ./scripts/native-gateway.sh down >/dev/null 2>&1) || true
        fi
        launchctl bootout "gui/$(id -u)/org.realityengine.openclaw-gateway" >/dev/null 2>&1 || true
        if launchctl print "gui/$(id -u)/org.realityengine.openclaw-gateway" >/dev/null 2>&1; then
            add_warn "native OpenClaw gateway still loaded after --no-openclaw stop"
        else
            ok "Native OpenClaw gateway stopped"
        fi
    fi
    info "OpenClaw: not started (--no-openclaw); WebUI and browser services left as is"
else
if [ -d "$OCS_DIR" ] && [ -f "$OCS_DIR/docker-compose.yml" ]; then
    (cd "$OCS_DIR" && docker compose down 2>/dev/null) || true
    docker rm -f openclaw-gateway open-webui browser > /dev/null 2>&1 || true
fi

# This stack's own native gateway (RealityEngine_CI#592): unload it cleanly, so the
# port check below finds the port free; start.sh --native loads it again.
if launchctl print "gui/$(id -u)/org.realityengine.openclaw-gateway" >/dev/null 2>&1; then
    (cd "$OCS_DIR" && ./scripts/native-gateway.sh down >/dev/null 2>&1) || true
fi

# Stop native openclaw-gateway if managed by launchd (frees the port for Docker)
_ocs_gw_port=18789
[ -f "$OCS_DIR/.env" ] && {
    _p=$(grep -E '^OPENCLAW_GATEWAY_PORT=' "$OCS_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true)
    [ -n "$_p" ] && _ocs_gw_port="$_p"
}
_OCS_LAUNCHD_PLIST="$HOME/Library/LaunchAgents/ai.openclaw.gateway.plist"
if launchctl print "gui/$(id -u)/ai.openclaw.gateway" >/dev/null 2>&1 || launchctl list 2>/dev/null | grep -q "ai.openclaw.gateway"; then
    info "Unloading native openclaw-gateway (launchd) to free port $_ocs_gw_port..."
    launchctl bootout "gui/$(id -u)/ai.openclaw.gateway" 2>/dev/null || launchctl unload "$_OCS_LAUNCHD_PLIST" 2>/dev/null || true
    OCS_NATIVE_UNLOADED=true
    ok "Native openclaw-gateway unloaded (restored by stopUniverse.sh)"
    sed -i '' "s/^OCS_NATIVE_UNLOADED=.*/OCS_NATIVE_UNLOADED=true/" \
        "$CI_DIR/.universe-engine-selection" 2>/dev/null || true
else
    _ocs_port_pid=$(lsof -ti TCP:"$_ocs_gw_port" -sTCP:LISTEN 2>/dev/null | head -1 || true)
    [ -n "$_ocs_port_pid" ] && { kill "$_ocs_port_pid" 2>/dev/null || true; sleep 1; }
fi
fi  # OPENCLAW != no

sleep 2
fi

[ "$FRESH_START" = true ] && warn "Fresh start — persisted perception state cleared; all images rebuilt no-cache"
[ "$FRESH_PROVIDER_CONTENT" = true ] && warn "Fresh provider content — Qdrant vector store cleared"

# ── Dry-run: print plan and exit without starting anything ────────────────────
if [ "$DRY_RUN" = true ]; then
    echo "BACnet provider: ${BACNET_ENABLED} (${BACNET_CONNECTION_STATE}); repo=${BACNET_REPO_DIR:-unselected}"
    if [ "$MULTI_ENGINE_MODE" = true ]; then
        _dry_run_mode="multi-engine ($ENGINES)"
    else
        _dry_run_mode="single-engine"
    fi
    echo ""
    echo "════════════════════════════════════════════════════════════════════"
    echo "  Dry-Run Plan  (pre-flight passed — nothing will be started)"
    echo "════════════════════════════════════════════════════════════════════"
    echo ""
    printf "  %-28s %s\n" "Mode"       "$_dry_run_mode"
    printf "  %-28s %s\n" "RE engine"  "$RE_ENGINE"
    printf "  %-28s %s\n" "PE engine"  "$PE_ENGINE"
    printf "  %-28s %s\n" "Fresh"              "$FRESH_START"
    printf "  %-28s %s\n" "Machine load"       "$MACHINE_LOAD"
    printf "  %-28s %s\n" "Machine corpus"     "$MACHINE_CORPUS ($_MACHINE_CORPUS_COUNT/${_FULL_MACHINE_CORPUS_COUNT:-?})"
    printf "  %-28s %s\n" "Full corpus post-load" "$POST_START_FULL_CORPUS"
    printf "  %-28s %s\n" "PE source bootstrap" "$PE_SOURCE_BOOTSTRAP"
    printf "  %-28s %s\n" "Validate corpus"    "$VALIDATE_CORPUS"
    printf "  %-28s %s\n" "RE_LOAD_MACHINES"   "$_RE_LOAD_MACHINES"
    printf "  %-28s %s\n" "OpenClaw"           "$OPENCLAW"
    printf "  %-28s %s\n" "OpenClaw agents"    "$AGENT_PROFILE"
    printf "  %-28s %s\n" "OpenClaw runtime"   "$OPENCLAW_RUNTIME"
    printf "  %-28s %s\n" "Host IP"    "$HOST_IP"
    if [ "$MULTI_ENGINE_MODE" = true ]; then
        echo ""
        echo "  Instances that would spawn:"
        IFS=',' read -ra _dr_specs <<< "$ENGINES"
        _dr_idx_s=0; _dr_idx_c=0; _dr_idx_l=0; _dr_idx_r=0; _dr_idx_g=0
        for _dr_spec in "${_dr_specs[@]}"; do
            _dr_rt=$(echo "$_dr_spec" | cut -d: -f1 | tr -d ' ')
            _dr_ct=$(echo "$_dr_spec" | cut -d: -f2 | tr -d ' ')
            _dr_ct="${_dr_ct:-1}"
            case "$_dr_rt" in
                scala) _dr_base_pe=$SCALA_PE_BASE; _dr_base_re=$(( SCALA_PE_BASE + 1 )) ;;
                cpp)   _dr_base_pe=$CPP_PE_BASE;   _dr_base_re=$(( CPP_PE_BASE + 1 ))   ;;
                lsp)   _dr_base_pe=$LSP_PE_BASE;   _dr_base_re=$(( LSP_PE_BASE + 1 ))   ;;
                rust)  _dr_base_pe=$RUST_PE_BASE;  _dr_base_re=$(( RUST_PE_BASE + 1 ))  ;;
                go)    _dr_base_pe=$GO_PE_BASE;    _dr_base_re=$(( GO_PE_BASE + 1 ))    ;;
                *) continue ;;
            esac
            for (( _dr_i=1; _dr_i<=_dr_ct; _dr_i++ )); do
                case "$_dr_rt" in
                    scala) _dr_idx_s=$((_dr_idx_s+1)); _dr_idx=$_dr_idx_s ;;
                    cpp)   _dr_idx_c=$((_dr_idx_c+1)); _dr_idx=$_dr_idx_c ;;
                    lsp)   _dr_idx_l=$((_dr_idx_l+1)); _dr_idx=$_dr_idx_l ;;
                    rust)  _dr_idx_r=$((_dr_idx_r+1)); _dr_idx=$_dr_idx_r ;;
                    go)    _dr_idx_g=$((_dr_idx_g+1)); _dr_idx=$_dr_idx_g ;;
                esac
                # The preview duplicates the deterministic arithmetic rather
                # than calling allocate_ports, because a dry run must not claim
                # a port. Under --free-ports there is no number to predict, so
                # say that instead of printing one that will not be used.
                if [ "$RE_FREE_PORTS" = "true" ]; then
                    _dr_re="assigned-at-spawn"
                    _dr_pe="assigned-at-spawn"
                else
                    _dr_re=$(( _dr_base_re + (_dr_idx-1)*100 ))
                    _dr_pe=$(( _dr_base_pe + (_dr_idx-1)*100 ))
                fi
                case "$_dr_rt" in
                    scala) _dr_dir="$SCALA_DIR" ;;
                    cpp)   _dr_dir="$CPP_DIR" ;;
                    lsp)   _dr_dir="$LSP_DIR" ;;
                    *)     _dr_dir="" ;;
                esac
                if [ -n "$_dr_dir" ]; then
                    printf "    %-16s RE=%-6s PE=%-6s start.sh=%s\n" \
                        "${_dr_rt}-${_dr_idx}" "$HOST_IP:$_dr_re" "$HOST_IP:$_dr_pe" \
                        "$_dr_dir/start.sh"
                else
                    printf "    %-16s RE=%-6s PE=%-6s via scripts/engine-instance.sh\n" \
                        "${_dr_rt}-${_dr_idx}" "$HOST_IP:$_dr_re" "$HOST_IP:$_dr_pe"
                fi
            done
        done
        printf "  %-28s %s\n" "Registry" "$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json"
    else
        echo ""
        echo "  Docker services that would start:"
        if [ "$LOCAL_AI_ENABLED" = true ]; then
            echo "    CI Loki · Qdrant · Redis · RE API (Scala) · Visualizer · PE · localAIStack API"
        else
            echo "    CI Loki · Qdrant · Redis · RE API (Scala) · Visualizer · PE"
        fi
    fi
    echo ""
    echo "  Machine load:       $MACHINE_LOAD  (RE_LOAD_MACHINES=$_RE_LOAD_MACHINES)"
    echo "  Machine corpus:     $MACHINE_CORPUS ($_MACHINE_CORPUS_COUNT/${_FULL_MACHINE_CORPUS_COUNT:-?})"
    echo "  Full corpus load:   $POST_START_FULL_CORPUS"
    echo "  PE bootstrap:       $PE_SOURCE_BOOTSTRAP"
    echo "  Validate corpus:    $VALIDATE_CORPUS"
    echo ""
    echo "  Pre-flight: PASSED — run without --dry-run to start"
    echo ""
    exit 0
fi

# =============================================================================
hdr "2 · Ollama"
# =============================================================================

if [ "$LOCAL_AI_ENABLED" != true ]; then
    info "Ollama: skipped (--no-local-ai)"
elif curl -sf http://localhost:11434/api/tags > /dev/null 2>&1; then
    ok "Ollama already running"
else
    info "Starting Ollama..."
    ollama serve > /tmp/ollama_universe.log 2>&1 &
    echo $! > /tmp/ollama_universe.pid
    poll_http "http://localhost:11434/api/tags" "Ollama ready" 30 "-sf" || \
        die "Ollama failed to start — log: /tmp/ollama_universe.log"
fi

# Lane TLS for localAIStack and Ollama (localAIStack#172). The lane's PKI is
# prepared here, ahead of stage 3, because Qdrant and Redis start there on the
# lane overlay; the instance registry's lane_tls_init below is idempotent.
# Ollama serves no TLS, so every client reaches it through its TLS front
# (owner option a, #668); the front starts whenever Ollama is up.
lane_tls_ollama_front_stop
if lane_tls_enabled; then
    lane_tls_init "$UNIVERSE_PKI_LANE" || die "RE_TLS=on but the $UNIVERSE_PKI_LANE lane PKI is unusable (scripts/lib/re_pki.py)"
    lane_tls_localai "$HOST_IP" || die "RE_TLS=on but localAIStack's lane certificates could not be issued"
    ok "localAIStack lane certificates: $LANE_TLS_LOCALAI_DIR"
    lane_tls_observability || die "RE_TLS=on but the observability stack's lane certificates could not be issued"
    ok "Observability lane certificates: $LANE_TLS_OBS_DIR"
    if curl -sf --max-time 3 http://localhost:11434/api/version > /dev/null 2>&1; then
        lane_tls_ollama_front_start "$LAS_DIR" "$HOST_IP" || \
            die "Ollama's TLS front did not start — log: $LANE_OLLAMA_FRONT_LOG"
        ok "Ollama TLS front: $(lane_ollama_url host) → 127.0.0.1:11434 (TLS 1.3, mTLS)"
    else
        info "Ollama not running: its TLS front is not started"
    fi
fi

if [ "$LOCAL_AI_ENABLED" = true ]; then
    # Versions of the host services against this release's requirements and the
    # current public releases (RealityEngine_CI#592). Warns, and files or
    # refreshes a host-update issue; it never stops a development universe.
    REALITYENGINE_DIR="${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/host" \
        "$CI_DIR/release/realityengine" host-check --warn-only || true
    set +e
    TAGS_JSON=$(curl -sf http://localhost:11434/api/tags 2>/dev/null || echo '{"models":[]}')
    set -e

    # Check the models localAI and OpenClaw will actually ask for, each resolved
    # the way that consumer resolves it (scripts/lib/ollama-models.sh).
    _ocs_for_models=""
    [ "$OPENCLAW" != no ] && _ocs_for_models="$OCS_DIR"
    _llm_model=""
    _openclaw_models=()
    while IFS=$'\t' read -r _consumer _model; do
        [ -n "$_model" ] || continue
        [ "$_consumer" = localai-llm ] && _llm_model="$_model"
        [ "$_consumer" = openclaw ] && _openclaw_models+=("$_model")
        if ollama_has_model "$TAGS_JSON" "$_model"; then ok "Model ($_consumer): $_model"
        else add_warn "Ollama model '$_model' ($_consumer) not found — pull with:  ollama pull $_model"
             warn "Model not found ($_consumer): $_model"
        fi
    done < <(universe_ollama_models "$LAS_DIR" "$_ocs_for_models")
    # OpenClaw's config outlives a universe: OPENCLAW_DEFAULT_MODEL only seeds a
    # fresh one, so agents keep the model they were generated with.
    for _model in "${_openclaw_models[@]}"; do
        if [ -n "$_llm_model" ] && [ "$_model" != "$_llm_model" ]; then
            add_warn "OpenClaw assigns '$_model' but localAI uses '$_llm_model' — switch with:  (cd $OCS_DIR && scripts/set-model.sh $_llm_model)"
            warn "OpenClaw model $_model differs from localAI's $_llm_model"
        fi
    done
fi

# =============================================================================
hdr "3 · Infrastructure  (CI Loki + Qdrant + Redis)"
# =============================================================================

if [ "$FRESH_START" = true ]; then
    clear_perception_state
fi

info "Starting Loki (CI) + Qdrant + Redis..."
# Once, in this shell: every las_compose runs in a subshell, which cannot export.
localai_instance_uuid
[ -n "$LOCALAI_INSTANCE_UUID" ] && ok "localAI clock participant: $LOCALAI_INSTANCE_UUID"
# shellcheck disable=SC2046  # obs_fronts prints service names, split on purpose
(cd "$CI_DIR" && obs_compose up -d --remove-orphans loki $(obs_fronts loki) \
    2>/tmp/infra_start_err.log) > /dev/null || \
    die "docker compose up failed for Loki\n$(tail -5 /tmp/infra_start_err.log 2>/dev/null)"
(cd "$LAS_DIR" && las_compose up -d --remove-orphans qdrant redis \
    2>>/tmp/infra_start_err.log) > /dev/null || \
    die "docker compose up failed for Qdrant/Redis\n$(tail -5 /tmp/infra_start_err.log 2>/dev/null)"

info "Waiting for Loki..."
if lane_tls_enabled; then
    poll_lane "https://localhost:3100/ready" "Loki ready (TLS 1.3, mTLS)" 90 || \
        die "Loki failed — check:  docker logs reality-engine-loki"
else
    poll_http "https://localhost:3100/ready" "Loki ready" 90 "-skf" || \
        die "Loki failed — check:  docker logs reality-engine-loki"
fi

info "Waiting for Qdrant..."
if lane_tls_enabled; then
    poll_lane "https://localhost:4333/collections" "Qdrant ready (TLS, mTLS)" 30 || \
        die "Qdrant failed — check:  docker logs localai_qdrant"
else
    poll_http "http://localhost:4333/collections" "Qdrant ready" 30 "-sf" || \
        die "Qdrant failed — check:  docker logs localai_qdrant"
fi

info "Waiting for Redis..."
_redis_cli=(redis-cli)
lane_tls_enabled && _redis_cli=(redis-cli --tls --cacert /run/re-tls/ca.crt \
    --cert /run/re-tls/service/chain.pem --key /run/re-tls/service/key.pem -h localhost)
n=0
while [ "$n" -lt 20 ]; do
    docker exec localai_redis "${_redis_cli[@]}" ping 2>/dev/null | grep -q "PONG" && { ok "Redis ready"; break; }
    n=$((n+1)); echo -n "."; sleep 2
done
echo ""
[ "$n" -ge 20 ] && die "Redis failed — check:  docker logs localai_redis"

# =============================================================================
# Instance registry helpers — used by BOTH lanes
# =============================================================================
# The instance registry was originally raised only when --engines was given, so
# the single-engine Docker lane published none. Every consumer that resolves
# endpoints from it therefore had nothing to read in that footprint, and the
# three instance-registry-backed suites in the deployment gate could not run —
# which --deployment scores as a failure, so they failed identically whether the
# engines were healthy or absent (RealityEngine_CI#363). One instance is still an
# instance: since #278 the instance registry is the authoritative endpoint source
# rather than a multi-engine extra, so both lanes raise it.

# Start the instance-registry REST shim and record the allocation template.
instance_registry_start() {
    # In free-port mode the instance registry itself must not remain a fixed
    # collision point. Claim it before the shim is started and publish the
    # selected port through the same instance registry consumers already use.
    if [ "$RE_FREE_PORTS" = "true" ]; then
        _claim_free_port || die "Cannot allocate a free instance-registry port"
        REGISTRY_PORT="$_RE_ALLOCATED_PORT"
        export REGISTRY_PORT
    fi
    refuse_live_instance_registry
    rm -f "$REGISTRY_FILE"
    # Lane TLS on (#732): the shim serves TLS 1.3 with mTLS, under a server
    # certificate of its own from the lane CA.
    unset REGISTRY_TLS_CERT REGISTRY_TLS_KEY REGISTRY_TLS_CA REGISTRY_TLS_CRL
    if lane_tls_enabled; then
        lane_tls_issue_service registry "$HOST_IP" \
            || die "RE_TLS=on but the instance registry's certificate could not be issued"
        REGISTRY_TLS_CERT="$SVC_TLS_CERT" REGISTRY_TLS_KEY="$SVC_TLS_KEY"
        REGISTRY_TLS_CA="$LANE_TLS_CA" REGISTRY_TLS_CRL="$LANE_TLS_CRL"
    fi
    registry_start_server
    # Poll until the REST shim accepts connections (python3 server takes 1-2 s to bind)
    _reg_n=0
    while [ "$_reg_n" -lt 10 ]; do
        lane_curl_get "$(lane_tls_scheme)://127.0.0.1:${REGISTRY_PORT}/re-registry.json" -sf -o /dev/null > /dev/null 2>&1 && break
        _reg_n=$((_reg_n+1)); sleep 1
    done
    if [ "$_reg_n" -ge 10 ]; then
        die "Instance-registry REST shim on :${REGISTRY_PORT} did not become ready"
    fi
    ok "Instance-registry REST shim ready  $(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json"
    printf '%s://%s:%s/re-registry.json\n' "$(lane_tls_scheme)" "$HOST_IP" "$REGISTRY_PORT" \
        > "$CI_DIR/.universe-registry-url"
    # Every consumer started after this point must read the instance registry
    # this universe actually serves. This path wrote the URL to a file and never
    # exported it, which went unnoticed only while the shim sat on 5999 and the
    # consumers' own defaults happened to match. Under --free-ports the shim is
    # elsewhere: localAIStack kept its compose default
    # (host.docker.internal:5999), found no instance registry, fell back to its
    # single RE_URL/PE_URL and served cpp-1 alone (opt3-1456, 2026-10-05). Set
    # unconditionally: an inherited value from another shell or an earlier
    # universe is precisely the stale address this guards against.
    _universe_registry_url="$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json"
    if [ -n "${RE_REGISTRY_URL:-}" ] && [ "$RE_REGISTRY_URL" != "$_universe_registry_url" ]; then
        warn "RE_REGISTRY_URL was $RE_REGISTRY_URL; this universe's instance registry is $_universe_registry_url, using it"
    fi
    export RE_REGISTRY_URL="$_universe_registry_url"
    # Which allocation template produced the ports. Deterministic today;
    # --free-ports (#278 step 4) records "free" instead, and the same
    # instance-registry field is then the only thing distinguishing the two worlds.
    registry_set_allocation "$([ "$RE_FREE_PORTS" = "true" ] && echo free || echo deterministic)" 100
}

# Publish the address that actually answers, not the one we assume.
#
# The Manager frontend binds loopback only — `127.0.0.1:5173` — so publishing it
# at $HOST_IP names an address nothing is listening on. That is invisible on
# a hosted runner, where HOST_IP *is* 127.0.0.1 and the two strings are the
# same, and breaks every e2e spec on a workstation, where HOST_IP is the LAN
# address. An instance registry whose entries cannot be dialled is worse than
# no instance registry, because consumers trust it (#278).
_publish_service() {
    local name="$1" port="$2" path="${3:-/}" scheme="${4:-http}"
    local lan="$scheme://$HOST_IP:$port" loop="$scheme://localhost:$port"
    # A service on the lane's TLS is probed with the lane CA and the harness
    # certificate (#732); the others keep their old probe until they move.
    local probe="curl -skf"
    [ "$scheme" = https ] && lane_tls_enabled && probe="lane_curl_get"
    if $probe "$lan$path" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
        registry_set_service "$name" "$lan"
    elif $probe "$loop$path" -sf --max-time 3 -o /dev/null >/dev/null 2>&1; then
        registry_set_service "$name" "$loop"
        info "  $name published on localhost (binds loopback only)"
    else
        # Neither answered — publish the LAN form so the entry exists and a
        # consumer fails against a stated address rather than a missing key.
        registry_set_service "$name" "$lan"
    fi
}

# =============================================================================
# 3.5 · Instance Registry  (multi-engine mode only)
# =============================================================================
if [ "$MULTI_ENGINE_MODE" = true ]; then
    hdr "3.5 · Instance Registry + Multi-Engine Spawn"
    info "Host LAN IP: $HOST_IP"

    # Refuse to launch engines that are not built from their current source.
    #
    # This spawns each repo's checked-in artifact. A stale one produces a
    # universe that looks correct and answers a different question: on
    # 2026-08-22 both Scala jars predated that morning's merge, and the
    # resulting three-engine divergence was investigated as an engine defect
    # before the build skew was found. Only engines are gated — the corpus and
    # the service repos run from source and cannot go stale this way.
    # Deliberately NOT tied to --warn-only. That flag means "tolerate a sibling
    # version mismatch", and the regression harness passes it on every run — so
    # reusing it here would disable this check on precisely the lane that most
    # needs it. Override is explicit and separate: RE_SKIP_PROVENANCE=1.
    if [ "${RE_SKIP_PROVENANCE:-0}" = "1" ]; then
        warn "RE_SKIP_PROVENANCE=1 — engine build provenance not verified"
    else
        # Rust and Go are voters (#839): when the spec starts them, their
        # binaries are held to the same gate as the other three.
        _prov_repos=cpp,scala,lsp
        for _r in rust go; do
            [[ ",$ENGINES," == *",$_r:"* ]] && _prov_repos+=",$_r"
        done
        python3 "$CI_DIR/scripts/verify-build-provenance.py" --repos "$_prov_repos" --lane "${RE_PROVENANCE_LANE:-local}" \
            || die "engine build provenance failed — rebuild the engines, or set RE_SKIP_PROVENANCE=1 to override deliberately"
    fi

    # Lane TLS (#732): prepare the native lane's CA and the harness certificate,
    # before the instance registry, which serves over TLS when the lane is on.
    # With RE_TLS off (the default) nothing changes for the engines; with it on
    # an unusable PKI stops the universe rather than starting it plaintext.
    lane_tls_init native || die "RE_TLS=on but the native lane PKI is unusable (scripts/lib/re_pki.py)"
    lane_tls_enabled && info "Lane TLS on: instances get RE_TLS_* and register https URLs (#668)"

    instance_registry_start

    # Publish the non-instance endpoints (RealityEngine_CI#278 step 1).
    #
    # The registry answers "where is engine X" and nothing else, so every
    # consumer needing the Manager, the shim, MCP or the broker hardcoded a
    # literal — 19 across the two workflow files, and five of six e2e specs.
    #
    # Written here and read by nothing yet. Allocation is still deterministic,
    # so these are the same numbers the consumers already hardcode: the contract
    # can be reviewed while provably inert, and each consumer's conversion then
    # changes no behaviour. The values become interesting only when
    # --free-ports lands and they stop being predictable.
    _publish_service "registry"         "${REGISTRY_PORT}" "/re-registry.json" "$(lane_tls_scheme)"
    _publish_service "manager_backend"  3001 "/health" "$(lane_tls_scheme)"
    _publish_service "manager_frontend" 5173 "/"       "$(lane_tls_scheme)"
    [ -n "${MQTT_BROKER_URL:-}" ] && registry_set_service "mqtt" "$MQTT_BROKER_URL"
    if [ "${BACNET_CONNECTION_STATE:-}" = CONNECTED_NOT_BACNET_QUALIFIED ]; then
        registry_set_service "bacnet-agent-control" "$BACNET_MCP_URL"
    fi
    [ -n "${MCP_URL:-}" ]         && registry_set_service "mcp" "$MCP_URL"
    [ -n "${SWAGGER_URL:-}" ]     && registry_set_service "swagger" "$SWAGGER_URL"

    # Seed the perceptual space at the width the corpus will drive it to.
    #
    # A seed, not a limit. Every engine grows its Reality Event length during
    # machine loading to fit each declared mapping, so a universe launched at
    # 7680 against a corpus mapping to 16944 reaches 16944 on its own and every
    # machine is resident and live. Seeding at the final width just avoids the
    # reallocations on the way there and lets this report one number up front.
    #
    # This block previously claimed that a smaller seed left machines "inert".
    # It does not, and the evidence for that claim was a misreport: GET
    # /api/config returned the seed rather than the grown space on cpp and
    # scala, and the grown space on lsp, so a default launch read 7680/7680/
    # 16944 and the split looked like an engine disagreement
    # (RealityEngine_CI#422).
    #
    # An explicit VECTOR_DIMENSION is never overridden. It is a seed either way,
    # so a small one costs reallocations and nothing else.
    resolve_vector_dimension "$MACHINES_DIR/machines"
    export VECTOR_DIMENSION
    if [ "${CORPUS_REQUIRED_DIM:-0}" -le 0 ] 2>/dev/null; then
        add_warn "could not read a dimension requirement from $MACHINES_DIR/machines — seeding the perceptual space at ${VECTOR_DIMENSION}"
    elif [ "$VECTOR_DIMENSION" -lt "$CORPUS_REQUIRED_DIM" ]; then
        info "Perceptual space seeded at ${VECTOR_DIMENSION}; the corpus will grow it to ${CORPUS_REQUIRED_DIM} during loading"
    else
        info "Perceptual space seeded at ${VECTOR_DIMENSION} (corpus requires ${CORPUS_REQUIRED_DIM})"
    fi

    # Preflight visibility on held native instance locks (#636): list every live
    # lock up front with its instance key, UUID, PID, and command line. By
    # default #637 allocates sibling UUIDs for concurrent universes; set
    # RE_REFUSE_HELD_LOCKS=true to abort before spawning anything.
    _held_locks=()
    while read -r _lk_key _lk_uuid _lk_pid; do
        [ -n "$_lk_pid" ] || continue
        _lk_cmd=$(ps -o command= -p "$_lk_pid" 2>/dev/null || true)
        _held_locks+=("${_lk_key} (${_lk_uuid}) — PID ${_lk_pid} ${_lk_cmd:0:140}")
    done < <(instance_uuid_live_named 2>/dev/null || true)
    if [ "${#_held_locks[@]}" -gt 0 ]; then
        warn "Live instance lock(s) currently held under $INSTANCE_CLOCK_DIR:"
        for _hl in "${_held_locks[@]}"; do
            warn "  $_hl"
        done
        if [ "${RE_REFUSE_HELD_LOCKS:-false}" = "true" ]; then
            die "Refusing startup because ${#_held_locks[@]} instance lock(s) are held (RE_REFUSE_HELD_LOCKS=true; run ./stopUniverse.sh --stop-orphans to clear orphans)"
        fi
        info "Concurrent-universe allocation (#637) will assign sibling UUIDs where needed"
    fi

    # Parse --engines=scala:2,cpp:1 and spawn each set of instances
    INSTANCE_IDX_SCALA=0; INSTANCE_IDX_CPP=0; INSTANCE_IDX_LSP=0
    _HOOK_SPAWNS=()
    IFS=',' read -ra _ENGINE_SPECS <<< "$ENGINES"
    for _spec in "${_ENGINE_SPECS[@]}"; do
        _runtime=$(echo "$_spec" | cut -d: -f1 | tr -d ' ')
        _count=$(echo  "$_spec" | cut -d: -f2 | tr -d ' ')
        _count="${_count:-1}"
        if ! [[ "$_count" =~ ^[1-9][0-9]*$ ]]; then
            die "Invalid count '${_count}' for runtime '${_runtime}' — must be a positive integer"
        fi
        case "$_runtime" in
            scala)
                for (( _i=1; _i<=_count; _i++ )); do
                    INSTANCE_IDX_SCALA=$(( INSTANCE_IDX_SCALA + 1 ))
                    spawn_scala_instance "scala-${INSTANCE_IDX_SCALA}" "$INSTANCE_IDX_SCALA"
                done ;;
            cpp)
                for (( _i=1; _i<=_count; _i++ )); do
                    INSTANCE_IDX_CPP=$(( INSTANCE_IDX_CPP + 1 ))
                    spawn_cpp_instance "cpp-${INSTANCE_IDX_CPP}" "$INSTANCE_IDX_CPP"
                done ;;
            lsp)
                for (( _i=1; _i<=_count; _i++ )); do
                    INSTANCE_IDX_LSP=$(( INSTANCE_IDX_LSP + 1 ))
                    spawn_lsp_instance "lsp-${INSTANCE_IDX_LSP}" "$INSTANCE_IDX_LSP"
                done ;;
            rust|go)
                # Voters (owner, 2026-12-09, #839), started through
                # scripts/engine-instance.sh once cpp, lsp and scala are up:
                # it reads the universe's width and lane from them (#963).
                for (( _i=1; _i<=_count; _i++ )); do
                    _HOOK_SPAWNS+=("$_runtime")
                done ;;
            *)
                die "Unknown runtime in --engines spec: '$_runtime'" ;;
        esac
    done

    # Rust and Go: built through CI, started and registered as voters by the
    # launch hook, the same code Manager's settings call (lib/follower-instance.sh
    # starts the pair). Every comparison counts them: the quorum is N-of-N over
    # all of them (docs/QUORUM_CONTRACT.md section 1).
    # Use the common PE launch seed, not a resident RE's grown output extent.
    # Otherwise Rust/Go start wider than the other PEs on the same corpus.
    for _f_runtime in ${_HOOK_SPAWNS[@]+"${_HOOK_SPAWNS[@]}"}; do
        info "Spawning $_f_runtime (scripts/engine-instance.sh)"
        RE_TLS="${RE_TLS:-off}" RE_FREE_PORTS="$RE_FREE_PORTS" \
            "$CI_DIR/scripts/engine-instance.sh" add "$_f_runtime" --corpus "$MACHINES_DIR/machines" --width "$VECTOR_DIMENSION" \
            > "/tmp/engine-instance-${_f_runtime}.out" 2> "/tmp/engine-instance-${_f_runtime}.log" \
            || die "$_f_runtime did not start — log: /tmp/engine-instance-${_f_runtime}.log"
        ok "$(cat "/tmp/engine-instance-${_f_runtime}.out")"
    done

    # Generate nginx upstreams from registry (for Docker TLS proxy if running)
    bash "$CI_DIR/scripts/gen-nginx-upstreams.sh" 2>/dev/null || true

    _inst_count=$(registry_ids 2>/dev/null | wc -l | tr -d ' ')
    ok "$_inst_count instance(s) registered"

    # Re-record the allocation now that the instances exist, so `effective` and
    # `shifted` reflect the ports actually taken rather than the nominal bases.
    # Idempotent; the earlier call published the mode in case a spawn failed.
    #
    # Departing from the built-in default is routine, not an error: allocation
    # fails rather than shifts when a base is busy, so a host whose base is taken
    # (macOS gives 5000 to AirPlay Receiver) pins another in .env — here
    # SCALA_PE_BASE=5100. A registry publishing only the default would contradict
    # the endpoints beside it.
    registry_set_allocation "$([ "$RE_FREE_PORTS" = "true" ] && echo free || echo deterministic)" 100
    _alloc_shifted=$(registry_allocation \
        | python3 -c "import json,sys; print(','.join(json.load(sys.stdin).get('shifted',[])))" 2>/dev/null || true)
    [ -n "$_alloc_shifted" ] && info "Port template shifted for: $_alloc_shifted (occupied base port)"

    # ── Corpus load phase ─────────────────────────────────────────────────────
    case "$MACHINE_LOAD" in
        runtime)
            # RE loaded corpus from MACHINES_DIR at boot (RE_LOAD_MACHINES=1).
            # No CI seeding needed. Bootstrap PE sources if requested.
            info "Machine load: runtime — corpus loaded by each RE at boot"
            if [ "$PE_SOURCE_BOOTSTRAP" = "auto" ]; then
                while IFS= read -r _inst_id; do
                    _inst_entry=$(registry_get "$_inst_id" 2>/dev/null || true)
                    _pe_url=$(echo "$_inst_entry" \
                        | python3 -c "import json,sys; print(json.load(sys.stdin).get('pe_url',''))" 2>/dev/null || true)
                    [ -z "$_pe_url" ] && continue
                    info "PE source bootstrap → $_inst_id ($_pe_url)..."
                    bash "$CI_DIR/scripts/pe-source-bootstrap.sh" "$_pe_url" \
                        > "/tmp/pe_bootstrap_${_inst_id}.log" 2>&1 \
                        && ok "PE sources bootstrapped ($_inst_id)" \
                        || add_warn "PE bootstrap for $_inst_id had errors — check /tmp/pe_bootstrap_${_inst_id}.log"
                done < <(registry_ids 2>/dev/null)
            fi
            ;;
        ci-seed)
            # RE started empty (RE_LOAD_MACHINES=0). CI seeds RE, then PE bootstrap.
            _seed_ok=true
            if [ "$VALIDATE_CORPUS" = "once" ] && [ -x "$MACHINES_DIR/scripts/validate-corpus.sh" ]; then
                info "Validating machine corpus..."
                if bash "$MACHINES_DIR/scripts/validate-corpus.sh" > /tmp/corpus_validate.log 2>&1; then
                    ok "Machine corpus valid"
                else
                    add_warn "Machine corpus validation failed — seed skipped (check /tmp/corpus_validate.log)"
                    _seed_ok=false
                fi
            fi
            if [ "$_seed_ok" = true ] && [ -x "$MACHINES_DIR/scripts/seed-machines.sh" ]; then
                while IFS= read -r _inst_id; do
                    _inst_entry=$(registry_get "$_inst_id" 2>/dev/null || true)
                    _re_url=$(echo "$_inst_entry" \
                        | python3 -c "import json,sys; print(json.load(sys.stdin).get('re_url',''))" 2>/dev/null || true)
                    _pe_url=$(echo "$_inst_entry" \
                        | python3 -c "import json,sys; print(json.load(sys.stdin).get('pe_url',''))" 2>/dev/null || true)
                    [ -z "$_re_url" ] && continue
                    info "Seeding RE machines → $_inst_id ($_re_url)..."
                    bash "$MACHINES_DIR/scripts/seed-machines.sh" --re-only "$_re_url" \
                        > "/tmp/corpus_seed_${_inst_id}.log" 2>&1 \
                        || add_warn "RE seed to $_inst_id completed with errors — check /tmp/corpus_seed_${_inst_id}.log"
                    if [ "$PE_SOURCE_BOOTSTRAP" = "auto" ] && [ -n "$_pe_url" ]; then
                        info "PE source bootstrap → $_inst_id ($_pe_url)..."
                        bash "$CI_DIR/scripts/pe-source-bootstrap.sh" "$_pe_url" \
                            >> "/tmp/corpus_seed_${_inst_id}.log" 2>&1 \
                            || add_warn "PE bootstrap for $_inst_id had errors"
                    fi
                done < <(registry_ids 2>/dev/null)
            fi
            ;;
        none)
            info "Machine load: none — RE empty, no seeding, no PE bootstrap"
            ;;
    esac
fi

# =============================================================================
hdr "4 · RealityEngine  (Scala/Akka built from RealityEngine_Scala)"
# =============================================================================

# ── manager-native: delegate Visualizer + PE to RealityEngine_Manager ─────
# When --manager-native is set the Docker compose stack runs only the RE API
# (Scala), Loki, Grafana, and the tls-proxy. Visualizer starts natively
# via RealityEngine_Manager/start.sh and points at the Docker public RE/PE endpoints.
# This mode is useful for frontend/PE development without Docker rebuilds.
if [ "$MANAGER_NATIVE" = true ]; then
    [ -d "$MGR_DIR" ] || die "--manager-native requires RealityEngine_Manager at $MGR_DIR"
    [ -x "$MGR_DIR/start.sh" ] || die "$MGR_DIR/start.sh missing or not executable"
    info "--manager-native: Visualizer + PE will be started via RealityEngine_Manager/start.sh"
    info "  RE API: https://localhost:5001  PE: https://localhost:3004"
fi

# ── Asset storage (--assets; localAssetStorageStack ROADMAP phase 11) ──────
# The stack's own up.js issues its certificates from this lane's PKI, starts
# assets-css, assets-dokieli and the lifecycle API, and writes runtime/
# registry.json. With the lane on, the lifecycle reaches the engines through
# the instance registry (continuation rule 7, frame lanes); with it off, its
# engine link stays unwired and says so. Manager then runs workflow
# instantiation against the lifecycle. Started before Manager, which needs
# its address and engine token.
ASSETS_LIFECYCLE_URL=""
ASSETS_ENGINE_TOKEN_FILE=""
# Manager's ACS Guardian token: it registers asks for review (RealityEngine_CI#1187).
ASSETS_GUARDIAN_TOKEN_FILE=""
ASSETS_AAUTH_POLICY_TOKEN_FILE=""
ASSETS_STAMP="$CI_DIR/.universe-assets"
# The PEs' frame-starter material (RealityEngine_CI#972, option A C2;
# SURFACE_SPEC "Frame starter"): the shared key an oracle holds, each
# instance's sole-use key, and the lifecycle's address, written where every PE
# reads them at use time ($RE_SECRETS_DIR/RealityEngine_CI/), 0600. A PE's role
# stays off until it is set (Visualizer Settings › Agentic workflow, or
# PE_FRAME_STARTER); a key here starts nothing by itself.
write_frame_starter_keys() {
    local dir="$1" lass_secrets="$RE_SECRETS_DIR/localAssetStorageStack"
    ( umask 077
      grep '^STARTER_TOKEN=' "$lass_secrets/service.env" | cut -d= -f2- | tr -d '\n' > "$dir/lifecycle-starter-shared.token"
      printf '%s\n' "$ASSETS_LIFECYCLE_URL" > "$dir/lifecycle-starter.url" )
    [ -s "$dir/lifecycle-starter-shared.token" ] || die "Asset storage: no STARTER_TOKEN in $lass_secrets/service.env (up.js makes it)"
    python3 - "$lass_secrets/starter-tokens.json" "$dir" <<'PYEOF' || die "Asset storage: the instances' starter keys could not be written"
import json, os, sys
held, out = sys.argv[1:]
keys = json.load(open(held)) if os.path.exists(held) else {}
for uuid, key in keys.items():
    path = os.path.join(out, f"lifecycle-starter-{uuid}.token")
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key + "\n")
    os.replace(path + ".tmp", path)
print(f"{len(keys)} instance key(s)")
PYEOF
    ok "Asset storage: frame-starter keys in $dir (every PE starts with its starter off)"
}

start_asset_stack() {
    [ -d "$LASS_DIR" ] || die "--assets: localAssetStorageStack not found at $LASS_DIR"
    command -v node >/dev/null 2>&1 || die "--assets needs Node"
    # The stack's service tokens and accounts live in the secrets home
    # ($RE_SECRETS_DIR/localAssetStorageStack/), made once by up.js and shared by
    # every checkout as the pod store volume is. The .env keeps only operator
    # settings; seed ASSETS_PEOPLE there when the stack has none.
    if [ ! -f "$LASS_DIR/.env" ]; then
        ( umask 077; printf 'ASSETS_PEOPLE=author:author,reviewer:reviewer\n' > "$LASS_DIR/.env" )
    fi
    local registry_env=()
    if lane_tls_enabled; then
        registry_env=(RE_REGISTRY_URL="$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json")
    else
        warn "Asset storage: RE_TLS is off, so the lifecycle's engine link stays unwired (rule 7 'unchecked', lanes not sent)"
    fi
    # Each engine instance gets a pod of its own and a sole-use frame-starter
    # key (RealityEngine_CI#972, option A C2; owner, 2026-12-04): up.js reads
    # the instances, {"<id>": "<instance uuid>"}, from the instance registry
    # as it stands. A sandbox replica never joins it, so it gets neither.
    local assets_instances
    assets_instances="$(re_secrets_repo_dir RealityEngine_CI)/assets-instances.json"
    python3 - "$REGISTRY_FILE" "$assets_instances" <<'PYEOF'
import json, os, sys
registry, out = sys.argv[1:]
try:
    instances = json.load(open(registry)).get("instances", [])
except (OSError, ValueError):
    instances = []
table = {i["id"]: i["instance_uuid"] for i in instances if i.get("instance_uuid")}
tmp = out + ".tmp"
with open(tmp, "w") as f:
    json.dump(table, f, indent=2, sort_keys=True)
    f.write("\n")
os.replace(tmp, out)
PYEOF
    registry_env+=(ASSETS_INSTANCES="$assets_instances")
    # Phase C migration opt-in for localAssetStorageStack#83 (AAUTH-12, D5):
    # lifecycle defaults AAUTH_ALLOW_LEGACY_BEARER_CAPABILITY=false, while
    # Manager step runners & llcs ifrs_workflow migrate in AAUTH-13+. Overridable
    # to false for certification runs; removed completely in RealityEngine_CI#1212.
    registry_env+=(AAUTH_ALLOW_LEGACY_BEARER_CAPABILITY="${AAUTH_ALLOW_LEGACY_BEARER_CAPABILITY:-true}")
    info "Asset storage: starting assets-css, assets-dokieli and the lifecycle API"
    # The stack is its own compose project: a COMPOSE_PROJECT_NAME meant for
    # this repo's stacks would put it in theirs, where the next
    # `up --remove-orphans` removes it.
    if ! (cd "$LASS_DIR" && env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE ${registry_env[@]+"${registry_env[@]}"} RE_PKI="$LANE_TLS_PKI" \
            node scripts/up.js > /tmp/asset_storage_up.log 2>&1); then
        tail -20 /tmp/asset_storage_up.log >&2
        die "Asset storage: up.js failed (/tmp/asset_storage_up.log)"
    fi
    ASSETS_LIFECYCLE_URL=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['services']['lifecycle']['externalUrl'])" "$LASS_DIR/runtime/registry.json")
    local ca
    ca=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['ca'])" "$LASS_DIR/runtime/registry.json")
    local ready=false c
    # A curl that speaks the transport profile (macOS's LibreSSL one cannot).
    c=$(lane_curl) || die "Asset storage: no TLS 1.3 curl (lane_curl)"
    for _ in $(seq 60); do
        if "$c" -fsS --tlsv1.3 --cacert "$ca" "${ASSETS_LIFECYCLE_URL}health" 2>/dev/null | grep -q '"ready"'; then ready=true; break; fi
        sleep 2
    done
    [ "$ready" = true ] || die "Asset storage: the lifecycle's service identity did not become ready (${ASSETS_LIFECYCLE_URL}health)"
    # Manager's engine token, readable only by this user.
    # In the secrets home with every other secret (was ~/.reality-engine/assets/).
    local token_dir
    token_dir="$(re_secrets_repo_dir RealityEngine_CI)"
    ASSETS_ENGINE_TOKEN_FILE="$token_dir/lifecycle-engine-token"
    ( umask 077; grep '^ENGINE_TOKEN=' "$RE_SECRETS_DIR/localAssetStorageStack/service.env" | cut -d= -f2- | tr -d '\n' > "$ASSETS_ENGINE_TOKEN_FILE" )
    [ -s "$ASSETS_ENGINE_TOKEN_FILE" ] || die "Asset storage: no ENGINE_TOKEN in $RE_SECRETS_DIR/localAssetStorageStack/service.env (up.js makes it)"
    # The Guardian's token (localAssetStorageStack#77): ACS asks are reviewed in
    # the lifecycle (RealityEngine_CI#1187). A stack from before #77 has none;
    # Manager then keeps its own approval route (#473) and says so.
    ASSETS_GUARDIAN_TOKEN_FILE="$token_dir/lifecycle-guardian-token"
    ( umask 077; { grep '^GUARDIAN_TOKEN=' "$RE_SECRETS_DIR/localAssetStorageStack/service.env" || true; } | cut -d= -f2- | tr -d '\n' > "$ASSETS_GUARDIAN_TOKEN_FILE" )
    if [ ! -s "$ASSETS_GUARDIAN_TOKEN_FILE" ]; then
        rm -f "$ASSETS_GUARDIAN_TOKEN_FILE"
        ASSETS_GUARDIAN_TOKEN_FILE=""
        warn "Asset storage: no GUARDIAN_TOKEN in $RE_SECRETS_DIR/localAssetStorageStack/service.env (a stack before localAssetStorageStack#77): ACS asks stay with Manager's own approval route"
    fi
    # Optional tokens: a missing key is a warning, never an exit; under
    # errexit + pipefail a bare grep miss would kill the start silently.
    # Manager's aauth-policy token (localAssetStorageStack#82): Settings ›
    # AAuth verification pushes the § 5.5 policy to the lifecycle. A stack
    # without it shows the lifecycle as stale in that panel, and says so here.
    ASSETS_AAUTH_POLICY_TOKEN_FILE="$token_dir/lifecycle-aauth-policy-token"
    ( umask 077; { grep '^AAUTH_POLICY_TOKEN=' "$RE_SECRETS_DIR/localAssetStorageStack/service.env" || true; } | cut -d= -f2- | tr -d '\n' > "$ASSETS_AAUTH_POLICY_TOKEN_FILE" )
    if [ ! -s "$ASSETS_AAUTH_POLICY_TOKEN_FILE" ]; then
        rm -f "$ASSETS_AAUTH_POLICY_TOKEN_FILE"
        ASSETS_AAUTH_POLICY_TOKEN_FILE=""
        warn "Asset storage: no AAUTH_POLICY_TOKEN in $RE_SECRETS_DIR/localAssetStorageStack/service.env: Manager cannot push the AAuth verification policy to the lifecycle"
    fi
    echo "$LASS_DIR" > "$ASSETS_STAMP"
    write_frame_starter_keys "$token_dir"
    # The stack's addresses, for the PE integrations config.
    python3 - "$CI_INTEGRATIONS_CONFIG" "$LASS_DIR/runtime/registry.json" <<'PYEOF'
import json, sys
from pathlib import Path
config_path, registry_path = Path(sys.argv[1]), Path(sys.argv[2])
if config_path.exists():
    cfg = json.loads(config_path.read_text())
    services = json.loads(registry_path.read_text())["services"]
    cfg["assetStorage"] = {
        "lifecycleUrl": services["lifecycle"]["externalUrl"],
        "cssUrl": services["assets-css"]["externalUrl"],
        "dokieliUrl": services["assets-dokieli"]["externalUrl"],
    }
    config_path.write_text(json.dumps(cfg, indent=2) + "\n")
PYEOF
    ok "Asset storage: lifecycle $ASSETS_LIFECYCLE_URL, pods https://assets-css.localhost:13443/, dokieli https://assets-dokieli.localhost:13444/"
}

start_langchain_stack() {
    [ -d "$LCS_DIR" ] && [ -f "$LCS_DIR/docker-compose.yml" ] || die "--langchain: localLangChainStack not found at $LCS_DIR"
    command -v docker >/dev/null 2>&1 || die "--langchain needs Docker"
    local scheme="http"
    if [ "$RE_FREE_PORTS" = "true" ] && [ "$LANGSTACK_PORT_PINNED" != yes ]; then
        _claim_free_port || die "Cannot allocate a free port for localLangChainStack"
        LANGSTACK_PORT="$_RE_ALLOCATED_PORT"
    fi
    if lane_tls_enabled; then
        scheme="https"
        lane_tls_langchain "$HOST_IP" || die "RE_TLS=on but localLangChainStack's lane certificate could not be issued"
    fi
    local base_url="${scheme}://127.0.0.1:${LANGSTACK_PORT}"
    LANGCHAIN_A2A_URL="$base_url"
    if [ "$DRY_RUN" = true ]; then
        info "Dry-run: would start localLangChainStack on ${base_url}"
        return 0
    fi
    info "A2A LangChain stack: starting localLangChainStack on ${base_url}..."
    if lane_tls_enabled; then
        [ -f "$LCS_DIR/docker-compose.tls.yml" ] || die "localLangChainStack at $LCS_DIR has no docker-compose.tls.yml (localLangChainStack#8)"
        if ! (cd "$LCS_DIR" && env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE \
                COMPOSE_FILE=docker-compose.yml:docker-compose.tls.yml \
                LANGSTACK_TLS_DIR="$LANE_TLS_LANGCHAIN_DIR" \
                LANGSTACK_OLLAMA_URL="$(lane_ollama_url docker)" \
                LANGSTACK_PORT="$LANGSTACK_PORT" \
                RE_MACHINES_HOST_DIR="$FULL_MACHINES_DIR" \
                A2A_PUBLIC_URL="$base_url" \
                docker compose up -d --build > /tmp/langchain_stack_up.log 2>&1); then
            tail -20 /tmp/langchain_stack_up.log >&2
            die "localLangChainStack TLS compose up failed (/tmp/langchain_stack_up.log)"
        fi
    elif ! (cd "$LCS_DIR" && env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE LANGSTACK_PORT="$LANGSTACK_PORT" A2A_PUBLIC_URL="$base_url" RE_MACHINES_HOST_DIR="$FULL_MACHINES_DIR" docker compose up -d --build > /tmp/langchain_stack_up.log 2>&1); then
        tail -20 /tmp/langchain_stack_up.log >&2
        die "localLangChainStack compose up failed (/tmp/langchain_stack_up.log)"
    fi
    local ready=false c=""
    if lane_tls_enabled; then
        c=$(lane_curl) || die "localLangChainStack: no TLS 1.3 curl (lane_curl)"
    fi
    for _ in $(seq 40); do
        if lane_tls_enabled; then
            if "$c" -fsS --tlsv1.3 --cacert "$RE_HARNESS_TLS_CA" --cert "$RE_HARNESS_TLS_CERT" --key "$RE_HARNESS_TLS_KEY" "${base_url}/healthz" >/dev/null 2>&1; then
                ready=true
                break
            fi
        elif curl -sf "${base_url}/healthz" >/dev/null 2>&1; then
            ready=true
            break
        fi
        sleep 0.5
    done
    [ "$ready" = true ] || die "localLangChainStack did not become ready at ${base_url}/healthz"
    echo "$LCS_DIR" > "$LANGCHAIN_STAMP"
    python3 - "$CI_INTEGRATIONS_CONFIG" "$base_url" <<'PYEOF'
import json
import sys
from pathlib import Path

config_path = Path(sys.argv[1])
base_url = sys.argv[2].rstrip("/")
if config_path.exists():
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    a2a = cfg.setdefault("a2a", {})
    agents = a2a.setdefault("agents", {})
    agents["localLangChainStack"] = {
        "url": base_url,
        "agentCardUrl": f"{base_url}/.well-known/agent-card.json",
        "extensionUri": "https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md",
        "source": "localLangChainStack",
    }
    config_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
PYEOF
    ok "A2A LangChain stack ready: ${base_url}/.well-known/agent-card.json"
}

if [ "$MULTI_ENGINE_MODE" = true ]; then
    info "Multi-engine mode — Docker RE/PE services skipped (native instances already running)"
    if [ "$ASSETS" = yes ]; then
        start_asset_stack
    fi
    if [ "$LANGCHAIN" = yes ]; then
        start_langchain_stack
    fi

    # Start Manager (Visualizer backend + frontend) natively so port 5173 is available.
    # The visualizer backend uses RE_REGISTRY_URL to discover and switch instances;
    # --re/--pe provide the fallback for the first instance before the registry is polled.
    if [ -x "$MGR_DIR/start.sh" ]; then
        # Clear stale .manager-pids so start.sh doesn't exit early.
        # The pre-flight port check (above) already confirmed no live Manager process.
        rm -f "$MGR_DIR/.manager-pids"

        # Get first registered instance's URLs from the registry for the initial fallback
        _first_re_url=$(python3 -c "
import json, sys
try:
    with open('$REGISTRY_FILE') as f:
        inst = json.load(f).get('instances', [])
    print(inst[0]['re_url'] if inst else '')
except Exception:
    print('')
" 2>/dev/null || true)
        _first_pe_url=$(python3 -c "
import json, sys
try:
    with open('$REGISTRY_FILE') as f:
        inst = json.load(f).get('instances', [])
    print(inst[0]['pe_url'] if inst else '')
except Exception:
    print('')
" 2>/dev/null || true)
        _re_arg="${_first_re_url:-http://localhost:$(( SCALA_PE_BASE + 1 ))}"
        _pe_arg="${_first_pe_url:-http://localhost:${SCALA_PE_BASE}}"

        # Manager's start.sh selects a Node satisfying its declared engines,
        # using the PATH node when it already qualifies, so a hosted runner
        # with no nvm tree needs no shim here.
        _manager_nvm_dir="${NVM_DIR:-$HOME/.nvm}"

        info "Starting Manager (Visualizer) natively — RE: $_re_arg  registry: $(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json"
        # Lane TLS (#668): Manager's own certificate (it serves the browser and
        # calls the engines), handed over only with the lane on. Its backend and
        # frontend then serve TLS 1.3 and call the engines with mTLS
        # (RealityEngine_Manager#327).
        _mgr_tls_env=()
        lane_tls_issue_instance manager "" "$HOST_IP" || die "manager: certificate issue failed (RE_TLS=on)"
        if lane_tls_enabled; then
            _mgr_tls_env=(RE_TLS_CERT="$INST_TLS_CERT" RE_TLS_KEY="$INST_TLS_KEY" RE_TLS_CA="$INST_TLS_CA" RE_TLS_CRL="$INST_TLS_CRL")
        fi
        # The OpenClaw gateway's home and token, with --openclaw: the localAI
        # panel lists the gateway's agents from its config and asks the gateway
        # which it serves (RealityEngine_Manager#298); instantiation below
        # drives clone agents through the same two. The token is a file in the
        # secrets home (0600), never a variable on the command line.
        _oc_tok_file="" _oc_state="" _oc_home=""
        if [ "$OPENCLAW" = yes ]; then
            _oc_tok=$(ocs_gateway_token)
            if [ "$OPENCLAW_RUNTIME" = container ]; then
                _oc_state="$OCS_DIR/openclaw"; _oc_home=/home/node/.openclaw
            else
                _oc_state="${OPENCLAW_NATIVE_HOME:-$HOME/.realityengine/openclaw}"; _oc_home="$_oc_state"
            fi
            _mgr_tls_env+=(OPENCLAW_STATE_DIR="$_oc_state")
            if [ -n "$_oc_tok" ]; then
                _oc_tok_file="$(re_secrets_repo_dir RealityEngine_CI)/openclaw-gateway-token"
                ( umask 077; printf '%s' "$_oc_tok" > "$_oc_tok_file" )
                _mgr_tls_env+=(OPENCLAW_GATEWAY_TOKEN_FILE="$_oc_tok_file")
            fi
        fi
        # Workflow instantiation against the asset storage stack (--assets;
        # RealityEngine_Manager#323, docs/INSTANTIATION.md).
        if [ "$ASSETS" = yes ]; then
            _mgr_tls_env+=(INSTANTIATION_ENABLED=true LIFECYCLE_URL="$ASSETS_LIFECYCLE_URL" LIFECYCLE_ENGINE_TOKEN_FILE="$ASSETS_ENGINE_TOKEN_FILE")
            # ACS asks are reviewed in the lifecycle (RealityEngine_CI#1187).
            [ -n "$ASSETS_GUARDIAN_TOKEN_FILE" ] && _mgr_tls_env+=(LIFECYCLE_GUARDIAN_TOKEN_FILE="$ASSETS_GUARDIAN_TOKEN_FILE")
            [ -n "$ASSETS_AAUTH_POLICY_TOKEN_FILE" ] && _mgr_tls_env+=(LIFECYCLE_AAUTH_POLICY_TOKEN_FILE="$ASSETS_AAUTH_POLICY_TOKEN_FILE")
            # Each workflow step's agent is dispatched over A2A (RealityEngine_CI#841):
            # a per-clone assistant on localLangChainStack, its behavior derived from
            # the clone's own machine, the frame profile in its message, its return
            # written to the frame. --assets starts localLangChainStack for it.
            [ -n "$LANGCHAIN_A2A_URL" ] || die "--assets: localLangChainStack did not start, and workflow steps dispatch only over A2A"
            _mgr_tls_env+=(INSTANTIATION_AGENT=a2a INSTANTIATION_A2A_URL="$LANGCHAIN_A2A_URL")
            info "Instantiation: workflow steps dispatch over A2A to localLangChainStack ($LANGCHAIN_A2A_URL)"
        fi
        # The Load Machines catalog is the full corpus plus localAIStack's own
        # machines, not the bounded working copy MACHINES_DIR names in
        # standard-deployment and regression modes (Manager#256).
        _acs_key_file="${RE_ACS_MASTER_KEY_FILE:-$RE_SECRETS_DIR/RealityEngine_CI/acs-master.key}"
        if [ ! -f "$_acs_key_file" ]; then
            mkdir -p "$(dirname "$_acs_key_file")"
            openssl rand -hex 32 > "$_acs_key_file"
            chmod 600 "$_acs_key_file"
        fi
        env ${_mgr_tls_env[@]+"${_mgr_tls_env[@]}"} NVM_DIR="$_manager_nvm_dir" \
            RE_REGISTRY_URL="$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json" \
            RE_ACS_MASTER_KEY_FILE="$_acs_key_file" \
            RE_ACS_POLICY_PATH="${RE_ACS_POLICY_PATH:-$CI_DIR/config/acs-mcp-policy.json}" \
            RE_ACS_INSTANCE_KEYS_FILE="${RE_ACS_INSTANCE_KEYS_FILE:-$(python3 "$CI_DIR/scripts/lib/acs_keys.py" map)}" \
            MACHINES_CATALOG_DIR="$FULL_MACHINES_DIR" \
            MACHINES_CATALOG_EXTRA_DIRS="$LAS_DIR/data/machines" \
            VIZ_RATE_LIMIT_MAX="${VIZ_RATE_LIMIT_MAX:-5000}" \
            VIZ_MACHINES_RATE_LIMIT_MAX="${VIZ_MACHINES_RATE_LIMIT_MAX:-2000}" \
            nohup "$MGR_DIR/start.sh" --re "$_re_arg" --pe "$_pe_arg" --no-seed \
            > /tmp/manager_universe.log 2>&1 &
        MANAGER_PID=$!
        echo "$MANAGER_PID" > /tmp/manager_universe.pid
        echo -n "  MGR backend "
        # Honours NATIVE_HEALTH_ATTEMPTS, which it previously did not.
        #
        # This was a literal 60 (2 min), commented "enough for npm install
        # --prefer-offline on a cold cache". It is not: on a GitHub runner that
        # install has taken over 11 minutes, and the job died with an orphaned
        # `npm install` still running.
        #
        # The variable being inert here has already misled someone. Both e2e
        # jobs set it against exactly this failure — Multi-Engine to 180,
        # Tri-Runtime to 450 with the comment "raised rather than reordered
        # because the cause is worth measuring" — and neither raise reached this
        # poll, so the wait stayed at 2 minutes while the setting suggested
        # otherwise.
        #
        # The floor stays 60 so nothing that passes today waits less.
        _mgr_health_attempts="$(_native_health_attempts)"
        [ "$_mgr_health_attempts" -lt 60 ] && _mgr_health_attempts=60
        if { lane_tls_enabled && ! poll_lane "https://localhost:3001/health" "Manager backend ready (:3001, TLS)" "$_mgr_health_attempts"; } ||
           { ! lane_tls_enabled && ! poll_http "http://localhost:3001/health" "Manager backend ready (:3001)" "$_mgr_health_attempts" "-sf"; }; then
            if [ "${CI:-false}" = "true" ]; then
                tail -120 /tmp/manager_universe.log 2>/dev/null || true
                die "Manager backend not reachable on :3001 — check /tmp/manager_universe.log"
            fi
            add_warn "Manager backend not reachable on :3001 — check /tmp/manager_universe.log"
        fi
        echo -n "  MGR frontend "
        # The same budget as the backend, not half of it.
        #
        # It was half, reasoned as "Vite starts quickly once its modules are
        # present". That was wrong about which work this window contains. Since
        # RealityEngine_Manager#72 started the backend before installing the
        # frontend's dependencies, this wait brackets that npm install — the
        # work the backend window used to carry. Moving the work and halving
        # the budget for it were the same change, in opposite directions.
        #
        # Observed on run 33835... : backend ready in ~86s where it used to time
        # out, then the frontend poll exhausted 180s with "Installing frontend
        # dependencies..." still on screen. The reorder worked and the budget
        # did not follow it.
        _mgr_fe_attempts="$_mgr_health_attempts"
        if { lane_tls_enabled && ! poll_lane "https://localhost:5173/" "Manager frontend ready (:5173, TLS)" "$_mgr_fe_attempts"; } ||
           { ! lane_tls_enabled && ! poll_http "http://localhost:5173/" "Manager frontend ready (:5173)" "$_mgr_fe_attempts" "-sf"; }; then
            if [ "${CI:-false}" = "true" ]; then
                tail -120 "$MGR_DIR"/.manager-logs/frontend.log 2>/dev/null || \
                    tail -120 /tmp/manager_universe.log 2>/dev/null || true
                die "Manager frontend not reachable on :5173 — check $(ls "$MGR_DIR"/.manager-logs/frontend.log 2>/dev/null || echo '/tmp/manager_universe.log')"
            fi
            add_warn "Manager frontend not reachable on :5173 — check $(ls "$MGR_DIR"/.manager-logs/frontend.log 2>/dev/null || echo '/tmp/manager_universe.log')"
        fi
        # Re-publish now that the Manager is actually listening.
        #
        # The first pass runs when the registry shim comes up, which is before
        # the Manager starts, so its probes cannot succeed and both entries fall
        # back to the LAN form. On a host where the Manager binds loopback only
        # — the frontend binds `127.0.0.1:5173` — that published an address nothing
        # answers on. Idempotent, and the same two-pass shape the allocation
        # record uses for the same reason: publish early so the key exists,
        # re-publish once the truth is knowable.
        if declare -F _publish_service >/dev/null 2>&1; then
            _publish_service "manager_backend"  3001 "/health" "$(lane_tls_scheme)"
            _publish_service "manager_frontend" 5173 "/"       "$(lane_tls_scheme)"
        fi
    else
        add_warn "RealityEngine_Manager/start.sh not found — port 5173 will not be available"
    fi
else

cd "$CI_DIR"

# Build on the DEFAULT (docker-driver) builder so freshly-built images land in
# the engine image store and `docker compose up` can find them.
#
# An isolated `docker-container`-driver builder must NOT be used here: with that
# driver `docker compose build` only *names* the image inside the builder cache
# ("naming to ...:latest done") and does not load it into the engine store
# (that needs `--load`). The subsequent `docker compose up` then fails with
# `No such image: realityengine_ci-<svc>:latest` and the stack never starts.
# The docker driver builds straight into the store, which is what `up` reads.
docker buildx use default > /dev/null 2>&1 || true
ok "Using default (docker-driver) builder — images load into the engine store"

# RE image build.
#
# For --fresh we rebuild each service in SERIAL with an explicit, staged
# remove → rebuild → verify per image. A single parallel `docker compose build
# --no-cache` races the per-image "delete previous image, write new image" step
# in the engine store: while several builds replace their images concurrently,
# one image (most often reality-engine) is momentarily absent when
# `docker compose up` resolves it — surfacing as `No such image:
# realityengine_ci-<svc>:latest`. Serializing remove→build→verify per image
# keeps each replacement atomic and ordered, so every image is present before
# `up`.
RE_BUILD_SERVICES="reality-engine visualizer-backend visualizer-frontend perception-engine-backend perception-engine-frontend
    engine-scala-re engine-scala-pe engine-cpp-re engine-cpp-pe engine-lsp-re engine-lsp-pe engine-rust-re engine-rust-pe engine-go-re engine-go-pe"
if [ "$FRESH_START" = true ]; then
    # Reclaim build cache first. A --fresh build is --no-cache, so accumulated
    # build cache is dead weight that fills the Docker VM disk. Under disk
    # pressure BuildKit's GC evicts freshly-built images mid-rebuild — the
    # large reality-engine image vanishes between its build and `up`, surfacing
    # as "No such image: realityengine_ci-reality-engine:latest". Pruning keeps
    # enough headroom that the serial rebuild's images survive to `up`.
    info "Reclaiming Docker build cache before no-cache rebuild (frees VM disk)..."
    docker builder prune -af > /dev/null 2>&1 || true
    info "Building RE images (no cache; serial remove → rebuild → verify per image)..."
    for _svc in $RE_BUILD_SERVICES; do
        _img="${CI_COMPOSE_PROJECT}-${_svc}:latest"
        info "  [$_svc] removing previous image..."
        docker image rm -f "$_img" > /dev/null 2>&1 || true
        info "  [$_svc] rebuilding (no cache)..."
        # Retry transient failures. The most common is a BuildKit "load metadata
        # for docker.io/..." timeout (~168s) when the Docker Hub registry is
        # briefly unreachable from the VM — a transient network hiccup, not a
        # build defect. Retry a couple of times before giving up.
        _attempt=0
        until SCALA_DIR="$SCALA_DIR" MGR_DIR="$MGR_DIR" docker compose build --no-cache "$_svc"; do
            _attempt=$((_attempt + 1))
            [ "$_attempt" -ge 3 ] && die "RE image build failed for $_svc after ${_attempt} attempts — if it was a 'load metadata for docker.io/...' timeout, the Docker Hub registry was unreachable; verify with 'docker pull <base-image>' and retry"
            warn "  [$_svc] build failed (attempt ${_attempt}/3) — likely a transient registry/network hiccup; retrying in 10s..."
            sleep 10
        done
        docker image inspect "$_img" > /dev/null 2>&1 || \
            die "$_img not in engine store after rebuild — image remove/rebuild staging failed for $_svc"
        ok "  [$_svc] rebuilt → present in engine store"
    done
    ok "All RE images rebuilt serially and present in engine store"
else
    info "Building RE images (cached)..."
    SCALA_DIR="$SCALA_DIR" MGR_DIR="$MGR_DIR" docker compose build || \
        die "RE image build failed — run:  docker compose build"
    # Verify each image is present; rebuild individually if the parallel build
    # left one out (same staging race, just less likely without --no-cache).
    for _svc in $RE_BUILD_SERVICES; do
        _img="${CI_COMPOSE_PROJECT}-${_svc}:latest"
        docker image inspect "$_img" > /dev/null 2>&1 || {
            warn "Image $_img missing after build — rebuilding $_svc individually..."
            SCALA_DIR="$SCALA_DIR" MGR_DIR="$MGR_DIR" docker compose build "$_svc" || \
                die "Individual rebuild of $_svc failed"
        }
    done
    ok "All RE images present in engine store"
fi

# Each Docker RE's instance UUID, written where its compose service loads it
# (env_file) before the containers are created (#296).
# Plain variables, not an associative array: this runs under macOS /bin/bash 3.2.
DOCKER_UUID_SCALA_1="" DOCKER_UUID_CPP_1="" DOCKER_UUID_LSP_1="" DOCKER_UUID_RUST_1="" DOCKER_UUID_GO_1=""
# Each voter PE's own participant UUID (#600; <id>.pe.env, PE_INSTANCE_UUID).
DOCKER_PE_UUID_SCALA_1="" DOCKER_PE_UUID_CPP_1="" DOCKER_PE_UUID_LSP_1=""
if [ "$DRY_RUN" = false ]; then
    DOCKER_UUID_SCALA_1=$(instance_uuid_docker_env scala-1) || die "scala-1: instance UUID allocation failed"
    DOCKER_UUID_CPP_1=$(instance_uuid_docker_env cpp-1)     || die "cpp-1: instance UUID allocation failed"
    DOCKER_UUID_LSP_1=$(instance_uuid_docker_env lsp-1)     || die "lsp-1: instance UUID allocation failed"
    DOCKER_PE_UUID_SCALA_1=$(instance_uuid_docker_env scala-1/pe) || die "scala-1: PE UUID allocation failed"
    DOCKER_PE_UUID_CPP_1=$(instance_uuid_docker_env cpp-1/pe)     || die "cpp-1: PE UUID allocation failed"
    DOCKER_PE_UUID_LSP_1=$(instance_uuid_docker_env lsp-1/pe)     || die "lsp-1: PE UUID allocation failed"
    # rust-1 and go-1: voters since 2026-12-09 (owner, #839), registered without a role.
    DOCKER_UUID_RUST_1=$(instance_uuid_docker_env rust-1)   || die "rust-1: instance UUID allocation failed"
    DOCKER_UUID_GO_1=$(instance_uuid_docker_env go-1)       || die "go-1: instance UUID allocation failed"
    # Lane TLS (#732): each instance's certificate from the docker lane's own CA,
    # linked where its compose services mount it, before they are created. The
    # RE_TLS_* reach a container only with the lane on; then each engine serves
    # TLS 1.3 with mTLS, its PE reaches its RE over https on the compose network
    # (RE_LANE_SCHEME), and its healthcheck presents the instance certificate.
    lane_tls_init docker || die "RE_TLS=on but the docker lane PKI is unusable (scripts/lib/re_pki.py)"
    lane_tls_docker_instance scala-1 scala "$DOCKER_UUID_SCALA_1" "$HOST_IP" || die "scala-1: certificate issue failed (RE_TLS=on)"
    lane_tls_docker_instance cpp-1   cpp   "$DOCKER_UUID_CPP_1"   "$HOST_IP" || die "cpp-1: certificate issue failed (RE_TLS=on)"
    lane_tls_docker_instance lsp-1   lsp   "$DOCKER_UUID_LSP_1"   "$HOST_IP" || die "lsp-1: certificate issue failed (RE_TLS=on)"
    lane_tls_docker_instance rust-1  rust  "$DOCKER_UUID_RUST_1"  "$HOST_IP" || die "rust-1: certificate issue failed (RE_TLS=on)"
    lane_tls_docker_instance go-1    go    "$DOCKER_UUID_GO_1"    "$HOST_IP" || die "go-1: certificate issue failed (RE_TLS=on)"
    # Manager's docker pair (reality-engine, the TypeScript PE, the visualizer
    # backend, tls-proxy): one lane certificate, and tls-proxy's lane config,
    # derived from nginx/tls-proxy.conf (#732).
    lane_tls_docker_manager "$HOST_IP" || die "Manager docker pair: certificate issue failed (RE_TLS=on)"
    if lane_tls_enabled; then
        TLS_PROXY_CONF="${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/docker/tls-proxy.lane.conf"
        python3 "$CI_DIR/scripts/lib/tls_proxy_lane_conf.py" "$CI_DIR/nginx/tls-proxy.conf" "$TLS_PROXY_CONF" \
            || die "tls-proxy: the lane config could not be generated"
        export TLS_PROXY_CONF
        # Every compose call of this run takes the observability overlay, so
        # `up` below does not recreate Loki, Prometheus and Grafana without it.
        export COMPOSE_FILE=docker-compose.yml:docker-compose.observability-tls.yml
        export OBS_TLS_DIR="${LANE_TLS_OBS_DIR:-${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/observability/tls}"
    fi
fi

# The asset storage stack on the docker lane (--assets; owner, 2026-11-12):
# started before Manager's container, which gets its lifecycle wiring from
# <state>/docker/manager.assets.env and joins the stack's network below.
_mgr_assets_env="${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/docker/manager.assets.env"
_mgr_assets_dir="${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/docker/assets"
rm -f "$_mgr_assets_env"
if [ "$ASSETS" = yes ] && [ "$DRY_RUN" = false ]; then
    start_asset_stack
    if lane_tls_enabled; then
        mkdir -p "$_mgr_assets_dir"
        cp "$ASSETS_ENGINE_TOKEN_FILE" "$_mgr_assets_dir/engine-token" && chmod 600 "$_mgr_assets_dir/engine-token"
        printf 'INSTANTIATION_ENABLED=true\nLIFECYCLE_URL=https://lifecycle:8443/\nLIFECYCLE_ENGINE_TOKEN_FILE=/run/assets/engine-token\n' \
            > "$_mgr_assets_env"
        # ACS asks reviewed in the lifecycle (RealityEngine_CI#1187).
        if [ -n "$ASSETS_GUARDIAN_TOKEN_FILE" ]; then
            cp "$ASSETS_GUARDIAN_TOKEN_FILE" "$_mgr_assets_dir/guardian-token" && chmod 600 "$_mgr_assets_dir/guardian-token"
            printf 'LIFECYCLE_GUARDIAN_TOKEN_FILE=/run/assets/guardian-token\n' >> "$_mgr_assets_env"
        fi
        if [ -n "$ASSETS_AAUTH_POLICY_TOKEN_FILE" ]; then
            cp "$ASSETS_AAUTH_POLICY_TOKEN_FILE" "$_mgr_assets_dir/aauth-policy-token" && chmod 600 "$_mgr_assets_dir/aauth-policy-token"
            printf 'LIFECYCLE_AAUTH_POLICY_TOKEN_FILE=/run/assets/aauth-policy-token\n' >> "$_mgr_assets_env"
        fi
    fi
fi

info "Starting RE services (waiting for all healthchecks, timeout 360s)..."
docker compose up -d --wait --wait-timeout 360 || \
    die "RE services failed to reach healthy state\n  Check:  docker compose logs"
ok "All RE services healthy"
if [ -f "$_mgr_assets_env" ]; then
    docker network connect reality-engine reality-engine-visualizer-backend 2>/dev/null || true
    ok "Manager's workflow instantiation reaches the lifecycle (https://lifecycle:8443/, network reality-engine)"
fi

info "Confirming RE external endpoints..."
if [ "$MANAGER_NATIVE" = true ]; then
    echo -n "  API "
    poll_http "https://localhost:5001/api/health" "RE API reachable (:5001)" 15 "-skf" || \
        add_warn "RE API not reachable on https://localhost:5001"
    # Start Manager (Visualizer + PE) natively — Scala preset
    info "Starting RealityEngine_Manager natively (--scala)..."
    echo "" >> /tmp/manager_universe.log 2>&1 || true
    "$MGR_DIR/start.sh" --re https://localhost:5001 --pe https://localhost:3004 > /tmp/manager_universe.log 2>&1 &
    MANAGER_PID=$!
    echo "$MANAGER_PID" > /tmp/manager_universe.pid
    echo -n "  VIZ "
    poll_http "http://localhost:3001/health" "Visualizer backend ready" 30 "-sf" || \
        add_warn "Visualizer backend not reachable on :3001"
    echo -n "  PE  "
    poll_http "https://localhost:3004/api/health" "PE backend ready (:3004)" 30 "-skf" || \
        add_warn "PE backend not reachable on https://localhost:3004"
elif lane_tls_enabled; then
    # tls-proxy serves TLS 1.3 only on the lane: the lane's curl and CA (#732).
    echo -n "  API "
    poll_lane "https://localhost:5001/api/health" "RE API reachable (lane TLS)" 15 || \
        add_warn "RE API not reachable on https://localhost:5001 after startup"
    echo -n "  PE  "
    poll_lane "https://localhost:3004/api/health" "PE Backend reachable (lane TLS)" 15 || \
        add_warn "Perception Engine not reachable on https://localhost:3004 after startup"
else
    echo -n "  API "
    poll_http "https://localhost:5001/api/health" "RE API reachable" 15 "-skf" || \
        add_warn "RE API not reachable on https://localhost:5001 after startup"
    echo -n "  PE  "
    poll_http "https://localhost:3004/api/health" "PE Backend reachable" 15 "-skf" || \
        add_warn "Perception Engine not reachable on https://localhost:3004 after startup"
fi

set +e
PE_SRC_COUNT=$(curl -sk https://localhost:3004/api/sources 2>/dev/null \
    | python3 -c "import json,sys; print(len(json.load(sys.stdin).get('sources',[])))" \
    2>/dev/null || echo "?")
RE_MACHINE_COUNT=$(curl -sk https://localhost:5001/api/machines 2>/dev/null \
    | python3 -c "import json,sys; print(len(json.load(sys.stdin).get('machines',[])))" \
    2>/dev/null || echo "?")
set -e
ok "RE baseline: $RE_MACHINE_COUNT machines, $PE_SRC_COUNT PE sources"

# ── Instance registry, Docker lane (RealityEngine_CI#363) ──────────────────
# The Docker footprint runs the same engine set as
# `--engines=cpp:1,lsp:1,scala:1,rust:1,go:1`: the engine-<runtime>-{re,pe} services
# in docker-compose.yml, each RE paired with its own runtime's PE, plain HTTP
# on the 6100/6300/6600 band. Registering one pair was not enough — the
# cross-engine suites in run-all-tests.sh (semantic, metrics and CES-contract
# parity, the audit chain) compare runtimes, so a one-entry instance registry
# made them skip, and a skip is a failure in --deployment.
#
# Registered by name, never by position (#274). `docker compose up --wait`
# above already proved every engine healthy, so nothing here is speculative.
# The reality-engine / perception-engine-backend pair behind the TLS proxy
# stays what it was — Manager's RE and the TypeScript PE — and is not an
# engine instance.
if [ "$MULTI_ENGINE_MODE" != true ] && [ "$DRY_RUN" = false ]; then
    instance_registry_start
    # $HOST_IP, as the native lane registers, not localhost: Manager's
    # Visualizer backend runs in a container here, and its localhost is itself.
    registry_add "scala-1" "scala" "$(lane_tls_scheme)://$HOST_IP:6101" "$(lane_tls_scheme)://$HOST_IP:6100" "" "" \
        "$DOCKER_UUID_SCALA_1" "" "$DOCKER_PE_UUID_SCALA_1" || die "scala-1: not registered (see above)"
    registry_add "cpp-1"   "cpp"   "$(lane_tls_scheme)://$HOST_IP:6301" "$(lane_tls_scheme)://$HOST_IP:6300" "" "" \
        "$DOCKER_UUID_CPP_1" "" "$DOCKER_PE_UUID_CPP_1" || die "cpp-1: not registered (see above)"
    registry_add "lsp-1"   "lsp"   "$(lane_tls_scheme)://$HOST_IP:6601" "$(lane_tls_scheme)://$HOST_IP:6600" "" "" \
        "$DOCKER_UUID_LSP_1" "" "$DOCKER_PE_UUID_LSP_1" || die "lsp-1: not registered (see above)"
    registry_add "rust-1"  "rust"  "$(lane_tls_scheme)://$HOST_IP:6901" "$(lane_tls_scheme)://$HOST_IP:6900" "" "" \
        "$DOCKER_UUID_RUST_1" || die "rust-1: not registered (see above)"
    registry_add "go-1"    "go"    "$(lane_tls_scheme)://$HOST_IP:5851" "$(lane_tls_scheme)://$HOST_IP:5850" "" "" \
        "$DOCKER_UUID_GO_1" || die "go-1: not registered (see above)"
    _publish_service "registry"         "${REGISTRY_PORT}" "/re-registry.json"
    _publish_service "manager_backend"  3001 "/health"  https
    _publish_service "manager_frontend" 5173 "/"        https
    [ -n "${MQTT_BROKER_URL:-}" ] && registry_set_service "mqtt" "$MQTT_BROKER_URL"
    if [ "${BACNET_CONNECTION_STATE:-}" = CONNECTED_NOT_BACNET_QUALIFIED ]; then
        registry_set_service "bacnet-agent-control" "$BACNET_MCP_URL"
    fi
    [ -n "${MCP_URL:-}" ]         && registry_set_service "mcp" "$MCP_URL"
    [ -n "${SWAGGER_URL:-}" ]     && registry_set_service "swagger" "$SWAGGER_URL"
    export RE_REGISTRY_URL="${RE_REGISTRY_URL:-$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json}"
    ok "Instance registry: scala-1 :6101/:6100, cpp-1 :6301/:6300, lsp-1 :6601/:6600, rust-1 :6901/:6900, go-1 :5851/:5850 (RE/PE) on $HOST_IP"
fi

# ── Corpus load phase (Docker RE) ─────────────────────────────────────────
case "$MACHINE_LOAD" in
    runtime)
        # Docker RE loaded corpus from its own MACHINES_DIR volume at boot.
        info "Machine load: runtime — corpus loaded by Docker RE at boot"
        if [ "$PE_SOURCE_BOOTSTRAP" = "auto" ]; then
            info "Bootstrapping PE test sources from RE machines..."
            bash "$CI_DIR/scripts/pe-source-bootstrap.sh" "https://localhost:3004" \
                > /tmp/pe_bootstrap.log 2>&1 \
                && ok "PE sources bootstrapped (see /tmp/pe_bootstrap.log)" \
                || add_warn "PE source bootstrap completed with errors — check /tmp/pe_bootstrap.log"
        fi
        ;;
    ci-seed)
        CORPUS_VALID=true
        if [ "$VALIDATE_CORPUS" = "once" ] && [ -x "$MACHINES_DIR/scripts/validate-corpus.sh" ]; then
            info "Validating machine corpus..."
            if bash "$MACHINES_DIR/scripts/validate-corpus.sh" > /tmp/corpus_validate.log 2>&1; then
                ok "Machine corpus valid"
            else
                add_warn "Machine corpus validation failed — seed skipped (check /tmp/corpus_validate.log)"
                CORPUS_VALID=false
            fi
        fi
        if [ "$CORPUS_VALID" != true ]; then
            info "Machine seed skipped because corpus validation failed"
        elif [ -x "$MACHINES_DIR/scripts/seed-machines.sh" ]; then
            info "Seeding RE machines from RealityEngine_Machines (RE only)..."
            bash "$MACHINES_DIR/scripts/seed-machines.sh" --re-only \
                "https://localhost:5001" > /tmp/corpus_seed.log 2>&1 \
                && ok "RE machines seeded (see /tmp/corpus_seed.log)" \
                || add_warn "Machine seeding completed with errors — check /tmp/corpus_seed.log"
            if [ "$PE_SOURCE_BOOTSTRAP" = "auto" ]; then
                info "Bootstrapping PE test sources from RE machines..."
                bash "$CI_DIR/scripts/pe-source-bootstrap.sh" "https://localhost:3004" \
                    >> /tmp/corpus_seed.log 2>&1 \
                    && ok "PE sources bootstrapped" \
                    || add_warn "PE source bootstrap completed with errors"
            fi
        else
            info "RealityEngine_Machines/scripts/seed-machines.sh not found — skipping seed"
        fi
        ;;
    none)
        info "Machine load: none — RE empty, no seeding, no PE bootstrap"
        ;;
esac

fi  # end: if [ "$MULTI_ENGINE_MODE" = false ] Docker RE block

start_observability_stack
validate_metrics_surfaces

if [ "$LOCAL_AI_ENABLED" = true ]; then
    configure_localai_bridge_targets
fi

# =============================================================================
hdr "5 · localAIStack API  (FastAPI + RAG + Ollama bridge)"
# =============================================================================

if [ "$LOCAL_AI_ENABLED" != true ]; then
    info "localAIStack API: skipped (--no-local-ai)"
else
    info "Building localAIStack API image..."
    # Capture full build output so a failure surfaces the real buildkit error
    # rather than just the "View build details" link (piping through `tail -5`
    # discards the diagnostic under set -e / pipefail). See issue #45.
    _api_build_log="/tmp/localai-api-build.log"
    if ! (cd "$LAS_DIR" && las_compose build api) > "$_api_build_log" 2>&1; then
        die "localAIStack API image build failed\n$(tail -n 30 "$_api_build_log")"
    fi
    tail -n 5 "$_api_build_log"
    info "Starting localAIStack API (lifespan hooks register machines + sensors)..."
    # --no-build: the image was just built above with its own error capture.
    # Without this, `up --wait` will implicitly rebuild a missing or stale
    # image *inside* the 120s health window, so a slow build eats the timeout
    # and stage 5 fails spuriously even though the build itself succeeded.
    (cd "$LAS_DIR" && las_compose up -d --force-recreate --no-build --wait \
        --wait-timeout 120 api 2>&1) || \
        die "localAIStack API failed to reach healthy state\n  Check:  docker logs localai_api"
    # Open WebUI reaches Ollama in plaintext with no client certificate, so the
    # lane overlay leaves it out (localOpenClawStack's Open WebUI is the universe's).
    if lane_tls_enabled; then
        info "localAIStack Open WebUI: not on the TLS lane"
    else
        (cd "$LAS_DIR" && las_compose up -d open-webui) > /dev/null 2>&1 || true
    fi
    ok "localAIStack API ready$(lane_tls_enabled && echo ' (TLS 1.3, mTLS)')"

    set +e
    HEALTH_JSON=$(las_get /health -sf 2>/dev/null || echo '{}')
    echo "$HEALTH_JSON" | python3 -c "
import json, sys
h = json.load(sys.stdin).get('services', {})
for k, v in h.items():
    if k == 'ollama_models':
        models = ', '.join(v) if v else 'none'
        print(f'  ℹ  models    : {models}')
    else:
        icon = '✓' if v == 'ok' else '⚠'
        print(f'  {icon}  {k:<10}: {v}')
" 2>/dev/null || true
    set -e
fi

# =============================================================================
hdr "5.5 · OpenClaw  (ACP xACP gateway)"
# =============================================================================

OCS_STARTED=false
OCS_GW_PORT=18789
OCS_UI_PORT=8080

if [ "$OPENCLAW" = "no" ]; then
    info "OpenClaw: skipped (--no-openclaw)"
else
    _ocs_ok=false
    if [ ! -d "$OCS_DIR" ] || [ ! -f "$OCS_DIR/docker-compose.yml" ]; then
        [ "$OPENCLAW" = "yes" ] && \
            die "OpenClaw repo not found at $OCS_DIR" || \
            info "OpenClaw: repo not found — skipping (use --openclaw to require)"
    elif [ ! -f "$OCS_DIR/.env" ]; then
        [ "$OPENCLAW" = "yes" ] && \
            die "OpenClaw .env missing — copy $OCS_DIR/.env.example and set OPENCLAW_GATEWAY_TOKEN" || \
            info "OpenClaw: .env not configured — skipping"
    else
        _ocs_token=$(ocs_gateway_token)
        if [ -z "$_ocs_token" ] || [ "$_ocs_token" = "change-me-to-a-random-secret" ]; then
            [ "$OPENCLAW" = "yes" ] && \
                die "OPENCLAW_GATEWAY_TOKEN not set in $RE_SECRETS_DIR/localOpenClawStack/secrets.env or $OCS_DIR/.env (run its scripts/init-secrets.sh)" || \
                info "OpenClaw: OPENCLAW_GATEWAY_TOKEN not configured — skipping"
        else
            _ocs_ok=true
            _p=$(grep -E '^OPENCLAW_GATEWAY_PORT=' "$OCS_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true)
            [ -n "$_p" ] && OCS_GW_PORT="$_p"
            _p=$(grep -E '^OPEN_WEBUI_PORT=' "$OCS_DIR/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true)
            [ -n "$_p" ] && OCS_UI_PORT="$_p"
        fi
    fi

    if [ "$_ocs_ok" = true ]; then
        # Lane TLS (localOpenClawStack#92): the gateway's and the browser
        # sidecar's certificates, handed over as OPENCLAW_TLS_DIR, and Ollama
        # through its TLS front. Open WebUI is not on the lane (owner, 2026-11-08).
        _ocs_lane_env=()
        _ocs_ports="$OCS_GW_PORT $OCS_UI_PORT"
        if lane_tls_enabled; then
            lane_tls_openclaw "$HOST_IP" || die "RE_TLS=on but OpenClaw's lane certificates could not be issued"
            _ocs_lane_env=(OPENCLAW_TLS_DIR="$LANE_TLS_OPENCLAW_DIR"
                           OPENCLAW_NATIVE_OLLAMA_URL="https://127.0.0.1:$LANE_OLLAMA_FRONT_PORT")
            _ocs_ports="$OCS_GW_PORT"
            ok "OpenClaw lane certificates: $LANE_TLS_OPENCLAW_DIR"
        fi
        for _ocs_check_port in $_ocs_ports; do
            _ocs_blocker=$(lsof -nP -tiTCP:"$_ocs_check_port" -sTCP:LISTEN 2>/dev/null | head -1 || true)
            if [ -n "$_ocs_blocker" ]; then
                if [ "$_ocs_check_port" = "$OCS_GW_PORT" ] && { launchctl print "gui/$(id -u)/ai.openclaw.gateway" >/dev/null 2>&1 || [ "$(launchctl list 2>/dev/null | awk -v p="$_ocs_blocker" '$1 == p {print $3; exit}')" = "ai.openclaw.gateway" ]; }; then
                    die "OpenClaw port $_ocs_check_port is held by foreign launchd service ai.openclaw.gateway (PID $_ocs_blocker) — stop it with 'launchctl bootout gui/$(id -u)/ai.openclaw.gateway' and retry"
                fi
                die "OpenClaw port $_ocs_check_port in use by PID $_ocs_blocker — stop it and retry"
            fi
        done

        info "Starting OpenClaw (gateway :$OCS_GW_PORT, webui :$OCS_UI_PORT)..."
        # env -u MACHINES_DIR: CI's MACHINES_DIR is the RealityEngine_Machines
        # repo root, but OpenClaw's machine-behaviors tooling interprets the
        # same variable as the machines/ directory itself — let the stack's
        # own config resolve the corpus path instead of inheriting ours.
        info "OpenClaw agent profile: $AGENT_PROFILE (gateway: $OPENCLAW_RUNTIME)"
        # OPENCLAW_CORPUS_MACHINES_ROOT: the corpus a manifest profile resolves
        # against, the one this universe materialised from (a run worktree's).
        # env -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE: the stack is its own
        # compose project with its own files; an inherited project puts it in
        # CI's, where it removes CI's networks (as the asset storage stack did),
        # and the docker lane's COMPOSE_FILE names CI's overlay.
        (cd "$OCS_DIR" && env -u MACHINES_DIR -u COMPOSE_PROJECT_NAME -u COMPOSE_FILE OPENCLAW_CORPUS_MACHINES_ROOT="$FULL_MACHINES_DIR/machines" \
            ${_ocs_lane_env[@]+"${_ocs_lane_env[@]}"} ./scripts/start.sh --agent-profile="$AGENT_PROFILE" \
            $([ "$OPENCLAW_RUNTIME" = native ] && echo --native) > /tmp/ocs_start.log 2>&1) || \
            die "OpenClaw startup failed\n$(tail -20 /tmp/ocs_start.log 2>/dev/null)"

        if lane_tls_enabled; then
            if poll_lane "https://localhost:${OCS_GW_PORT}/healthz" "openclaw-gateway ready (TLS 1.3)" 30; then
                OCS_STARTED=true
                info "open-webui: not on the TLS lane"
            else
                add_warn "openclaw-gateway (:$OCS_GW_PORT) did not respond over TLS"
            fi
        elif poll_http "http://localhost:${OCS_GW_PORT}/healthz" "openclaw-gateway ready" 30 "-sf"; then
            OCS_STARTED=true
            info "Waiting for open-webui..."
            _n=0
            while [ "$_n" -lt 20 ]; do
                _s=$(curl -so /dev/null -w "%{http_code}" "http://localhost:${OCS_UI_PORT}/" 2>/dev/null || true)
                case "$_s" in 200|302) ok "open-webui ready"; break ;; esac
                _n=$((_n+1)); echo -n "."; sleep 3
            done
            echo ""
            [ "$_n" -ge 20 ] && add_warn "open-webui (:$OCS_UI_PORT) did not respond"
        else
            add_warn "openclaw-gateway (:$OCS_GW_PORT) did not respond"
        fi
    fi
fi

# Re-check HOST_IP against every Docker network subnet now that all stacks
# (assets, localAI, LangChain, OpenClaw) have created their networks (#984).
check_host_ip_docker_subnets post-stack

# Publish the support services this universe deployed, beside the engines, so a
# live test resolves every endpoint from the instance registry instead of
# hard-coding Docker-lane ports. Machines specs used https://localhost:5001,
# :3004, :4000 and :4333 as fallbacks, and against a native universe (engines on
# 53xx/56xx/51xx) they hit nothing (RealityEngine_Machines#126). Only what is
# actually up is published: a consumer that needs an absent service should find
# no entry, not a guessed address.
if [ "$DRY_RUN" = false ] && [ -f "$REGISTRY_FILE" ]; then
    # shellcheck source=scripts/lib/publish_service.sh
    source "$CI_DIR/scripts/lib/publish_service.sh"
    _publish_if_up() {  # <name> <url-to-publish> <probe-url>
        PUBLISH_WARN_ONLY="$VERSION_WARN_ONLY" \
        _publish_warn_fn=add_warn \
        _publish_fail_fn=die \
        publish_service_if_up "$1" "$2" "$3" "${PUBLISH_IF_UP_TIMEOUT_SECONDS:-60}" "${PUBLISH_IF_UP_INTERVAL_SECONDS:-2}"
    }
    _las_scheme=$(lane_tls_scheme)
    if [ "$LOCAL_AI_ENABLED" = true ]; then
        _publish_if_up "localai_api"      "$_las_scheme://localhost:4000"  "$_las_scheme://localhost:4000/health"
        _publish_if_up "qdrant"           "$_las_scheme://localhost:4333"  "$_las_scheme://localhost:4333/collections"
    fi
    [ "$OPENCLAW" != "no" ] && \
        _publish_if_up "openclaw_gateway" "$_las_scheme://localhost:${_ocs_gw_port:-18789}" "$_las_scheme://localhost:${_ocs_gw_port:-18789}/healthz"
fi

# =============================================================================
hdr "5.6 · MCP + OpenAPI Service Surfaces"
# =============================================================================

start_mcp_http_service
start_openapi_swagger_service

# =============================================================================
hdr "6 · Integration Verification"
# =============================================================================

validate_mcp_and_openapi

if [ "$MULTI_ENGINE_MODE" = false ]; then
set +e
VERIFY_PASS=false
for attempt in 1 2 3; do
    [ "$attempt" -gt 1 ] && { info "Retry $attempt/3 — waiting 15s for hooks to settle..."; sleep 15; }

    RE_MACHINES=$(curl -sk https://localhost:5001/api/machines 2>/dev/null || echo '{"machines":[]}')
    MACHINE_LABELS=$(echo "$RE_MACHINES" | python3 -c "
import json, sys
for m in json.load(sys.stdin).get('machines', []):
    print(m.get('id','') + ' ' + m.get('name',''))
" 2>/dev/null || echo "")

    PE_SOURCES=$(curl -sk https://localhost:3004/api/sources 2>/dev/null || echo '{"sources":[]}')
    SENSOR_COUNT=$(echo "$PE_SOURCES" | python3 -c "
import json, sys
print(len([s for s in json.load(sys.stdin).get('sources',[]) if s.get('type')=='sensor']))
" 2>/dev/null || echo "0")

    HAS_RAG=$(echo "$MACHINE_LABELS" | grep -qi "rag.*corrective\|corrective.*rag" && echo true || echo false)
    HAS_SESS_RAG=$(echo "$MACHINE_LABELS" | grep -qi "session.*rag\|rag.*session" && echo true || echo false)
    HAS_SESS_AGT=$(echo "$MACHINE_LABELS" | grep -qi "session.*agent\|agent.*session" && echo true || echo false)
    HAS_SENSORS=$([ "$SENSOR_COUNT" -gt 0 ] && echo true || echo false)

    if [ "$HAS_RAG" = "true" ] && [ "$HAS_SESS_RAG" = "true" ] && \
       [ "$HAS_SESS_AGT" = "true" ] && [ "$HAS_SENSORS" = "true" ]; then
        VERIFY_PASS=true; break
    fi
done

TOTAL_MACHINES=$(echo "$RE_MACHINES" | python3 -c \
    "import json,sys; print(len(json.load(sys.stdin).get('machines',[])))" 2>/dev/null || echo "0")

[ "$HAS_RAG" = "true" ]      && ok "Machine registered: rag_corrective_cycle"      || { add_warn "rag_corrective_cycle not in RE"; warn "Machine NOT registered: rag_corrective_cycle"; }
[ "$HAS_SESS_RAG" = "true" ] && ok "Machine registered: session_rag_context"       || { add_warn "session_rag_context not in RE"; warn "Machine NOT registered: session_rag_context"; }
[ "$HAS_SESS_AGT" = "true" ] && ok "Machine registered: session_agent_context"     || { add_warn "session_agent_context not in RE"; warn "Machine NOT registered: session_agent_context"; }
ok "Total machines in RE: $TOTAL_MACHINES"

if [ "$HAS_SENSORS" = "true" ]; then
    ok "Sensor sources registered: $SENSOR_COUNT"
    echo "$PE_SOURCES" | python3 -c "
import json, sys
for s in json.load(sys.stdin).get('sources', []):
    if s.get('type') == 'sensor':
        r = s.get('region', {})
        print(f\"  sensor  [{r.get('offset','?')}:{r.get('length','?')}]  {s['name']}\")
" 2>/dev/null || true
else
    add_warn "No sensor sources in PE — localAIStack lifespan hooks may have failed"
    warn "No sensor sources registered in PE"
fi

RAG_COVERED=$(echo "$PE_SOURCES" | python3 -c "
import json, sys
offsets=[s.get('region',{}).get('offset') for s in json.load(sys.stdin).get('sources',[]) if s.get('type')=='sensor']
print('true' if 64 in offsets or 68 in offsets else 'false')
" 2>/dev/null || echo "false")
[ "$RAG_COVERED" = "true" ] && ok "RAG signal regions [64:72] mapped" || \
    { add_warn "RAG signal regions [64:72] not mapped"; warn "RAG regions [64:72] not found"; }

QDRANT_COLLS=$(curl -sf http://localhost:4333/collections 2>/dev/null || echo '{}')
COLL_LIST=$(echo "$QDRANT_COLLS" | python3 -c \
    "import json,sys; print([c['name'] for c in json.load(sys.stdin).get('result',{}).get('collections',[])])" \
    2>/dev/null || echo "[]")
# Only localAIStack's own collection is checked here. `reality-events` used to be
# created by the Scala RE at startup; no engine touches Qdrant now, so reporting that
# it "will be created on first use" would state something untrue.
for coll in "localai_docs"; do
    echo "$COLL_LIST" | grep -q "$coll" && ok "Qdrant collection: $coll" || \
        info "Qdrant '$coll': will be created on first use"
done

[ "$VERIFY_PASS" = "false" ] && \
    add_warn "Integration hooks incomplete — rerun startUniverse or recreate localAIStack api with RE_URL=$RE_URL PE_URL=$PE_URL"
set -e

else
  # Multi-engine mode: verify each registered native instance
  set +e
  _me_inst_ids=$(registry_ids 2>/dev/null || true)
  if [ -z "$_me_inst_ids" ]; then
      add_warn "Multi-engine mode but no registered instances to verify"
  else
      while IFS= read -r _vi_id; do
          _vi_entry=$(registry_get "$_vi_id" 2>/dev/null || true)
          _vi_re_url=$(echo "$_vi_entry" | python3 -c \
              "import json,sys; print(json.load(sys.stdin).get('re_url',''))" 2>/dev/null || true)
          _vi_pe_url=$(echo "$_vi_entry" | python3 -c \
              "import json,sys; print(json.load(sys.stdin).get('pe_url',''))" 2>/dev/null || true)
          # lane_curl_get: the lane CA and the harness certificate when RE_TLS=on.
          _vi_re_ok=$(lane_curl_get "$_vi_re_url/api/health" -sf --max-time 3 > /dev/null 2>&1 && echo true || echo false)
          _vi_pe_ok=$(lane_curl_get "$_vi_pe_url/api/health" -sf --max-time 3 > /dev/null 2>&1 && echo true || echo false)
          _vi_mc=$(lane_curl_get "$_vi_re_url/api/machines" -sf --max-time 5 2>/dev/null \
              | python3 -c "import json,sys; print(len(json.load(sys.stdin).get('machines',[])))" \
              2>/dev/null || echo "?")
          _vi_sc=$(lane_curl_get "$_vi_pe_url/api/sources" -sf --max-time 5 2>/dev/null \
              | python3 -c "import json,sys; print(len(json.load(sys.stdin).get('sources',[])))" \
              2>/dev/null || echo "?")
          [ "$_vi_re_ok" = true ] \
              && ok "${_vi_id}  RE ok  machines: ${_vi_mc}" \
              || { add_warn "${_vi_id} RE not healthy"; warn "${_vi_id} RE health: FAIL"; }
          [ "$_vi_pe_ok" = true ] \
              && ok "${_vi_id}  PE ok  sources: ${_vi_sc}" \
              || { add_warn "${_vi_id} PE not healthy"; warn "${_vi_id} PE health: FAIL"; }
      done < <(echo "$_me_inst_ids")
  fi
  set -e
fi

set +e
verify_localai_reach
set -e

# =============================================================================
hdr "7 · Operability  (smoke tests)"
# =============================================================================

SMOKE_DIM="${VECTOR_DIMENSION:-7680}"
if [ "$MULTI_ENGINE_MODE" = false ]; then
set +e
info "RE perceive smoke-test (${SMOKE_DIM}-element zero vector)..."
ZERO_VEC=$(python3 -c "import json; print(json.dumps([0.0]*${SMOKE_DIM}))" 2>/dev/null || echo "")
if [ -n "$ZERO_VEC" ]; then
    PERCEIVE_RESP=$(curl -sk -X POST https://localhost:5001/api/perceive \
        -H "Content-Type: application/json" \
        -d "{\"vector\": $ZERO_VEC}" --max-time 15 2>/dev/null || echo "")
    if [ -n "$PERCEIVE_RESP" ]; then
        PERCEIVE_INFO=$(echo "$PERCEIVE_RESP" | python3 -c "
import json, sys
d = json.load(sys.stdin)
step = d.get('step', d)
results = step.get('machineResults', {})
n = len(results) if isinstance(results, dict) else '?'
ps = step.get('perceptualSpace', [])
nz = sum(1 for v in ps if v != 0.0) if ps else 0
print(f'machines_evaluated={n}, non-zero_perceptual_elements={nz}')
" 2>/dev/null || echo "response received")
        ok "RE perceive: $PERCEIVE_INFO"
    else
        add_warn "RE perceive returned no response"; warn "RE perceive: no response"
    fi
fi

if [ "$LOCAL_AI_ENABLED" = true ]; then
    info "localAIStack RAG readiness..."
    LAS_HEALTH=$(las_get /health -sf --max-time 5 2>/dev/null || echo "")
    if [ -n "$LAS_HEALTH" ]; then
        LAS_STATUS=$(echo "$LAS_HEALTH" | python3 -c \
            "import json,sys; print(json.load(sys.stdin).get('status','unknown'))" 2>/dev/null || echo "unknown")
        [ "$LAS_STATUS" = "ok" ] && ok "localAIStack API: all services healthy" || \
            { add_warn "localAIStack API status: $LAS_STATUS"; warn "localAIStack API: $LAS_STATUS"; }
    else
        add_warn "localAIStack API /health not responding"; warn "localAIStack API: no response"
    fi
fi

info "Integration path smoke-test (sensor write → PE)..."
SENSOR_WRITE=$(curl -sk -X POST https://localhost:3004/api/sensors/localai_rag_retrieval \
    -H "Content-Type: application/json" -d '{"values": [2.0, 0.85, 0.0, 0.0]}' \
    --max-time 5 2>/dev/null || echo "")
if echo "$SENSOR_WRITE" | python3 -c \
    "import json,sys; d=json.load(sys.stdin); exit(0 if d.get('ok') or d.get('id') or d.get('success') or d.get('updated') else 1)" \
    2>/dev/null; then
    ok "Integration path: sensor write accepted by PE"
elif [ -n "$SENSOR_WRITE" ]; then
    add_warn "Sensor write unexpected response"; warn "Sensor write: $(echo "$SENSOR_WRITE" | head -c 120)"
else
    add_warn "Sensor write no response — trigger on first RAG query"
    info "Sensor 'localai_rag_retrieval' registers on first RAG query"
fi
set -e

# ── MQTT Yuma integration test (when broker is configured) ────────────────
if [ -n "${MQTT_BROKER_URL:-}" ] && [ "$MULTI_ENGINE_MODE" = false ]; then
  if [ -x "$CI_DIR/scripts/test-mqtt-yuma.sh" ]; then
    hdr "7.5 · MQTT Yuma Integration"
    MQTT_YUMA_ARGS=(--pe-url "https://localhost:3004" --broker-url "$MQTT_BROKER_URL")
    [ -n "${MQTT_MAPPINGS_FILE:-}" ] && [ -f "$MQTT_MAPPINGS_FILE" ] && \
      MQTT_YUMA_ARGS+=(--mappings "$MQTT_MAPPINGS_FILE")
    [ -n "${MQTT_USERNAME:-}" ] && MQTT_YUMA_ARGS+=(--username "$MQTT_USERNAME")
    [ -n "${MQTT_PASSWORD:-}" ] && MQTT_YUMA_ARGS+=(--password "$MQTT_PASSWORD")
    # Bridge was already started by PE at boot via env vars — skip re-enable
    MQTT_YUMA_ARGS+=(--skip-enable)
    set +e
    bash "$CI_DIR/scripts/test-mqtt-yuma.sh" "${MQTT_YUMA_ARGS[@]}" || \
      add_warn "MQTT Yuma integration test failed — check broker connectivity"
    set -e
  fi
fi

else
  # Multi-engine mode: smoke tests against first registered instance
  set +e
  _sm_first_id=$(registry_ids 2>/dev/null | head -1 || true)
  if [ -n "$_sm_first_id" ]; then
      _sm_entry=$(registry_get "$_sm_first_id" 2>/dev/null || true)
      _sm_re_url=$(echo "$_sm_entry" | python3 -c \
          "import json,sys; print(json.load(sys.stdin).get('re_url',''))" 2>/dev/null || true)
      _sm_pe_url=$(echo "$_sm_entry" | python3 -c \
          "import json,sys; print(json.load(sys.stdin).get('pe_url',''))" 2>/dev/null || true)

      info "RE perceive smoke-test against ${_sm_first_id} (${SMOKE_DIM}-element zero vector)..."
      ZERO_VEC=$(python3 -c "import json; print(json.dumps([0.0]*${SMOKE_DIM}))" 2>/dev/null || echo "")
      if [ -n "$ZERO_VEC" ] && [ -n "$_sm_re_url" ]; then
          PERCEIVE_RESP=$(lane_curl_get "$_sm_re_url/api/perceive" -sf --max-time 15 -X POST \
              -H "Content-Type: application/json" \
              -d "{\"vector\": $ZERO_VEC}" 2>/dev/null || echo "")
          if [ -n "$PERCEIVE_RESP" ]; then
              PERCEIVE_INFO=$(echo "$PERCEIVE_RESP" | python3 -c "
import json, sys
d = json.load(sys.stdin)
step = d.get('step', d)
results = step.get('machineResults', {})
n = len(results) if isinstance(results, dict) else '?'
ps = step.get('perceptualSpace', [])
nz = sum(1 for v in ps if v != 0.0) if ps else 0
print(f'machines_evaluated={n}, non-zero_perceptual_elements={nz}')
" 2>/dev/null || echo "response received")
              ok "RE perceive [${_sm_first_id}]: $PERCEIVE_INFO"
              if lane_curl_get "$_sm_re_url/api/engine/reset" -sf --max-time 10 -X POST \
                  -H "Content-Type: application/json" \
                  -d '{}' >/dev/null 2>&1; then
                  ok "RE reset after perceive smoke-test (${_sm_first_id})"
              else
                  add_warn "${_sm_first_id} reset after perceive smoke-test returned no response"
                  warn "RE reset after perceive smoke-test [${_sm_first_id}]: no response"
              fi
          else
              add_warn "${_sm_first_id} perceive returned no response"
              warn "RE perceive [${_sm_first_id}]: no response"
          fi
      fi

      if [ -n "$_sm_pe_url" ]; then
          info "Sensor write smoke-test against ${_sm_first_id}..."
          SENSOR_WRITE=$(lane_curl_get "$_sm_pe_url/api/sensors/localai_rag_retrieval" -sf --max-time 5 -X POST \
              -H "Content-Type: application/json" -d '{"values": [2.0, 0.85, 0.0, 0.0]}' \
              2>/dev/null || echo "")
          if echo "$SENSOR_WRITE" | python3 -c \
              "import json,sys; d=json.load(sys.stdin); exit(0 if d.get('ok') or d.get('id') or d.get('success') or d.get('updated') else 1)" \
              2>/dev/null; then
              ok "Sensor write [${_sm_first_id}]: accepted"
              # Undo it, value included. The source is localAI's, in localAI's
              # band, on one engine only. Switching it off is not enough: the
              # reset contract recomputes activity from the rules, and a
              # sensor whose value arrived is active, so every later reset
              # re-activated [2, 0.85, 0, 0] on ${_sm_first_id} alone and
              # trajectory parity reported it as an engine divergence at cell
              # 7440 (runs 20260924T172724Z, 20260924T175910Z). Delete the
              # source and re-declare it exactly as localAI declared it, with
              # no value: the smoke asks whether a write is accepted and must
              # leave no trace.
              if _SM_RESTORE_OUT=$(_sm_pe_url="$_sm_pe_url" CI_LIB="$CI_DIR/scripts/lib" python3 - <<'PY' 2>&1
import json, os, sys, urllib.request
sys.path.insert(0, os.environ["CI_LIB"])
import re_tls  # the lane's mTLS when RE_TLS=on (#668); nothing otherwise
re_tls.install_lane_opener()
pe = os.environ["_sm_pe_url"]
def call(method, path, body=None):
    req = urllib.request.Request(pe + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}
raw = call("GET", "/api/sources")
sources = raw if isinstance(raw, list) else raw.get("sources", [])
src = next(s for s in sources if s.get("sensorId") == "localai_rag_retrieval")
call("DELETE", f"/api/sources/{src['id']}")
keep = ("type", "name", "region", "sensorId", "ttlMs")
call("POST", "/api/sources", {**{k: src[k] for k in keep if k in src},
                               "active": False, "lastValue": [], "lastUpdated": None})
print("restored")
PY
              ); then
                  ok "Sensor write [${_sm_first_id}]: source re-declared without the smoke value"
              else
                  add_warn "${_sm_first_id} sensor smoke-test left its value on localai_rag_retrieval"
                  warn "Sensor write [${_sm_first_id}]: could not restore the source: $(echo "$_SM_RESTORE_OUT" | tail -1 | head -c 120)"
              fi
          elif [ -n "$SENSOR_WRITE" ]; then
              add_warn "Sensor write unexpected response"
              warn "Sensor write [${_sm_first_id}]: $(echo "$SENSOR_WRITE" | head -c 120)"
          else
              add_warn "Sensor write no response — trigger on first RAG query"
          fi
      fi
  else
      add_warn "No registry instances available for smoke tests"
  fi

  if [ "$LOCAL_AI_ENABLED" = true ]; then
      info "localAIStack RAG readiness..."
      LAS_HEALTH=$(las_get /health -sf --max-time 5 2>/dev/null || echo "")
      if [ -n "$LAS_HEALTH" ]; then
          LAS_STATUS=$(echo "$LAS_HEALTH" | python3 -c \
              "import json,sys; print(json.load(sys.stdin).get('status','unknown'))" 2>/dev/null || echo "unknown")
          [ "$LAS_STATUS" = "ok" ] && ok "localAIStack API: all services healthy" || \
              { add_warn "localAIStack API status: $LAS_STATUS"; warn "localAIStack API: $LAS_STATUS"; }
      else
          add_warn "localAIStack API /health not responding"
          warn "localAIStack API: no response"
      fi
  fi
  set -e
fi

load_full_corpus_after_stack_completion

# =============================================================================
hdr "8 · Summary"
# =============================================================================

echo ""
echo "════════════════════════════════════════════════════════════════════"
echo "  Universe Running  [CI orchestration from RealityEngine_CI]"
echo "════════════════════════════════════════════════════════════════════"
echo ""
echo "  localAIStack"
_las_scheme=$(lane_tls_scheme)
printf "    %-30s %s\n" "API + RAG Orchestration"   "$_las_scheme://localhost:4000"
printf "    %-30s %s\n" "API Docs (Swagger UI)"     "$_las_scheme://localhost:4000/docs"
lane_tls_enabled || \
printf "    %-30s %s\n" "Open WebUI (Chat)"         "http://localhost:4080"
printf "    %-30s %s\n" "Qdrant Dashboard"          "$_las_scheme://localhost:4333/dashboard"
printf "    %-30s %s\n" "Ollama"                    "$(lane_ollama_url host)"
echo ""
echo "  API Integration Surfaces"
if [ "$MCP_HTTP_ENABLED" = "true" ]; then
printf "    %-30s %s\n" "MCP HTTP Gateway"          "$(lane_tls_scheme)://${RE_MCP_HTTP_HOST}:${RE_MCP_HTTP_PORT}/mcp"
printf "    %-30s %s\n" "MCP Health"                "$(lane_tls_scheme)://${RE_MCP_HTTP_HOST}:${RE_MCP_HTTP_PORT}/healthz"
fi
if [ "$OPENAPI_SWAGGER_ENABLED" = "true" ]; then
printf "    %-30s %s\n" "OpenAPI Swagger"           "$(lane_tls_scheme)://${OPENAPI_SWAGGER_HOST}:${OPENAPI_SWAGGER_PORT}/"
printf "    %-30s %s\n" "OpenAPI Specs"             "$(lane_tls_scheme)://${OPENAPI_SWAGGER_HOST}:${OPENAPI_SWAGGER_PORT}/{cpp,lsp,scala}-{re,pe}.yaml"
fi
echo ""
echo "  Observability"
printf "    %-30s %s\n" "Grafana"                   "$(lane_tls_scheme)://localhost:3002"
printf "    %-30s %s\n" "Prometheus"                "$(lane_tls_scheme)://localhost:9090"
printf "    %-30s %s\n" "AI Bridge Metrics"         "http://localhost:${BRIDGE_METRICS_PORT}/metrics"
printf "    %-30s %s\n" "Loki"                      "https://localhost:3100"
echo ""
echo "  Machine Corpus"
printf "    %-30s %s\n" "Boot corpus"               "$MACHINE_CORPUS ($_MACHINE_CORPUS_COUNT/${_FULL_MACHINE_CORPUS_COUNT:-?} machines)"
printf "    %-30s %s\n" "Active corpus root"        "$MACHINES_DIR"
if [ "$MACHINE_CORPUS" != "full" ]; then
printf "    %-30s %s\n" "Full corpus root"          "$FULL_MACHINES_DIR"
printf "    %-30s %s\n" "Post-start full load"      "$POST_START_FULL_CORPUS"
fi
echo ""
if [ "$OCS_STARTED" = true ]; then
echo "  OpenClaw"
printf "    %-30s %s\n" "ACP xACP Gateway"          "$(lane_tls_scheme)://localhost:${OCS_GW_PORT}"
lane_tls_enabled || \
printf "    %-30s %s\n" "Open WebUI (Chat)"         "http://localhost:${OCS_UI_PORT}"
echo ""
fi
if [ "$MULTI_ENGINE_MODE" = true ]; then
echo "  RealityEngine  — Multi-Engine Native Mode"
# Manager serves TLS on the native lane when it is on (#740).
printf "    %-30s %s\n" "Visualizer UI"             "$(lane_tls_scheme)://localhost:5173"
printf "    %-30s %s\n" "Visualizer Backend"        "$(lane_tls_scheme)://localhost:3001"
printf "    %-30s %s\n" "Instance Registry"         "$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json"
echo ""
if [ -f "$REGISTRY_FILE" ]; then
    python3 - "$REGISTRY_FILE" <<'PYEOF'
import json, sys
with open(sys.argv[1]) as f:
    reg = json.load(f)
for inst in reg.get('instances', []):
    iid = inst['id']
    runtime = inst.get('runtime', '?')
    re_url = inst.get('re_url', '?')
    pe_url = inst.get('pe_url', '?')
    print(f"  {iid} ({runtime})")
    print(f"    {'RE API':<30} {re_url}")
    print(f"    {'PE API':<30} {pe_url}")
    print()
PYEOF
fi
else
echo "  RealityEngine  (source: RealityEngine_Scala + RealityEngine_Manager)"
printf "    %-30s %s\n" "Grafana (TLS proxy)"       "https://localhost:3000"
printf "    %-30s %s\n" "RE API (Docker/Scala)"     "https://localhost:5001"
printf "    %-30s %s\n" "Visualizer"                "https://localhost:5173"
printf "    %-30s %s\n" "Perception Engine API"     "https://localhost:3004"
printf "    %-30s %s\n" "Perception Engine UI"      "https://localhost:3005"
if [ -n "${MQTT_BROKER_URL:-}" ]; then
printf "    %-30s %s\n" "MQTT broker"               "$MQTT_BROKER_URL"
printf "    %-30s %s\n" "MQTT status"               "https://localhost:3004/api/mqtt/status"
fi
echo ""
echo "  Note: RE endpoints use a self-signed TLS cert (browser will warn)"
echo "        Silence:  bash $CI_DIR/certs/generate-dev-certs.sh"
echo ""
fi

if [ "${#WARNS[@]}" -gt 0 ]; then
    echo "════════════════════════════════════════════════════════════════════"
    printf "  ${YELLOW}Integration Warnings${NC}  (%d)\n" "${#WARNS[@]}"
    echo "════════════════════════════════════════════════════════════════════"
    for w in "${WARNS[@]}"; do warn "  $w"; done
    echo ""
    if [ "$LOCAL_AI_ENABLED" = true ]; then
        echo "  Re-trigger localAIStack hooks with the active bridge target:"
        if lane_tls_enabled; then
            echo "    (cd $LAS_DIR && COMPOSE_FILE=docker-compose.yml:docker-compose.tls.yml LOCALAI_TLS_DIR=$LANE_TLS_LOCALAI_DIR LOCALAI_OLLAMA_URL=$(lane_ollama_url docker) RE_URL=$RE_URL PE_URL=$PE_URL docker compose up -d --force-recreate api)"
        else
            echo "    (cd $LAS_DIR && RE_URL=$RE_URL PE_URL=$PE_URL RE_SSL_VERIFY=${RE_SSL_VERIFY:-false} docker compose up -d --force-recreate api)"
        fi
        echo ""
    fi
else
    echo "════════════════════════════════════════════════════════════════════"
    echo -e "  ${GREEN}Integration verified — all systems nominal${NC}"
    echo "════════════════════════════════════════════════════════════════════"
    echo ""
fi

# ── Write universe manifest ────────────────────────────────────────────────────
_docker_svcs="loki,prometheus,grafana,qdrant,redis"
[ "$MULTI_ENGINE_MODE" = false ] && _docker_svcs="$_docker_svcs,reality-engine,visualizer,perception-engine"
[ "$LOCAL_AI_ENABLED" = true ] && _docker_svcs="$_docker_svcs,localai_api"
_ollama_started=false
[ -f /tmp/ollama_universe.pid ] && _ollama_started=true
python3 - <<MANIFEST_EOF
import json, os
if "$MCP_HTTP_ENABLED" == "true":
    try:
        with open("/tmp/realityengine-openai-mcp-profile-check.json") as f:
            openai_mcp_profile = json.load(f)
    except Exception:
        openai_mcp_profile = {"status": "not-run", "profile": "mcp/openai-mcp-profile.json", "manifest": "mcp/manifest.json"}
else:
    openai_mcp_profile = {"status": "skipped", "reason": "MCP HTTP disabled", "profile": "mcp/openai-mcp-profile.json", "manifest": "mcp/manifest.json"}
manifest = {
    "started_at":              "$(date -u +%FT%TZ)",
    "mode":                    "multi-engine" if "$MULTI_ENGINE_MODE" == "true" else "docker",
    "engines":                 "$ENGINES",
    "re_engine":               "$RE_ENGINE",
    "pe_engine":               "$PE_ENGINE",
    "machine_corpus":          "$MACHINE_CORPUS",
    "machine_corpus_manifest": "$MACHINE_CORPUS_MANIFEST",
    "machine_corpus_active_dir": "$MACHINES_DIR",
    "machine_corpus_count":    "$_MACHINE_CORPUS_COUNT",
    "full_machines_dir":       "$FULL_MACHINES_DIR",
    "full_machine_corpus_count": "$_FULL_MACHINE_CORPUS_COUNT",
    "post_start_full_corpus":  "$POST_START_FULL_CORPUS",
    "host_ip":                 "$HOST_IP",
    "registry_url":            "$(lane_tls_scheme)://$HOST_IP:${REGISTRY_PORT}/re-registry.json" if "$MULTI_ENGINE_MODE" == "true" else "",
    "docker_services":         [s for s in "$_docker_svcs".split(",") if s],
    "ollama_started_by_universe": "$_ollama_started" == "true",
    "openclaw_started":        "$OCS_STARTED" == "true",
    "bacnet_provider": {"selected": "$BACNET_ENABLED" == "true", "state": "$BACNET_CONNECTION_STATE",
                         "native_source_delivery_verified": False, "actuation_verified": False,
                         "managed_test_only": "${BACNET_MANAGED_STARTED:-false}" == "true",
                         "ownership_receipt": "${BACNET_OWNERSHIP_FILE:-}"},
    # The OpenClaw browser sidecar's CDP proxy, and Loki: probed by
    # scripts/transport-probe.py (#729).
    "openclaw_browser_cdp_url": "$(lane_tls_scheme)://127.0.0.1:${RE_PORT_BROWSER_CDP:-9222}" if "$OCS_STARTED" == "true" else "",
    "loki_url":                "https://localhost:3100",
    # localAIStack's Qdrant and Redis (its compose publishes 4333 and 4379) and
    # the host's Ollama behind its TLS front.
    "qdrant_url":              "$(lane_tls_scheme)://127.0.0.1:4333",
    "redis_url":               "$(lane_tls_scheme)://127.0.0.1:4379",
    "ollama_url":              "https://127.0.0.1:11434",
    "prometheus_started":      "$PROMETHEUS_STARTED" == "true",
    "prometheus_url":          "$(lane_tls_scheme)://localhost:9090",
    "grafana_started":         "$GRAFANA_STARTED" == "true",
    "grafana_url":             "$(lane_tls_scheme)://localhost:3002",
    "bridge_metrics_started":  "$BRIDGE_METRICS_STARTED" == "true",
    "bridge_metrics_url":      "$(lane_tls_scheme)://localhost:${BRIDGE_METRICS_PORT}/metrics",
    "mcp_http_enabled":        "$MCP_HTTP_ENABLED" == "true",
    "mcp_http_started":        "$MCP_HTTP_STARTED" == "true",
    "mcp_http_url":            "$(lane_tls_scheme)://${RE_MCP_HTTP_HOST}:${RE_MCP_HTTP_PORT}/mcp",
    "openai_mcp_profile":      openai_mcp_profile,
    "openapi_swagger_enabled": "$OPENAPI_SWAGGER_ENABLED" == "true",
    "openapi_swagger_started": "$OPENAPI_SWAGGER_STARTED" == "true",
    "openapi_swagger_url":     "$(lane_tls_scheme)://${OPENAPI_SWAGGER_HOST}:${OPENAPI_SWAGGER_PORT}/",
    "warns":                   ${#WARNS[@]},
}
with open("/tmp/universe-manifest.json", "w") as f:
    json.dump(manifest, f, indent=2)
MANIFEST_EOF
ok "Universe manifest written: /tmp/universe-manifest.json"

if [ "${UNIVERSE_HOLD_OPEN:-false}" = "true" ]; then
    info "UNIVERSE_HOLD_OPEN=true — keeping startUniverse.sh alive; stop with ./stopUniverse.sh"
    while true; do
        sleep 3600
    done
fi
