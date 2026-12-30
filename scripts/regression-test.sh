#!/usr/bin/env bash
# RealityEngine regression-test workflow orchestrator.
#
# Default mode is a safe plan. Use --execute to run commands that create
# worktrees, build repositories, start the universe, and run live tests.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WS="$(cd "$CI_DIR/.." && pwd)"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
HISTORY_DIR="$CI_DIR/.regression-tests"
# Run directories kept, this run included. Each run holds full worktrees of
# every member repo and their builds (1.6-3.9 GiB); unbounded, they filled the
# disk twice on 2026-09-24 and took Docker's containerd store down with it.
KEEP_RUNS="${REGRESSION_KEEP_RUNS:-2}"
RUN_DIR=""
BRANCH_NAME="Regression-Test"
EXECUTE=false
# Flags that change what an actual run *does*, as opposed to what it targets.
# Passing one without --execute is a contradiction: they modify a run that is
# not going to happen. See the refusal below `plan`.
#
# Deliberately not every flag. The hosted lane's `plan` run mode passes
# --engines, --profile, --run-id, --retain, --mcp-url and --swagger-url, and
# planning a specific target is a real thing to want; planning a run with its
# build phase skipped is not.
RUN_SHAPING=()
COLD_START=true
BUILD=true
START=true
LIVE_TESTS=true

# Lane profile. The hosted GitHub-Actions lane and the local lane differ in
# what they are *permitted* to start, not merely in what they happen to start:
#
#   hosted — never localAI/Ollama, never OpenClaw, never the full corpus.
#            None can be honestly exercised on a hosted runner with no GPU,
#            no local stack, and a six-hour platform ceiling.
#   local  — the whole stack on operator hardware, no service exclusions.
#
# Both lanes boot the same machine corpus, and that corpus is `regression`.
#
# It is standard-deployment's twelve plus two additions, each earning its place:
# the RS ring pair proves PROPAGATION between machines, and ArbitrationWriterA /
# WriterB / Reader prove ARBITRATION — they are the only machines here that make
# a cell contended, and a contended cell is the only condition under which the
# arbiter runs at all.
#
# standard-deployment writes 40 cells and NONE has two writers, so every parity
# gate booting it reported success whether or not an arbiter existed. That was
# the observation behind #123, and it outlived the stage that issue delivered:
# the arbiter stage got its own fixture corpus while the byte-equivalence gate
# kept booting standard-deployment (#274). Byte equivalence is the arbiter
# contract's acceptance test, and the divergence most likely between three
# implementations is how they resolve a contended cell.
#
# The lanes are a statement about which services may run, and a corpus that
# differed between them made every hosted-vs-local comparison carry a second,
# unrelated variable. The local
# lane may still opt into --machine-corpus=full explicitly; the hosted lane
# may not. Full-corpus load behaviour belongs to dedicated scaling tests, not
# to a lane default.
#
# The hosted profile refuses a conflicting flag instead of quietly correcting
# it. Correcting hides the mistake; a silently-enabled Ollama on a hosted
# runner presents as a 350-minute timeout, not as anything readable.
PROFILE="local"
# Every rule the arbiter implements. The corpus registry declares only
# PRECEDENCE (2835 cells) and SEVERITY (2), so a normal run compares two of
# these seven and the other five have never been compared across runtimes in any
# lane. Off by default: the sweep restarts the universe once per rule, because
# all three engines load the arbitration registry at boot and none can reload
# it. --arbiter-sweep opts in; --arbiter-sweep=MEAN,OR narrows it.
ARBITER_SWEEP_DEFAULT="PRECEDENCE,OR,MAX,AND,MIN,SEVERITY,MEAN"
ARBITER_SWEEP=""
OPENCLAW_FLAG=""             # resolved from PROFILE unless set explicitly
LOCAL_AI=""                  # true|false, resolved from PROFILE
MACHINE_CORPUS=""            # full|standard-deployment|regression, resolved from PROFILE
OPENCLAW_SET=false
LOCAL_AI_SET=false
MACHINE_CORPUS_SET=false

# Mirrors startUniverse.sh's default; where the standard-deployment subset is
# materialised and booted from.
MACHINE_CORPUS_WORK_DIR="${MACHINE_CORPUS_WORK_DIR:-/tmp/realityengine-standard-deployment-corpus}"

MQTT_BROKER_URL="${MQTT_BROKER_URL:-}"
# Regression MQTT testing runs against the live Yuma broker on every lane (owner
# decision 2026-10-03). It replaced the hosted lane's seeded local mosquitto and
# the local lane's default of no broker; `--mqtt-broker-url none|off|skip` is
# still the explicit opt-out.
YUMA_MQTT_BROKER_URL="mqtt://yuma.lateraledge.cloud:1883"
MQTT_MAPPINGS="${MQTT_MAPPINGS:-}"
# Service URLs the caller names. The defaults take the lane's scheme and are set
# once the profile has decided RE_TLS (after profile resolution, below).
MCP_URL="${MCP_URL:-}"
SWAGGER_URL="${SWAGGER_URL:-}"
LOCAL_AI_URL="${LOCAL_AI_URL:-}"

# Node is managed, not discovered. RealityEngine_Manager pins engines.node, the
# hosted lane reads the same .nvmrc with actions/setup-node, and the harness
# activates it through nvm so every lane builds against one runtime.
NODE_VERSION="${NODE_VERSION:-$(tr -d '[:space:]' < "$CI_DIR/.nvmrc")}"
NODE_ACTIVATE='export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"; \
  if [ -s "$NVM_DIR/nvm.sh" ]; then . "$NVM_DIR/nvm.sh" >/dev/null 2>&1; \
    nvm use '"$NODE_VERSION"' >/dev/null 2>&1 || nvm install '"$NODE_VERSION"' >/dev/null 2>&1; fi; '

# The voting set and its default universe are named once (lib/voting_set.sh;
# docs/QUORUM_CONTRACT.md section 1): five voters, 5-of-5, since 2026-12-09.
# shellcheck source=lib/voting_set.sh
. "$CI_DIR/scripts/lib/voting_set.sh"
ENGINES_SPEC="$DEFAULT_ENGINE_SPEC"
# The instance registry file the stages read. startUniverse.sh writes it here;
# the local-containerized lane points it at its install (scripts/lib/containerized-lane.sh).
REGISTRY_FILE="/tmp/re-registry/re-registry.json"
# The suite's one secrets home (scripts/lib/secrets-home.sh; owner, 2026-11-14).
# This run is the reference path: it resolves the home once and exports it, so
# startUniverse.sh, every repository it starts and every stage read the same
# directory, whichever worktree they run from. A cold-start worktree has no
# secrets of its own and needs none.
# shellcheck source=lib/secrets-home.sh
. "$CI_DIR/scripts/lib/secrets-home.sh"
RE_SECRETS_DIR="$(re_secrets_dir)"
export RE_SECRETS_DIR
FOLLOWER=""
FOLLOWER_EXPLICIT=false
# What startUniverse.sh / stopUniverse.sh may replace although it runs from
# another checkout: the stacks earlier runs started from their worktrees (#637).
# Set after argument parsing, once HISTORY_DIR is final.
# --profile local-containerized: the images file to install. Empty builds the
# images from the run's worktrees instead.
RELEASE_IMAGES_FILE=""
RETAIN=20
COMPARE_RUN=""
# Baseline for the run-over-run comparison. Empty means "look for a previous run
# directory", which is all the local lane needs (#230).
BASELINE_STATUS=""
ARCHIVE_DIR=""

REPOS=(
  RealityEngine_CI
  RealityEngine_CPP
  RealityEngine_LSP
  RealityEngine_Scala
  # Voters since 2026-12-09 (owner, #839): pinned and built on every lane.
  RealityEngine_Rust
  RealityEngine_GO
  RealityEngine_Machines
  RealityEngine_Manager
  localAIStack
  localOpenClawStack
  # The non-hosted members of the universe. Both are in the MVP since G4
  # (docs/MVP_ROADMAP.md), and both are cloned on every lane so the release
  # manifest pins them with everything else — a repo the MVP depends on that
  # the manifest does not pin is a hole in the reproducibility claim.
  #
  # What they *build* is lane-dependent, not what they pin: PIM's image
  # rebuild and the bridge's Swift toolchain need Docker and Xcode, so those
  # run on the local lane and record a skip reason on the hosted one.
  OpenCommons-Health---Personal-Information-Management
  localHealthkitBridge
  # The dokieli asset storage stack (CSS, dokieli, lifecycle API) joins with
  # release-v0.0.2 (docs/ReleaseRoadmap.md). Pinned on every lane like the two
  # above; its lifecycle tests need only Node, its images need Docker.
  localAssetStorageStack
  # The A2A LangGraph/LangChain agent stack (replaces localOpenClawStack in
  # release-v0.0.3, #847, A13/A14). Pinned on every lane; stdlib dep/licence
  # checks run everywhere, full container image + unit tests run on the local lane.
  localLangChainStack
)

usage() {
  cat <<'USAGE'
regression-test.sh — standard multi-engine regression workflow

Usage:
  bash scripts/regression-test.sh [--execute] [options]

Options:
  --execute                 Run the workflow. Default is plan-only.
  --profile hosted|local    Lane profile. Default: local
                              hosted — no localAI, no OpenClaw. Refuses any flag
                                       asking otherwise.
                              local  — localAI and OpenClaw.
                            Both lanes boot the standard-deployment corpus.
  --branch NAME             Regression branch name for run-local worktrees.
  --history-dir DIR         Run-history root. Default: .regression-tests
  --run-id ID               Override generated run id.
  --keep-runs N             Run directories kept, this run included; older runs
                            are removed with their worktrees and branches.
                            Default: 2 (env REGRESSION_KEEP_RUNS). 0 keeps all.
  --no-cold-start           Do not create run-local worktrees.
  --skip-build              Skip full build phase.
  --skip-start              Skip universe start phase; use current deployment.
  --build-only              Create worktrees and build only; skip start/live tests.
                            Requires --execute, like every other run-shaping flag.
  --engines SPEC            Engine spec. Default: cpp:1,lsp:1,scala:1,rust:1,go:1
                            (lib/voting_set.sh: one instance of each voter).
  --mqtt-broker-url URL     MQTT broker URL. Default on every lane: the live Yuma
                            broker, mqtt://yuma.lateraledge.cloud:1883.
                            'none'/'off'/'skip' (any case) is the explicit
                            opt-out: MQTT checks are skipped.
  --mqtt-mappings PATH      Yuma MQTT mappings file.
  --mcp-url URL             MCP base URL. Default: 127.0.0.1:7331, https under
                            RE_TLS=on (the lane's scheme).
  --swagger-url URL         OpenAPI Swagger base URL. Default: 127.0.0.1:8088,
                            https under RE_TLS=on.
  --openclaw                Require OpenClaw. Default under --profile local.
  --no-openclaw             Skip OpenClaw. Forced under --profile hosted.
  --local-ai                Start Ollama and localAIStack. Default under --profile local.
  --no-local-ai             Skip both. Forced under --profile hosted.
  --arbiter-sweep[=RULES]   Compare ISRE/OSRE under every arbiter rule, not only
                            the two the corpus registry declares. RULES is a
                            comma list; default is all seven:
                            PRECEDENCE,OR,MAX,AND,MIN,SEVERITY,MEAN.
                            Restarts the universe once per rule — the engines
                            load the arbitration registry at boot and cannot
                            reload it — so this is off unless asked for.
  --no-arbiter-sweep        Disable the sweep. Default.
  --machine-corpus CORPUS   full | standard-deployment | regression.
                            Default: regression
                            on both profiles. full is an explicit opt-in and is
                            refused under --profile hosted.
  --follower LIST           Hold each named follower against the voters through
                            the follower lane (scripts/follower-conformance.sh),
                            non-voting, reported in reports/follower-<name>/.
                            Rust and Go are voters since 2026-12-09
                            (docs/QUORUM_CONTRACT.md) and are refused here.
                            Manager's TypeScript PE is named 'ts' (#842).
                            Default: ts under --profile local; none otherwise.
  --no-follower             Run without the follower.
  --retain N                Keep latest N local run histories. Default: 20
  --compare RUN_ID          Compare against a previous run id. Default: latest completed run.
  --baseline-status PATH    regression-status.json from the previous run, used as the
                            comparison baseline. The hosted lane has no previous run
                            directory — its workspace is fresh every run — so this is
                            how it gets one (#230).
  --archive PATH            Copy certification artifacts to PATH/<run-id>.
  --help                    Show this help.
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    --execute) EXECUTE=true; shift ;;
    --profile=*) PROFILE="${1#*=}"; shift ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --branch=*) BRANCH_NAME="${1#*=}"; shift ;;
    --branch) BRANCH_NAME="$2"; shift 2 ;;
    --history-dir=*) HISTORY_DIR="${1#*=}"; shift ;;
    --history-dir) HISTORY_DIR="$2"; shift 2 ;;
    --keep-runs=*) KEEP_RUNS="${1#*=}"; shift ;;
    --keep-runs) KEEP_RUNS="$2"; shift 2 ;;
    --run-id=*) RUN_ID="${1#*=}"; shift ;;
    --run-id) RUN_ID="$2"; shift 2 ;;
    --no-cold-start) COLD_START=false; RUN_SHAPING+=("$1"); shift ;;
    --skip-build) BUILD=false; RUN_SHAPING+=("$1"); shift ;;
    --skip-start) START=false; RUN_SHAPING+=("$1"); shift ;;
    --build-only) START=false; LIVE_TESTS=false; RUN_SHAPING+=("$1"); shift ;;
    --engines=*) ENGINES_SPEC="${1#*=}"; shift ;;
    --engines) ENGINES_SPEC="$2"; shift 2 ;;
    --follower) FOLLOWER="$2"; FOLLOWER_EXPLICIT=true; shift 2 ;;
    --follower=*) FOLLOWER="${1#*=}"; FOLLOWER_EXPLICIT=true; shift ;;
    --no-follower) FOLLOWER=""; FOLLOWER_EXPLICIT=true; shift ;;
    --images=*) RELEASE_IMAGES_FILE="${1#*=}"; shift ;;
    --images) RELEASE_IMAGES_FILE="$2"; shift 2 ;;
    --mqtt-broker-url=*) MQTT_BROKER_URL="${1#*=}"; shift ;;
    --mqtt-broker-url) MQTT_BROKER_URL="$2"; shift 2 ;;
    --mqtt-mappings=*) MQTT_MAPPINGS="${1#*=}"; shift ;;
    --mqtt-mappings) MQTT_MAPPINGS="$2"; shift 2 ;;
    --mcp-url=*) MCP_URL="${1#*=}"; shift ;;
    --mcp-url) MCP_URL="$2"; shift 2 ;;
    --swagger-url=*) SWAGGER_URL="${1#*=}"; shift ;;
    --swagger-url) SWAGGER_URL="$2"; shift 2 ;;
    --openclaw) OPENCLAW_FLAG="--openclaw"; OPENCLAW_SET=true; shift ;;
    --no-openclaw) OPENCLAW_FLAG="--no-openclaw"; OPENCLAW_SET=true; shift ;;
    --local-ai) LOCAL_AI=true; LOCAL_AI_SET=true; shift ;;
    --no-local-ai) LOCAL_AI=false; LOCAL_AI_SET=true; shift ;;
    --machine-corpus=*) MACHINE_CORPUS="${1#*=}"; MACHINE_CORPUS_SET=true; shift ;;
    --machine-corpus) MACHINE_CORPUS="$2"; MACHINE_CORPUS_SET=true; shift 2 ;;
    --arbiter-sweep) ARBITER_SWEEP="$ARBITER_SWEEP_DEFAULT"; shift ;;
    --arbiter-sweep=*) ARBITER_SWEEP="${1#*=}"; shift ;;
    --no-arbiter-sweep) ARBITER_SWEEP=""; shift ;;
    --retain=*) RETAIN="${1#*=}"; shift ;;
    --retain) RETAIN="$2"; shift 2 ;;
    --compare=*) COMPARE_RUN="${1#*=}"; shift ;;
    --compare) COMPARE_RUN="$2"; shift 2 ;;
    --baseline-status=*) BASELINE_STATUS="${1#*=}"; shift ;;
    --baseline-status) BASELINE_STATUS="$2"; shift 2 ;;
    --archive=*) ARCHIVE_DIR="${1#*=}"; shift ;;
    --archive) ARCHIVE_DIR="$2"; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 2 ;;
  esac
done

# An explicit opt-out, not just an absent value. RealityEngine_CI#311: the
# workflow's `mqtt_broker_url` input was documented as "empty skips MQTT live
# checks", but empty is exactly what falls through to the hosted lane's seeded
# broker (see .github/workflows/regression-tests.yml) — so the input's own
# description contradicted its behaviour, and there was no way to actually
# disable MQTT on a hosted run short of pointing it at a broker guaranteed to
# fail. 'none'/'off'/'skip' say so unambiguously and are handled here, once,
# rather than by every caller re-deriving "empty vs. disabled" for itself.
# No broker named means the Yuma broker, on every profile. Applied before the
# opt-out below, so none/off/skip still wins.
[ -n "$MQTT_BROKER_URL" ] || MQTT_BROKER_URL="$YUMA_MQTT_BROKER_URL"
case "$(printf '%s' "$MQTT_BROKER_URL" | tr '[:upper:]' '[:lower:]')" in
  none|off|skip)
    MQTT_BROKER_URL=""
    ;;
esac

# ── Profile resolution ───────────────────────────────────────────────────────
# An unset knob takes the profile's value; a knob the caller set is checked
# against the profile and, on the hosted lane, refused. Six independent
# variables can drift out of agreement with each other. One profile cannot.
FRESH_FLAG=""
PROFILE_CONFLICT=false
profile_refuse() {
  printf 'error: --profile hosted will not %s\n' "$1" >&2
  PROFILE_CONFLICT=true
}

case "$PROFILE" in
  hosted)
    # No --fresh. It runs `docker builder prune -af` and rebuilds five images
    # with --no-cache to clear state a persistent host accumulates. A hosted
    # runner is pristine by construction, so that buys nothing and spends the
    # disk headroom the no-cache rebuild itself warns about running out of.
    FRESH_FLAG=""
    [ "$OPENCLAW_SET" = true ]       || OPENCLAW_FLAG="--no-openclaw"
    [ "$LOCAL_AI_SET" = true ]       || LOCAL_AI=false
    [ "$MACHINE_CORPUS_SET" = true ] || MACHINE_CORPUS="regression"
    [ "$OPENCLAW_FLAG" = "--no-openclaw" ] || profile_refuse "run OpenClaw (--openclaw)"
    [ "$LOCAL_AI" = false ] || profile_refuse "run localAI/Ollama (--local-ai)"
    # What the hosted lane refuses is the *full* corpus, because full-corpus
    # load behaviour belongs to dedicated scaling tests rather than to a lane
    # default. A manifest-backed corpus is a named, bounded subset — the arbiter
    # fixtures are seven machines — so there is nothing about a hosted runner
    # that cannot boot one, and jateeter/RealityEngine_CI#123 needs exactly that.
    [ "$MACHINE_CORPUS" != "full" ] ||
      profile_refuse "load the full corpus (--machine-corpus=full)"
    if [ "$PROFILE_CONFLICT" = true ]; then
      echo "       These never run on a hosted runner. Use --profile local," >&2
      echo "       which runs the full stack on operator hardware." >&2
      exit 2
    fi
    ;;
  local|local-containerized)
    # local-containerized runs the local lane's stages against an install of
    # the release images instead of native processes (ReleaseRoadmap E1,
    # #165). It has no --fresh: the install is removed and recreated per run.
    FRESH_FLAG="--fresh"
    [ "$PROFILE" = "local" ] || FRESH_FLAG=""
    [ "$OPENCLAW_SET" = true ]       || OPENCLAW_FLAG="--openclaw"
    [ "$LOCAL_AI_SET" = true ]       || LOCAL_AI=true
    # Same corpus as hosted. --machine-corpus=full stays available here as an
    # explicit opt-in; it is no longer what an unflagged local run boots.
    [ "$MACHINE_CORPUS_SET" = true ] || MACHINE_CORPUS="regression"
    # Pin one model for every engine on this lane.
    #
    # The universe model is nemotron-3-nano:4b-mlx (docs/OLLAMA_INTEGRATION.md),
    # the MLX build of Nemotron 3 Nano 4B: all RealityEngine testing and
    # development runs against it. It is the engines' built-in default too
    # (owner direction, 2026-11-01); the pin is rank 1 in the resolution order,
    # so it holds whatever an engine's build says, and the local-ai stage fails
    # if the engines disagree or the resolved model is not installed.
    # Pull it with `ollama pull nemotron-3-nano:4b-mlx` (Ollama 0.40.5+).
    #
    # It calls tools. The PEs omit format=json and schema formats for the
    # nemotron-3-nano family, which Ollama's MLX runner refuses ("structured
    # output is unavailable"), so a stage that needs structured output must name
    # another model with OLLAMA_MODEL=.
    #
    # Exported rather than passed as a flag: startUniverse spawns each engine
    # with inherited environment, so one export reaches all three.
    OLLAMA_MODEL="${OLLAMA_MODEL:-nemotron-3-nano:4b-mlx}"
    export OLLAMA_MODEL
    # The native local lane runs on TLS (owner, 2026-11-13): every link is TLS 1.3
    # (#668), so a local regression measures the lane the release ships. RE_TLS=off
    # still opts out. local-containerized brings its install's own CA (#729);
    # the install's TLS is on by default too, so the lane is, here, before the
    # default service URLs below take its scheme. Left off, they stayed http and
    # every probe of the TLS-only install was reset (e1-rc3-cert-20261119a, #808).
    RE_TLS="${RE_TLS:-on}"; export RE_TLS
    ;;
  *)
    echo "Unsupported --profile: $PROFILE (hosted|local|local-containerized)" >&2
    exit 2
    ;;
esac

# The lane's services are TLS-only under RE_TLS=on (#668, #732), so the default
# service URLs take the lane's scheme. A plaintext probe of a TLS-only service is
# reset by the peer, and read as the service being down. An empty URL means the
# default, not "no host" (a bare path would crash the stage instead of reporting).
LANE_SCHEME=http
[ "${RE_TLS:-off}" = on ] && LANE_SCHEME=https
[ -n "$MCP_URL" ] || MCP_URL="$LANE_SCHEME://127.0.0.1:7331"
[ -n "$SWAGGER_URL" ] || SWAGGER_URL="$LANE_SCHEME://127.0.0.1:8088"
[ -n "$LOCAL_AI_URL" ] || LOCAL_AI_URL="$LANE_SCHEME://localhost:4000"
OPENCLAW_HEALTH_URL="$LANE_SCHEME://localhost:18789"

# LOCAL_LANE: operator hardware (Docker, Xcode, a phone), true on both local
# profiles. CONTAINERIZED: the engines, Manager, localAI and OpenClaw come from
# the release images, not from native builds.
# A follower is built and measured with the run but never votes (R3,
# docs/QUORUM_CONTRACT.md). Rust and Go are voters (#839). Manager's
# TypeScript PE is the sole follower; this standalone runtime lane runs beside
# native engines only. FOLLOWERS is the parsed list; FOLLOWER stays the
# comma-separated form the provenance gate takes.
FOLLOWERS=()
# On --profile local, Manager's TypeScript PE (ts-1) is the required release
# follower (#842) unless the caller explicitly passed --follower or --no-follower.
if [ "$FOLLOWER_EXPLICIT" = false ] && [ "$PROFILE" = local ]; then
  FOLLOWER="ts"
fi
if [ -n "$FOLLOWER" ]; then
  if [ "$PROFILE" = local-containerized ]; then
    echo "error: --follower runs beside native engines (--profile local or hosted; this is $PROFILE)" >&2
    exit 2
  fi
  IFS=',' read -r -a FOLLOWERS <<< "$FOLLOWER"
fi
follower_repo() {  # follower_repo <name>: the repository a follower builds from
  case "$1" in
    ts) echo RealityEngine_Manager ;;
    *) return 1 ;;
  esac
}
for f in ${FOLLOWERS[@]+"${FOLLOWERS[@]}"}; do
  if is_voting_runtime "$f"; then
    echo "error: $f is a voter (docs/QUORUM_CONTRACT.md section 1), not a follower; it is in --engines" >&2; exit 2
  fi
  repo="$(follower_repo "$f")" || { echo "error: no follower runtime is named '$f'" >&2; exit 2; }
  [[ " ${REPOS[*]} " == *" $repo "* ]] || REPOS+=("$repo")
done

LOCAL_LANE=false
CONTAINERIZED=false
case "$PROFILE" in
  local) LOCAL_LANE=true ;;
  local-containerized)
    LOCAL_LANE=true
    CONTAINERIZED=true
    # shellcheck source=scripts/lib/containerized-lane.sh
    . "$CI_DIR/scripts/lib/containerized-lane.sh" ;;
esac
if [ -n "$RELEASE_IMAGES_FILE" ] && [ "$CONTAINERIZED" = false ]; then
  echo "error: --images applies to --profile local-containerized only" >&2
  exit 2
fi

# The asset storage stack and Manager's workflow instantiation
# (localAssetStorageStack ROADMAP phase 11): on the local native lane when the
# repo is in the run and Docker is up. Resolved again at start, where the run's
# repos are known.
ASSETS_FLAG=""

# Any manifest in config/ is a corpus, not just the two that were hardcoded.
#
# config/arbiter-fixture-corpus.txt and config/standard-deployment-plus-ring-corpus.txt
# were merged and then referenced by nothing — no script, workflow or doc in this
# repo could select them, because this case statement rejected every name but
# two. startUniverse.sh has taken --machine-corpus-manifest=PATH all along; the
# harness simply never passed it. See jateeter/RealityEngine_CI#123.
MACHINE_CORPUS_MANIFEST=""
case "$MACHINE_CORPUS" in
  full) ;;
  standard-deployment)
    MACHINE_CORPUS_MANIFEST="$CI_DIR/config/standard-deployment-corpus.txt" ;;
  *)
    MACHINE_CORPUS_MANIFEST="$CI_DIR/config/$MACHINE_CORPUS-corpus.txt"
    if [ ! -f "$MACHINE_CORPUS_MANIFEST" ]; then
      echo "Unsupported --machine-corpus: $MACHINE_CORPUS" >&2
      echo "Expected 'full', or a manifest at config/<name>-corpus.txt. Available:" >&2
      for _m in "$CI_DIR"/config/*-corpus.txt; do
        [ -f "$_m" ] || continue
        _n="$(basename "$_m")"; _n="${_n%-corpus.txt}"
        printf '  %s (%s machines)\n' "$_n" \
          "$(grep -cvE '^\s*(#|$)' "$_m" 2>/dev/null || echo '?')" >&2
      done
      exit 2
    fi
    # Materialisation is what --machine-corpus=standard-deployment triggers in
    # startUniverse.sh, so any manifest-backed corpus rides the same path.
    # The extension manifest's candidates are composed from their packages at
    # boot (startUniverse.sh, for the committed extension-corpus.txt path), so
    # machine-factory work in progress boots as it stands.
    MACHINE_CORPUS_BOOT="standard-deployment" ;;
esac
MACHINE_CORPUS_BOOT="${MACHINE_CORPUS_BOOT:-$MACHINE_CORPUS}"

RUN_DIR="$HISTORY_DIR/runs/$RUN_ID"
RE_OWNED_STACK_ROOTS="$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$HISTORY_DIR/runs")${RE_OWNED_STACK_ROOTS:+:$RE_OWNED_STACK_ROOTS}"
export RE_OWNED_STACK_ROOTS
LOG_DIR="$RUN_DIR/logs"
REPORT_DIR="$RUN_DIR/reports"
WORKTREE_DIR="$RUN_DIR/worktrees"
WORKTREE_BRANCH="$BRANCH_NAME-$RUN_ID"

# localAIStack's Qdrant is a named Docker volume (localAIStack#149), and every
# checkout of that repo is the compose project `localaistack`, this run's
# worktree included. A fixed name would be one store shared by the developer
# checkout and every run; this run gets its own, removed with the run
# (prune_run_history), so each run starts from an empty store as it did when
# the store was a directory in the run's worktree.
localai_qdrant_volume() { printf 'localaistack-qdrant-%s' "$(printf '%s' "$1" | tr -c 'A-Za-z0-9_.-' '-')"; }
export LOCALAI_QDRANT_VOLUME
LOCALAI_QDRANT_VOLUME="$(localai_qdrant_volume "$RUN_ID")"

log() { printf '%s\n' "$*"; }
step() { printf '\n== %s ==\n' "$*"; }

# A command as the run log and the manifest show it: every NAME=value argument
# whose name says it is a secret (TOKEN, SECRET, PASSWORD, PASSWD, API_KEY) has
# its value replaced, so `env HEALTHKIT_BRIDGE_TOKEN=… cmd` never prints the
# token. Only the echo changes; the command still runs with the real value.
redact_cmd() {
  local arg out="" sep="" re='^([A-Za-z_][A-Za-z0-9_]*(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY)[A-Za-z0-9_]*)=.+$'
  for arg in "$@"; do
    if [[ "$arg" =~ $re ]]; then
      arg="${BASH_REMATCH[1]}=<redacted>"
    fi
    out="$out$sep$arg"
    sep=" "
  done
  printf '%s' "$out"
}

repo_path() {
  printf '%s/%s\n' "$WS" "$1"
}

worktree_path() {
  printf '%s/%s\n' "$WORKTREE_DIR" "$1"
}

# A member repo can legitimately be absent. The hosted lane checks out only the
# repos its runner can use, so PIM and the HealthKit bridge are not there at
# all, and create_worktrees skips them. Any stage bound to an absent member has
# to skip with a recorded reason: running it anyway fails on `cd` into a
# worktree that was never created, which reports the lane's own composition as
# a regression in the code under test.
repo_present() {
  [ -d "$(repo_path "$1")/.git" ]
}

# Every command's output goes to a log file, so a failure otherwise surfaces as
# a bare exit code with the explanation sitting in a file nobody can reach —
# on CI the run directory is discarded when the job ends. Print the tail.
dump_log_tail() {
  local label="$1" status="$2" log_file="$3"
  echo "" >&2
  echo "--- $label failed (exit $status) — last 80 lines of $log_file ---" >&2
  tail -n 80 "$log_file" >&2 2>/dev/null || echo "(no log file)" >&2
  echo "--- end $label ---" >&2
}

run_cmd() {
  local label="$1"; shift
  local log_file="$LOG_DIR/${label//[^A-Za-z0-9_.-]/_}.log"
  local status=0
  log "+ $(redact_cmd "$@")"
  if [ "$EXECUTE" = false ]; then
    return 0
  fi
  "$@" > "$log_file" 2>&1 || status=$?
  [ "$status" -eq 0 ] || dump_log_tail "$label" "$status" "$log_file"
  return "$status"
}

record_repo_provenance() {
  local repo="$1"
  [ -f "$RUN_DIR/manifest.json" ] || return 0
  python3 - "$RUN_DIR/manifest.json" "$repo" "$(repo_path "$repo")" "$(repo_root "$repo")" "$COLD_START" "$WORKTREE_BRANCH" <<'PYEOF'
import json
import subprocess
import sys
from pathlib import Path

manifest_path, repo, source_path, active_path, cold_start, worktree_branch = sys.argv[1:]

def git(path: str, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", path, *args],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return ""

manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
repos = manifest.setdefault("repos", [])
entry = next((item for item in repos if item.get("name") == repo), None)
if entry is None:
    entry = {"name": repo, "commands": []}
    repos.append(entry)

source = Path(source_path)
active = Path(active_path)
entry.update(
    {
        "sourcePath": source_path,
        "activePath": active_path,
        "coldStart": cold_start == "true",
        "worktreeBranch": worktree_branch,
        "exists": (source / ".git").exists(),
        "remoteUrl": git(source_path, "config", "--get", "remote.origin.url") if source.exists() else "",
        "originMainSha": git(source_path, "rev-parse", "origin/main") if source.exists() else "",
        "sourceHeadSha": git(source_path, "rev-parse", "HEAD") if source.exists() else "",
        "worktreeSha": git(active_path, "rev-parse", "HEAD") if active.exists() else "",
    }
)
Path(manifest_path).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
}

record_command_result() {
  local repo="$1"
  local phase="$2"
  local label="$3"
  local command="$4"
  local status="$5"
  local log_rel="$6"
  [ -f "$RUN_DIR/manifest.json" ] || return 0
  python3 - "$RUN_DIR/manifest.json" "$repo" "$phase" "$label" "$command" "$status" "$log_rel" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" <<'PYEOF'
import json
import sys
from pathlib import Path

manifest_path, repo, phase, label, command, status, log_rel, finished_at = sys.argv[1:]
manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
repos = manifest.setdefault("repos", [])
entry = next((item for item in repos if item.get("name") == repo), None)
if entry is None:
    entry = {"name": repo, "commands": []}
    repos.append(entry)

commands = entry.setdefault("commands", [])
commands.append(
    {
        "phase": phase,
        "label": label,
        "command": command,
        "status": "passed" if status == "0" else "failed",
        "exitCode": int(status),
        "log": log_rel,
        "finishedAt": finished_at,
    }
)
if phase == "build":
    entry["buildStatus"] = "failed" if status != "0" else entry.get("buildStatus", "passed")

Path(manifest_path).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
}

run_repo_cmd() {
  local repo="$1"; shift
  local phase="$1"; shift
  local label="$1"; shift
  local log_rel="logs/${label//[^A-Za-z0-9_.-]/_}.log"
  local log_file="$RUN_DIR/$log_rel"
  local status
  log "+ $(redact_cmd "$@")"
  if [ "$EXECUTE" = false ]; then
    return 0
  fi
  set +e
  # Node comes from nvm, not from whatever a login shell happens to resolve.
  # `bash -lc` picks up /etc/profile and path_helper on macOS, which floats
  # system paths ahead of any version manager — so the harness activates the
  # version it needs inside the shell rather than inspecting what it was
  # handed. The hosted lane does the same thing with actions/setup-node.
  if [ "$1" = "bash" ] && [ "$2" = "-lc" ]; then
    "$1" "$2" "$NODE_ACTIVATE$3" > "$log_file" 2>&1
  else
    "$@" > "$log_file" 2>&1
  fi
  status=$?
  set -e
  record_command_result "$repo" "$phase" "$label" "$(redact_cmd "$@")" "$status" "$log_rel"
  [ "$status" -eq 0 ] || dump_log_tail "$label" "$status" "$log_file"
  return "$status"
}

# The host services (Ollama, OpenClaw, the Node OpenClaw runs on) as the run saw
# them, for the manifest. It runs under NODE_ACTIVATE like every other step that
# needs the pinned Node: the harness's own shell has the terminal's PATH, which
# does not have an nvm-installed `openclaw`, so the first version of this recorded
# OpenClaw as "missing" in a run in which it passed (RealityEngine_CI#592).
host_services_manifest_json() {
  REALITYENGINE_DIR="$RUN_DIR/host" bash -c "${NODE_ACTIVATE}"'exec "$0" host-check --json' \
    "$CI_DIR/release/realityengine" 2>/dev/null || true
}

record_manifest() {
  mkdir -p "$RUN_DIR"
  python3 - "$RUN_DIR/manifest.json" "$RUN_ID" "$BRANCH_NAME" "$WORKTREE_BRANCH" "$ENGINES_SPEC" \
    "$PROFILE" "$LOCAL_AI" "$MACHINE_CORPUS" "$OPENCLAW_FLAG" \
    "$BUILD" "$START" "$LIVE_TESTS" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    "$(host_services_manifest_json)" <<'PYEOF'
import json
import sys
from pathlib import Path

(path, run_id, branch, worktree_branch, engines,
 profile, local_ai, machine_corpus, openclaw_flag,
 build, start, live_tests, started_at, host_json) = sys.argv[1:]
try:
    host_services = json.loads(host_json)
except ValueError:
    host_services = {"error": "host-check produced no JSON"}
payload = {
    # The model runtime this run used: a result names the Ollama / OpenClaw /
    # Node it ran on (RealityEngine_CI#592). `lookups_skipped` true means the
    # current-release comparison could not be made, not that it passed.
    "hostServices": host_services,
    "runId": run_id,
    # When the run began and which phases it ran. Retention and the comparison
    # baseline order runs by time and protect the newest run that ran the live
    # stages (scripts/lib/run_history.py); a run id says neither.
    "startedAt": started_at,
    "phases": {
        "build": build == "true",
        "start": start == "true",
        "liveTests": live_tests == "true",
    },
    "branch": branch,
    "worktreeBranch": worktree_branch,
    "engineSpec": engines,
    # The lane is part of the evidence. A hosted run and a local run are not
    # interchangeable certifications, and a reader of this artifact should not
    # have to infer which one produced it.
    "profile": profile,
    "coverage": {
        "localAI": local_ai == "true",
        "openclaw": openclaw_flag == "--openclaw",
        "machineCorpus": machine_corpus,
    },
    "status": "planned",
    "repos": [],
    "artifacts": {
        "logs": "logs",
        "reports": "reports",
        "worktrees": "worktrees",
    },
}
Path(path).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
PYEOF
}

update_manifest_status() {
  local status="$1"
  [ -n "$RUN_DIR" ] || return 0
  [ -f "$RUN_DIR/manifest.json" ] || return 0
  python3 - "$RUN_DIR/manifest.json" "$status" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" <<'PYEOF'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
status = sys.argv[2]
timestamp = sys.argv[3]
payload = json.loads(path.read_text(encoding="utf-8"))
payload["status"] = status
payload["finishedAt"] = timestamp
path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
}

plan() {
  step "Regression Test Plan"
  log "run id:       $RUN_ID"
  log "profile:      $PROFILE"
  log "history dir:  $HISTORY_DIR"
  log "branch:       $BRANCH_NAME"
  log "run branch:   $WORKTREE_BRANCH"
  log "engines:      $ENGINES_SPEC"
  log "cold start:   $COLD_START"
  log "build:        $BUILD"
  log "start:        $START"
  log "live tests:   $LIVE_TESTS"
  log "openclaw:     $OPENCLAW_FLAG"
  log "local ai:     $LOCAL_AI"
  [ "$LOCAL_AI" = true ] && log "ollama model: ${OLLAMA_MODEL:-<engine default>}"
  log "corpus:       $MACHINE_CORPUS"
  log "followers:    ${FOLLOWER:-<none>} (non-voting; reports/follower-<name>/)"
  log "mqtt broker:  ${MQTT_BROKER_URL:-<not configured>}"
  log "lane tls:     ${RE_TLS:-off}"
  log "secrets home: $RE_SECRETS_DIR"
  log "mcp url:      $MCP_URL"
  log "swagger url:  $SWAGGER_URL"
  log "compare:      ${COMPARE_RUN:-<latest completed>}"
  log "archive:      ${ARCHIVE_DIR:-<not configured>}"
  log ""
  log "repositories:"
  for repo in "${REPOS[@]}"; do
    log "  - $repo"
  done
  if [ "$EXECUTE" = false ]; then
    log ""
    log "Plan-only mode. Re-run with --execute to create worktrees and run tests."
  fi
}

prepare_history() {
  mkdir -p "$LOG_DIR" "$REPORT_DIR" "$WORKTREE_DIR"
  record_manifest
  for repo in "${REPOS[@]}"; do
    record_repo_provenance "$repo"
  done
  trap 'update_manifest_status failed' ERR
}

# ── Docker preflight (local lane) ───────────────────────────────────────────
# build_repos runs `docker compose build` for three stacks and start_universe
# needs the daemon for Loki, Qdrant and Redis. With the daemon down, both fail
# in a way that reads as a broken build rather than a host that was not ready —
# so the lane checks and starts it rather than discovering it 20 minutes in.
#
# Local-only. A hosted runner has a daemon by construction, and `open -a Docker`
# is meaningless there.
docker_ready() { docker info >/dev/null 2>&1; }

start_docker_daemon() {
  if docker_ready; then
    log "Docker daemon already running"
    return 0
  fi
  log "Docker daemon is down — starting it"
  case "$(uname -s)" in
    Darwin) open -a Docker >/dev/null 2>&1 || { log "ERROR: could not launch Docker Desktop"; return 1; } ;;
    Linux)  systemctl start docker >/dev/null 2>&1 || sudo systemctl start docker >/dev/null 2>&1 || {
              log "ERROR: could not start the docker service"; return 1; } ;;
    *)      log "ERROR: no way to start Docker on $(uname -s)"; return 1 ;;
  esac
  local waited=0 limit="${DOCKER_START_TIMEOUT:-120}"
  while [ "$waited" -lt "$limit" ]; do
    if docker_ready; then
      log "Docker daemon ready after ${waited}s"
      return 0
    fi
    sleep 3
    waited=$(( waited + 3 ))
  done
  log "ERROR: Docker daemon did not become ready within ${limit}s"
  return 1
}

# The ports this lane needs free. Derived from the same bases startUniverse.sh
# reads, including $CI_DIR/.env overrides — this host pins SCALA_PE_BASE=5100
# precisely because macOS AirPlay squats on 5000, so hardcoding the defaults
# here would check ports the run never uses and miss the ones it does.
#
# Under RE_FREE_PORTS=true the engines and the instance registry shim take free
# ports (startUniverse.sh --free-ports), so their template ports and 5999 are not
# the lane's. Checking them refused a free-port run over macOS AirPlay on 5000,
# Scala's template PE port, which the run would never have bound — the same
# defect startUniverse.sh had (#549). The fixed-port services are still checked.
lane_ports() {
  local cpp lsp scala rust go
  # shellcheck disable=SC1091
  [ -f "$CI_DIR/.env" ] && . "$CI_DIR/.env" >/dev/null 2>&1 || true
  if [ "${RE_FREE_PORTS:-false}" != "true" ]; then
    cpp="${CPP_PE_BASE:-5300}"; lsp="${LSP_PE_BASE:-5600}"; scala="${SCALA_PE_BASE:-5000}"
    rust="${RUST_PE_BASE:-5800}"; go="${GO_PE_BASE:-5850}"
    printf '%s\n' "$cpp" "$(( cpp + 1 ))" "$lsp" "$(( lsp + 1 ))" "$scala" "$(( scala + 1 ))" \
      "$rust" "$(( rust + 1 ))" "$go" "$(( go + 1 ))" 5999
  fi
  printf '%s\n' 3001 5173 4000 18789 8080 7331 8088
}

# The stacks this harness owns. Both the teardown and the port triage below
# work from this one list, so they cannot disagree about what "ours" means.
lane_stacks() {
  printf '%s\n' "$CI_DIR" "$WS/localAIStack" "$WS/localOpenClawStack" \
    "$WS/OpenCommons-Health---Personal-Information-Management"
}

# Who is actually listening on a port, in terms a reader can act on.
#
# This reported `ps -o comm=` of the listening pid, which for anything in Docker
# is `com.docker.backend` — true, and useless: it names Docker rather than the
# container, so the operator is told a port is busy and not what to stop.
port_holder() {
  local port="$1" pid name project root
  pid="$(lsof -ti ":$port" -sTCP:LISTEN 2>/dev/null | head -1)"
  [ -n "$pid" ] || { printf 'unknown'; return; }

  name="$(docker ps --filter "publish=$port" --format '{{.Names}}' 2>/dev/null | head -1)"
  if [ -n "$name" ]; then
    project="$(docker inspect "$name" --format '{{index .Config.Labels "com.docker.compose.project"}}' 2>/dev/null)"
    root="$(docker inspect "$name" --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' 2>/dev/null)"
    printf '%s' "$name"
    [ -n "$project" ] && printf ' project=%s' "$project"
    [ -n "$root" ] && printf ' root=%s' "$root"
    return
  fi
  printf '%s' "$(ps -o comm= -p "$pid" 2>/dev/null || echo "pid $pid")"
}

# The compose root a port's holder belongs to, empty when it is not a compose
# container. Used to decide whether the teardown below will reach it.
port_holder_root() {
  local name pid exe args cwd cand
  name="$(docker ps --filter "publish=$1" --format '{{.Names}}' 2>/dev/null | head -1)"
  if [ -n "$name" ]; then
    docker inspect "$name" --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' 2>/dev/null
    return 0
  fi

  # Native holder. Decide whether stopUniverse.sh reaches it.
  #
  # This returned empty for anything outside Docker, so every native process was
  # a foreign blocker — the engines, Manager, the instance registry server. The
  # ordinary case, an operator with a universe up, aborted the local lane with
  # "lane ports held by something this harness does not own", naming processes
  # stopUniverse.sh sweeps by design. The guard exists to protect what the
  # teardown cannot reach (#240); a native engine is not that.
  #
  # Three signals, because one does not identify all three kinds of holder:
  #
  #   exe   C++ and LSP run their own binaries from the workspace.
  #   argv  Scala runs /usr/bin/java with the jar path in its arguments, and
  #         the interpreter is a system path that says nothing about ownership.
  #   cwd   the instance registry server is `python -c` with an inline script:
  #         no workspace path in either its executable or its arguments, and
  #         its only identity is the directory it serves.
  pid="$(lsof -ti ":$1" -sTCP:LISTEN 2>/dev/null | head -1)"
  [ -n "$pid" ] || return 0

  # The native OpenClaw gateway (#592) is the host's openclaw under a
  # LaunchAgent: its executable, arguments and cwd (/) name no workspace path,
  # so none of the three signals below sees it. stopUniverse.sh --stop-docker
  # unloads it. Without this a native run that failed after starting the
  # gateway left :18789 held and every later run refused to start
  # (e2-native-rc3-20261025b).
  local gw_pid
  gw_pid="$(launchctl print "gui/$(id -u)/org.realityengine.openclaw-gateway" 2>/dev/null \
    | awk '$1 == "pid" && $2 == "=" { print $3; exit }')"
  if [ -n "$gw_pid" ] && [ "$gw_pid" = "$pid" ]; then
    printf '%s' "$WS/localOpenClawStack"; return 0
  fi

  cand=""
  exe="$(ps -o comm= -p "$pid" 2>/dev/null)"
  case "$exe" in "$WS"/*) cand="$exe" ;; esac

  if [ -z "$cand" ]; then
    args="$(ps -o args= -p "$pid" 2>/dev/null)"
    for tok in $args; do
      case "$tok" in "$WS"/*) cand="$tok"; break ;; esac
    done
  fi

  if [ -z "$cand" ]; then
    cwd="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
    case "$cwd" in
      "$WS"/*) cand="$cwd" ;;
      # The registry directory stopUniverse.sh owns, serving re-registry.json.
      /tmp/re-registry*|/private/tmp/re-registry*) printf '%s' "$WS/RealityEngine_CI"; return 0 ;;
    esac
  fi

  [ -n "$cand" ] || return 0

  # Longest lane-stack prefix wins so a nested path resolves to its stack;
  # otherwise fall back to the workspace repo the path sits in.
  local stack best=""
  while read -r stack; do
    case "$cand" in "$stack"/*) [ "${#stack}" -gt "${#best}" ] && best="$stack" ;; esac
  done < <(lane_stacks)
  if [ -z "$best" ]; then
    local rel="${cand#"$WS"/}"
    best="$WS/${rel%%/*}"
  fi
  printf '%s' "$best"
}


# Ports held by something this harness will not stop.
#
# Checked *before* the teardown, not only after. The teardown runs
# stopUniverse --stop-docker and four `docker compose down --rmi local`
# invocations; aborting after all of that leaves the operator with less running
# than they started with and no build, over a blocker the harness could have
# named at the outset. A stack we own is not a blocker — the teardown is about
# to stop it — so only foreign holders abort here.
foreign_port_blockers() {
  local port root stack owned blockers=()
  while read -r port; do
    [ -n "$port" ] || continue
    lsof -ti ":$port" -sTCP:LISTEN >/dev/null 2>&1 || continue
    root="$(port_holder_root "$port")"
    owned=false
    if [ -n "$root" ]; then
      while read -r stack; do
        [ "$root" = "$stack" ] && { owned=true; break; }
      done < <(lane_stacks)
      # A native holder under any lane repo is ours too: stopUniverse.sh sweeps
      # the engines, Manager and the instance registry server by port, and
      # --stop-docker composes down every stack. Ownership is "the teardown
      # reaches it", not "it is a compose project".
      case "$root" in "$WS"/*) owned=true ;; esac
    fi
    [ "$owned" = true ] || blockers+=("$port($(port_holder "$port"))")
  done < <(lane_ports)
  [ "${#blockers[@]}" -eq 0 ] || printf '%s\n' "${blockers[@]}"
}

# The hosted profile skips the Docker preflight, whose teardown is the local
# lane's way of stopping the previous universe. On a hosted runner there is
# none. On a host -- the local hosted lane, which stands in for a runner -- the
# previous run's engines are still up, and starting over them hands this run's
# instances the UUIDs those engines hold and deletes the instance registry that
# records them (#637). So the engines it lists come down first; the Docker
# stacks are left to startUniverse.sh, which replaces an earlier run's through
# RE_OWNED_STACK_ROOTS.
stop_previous_native_universe() {
  local live
  live="$(REGISTRY_FILE="$REGISTRY_FILE" bash -c 'source "$1/scripts/registry.sh"; registry_live_engines' _ "$CI_DIR" 2>/dev/null || true)"
  [ -n "$live" ] || return 0
  step "Stop the previous universe's engines"
  printf '%s\n' "$live" | while read -r line; do log "  running: $line"; done
  run_cmd "previous-universe-stop" bash -lc "cd '$CI_DIR' && ./stopUniverse.sh --engines-only --purge-klines" || {
    log "ERROR: the previous universe's engines did not all stop; see logs/previous-universe-stop.log"
    exit 1
  }
}

prepare_docker() {
  # Native build-only compiles artifacts; no runtime port or Docker teardown
  # is necessary. Preserve the existing release stack and system listeners.
  # Containerized builds still require the Docker daemon below.
  if [ "$BUILD" = true ] && [ "$START" = false ] && [ "$LIVE_TESTS" = false ] && [ "$CONTAINERIZED" = false ]; then
    log "Native build-only: runtime/Docker preflight not applicable; leaving services untouched."
    return 0
  fi
  if [ "$CONTAINERIZED" = true ]; then
    # Nothing of the operator's is stopped: the installer refuses a held port
    # (realityengine check_ports), naming it, before it starts anything.
    step "Docker preflight"
    start_docker_daemon || { log "The containerized lane cannot run without Docker."; exit 1; }
    return 0
  fi
  if [ "$PROFILE" != "local" ]; then
    stop_previous_native_universe
    return 0
  fi
  step "Docker preflight"
  start_docker_daemon || {
    log "The local lane cannot build or start anything without Docker."
    exit 1
  }

  # Refuse before destroying anything, not after.
  #
  # This check used to run only at the end, so a port held by something the
  # harness does not own aborted the run *after* stopUniverse --stop-docker and
  # four `docker compose down --rmi local` had already executed — the operator
  # lost localAIStack, OpenClaw, Grafana, Prometheus and Loki and got no build,
  # over a blocker that was identifiable before any of it (#240).
  local early_blockers
  early_blockers="$(foreign_port_blockers)"
  if [ -n "$early_blockers" ]; then
    log "ERROR: lane ports held by something this harness does not own:"
    printf '  %s\n' $early_blockers | while read -r line; do log "$line"; done
    log "Nothing has been torn down. Stop the above and re-run."
    write_skip_report "docker-preflight-ports.json" \
      "foreign holders, aborted before teardown: $(printf '%s ' $early_blockers)"
    exit 1
  fi

  # Teardown reuses stopUniverse.sh rather than reimplementing it: that path
  # already knows every stack to compose-down and every engine port to sweep,
  # including the guards that refuse to kill Docker's own proxy or the macOS
  # AirPlay listener. Non-fatal — there may be nothing to stop.
  run_cmd "docker-preflight-stop" bash -lc \
    "cd '$CI_DIR' && ./stopUniverse.sh --stop-docker --keep-ollama --purge-klines" || \
    log "stopUniverse returned non-zero (likely nothing was running) — continuing"

  # Drop the images this project built, so the run builds them again rather
  # than certifying a layer cached from an earlier commit. `--rmi local` is
  # scoped to images compose built without a custom tag, so unrelated images
  # on the host are untouched.
  local stack project projects
  while read -r stack; do
    [ -f "$stack/docker-compose.yml" ] || [ -f "$stack/compose.yml" ] || continue

    # Every compose project rooted at this stack, whatever it was named.
    #
    # `docker compose down` without -p addresses the project name compose
    # derives from the directory, and a stack started with an explicit -p is a
    # different project in the same directory. On 2026-09-03 the PIM stack was
    # running as `opencommons-health-pim-8080-13210` while compose would have
    # derived `opencommons-health---personal-information-management`: the
    # teardown reported success against a project holding nothing, and the run
    # then aborted on port 8080 held by the containers it had just declined to
    # stop (#240).
    #
    # The directory is the handle both sides already have — this loop iterates
    # over it and every compose container records it as
    # `com.docker.compose.project.working_dir` — so matching on it makes the
    # teardown and the port check agree by construction rather than by
    # coincidence of naming. Running two instances of one compose file on
    # different ports under separate -p names is legitimate and is exactly what
    # was happening; both are ours and both come down.
    projects="$(docker ps -aq --filter "label=com.docker.compose.project.working_dir=$stack" 2>/dev/null \
      | xargs -r docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' 2>/dev/null \
      | sort -u)"

    # MACHINES_DIR is the one variable the CI compose file requires outright
    # (`:?MACHINES_DIR must be set`) rather than defaulting. Compose interpolates
    # before it will enumerate what to remove, so without this the cleanup dies
    # on config parsing and that stack's images silently survive the run.
    if [ -n "$projects" ]; then
      while read -r project; do
        [ -n "$project" ] || continue
        run_cmd "docker-preflight-rmi-$(basename "$stack")-$project" bash -lc \
          "cd '$stack' && MACHINES_DIR='$WS/RealityEngine_Machines' docker compose -p '$project' down --rmi local --remove-orphans" || \
          log "image cleanup for $project at $(basename "$stack") returned non-zero — continuing"
      done <<< "$projects"
    else
      # Nothing running under this root. Still worth the default-named down:
      # it removes stopped containers and locally built images from a previous
      # run, which is what --rmi local is for.
      run_cmd "docker-preflight-rmi-$(basename "$stack")" bash -lc \
        "cd '$stack' && MACHINES_DIR='$WS/RealityEngine_Machines' docker compose down --rmi local --remove-orphans" || \
        log "image cleanup for $(basename "$stack") returned non-zero — continuing"
    fi
  done < <(lane_stacks)

  # Ports must be clear before start_universe, not discovered busy inside it.
  #
  # Anything surviving here is a teardown that did not do what it reported —
  # the foreign holders were already refused above — so the message says that
  # rather than telling the operator to go free a port.
  local port busy=()
  while read -r port; do
    [ -n "$port" ] || continue
    lsof -ti ":$port" -sTCP:LISTEN >/dev/null 2>&1 && busy+=("$port($(port_holder "$port"))")
  done < <(lane_ports)
  if [ "${#busy[@]}" -gt 0 ]; then
    log "ERROR: lane ports still held after teardown:"
    printf '  %s\n' "${busy[@]}" | while read -r line; do log "$line"; done
    log "These belong to a stack this harness tore down, so the teardown did not"
    log "reach them. Stop them by hand and re-run, and treat it as a preflight bug."
    write_skip_report "docker-preflight-ports.json" "ports still held after teardown: ${busy[*]}"
    exit 1
  fi
  log "Lane ports are clear"
}

# Keep the newest KEEP_RUNS run directories, this run included; remove the rest
# with their git worktrees and Regression-Test-* branches, so nothing dangles in
# any member repo. Runs after prepare_docker: the previous universe (started from
# an older run's worktrees) has been stopped, so nothing still mounts what is
# removed.
#
# "Newest" is by when a run ran, and the newest certifying run (completed, live
# stages run) is always kept: it is the comparison baseline and the release
# candidate. Both decisions are scripts/lib/run_history.py's. This sorted run ids
# by name, so on 2026-10-08 a build-only run kept pr544-1639 (10-05) and deleted
# main-1007 (10-07), the release candidate.
prune_run_history() {
  [ "$KEEP_RUNS" -gt 0 ] 2>/dev/null || { log "Run history: keeping all runs (--keep-runs 0)"; return 0; }
  local runs_dir="$HISTORY_DIR/runs"
  [ -d "$runs_dir" ] || return 0
  local -a doomed=()
  local r total
  total=$(find "$runs_dir" -mindepth 1 -maxdepth 1 -type d ! -name "$RUN_ID" | wc -l | tr -d ' ')
  # This run counts toward KEEP_RUNS even though its directory is being created now.
  while IFS= read -r r; do [ -n "$r" ] && doomed+=("$r"); done < <(
    python3 "$CI_DIR/scripts/lib/run_history.py" prune "$runs_dir" --keep "$KEEP_RUNS" --exclude "$RUN_ID")
  local removed=0
  for r in "${doomed[@]}"; do
    local dir="$runs_dir/$r" wt common repo br
    if [ -d "$dir/worktrees" ]; then
      for wt in "$dir"/worktrees/*/; do
        [ -d "$wt" ] || continue
        wt="$(cd "$wt" && pwd)"
        common="$(git -C "$wt" rev-parse --git-common-dir 2>/dev/null)" || continue
        repo="$(cd "$wt" && cd "$common/.." && pwd)"
        br="$(git -C "$wt" branch --show-current 2>/dev/null || true)"
        git -C "$repo" worktree remove --force "$wt" >/dev/null 2>&1 || true
        case "$br" in Regression-Test*) git -C "$repo" branch -D "$br" >/dev/null 2>&1 || true ;; esac
        git -C "$repo" worktree prune >/dev/null 2>&1 || true
      done
    fi
    local qv
    qv="$(localai_qdrant_volume "$r")"
    if docker volume inspect "$qv" >/dev/null 2>&1 && ! docker volume rm "$qv" >/dev/null 2>&1; then
      log "Run history: could not remove Docker volume $qv (still in use?)"
    fi
    if rm -rf "$dir" 2>/dev/null; then
      removed=$(( removed + 1 ))
    else
      log "Run history: could not fully remove $r (a mount may still hold part of it)"
    fi
  done
  log "Run history: kept $(( total - ${#doomed[@]} )) previous run(s) + this one; removed $removed (--keep-runs $KEEP_RUNS)"
}

create_worktrees() {
  [ "$COLD_START" = true ] || return 0
  step "Cold-start worktrees"
  for repo in "${REPOS[@]}"; do
    local source target
    source="$(repo_path "$repo")"
    target="$(worktree_path "$repo")"
    record_repo_provenance "$repo"
    if [ ! -d "$source/.git" ]; then
      # Recorded, not just logged: an absent member changes what this run
      # certifies, and that belongs in the artifacts next to every other skip.
      log "SKIP $repo: missing git repo at $source"
      write_skip_report "worktree-$repo-skipped.json" \
        "missing git repo at $source; member not checked out on this lane"
      continue
    fi
    run_repo_cmd "$repo" "provenance" "fetch-$repo" git -C "$source" fetch origin main
    run_repo_cmd "$repo" "provenance" "worktree-$repo" git -C "$source" worktree add -B "$WORKTREE_BRANCH" "$target" origin/main
    record_repo_provenance "$repo"
  done
}

repo_root() {
  local repo="$1"
  if [ "$COLD_START" = true ]; then
    worktree_path "$repo"
  else
    repo_path "$repo"
  fi
}

build_repos() {
  [ "$BUILD" = true ] || return 0
  # Some stages call scripts directly, rather than through bash -lc. Select
  # the pinned Node for the parent too, so those stages cannot inherit a
  # broken or older system/Homebrew Node while child login-shell builds pass.
  source "$CI_DIR/scripts/lib/node-env.sh"
  RE_NODE_VERSION="$NODE_VERSION" establish_node
  step "Full build"
  for repo in "${REPOS[@]}"; do
    record_repo_provenance "$repo"
  done
  run_repo_cmd "RealityEngine_CI" "build" "build-ci-npm-install" bash -lc "cd '$(repo_root RealityEngine_CI)' && npm ci"
  # The engine route table the MCP e2e asserts against is a view of the C++
  # runtime. It is regenerated here, where both repos are checked out at the
  # run's pinned SHAs, before the e2e reads it: a stale fixture is a stale
  # view and is repaired, not failed (ENGINEERING_CONTRACT). The generator logs
  # each route it changed. What fails is the disagreement that survives
  # regeneration — an MCP tool aimed at a path the freshly extracted table does
  # not serve — and the e2e below is what catches it. Failing on staleness
  # alone made the 2026-10-03 nightly red with nothing broken (#517).
  run_repo_cmd "RealityEngine_CI" "build" "build-ci-mcp-routes-regen" bash -lc \
    "cd '$(repo_root RealityEngine_CI)/mcp' && REALITY_ENGINE_CPP_DIR='$(repo_root RealityEngine_CPP)' node scripts/gen-engine-routes.mjs --require-source"
  run_repo_cmd "RealityEngine_CI" "build" "build-ci-mcp-test" bash -lc "cd '$(repo_root RealityEngine_CI)/mcp' && npm install && npm test"
  # The repaired table served the e2e above; its log keeps what changed. The
  # worktree goes back to the run's pinned SHA, because the release images are
  # built from committed source and build-release-images refuses a dirty tree:
  # left repaired, a stale fixture failed every local-containerized run.
  run_repo_cmd "RealityEngine_CI" "build" "build-ci-mcp-routes-restore" \
    git -C "$(repo_root RealityEngine_CI)" checkout -- mcp/test/fixtures/engine-routes.json
  if [ "$CONTAINERIZED" = true ]; then
    # The engines, Manager, localAI and OpenClaw run from the release images,
    # so the images are what this lane builds and checks; the native builds
    # belong to the local lane.
    containerized_build_images || { log "Release images failed; nothing to install."; exit 1; }
  else
  run_repo_cmd "RealityEngine_CPP" "build" "build-cpp" bash -lc "cd '$(repo_root RealityEngine_CPP)' && make all"
  # Rust and Go are voters (owner, 2026-12-09, #839), built on every native lane.
  run_repo_cmd "RealityEngine_Rust" "build" "build-rust" bash -lc \
    "cd '$(repo_root RealityEngine_Rust)' && cargo build --release --quiet"
  # The pinned Go (.go-version), never a fetched toolchain (#836).
  run_repo_cmd "RealityEngine_GO" "build" "build-go" bash -c \
    "source '$(repo_root RealityEngine_CI)/scripts/lib/go-toolchain.sh' && go_build_engines '$(repo_root RealityEngine_GO)'"
  # RealityEngine_LSP/quicklisp/ is untracked, so a cold-start worktree never
  # has it and `make build` dies with "Missing Quicklisp". The hosted lane only
  # worked because the *workflow* bootstrapped Quicklisp into $HOME before
  # invoking this script — a harness that only runs when its caller happens to
  # have prepared the environment is not a harness. Bootstrapping here makes
  # every lane self-sufficient. The script is idempotent, so this is a no-op
  # once $HOME/quicklisp exists.
  run_repo_cmd "RealityEngine_LSP" "build" "bootstrap-quicklisp" bash -lc \
    "cd '$(repo_root RealityEngine_LSP)' && bash scripts/bootstrap-quicklisp.sh --home"
  run_repo_cmd "RealityEngine_LSP" "build" "build-lsp" bash -lc "cd '$(repo_root RealityEngine_LSP)' && make build"
  # `sbt clean compile` produces classes, not the fat jars startUniverse
  # launches. Both engines are assembled here, matching how RealityEngine_CPP
  # is built above: the build stage builds what the run will launch, and the
  # provenance gate then verifies it before anything starts.
  #
  # Compiling only was invisible for as long as the gate never reached this
  # far. A local run also hides it, because RealityEngine_Scala/start.sh
  # rebuilds a missing or stale jar on the way up — so the harness relied on
  # the launcher to build artifacts the harness claimed to have built, and the
  # first cold-start run that got past the worktree check reported
  # `artifact missing — target/scala-2.13/reality-engine.jar` (#173).
  #
  # The perception engine is a separate sbt build with its own build.sbt and
  # project/, so it needs its own invocation — the root assembly does not
  # produce it.
  run_repo_cmd "RealityEngine_Scala" "build" "build-scala-re" bash -lc \
    "cd '$(repo_root RealityEngine_Scala)' && sbt clean assembly"
  run_repo_cmd "RealityEngine_Scala" "build" "build-scala-pe" bash -lc \
    "cd '$(repo_root RealityEngine_Scala)/perception-engine' && sbt clean assembly"
  fi
  # validate-corpus.sh prints "<check>: SKIPPED" and exits 0 when a tool or
  # input is missing. The wrapper supplies ajv and the QUDT vocabulary and
  # fails on any skip, so this stage passing means every corpus check ran. The
  # wrapper is part of the harness, so it runs from the harness's own checkout
  # ($CI_DIR), the same one as this script, not from the run's CI worktree.
  run_repo_cmd "RealityEngine_Machines" "build" "validate-machines" \
    bash "$CI_DIR/scripts/validate-machines-complete.sh" "$(repo_root RealityEngine_Machines)"
  # TypeScript is typechecked explicitly rather than relied on as a side effect
  # of bundling. Playwright transpiles specs without typechecking them, so
  # these suites had never been checked at all — adding this surfaced a derived
  # fixture type that resolved to `never`, silently unchecking every use of it.
  run_repo_cmd "RealityEngine_Machines" "build" "typecheck-machines" bash -lc "cd '$(repo_root RealityEngine_Machines)' && npm ci && npm run typecheck"
  run_repo_cmd "RealityEngine_CI" "build" "typecheck-ci" bash -lc "cd '$(repo_root RealityEngine_CI)' && npm run typecheck"
  for package_dir in \
    "visualizer/backend" \
    "visualizer/frontend" \
    "perception-engine/backend" \
    "perception-engine/frontend"; do
    if [ "$CONTAINERIZED" = true ]; then
      # Built in its image; the typecheck below still needs the dependencies.
      run_repo_cmd "RealityEngine_Manager" "build" "install-manager-${package_dir//\//-}" bash -lc \
        "cd '$(repo_root RealityEngine_Manager)/$package_dir' && npm ci"
    else
    run_repo_cmd "RealityEngine_Manager" "build" "build-manager-${package_dir//\//-}" bash -lc \
      "cd '$(repo_root RealityEngine_Manager)/$package_dir' && npm ci && npm run build"
    fi
    run_repo_cmd "RealityEngine_Manager" "build" "typecheck-manager-${package_dir//\//-}" bash -lc \
      "cd '$(repo_root RealityEngine_Manager)/$package_dir' && npm run typecheck"
  done
  # PIM joined the MVP at G4. It already had a typecheck script; nothing ran it
  # from here, because the harness did not know the repo existed. Typecheck is
  # cheap and needs only npm, so it is lane-independent in cost — but not in
  # availability. It runs wherever PIM is actually checked out, and records why
  # it did not where PIM is not.
  if repo_present "OpenCommons-Health---Personal-Information-Management"; then
    run_repo_cmd "OpenCommons-Health---Personal-Information-Management" "build" "typecheck-pim" bash -lc \
      "cd '$(repo_root OpenCommons-Health---Personal-Information-Management)' && npm ci && npm run typecheck"
  else
    write_skip_report "typecheck-pim-skipped.json" \
      "PIM is not checked out on this lane; nothing to typecheck"
    log "SKIP typecheck-pim — PIM not checked out"
  fi

  # ── Non-hosted members ────────────────────────────────────────────────────
  # PIM's images and the bridge's Swift package need Docker and Xcode. The
  # hosted lane has neither in a usable form, so these build on the local lane
  # and record why they did not on the hosted one. A build that quietly does
  # not happen is the same failure as a stage that quietly does not run.
  if [ "$LOCAL_LANE" = true ] && repo_present "OpenCommons-Health---Personal-Information-Management"; then
    # PIM's compose interpolates CSS_ACCOUNT_PASSWORD from .env, which is
    # gitignored and so absent from a cold-start worktree — the build fails
    # before a layer is read. Seed from .env.example, the same way this repo
    # seeds its own, and deliberately *not* from the operator's real .env:
    # copying that would pull live credentials into a run directory that gets
    # archived as a certification artifact.
    run_repo_cmd "OpenCommons-Health---Personal-Information-Management" "build" "prepare-pim-env" bash -lc \
      "cd '$(repo_root OpenCommons-Health---Personal-Information-Management)' && { [ -f .env ] || cp .env.example .env; }"
    run_repo_cmd "OpenCommons-Health---Personal-Information-Management" "build" "build-pim-compose" bash -lc \
      "cd '$(repo_root OpenCommons-Health---Personal-Information-Management)' && docker compose build"
  elif [ "$LOCAL_LANE" = true ]; then
    write_skip_report "build-pim-compose-skipped.json" \
      "PIM is not checked out on this lane; nothing to build"
    log "SKIP PIM image rebuild — PIM not checked out"
  else
    write_skip_report "build-pim-compose-skipped.json" \
      "PIM image rebuild needs Docker; hosted lane runs typecheck only"
    log "SKIP PIM image rebuild — hosted profile"
  fi
  if [ "$LOCAL_LANE" = true ] && repo_present "localHealthkitBridge"; then
    run_repo_cmd "localHealthkitBridge" "build" "build-healthkit-bridge" bash -lc \
      "cd '$(repo_root localHealthkitBridge)' && swift build"
    run_repo_cmd "localHealthkitBridge" "build" "test-healthkit-bridge" bash -lc \
      "cd '$(repo_root localHealthkitBridge)' && swift test"
  elif [ "$LOCAL_LANE" = true ]; then
    write_skip_report "build-healthkit-bridge-skipped.json" \
      "localHealthkitBridge is not checked out on this lane; nothing to build"
    log "SKIP HealthKit bridge build — bridge not checked out"
  else
    write_skip_report "build-healthkit-bridge-skipped.json" \
      "Swift/Xcode toolchain is macOS-only; hosted lane cannot build the bridge"
    log "SKIP HealthKit bridge build — hosted profile"
  fi
  # localAssetStorageStack (release-v0.0.2). The lifecycle API's tests need only
  # Node and its one dependency, undici (npm ci; localAssetStorageStack#58), so
  # they run wherever the repo is checked out. Its two images are
  # built directly, not through `docker compose build`: the compose file
  # requires every token in .env (`${VAR:?}`), and a build should neither need
  # credentials nor copy the operator's. dokieli builds from a pinned commit
  # with Yarn 4 and its own lockfile (localAssetStorageStack#5).
  if repo_present "localAssetStorageStack"; then
    run_repo_cmd "localAssetStorageStack" "build" "test-asset-lifecycle" bash -lc \
      "cd '$(repo_root localAssetStorageStack)/lifecycle' && npm ci && npm test"
  else
    write_skip_report "test-asset-lifecycle-skipped.json" \
      "localAssetStorageStack is not checked out on this lane; nothing to test"
    log "SKIP asset lifecycle tests — localAssetStorageStack not checked out"
  fi
  if [ "$LOCAL_LANE" = true ] && repo_present "localAssetStorageStack"; then
    run_repo_cmd "localAssetStorageStack" "build" "build-asset-storage-images" bash -lc \
      "cd '$(repo_root localAssetStorageStack)' && docker build -q -t re-regression/asset-lifecycle ./lifecycle && docker build -q -t re-regression/asset-dokieli ./dokieli"
  elif [ "$LOCAL_LANE" = true ]; then
    write_skip_report "build-asset-storage-images-skipped.json" \
      "localAssetStorageStack is not checked out on this lane; nothing to build"
    log "SKIP asset storage images — localAssetStorageStack not checked out"
  else
    write_skip_report "build-asset-storage-images-skipped.json" \
      "asset storage image builds need Docker; hosted lane runs the lifecycle tests only"
    log "SKIP asset storage images — hosted profile"
  fi
  # localLangChainStack (#847, A13/A14): test_check_deps uses only Python stdlib
  # and runs on both lanes; the container build (running check_deps --bom) and
  # full unittest suite run when Docker is available on the local lane.
  if repo_present "localLangChainStack"; then
    run_repo_cmd "localLangChainStack" "build" "test-langchain-deps" bash -lc \
      "cd '$(repo_root localLangChainStack)' && python3 -m unittest -v test_check_deps"
  else
    write_skip_report "test-langchain-deps-skipped.json" \
      "localLangChainStack is not checked out on this lane; nothing to test"
    log "SKIP LangChain dependency tests — localLangChainStack not checked out"
  fi
  if [ "$LOCAL_LANE" = true ] && repo_present "localLangChainStack"; then
    run_repo_cmd "localLangChainStack" "build" "build-langchain-image" bash -lc \
      "cd '$(repo_root localLangChainStack)' && docker build -q -t re-regression/langchain-agent ."
    run_repo_cmd "localLangChainStack" "build" "test-langchain-unit" bash -lc \
      "docker run --rm -e PYTHONPATH=/work -v '$(repo_root localLangChainStack):/work:ro' -v '$(repo_root RealityEngine_Machines):/RealityEngine_Machines:ro' -v '$(repo_root RealityEngine_CI)/conformance/a2a:/conformance_a2a:ro' -w /work --entrypoint python re-regression/langchain-agent -m unittest discover -s /work -p 'test_*.py' -v"
  elif [ "$LOCAL_LANE" = true ]; then
    write_skip_report "build-langchain-image-skipped.json" \
      "localLangChainStack is not checked out on this lane; nothing to build"
    log "SKIP LangChain image — localLangChainStack not checked out"
  else
    write_skip_report "build-langchain-image-skipped.json" \
      "LangChain image build needs Docker; hosted lane runs test_check_deps only"
    log "SKIP LangChain image — hosted profile"
  fi
  # Build only what this lane can actually start. The hosted profile *refuses*
  # --local-ai and --openclaw (see the profile block above), so building their
  # images buys no coverage — it only widens the blast radius. On 2026-08-15 a
  # dependabot base-image bump in localAIStack (python 3.11 -> 3.14, past the
  # ceiling unstructured==0.25.2 declares) failed this build and took the whole
  # scheduled run red before a single engine started. That break belongs to
  # localAIStack's own CI, which builds the same image on every push.
  if [ "$CONTAINERIZED" = true ]; then
    log "localAI and OpenClaw: built above as release images"
  elif [ "$LOCAL_AI" = true ]; then
    run_repo_cmd "localAIStack" "build" "build-localai-compose" bash -lc "cd '$(repo_root localAIStack)' && docker compose build"
  else
    write_skip_report "build-localai-compose-skipped.json" \
      "this lane does not run localAI; its image is built by localAIStack CI"
    log "SKIP localAI image build — lane does not run localAI"
  fi
  if [ "$CONTAINERIZED" = true ]; then
    :
  elif [ "$OPENCLAW_FLAG" != "--no-openclaw" ]; then
    run_repo_cmd "localOpenClawStack" "build" "build-openclaw-compose" bash -lc "cd '$(repo_root localOpenClawStack)' && docker compose build"
  else
    write_skip_report "build-openclaw-compose-skipped.json" \
      "this lane does not run OpenClaw; its image is built by localOpenClawStack CI"
    log "SKIP OpenClaw image build — lane does not run OpenClaw"
  fi
}

# With a broker configured but no mapping registry, the bridge starts and
# subscribes to nothing, so the MQTT stage waits out its full timeout for
# sensor sources that were never going to appear. Defaults to the run's own
# worktree copy of the registry rather than the checkout's, so the mappings
# are the ones this run is certifying. Runs after the worktrees exist.
resolve_mqtt_mappings() {
  [ -n "$MQTT_BROKER_URL" ] || return 0
  [ -z "$MQTT_MAPPINGS" ] || return 0
  local default_mappings
  default_mappings="$(repo_root RealityEngine_CPP)/config/mqtt-mappings.yuma.json"
  if [ -f "$default_mappings" ]; then
    MQTT_MAPPINGS="$default_mappings"
    log "mqtt mappings defaulted to $MQTT_MAPPINGS"
  else
    log "WARN: MQTT broker configured but no mapping registry at $default_mappings"
  fi
}

# startUniverse.sh dies without $CI_DIR/.env and four TLS artifacts under
# certs/. Both are gitignored, so a cold-start worktree — which is every
# regression run — never has them, and $CI_DIR is the worktree, not the
# checkout. This is why the full lane has never started a universe on any
# runner: it dies at ".env not found" before the first engine.
prepare_runtime_config() {
  [ "$START" = true ] || return 0
  # The installer writes the install's own .env, certs and secrets.
  [ "$CONTAINERIZED" = false ] || return 0
  step "Runtime config for the run worktree"
  local ci src_ci
  ci="$(repo_root RealityEngine_CI)"
  src_ci="$(repo_path RealityEngine_CI)"

  if [ "$EXECUTE" = false ]; then
    log "+ provision $ci/.env and $ci/certs/"
    return 0
  fi


  if [ -f "$ci/.env" ]; then
    log ".env already present"
  elif [ "$LOCAL_LANE" = true ] && [ -f "$src_ci/.env" ]; then
    # The operator's .env carries what the local stack actually needs — broker
    # URLs, gateway session keys. Seeding from .env.example instead would
    # certify a universe other than the one being certified.
    cp "$src_ci/.env" "$ci/.env"
    log ".env copied from $src_ci"
  else
    cp "$ci/.env.example" "$ci/.env"
    log ".env seeded from .env.example"
  fi

  # OpenClaw's gateway is fatal without .env and a real OPENCLAW_GATEWAY_TOKEN.
  # The file is gitignored, so a cold-start worktree never has it, and phase 5.5
  # kills a universe that came up whole — three engines, Manager, Prometheus and
  # localAIStack all healthy — for a config file nobody copied.
  #
  # Same reasoning as the CI .env above: on the local lane the operator's file is
  # what makes this the universe under test, and .env.example's placeholder token
  # would certify a gateway nobody runs.
  local ocs src_ocs
  ocs="$(repo_root localOpenClawStack)"
  src_ocs="$(repo_path localOpenClawStack)"
  if [ ! -d "$ocs" ]; then
    log "SKIP OpenClaw .env: worktree not present"
  elif [ -f "$ocs/.env" ]; then
    log "OpenClaw .env already present"
  elif [ "$LOCAL_LANE" = true ] && [ -f "$src_ocs/.env" ]; then
    cp "$src_ocs/.env" "$ocs/.env"
    log "OpenClaw .env copied from $src_ocs"
  elif [ -f "$ocs/.env.example" ]; then
    cp "$ocs/.env.example" "$ocs/.env"
    log "OpenClaw .env seeded from .env.example — gateway token is a placeholder"
  else
    log "WARNING: no OpenClaw .env or .env.example; startUniverse will fail at phase 5.5"
  fi

  local missing=false f
  for f in certs/server.crt certs/server.key certs/ca.crt certs/keystore.p12; do
    [ -f "$ci/$f" ] || missing=true
  done
  if [ "$missing" = true ]; then
    run_cmd "generate-dev-certs" bash -lc "cd '$ci' && bash certs/generate-dev-certs.sh"
  else
    log "dev certs already present"
  fi
}

start_universe() {
  [ "$START" = true ] || return 0

  # Optional label suffix. run_cmd names its log file after the label, so the
  # arbiter sweep's repeated boots would each overwrite start-universe.log
  # without one — and the boot log is where a rule-specific startup failure
  # would be visible. Declared here, before any use: an earlier change added
  # the `run_cmd "$label"` reference but not this line, and `set -u` turned
  # that into "line 940: label: unbound variable" — the hosted regression lane
  # died at the cold-start step (#202).
  local label="start-universe${1:+-$1}"

  if [ "$CONTAINERIZED" = true ]; then
    # Provenance is the image revision labels, checked in the build phase.
    containerized_start || { log "The release install failed; nothing to measure."; exit 1; }
    return 0
  fi

  # Fail here rather than after the universe is up. startUniverse.sh gates this
  # too, but by then the run has spent minutes on preflight and boot. It matters
  # most under --skip-build, where nothing in this lane has rebuilt anything and
  # whatever artifact is on disk is what gets certified.
  step "Verify engine build provenance"
  if [ "${RE_SKIP_PROVENANCE:-0}" = "1" ]; then
    log "RE_SKIP_PROVENANCE=1 — skipping (results will not distinguish build skew from engine defects)"
  else
    run_cmd "verify-build-provenance" bash -lc \
      "cd '$(repo_root RealityEngine_CI)' && python3 scripts/verify-build-provenance.py --repos cpp,scala,lsp,rust,go${FOLLOWER:+,$FOLLOWER} --lane $PROFILE" || {
      log "Engine build provenance failed. A parity result from this state attributes"
      log "build skew to the engines. Rebuild the flagged repos, or set RE_SKIP_PROVENANCE=1."
      exit 1
    }
  fi

  step "Cold-start standard multi-engine universe${1:+ ($1)}"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  # This argument list was hardcoded, so --machine-corpus and --no-local-ai
  # had no way to reach startUniverse.sh: every run took its defaults, which
  # are the full corpus and localAI on — exactly the two things the hosted
  # lane must never do.
  local args=()
  [ -n "$FRESH_FLAG" ] && args+=("$FRESH_FLAG")
  args+=(
    "--engines=$ENGINES_SPEC"
    "--machine-load=runtime"
    "--pe-source-bootstrap=auto"
    "--machine-corpus=$MACHINE_CORPUS_BOOT"
    "$OPENCLAW_FLAG"
    "--warn-only"
  )
  [ "$LOCAL_AI" = true ] || args+=("--no-local-ai")
  [ -n "$MACHINE_CORPUS_MANIFEST" ] && args+=("--machine-corpus-manifest=$MACHINE_CORPUS_MANIFEST")
  # The universe boots with NO MQTT broker, whatever the run's broker is. The
  # MQTT stage connects its own bridge (test-mqtt-yuma.sh POSTs /api/mqtt/enable
  # with the broker and mappings) and mutes it again (#307), so no stage needs a
  # broker at boot. Booting with one let a live broker's retained messages reach
  # the engines in the window before `mqtt_bridges mute`: on 2026-10-18, the
  # first night Yuma answered since early October, Scala ingested them before
  # the mute and C++ and LSP did not, which failed boot-source-declaration,
  # export-parity and trajectory-parity. A run whose broker did not answer
  # already booted this way, and those nights are the green ones.
  # The asset storage stack, its lifecycle on the instance registry, and
  # Manager's workflow instantiation, for the asset-workflow stage.
  if [ "$LOCAL_LANE" = true ] && [ "$CONTAINERIZED" = false ] && repo_present localAssetStorageStack \
      && docker info >/dev/null 2>&1; then
    ASSETS_FLAG="--assets"
    args+=("$ASSETS_FLAG")
  fi
  run_cmd "$label" bash -lc "cd '$ci' && ./startUniverse.sh ${args[*]}"
}

# Lane TLS (#668, #732). The stages run in this process after startUniverse.sh
# has returned, so they cannot see the harness trust it exported. Prepare the
# same lane PKI here, from the run worktree's library: lane_tls_init is
# idempotent and reuses startUniverse.sh's CA, and with RE_TLS=on it exports
# RE_HARNESS_TLS_CA/CERT/KEY, which re_tls.py hands every Python stage (no
# unverified fallback). With RE_TLS off it exports nothing and the stages run
# as before. The release lane brings its own CA (#729).
prepare_lane_tls() {
  [ "$START" = true ] || return 0
  [ "$CONTAINERIZED" = false ] || return 0
  local ci lib
  ci="$(repo_root RealityEngine_CI)"
  lib="$ci/scripts/lib/lane-tls.sh"
  if [ "$EXECUTE" = false ]; then
    log "+ lane TLS: lane_tls_init native (RE_TLS=${RE_TLS:-off})"
    return 0
  fi
  if [ ! -f "$lib" ]; then
    [ "${RE_TLS:-off}" = on ] && { log "RE_TLS=on but $lib is absent at this ref"; exit 1; }
    return 0
  fi
  step "Lane TLS (RE_TLS=${RE_TLS:-off})"
  LANE_TLS_PKI="$ci/scripts/lib/re_pki.py"
  # shellcheck source=lib/lane-tls.sh
  . "$lib"
  lane_tls_init native || { log "RE_TLS=on but the native lane PKI is unusable ($LANE_TLS_PKI)"; exit 1; }
  if lane_tls_enabled; then
    log "stages trust the lane CA $LANE_TLS_CA and present the harness certificate"
  fi
}

# Machine-set parity — a PRECONDITION of every parity result, not one of them.
#
# If the runtimes hold different machines, a trajectory or byte comparison is
# measuring stimulus rather than behaviour and reports the difference as an
# engine divergence. Scala once ran with six extra localai/* machines — 1344
# against cpp and lsp's 1338 — and every parity stage passed (#356,
# RealityEngine_Scala#114).
#
# Runs before the parity stages so a split is named before anything is compared
# against it, and needs only GET /api/machines per runtime: no PE, no reset, no
# seeded source. That independence is the reason it is a stage of its own — the
# same comparison inside regression-reset-contract.py cannot run when any PE is
# down, and on a live universe with one PE unreachable its loadParity is null,
# never computed.
# Export-shape parity — does every runtime emit the same machine document?
#
# GET /api/machines/:id/export is how a machine moves between engines, and
# POST /api/machines ingests whatever it is handed, so an export that does not
# match is an export that silently changes the machine. Every defect on this
# surface so far was found by hand-diffing: Scala#104 (4 missing event fields),
# LSP#104 (timestamp hardcoded to 0), and the four in #436 — one of which
# dropped outputMergeTransformation, so a machine came back with a different
# fold and a training variable was retuned without anyone asking.
#
# Runs beside machine-set parity: one GET per runtime per machine, no seeded
# source, no push. It does reset RE and PE on every runtime first, because an
# export is the running machine and the bridges drive the runtimes unequally
# before they are muted — 15 of 21 machines differed on run state alone on the
# hosted lane (#464). A reset neither registers nor pushes, so trajectory-parity
# below still starts from a universe nothing has driven.
run_export_parity() {
  step "Export-shape parity across runtimes"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  run_cmd "export-parity" python3 "$ci/scripts/regression-export-parity.py" \
    --registry "$REGISTRY_FILE" \
    --machines 24 \
    --out "$REPORT_DIR/export-parity.json"
}

run_machine_set_parity() {
  step "Machine-set parity across runtimes"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  run_cmd "machine-set-parity" python3 "$ci/scripts/regression-machine-set-parity.py" \
    --registry "$REGISTRY_FILE" \
    --out "$REPORT_DIR/machine-set-parity.json"
}

run_service_inventory() {
  step "Service inventory and readiness gates"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  local args=(
    "--registry" "$REGISTRY_FILE"
    "--engine-spec" "$ENGINES_SPEC"
    "--out" "$REPORT_DIR/service-inventory.json"
    "--manifest" "$RUN_DIR/manifest.json"
    "--mcp-url" "$MCP_URL"
    "--swagger-url" "$SWAGGER_URL"
    "--openclaw-url" "$OPENCLAW_HEALTH_URL"
  )
  [ "$OPENCLAW_FLAG" = "--openclaw" ] && args+=("--require-openclaw")
  # The release images do not include the OpenAPI Swagger UI (release/images.json).
  [ "$CONTAINERIZED" = false ] ||
    args+=("--no-swagger" "the release images do not include the OpenAPI Swagger UI")
  run_cmd "service-inventory" python3 "$ci/scripts/regression-service-inventory.py" "${args[@]}"
}

# The corpus the running engines actually loaded. Under
# --machine-corpus=standard-deployment, startUniverse.sh materialises the
# subset into MACHINE_CORPUS_WORK_DIR and boots from that; scanning the full
# worktree corpus instead would build parity events out of machines no running
# engine has ever seen.
active_machines_dir() {
  if [ "$MACHINE_CORPUS_BOOT" = "standard-deployment" ]; then
    printf '%s/machines\n' "$MACHINE_CORPUS_WORK_DIR"
  else
    printf '%s/machines\n' "$(repo_root RealityEngine_Machines)"
  fi
}

# The parity gate. ISRE/OSRE are the observation points the deployment's
# equivalence claim is made at, and regression-trajectory-parity.py is the one
# definition of what parity means — the corpus parity loop already reuses it as
# a module rather than restating the comparison.
#
# universal-vectors below is NOT this. It compares single-step responses and
# re-synchronises the engines between events, so two engines can agree at every
# step examined in isolation and still be on different trajectories (#148). It
# also diffs `step.perceptualSpace`, which every runtime flags as
# `perceptualSpaceIsDebugProjection: true` — a debug rendering, not state — and
# which nothing in the comparison strips. That is why it reports "no majority"
# on every event regardless of what the engines did. It stays for the contract
# checks it does perform; it is not the parity result.
# Mute or restore every MQTT bridge — RealityEngine_CI#307.
#
# Measurement stages need exclusivity, and a live bridge cannot provide it. The
# bridge pushes *on change*, the fixture values vary unpredictably, so pushes are
# unpredictable in both count and timing: waiting for the counters to settle
# narrows the window but never closes it, because the next change can arrive
# inside the stage that already checked.
#
# Muting after the fixtures have landed keeps what #304 wanted and drops what
# #307 suffered. The stamps are already ingested, so sensors stay contemporaneous;
# they simply stop moving. That is strictly better for parity than the previous
# behaviour: the later stages used to read sensors a live bridge was rewriting
# with random values, and now read the same frozen values on every engine
# instance, ageing out together rather than one at a time — which is the exact
# asymmetry that produced #304.
#
# Only muting lives here, deliberately. Disabling is a bare POST with no body;
# enabling requires the broker URL and the full mapping set, which
# scripts/test-mqtt-yuma.sh already resolves (file -> PE example -> inline
# default) and applies. A "restore" helper here would have to either duplicate
# that resolution or post an empty body and fail silently, so the stage that
# wants a live bridge enables it itself.
#
# A future mqtt-parity stage follows the same contract: enable via
# test-mqtt-yuma.sh (or its own enable call), measure, then `mqtt_bridges mute`
# before returning, so it is the only stage holding a live bridge while it runs
# and it hands exclusivity back on the way out.
mqtt_bridges() {
  local action="$1" endpoint verb
  case "$action" in
    mute) endpoint="/api/mqtt/disable"; verb="muted" ;;
    *)
      log "  mqtt_bridges: unsupported action '$action' (only 'mute'; enabling"
      log "                needs a broker and mappings — see run_mqtt_yuma)"
      return 0 ;;
  esac
  [ "$LIVE_TESTS" = true ] || return 0

  local touched=0 instance_id runtime pe_url code
  while IFS='|' read -r instance_id runtime pe_url; do
    [ -n "$instance_id" ] || continue
    # The lane's curl (RE_TLS=on: TLS 1.3, the lane CA, the harness
    # certificate). A bare curl failed every mute on the lane with 000, so the
    # bridges stayed live through every measurement stage (LSP#197).
    if declare -F lane_curl_get >/dev/null; then
      code="$(lane_curl_get "$pe_url$endpoint" -s -o /dev/null -w '%{http_code}' -X POST \
        -H 'Content-Type: application/json' -d '{}' --max-time 20 2>/dev/null)" || true
    else
      code="$(curl -s -o /dev/null -w '%{http_code}' -X POST \
        -H 'Content-Type: application/json' -d '{}' \
        --max-time 20 "$pe_url$endpoint" 2>/dev/null)" || true
    fi
    [ -n "$code" ] || code=000
    case "$code" in
      2*) touched=$((touched + 1)) ;;
      *)  log "  WARN $instance_id: POST $endpoint returned $code" ;;
    esac
  done < <(registry_instance_lines)

  [ "$touched" -gt 0 ] && log "  mqtt bridges $verb on $touched instance(s)"
  return 0
}

run_trajectory_parity() {
  step "ISRE/OSRE trajectory parity"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  # No seed region and no step count: the stimulus is the corpus's own. Machine
  # ingestion interns each machine's inputSequences as a test source over that
  # machine's region, and the stage arms them all and pushes — one push advances
  # every machine's sequence together. It walks the longest interned sequence.
  run_cmd "trajectory-parity" python3 "$ci/scripts/regression-trajectory-parity.py" \
    --registry "$REGISTRY_FILE" \
    --run-id "$RUN_ID" \
    --out "$RUN_DIR/responses/trajectory-parity"
}

# Escalation dispatch — the semantic_escalation_dispatches_total counter.
#
# Every PE exports it and no stage read it, and nothing in the corpus could move
# it until the regression corpus took the escalation trio (BSX118, CSX022,
# TFX047): a dispatch needs an escalation action AND an agentBinding, and
# FallDetection has no binding. So C++ and LSP declared the counter and never
# incremented it (RealityEngine_CPP#179, RealityEngine_LSP#175), which reads
# exactly like a corpus that never escalates.
#
# trajectory-parity's drive, imported: reset, arm the interned sources, push the
# longest sequence. The stage compares what that drive alone did to the counter
# and the dispatch ledger, per rag and per machine, across every runtime. It
# expects a non-zero RED only for a corpus that holds escalating machines.
run_escalation_dispatch() {
  step "Escalation dispatch parity across runtimes"
  local ci args=()
  ci="$(repo_root RealityEngine_CI)"
  case "$MACHINE_CORPUS" in regression|extension|full) args+=("--expect-escalation") ;; esac
  run_cmd "escalation-dispatch" python3 "$ci/scripts/regression-escalation-dispatch.py" \
    --registry "$REGISTRY_FILE" \
    --out "$REPORT_DIR/escalation-dispatch.json" \
    "${args[@]}"
}

run_arbiter_rule_sweep() {
  if [ -n "$ARBITER_SWEEP" ] && [ "$CONTAINERIZED" = true ]; then
    write_skip_report "arbiter-sweep-skipped.json" \
      "the sweep restarts a native universe per rule; the containerized lane does not"
    log "SKIP arbiter-sweep: native universe only"
    return 0
  fi
  step "Arbiter rule sweep — ISRE/OSRE parity under every declared rule"
  if [ -z "$ARBITER_SWEEP" ]; then
    write_skip_report "arbiter-sweep-skipped.json" \
      "not requested; pass --arbiter-sweep to compare ISRE/OSRE under every arbiter rule"
    log "SKIP arbiter-sweep: pass --arbiter-sweep (restarts the universe once per rule)"
    return 0
  fi

  local ci machines_repo source_registry
  ci="$(repo_root RealityEngine_CI)"
  machines_repo="$(repo_root RealityEngine_Machines)"
  source_registry="$machines_repo/domains/arbitration-registry.json"
  if [ ! -f "$source_registry" ]; then
    log "SKIP arbiter-sweep: no arbitration registry at $source_registry"
    write_skip_report "arbiter-sweep-skipped.json" "no arbitration registry at $source_registry"
    return 0
  fi

  # Why a restart per rule and not a loop inside one universe: every runtime
  # loads the arbitration registry once, at boot — reality_engine_server.cpp
  # :1261, Scala Main.scala:81, LSP reality-service.lisp:2834 — and none of
  # them exposes a reload. GET /api/arbitration is read-only. So forcing a rule
  # means setting ARBITRATION_REGISTRY and booting, which is what makes this
  # opt-in rather than part of every run.
  #
  # Both lanes boot standard-deployment, which is twelve machines and comes up
  # quickly. Against the full 1328-machine corpus the Scala RE can exceed the
  # default native health window while it is still loading — raise
  # NATIVE_HEALTH_ATTEMPTS before sweeping there, or every rule after the first
  # reports a boot failure that is really a timeout.
  local sweep_dir="$RUN_DIR/responses/arbiter-sweep"
  mkdir -p "$sweep_dir"
  local rules_csv="$ARBITER_SWEEP"
  local failed_rules=() rules=()
  local rule
  # IFS is scoped to the read alone. The body of this loop calls out to
  # startUniverse and python, and leaving IFS set to a comma across those is a
  # trap.
  IFS=',' read -r -a rules <<< "$rules_csv"
  for rule in "${rules[@]}"; do
    [ -n "$rule" ] || continue
    log ""
    log "  arbiter sweep: $rule"
    local variant="$sweep_dir/registry-$rule.json"
    if ! python3 "$ci/scripts/arbitration-registry-variant.py" \
        --source "$source_registry" --out "$variant" --rule "$rule"; then
      log "  arbiter sweep: could not generate a $rule registry"
      failed_rules+=("$rule(generate)")
      continue
    fi

    # Exported, not passed as a flag: startUniverse.sh spawns each engine and
    # the engines read ARBITRATION_REGISTRY from their own environment, so this
    # is the one channel that reaches all three identically.
    export ARBITRATION_REGISTRY="$variant"
    bash -lc "cd '$CI_DIR' && ./stopUniverse.sh --stop-docker --keep-ollama --purge-klines" >/dev/null 2>&1 || true
    if ! start_universe "arbiter-$rule"; then
      log "  arbiter sweep: universe did not come up under $rule"
      failed_rules+=("$rule(boot)")
      continue
    fi
    if ! python3 "$ci/scripts/regression-trajectory-parity.py" \
        --registry "$REGISTRY_FILE" \
        --run-id "$RUN_ID" \
        --arbiter-rule "$rule" \
        --out "$sweep_dir/$rule"; then
      failed_rules+=("$rule")
    fi
  done

  # Leave the universe on the corpus-declared registry so every later stage sees
  # the configuration it expects rather than whichever rule the sweep ended on.
  unset ARBITRATION_REGISTRY
  bash -lc "cd '$CI_DIR' && ./stopUniverse.sh --stop-docker --keep-ollama --purge-klines" >/dev/null 2>&1 || true
  start_universe "arbiter-baseline" || log "  arbiter sweep: baseline universe did not come back up"

  if [ ${#failed_rules[@]} -gt 0 ]; then
    log "FAIL arbiter-sweep: ISRE/OSRE parity failed under ${failed_rules[*]}"
    return 1
  fi
  log "PASS arbiter-sweep: ISRE/OSRE identical across runtimes under $rules_csv"
  return 0
}

# The registration the boot performed, observed before any stage resets. The
# reset-contract stage below cannot see it: it resets every PE in its own
# availability probe and runs after stages that reset and push, and a reset
# re-evaluates the activity rules, repairing exactly what this looks for. scala-1
# booted with 0 of 21 corpus test sources armed against 21 on cpp-1 and lsp-1,
# and every stage passed (#358).
run_boot_source_declaration() {
  step "Source declaration at boot (#163 point 6, #358)"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  run_cmd "boot-source-declaration" python3 "$ci/scripts/regression-reset-contract.py" \
    --registry "$REGISTRY_FILE" \
    --run-id "$RUN_ID" \
    --at-boot \
    --out "$RUN_DIR/responses/boot-source-declaration"
}

run_reset_contract() {
  step "Reset/source contract (#163, #166)"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  # --skip-trajectory: run_trajectory_parity above is the trajectory gate, and
  # this stage reuses the same comparison as a module. Running it twice on the
  # same boot measures nothing new and doubles the slowest phase.
  # The machine registry (#1139) is computed over the corpus the voters booted,
  # so a machine-count disagreement's failure line carries its count.
  local registry_corpus=(--registry-corpus "$(active_machines_dir)")
  if [ -d "$(repo_root localAIStack)/data/machines" ]; then
    registry_corpus+=(--registry-corpus "$(repo_root localAIStack)/data/machines")
  fi
  run_cmd "reset-contract" python3 "$ci/scripts/regression-reset-contract.py" \
    --registry "$REGISTRY_FILE" \
    --run-id "$RUN_ID" \
    --skip-trajectory \
    --machines-repo "$(repo_root RealityEngine_Machines)" \
    "${registry_corpus[@]}" \
    --out "$RUN_DIR/responses/reset-contract"
}

run_reset_trace_clean() {
  step "Reset clearAudit trace-clean contract (#1025)"
  local ci machines_repo
  ci="$(repo_root RealityEngine_CI)"
  machines_repo="$(repo_root RealityEngine_Machines)"
  run_cmd "reset-trace-clean" python3 "$ci/scripts/verify-reset-trace-clean.py" \
    --registry "$REGISTRY_FILE" \
    --machines-repo "$machines_repo" \
    --out "$RUN_DIR/responses/reset-trace-clean.json"
}

run_live_trace() {
  step "Live runtime-trace RDF & ROBOT validation (Machines#514)"
  if [ "$LOCAL_LANE" != true ]; then
    log "SKIP live-trace: requires local lane with ROBOT (reference_semantic_toolchain)"
    write_skip_report "live-trace-skipped.json" \
      "live-trace requires the local lane with ROBOT (reference_semantic_toolchain)"
    return 0
  fi
  if [ -z "${ROBOT_BIN:-}" ] && ! command -v robot >/dev/null 2>&1; then
    log "SKIP live-trace: ROBOT not on PATH and ROBOT_BIN unset (reference_semantic_toolchain required)"
    write_skip_report "live-trace-skipped.json" \
      "ROBOT not on PATH and ROBOT_BIN unset (reference_semantic_toolchain required)"
    return 0
  fi
  local ci machines_repo reg
  ci="$(repo_root RealityEngine_CI)"
  machines_repo="$(repo_root RealityEngine_Machines)"
  reg="${RE_REGISTRY_URL:-$(cat "$ci/.universe-registry-url" 2>/dev/null || true)}"
  if [ -z "$reg" ]; then
    log "live-trace: FAIL — no RE_REGISTRY_URL and no .universe-registry-url in $ci"
    return 1
  fi
  run_cmd "live-trace" env \
    RE_REGISTRY_URL="$reg" \
    REALITY_ENGINE_CI_DIR="$ci" \
    python3 "$ci/scripts/run-live-trace.py" \
      --machines-repo "$machines_repo" \
      --registry "$REGISTRY_FILE" \
      --registry-url "$reg" \
      --out "$REPORT_DIR/live-trace.json"
}

run_universal_vectors() {
  step "Universal input event vector parity"
  local ci machines
  ci="$(repo_root RealityEngine_CI)"
  machines="$(active_machines_dir)"
  run_cmd "universal-vectors" python3 "$ci/scripts/regression-universal-vectors.py" \
    --registry "$REGISTRY_FILE" \
    --machines "$machines" \
    --events 5 \
    --run-id "$RUN_ID" \
    --out "$RUN_DIR/responses/universal-vectors"
}

registry_instance_lines() {
  python3 - "$REGISTRY_FILE" <<'PYEOF'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except Exception as exc:
    raise SystemExit(f"could not read registry {path}: {exc}") from exc

for item in data.get("instances", []):
    instance_id = item.get("id") or item.get("runtime")
    runtime = item.get("runtime")
    pe_url = item.get("pe_url")
    status = item.get("status", "running")
    if runtime and pe_url and status == "running":
        print(f"{instance_id}|{runtime}|{pe_url}")
PYEOF
}

write_mqtt_skip_report() {
  local reason="$1"
  mkdir -p "$REPORT_DIR"
  python3 - "$REPORT_DIR/mqtt-yuma-skipped.json" "$reason" "$MQTT_BROKER_URL" <<'PYEOF'
import json
import sys
from pathlib import Path

path, reason, broker = sys.argv[1:]
Path(path).write_text(json.dumps({
    "status": "skipped",
    "reason": reason,
    "brokerUrl": broker,
}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
}

# mqtt_broker_reachable URL SECONDS — exit 0 when a TCP connect to the broker's
# host:port succeeds within SECONDS; otherwise print why and exit 1. A connect,
# not an MQTT handshake: it answers "is the broker there", which is all the
# skip decision needs, and the stage itself proves the protocol.
mqtt_broker_reachable() {
  python3 - "$1" "$2" <<'PYEOF'
import socket, sys, urllib.parse
url, timeout = sys.argv[1], float(sys.argv[2])
u = urllib.parse.urlparse(url if "://" in url else f"mqtt://{url}")
host = u.hostname
port = u.port or (8883 if u.scheme in ("mqtts", "ssl", "tls") else 1883)
if not host:
    print(f"no host in {url!r}")
    sys.exit(1)
try:
    socket.create_connection((host, port), timeout=timeout).close()
except Exception as exc:
    print(f"{host}:{port}: {exc.__class__.__name__}: {exc}" if str(exc) else f"{host}:{port}: {exc.__class__.__name__}")
    sys.exit(1)
PYEOF
}

# Test the broker if it is there; skip, with the reason, if it does not answer a
# TCP connect within 10s (owner decision 2026-10-03). Decided once, before the
# universe starts: an absent broker is not passed to the engines, so no bridge
# spends the run retrying it, and the MQTT stage reports the skip. Yuma is a
# third-party broker; its absence says nothing about the engines.
MQTT_SKIP_REASON=""
MQTT_PROBED_URL=""
probe_mqtt_broker() {
  [ -n "$MQTT_BROKER_URL" ] || return 0
  MQTT_PROBED_URL="$MQTT_BROKER_URL"
  local probe
  if probe="$(mqtt_broker_reachable "$MQTT_BROKER_URL" 10)"; then
    log "mqtt broker $MQTT_BROKER_URL reachable"
    return 0
  fi
  MQTT_SKIP_REASON="broker $MQTT_BROKER_URL not responding within 10s ($probe)"
  log "WARN: $MQTT_SKIP_REASON — booting without a broker; the MQTT stage will skip"
  MQTT_BROKER_URL=""
  MQTT_MAPPINGS=""
}

run_mqtt_yuma() {
  step "MQTT Yuma stream"
  # The broker was probed before the universe started (probe_mqtt_broker): one
  # that did not answer was never handed to the engines, and the stage skips
  # with the reason recorded then. Checked first — the probe cleared the URL.
  if [ -n "$MQTT_SKIP_REASON" ]; then
    log "SKIP MQTT: $MQTT_SKIP_REASON"
    MQTT_BROKER_URL="$MQTT_PROBED_URL" write_mqtt_skip_report "$MQTT_SKIP_REASON"
    return 0
  fi
  if [ -z "$MQTT_BROKER_URL" ]; then
    log "SKIP MQTT: opted out (--mqtt-broker-url none/off/skip)"
    write_mqtt_skip_report "opted out via --mqtt-broker-url none/off/skip"
    return 0
  fi
  local ci
  ci="$(repo_root RealityEngine_CI)"
  # No --skip-enable: measurement stages run with the bridges muted (#307), so
  # this stage enables the bridge it is about to test — test-mqtt-yuma.sh resolves
  # the mappings and POSTs /api/mqtt/enable itself. That also makes the enable
  # path covered rather than assumed to have succeeded at boot.
  local mqtt_args=(--broker-url "$MQTT_BROKER_URL")
  [ -n "$MQTT_MAPPINGS" ] && mqtt_args+=(--mappings "$MQTT_MAPPINGS")
  local found=false status=0
  # Every instance runs, and any that fails fails the stage (see run_openclaw).
  while IFS='|' read -r instance_id runtime pe_url; do
    [ -n "$instance_id" ] || continue
    found=true
    run_cmd "mqtt-yuma-$instance_id" bash "$ci/scripts/test-mqtt-yuma.sh" \
      --pe-url "$pe_url" \
      --report-json "$REPORT_DIR/mqtt-yuma-$instance_id.json" \
      "${mqtt_args[@]}" || status=1
  done < <(registry_instance_lines)

  # Hand exclusivity back to the stages that follow. Without this the bridge this
  # stage enabled would push into arbiter, engine-process-parity and the rest.
  mqtt_bridges mute
  [ "$found" = true ] || { log "SKIP MQTT: no running PE instances in registry"; write_mqtt_skip_report "no running PE instances in registry"; return 0; }
  return "$status"
}

run_mqtt_parity() {
  step "MQTT cross-engine parity (#317)"
  if [ -n "$MQTT_SKIP_REASON" ]; then
    log "SKIP mqtt-parity: $MQTT_SKIP_REASON"
    write_skip_report "mqtt-parity-skipped.json" "$MQTT_SKIP_REASON"
    return 0
  fi
  if [ -z "$MQTT_BROKER_URL" ]; then
    log "SKIP mqtt-parity: opted out (--mqtt-broker-url none/off/skip)"
    write_skip_report "mqtt-parity-skipped.json" "opted out via --mqtt-broker-url none/off/skip"
    return 0
  fi
  local ci
  ci="$(repo_root RealityEngine_CI)"
  # Guarantee bridges are muted before checking post-mute exclusivity and source parity.
  mqtt_bridges mute
  local rc=0
  run_cmd "mqtt-parity" python3 "$ci/scripts/verify-mqtt-parity.py" \
    --reports-dir "$REPORT_DIR" \
    --registry "$REGISTRY_FILE" \
    --check-live \
    --out "$REPORT_DIR/mqtt-parity.json" || rc=$?
  mqtt_bridges mute
  return "$rc"
}

# Arbiter conformance (ARBITER_CONTRACT.md 9). Runs only when the lane booted a
# corpus that actually contains contended cells: standard-deployment has zero,
# so on that corpus the stage would report success without exercising anything,
# which is precisely the gap #123 was filed about.
#
# standard-deployment-plus-ring was on this list and does not belong: it is the
# standard 12 plus RSRingLatchStageA/B, and the ring latches claim 16920-16924.
# The 9a fixture reads 16930 and 9b uses 16936-16942, cells that only
# ArbitrationWriterA/B, ArbitrationReader and ArbitrationProviderPeer/Target
# write — and those five machines exist only in arbiter-fixture (and full).
# Listing plus-ring here meant the stage ran against a corpus with no
# arbitration machines in it and reported the absence as an engine defect:
# "9a cell 16930 emitted no arbitration record". That is what the hosted cpp
# run was reporting, and it was the corpus selection, not the runtime.
#
# A corpus that cannot satisfy the fixture must skip and say so, not fail.
run_arbiter() {
  step "Arbiter conformance (9a machine/machine, 9b machine/provider)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # `regression` is here because it carries ArbitrationWriterA/B and the Reader
  # — two machines writing cells 16930-16931 that a third reads, which is the
  # only condition under which the arbiter runs. It became the lane default so
  # this stage would stop skipping: it had skipped on every regression run,
  # correctly, because standard-deployment has no contended cell (#274).
  case "$MACHINE_CORPUS" in
    arbiter-fixture|regression|extension|full) ;;
    *)
      write_skip_report "arbiter-skipped.json" \
        "corpus '$MACHINE_CORPUS' has no contended cells; run --machine-corpus=regression"
      log "SKIP arbiter: corpus '$MACHINE_CORPUS' contains no contended cells"
      return 0 ;;
  esac
  run_cmd "arbiter" python3 "$ci/scripts/regression-arbiter.py" \
    --registry "$REGISTRY_FILE" \
    --contributions "$ci/config/arbiter-contributions.json" \
    --machines "$(repo_root RealityEngine_Machines)" \
    --lane "$PROFILE" \
    --out "$REPORT_DIR/arbiter.json"
}

run_arbitration_retention() {
  step "Arbitration retention keyed by step, and the instance clock (#296)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # The 9a fixture is its stimulus, so it needs a corpus carrying the
  # ArbitrationWriterA/B pair, as the arbiter stage does.
  case "$MACHINE_CORPUS" in
    arbiter-fixture|regression|extension|full) ;;
    *)
      write_skip_report "arbitration-retention-skipped.json" \
        "corpus '$MACHINE_CORPUS' has no contended cells; run --machine-corpus=regression"
      log "SKIP arbitration-retention: corpus '$MACHINE_CORPUS' contains no contended cells"
      return 0 ;;
  esac
  run_cmd "arbitration-retention" python3 "$ci/scripts/regression-arbitration-retention.py" \
    --registry "$REGISTRY_FILE" \
    --out "$REPORT_DIR/arbitration-retention.json"
}

run_snapshots() {
  step "Runtime snapshots, $QUORUM_NAME (#287)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # Drives each RE with explicit vectors from its own reset, and resets every
  # voter when it ends, so it may sit anywhere after the stages that want an
  # untouched universe.
  # --corpus and --repo are for its Qdrant leg (#900): a fresh RE per runtime
  # on the run's own https Qdrant, when the lane has one; not evaluated otherwise.
  # The leg boots native REs from the run's worktrees. The containerized lane
  # builds images, not binaries, so there it gets no --repo and reports the leg
  # not evaluated (E1 e1go-20261224 failed on a missing
  # RealityEngine_CPP/bin/reality_engine_server).
  local repos=()
  if [ "$CONTAINERIZED" != true ]; then
    repos=(--repo "cpp=$(repo_root RealityEngine_CPP)" --repo "lsp=$(repo_root RealityEngine_LSP)"
           --repo "scala=$(repo_root RealityEngine_Scala)" --repo "rust=$(repo_root RealityEngine_Rust)"
           --repo "go=$(repo_root RealityEngine_GO)")
  fi
  run_cmd "snapshots" python3 "$ci/scripts/regression-snapshots.py" \
    --registry "$REGISTRY_FILE" \
    --corpus "$(active_machines_dir)" \
    "${repos[@]}" \
    --out "$REPORT_DIR/snapshots.json"
}

run_redeploy() {
  step "Re-deployment through the mutation Source, $QUORUM_NAME (#972)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # Re-deploys one corpus machine on every voter through its PE (a moved
  # threshold, then the original form), and resets every voter when it ends.
  # Not applicable on a corpus without B1's notification-cell allocation.
  run_cmd "redeploy" python3 "$ci/scripts/regression-redeploy.py" \
    --registry "$REGISTRY_FILE" \
    --corpus "$(active_machines_dir)" \
    --out "$REPORT_DIR/redeploy.json"
}

run_clock_causality() {
  step "The full Lamport clock, $QUORUM_NAME (#600)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # The marks live in the lane's clock directory; on the containerized lane,
  # in the install's engine-clock volume, read through a container mounting it.
  local marks=()
  if [ "$CONTAINERIZED" = true ]; then
    local project=""
    [ -f "$RUN_DIR/install/.env" ] && project="$(sed -n 's/^COMPOSE_PROJECT_NAME=//p' "$RUN_DIR/install/.env" | tail -1)"
    if [ -z "$project" ]; then
      write_skip_report "clock-causality-skipped.json" "the release install's compose project is unknown ($RUN_DIR/install/.env)"
      log "SKIP clock-causality: the release install's compose project is unknown"
      return 0
    fi
    marks=(--clock-volume "${project}_engine-clock")
  fi
  # localAI's fan-out, received + 1 on every engine (localAIStack#140).
  [ "$LOCAL_AI" = true ] && marks+=(--localai-url "$LOCAL_AI_URL")
  # After escalation-dispatch, whose drive leaves dispatch records in every
  # ledger: the completion's causedBy is checked against one of them.
  run_cmd "clock-causality" python3 "$ci/scripts/regression-clock-causality.py" \
    --registry "$REGISTRY_FILE" \
    --out "$REPORT_DIR/clock-causality.json" \
    "${marks[@]}"
}

run_sandbox() {
  step "Sandboxed replicas seeded from near-misses, $QUORUM_NAME (#605)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # After kline-boundaries, which leaves each voter's store holding abandoned
  # K-lines. Per voter: export its near-misses, boot a replica (a sandbox lane
  # UUID, its own state and registry), replay a spread of them, stop it, and
  # check the source's store and the instance registry are byte-identical.
  # TLS lane only; the script reports not-evaluable without it.
  case "$MACHINE_CORPUS" in
    regression|extension|full) ;;
    *)
      write_skip_report "sandbox-skipped.json" \
        "corpus '$MACHINE_CORPUS' is not a K-line corpus; run --machine-corpus=regression"
      log "SKIP sandbox: corpus '$MACHINE_CORPUS'"
      return 0 ;;
  esac
  # Its replicas are native engines booted from the run's worktrees, which the
  # containerized lane does not build. There the stage belongs to the release
  # CLI (realityengine sandbox up, #947); until then it is not run, with that
  # reason, never a pass.
  if [ "$CONTAINERIZED" = true ]; then
    write_skip_report "sandbox-skipped.json" \
      "the containerized lane builds no native replicas; the sandbox runs through realityengine sandbox up (#947)"
    log "SKIP sandbox: containerized lane (#947)"
    return 0
  fi
  run_cmd "sandbox" python3 "$ci/scripts/regression-sandbox.py" \
    --registry "$REGISTRY_FILE" \
    --corpus "$(active_machines_dir)" \
    --repo "cpp=$(repo_root RealityEngine_CPP)" \
    --repo "lsp=$(repo_root RealityEngine_LSP)" \
    --repo "scala=$(repo_root RealityEngine_Scala)" \
    --repo "rust=$(repo_root RealityEngine_Rust)" \
    --repo "go=$(repo_root RealityEngine_GO)" \
    --out "$REPORT_DIR/sandbox.json"
}

run_kline_boundaries() {
  step "K-lines, both halves, $QUORUM_NAME (#603)"
  local ci machines; ci="$(repo_root RealityEngine_CI)"; machines="$(repo_root RealityEngine_Machines)"
  # The boundaries are the corpus's, so it needs one with sequences longer than
  # a single event; the regression corpus has paths up to 6 events.
  case "$MACHINE_CORPUS" in
    regression|extension|full) ;;
    *)
      write_skip_report "kline-boundaries-skipped.json" \
        "corpus '$MACHINE_CORPUS' is not a K-line corpus; run --machine-corpus=regression"
      log "SKIP kline-boundaries: corpus '$MACHINE_CORPUS'"
      return 0 ;;
  esac
  # On the local-containerized lane the voters' stores are the install's
  # engine-klines volume, copied out for the restart leg (#1198); without a
  # native build of a runtime that leg reports it not evaluable (a skipped leg,
  # so the stage is partial, #1214), never passed.
  local volume_args=()
  if [ "$CONTAINERIZED" = true ]; then
    local project=""
    [ -f "$RUN_DIR/install/.env" ] && project="$(sed -n 's/^COMPOSE_PROJECT_NAME=//p' "$RUN_DIR/install/.env" | tail -1)"
    [ -n "$project" ] && volume_args=(--kline-volume "${project}_engine-klines")
  fi
  # Schemas from the run's Machines worktree, with its ajv, when it is installed.
  run_cmd "kline-boundaries" python3 "$ci/scripts/regression-kline-boundaries.py" \
    --registry "$REGISTRY_FILE" \
    --machines "$machines" \
    --corpus "$(active_machines_dir)" \
    --corpus "$(repo_root localAIStack)/data/machines" \
    --repo "cpp=$(repo_root RealityEngine_CPP)" \
    --repo "lsp=$(repo_root RealityEngine_LSP)" \
    --repo "scala=$(repo_root RealityEngine_Scala)" \
    --repo "rust=$(repo_root RealityEngine_Rust)" \
    --repo "go=$(repo_root RealityEngine_GO)" \
    ${volume_args[@]+"${volume_args[@]}"} \
    --out "$REPORT_DIR/kline-boundaries.json"
}

# The representative pick and the fold of a machine transition, compared field
# by field across runtimes (#678; owner ruling 2026-12-02: the pick walks
# sequences by id, then events by id). Each corpus machine's own input
# sequences through POST /api/machines/:id/process, from an engine reset.
run_machine_output_parity() {
  step "Machine transition pick and fold parity across runtimes (#678)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  run_cmd "machine-output-parity" python3 "$ci/scripts/regression-machine-output-parity.py" \
    --registry "$REGISTRY_FILE" \
    --corpus "$(active_machines_dir)" \
    --out "$REPORT_DIR/machine-output-parity.json"
}

run_engine_process_parity() {
  step "POST /api/engine/process parity across runtimes"
  local ci status=0; ci="$(repo_root RealityEngine_CI)"
  # Nothing compared this route until RealityEngine_CI#254 item 3, and that
  # absence is how two defects survived: Scala walked sequences instead of
  # machines, and C++ walked the server registry — whose copies carry
  # transitionsInhibited — so it returned 0 outputs where the other two returned
  # 167. A well-formed empty result is indistinguishable from a universe in
  # which nothing fired, which this corpus produces routinely. Only a comparison
  # finds it.
  #
  # --machines because the universal stimulus is built from the corpus's own
  # inputSequences rather than a fixture pinned here: the corpus states how it
  # expects to be driven, and a zero vector fires nothing, so gating on one
  # would assert that nothing happens.
  run_cmd "engine-process-parity" python3 "$ci/scripts/regression-engine-process-parity.py" \
    --registry "$REGISTRY_FILE" \
    --machines "$(repo_root RealityEngine_Machines)" \
    --out "$REPORT_DIR/engine-process-parity.json" || status=1

  # Configuration parity. /api/engine/config exists so configuration can be
  # compared, and until this stage nothing compared it — which is why
  # historyLimit sat at 256/250/1000 across the three runtimes with nothing
  # going red (RealityEngine_CI#271).
  #
  # It reads the declared control set out of SURFACE_SPEC rather than carrying a
  # copy, so it cannot pass a universe that agrees with the gate while
  # disagreeing with the specification.
  run_cmd "engine-config-parity" python3 "$ci/scripts/regression-engine-config-parity.py" \
    --registry "$REGISTRY_FILE" \
    --json "$REPORT_DIR/engine-config-parity.json" || status=1
  # Either failing fails the stage; see run_local_ai.
  return "$status"
}

run_mcp() {
  step "MCP open service"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  # Under RE_TLS=on the smoke presents the harness certificate (laneFetch).
  local lane_env=()
  [ "${RE_TLS:-off}" = on ] && lane_env=(RE_TLS_CERT="$RE_HARNESS_TLS_CERT" RE_TLS_KEY="$RE_HARNESS_TLS_KEY" RE_TLS_CA="$RE_HARNESS_TLS_CA")
  run_cmd "mcp-smoke" env ${lane_env[@]+"${lane_env[@]}"} node "$ci/scripts/regression-mcp-smoke.mjs" \
    --mcp-url "$MCP_URL" \
    --registry "$REGISTRY_FILE" \
    --manifest "$ci/mcp/manifest.json" \
    --profile "$ci/mcp/openai-mcp-profile.json" \
    --out "$REPORT_DIR/mcp-smoke.json"
}

# A stage that does not run must say so in a report, not just in the log. A
# silent skip is indistinguishable from coverage when someone reads the run
# afterwards — which is how four checks in this harness passed for months
# without checking anything.
write_skip_report() {
  local report="$1" reason="$2"
  mkdir -p "$REPORT_DIR"
  python3 - "$REPORT_DIR/$report" "$reason" <<'PYEOF'
import json
import sys
from pathlib import Path
Path(sys.argv[1]).write_text(
    json.dumps({"status": "skipped", "reason": sys.argv[2]}, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
PYEOF
}

# ── Local lane only ─────────────────────────────────────────────────────────
# The hosted profile refuses local AI, OpenClaw, the full corpus and the
# HealthKit bridge (see the profile block). The two stages below are what the
# local lane exists to exercise: without them, --profile local enables those
# surfaces and then tests nothing that the hosted lane does not already cover.

run_local_ai() {
  step "Local AI provider reachability and an agent turn"
  if [ "$LOCAL_AI" != true ]; then
    log "SKIP local AI: disabled on this profile"
    write_skip_report "local-ai-skipped.json" "local AI disabled (--profile $PROFILE)"
    return 0
  fi
  local ci status=0
  ci="$(repo_root RealityEngine_CI)"
  # Both checks run, and either failing fails the stage. A function returns its
  # last command's status, so the probe's failure was lost behind a passing
  # allow-list check: run e1-20261019c recorded local-ai passed while its
  # report said failed.
  # --agent-turn: one /graph/agent turn through a tool, written to every PE.
  # The provider checks alone passed while every agent turn that called a tool
  # failed (localAIStack#145).
  run_cmd "local-ai-probe" python3 "$ci/scripts/regression-local-ai.py" \
    --registry "$REGISTRY_FILE" \
    --localai-url "$LOCAL_AI_URL" \
    --agent-turn \
    --out "$REPORT_DIR/local-ai.json" || status=1
  # The curated invoke allow-list (INTEGRATION_ROADMAP §6 Q7) against what
  # localAIStack actually serves. An allowed operation it no longer serves
  # fails; a served route that is not allowed is policy, printed, not failed.
  run_cmd "localai-allowed-operations" python3 "$ci/scripts/check-localai-operations.py" \
    --config "$ci/config/integrations.example.json" \
    --base-url "$LOCAL_AI_URL" || status=1
  return "$status"
}

# localAIStack ships eight machine definitions of its own that the reality
# bridge registers into the RE at runtime, alongside the corpus. They write real
# positions in the universal vector, but they live outside RealityEngine_Machines
# so the corpus gates never saw them — a 14-machine boot corpus was observed
# loading as 24 (jateeter/localAIStack#38). A machine writing the vector that no
# schema validated is a contributor the arbitration registry cannot account for.
#
# Local lane only, because the hosted profile does not run localAIStack at all.
# The gate validates against the *canonical* schema using the canonical Ajv
# setup from RealityEngine_Machines rather than a second implementation that
# could drift from the corpus gate.
# The PE push response is how the Reality Engine's result travels back to the
# Perception Engine. It was unspecified, and all three runtimes emitted different
# key sets for an identical computation — which the universal-vector stage read
# as engine divergence and which produced two issues filed against the wrong
# runtimes. SURFACE_SPEC.md now fixes the shape; this asserts it on live engines.
#
# Runs on both lanes: it needs only a running PE/RE pair, and a contract that is
# only checked locally is a contract the hosted lane can break.
run_pe_step_contract() {
  step "PE push response shape (SURFACE_SPEC)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  run_cmd "pe-step-contract" python3 "$ci/scripts/regression-pe-step-contract.py" \
    --registry "$REGISTRY_FILE" \
    --machines "$(repo_root RealityEngine_Machines)/machines" \
    --out "$REPORT_DIR/pe-step-contract.json"
}

# The OpenClaw agents for the regression corpus must be current on every run
# (RealityEngine_CI#467 item 2). agents/ once sat five weeks behind the machine
# corpus with every gate green, and the analyst was handed pre-#154 actions.
# Derives the 18 regression agents in memory and compares them byte for byte
# with the committed specs; needs no live universe, so it runs on both lanes
# and under --build-only.
run_agent_corpus_current() {
  step "OpenClaw regression agents are current against the corpus"
  if ! repo_present localOpenClawStack; then
    log "SKIP agent corpus: localOpenClawStack not present"
    write_skip_report "agent-corpus-current-skipped.json" "localOpenClawStack repo absent"
    return 0
  fi
  local ocs machines
  ocs="$(repo_root localOpenClawStack)"
  machines="$(repo_root RealityEngine_Machines)"
  run_cmd "agent-corpus-current" env MACHINES_DIR="$machines/machines" \
    python3 "$ocs/machine-behaviors/materialize_agents.py" --check \
      --manifest "$(repo_root RealityEngine_CI)/config/regression-corpus.txt"
}

run_localai_machines() {
  step "localAI machine definitions against the canonical schema"
  if [ "$LOCAL_AI" != true ]; then
    log "SKIP localAI machine schema: local AI disabled on this profile"
    write_skip_report "localai-machines-skipped.json" \
      "local AI disabled (--profile $PROFILE)"
    return 0
  fi
  if ! repo_present localAIStack; then
    log "SKIP localAI machine schema: localAIStack not present"
    write_skip_report "localai-machines-skipped.json" "localAIStack repo absent"
    return 0
  fi
  local las machines
  las="$(repo_root localAIStack)"
  machines="$(repo_root RealityEngine_Machines)"
  run_cmd "localai-machine-schema" env MACHINES_DIR="$machines" \
    bash "$las/scripts/validate-machines.sh"
}

run_healthkit_bridge() {
  step "HealthKit bridge leg (physical iPhone)"
  if [ "$LOCAL_LANE" != true ]; then
    log "SKIP HealthKit bridge: hosted profile refuses the bridge"
    write_skip_report "healthkit-bridge-skipped.json" "hosted profile refuses the HealthKit bridge"
    return 0
  fi

  # The real HealthKitBridge app on a real iPhone, never the simulator (owner
  # decision 2026-10-06). The simulator leg proved an app that HealthKit itself
  # never feeds, and its fixed 30s wait raced a cold-booted simulator: main-1006
  # failed "saw 0" while the sensors landed a second later. With no iPhone
  # connected the stage records a skip with the reason; it does not fall back.
  #
  # The bridge is a repos-group member, so this drives the cold-start worktree
  # at the pinned commit rather than whatever the operator's checkout happens
  # to contain. Testing the working copy would certify something the manifest
  # does not pin.
  local bridge
  bridge="$(repo_root localHealthkitBridge)"
  if [ ! -x "$bridge/scripts/e2e_device.sh" ]; then
    log "SKIP HealthKit bridge: localHealthkitBridge worktree has no e2e_device.sh"
    write_skip_report "healthkit-bridge-skipped.json" "localHealthkitBridge worktree missing e2e_device.sh"
    return 0
  fi

  # Xcode is macOS-only. Report the reason rather than failing a lane that is
  # otherwise valid on Linux.
  local missing=""
  for tool in xcrun xcodegen jq; do
    command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
  done
  if [ -n "$missing" ]; then
    log "SKIP HealthKit bridge: missing toolchain —$missing"
    write_skip_report "healthkit-bridge-skipped.json" "missing toolchain:$missing"
    return 0
  fi

  # A paired iPhone whose tunnel is up. Locked is still "connected": the launch
  # then fails, and that failure is reported, since the stage asked for a phone.
  local devices iphone
  devices="$(mktemp)"
  xcrun devicectl list devices --json-output "$devices" >/dev/null 2>&1 || true
  iphone="$(jq -r '[.result.devices[]? | select(.hardwareProperties.deviceType == "iPhone"
    and .connectionProperties.tunnelState != "unavailable")][0].deviceProperties.name // empty' "$devices" 2>/dev/null)"
  rm -f "$devices"
  if [ -z "$iphone" ]; then
    log "SKIP HealthKit bridge: no connected iPhone (xcrun devicectl list devices); the simulator is not a substitute"
    write_skip_report "healthkit-bridge-skipped.json" \
      "no connected iPhone: pair one with Developer Mode on; the simulator is not used"
    return 0
  fi

  # Code signing needs the Apple Developer team. The environment wins, then the
  # operator's .env; nothing is assumed.
  local team="${DEVELOPMENT_TEAM:-}"
  if [ -z "$team" ] && [ -f "$CI_DIR/.env" ]; then
    team="$(sed -n 's/^DEVELOPMENT_TEAM=//p' "$CI_DIR/.env" | tail -1)"
  fi
  if [ -z "$team" ]; then
    log "SKIP HealthKit bridge: DEVELOPMENT_TEAM is not set (environment or $CI_DIR/.env); $iphone is connected"
    write_skip_report "healthkit-bridge-skipped.json" \
      "DEVELOPMENT_TEAM unset: set it in the environment or RealityEngine_CI/.env to sign for $iphone"
    return 0
  fi

  # The bridge posts to one PE. Any runtime satisfies the ingest contract —
  # RealityEngine_Machines/tests/integration/healthkit-ingest-contract.spec.ts
  # enforces that — so the first live instance is enough, and the contract
  # spec is what covers the other two. The instance registry publishes the
  # host's LAN address, which is what the phone needs.
  local pe_url=""
  while IFS='|' read -r instance_id runtime url; do
    [ -n "$instance_id" ] || continue
    pe_url="$url"
    break
  done < <(registry_instance_lines)

  if [ -z "$pe_url" ]; then
    log "SKIP HealthKit bridge: no running PE instances in registry"
    write_skip_report "healthkit-bridge-skipped.json" "no running PE instances in registry"
    return 0
  fi

  # HealthKit ingest auth is on by default: startUniverse generates a stable
  # token, persists it to config/.healthkit-bridge-token and hands it to the
  # PE. Launching the app without it gets a 401 the app reports as
  # "deliver failed unauthorized" and the script reports only as
  # "expected >=3 healthkit sensors, saw 0" — a real auth failure that reads
  # like the bridge never ran.
  #
  # The token file is the one the universe was started from: on a cold start
  # that is the run worktree's, generated fresh for the run, not $CI_DIR's.
  # Reading $CI_DIR sent a different token to every cold-start universe and
  # failed this stage exactly as described above (run 20260924T165353Z).
  local token="${HEALTHKIT_BRIDGE_TOKEN:-}"
  if [ -z "$token" ]; then
    # shellcheck source=lib/healthkit-token.sh
    source "$CI_DIR/scripts/lib/healthkit-token.sh"
    token="$(healthkit_token_read "$(repo_root RealityEngine_CI)")"
  fi
  if [ -z "$token" ]; then
    # --no-healthkit-token is a legitimate configuration; the PE then accepts
    # unauthenticated ingest. Say so rather than leaving the reason to be
    # inferred from a 401 three layers down.
    log "HealthKit bridge: no token configured — expecting the PE to accept unauthenticated ingest"
  fi

  # The release install (#808): the bridge is certified on it, with the
  # mirror from the phone. Its registry names its engines at localhost, while
  # publishing them on every interface with certificates for the Mac's LAN
  # address (its `host`), so the phone gets that address. The install has its
  # own bridge token, and PIM's device listener (PIM#91) for the mirror, with
  # PIM's loopback API as the owner's side. The phone trusts the release lane's
  # CA, which the install adopted (containerized_release_ca).
  local pim_env=() pim_token=""
  if [ "$CONTAINERIZED" = true ]; then
    local install="$RUN_DIR/install" lan port pim_port device_port
    lan="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("host", ""))' "$REGISTRY_FILE" 2>/dev/null)"
    case "$lan" in ""|127.*|localhost) lan="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)" ;; esac
    if [ -z "$lan" ]; then
      log "HealthKit bridge: the install publishes no LAN address and the Mac has none; the phone cannot reach it"
      return 1
    fi
    port="${pe_url##*:}"; port="${port%%/*}"
    pe_url="${pe_url%%://*}://$lan:$port"
    token="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("HEALTHKIT_BRIDGE_TOKEN", ""))' "$install/state/secrets.json" 2>/dev/null)"
    [ -n "$token" ] || { log "HealthKit bridge: the install has no HEALTHKIT_BRIDGE_TOKEN in state/secrets.json"; return 1; }
    pim_port="$(sed -n 's/^RE_PORT_PIM=//p' "$install/.env" | tail -1)"
    device_port="$(sed -n 's/^RE_PORT_PIM_DEVICE=//p' "$install/.env" | tail -1)"
    if [ "${RE_TLS:-on}" = on ] && [ -n "$device_port" ]; then
      pim_env=(PIM_BASE_URL="https://$lan:$device_port" PIM_OWNER_URL="https://localhost:${pim_port:-8090}")
      pim_token="$token"
      log "HealthKit bridge: the mirror from the phone through PIM's device listener at https://$lan:$device_port"
    else
      log "HealthKit bridge: the install has no PIM device listener (TLS off); PE ingest only"
    fi
  fi

  log "HealthKit bridge on $iphone against $pe_url"
  local rc=0
  (
    export HEALTHKIT_BRIDGE_TOKEN="$token"
    [ -n "$pim_token" ] && export PIM_TOKEN="$pim_token"
    run_cmd "healthkit-bridge-device" \
      env PE_BASE_URL="$pe_url" DEVELOPMENT_TEAM="$team" "${pim_env[@]}" \
      bash "$bridge/scripts/e2e_device.sh"
  ) || rc=$?
  if [ -n "$token" ] && [ -n "${LOG_DIR:-}" ] && [ -f "$LOG_DIR/healthkit-bridge-device.log" ] && \
     grep -Fq "$token" "$LOG_DIR/healthkit-bridge-device.log" 2>/dev/null; then
    log "HealthKit bridge: ERROR — bridge token leaked into $LOG_DIR/healthkit-bridge-device.log"
    return 1
  fi
  return "$rc"
}

# The asset workflow (localAssetStorageStack ROADMAP phase 11, RealityEngine_CI#715):
# the stack's smoke test, then the IFRS approval chain on every voting engine,
# compared N-of-N, with Manager running every step. Both scripts are the
# stack's own (scripts/smoke.js, scripts/chain-regression.js); this stage hands
# them the universe's addresses and the harness's lane trust.
run_frame_starter() {
  step "Frames started by the PEs in the document lifecycle, $QUORUM_NAME (#972)"
  local ci; ci="$(repo_root RealityEngine_CI)"
  # Each voter's PE as a self starter, then one oracle with two delegates,
  # against the lifecycle --assets started (its address and the starter keys
  # are in the secrets home). Not applicable without them. Every starter is
  # set back to off and every voter reset when it ends.
  # On the local-containerized lane the keys are the install's (re-init's
  # frame_starter_keys, #1198): its harness copy holds the lifecycle's address
  # on the Mac and every instance's key. Without it the stage reports
  # not-applicable, as before.
  local secrets_env=()
  if [ "$CONTAINERIZED" = true ]; then
    secrets_env=(env RE_SECRETS_DIR="$RUN_DIR/install/state/frame-starter/host")
  fi
  run_cmd "frame-starter" ${secrets_env[@]+"${secrets_env[@]}"} python3 "$ci/scripts/regression-frame-starter.py" \
    --registry "$REGISTRY_FILE" \
    --out "$REPORT_DIR/frame-starter.json"
}

run_asset_workflow() {
  step "Asset workflow: smoke, and the IFRS chain on three engines"
  if [ "$CONTAINERIZED" = true ]; then
    run_asset_workflow_install
    return
  fi
  if [ "$ASSETS_FLAG" != "--assets" ]; then
    log "SKIP asset-workflow: the asset storage stack was not started (hosted or containerized lane, no Docker, or the repo is absent)"
    write_skip_report "asset-workflow-skipped.json" "the asset storage stack was not started on this lane"
    return 0
  fi
  if [ "${RE_TLS:-off}" != on ]; then
    log "SKIP asset-workflow: RE_TLS is off, so the lifecycle's engine link is unwired"
    write_skip_report "asset-workflow-skipped.json" "RE_TLS off: the lifecycle cannot reach the engines (frame lanes, rule 7)"
    return 0
  fi
  local lass ci reg
  lass="$(repo_root localAssetStorageStack)"
  ci="$(repo_root RealityEngine_CI)"
  reg="$(cat "$ci/.universe-registry-url" 2>/dev/null || true)"
  [ -n "$reg" ] || { log "asset-workflow: no .universe-registry-url in $ci"; return 1; }
  run_cmd "asset-smoke" env NODE_EXTRA_CA_CERTS="$RE_HARNESS_TLS_CA" \
    node --dns-result-order=ipv4first "$lass/scripts/smoke.js" "$REPORT_DIR/asset-smoke.json"
  run_cmd "asset-chain" env NODE_EXTRA_CA_CERTS="$RE_HARNESS_TLS_CA" RE_REGISTRY_URL="$reg" \
    MANAGER_URL="https://localhost:3001" \
    node --dns-result-order=ipv4first "$lass/scripts/chain-regression.js" "$REPORT_DIR/asset-chain.json"
}

# ACS asks reviewed in the lifecycle (#1187, localAssetStorageStack#77): a
# mutating MCP call gets `ask`, a reviewer signed in with Solid-OIDC approves it
# in the lifecycle, and the retried call is admitted exactly once; other
# arguments and a second use are refused. The admitted call is one the tool's
# schema refuses, so the stage writes nothing. Native lane with the asset stack
# and lane TLS, as asset-workflow; the release lane asserts the wiring in
# test-release-init.sh.
run_acs_ask_review() {
  step "ACS ask: lifecycle review, approval and one admitted retry"
  if [ "$CONTAINERIZED" = true ] || [ "$ASSETS_FLAG" != "--assets" ] || [ "${RE_TLS:-off}" != on ]; then
    log "SKIP acs-ask-review: needs the native lane with the asset storage stack and RE_TLS=on"
    write_skip_report "acs-ask-review-skipped.json" "needs the native lane with the asset storage stack and RE_TLS=on"
    return 0
  fi
  local lass ci
  lass="$(repo_root localAssetStorageStack)"
  ci="$(repo_root RealityEngine_CI)"
  run_cmd "acs-ask-review" env NODE_EXTRA_CA_CERTS="$RE_HARNESS_TLS_CA" \
    RE_TLS_CERT="$RE_HARNESS_TLS_CERT" RE_TLS_KEY="$RE_HARNESS_TLS_KEY" RE_TLS_CA="$RE_HARNESS_TLS_CA" \
    node --dns-result-order=ipv4first "$ci/scripts/regression-acs-ask-review.mjs" \
    --mcp-url "$MCP_URL" --lass "$lass" --manager-url "https://localhost:3001" \
    --out "$REPORT_DIR/acs-ask-review.json"
}

# The same checks on the release install (E1): the stack is the install's own
# (assets-css and dokieli on their fixed ports, the lifecycle on
# RE_PORT_LIFECYCLE, Manager's instantiation on RE_PORT_MANAGER_API), and smoke's
# restart goes through the install's compose project (ASSETS_COMPOSE_DIR). The
# checks sign in as the install's people with its lifecycle tokens, from a
# secrets home made for this stage outside the run directory and removed after
# it; no token reaches a command line or the trace (#810).
run_asset_workflow_install() {
  local install="$RUN_DIR/install" lass home lport mport rc=0
  lass="$(repo_root localAssetStorageStack)"
  if [ -z "$lass" ] || [ ! -f "$lass/scripts/smoke.js" ]; then
    log "SKIP asset-workflow: localAssetStorageStack is not in this run"
    write_skip_report "asset-workflow-skipped.json" "localAssetStorageStack is not in this run (its checks drive the install's stack)"
    return 0
  fi
  if [ "${RE_TLS:-off}" != on ]; then
    log "SKIP asset-workflow: RE_TLS is off, so the install's lifecycle has no engine link"
    write_skip_report "asset-workflow-skipped.json" "RE_TLS off: the lifecycle cannot reach the engines (frame lanes, rule 7)"
    return 0
  fi
  lport="$(sed -n 's/^RE_PORT_LIFECYCLE=//p' "$install/.env" 2>/dev/null | tail -1)"
  mport="$(sed -n 's/^RE_PORT_MANAGER_API=//p' "$install/.env" 2>/dev/null | tail -1)"
  local -a envs=(env ASSETS_COMPOSE_DIR="$install" LIFECYCLE_URL="https://localhost:${lport:-13445}/"
    NODE_EXTRA_CA_CERTS="$RE_HARNESS_TLS_CA")
  if [ "$EXECUTE" = true ]; then
    # acs-voter-keys.json: the checks sign each frame's 5-of-5 entry vote with
    # the keys the install's lifecycle verifies (localAssetStorageStack#76, #1175).
    [ -f "$install/assets/.secrets/accounts.json" ] && [ -f "$install/state/secrets.json" ] \
      && [ -f "$install/assets/.secrets/acs-voter-keys.json" ] || {
      log "asset-workflow: the install has no asset storage accounts, lifecycle tokens or ACS voter keys ($install)"; return 1; }
    home="$(mktemp -d)" || return 1
    if ! (umask 077 && mkdir "$home/localAssetStorageStack" \
        && cp "$install/assets/.secrets/accounts.json" "$home/localAssetStorageStack/accounts.json" \
        && cp "$install/assets/.secrets/acs-voter-keys.json" "$home/localAssetStorageStack/acs-voter-keys.json" \
        && python3 - "$install/state/secrets.json" "$home/localAssetStorageStack/service.env" <<'PYEOF'
import json, os, sys
s = json.load(open(sys.argv[1]))
fd = os.open(sys.argv[2], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f:
    for k in ("ADMIN_TOKEN", "REGISTRAR_TOKEN", "ENGINE_TOKEN"):
        f.write(f"{k}={s['ASSETS_' + k]}\n")
    # The Guardian's token (#1187), on an install that has one.
    if s.get("ASSETS_GUARDIAN_TOKEN"):
        f.write(f"GUARDIAN_TOKEN={s['ASSETS_GUARDIAN_TOKEN']}\n")
PYEOF
    ); then
      rm -rf "$home"
      log "asset-workflow: could not prepare the install's secrets for the checks"
      return 1
    fi
    envs+=(RE_SECRETS_DIR="$home")
  fi
  run_cmd "asset-smoke" "${envs[@]}" \
    node --dns-result-order=ipv4first "$lass/scripts/smoke.js" "$REPORT_DIR/asset-smoke.json" || rc=1
  run_cmd "asset-chain" "${envs[@]}" RE_REGISTRY_URL="$RE_REGISTRY_URL" MANAGER_URL="https://localhost:${mport:-3001}" \
    node --dns-result-order=ipv4first "$lass/scripts/chain-regression.js" "$REPORT_DIR/asset-chain.json" || rc=1
  [ -z "${home:-}" ] || rm -rf "$home"
  return "$rc"
}

# The live transport probe (#728, #668 work item 4b): every inventory link the
# lane serves, asked for its TLS version, suite, group and mTLS, and whether it
# refuses TLS 1.2 and plaintext. It fails on plaintext or a downgrade that no
# owner-accepted deficiency allows; a missing mTLS is recorded for the release
# gate (#729), not failed here. Report: transport-probe.json.
run_transport_probe() {
  step "Transport probe: every link the lane serves, against the profile"
  if [ "$LOCAL_LANE" != true ]; then
    log "SKIP transport-probe: the hosted profile serves no lane listeners"
    write_skip_report "transport-probe-skipped.json" "hosted profile: no lane listeners to probe"
    return 0
  fi
  if [ "${RE_TLS:-off}" != on ]; then
    log "SKIP transport-probe: RE_TLS is off, so the lane is plaintext by configuration"
    write_skip_report "transport-probe-skipped.json" "RE_TLS off: the lane is plaintext by configuration"
    return 0
  fi
  local ci reg lane=native integrations
  ci="$(repo_root RealityEngine_CI)"
  integrations="$ci/config/integrations.json"
  if [ "$CONTAINERIZED" = true ]; then
    # A release install (#729): its links are the release lane's, its registry
    # the install's (containerized_start exports it).
    lane=release; reg="$RE_REGISTRY_URL"; integrations="$RUN_DIR/no-integrations.json"
  else
    reg="$(cat "$ci/.universe-registry-url" 2>/dev/null || true)"
  fi
  [ -n "$reg" ] || { log "transport-probe: no instance registry URL for the $lane lane"; return 1; }
  local rc=0 image pki cert
  if [ "$CONTAINERIZED" != true ]; then
    pki="${RE_HARNESS_TLS_CA:-$HOME/.reality-engine/pki/$lane/ca/ca.crt}"; pki="${pki%/ca/ca.crt}"; cert=chain.pem
    run_cmd "transport-probe" env RE_REGISTRY_URL="$reg" RE_RUN_ID="$RUN_ID" \
      python3 "$ci/scripts/transport-probe.py" --lane "$lane" \
        --integrations "$integrations" --report "$REPORT_DIR/transport-probe.json" || rc=$?
    image="$(docker inspect localai_api --format '{{.Config.Image}}' 2>/dev/null || true)"
    local ci_proj="${RE_COMPOSE_PREFIX:-}realityengine_ci"
    probe_namespaces "$ci" "$lane" "$pki" "$cert" "$image" \
      "$(docker ps -q --filter "label=com.docker.compose.project=${RE_COMPOSE_PREFIX:-}localopenclawstack" \
           --filter label=com.docker.compose.service=browser 2>/dev/null | head -1)" \
      "$(docker ps -q --filter "label=com.docker.compose.project=$ci_proj" \
           --filter label=com.docker.compose.service=loki-front 2>/dev/null | head -1)" \
      "$(docker ps -q --filter "label=com.docker.compose.project=$ci_proj" \
           --filter label=com.docker.compose.service=prometheus-front 2>/dev/null | head -1)" \
      "$(docker ps -q --filter "label=com.docker.compose.project=$ci_proj" \
           --filter label=com.docker.compose.service=grafana-front 2>/dev/null | head -1)" \
      "$(docker ps -q --filter name='^localai_qdrant_front$' 2>/dev/null | head -1)" || rc=$?
    return "$rc"
  fi
  # The release lane: the install names its other listeners; those only on its
  # compose network are probed from a container on that network, with the
  # install's localai-api image (OpenSSL 3.5+). Every report is recorded with
  # transport-probe.py --apply.
  local eps="$RUN_DIR/transport-probe-endpoints" network
  pki="${RE_HARNESS_TLS_CA%/ca/ca.crt}"; cert=cert.pem  # the install's PKI (containerized_start)
  { read -r network; read -r image; } < <(python3 "$ci/scripts/lib/release_probe_endpoints.py" \
      "$RUN_DIR/install" "$eps") || { log "transport-probe: the install's endpoints could not be read"; return 1; }
  run_cmd "transport-probe" env RE_REGISTRY_URL="$reg" RE_RUN_ID="$RUN_ID" \
    python3 "$ci/scripts/transport-probe.py" --lane release --manifest "$RUN_DIR/no-manifest.json" \
      --integrations "$integrations" --endpoints "$eps/host.json" \
      --report "$REPORT_DIR/transport-probe.json" || rc=$?
  run_cmd "transport-probe-network" docker run --rm --network "$network" --user "$(id -u):$(id -g)" \
    --entrypoint python3 -v "$ci:/ci:ro" -v "$pki:/pki:ro" -v "$eps:/eps:ro" -v "$REPORT_DIR:/reports" \
    -e RE_HARNESS_TLS_CA=/pki/ca/ca.crt -e RE_HARNESS_TLS_CERT=/pki/issued/harness/$cert \
    -e RE_HARNESS_TLS_KEY=/pki/issued/harness/key.pem -e RE_RUN_ID="$RUN_ID" \
    "$image" /ci/scripts/transport-probe.py --lane release --only-endpoints \
      --endpoints /eps/network.json --report /reports/transport-probe-network.json || rc=$?
  local svc ids=()
  for svc in browser loki-front prometheus-front grafana-front qdrant-front; do
    ids+=("$(docker ps -q --filter "label=com.docker.compose.project=$network" \
      --filter "label=com.docker.compose.service=$svc" 2>/dev/null | head -1)")
  done
  probe_namespaces "$ci" release "$pki" "$cert" "$image" "${ids[@]}" || rc=$?
  return "$rc"
}

# probe_namespaces CI LANE PKI CERT IMAGE BROWSER LOKI_FRONT PROMETHEUS_FRONT GRAFANA_FRONT QDRANT_FRONT:
# the hops that live on a container's own loopback, probed from inside the
# namespace-owning container with IMAGE (localAI's, OpenSSL 3.5+): the CDP
# proxy to Chromium, each Go observability service on the loopback of its
# OpenSSL front's namespace (#729, #1067; the front owns the namespace so the
# service rejoins on restart), with Grafana's mTLS port as tls-proxy reaches
# it, and Qdrant on the loopback of its front's namespace (#1062). A container
# that is not running is skipped; a link the lane does not list is left alone
# by the probe.
probe_namespaces() {
  local ci="$1" lane="$2" pki="$3" cert="$4" image="$5"; shift 5
  local -a names=(browser loki prometheus grafana qdrant)
  local -A eps=(
    [browser]='{"browser-cdp-proxy-to-chromium": [{"url": "https://127.0.0.1:9222", "path": "/json/version"}]}'
    [loki]='{"loki-front-to-loki": [{"url": "https://127.0.0.1:3101", "path": "/ready"}]}'
    [prometheus]='{"prometheus-front-to-prometheus": [{"url": "https://127.0.0.1:9091", "path": "/-/ready"}]}'
    [grafana]='{"grafana-front-to-grafana": [{"url": "https://127.0.0.1:3001", "path": "/api/health"}], "tls-proxy-to-grafana": [{"url": "https://127.0.0.1:3443", "path": "/api/health"}]}'
    [qdrant]='{"qdrant-front-to-qdrant": [{"url": "https://127.0.0.1:6343", "path": "/healthz"}]}'
  )
  local i rc=0 name container
  [ -n "$image" ] || { log "transport-probe: no localAI image to probe the container namespaces with"; return 0; }
  for i in 0 1 2 3 4; do
    name="${names[$i]}"; container="${1:-}"; shift || true
    [ -n "$container" ] || continue
    printf '%s\n' "${eps[$name]}" > "$RUN_DIR/transport-probe-$name.json"
    run_cmd "transport-probe-$name" docker run --rm --network "container:$container" --user "$(id -u):$(id -g)" \
      --entrypoint python3 -v "$ci:/ci:ro" -v "$pki:/pki:ro" \
      -v "$RUN_DIR/transport-probe-$name.json:/eps.json:ro" -v "$REPORT_DIR:/reports" \
      -e RE_HARNESS_TLS_CA=/pki/ca/ca.crt -e RE_HARNESS_TLS_CERT="/pki/issued/harness/$cert" \
      -e RE_HARNESS_TLS_KEY=/pki/issued/harness/key.pem -e RE_RUN_ID="$RUN_ID" \
      "$image" /ci/scripts/transport-probe.py --lane "$lane" --only-endpoints \
        --endpoints /eps.json --report "/reports/transport-probe-$name.json" || rc=$?
  done
  return "$rc"
}

run_pim_mirror() {
  step "HealthKit → PIM → POD mirror leg"
  # MIRROR_CONTRACT §8. D2 makes the mirror block the MVP: a skip below is a
  # recorded reason, not a pass. Only pim-mirror.json with status passed is.
  if [ "$LOCAL_LANE" != true ]; then
    log "SKIP pim-mirror: hosted profile has no Docker CSS or Swift toolchain"
    write_skip_report "pim-mirror-skipped.json" "hosted profile refuses the PIM mirror leg"
    return 0
  fi
  local pim_repo="OpenCommons-Health---Personal-Information-Management"
  if ! repo_present "$pim_repo" || ! repo_present localHealthkitBridge; then
    log "SKIP pim-mirror: PIM or the HealthKit bridge is not checked out"
    write_skip_report "pim-mirror-skipped.json" "PIM or localHealthkitBridge not checked out"
    return 0
  fi
  local pim bridge
  pim="$(repo_root "$pim_repo")"
  bridge="$(repo_root localHealthkitBridge)"
  # Pinned commits that predate the mirror (PIM#83, localHealthkitBridge#46)
  # have nothing to run; say which side is missing.
  if [ ! -d "$pim/src/integrations/healthkit" ]; then
    log "SKIP pim-mirror: pinned PIM has no HealthKit mirror"
    write_skip_report "pim-mirror-skipped.json" "pinned PIM predates the HealthKit mirror"
    return 0
  fi
  if [ ! -f "$bridge/Tests/HealthKitBridgeTests/PIMWireTests.swift" ]; then
    log "SKIP pim-mirror: pinned bridge has no PIMWireTests"
    write_skip_report "pim-mirror-skipped.json" "pinned localHealthkitBridge predates PIMWireTests"
    return 0
  fi
  local missing=""
  for tool in docker swift jq openssl; do
    command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
  done
  if [ -n "$missing" ]; then
    log "SKIP pim-mirror: missing toolchain —$missing"
    write_skip_report "pim-mirror-skipped.json" "missing toolchain:$missing"
    return 0
  fi
  run_cmd "pim-mirror" bash "$(repo_root RealityEngine_CI)/scripts/pim-mirror-leg.sh" \
    "$pim" "$bridge" "$REPORT_DIR"
}

run_openclaw() {
  step "OpenClaw async handoff and PE completion return"
  if [ "$OPENCLAW_FLAG" != "--openclaw" ]; then
    log "SKIP OpenClaw: disabled"
    mkdir -p "$REPORT_DIR"
    python3 - "$REPORT_DIR/openclaw-skipped.json" <<'PYEOF'
import json
import sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({"status": "skipped", "reason": "--no-openclaw"}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
    return 0
  fi
  local ci
  ci="$(repo_root RealityEngine_CI)"
  local found=false status=0
  # Every instance runs, and any that fails fails the stage. The loop alone
  # returned the last statement's status, so a failing instance read as passed.
  while IFS='|' read -r instance_id runtime pe_url; do
    [ -n "$instance_id" ] || continue
    found=true
    run_cmd "openclaw-integration-$instance_id" env \
      PE_URL="$pe_url" \
      OPENCLAW_E2E_RUN_ID="$RUN_ID-$instance_id" \
      bash "$ci/scripts/test-openclaw-integration.sh" \
      --report-json "$REPORT_DIR/openclaw-integration-$instance_id.json" || status=1
  done < <(registry_instance_lines)
  if [ "$found" != true ]; then
    log "SKIP OpenClaw: no running PE instances in registry"
    mkdir -p "$REPORT_DIR"
    python3 - "$REPORT_DIR/openclaw-skipped.json" <<'PYEOF'
import json
import sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({"status": "skipped", "reason": "no running PE instances in registry"}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
    return 0
  fi
  return "$status"
}

run_acs_a2a() {
  step "A2A framework conformance (acs-a2a, re-a2a-v0.1, G9)"
  local ci
  ci="$(repo_root RealityEngine_CI)"
  if ! registry_instance_lines | grep -q .; then
    log "SKIP acs-a2a: no running PE instances in registry"
    mkdir -p "$REPORT_DIR"
    python3 - "$REPORT_DIR/acs-a2a-skipped.json" <<'PYEOF'
import json
import sys
from pathlib import Path
Path(sys.argv[1]).write_text(json.dumps({"status": "skipped", "reason": "no running PE instances in registry"}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
    return 0
  fi
  local acs_args=("--registry" "$REGISTRY_FILE" "--out" "$REPORT_DIR/acs-a2a.json") lport
  if [ "$PROFILE" != hosted ]; then
    local vote_policy="$ci/config/acs-mcp-policy.json"
    local vote_keys="${RE_ACS_INSTANCE_KEYS_FILE:-${RE_INSTANCE_STATE_DIR:-$HOME/.reality-engine}/acs-keys/instance-keys.json}"
    if [ "$CONTAINERIZED" = true ]; then
      vote_policy="$RUN_DIR/install/config/acs-mcp-policy.json"
      vote_keys="$RUN_DIR/install/state/acs-keys/instance-keys.json"
    fi
    acs_args+=("--verify-votes" "--policy" "$vote_policy" "--instance-keys" "$vote_keys")
  fi
  if [ "$CONTAINERIZED" = true ]; then
    # A release install's A2A service is its own langchain-agent (#841). CI's
    # config/integrations.json is the native lane's and may still name a native
    # localLangChainStack that is no longer running.
    lport="$(sed -n 's/^RE_PORT_LANGCHAIN=//p' "$RUN_DIR/install/.env" 2>/dev/null | tail -1)"
    acs_args+=("--service-url" "https://127.0.0.1:${lport:-8095}")
  elif [ -f "$ci/config/integrations.json" ]; then
    acs_args+=("--integrations-config" "$ci/config/integrations.json")
  fi
  run_cmd "acs-a2a" python3 "$ci/scripts/regression-acs-a2a.py" "${acs_args[@]}"
}

generate_regression_report() {
  step "Regression summary and comparison"
  local ci args
  ci="$(repo_root RealityEngine_CI)"
  args=(
    "--run-dir" "$RUN_DIR"
    "--history-dir" "$HISTORY_DIR"
  )
  [ -n "$COMPARE_RUN" ] && args+=("--compare-run" "$COMPARE_RUN")
  [ -n "$BASELINE_STATUS" ] && args+=("--baseline-status" "$BASELINE_STATUS")
  [ -n "$ARCHIVE_DIR" ] && args+=("--archive" "$ARCHIVE_DIR")
  run_cmd "regression-report" python3 "$ci/scripts/regression-report.py" "${args[@]}"

  # Candidate release manifest: pin every repo to the commit this run actually
  # built. Emitted on every run so a green one yields a ready-to-tag manifest
  # with no separate step to remember; --allow-unverified keeps a red run from
  # aborting the report, and marks the result provisional so it cannot be
  # mistaken for a certified pin.
  python3 "$ci/scripts/release-manifest.py" generate \
    --run-dir "$RUN_DIR" \
    --version "${RELEASE_VERSION:-untagged}" \
    --out "$RUN_DIR/release-manifest.json" \
    --allow-unverified >/dev/null 2>&1 \
    && echo "release manifest → $RUN_DIR/release-manifest.json" \
    || echo "release manifest skipped (could not pin this run)"
}

retain_history() {
  [ "$EXECUTE" = true ] || return 0
  [ "$RETAIN" -gt 0 ] 2>/dev/null || return 0
  if [ -d "$HISTORY_DIR/runs" ]; then
    # By time, keeping the newest certifying run (scripts/lib/run_history.py);
    # this listed directories by name.
    while IFS= read -r old_run; do
      [ -n "$old_run" ] || continue
      old_run="$HISTORY_DIR/runs/$old_run"
      for repo in "${REPOS[@]}"; do
        local source tree
        source="$(repo_path "$repo")"
        tree="$old_run/worktrees/$repo"
        if [ -d "$source/.git" ] && [ -d "$tree/.git" ]; then
          git -C "$source" worktree remove --force "$tree" >/dev/null 2>&1 || true
          git -C "$source" worktree prune >/dev/null 2>&1 || true
        fi
      done
      rm -rf "$old_run"
    done < <(python3 "$CI_DIR/scripts/lib/run_history.py" prune "$HISTORY_DIR/runs" --keep "$RETAIN")
  fi
}

# Stages are independent measurements, so one failing must not stop the rest.
# Under plain `set -e` the first failure aborted the run and every later stage
# produced nothing at all — so a suite with five stages surfaced its problems
# strictly one per run, and each run costs about half an hour. The suite still
# fails; it just reports everything it learned before doing so.
#
# Every stage's outcome is also written to reports/stage-results.tsv. The report
# used to know only nine fixed sections, so a run that failed in a stage outside
# them (export-parity, reset-contract) produced a summary in which every listed
# section passed, and the issue filer could only call it "unspecified" — #350
# was red every night for three weeks with nothing in it naming why.
STAGE_FAILURES=()
# The followers (R3): each (rust-1, go-1) held against the voters through the
# follower lane, on this run's universe, corpus, broker and worktree build, one
# after another. Not a run_stage: each result goes to reports/follower-<name>/
# and reports/follower-results.tsv, never into a voters' stage, so a follower
# can neither form nor break a quorum (docs/QUORUM_CONTRACT.md section 1). What
# a follower decides is the gate (#842, owner 2026-11-22): after the lane,
# lib/follower_gate.py reads the verdicts and each follower that differs, is
# unsupported on a stage, or whose lane failed or was unavailable is added to
# STAGE_FAILURES as follower:<id>. release-manifest.py reads the same verdicts
# strictly. It runs before mcp: the MCP smoke
# registers sources (cell 4200) on the voters that no reset removes and rust-1,
# started later, never receives, so after it trajectory and reset-contract
# differ on that residue alone (run 20261104T195423Z). The lane resets every
# voter it reads, and restores the MQTT sensors its own mqtt-yuma leaves; every
# voting stage after it resets or registers for itself.
run_follower() {
  local ci f id out status
  ci="$(repo_root RealityEngine_CI)"
  for f in ${FOLLOWERS[@]+"${FOLLOWERS[@]}"}; do
    id="$f-1"
    step "Follower: $id against the voters (non-voting; blocks the run unless it agrees, #842)"
    out="$REPORT_DIR/follower-$f"
    status=0
    bash "$ci/scripts/follower-conformance.sh" --follower "$f" --repo "$(repo_root "$(follower_repo "$f")")" \
      --registry "$REGISTRY_FILE" --no-build --out "$out" \
      --mqtt-broker-url "${MQTT_BROKER_URL:-none}" > "$LOG_DIR/follower-$f.log" 2>&1 || status=$?
    printf '%s\t%s\n' "$id" "$status" >> "$REPORT_DIR/follower-results.tsv"
    sed -n "/== $id against the voters/,\$p" "$LOG_DIR/follower-$f.log" || true
    # An unavailable lane (3) says why on its last line; show it.
    [ "$status" -ne 3 ] || tail -1 "$LOG_DIR/follower-$f.log" || true
    log "follower $id: lane exit $status (0 agrees, 1 differs, 3 unavailable); report $out/summary.json"
  done
  [ "${#FOLLOWERS[@]}" -gt 0 ] || return 0
  local gate fid
  gate="$(python3 "$ci/scripts/lib/follower_gate.py" check "$RUN_DIR")" || true
  if [ -n "$gate" ]; then
    log "follower gate (#842): blocking"
    printf '%s\n' "$gate" | sed 's/^/  /'
    while IFS= read -r fid; do
      STAGE_FAILURES+=("follower:$fid")
    done < <(printf '%s\n' "$gate" | cut -f1 | sort -u)
  else
    log "follower gate (#842): every follower agrees"
  fi
  return 0
}

run_stage() {
  local name="$1"; shift
  local status=0
  "$@" || status=$?
  mkdir -p "$RUN_DIR/reports"
  # A stage that skipped, or ran and tested nothing, also exits 0: the outcome
  # comes from what it wrote, never from the exit alone (#1214). Columns:
  # name, outcome, exit, reason.
  local outcome
  outcome="$(python3 "$CI_DIR/scripts/lib/stage_outcome.py" classify "$RUN_DIR/reports" "$name" "$status" 2>/dev/null)" \
    || outcome="$([ "$status" -eq 0 ] && echo passed || echo failed)"$'\t'"stage_outcome.py did not run"
  printf '%s\t%s\t%s\t%s\n' "$name" "${outcome%%$'\t'*}" "$status" "${outcome#*$'\t'}" \
    >> "$RUN_DIR/reports/stage-results.tsv"
  if [ "$status" -ne 0 ]; then
    STAGE_FAILURES+=("$name")
    log ""
    log "STAGE FAILED: $name (exit $status) — continuing so the later stages still report"
  fi
  return 0
}

plan
if [ "$EXECUTE" = false ]; then
  # A run-shaping flag without --execute built nothing and exited 0, with the
  # only signal one line of prose under twenty lines of plan output listing the
  # repositories it was about to build. That reads like a build report, and it
  # was read as one: RealityEngine_CI#405 records following CLAUDE.md's
  # `regression-test.sh --build-only`, seeing exit 0, and having to build the
  # engines by hand after noticing nothing had been built.
  #
  # Three documents said to run it that way. They now say --execute --build-only,
  # which is what the hosted lane has always passed. This is the other half:
  # the combination those documents recommended is now refused rather than
  # silently reinterpreted as a plan.
  if [ "${#RUN_SHAPING[@]}" -gt 0 ]; then
    log ""
    # Top-level, not inside a function, so no `local` here.
    shaping_noun="flag"
    [ "${#RUN_SHAPING[@]}" -gt 1 ] && shaping_noun="flags"
    log "REFUSED: run-shaping $shaping_noun given without --execute: ${RUN_SHAPING[*]}"
    log ""
    log "  Those flags change what a run does, and no run is about to happen —"
    log "  --execute is the master switch and this invocation did not pass it."
    log ""
    log "  To build:   ./scripts/regression-test.sh --execute ${RUN_SHAPING[*]}"
    log "  To plan:    ./scripts/regression-test.sh            (without ${RUN_SHAPING[*]})"
    exit 2
  fi
  exit 0
fi

prepare_history
# Before any worktree or build: the build phase itself needs the daemon.
prepare_docker
prune_run_history
create_worktrees
build_repos
# Not a live stage: it reads the corpus and the committed agents only.
run_stage "agent-corpus-current" run_agent_corpus_current
if [ "$LIVE_TESTS" = true ]; then
  probe_mqtt_broker
  resolve_mqtt_mappings
  prepare_runtime_config
  prepare_lane_tls
  # start_universe stays fatal: with no universe the later stages have nothing
  # to measure, and their failures would say nothing about the runtimes.
  start_universe
  # From here every stage is a measurement and gets exclusivity. The universe
  # booted with no broker (start_universe), so no bridge is live; the mute is
  # kept as a guarantee. run_mqtt_yuma, measured last, enables its own bridge
  # and re-mutes when it is done (#307).
  mqtt_bridges mute
  run_stage "service-inventory" run_service_inventory
  # First of the measurements: every later stage may reset, and a reset repairs
  # a registration-time disagreement before anything can see it (#358).
  run_stage "boot-source-declaration" run_boot_source_declaration
  # Before pe-step-contract and every parity stage: those compare behaviour, and
  # comparing behaviour across runtimes holding different corpora compares
  # stimulus instead.
  run_stage "machine-set-parity" run_machine_set_parity
  run_stage "export-parity"      run_export_parity
  run_stage "pe-step-contract" run_pe_step_contract
  # Parity first: it is the result the multi-engine deployment rests on, and it
  # runs on a freshly started universe before any other stage has registered
  # sources or pushed. universal-vectors deletes and re-registers sources
  # between events, so running it first would hand the parity gate a stack that
  # something else had already driven.
  run_stage "trajectory-parity" run_trajectory_parity
  # Beside trajectory-parity: the same drive, from its own reset.
  run_stage "escalation-dispatch" run_escalation_dispatch
  run_stage "arbiter-sweep"     run_arbiter_rule_sweep
  run_stage "universal-vectors" run_universal_vectors
  # The follower, before mcp (see run_follower).
  run_follower
  run_stage "mcp"               run_mcp
  run_stage "arbiter"           run_arbiter
  # Beside the arbiter, on the same fixture: retention keyed by step, the legacy
  # escape byte for byte, and the instance clock, N-of-N (#296).
  run_stage "arbitration-retention" run_arbitration_retention
  # Beside retention: snapshot, round trip, cross-runtime restore and
  # self-verification, N-of-N (#287).
  run_stage "snapshots"         run_snapshots
  run_stage "redeploy"          run_redeploy
  # Beside retention, which checks the clock on retained steps: the full
  # clock on every RE and PE, the receive rule, the marks and causedBy (#600).
  run_stage "clock-causality"   run_clock_causality
  # After the clock: both halves of a K-line carry it. It turns klineCapture
  # and isreCapture on for its own drive and restores them (#603).
  run_stage "kline-boundaries"  run_kline_boundaries
  # Its near-misses seed a sandboxed replica of each voter (#605).
  run_stage "sandbox"           run_sandbox
  # Beside the arbiter: both are conformance gates that need the engines up and
  # a corpus that can exercise them, and both compare across runtimes rather
  # than checking one. This one drives /api/engine/process and resets both
  # halves first, so it goes after the stages that want a universe nothing has
  # touched.
  run_stage "engine-process-parity" run_engine_process_parity
  # Beside it, on the single-machine route: the pick and the fold (#678).
  run_stage "machine-output-parity" run_machine_output_parity
  # The acceptance stage for #163/#166, wired now that the contract it asserts
  # is met. It was deliberately unwired while it failed by design — "a harness
  # stage that always fails is a harness stage everyone learns to ignore"
  # (scripts/CLAUDE.md) — and that note said to wire it in when the contract
  # landed. Measured 2026-09-11 on cpp-1+lsp-1+scala-1: availability, load
  # parity and contract parity all pass, in 21s.
  #
  # Placed here rather than early: it registers the full source set through
  # POST /api/sources/bootstrap-from-machines, and trajectory-parity above
  # needs a universe nothing has registered into. Its own ordering requirement
  # — that the first /api/sources read follows the reset with nothing in
  # between, because cpp materialises its set on that read — is internal to the
  # stage and holds wherever the stage runs.
  run_stage "reset-contract"    run_reset_contract
  run_stage "reset-trace-clean" run_reset_trace_clean
  run_stage "live-trace"        run_live_trace
  run_stage "localai-machines"  run_localai_machines
  run_stage "local-ai"          run_local_ai
  run_stage "openclaw"          run_openclaw
  run_stage "acs-a2a"           run_acs_a2a
  # After the certifying stages and the follower (before mcp): it makes clones,
  # which the parity stages would see in GET /api/machines while they live, and
  # recycles them all before it ends.
  # Before asset-workflow: its lane writes stay live past this stage's
  # sensor quiesce and would drive the voters unequally (run 20261205T010401Z).
  run_stage "frame-starter"     run_frame_starter
  run_stage "asset-workflow"    run_asset_workflow
  # After asset-workflow, with the lifecycle up; it writes nothing (#1187).
  run_stage "acs-ask-review"    run_acs_ask_review
  # With every lane service up, and before mqtt-yuma: it reads, writes nothing.
  run_stage "transport-probe"   run_transport_probe
  # After every stage that measures the universe. A live MQTT session leaves
  # sources behind that muting does not remove, and the runtimes do not leave
  # the same ones: Scala declares a source per mapping when the bridge is
  # enabled, C++ and LSP on a mapping's first message. Run mid-sequence, that
  # residue reached reset-contract (2026-10-18, the first night Yuma answered
  # since early October). mqtt-yuma runs the live Yuma ingest check and hands
  # exclusivity back via mqtt_bridges mute; mqtt-parity (#317) immediately
  # verifies live-traffic-invariant parity (mapping acceptance, on-change push
  # invariants, shared source regions, and post-mute exclusivity) across all
  # voting PEs.
  run_stage "mqtt-yuma"         run_mqtt_yuma
  run_stage "mqtt-parity"       run_mqtt_parity
  # Independent of the universe: its own CSS and PIM, torn down on exit.
  run_stage "pim-mirror"        run_pim_mirror
  # Last: it drives a simulator and is the slowest stage, so a failure here
  # should not delay the report on everything before it.
  run_stage "healthkit-bridge"  run_healthkit_bridge
else
  log ""
  log "Live tests skipped (--build-only)."
fi
if [ "${#STAGE_FAILURES[@]}" -gt 0 ]; then
  update_manifest_status failed
else
  update_manifest_status completed
fi
generate_regression_report
retain_history
[ "$CONTAINERIZED" = false ] || [ "$START" = false ] || containerized_finish

log ""
log "Regression workflow executed."
log "Run directory: $RUN_DIR"

if [ "${#STAGE_FAILURES[@]}" -gt 0 ]; then
  log ""
  log "FAILED stages (${#STAGE_FAILURES[@]}): ${STAGE_FAILURES[*]}"
  exit 1
fi
