#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# test-mqtt-yuma.sh — End-to-end MQTT integration test using the Yuma
# agriculture broker (yuma.lateraledge.cloud:1883).
#
# Flow:
#   1  Check PE is healthy
#   2  Load mappings (file → PE example → inline default)
#   3  Enable MQTT bridge via POST /api/mqtt/enable
#   4  Poll GET /api/mqtt/status until connected (--timeout-connect seconds)
#   5  Poll GET /api/sources until Yuma sensor IDs appear (--timeout-sources s)
#   5b Poll GET /api/mqtt/status until the bridge has mapped a message
#      (--timeout-ingress s): sources are declared at enable (#1199), so their
#      presence says nothing about ingress, and the snapshot must not be read
#      before the broker's cadence has had a chance to deliver; then, bounded by
#      --timeout-push, until the pending debounced push has fired
#   6  Report pass/fail with per-sensor detail
#
# Usage:
#   ./scripts/test-mqtt-yuma.sh [options]
#
# Options:
#   --pe-url URL          PE base URL  (default: https://localhost:3004)
#   --broker-url URL      MQTT broker  (default: mqtt://yuma.lateraledge.cloud:1883)
#   --mappings PATH       Path to mappings JSON file; if omitted, the script
#                         tries ../RealityEngine_CPP/config/mqtt-mappings.yuma.json
#                         then falls back to GET /api/mqtt/example from the PE
#   --username USER       MQTT username (optional)
#   --password PASS       MQTT password (optional)
#   --timeout-connect N   Seconds to wait for broker connection (default: 30)
#   --timeout-sources N   Seconds to wait for Yuma sources to appear (default: 60)
#   --timeout-ingress N   Seconds to wait for the first mapped message (default: 120;
#                         Yuma devices published about once per 35 s on 2026-12-29)
#   --timeout-push N      Seconds to wait, after the first mapped message, for the
#                         debounced push it scheduled (default: 10; debounceMs is 250)
#   --report-json PATH    Write a machine-readable report
#   --skip-enable         Skip POST /api/mqtt/enable (bridge already configured)
#   --verbose             Print each HTTP response body
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CPP_DIR="$CI_DIR/../RealityEngine_CPP"

# ── Defaults ─────────────────────────────────────────────────────────────────
PE_URL="https://localhost:3004"
BROKER_URL="mqtt://yuma.lateraledge.cloud:1883"
MAPPINGS_PATH=""
MQTT_USERNAME="${MQTT_USERNAME:-}"
MQTT_PASSWORD="${MQTT_PASSWORD:-}"
TIMEOUT_CONNECT=30
TIMEOUT_SOURCES=60
TIMEOUT_INGRESS=120
TIMEOUT_PUSH=10
REPORT_JSON=""
SKIP_ENABLE=false
VERBOSE=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --pe-url=*)           PE_URL="${1#*=}";            shift ;;
    --pe-url)             PE_URL="$2";                 shift 2 ;;
    --broker-url=*)       BROKER_URL="${1#*=}";        shift ;;
    --broker-url)         BROKER_URL="$2";             shift 2 ;;
    --mappings=*)         MAPPINGS_PATH="${1#*=}";     shift ;;
    --mappings)           MAPPINGS_PATH="$2";          shift 2 ;;
    --username=*)         MQTT_USERNAME="${1#*=}";     shift ;;
    --username)           MQTT_USERNAME="$2";          shift 2 ;;
    --password=*)         MQTT_PASSWORD="${1#*=}";     shift ;;
    --password)           MQTT_PASSWORD="$2";          shift 2 ;;
    --timeout-connect=*)  TIMEOUT_CONNECT="${1#*=}";   shift ;;
    --timeout-connect)    TIMEOUT_CONNECT="$2";        shift 2 ;;
    --timeout-sources=*)  TIMEOUT_SOURCES="${1#*=}";   shift ;;
    --timeout-sources)    TIMEOUT_SOURCES="$2";        shift 2 ;;
    --timeout-ingress=*)  TIMEOUT_INGRESS="${1#*=}";   shift ;;
    --timeout-ingress)    TIMEOUT_INGRESS="$2";        shift 2 ;;
    --timeout-push=*)     TIMEOUT_PUSH="${1#*=}";      shift ;;
    --timeout-push)       TIMEOUT_PUSH="$2";           shift 2 ;;
    --report-json=*)      REPORT_JSON="${1#*=}";       shift ;;
    --report-json)        REPORT_JSON="$2";            shift 2 ;;
    --skip-enable)        SKIP_ENABLE=true;            shift ;;
    --verbose)            VERBOSE=true;                shift ;;
    -h|--help)
      sed -n '/^# ─/,/^# ─/p' "$0" | head -40
      exit 0 ;;
    *) echo "Unknown argument: $1"; exit 2 ;;
  esac
done

# ── Colours ───────────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; CYAN='\033[0;36m'
BOLD='\033[1m'; NC='\033[0m'
ok()   { echo -e "${GREEN}✓${NC} $*"; }
info() { echo -e "${YELLOW}ℹ${NC} $*"; }
warn() { echo -e "${RED}⚠${NC} $*"; }
hdr()  { echo -e "\n${CYAN}${BOLD}─── $* ───${NC}"; }

PASS=0; FAIL=0; ERRORS=()
MAPPINGS_SOURCE=""
MAPPING_COUNT=0
RESP_COUNT=""
STATUS_JSON="{}"
FINAL_STATUS="{}"
CONNECTED=false
BROKER_ACTUAL=""
MSG_RX=""
EXPECTED_COUNT=0
MQTT_COUNT=0
SOURCES_FOUND=false
FAILURE_STAGE=""

check_pass() { PASS=$((PASS+1)); ok "$*"; }
check_fail() { FAIL=$((FAIL+1)); ERRORS+=("$*"); [ -z "$FAILURE_STAGE" ] && FAILURE_STAGE="$*"; warn "$*"; }

write_report() {
  local status="$1"
  [ -n "$REPORT_JSON" ] || return 0
  mkdir -p "$(dirname "$REPORT_JSON")"
  local errors_file
  errors_file=$(mktemp /tmp/yuma-report-errors.XXXXXX)
  printf '%s\n' "${ERRORS[@]}" > "$errors_file"
  python3 - "$REPORT_JSON" "$errors_file" "$status" "$PE_URL" "$BROKER_URL" "$MAPPINGS_SOURCE" "$MAPPING_COUNT" \
    "$RESP_COUNT" "$CONNECTED" "$BROKER_ACTUAL" "$MSG_RX" "$EXPECTED_COUNT" "$MQTT_COUNT" "$SOURCES_FOUND" \
    "$PASS" "$FAIL" "$FAILURE_STAGE" "$STATUS_JSON" "$FINAL_STATUS" <<'PYEOF'
import json
import sys
from pathlib import Path

(
    report_path,
    errors_path,
    status,
    pe_url,
    broker_url,
    mappings_source,
    mapping_count,
    enable_mapping_count,
    connected,
    broker_actual,
    messages_received,
    expected_count,
    mqtt_count,
    sources_found,
    passed,
    failed,
    failure_stage,
    status_json,
    final_status_json,
) = sys.argv[1:]

def parse_json(raw):
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {"raw": raw}

def maybe_int(value):
    return int(value) if str(value).isdigit() else value

errors = [line for line in Path(errors_path).read_text(encoding="utf-8").splitlines() if line.strip()]
payload = {
    "status": status,
    "peUrl": pe_url,
    "brokerUrl": broker_url,
    "mappings": {
        "source": mappings_source,
        "count": maybe_int(mapping_count),
        "enableAcceptedCount": maybe_int(enable_mapping_count),
    },
    "broker": {
        "connected": connected == "true",
        "actualUrl": broker_actual,
        "messagesReceived": maybe_int(messages_received),
        "status": parse_json(status_json),
    },
    "sources": {
        "found": sources_found == "true",
        "expectedMappingCount": maybe_int(expected_count),
        "observedMqttSourceCount": maybe_int(mqtt_count),
    },
    "checks": {
        "passed": int(passed),
        "failed": int(failed),
        "failureStage": failure_stage,
        "errors": errors,
    },
    "finalStatus": parse_json(final_status_json),
}
Path(report_path).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PYEOF
  rm -f "$errors_file"
}

die()  { echo -e "\n${RED}✗  FATAL:${NC} $*\n"; FAIL=$((FAIL+1)); ERRORS+=("$*"); [ -z "$FAILURE_STAGE" ] && FAILURE_STAGE="$*"; write_report "failed"; exit 1; }

# curl wrapper. Lane TLS (#668): under RE_TLS=on every PE route but the device
# routes requires a client certificate, so the PE calls present the harness's
# (RE_HARNESS_TLS_*, exported by lane_tls_init) and trust the lane CA through the
# lane's TLS 1.3 curl. No unverified fallback. Off the lane, as before.
PE_CURL=(curl -sk)
if [ "${RE_TLS:-off}" = on ]; then
  # shellcheck source=lib/lane-tls.sh
  . "$CI_DIR/scripts/lib/lane-tls.sh"
  for v in RE_HARNESS_TLS_CA RE_HARNESS_TLS_CERT RE_HARNESS_TLS_KEY; do
    [ -f "${!v:-}" ] || { echo "RE_TLS=on but $v is unset or not a file" >&2; exit 1; }
  done
  PE_CURL=("$(lane_curl)" -s --tlsv1.3 --cacert "$RE_HARNESS_TLS_CA" --cert "$RE_HARNESS_TLS_CERT" --key "$RE_HARNESS_TLS_KEY")
fi
_curl() { "${PE_CURL[@]}" --max-time 10 "$@"; }

# ── 1 · PE health ─────────────────────────────────────────────────────────────
hdr "1 · PE health  $PE_URL"

PE_HEALTH=$(_curl "$PE_URL/api/health" 2>/dev/null || true)
if echo "$PE_HEALTH" | python3 -c \
    "import json,sys; d=json.load(sys.stdin); exit(0 if d.get('ok') or d.get('status') in ('ok','healthy') or d.get('healthy') else 1)" \
    2>/dev/null; then
  check_pass "PE /api/health: OK"
else
  die "PE not healthy at $PE_URL/api/health — start the stack first"
fi

# ── 2 · Load mappings ─────────────────────────────────────────────────────────
hdr "2 · Mappings"

MAPPINGS_JSON=""

# Priority 1: explicit file
if [ -n "$MAPPINGS_PATH" ]; then
  [ -f "$MAPPINGS_PATH" ] || die "Mappings file not found: $MAPPINGS_PATH"
  MAPPINGS_JSON=$(cat "$MAPPINGS_PATH")
  MAPPINGS_SOURCE="$MAPPINGS_PATH"
  ok "Mappings loaded from file: $MAPPINGS_PATH"

# Priority 2: CPP repo sibling
elif [ -f "$CPP_DIR/config/mqtt-mappings.yuma.json" ]; then
  MAPPINGS_JSON=$(cat "$CPP_DIR/config/mqtt-mappings.yuma.json")
  MAPPINGS_SOURCE="$CPP_DIR/config/mqtt-mappings.yuma.json"
  ok "Mappings loaded from CPP repo: mqtt-mappings.yuma.json"

# Priority 3: PE bundled example (Yuma agriculture)
else
  info "Fetching bundled Yuma example from PE GET /api/mqtt/example..."
  MAPPINGS_JSON=$(_curl "$PE_URL/api/mqtt/example" 2>/dev/null || true)
  if echo "$MAPPINGS_JSON" | python3 -c \
      "import json,sys; d=json.load(sys.stdin); assert d.get('mappings') or d.get('rules')" \
      2>/dev/null; then
    MAPPING_COUNT=$(echo "$MAPPINGS_JSON" | python3 -c \
      "import json,sys; d=json.load(sys.stdin); print(len(d.get('mappings', d.get('rules', []))))" \
      2>/dev/null || echo "?")
    MAPPINGS_SOURCE="$PE_URL/api/mqtt/example"
    ok "Mappings loaded from PE example endpoint ($MAPPING_COUNT rules)"
  else
    die "Could not load Yuma mappings — provide --mappings=PATH or add RealityEngine_CPP sibling"
  fi
fi

MAPPING_COUNT=$(echo "$MAPPINGS_JSON" | python3 -c \
  "import json,sys; d=json.load(sys.stdin); print(len(d.get('mappings', d.get('rules', []))))" \
  2>/dev/null || echo "?")

# Derive expected sensor IDs from mappings (sensorIdTemplate values, no wildcards)
EXPECTED_IDS=$(echo "$MAPPINGS_JSON" | python3 -c "
import json, sys
d = json.load(sys.stdin)
rules = d.get('mappings', d.get('rules', []))
ids = []
for r in rules:
    tpl = r.get('sensorIdTemplate', '')
    # skip wildcard templates (contain {N} capture groups) — they're dynamic
    if '{' not in tpl:
        ids.append(tpl)
for i in ids:
    print(i)
" 2>/dev/null || true)

# ── 3 · Enable / verify bridge ────────────────────────────────────────────────
hdr "3 · MQTT bridge enable"

if [ "$SKIP_ENABLE" = false ]; then
  info "Calling POST /api/mqtt/enable (broker: $BROKER_URL, mappings: $MAPPING_COUNT rules)..."

  # Build enable body — write mappings to a temp file to avoid shell quoting issues
  _MAPPINGS_TMP=$(mktemp /tmp/yuma-mappings.XXXXXX.json)
  printf '%s' "$MAPPINGS_JSON" > "$_MAPPINGS_TMP"
  ENABLE_BODY=$(python3 - "$_MAPPINGS_TMP" "$BROKER_URL" "$MQTT_USERNAME" "$MQTT_PASSWORD" <<'PYEOF'
import json, sys
mappings = json.loads(open(sys.argv[1]).read())
body = {"brokerUrl": sys.argv[2], "mappings": mappings}
if sys.argv[3]: body["username"] = sys.argv[3]
if sys.argv[4]: body["password"] = sys.argv[4]
print(json.dumps(body))
PYEOF
)
  rm -f "$_MAPPINGS_TMP"

  ENABLE_RESP=$(_curl -X POST "$PE_URL/api/mqtt/enable" \
    -H "Content-Type: application/json" \
    -d "$ENABLE_BODY" 2>/dev/null || true)

  [ "$VERBOSE" = true ] && echo "  enable response: $ENABLE_RESP"

  if echo "$ENABLE_RESP" | python3 -c \
      "import json,sys; d=json.load(sys.stdin); exit(0 if d.get('success') or d.get('enabled') else 1)" \
      2>/dev/null; then
    RESP_COUNT=$(echo "$ENABLE_RESP" | python3 -c \
      "import json,sys; print(json.load(sys.stdin).get('mappings','?'))" 2>/dev/null || echo "?")
    check_pass "MQTT enable accepted ($RESP_COUNT mapping rules loaded)"
    # Surface any overlap warnings
    RESP_WARNS=$(echo "$ENABLE_RESP" | python3 -c \
      "import json,sys; w=json.load(sys.stdin).get('warnings',[]); [print(' ',x) for x in w]" \
      2>/dev/null || true)
    [ -n "$RESP_WARNS" ] && warn "Mapping warnings:\n$RESP_WARNS"
  else
    ERR=$(echo "$ENABLE_RESP" | python3 -c \
      "import json,sys; print(json.load(sys.stdin).get('error','unknown error'))" 2>/dev/null || echo "$ENABLE_RESP")
    die "POST /api/mqtt/enable failed: $ERR"
  fi
else
  info "Skipping enable (--skip-enable); checking existing bridge status..."
fi

# ── 4 · Poll for broker connection ────────────────────────────────────────────
hdr "4 · Broker connection  (timeout: ${TIMEOUT_CONNECT}s)"

n=0
while [ "$n" -lt "$TIMEOUT_CONNECT" ]; do
  STATUS_JSON=$(_curl "$PE_URL/api/mqtt/status" 2>/dev/null || true)
  [ "$VERBOSE" = true ] && echo "  status: $STATUS_JSON"
  IS_CONN=$(echo "$STATUS_JSON" | python3 -c \
    "import json,sys; d=json.load(sys.stdin); print('true' if d.get('connected') else 'false')" \
    2>/dev/null || echo "false")
  if [ "$IS_CONN" = "true" ]; then
    CONNECTED=true; break
  fi
  echo -n "."; sleep 2; n=$((n+2))
done
echo ""

if [ "$CONNECTED" = true ]; then
  BROKER_ACTUAL=$(echo "$STATUS_JSON" | python3 -c \
    "import json,sys; d=json.load(sys.stdin); print(d.get('brokerUrl') or d.get('broker',{}).get('url','?'))" 2>/dev/null || echo "?")
  MSG_RX=$(echo "$STATUS_JSON" | python3 -c \
    "import json,sys; d=json.load(sys.stdin); b=d.get('bridge',d.get('stats',d)); print(b.get('messagesReceived','?'))" \
    2>/dev/null || echo "?")
  check_pass "Broker connected: $BROKER_ACTUAL  (messages received: $MSG_RX)"
else
  IS_ENABLED=$(echo "$STATUS_JSON" | python3 -c \
    "import json,sys; print(json.load(sys.stdin).get('enabled','?'))" 2>/dev/null || echo "?")
  check_fail "Broker not connected after ${TIMEOUT_CONNECT}s (enabled=$IS_ENABLED, broker=$BROKER_URL)"
  warn "Bridge may need credentials (--username / --password) or the broker is unreachable"
fi

# ── 5 · Poll for Yuma sensor sources ─────────────────────────────────────────
# PE auto-creates sources named mqtt:<topic> for each mapping rule that fires.
# We poll /api/sources and count how many have an mqtt: prefix, then show
# which mapping offsets are covered and their current values.
hdr "5 · Yuma sensor sources  (timeout: ${TIMEOUT_SOURCES}s)"

# Derive expected offsets from mappings (written to temp file for Python)
_MAPPINGS_TMP2=$(mktemp /tmp/yuma-mappings-check.XXXXXX.json)
printf '%s' "$MAPPINGS_JSON" > "$_MAPPINGS_TMP2"
EXPECTED_COUNT=$(python3 - "$_MAPPINGS_TMP2" <<'PYEOF'
import json, sys
d = json.loads(open(sys.argv[1]).read())
print(len(d.get('mappings', d.get('rules', []))))
PYEOF
)
rm -f "$_MAPPINGS_TMP2"

n=0
_SOURCES_TMP=$(mktemp /tmp/yuma-sources.XXXXXX.json)

while [ "$n" -lt "$TIMEOUT_SOURCES" ]; do
  _src=$(_curl "$PE_URL/api/sources" 2>/dev/null || true)
  if [ -n "$_src" ]; then
    printf '%s' "$_src" > "$_SOURCES_TMP"
    MQTT_COUNT=$(python3 -c "
import json
ss = json.loads(open('$_SOURCES_TMP').read()).get('sources', [])
# PE names MQTT sources as 'mqtt:<topic>' or matches known Yuma topic fragments
n = sum(1 for s in ss if s.get('name','').startswith('mqtt:') or 'LATERAL/' in s.get('name',''))
print(n)
" 2>/dev/null || echo 0)
    if [ "$MQTT_COUNT" -gt 0 ]; then
      SOURCES_FOUND=true
      break
    fi
  fi
  echo -n "."; sleep 3; n=$((n+3))
done
echo ""

if [ "$SOURCES_FOUND" = true ]; then
  check_pass "MQTT sensor sources auto-created: $MQTT_COUNT / $EXPECTED_COUNT mapping rules"
  # Show per-source detail
  python3 -c "
import json
ss = json.loads(open('$_SOURCES_TMP').read()).get('sources', [])
mqtt = [s for s in ss if s.get('name','').startswith('mqtt:') or 'LATERAL/' in s.get('name','')]
# Group by topic
topics = {}
for s in mqtt:
    t = s.get('name','?')
    topics.setdefault(t, []).append(s)
for topic, srcs in sorted(topics.items()):
    offsets = sorted(s.get('region',{}).get('offset','?') for s in srcs)
    print(f'  {topic}')
    print(f'    offsets: {offsets}')
" 2>/dev/null || true
else
  check_fail "No MQTT sensor sources appeared after ${TIMEOUT_SOURCES}s (broker connected=$CONNECTED)"
  if [ "$CONNECTED" = true ]; then
    warn "Broker connected but no messages received on subscribed topics yet"
    warn "Yuma devices may not be publishing — data may arrive later"
  fi
fi
rm -f "$_SOURCES_TMP"

# ── 5b · First mapped message ────────────────────────────────────────────────
# Since declare-at-enable (#1199) every mapped source exists the moment the bridge
# is enabled, so step 5 returns at once. Reading the snapshot then measured how
# fast this script ran, not what the bridge received: on 2026-12-29
# (v004-live-20261229e) cpp-1 caught 9 messages and the four others none, and
# mqtt-parity's silent-voter rule failed on a window of a few seconds. Wait for
# ingress, bounded; reaching the bound is a warning here, and whether a silent
# voter is a disagreement stays verify-mqtt-parity.py's decision.
hdr "5b · First mapped message  (timeout: ${TIMEOUT_INGRESS}s)"
mapped_now() {
  _curl "$PE_URL/api/mqtt/status" 2>/dev/null | python3 -c "
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print(0); sys.exit()
b = d.get('bridge', d.get('stats', d))
v = b.get('messagesMapped', 0) if isinstance(b, dict) else 0
print(v if isinstance(v, int) else 0)
" 2>/dev/null || echo 0
}
pushes_now() {
  _curl "$PE_URL/api/mqtt/status" 2>/dev/null | python3 -c "
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print(0); sys.exit()
b = d.get('bridge', d.get('stats', d))
v = b.get('pushesTriggered') if isinstance(b, dict) else None
print('none' if v is None else (v if isinstance(v, int) else 0))
" 2>/dev/null || echo 0
}
INGRESS_MAPPED=0
n=0
if [ "$CONNECTED" = true ]; then
  while [ "$n" -lt "$TIMEOUT_INGRESS" ]; do
    INGRESS_MAPPED=$(mapped_now)
    [ "$INGRESS_MAPPED" -gt 0 ] && break
    echo -n "."; sleep 3; n=$((n+3))
  done
  echo ""
  if [ "$INGRESS_MAPPED" -gt 0 ]; then
    ok "First mapped message after ~${n}s (messagesMapped=$INGRESS_MAPPED)"
    # A debounced push fires debounceMs (250 by default) after the last mapped
    # message. Snapshotting at the first mapped message can land inside that
    # window: on 2026-12-29 (v004-live-20261229g) lsp-1 mapped at
    # 16:18:40.894, was read at 16:18:41 with pushesTriggered=0, and failed
    # mqtt-parity's pushesTriggered >= 1 invariant while the four others,
    # mapped earlier, had pushed. Let the pending push fire, bounded. A
    # bridge that does not report pushesTriggered is not waited on.
    p=0
    PUSHED=$(pushes_now)
    while [ "$PUSHED" = 0 ] && [ "$p" -lt "$TIMEOUT_PUSH" ]; do
      sleep 1; p=$((p+1))
      PUSHED=$(pushes_now)
    done
    case "$PUSHED" in
      none) ;;
      0) warn "messagesMapped=$INGRESS_MAPPED but no push within ${TIMEOUT_PUSH}s (mqtt-parity judges the invariant)" ;;
      *) ok "Push fired ~${p}s after the first mapped message (pushesTriggered=$PUSHED)" ;;
    esac
  else
    warn "No message mapped within ${TIMEOUT_INGRESS}s; the broker may be quiet (mqtt-parity judges a silent voter)"
  fi
else
  warn "Broker not connected; skipping the ingress wait"
fi

# ── 6 · Final status snapshot ────────────────────────────────────────────────
hdr "6 · Final MQTT status snapshot"

FINAL_STATUS=$(_curl "$PE_URL/api/mqtt/status" 2>/dev/null || true)
echo "$FINAL_STATUS" | python3 -c "
import json, sys
d = json.load(sys.stdin)
b = d.get('bridge', d.get('stats', d))
broker_url = d.get('brokerUrl') or d.get('broker', {}).get('url', '—')
print(f'  enabled:           {d.get(\"enabled\")}')
print(f'  connected:         {d.get(\"connected\")}')
print(f'  brokerUrl:         {broker_url}')
print(f'  messagesReceived:  {b.get(\"messagesReceived\", \"?\")}')
print(f'  messagesMapped:    {b.get(\"messagesMapped\", \"?\")}')
print(f'  messagesRejected:  {b.get(\"messagesRejected\", \"?\")}')
print(f'  pushesTriggered:   {b.get(\"pushesTriggered\", \"?\")}')
" 2>/dev/null || true

# ── Summary ───────────────────────────────────────────────────────────────────
echo ""
echo "════════════════════════════════════════════════════════════════════"
echo "  MQTT Yuma E2E Test  —  $PASS passed, $FAIL failed"
echo "════════════════════════════════════════════════════════════════════"

if [ "${#ERRORS[@]}" -gt 0 ]; then
  echo ""
  for e in "${ERRORS[@]}"; do
    echo -e "  ${RED}✗${NC} $e"
  done
  echo ""
  write_report "failed"
  exit 1
else
  echo ""
  echo -e "  ${GREEN}All checks passed.${NC}"
  echo ""
  write_report "passed"
  exit 0
fi
