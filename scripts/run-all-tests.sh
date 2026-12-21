#!/usr/bin/env bash
#
# run-all-tests.sh - unified test entry point across the RealityEngine repos.
#
# Usage:
#   scripts/run-all-tests.sh [--unit] [--e2e] [--all] [--deployment] [--list] [-h|--help]
#
#   --unit        Run offline build/unit/contract suites only (default).
#   --e2e         Run self-contained runtime e2e plus live-stack Playwright suites.
#   --all         Run both unit and e2e suites.
#   --deployment  Strict deployment gate: implies --all and treats skipped suites as failures.
#   --list        List the suites that would run and exit.
#
# Exit code is non-zero if any executed suite fails. Skipped suites are allowed
# for local non-deployment runs and fail the run in deployment mode.
set -uo pipefail

# -- Paths -----------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CI_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=scripts/lib/registry-url.sh
source "$CI_DIR/scripts/lib/registry-url.sh"
# shellcheck source=scripts/lib/voting_set.sh
source "$CI_DIR/scripts/lib/voting_set.sh"
WS="$(cd "$CI_DIR/.." && pwd)"

SCALA_DIR="$WS/RealityEngine_Scala"
CPP_DIR="$WS/RealityEngine_CPP"
LSP_DIR="$WS/RealityEngine_LSP"
MGR_DIR="$WS/RealityEngine_Manager"
MACHINES_DIR="$WS/RealityEngine_Machines"
LOCALAI_DIR="$WS/localAIStack"
OPENCLAW_DIR="$WS/localOpenClawStack"

# -- CI e2e spec selection -------------------------------------------------
# Which Playwright specs are safe for which universe shape. See the library
# header for why multi-engine runs a subset.
# shellcheck source=lib/ci-e2e-specs.sh
. "$SCRIPT_DIR/lib/ci-e2e-specs.sh"
# The PE HealthKit ingest token, for the suites that authenticate as the bridge
# (Machines healthkit-ingest-contract), which otherwise sent none and got 401
# (RealityEngine_Machines#126). Resolved here and handed to those suites only —
# never exported. Exported, it reached every child, and RealityEngine_CPP's
# e2e_services starts its own PE expecting unauthenticated ingest: that PE
# inherited the token and rejected the suite's own ingest. Same collision as
# MACHINES_DIR (#497), same remedy: scope it to the command.
# shellcheck source=lib/healthkit-token.sh
. "$SCRIPT_DIR/lib/healthkit-token.sh"
BRIDGE_TOKEN_FOR_TESTS="${HEALTHKIT_BRIDGE_TOKEN:-$(healthkit_token_read "$CI_DIR")}"

# -- Logging ---------------------------------------------------------------
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'
CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'
ok()   { echo -e "${GREEN}✓${NC} $*"; }
info() { echo -e "${YELLOW}ℹ${NC} $*"; }
warn() { echo -e "${RED}⚠${NC} $*"; }
hdr()  { echo -e "\n${CYAN}${BOLD}─── $* ───${NC}"; }

# -- Probing the live stack ------------------------------------------------
# lane_get / lane_on: a GET that speaks the lane (scripts/lib/lane-get.sh).
# shellcheck source=lib/lane-get.sh
. "$SCRIPT_DIR/lib/lane-get.sh"
# re_secrets_dir: the one secrets home (owner, 2026-11-14).
# shellcheck source=lib/secrets-home.sh
. "$SCRIPT_DIR/lib/secrets-home.sh"

# -- Result accumulation ---------------------------------------------------
declare -a RESULTS=()        # "STATUS|label|note"
record() { RESULTS+=("$1|$2|${3:-}"); }

DEPLOYMENT_MODE="${DEPLOYMENT_MODE:-false}"
MODE="unit"

have() { command -v "$1" >/dev/null 2>&1; }

version_at_least() {
    # version_at_least ACTUAL REQUIRED, numeric dot-separated versions.
    local actual="$1" required="$2" a_major a_minor a_patch r_major r_minor r_patch
    IFS=. read -r a_major a_minor a_patch _ <<< "$actual"
    IFS=. read -r r_major r_minor r_patch _ <<< "$required"
    a_major="${a_major:-0}"; a_minor="${a_minor:-0}"; a_patch="${a_patch:-0}"
    r_major="${r_major:-0}"; r_minor="${r_minor:-0}"; r_patch="${r_patch:-0}"
    [ "$a_major" -gt "$r_major" ] && return 0
    [ "$a_major" -lt "$r_major" ] && return 1
    [ "$a_minor" -gt "$r_minor" ] && return 0
    [ "$a_minor" -lt "$r_minor" ] && return 1
    [ "$a_patch" -ge "$r_patch" ]
}

# Node is established here, never inherited from the terminal (#126).
# shellcheck source=lib/node-env.sh
. "$SCRIPT_DIR/lib/node-env.sh"
establish_node || warn "Node ${RE_NODE_VERSION} could not be established; Node suites will report what they find"
NODE_VERSION=""
if have node; then NODE_VERSION="$(node -v 2>/dev/null | sed -E 's/^v//')"; fi
node_at_least() {
    [ -n "$NODE_VERSION" ] && version_at_least "$NODE_VERSION" "$1"
}

require_node() {
    local label="$1" min_version="$2"
    if ! have node; then
        skip_suite "$label" "node not found (need >=${min_version})"
        return 1
    fi
    if ! node_at_least "$min_version"; then
        skip_suite "$label" "Node ${NODE_VERSION} too old (need >=${min_version})"
        return 1
    fi
    return 0
}

resolve_sbt() {
    if have sbt; then echo "sbt"; return 0; fi
    for c in "$HOME/.sdkman/candidates/sbt/current/bin/sbt" /opt/homebrew/opt/sbt/bin/sbt; do
        [ -x "$c" ] && { echo "$c"; return 0; }
    done
    return 1
}

resolve_python() {
    local c
    for c in python3 python3.14 python3.13 python3.12 python3.11 python; do
        if have "$c" && "$c" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 11) else 1)' 2>/dev/null; then
            echo "$c"; return 0
        fi
    done
    return 1
}

run_suite() {
    local label="$1" workdir="$2"; shift 2
    local log; log="$(mktemp -t re-test.XXXXXX)"
    info "Running: $label"
    if ( cd "$workdir" && "$@" ) >"$log" 2>&1; then
        ok "$label - PASS"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        record FAIL "$label" "see output above"
    fi
    rm -f "$log"
}

run_shell_suite() {
    local label="$1" workdir="$2" command="$3"
    local log; log="$(mktemp -t re-test.XXXXXX)"
    info "Running: $label"
    if ( cd "$workdir" && bash -lc "$command" ) >"$log" 2>&1; then
        ok "$label - PASS"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        record FAIL "$label" "see output above"
    fi
    rm -f "$log"
}

skip_suite() {
    if [ "$DEPLOYMENT_MODE" = "true" ]; then
        warn "FAIL: $1 - skipped in deployment mode: $2"
        record FAIL "$1" "skipped in deployment mode: $2"
    else
        warn "SKIP: $1 - $2"
        record SKIP "$1" "$2"
    fi
}

# A suite that cannot run in this deployment's footprint is not applicable, so
# it is not scored as a failure, even in deployment mode. That is the
# distinction skip_suite cannot make: skip_suite means "this should have run and
# could not", which deployment mode correctly treats as a failure. Universes are
# routinely started with one, two, three or more engines. A cross-engine parity
# gate on a one-engine deployment has nothing to compare, so it is skipped and
# the run continues (RealityEngine_Machines#126). Short term: the suite still
# says, by name, what it would need.
skip_not_applicable() {
    warn "SKIP (not applicable): $1 - $2"
    record SKIP "$1" "not applicable: $2"
}

# Instances the instance registry lists; 0 when it cannot be read.
deployed_engine_count() {
    lane_get "${1:-$(registry_url)}" -f --max-time 5 2>/dev/null \
        | python3 -c 'import json,sys; print(len(json.load(sys.stdin).get("instances") or []))' 2>/dev/null \
        || echo 0
}

# require_engines <label> <min> [exact]: true when the footprint can run the
# suite; otherwise records it not applicable and returns 1.
require_engines() {
    local label="$1" need="$2" exact="${3:-}" have
    have="$(deployed_engine_count)"
    if [ "$exact" = exact ] && [ "$have" -ne "$need" ]; then
        skip_not_applicable "$label" "needs exactly $need engines; the instance registry lists $have"
        return 1
    fi
    if [ "$have" -lt "$need" ]; then
        skip_not_applicable "$label" "needs at least $need engines to compare; the instance registry lists $have"
        return 1
    fi
}

repo_present() {
    local label="$1" dir="$2"
    if [ ! -d "$dir" ]; then
        skip_suite "$label" "repo not found at $dir"
        return 1
    fi
    return 0
}

node_modules_present() {
    local label="$1" dir="$2"
    if [ ! -d "$dir/node_modules" ]; then
        skip_suite "$label" "node_modules missing - run 'npm ci' in $dir"
        return 1
    fi
    return 0
}

python_venv_env() {
    local dir="$1"
    if [ -d "$dir/.venv" ]; then
        echo "source .venv/bin/activate"
    else
        echo ":"
    fi
}

stack_healthy() {
    local registry_file="${RE_REGISTRY_FILE:-/tmp/re-registry/re-registry.json}"
    local endpoints=""
    if [ -f "$registry_file" ]; then
        endpoints="$(python3 - "$registry_file" <<'PYEOF' 2>/dev/null || true
import json
import sys

with open(sys.argv[1]) as f:
    instances = json.load(f).get("instances", [])
for inst in instances:
    re_url = inst.get("re_url")
    pe_url = inst.get("pe_url")
    if re_url:
        print(re_url.rstrip("/") + "/api/health")
    if pe_url:
        print(pe_url.rstrip("/") + "/api/health")
PYEOF
)"
    fi

    # Multi-engine registry path: use it ONLY when the registry actually lists
    # instance endpoints. A stale/empty registry ({"instances": []}) left over
    # from a prior native/multi-engine run must NOT report the stack down — fall
    # through to the direct single-engine checks below. The registry RE/PE
    # endpoints are HTTPS with self-signed certs, so probe with -k.
    if [ -n "$endpoints" ]; then
        local ui=1 be=1 endpoint_count=0
        { lane_get https://localhost:5173/ --max-time 3 >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:5173/ >/dev/null 2>&1; } && ui=0
        { lane_get https://localhost:3001/health --max-time 3 >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:3001/health >/dev/null 2>&1; } && be=0
        while IFS= read -r endpoint; do
            [ -z "$endpoint" ] && continue
            endpoint_count=$((endpoint_count + 1))
            lane_get "$endpoint" -f --max-time 3 >/dev/null 2>&1 || return 1
        done <<< "$endpoints"
        [ "$ui" -eq 0 ] && [ "$be" -eq 0 ] && [ "$endpoint_count" -gt 0 ]
        return
    fi

    local ui=1 be=1 pe=1 re=1
    { curl -sk --max-time 3 https://localhost:5173/ >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:5173/ >/dev/null 2>&1; } && ui=0
    { curl -sk --max-time 3 https://localhost:3001/health >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:3001/health >/dev/null 2>&1; } && be=0
    { curl -sk --max-time 3 https://localhost:3004/api/health >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:3004/api/health >/dev/null 2>&1; } && pe=0
    { curl -sk --max-time 3 https://localhost:5001/api/health >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:5001/api/health >/dev/null 2>&1; } && re=0
    [ "$ui" -eq 0 ] && [ "$be" -eq 0 ] && [ "$pe" -eq 0 ] && [ "$re" -eq 0 ]
}

run_openclaw_smoke() {
    local label="OpenClaw health/API smoke"
    repo_present "$label" "$OPENCLAW_DIR" || return

    local gateway_port="${OPENCLAW_GATEWAY_PORT:-18789}"
    # The gateway serves https on the lane (localOpenClawStack#92); OPENCLAW_GATEWAY_URL
    # is the PE's ws(s) URL, so its scheme is mapped to http(s).
    local default_scheme=http; lane_on && default_scheme=https
    local gateway_url="${OPENCLAW_GATEWAY_URL:-${default_scheme}://localhost:${gateway_port}}"
    gateway_url="$(printf '%s' "$gateway_url" | sed -E 's#^ws(s?)://#http\1://#')"

    if ! lane_get "$gateway_url/healthz" -f --max-time 5 >/dev/null 2>&1; then
        skip_suite "$label" "OpenClaw gateway not reachable at $gateway_url/healthz"
        return
    fi

    # /v1/models needs the gateway token. Resolved as the gateway's own launcher
    # does (localOpenClawStack scripts/native-gateway-run.sh): the caller's, else
    # the secrets home's, else the stack's .env. Never printed.
    local token="${OPENCLAW_GATEWAY_TOKEN:-}"
    if [ -z "$token" ]; then
        local f
        for f in "$(re_secrets_dir 2>/dev/null)/localOpenClawStack/secrets.env" "$OPENCLAW_DIR/.env"; do
            [ -f "$f" ] || continue
            token="$(sed -n 's/^OPENCLAW_GATEWAY_TOKEN=//p' "$f" | tail -1 | tr -d "\"'")"
            [ -n "$token" ] && break
        done
    fi

    local log; log="$(mktemp -t re-openclaw.XXXXXX)"
    info "Running: $label"
    local rc=1
    if [ -n "$token" ]; then
        lane_get "$gateway_url/v1/models" -f --max-time 10 -H "Authorization: Bearer ${token}" >"$log" 2>&1
        rc=$?
    else
        lane_get "$gateway_url/v1/models" -f --max-time 10 >"$log" 2>&1
        rc=$?
    fi
    if [ "$rc" -eq 0 ]; then
        ok "$label - PASS"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        record FAIL "$label" "health passed, /v1/models failed"
    fi
    rm -f "$log"
}

run_semantic_parity_smoke() {
    local label="Cross-engine OWL semantic parity"
    if [ ! -x "$CI_DIR/scripts/verify-semantic-parity.sh" ]; then
        skip_suite "$label" "verify-semantic-parity.sh missing or not executable"
        return
    fi
    local registry_url; registry_url="$(registry_url)"
    if ! lane_get "$registry_url" -f --max-time 5 >/dev/null 2>&1; then
        skip_suite "$label" "registry not reachable at $registry_url"
        return
    fi
    require_engines "$label" 2 || return 0
    local log; log="$(mktemp -t re-semantic-parity.XXXXXX)"
    info "Running: $label"
    if "$CI_DIR/scripts/verify-semantic-parity.sh" >"$log" 2>&1; then
        ok "$label - PASS"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        record FAIL "$label" "semantic identity drift across engines"
    fi
    rm -f "$log"
}

run_ces_contract_drift() {
    local label="CES contract drift (N-of-N quorum)"
    if [ ! -f "$CI_DIR/scripts/record-ces-contracts.py" ]; then
        skip_suite "$label" "record-ces-contracts.py missing"
        return
    fi
    local registry_url; registry_url="$(registry_url)"
    if ! lane_get "$registry_url" -f --max-time 5 >/dev/null 2>&1; then
        skip_suite "$label" "instance registry not reachable at $registry_url"
        return
    fi
    # The quorum is every voter, no more and no fewer (record-ces-contracts.py,
    # scripts/lib/voting_set.sh).
    require_engines "$label" "${#VOTING_RUNTIMES[@]}" exact || return 0
    # The gate half of RealityEngine_CI#327. The shards in config/ces-contracts/
    # are authoritative and live in git (shaping decision 4), so drift against the
    # live runtimes has to fail at the point of change. Its predecessor —
    # contracts.json, replayed through one nominated engine — had a --check mode
    # that nothing invoked, and a snapshot nobody re-takes silently becomes an
    # assertion about the past: it sat two months behind the corpus rewrite and
    # surfaced only in a deployment gate.
    #
    # A universe booted on a corpus manifest is checked against that corpus's
    # shard, corpus-<NAME>.json. Plain --check reads only the domain shards,
    # each recorded under the full corpus, so on a regression universe every one
    # was incomparable and the gate passed having compared nothing: the
    # regression shard was never checked.
    local corpus; corpus="$(booted_corpus_name)"
    local args=(--check)
    if [ -n "$corpus" ]; then
        args+=(--corpus "$corpus")
        label="$label, corpus:$corpus"
    fi
    local log; log="$(mktemp -t re-ces-contracts.XXXXXX)"
    info "Running: $label"
    if python3 "$CI_DIR/scripts/record-ces-contracts.py" "${args[@]}" >"$log" 2>&1; then
        ok "$label - PASS"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        local rerecord="--only <domain> --write"
        [ -n "$corpus" ] && rerecord="--corpus $corpus --write"
        record FAIL "$label" "config/ces-contracts/ disagrees with the live runtimes — re-record with record-ces-contracts.py $rerecord and review the diff"
    fi
    rm -f "$log"
}

run_metrics_parity_smoke() {
    local label="PE metrics exposition parity"
    if [ ! -x "$CI_DIR/scripts/verify-metrics-parity.sh" ]; then
        skip_suite "$label" "verify-metrics-parity.sh missing or not executable"
        return
    fi
    local registry_url; registry_url="$(registry_url)"
    if ! lane_get "$registry_url" -f --max-time 5 >/dev/null 2>&1; then
        skip_suite "$label" "registry not reachable at $registry_url"
        return
    fi
    require_engines "$label" 2 || return 0
    local log; log="$(mktemp -t re-metrics-parity.XXXXXX)"
    info "Running: $label"
    if "$CI_DIR/scripts/verify-metrics-parity.sh" >"$log" 2>&1; then
        ok "$label - PASS"
        sed 's/^/    /' "$log"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        record FAIL "$label" "PE metrics exposition drifted between runtimes"
    fi
    rm -f "$log"
}

run_audit_chain_e2e() {
    local label="PE->RE->PE semantic audit chain"
    if [ ! -x "$CI_DIR/scripts/verify-audit-chain.sh" ]; then
        skip_suite "$label" "verify-audit-chain.sh missing or not executable"
        return
    fi
    local registry_url; registry_url="$(registry_url)"
    if ! lane_get "$registry_url" -f --max-time 5 >/dev/null 2>&1; then
        skip_suite "$label" "registry not reachable at $registry_url"
        return
    fi
    local log; log="$(mktemp -t re-audit-chain.XXXXXX)"
    info "Running: $label"
    if "$CI_DIR/scripts/verify-audit-chain.sh" >"$log" 2>&1; then
        ok "$label - PASS"
        sed 's/^/    /' "$log"
        record PASS "$label"
    else
        warn "$label - FAIL (last 20 lines):"
        tail -20 "$log" | sed 's/^/    /'
        record FAIL "$label" "audit chain did not join to corpus IRIs"
    fi
    rm -f "$log"
}

run_openclaw_integration_e2e() {
    local label="OpenClaw PE integration e2e"
    if [ ! -x "$CI_DIR/scripts/test-openclaw-integration.sh" ]; then
        skip_suite "$label" "test script missing or not executable"
        return
    fi

    require_node "$label" "26.0.0" || return
    local report_dir="${OPENCLAW_E2E_REPORT_DIR:-/tmp/re-openclaw-e2e-reports}"

    local registry_file="${RE_REGISTRY_FILE:-/tmp/re-registry/re-registry.json}"
    if [ -f "$registry_file" ]; then
        local targets target_count=0 id pe_url safe_id report_path
        targets="$(python3 - "$registry_file" <<'PYEOF' 2>/dev/null || true
import json
import sys

with open(sys.argv[1]) as f:
    instances = json.load(f).get("instances", [])
for inst in instances:
    iid = inst.get("id")
    pe_url = inst.get("pe_url")
    if iid and pe_url:
        print(f"{iid} {pe_url}")
PYEOF
        )"
        [ -n "$targets" ] || { skip_suite "$label" "multi-engine registry has no PE URLs"; return; }
        while read -r id pe_url; do
            [ -z "$id" ] && continue
            target_count=$((target_count + 1))
            safe_id="$(printf '%s' "$id" | tr -c 'A-Za-z0-9_.-' '_')"
            report_path="$report_dir/${safe_id}.json"
            run_shell_suite "$label ($id)" "$CI_DIR" "PE_URL='$pe_url' ACP_COMPLETION_SOURCE_MAPPING_ID='${ACP_COMPLETION_SOURCE_MAPPING_ID:-acp-openclaw-completion}' '$CI_DIR/scripts/test-openclaw-integration.sh' --report-json '$report_path'"
        done <<< "$targets"
        [ "$target_count" -gt 0 ] || skip_suite "$label" "multi-engine registry has no PE URLs"
        return
    fi

    if ! { curl -sk --max-time 3 https://localhost:3004/api/health >/dev/null 2>&1 || curl -s --max-time 3 http://localhost:3004/api/health >/dev/null 2>&1; }; then
        skip_suite "$label" "PE not reachable at https://localhost:3004"
        return
    fi

    run_suite "$label" "$CI_DIR" "$CI_DIR/scripts/test-openclaw-integration.sh" --report-json "$report_dir/default.json"
}

# -- Unit/build/contract suites -------------------------------------------
run_unit() {
    hdr "Build / unit / contract suites"

    if repo_present "C++ (make all)" "$CPP_DIR"; then
        if have make && { have c++ || have g++ || have clang++; }; then
            run_suite "C++ (make all)" "$CPP_DIR" make all
            run_suite "C++ (make test)" "$CPP_DIR" make test
        else
            skip_suite "C++" "make or C++ compiler not found"
        fi
    fi

    if repo_present "LSP (make build/test)" "$LSP_DIR"; then
        if ! have sbcl; then
            skip_suite "LSP" "sbcl not found (brew install sbcl)"
        elif [ -f "$LSP_DIR/quicklisp/setup.lisp" ] || [ -f "$HOME/quicklisp/setup.lisp" ]; then
            run_suite "LSP (make build)" "$LSP_DIR" make build
            run_suite "LSP (make test)" "$LSP_DIR" make test
        else
            skip_suite "LSP" "Quicklisp not found - install to ~/quicklisp"
        fi
    fi

    if repo_present "Scala (sbt test)" "$SCALA_DIR"; then
        local sbt
        if sbt="$(resolve_sbt)"; then
            run_suite "Scala root (sbt test)" "$SCALA_DIR" "$sbt" -batch -Dsbt.log.noformat=true test
            if [ -d "$SCALA_DIR/perception-engine" ]; then
                # The PE Makefile defaults SBT ?= sbt (bare), which is not on the
                # non-interactive PATH. Forward the resolved sbt so make can find it.
                run_suite "Scala PE (make compile)" "$SCALA_DIR/perception-engine" make compile SBT="$sbt"
                run_suite "Scala PE (make test)" "$SCALA_DIR/perception-engine" make test SBT="$sbt"
            else
                skip_suite "Scala PE" "perception-engine directory missing"
            fi
        else
            skip_suite "Scala" "sbt not found (install via sdkman or brew)"
        fi
    fi

    run_manager_builds_and_tests
    run_docs_audit
    run_machines_offline
    run_openclaw_adapter_tests
    run_bridge_metrics_tests
    run_regression_issue_filer_tests
    run_parity_surface_tests
    run_openapi_validator_tests
    run_corpus_dimension_tests
    run_generator_drift_checks
    run_machine_set_parity_tests
    run_deploy_validate_agent_tests
    run_metrics_parity_unit_tests
    run_service_inventory_lane_tests
    run_export_parity_tests
    run_ces_contract_drift
    run_localai_tests
}

run_regression_issue_filer_tests() {
    local label="Regression auto-filer dedup unit tests"
    require_node "$label" "26.0.0" || return
    run_suite "$label" "$CI_DIR" npm run test:regression-issue-filer
}

# The validator itself, not the documents. `run_docs_audit` already checks that
# every OpenAPI document is valid; this checks that the check can fail — each
# case breaks one thing in a passing document and asserts the validator names
# it. A validator nobody has watched go red is a validator nobody has tested.
run_openapi_validator_tests() {
    run_suite "OpenAPI validator unit tests" "$CI_DIR" \
        bash scripts/tests/test-openapi-validate.sh
    # The Swagger portal's proxy must reach an https engine through the dev CA
    # and refuse one it cannot verify.
    run_suite "Swagger portal proxy unit tests" "$CI_DIR" \
        bash scripts/tests/test-serve-openapi.sh
}

# The rule that sizes the perceptual space from the corpus. An undersized space
# is silent by construction — a machine whose region is not in the space can
# never match, and that reads identically to a machine that matched nothing —
# so this asserts the exact requirement for corpora laid out by hand, and that
# an explicit VECTOR_DIMENSION is never silently widened (#422).
# The generators' own drift checks.
#
# Four generators in this repo offered `--check` and NOTHING invoked any of
# them (#352). A check that exists and never runs is indistinguishable from one
# that passes, and it cost exactly what that implies: the corpus rename
# `aihr-healthy` -> `aihr-in-healthy` landed on 2026-09-18 and the generated C++
# header still carried the old name, because nothing compared them.
#
# These are read-only. `--check` compares what the generator would emit against
# what is on disk and exits non-zero on a difference; it writes nothing, so it is
# safe to run on any checkout.
# The machine-set parity gate's own comparison. It replaces a correct check that
# could not fire (#356), so a replacement that cannot fail would be the same
# defect wearing a new name — every case builds a corpus shape and asserts the
# exit status.
# The export-parity gate's own comparison. Every export defect so far was found
# by hand-diffing, so a gate that cannot fail would leave the surface exactly as
# unguarded as it was — each case reproduces one of those shapes on stub engines.
run_export_parity_tests() {
    run_suite "Export parity unit tests" "$CI_DIR" \
        bash scripts/tests/test-export-parity.sh
}

run_machine_set_parity_tests() {
    run_suite "Machine-set parity unit tests" "$CI_DIR" \
        bash scripts/tests/test-machine-set-parity.sh
}

run_metrics_parity_unit_tests() {
    run_suite "Metrics-parity unit tests" "$CI_DIR" \
        bash scripts/tests/test-metrics-parity.sh
}

run_service_inventory_lane_tests() {
    run_suite "Service inventory lane URL tests" "$CI_DIR" \
        bash scripts/tests/test-service-inventory-lane.sh
}

run_deploy_validate_agent_tests() {
    run_suite "Deploy-validate agent unit tests" "$CI_DIR" \
        bash scripts/tests/test-deploy-validate-agent.sh
    run_suite "Deploy-validate launch agent unit tests" "$CI_DIR" \
        bash scripts/tests/test-deploy-validate-launch-agent.sh
    run_suite "E2E instance-registry resolver unit tests" "$CI_DIR" \
        node scripts/tests/test-e2e-registry.mjs
}

# cesgen, cesgen-oracles and the C++ e2e read MACHINES_DIR as the corpus's
# machines/ directory. This script, and deploy-validate-agent.sh (which exports
# it for compose), mean the corpus *repo*. Inherited unscoped, cesgen walked the
# whole repo — node_modules, schemas, configs — and reported settings.hpp,
# tsconfig.hpp and uri-js-parse.hpp as "drift"; cesgen-oracles called
# oracles.json stale; and the C++ e2e looked for its schema at
# RealityEngine_Machines/../schemas and then parsed a non-machine JSON list
# (deploy-validate run 20261001T212856Z; RealityEngine_Machines#126). Same
# collision as run_localai_tests below, scoped per command for the same reason.
FULL_CORPUS_DIR="$MACHINES_DIR/machines"

# The corpus the universe actually booted (startUniverse.sh stamps it), for the
# suites that compare an engine's listing with its corpus. machine-json-listing
# compared against the full repo tree and failed on every narrower deployment;
# the hosted job already passes this (RealityEngine_Machines#126).
# A corpus ROOT (the directory containing machines/), which is what the spec
# expects: it appends machines/ itself. Default: the repo corpus.
booted_corpus_dir() {
    local stamp="$CI_DIR/.universe-engine-selection" dir=""
    [ -f "$stamp" ] && dir="$(sed -n 's/^MACHINE_CORPUS_ACTIVE_DIR=//p' "$stamp" | tail -1)"
    if [ -n "$dir" ] && [ -d "$dir/machines" ]; then printf '%s' "$dir"
    else printf '%s' "$MACHINES_DIR"; fi
}

# The corpus scope the universe booted, by name: config/<NAME>-corpus.txt, as
# startUniverse.sh stamps MACHINE_CORPUS_MANIFEST. Empty for the full corpus or
# a manifest outside config/, which have no corpus shard to be checked against.
booted_corpus_name() {
    local stamp="$CI_DIR/.universe-engine-selection" manifest="" name=""
    [ -f "$stamp" ] && manifest="$(sed -n 's/^MACHINE_CORPUS_MANIFEST=//p' "$stamp" | tail -1)"
    [ -n "$manifest" ] || return 0
    [ "$(cd "$(dirname "$manifest")" 2>/dev/null && pwd)" = "$CI_DIR/config" ] || return 0
    name="$(basename "$manifest")"
    case "$name" in *-corpus.txt) printf '%s' "${name%-corpus.txt}" ;; esac
}

run_generator_drift_checks() {
    require_node "Generator drift checks" "26.0.0" || return
    run_suite "cesgen drift check" "$CI_DIR" \
        env MACHINES_DIR="$FULL_CORPUS_DIR" node scripts/cesgen.mjs --all --check
    run_suite "cesgen-oracles drift check" "$CI_DIR" \
        env MACHINES_DIR="$FULL_CORPUS_DIR" node scripts/cesgen-oracles.mjs --check
    run_suite "semantic-guardrails dashboard drift check" "$CI_DIR" \
        python3 scripts/build-semantic-guardrails-dashboard.py --check
}

run_corpus_dimension_tests() {
    run_suite "Corpus dimension sizing unit tests" "$CI_DIR" \
        bash scripts/tests/test-corpus-dimension.sh
}

run_parity_surface_tests() {
    local label="Parity surface declaration unit tests"
    require_node "$label" "26.0.0" || return
    run_suite "$label" "$CI_DIR" npm run test:parity-surface
}

run_openclaw_adapter_tests() {
    local label="OpenClaw adapter unit/mock e2e"
    require_node "$label" "26.0.0" || return
    run_suite "$label" "$CI_DIR" npm run test:openclaw-adapter
}

run_bridge_metrics_tests() {
    local label="AI bridge metrics exporter unit tests"
    require_node "$label" "26.0.0" || return
    run_suite "$label" "$CI_DIR" npm run test:bridge-metrics
}

run_manager_builds_and_tests() {
    local min_node="26.0.0"
    local modules=(
        "visualizer/backend|Manager visualizer backend"
        "visualizer/frontend|Manager visualizer frontend"
        "perception-engine/backend|Manager PE backend"
        "perception-engine/frontend|Manager PE frontend"
    )

    repo_present "Manager" "$MGR_DIR" || return
    require_node "Manager" "$min_node" || return

    local entry rel label dir
    for entry in "${modules[@]}"; do
        rel="${entry%%|*}"; label="${entry#*|}"; dir="$MGR_DIR/$rel"
        if [ ! -f "$dir/package.json" ]; then
            skip_suite "$label" "package.json missing at $dir"
            continue
        fi
        node_modules_present "$label build" "$dir" || continue
        run_suite "$label (npm run build)" "$dir" npm run build
        case "$rel" in
            visualizer/frontend)
                run_suite "$label (vitest)" "$dir" npx vitest run ;;
            perception-engine/backend)
                run_suite "$label (jest)" "$dir" npm test ;;
        esac
    done
}

# Documentation audit: SURFACE_SPEC copies, deprecated ports, OpenAPI parity
# (including the Manager surface), wiki drift, stale blocker text.
#
# Wired here because it was wired nowhere. `audit-docs.sh` existed and nothing
# invoked it, so the committed OpenAPI specs drifted 9 routes behind
# SURFACE_SPEC and every propagated mirror went stale without a word
# (RealityEngine_CI#399). A gate reachable from nothing is the same defect as a
# generator nobody runs — this repo has now paid for that shape three times
# (Machines#115, #158, and here).
#
# Offline and cheap: it reads files and regenerates into a temp dir. No engine,
# no universe.
run_docs_audit() {
    local py
    if ! py="$(resolve_python)"; then
        skip_suite "Docs audit" "no Python >=3.11 found"
        return
    fi
    if ! "$py" -c "import yaml" >/dev/null 2>&1; then
        skip_suite "Docs audit" "pyyaml not installed (pip install pyyaml)"
        return
    fi
    run_suite "Docs audit" "$CI_DIR" bash "$CI_DIR/scripts/audit-docs.sh"
}

run_machines_offline() {
    repo_present "Machines" "$MACHINES_DIR" || return
    require_node "Machines" "26.0.0" || return
    local py
    if py="$(resolve_python)"; then
        run_suite "Machines validate" "$MACHINES_DIR" npm run validate
        run_suite "Machines validate:strict" "$MACHINES_DIR" npm run validate:strict
        # On a reused live stack, clear RE/PE audit and localAI invocation
        # ledgers before running `Machines contracts` (dynamic_validation_test.py)
        # so prior-run residue cannot contaminate live trace validation (#564).
        # No-ops cleanly when no live instance registry is reachable.
        if [ -f "$CI_DIR/scripts/reset-live-audit-before-contracts.py" ]; then
            local contracts_registry_url; contracts_registry_url="$(registry_url)"
            if ! "$py" "$CI_DIR/scripts/reset-live-audit-before-contracts.py" \
                    --registry-url "$contracts_registry_url"; then
                warn "Machines contracts pre-reset (clearAudit=true) failed against $contracts_registry_url"
                record FAIL "Machines contracts pre-reset" "clearAudit=true failed on live stack"
            fi
        fi
        run_suite "Machines contracts" "$MACHINES_DIR" "$py" -m unittest discover -s tests/contracts -p '*_test.py'
    else
        skip_suite "Machines offline" "no Python >=3.11 found"
    fi
    # JSON-Schema deployment gate: machines + registries + trigger files vs schemas/.
    # Needs ajv (Machines devDependencies); in --deployment mode a missing
    # node_modules is treated as a failure, forcing 'npm ci' before deploy.
    if node_modules_present "Machines validate:schemas" "$MACHINES_DIR"; then
        run_suite "Machines validate:schemas" "$MACHINES_DIR" npm run validate:schemas
    fi
}

run_localai_tests() {
    local label="localAIStack pytest"
    repo_present "$label" "$LOCALAI_DIR" || return
    # MACHINES_DIR means different things in different repos, and this suite is
    # where the collision bites. Here and in RealityEngine_* it names the shared
    # corpus repo; in localAIStack `core/reality_bridge` reads the same variable
    # to find its *own* data/machines (rag_corrective_cycle, medication_adherence
    # …). deploy-validate-agent.sh exports the corpus meaning for compose's
    # benefit, so under the agent every CareKit test looked for its machine in
    # RealityEngine_Machines and failed — twelve red tests that pass standalone.
    # Scoped to this one command with `env -u`, not `unset`. An earlier attempt
    # unset it in the shell and the run died 100 lines later at
    # `$MACHINES_DIR/node_modules` under `set -u` — fixing one suite's
    # environment by breaking every later suite's.
    local py_env; py_env="$(python_venv_env "$LOCALAI_DIR")"
    if [ -d "$LOCALAI_DIR/.venv" ]; then
        run_shell_suite "$label" "$LOCALAI_DIR" "$py_env && env -u MACHINES_DIR python -m pytest services/api/tests"
    elif have pytest; then
        run_suite "$label" "$LOCALAI_DIR" env -u MACHINES_DIR pytest services/api/tests
    elif have python3 && python3 -m pytest --version >/dev/null 2>&1; then
        run_suite "$label" "$LOCALAI_DIR" env -u MACHINES_DIR python3 -m pytest services/api/tests
    else
        skip_suite "$label" "pytest not found - install services/api/requirements-dev.txt"
    fi
}

# -- E2E suites -------------------------------------------------------------
run_e2e() {
    hdr "Runtime e2e suites"

    if repo_present "C++ e2e" "$CPP_DIR"; then
        if have make && { have c++ || have g++ || have clang++; }; then
            run_suite "C++ (make e2e)" "$CPP_DIR" env MACHINES_DIR="$FULL_CORPUS_DIR" make e2e
        else
            skip_suite "C++ e2e" "make or C++ compiler not found"
        fi
    fi

    if repo_present "LSP e2e" "$LSP_DIR"; then
        if have sbcl && { [ -f "$LSP_DIR/quicklisp/setup.lisp" ] || [ -f "$HOME/quicklisp/setup.lisp" ]; }; then
            run_suite "LSP (make e2e-healthkit-spezi)" "$LSP_DIR" make e2e-healthkit-spezi
        else
            skip_suite "LSP e2e" "sbcl or Quicklisp missing"
        fi
    fi

    if repo_present "Scala PE e2e" "$SCALA_DIR/perception-engine"; then
        local sbt
        if sbt="$(resolve_sbt)"; then
            # PE Makefile (and its reality-assembly dep) shell out to bare sbt;
            # forward the resolved path so make can find it off the PATH.
            run_suite "Scala PE (make e2e-healthkit-spezi)" "$SCALA_DIR/perception-engine" make e2e-healthkit-spezi SBT="$sbt"
        else
            skip_suite "Scala PE e2e" "sbt not found"
        fi
    fi

    run_playwright_e2e
    run_openclaw_smoke
    run_semantic_parity_smoke
    run_metrics_parity_smoke
    run_audit_chain_e2e
    run_openclaw_integration_e2e
}

run_playwright_e2e() {
    hdr "Live-stack Playwright suites"

    local registry_file="${RE_REGISTRY_FILE:-/tmp/re-registry/re-registry.json}"
    local registry_url; registry_url="$(registry_url)"
    local multi_engine=false

    if ! stack_healthy; then
        warn "Live stack not reachable at https://localhost:5173 plus RE/PE/backend health endpoints"
        warn "Start it first: (cd $CI_DIR && ./startUniverse.sh)"
        skip_suite "CI e2e (Playwright)" "live stack down"
        skip_suite "Machines smoke (Playwright)" "live stack down"
        skip_suite "Machines integration (Playwright)" "live stack down"
        skip_suite "Machines e2e (Playwright)" "live stack down"
        skip_suite "Manager frontend e2e (Playwright)" "live stack down"
        return
    fi
    ok "Live stack reachable - reusing running services (REUSE_SERVICES=true)"
    export REUSE_SERVICES=true
    if [ -f "$registry_file" ]; then
        multi_engine=true
    fi

    require_node "Playwright e2e" "26.0.0" || return

    if [ -d "$CI_DIR/node_modules" ]; then
        if [ "$multi_engine" = "true" ]; then
            # The single-RE specs (api, full-integration) address one named
            # instance. With several registered and none named they used to fall
            # back to the Docker stack's https://localhost:5001, which nothing
            # listens on in a native universe — 16 ECONNREFUSED failures. The
            # first instance in registry order stands in for "the RE", exactly as
            # the hosted job does (.github/workflows/e2e-tests.yml).
            local e2e_instance="${RE_E2E_INSTANCE:-}"
            if [ -z "$e2e_instance" ]; then
                e2e_instance="$(RE_REGISTRY_FILE="$registry_file" bash -c \
                    '. "$1"; registry_instance_ids' _ "$CI_DIR/scripts/lib/resolve-endpoint.sh" 2>/dev/null | head -1)"
            fi
            # The frontend's scheme comes from the instance registry: plain HTTP
            # from the native lane's Vite, HTTPS behind the Docker lane's TLS
            # proxy. Hard-coding http sent the Docker lane through nginx's
            # http->https 302, which Playwright follows as a GET, so every POST
            # /api/engines/active came back 404 (#363).
            local fe_url="${PLAYWRIGHT_BASE_URL:-}"
            if [ -z "$fe_url" ]; then
                case "$(RE_REGISTRY_FILE="$registry_file" bash -c \
                        '. "$1"; service_endpoint manager_frontend' _ "$CI_DIR/scripts/lib/resolve-endpoint.sh" 2>/dev/null)" in
                    https://*) fe_url="https://localhost:5173" ;;
                    *)         fe_url="http://localhost:5173" ;;
                esac
            fi
            run_shell_suite "CI e2e (Playwright, multi-engine)" "$CI_DIR" \
                "REUSE_SERVICES=true MULTI_ENGINE_E2E=true RE_E2E_INSTANCE='$e2e_instance' PLAYWRIGHT_BASE_URL='$fe_url' CI=true npx playwright test $CI_E2E_MULTI_ENGINE_SPECS --project=chromium --workers=1"
            # Everything else in e2e/tests/ is single-engine only. Report each
            # one rather than letting the narrowed run imply full coverage.
            local _skipped
            while IFS= read -r _skipped; do
                [ -n "$_skipped" ] || continue
                # Not run because this corpus does not exercise it — not a
                # failure of the deployment, so not scored as one (#126).
                skip_not_applicable "CI e2e: $(basename "$_skipped")" "$CI_E2E_SINGLE_ENGINE_REASON"
            done <<EOF
$(ci_e2e_single_engine_specs)
EOF
        else
            run_suite "CI e2e (Playwright)" "$CI_DIR" npx playwright test
        fi
    else
        skip_suite "CI e2e (Playwright)" "node_modules missing - run 'npm ci' in $CI_DIR"
    fi

    if [ -d "$MACHINES_DIR/node_modules" ]; then
        if [ "$multi_engine" = "true" ]; then
            local machines_env
            # Every endpoint comes from the instance registry, which the specs
            # resolve themselves (tests/support/deployed-endpoints.ts). Literal
            # *_BASE_URL values here would override it, since an explicit env
            # value wins there, so none is passed (RealityEngine_Machines#126).
            machines_env="REUSE_SERVICES=true RE_REGISTRY_URL='$registry_url' HEALTHKIT_BRIDGE_TOKEN='$BRIDGE_TOKEN_FOR_TESTS' MACHINES_CORPUS_DIR='$(booted_corpus_dir)' SKIP_GLOBAL_SETUP=true CI=true"
            run_shell_suite "Machines smoke (Playwright)" "$MACHINES_DIR" "$machines_env npm run test:smoke -- --project=chromium --workers=1"
            run_shell_suite "Machines integration (Playwright)" "$MACHINES_DIR" "$machines_env npm run test:integration -- --project=chromium --workers=1"
            run_shell_suite "Machines e2e (Playwright)" "$MACHINES_DIR" "$machines_env npm run test:e2e -- --project=chromium --workers=1"
        else
            run_suite "Machines smoke (Playwright)" "$MACHINES_DIR" npm run test:smoke
            run_suite "Machines integration (Playwright)" "$MACHINES_DIR" env HEALTHKIT_BRIDGE_TOKEN="$BRIDGE_TOKEN_FOR_TESTS" MACHINES_CORPUS_DIR="$(booted_corpus_dir)" npm run test:integration
            run_suite "Machines e2e (Playwright)" "$MACHINES_DIR" npm run test:e2e
        fi
    else
        skip_suite "Machines Playwright" "node_modules missing - run 'npm ci' in $MACHINES_DIR"
    fi

    local fe="$MGR_DIR/visualizer/frontend"
    if [ -d "$fe/node_modules" ]; then
        run_shell_suite "Manager frontend e2e (Playwright)" "$fe" \
            "npx playwright test --project=chromium --workers=1"
    else
        skip_suite "Manager frontend e2e (Playwright)" "node_modules missing - run 'npm ci' in $fe"
    fi
}

summary() {
    hdr "Summary"
    local pass=0 fail=0 skip=0 entry status rest label note
    for entry in "${RESULTS[@]}"; do
        status="${entry%%|*}"; rest="${entry#*|}"; label="${rest%%|*}"; note="${rest#*|}"
        case "$status" in
            PASS) ok   "$label"; pass=$((pass+1));;
            FAIL) warn "$label  ($note)"; fail=$((fail+1));;
            SKIP) info "$label  - skipped: $note"; skip=$((skip+1));;
        esac
    done
    echo -e "\n${BOLD}Totals:${NC} ${GREEN}$pass passed${NC}, ${RED}$fail failed${NC}, ${YELLOW}$skip skipped${NC}"
    if [ "$DEPLOYMENT_MODE" = "true" ]; then
        echo -e "${BOLD}Deployment mode:${NC} skipped suites are recorded as failures, except those not applicable to this footprint"
    fi
    [ "$fail" -eq 0 ]
}

print_list() {
    cat <<EOF

Unit/build/offline:
  _CPP       make all; make test
  _LSP       make build; make test
  _Scala     sbt test; perception-engine make compile; make test
  _Manager   npm run build for visualizer/backend, visualizer/frontend,
             perception-engine/backend, perception-engine/frontend; plus frontend Vitest and PE backend Jest
  _Machines  validate; validate:strict; contracts
  localAIStack pytest services/api/tests

E2E:
  _CPP       make e2e
  _LSP       make e2e-healthkit-spezi
  _Scala     perception-engine make e2e-healthkit-spezi
  _CI        Playwright e2e against live stack
  _Machines  smoke, integration, e2e Playwright against live stack
  _Manager   visualizer frontend Playwright against live stack
  OpenClaw   healthz + /v1/models smoke when gateway is running
  OpenClaw   PE integration e2e when a PE is running at https://localhost:3004

Modes:
  --unit (default), --e2e, --all, --deployment (strict --all), --list
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --unit) MODE="unit" ;;
        --e2e) MODE="e2e" ;;
        --all) MODE="all" ;;
        --deployment) MODE="all"; DEPLOYMENT_MODE="true" ;;
        --list) MODE="list" ;;
        -h|--help)
            sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) warn "Unknown option: $1"; echo "Try --help"; exit 2 ;;
    esac
    shift
done

[ "$DEPLOYMENT_MODE" = "1" ] && DEPLOYMENT_MODE="true"

if [ "$MODE" = "list" ]; then
    echo -e "${BOLD}RealityEngine - unified test runner${NC}  (workspace: $WS)"
    print_list
    exit 0
fi

echo -e "${BOLD}RealityEngine - unified test runner${NC}  (workspace: $WS)"
[ "$DEPLOYMENT_MODE" = "true" ] && info "Deployment mode enabled: skipped suites fail the run"

case "$MODE" in
    unit) run_unit ;;
    e2e)  run_e2e ;;
    all)  run_unit; run_e2e ;;
esac

summary
