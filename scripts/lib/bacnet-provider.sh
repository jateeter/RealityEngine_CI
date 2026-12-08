# shellcheck shell=bash
# BACnet is an independently owned simulated plant/source provider, like the
# externally owned MQTT broker. Attaching never stops or rebuilds that provider.
bacnet_resolve_repo() {
    local root="$1"
    if [ -n "${BACNET_REPO_DIR:-}" ]; then printf '%s\n' "$BACNET_REPO_DIR"
    elif [ -d "$root/../localBACnetStack" ]; then printf '%s\n' "$root/../localBACnetStack"
    else printf '%s\n' "$root/../localBACnetSstack"; fi
}

bacnet_prepare() {
    [ "${BACNET_ENABLED:-false}" = true ] || return 0
    BACNET_REPO_DIR="$(bacnet_resolve_repo "$CI_DIR")"
    local helper="$BACNET_REPO_DIR/integration/realityengine/universe.py"
    [ -f "$helper" ] || { echo "BACnet provider contract missing: $helper" >&2; return 1; }
    export BACNET_REPO_DIR BACNET_ENABLED
    python3 "$helper" describe >/dev/null || return 1
    if [ -n "${BACNET_MANAGED_CONFIG:-}" ] && [ "${BACNET_MANAGED_STARTED:-false}" != true ]; then
        [ -z "${BACNET_MCP_URL:-}" ] || { echo 'Choose managed config or external BACnet URL, not both' >&2; return 1; }
        "${BACNET_PYTHON:-python3.15}" "$CI_DIR/scripts/bacnet-service.py" validate --config "$BACNET_MANAGED_CONFIG" >/dev/null || return 1
        [ -n "${BACNET_CA_FILE:-}" ] && [ -n "${BACNET_CLIENT_CERT_FILE:-}" ] && [ -n "${BACNET_CLIENT_KEY_FILE:-}" ] || {
            echo 'Managed BACnet needs explicit caller TLS material; no control-key inference' >&2; return 1;
        }
        export BACNET_CONNECTION_STATE=PLANNED_MANAGED_TEST_ONLY
        return 0
    fi
    if [ -z "${BACNET_MCP_URL:-}" ]; then
        # Source delivery and agent actuation are separate unqualified paths.
        export BACNET_CONNECTION_STATE=REGISTERED_NOT_RUNNING
        return 0
    fi
    python3 - "$BACNET_MCP_URL" "$BACNET_REPO_DIR" <<'PY'
import sys
sys.path.insert(0,sys.argv[2]+'/integration/realityengine')
from universe import validate_url
validate_url(sys.argv[1])
PY
    [ "${DRY_RUN:-false}" = true ] && { export BACNET_CONNECTION_STATE=PLANNED; return 0; }
    [ -n "${BACNET_CA_FILE:-}" ] && [ -n "${BACNET_CLIENT_CERT_FILE:-}" ] && [ -n "${BACNET_CLIENT_KEY_FILE:-}" ] || {
        echo 'BACnet agent attachment needs BACNET_CA_FILE, BACNET_CLIENT_CERT_FILE and BACNET_CLIENT_KEY_FILE' >&2; return 1;
    }
    # Capabilities only. This does not invoke controls or claim BACnet readback.
    python3 "$helper" probe --url "$BACNET_MCP_URL" --ca "$BACNET_CA_FILE" \
        --cert "$BACNET_CLIENT_CERT_FILE" --key "$BACNET_CLIENT_KEY_FILE" >/dev/null || return 1
    export BACNET_CONNECTION_STATE=CONNECTED_NOT_BACNET_QUALIFIED
}

# An attached external provider is never stopped. Managed operation is explicit,
# uses an isolated native PE configured by the operator, and records its owner.
bacnet_ownership_path() {
    if [ -n "${BACNET_OWNERSHIP_FILE:-}" ]; then printf '%s\n' "$BACNET_OWNERSHIP_FILE"; return; fi
    python3 - "$CI_DIR" "${UNIVERSE_MANIFEST:-/tmp/universe-manifest.json}" <<'PY'
import hashlib,os,sys,tempfile
from pathlib import Path
key=hashlib.sha256((sys.argv[1]+'\0'+sys.argv[2]).encode()).hexdigest()[:20]
print(Path(tempfile.gettempdir())/('re-bacnet-universe-'+str(os.getuid()))/(key+'.json'))
PY
}

bacnet_start_managed() {
    [ "${BACNET_ENABLED:-false}" = true ] || return 0
    [ -n "${BACNET_MANAGED_CONFIG:-}" ] || return 0
    [ "${BACNET_MANAGED_STARTED:-false}" = true ] && return 0
    [ "${DRY_RUN:-false}" = true ] && return 0
    local result
    BACNET_OWNERSHIP_FILE="$(bacnet_ownership_path)"
    result="$("${BACNET_PYTHON:-python3.15}" "$CI_DIR/scripts/lib/bacnet_universe.py" start \
        --config "$BACNET_MANAGED_CONFIG" --receipt "$BACNET_OWNERSHIP_FILE")" || return 1
    BACNET_MCP_URL="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["mcpUrl"])' <<<"$result")" || return 1
    export BACNET_OWNERSHIP_FILE BACNET_MCP_URL BACNET_MANAGED_STARTED=true
    # Verify the selected caller's actual mTLS discovery; startup is not authority.
    if ! bacnet_prepare; then bacnet_stop_managed || true; return 1; fi
}

bacnet_stop_managed() {
    local receipt
    receipt="$(bacnet_ownership_path)"
    [ -f "$receipt" ] || return 0
    "${BACNET_PYTHON:-python3.15}" "$CI_DIR/scripts/lib/bacnet_universe.py" stop --receipt "$receipt"
}
