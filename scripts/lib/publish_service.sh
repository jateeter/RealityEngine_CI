#!/usr/bin/env bash
# Bounded-retry service publication helper for startUniverse.sh (#984).
#
# Probes <probe-url> until it responds or <timeout_s> elapses, then publishes
# <url-to-publish> under <name> in the instance registry. Never fails silently:
# on expiry it warns loudly when PUBLISH_WARN_ONLY=true, or calls the failure
# callback (default: return 1) in strict mode.
#
# Callers may override:
#   _publish_probe_fn   <probe-url>          (return 0 when healthy)
#   _publish_set_fn     <name> <url>         (publish to registry)
#   _publish_warn_fn    <message>            (record warning under warn-only)
#   _publish_fail_fn    <message>            (abort start in strict mode)
#   _publish_sleep_fn   <seconds>            (override for fast unit tests)
#   _publish_now_fn                          (print integer epoch seconds)

publish_service_if_up() {
    local name="$1"
    local url="$2"
    local probe_url="$3"
    local timeout_s="${4:-${PUBLISH_IF_UP_TIMEOUT_SECONDS:-60}}"
    local interval_s="${5:-${PUBLISH_IF_UP_INTERVAL_SECONDS:-2}}"
    local warn_only="${PUBLISH_WARN_ONLY:-false}"
    local probe_fn="${_publish_probe_fn:-_publish_default_probe}"
    local set_fn="${_publish_set_fn:-registry_set_service}"
    local warn_fn="${_publish_warn_fn:-_publish_default_warn}"
    local fail_fn="${_publish_fail_fn:-_publish_default_fail}"
    local sleep_fn="${_publish_sleep_fn:-sleep}"
    local now_fn="${_publish_now_fn:-_publish_default_now}"

    local start_ts now_ts elapsed
    start_ts="$("$now_fn")"

    while true; do
        if "$probe_fn" "$probe_url"; then
            "$set_fn" "$name" "$url"
            return 0
        fi
        now_ts="$("$now_fn")"
        elapsed=$((now_ts - start_ts))
        if [ "$elapsed" -ge "$timeout_s" ]; then
            local msg="$name ($probe_url) did not respond within ${timeout_s}s — left unpublished in the instance registry (#984)"
            if [ "$warn_only" = true ]; then
                "$warn_fn" "$msg"
                return 0
            fi
            "$fail_fn" "$msg; pass --warn-only to continue with a warning"
            return 1
        fi
        "$sleep_fn" "$interval_s"
    done
}

_publish_default_now() {
    date +%s
}

_publish_default_probe() {
    local probe_url="$1"
    case "$probe_url" in
        https://*)
            if declare -F lane_tls_enabled >/dev/null 2>&1 && lane_tls_enabled; then
                lane_curl_get "$probe_url" -sf --max-time 3 -o /dev/null >/dev/null 2>&1
                return $?
            fi
            ;;
    esac
    curl -sf --max-time 3 "$probe_url" >/dev/null 2>&1
}

_publish_default_warn() {
    printf 'WARNING: %s\n' "$1" >&2
}

_publish_default_fail() {
    printf 'ERROR: %s\n' "$1" >&2
    return 1
}
