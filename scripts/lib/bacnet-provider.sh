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
