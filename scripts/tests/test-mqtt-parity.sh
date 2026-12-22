#!/usr/bin/env bash
# Unit tests for scripts/verify-mqtt-parity.py and regression-test.sh's
# mqtt-parity stage (RealityEngine_CI#317, #520).
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PASS=0
FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }

echo "mqtt-parity (#317)"

python3 - "$CI_DIR/scripts/verify-mqtt-parity.py" "$TMP" <<'PY'
import importlib.util, json, pathlib, sys

spec = importlib.util.spec_from_file_location("vmp", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

def mk_report(count=4, accepted=4, connected=True, mapped=3, pushed=2, obs=2):
    return {
        "status": "passed",
        "mappings": {"count": count, "enableAcceptedCount": accepted},
        "broker": {"connected": connected},
        "sources": {"observedMqttSourceCount": obs},
        "finalStatus": {"stats": {"messagesMapped": mapped, "pushesTriggered": pushed}},
    }

# 1. Live on-change traffic varies in delivery counts across engines (#317 table):
#    cpp-1 (2/2), lsp-1 (7/7), scala-1 (3/2) -> PASS with matching mappings, regions, muted state.
reports = {
    "cpp-1": mk_report(mapped=2, pushed=2),
    "lsp-1": mk_report(mapped=7, pushed=7),
    "scala-1": mk_report(mapped=3, pushed=2),
}
live_status = {k: {"enabled": False, "connected": False} for k in reports}
live_sources = {
    k: {"sources": [{"id": "yuma-soil", "origin": "mqtt", "region": {"offset": 100, "length": 2}, "values": [0.4, 0.8]}]}
    for k in reports
}
res = mod.evaluate(reports, live_status=live_status, live_sources=live_sources)
assert res["status"] == "passed", res
print("  ok   live on-change traffic passes with varying delivery counts")

# 2. Mapping count disagreement fails.
bad_map = dict(reports)
bad_map["scala-1"] = mk_report(count=4, accepted=3, mapped=3, pushed=2)
res = mod.evaluate(bad_map)
assert res["status"] == "failed", res
# #1143 records registry-fallback numeric decisions instead of the legacy
# disagreement string. Check that decision and the actual rejected counts;
# keep the legacy check for a source checkout predating that contract.
comparison = res.get("numericComparisons", {}).get("acceptedMappings")
if comparison is not None:
    assert comparison["source"] == "registry" and comparison["passed"] is False, res
    assert res["instances"]["scala-1"]["enableAcceptedCount"] == 3, res
    assert res["instances"]["scala-1"]["mappingCount"] == 4, res
else:
    assert any("mapping count disagreement" in d for d in res["disagreements"]), res
print("  ok   mapping count disagreement fails")

# 3. On-change push invariant violation (pushesTriggered > messagesMapped) fails.
bad_push = dict(reports)
bad_push["lsp-1"] = mk_report(mapped=2, pushed=4)
res = mod.evaluate(bad_push)
assert res["status"] == "failed" and any("on-change push invariant" in d for d in res["disagreements"]), res
print("  ok   pushesTriggered > messagesMapped fails")

# 4. Shared source region disagreement fails.
bad_region = dict(live_sources)
bad_region["scala-1"] = {"sources": [{"id": "yuma-soil", "origin": "mqtt", "region": {"offset": 104, "length": 2}, "values": [0.4, 0.8]}]}
res = mod.evaluate(reports, live_status=live_status, live_sources=bad_region)
assert res["status"] == "failed" and any("region placement disagreement" in d for d in res["disagreements"]), res
print("  ok   shared source region disagreement fails")

# 5. Leaked active bridge after mute fails exclusivity check.
bad_mute = dict(live_status)
bad_mute["cpp-1"] = {"enabled": True, "connected": True}
res = mod.evaluate(reports, live_status=bad_mute, live_sources=live_sources)
assert res["status"] == "failed" and any("still active after mute" in d for d in res["disagreements"]), res
print("  ok   unmuted bridge fails exclusivity check")
PY
PASS=$((PASS + 5))

if grep -q 'run_stage "mqtt-parity".*run_mqtt_parity' "$CI_DIR/scripts/regression-test.sh"; then
  ok "regression-test.sh registers the mqtt-parity stage"
else
  bad "regression-test.sh missing run_stage mqtt-parity"
fi

if sed -n '/^run_mqtt_parity() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh" | grep -q 'mqtt_bridges mute'; then
  ok "run_mqtt_parity hands exclusivity back with mqtt_bridges mute"
else
  bad "run_mqtt_parity missing mqtt_bridges mute"
fi

if sed -n '/^run_mqtt_parity() {/,/^}/p' "$CI_DIR/scripts/regression-test.sh" | grep -q 'MQTT_SKIP_REASON'; then
  ok "run_mqtt_parity honors MQTT_SKIP_REASON (CI#520)"
else
  bad "run_mqtt_parity missing MQTT_SKIP_REASON handling"
fi

echo "mqtt-parity: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
