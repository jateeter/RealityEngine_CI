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

# 0. The shape every PE reports today: counters under finalStatus.bridge (#1199).
bridge_shape = mk_report()
bridge_shape["finalStatus"] = {"bridge": {"messagesMapped": 9, "pushesTriggered": 1}, "connected": True}
assert mod._extract_counters(bridge_shape) == (9, 1), mod._extract_counters(bridge_shape)
print("  ok   counters are read from finalStatus.bridge")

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

# 2. Mapping count disagreement fails. Under #1139 step 2 the line carries every
#    instance's accepted count, with the declared counts as annotation only.
bad_map = dict(reports)
bad_map["scala-1"] = mk_report(count=4, accepted=3, mapped=3, pushed=2)
res = mod.evaluate(bad_map)
assert res["status"] == "failed" and any(
    "accepted MQTT mappings: instances disagree" in d and "scala-1=3" in d and "declared mappings:" in d
    for d in res["disagreements"]), res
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

# 6. #1199 (c): a voter that mapped 0 while others mapped some fails, even when
#    it declared sources (Scala on the v0.0.3 runs: 0 mapped, 13 sources).
silent = dict(reports)
silent["scala-1"] = mk_report(mapped=0, pushed=0, obs=13)
res = mod.evaluate(silent)
assert res["status"] == "failed" and any(
    "messagesMapped: scala-1 mapped 0 messages while cpp-1, lsp-1 mapped some" in d
    and "cpp-1=2" in d and "lsp-1=7" in d and "scala-1=0" in d
    for d in res["disagreements"]), res
assert res["silentVoters"]["zero"] == ["scala-1"], res["silentVoters"]
print("  ok   one voter mapping 0 while others map some fails, naming every count")

# 7. Every voter mapping 0 is not this rule's finding (the broker may have been
#    quiet); a voter that reports no count is unreadable, never zero.
quiet = {k: mk_report(mapped=0, pushed=0, obs=2) for k in reports}
res = mod.evaluate(quiet)
assert res["silentVoters"]["passed"], res["silentVoters"]
unread = dict(reports)
unread["scala-1"] = mk_report(obs=2)
unread["scala-1"]["finalStatus"] = {}
res = mod.evaluate(unread)
assert res["silentVoters"]["passed"] and res["silentVoters"]["unreadable"] == ["scala-1"], res["silentVoters"]
print("  ok   all-zero is not a silent voter; a missing count is unreadable, not zero")

# 8. #1199 (b): declared-at-enable makes observedMqttSourceCount a function of
#    the mappings, so it goes through the #1139 rule; a split fails naming
#    every voter's count, and a missing count is not zero.
split = {k: mk_report(obs=13) for k in reports}
split["scala-1"] = mk_report(obs=9)
res = mod.evaluate(split)
sc = res["numericComparisons"]["observedMqttSources"]
assert res["status"] == "failed" and not sc["passed"], res
assert all(f"{k}=" in sc["failures"][0] for k in split), sc
missing = {k: mk_report(obs=13) for k in reports}
missing["lsp-1"]["sources"] = {}
assert not mod.evaluate(missing)["numericComparisons"]["observedMqttSources"]["passed"]
print("  ok   observedMqttSourceCount must agree on every voter (#1199 b)")
PY
PASS=$((PASS + 9))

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
