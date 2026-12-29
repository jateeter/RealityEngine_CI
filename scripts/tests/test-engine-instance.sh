#!/usr/bin/env bash
# The launch hook and the instance registry's role field (RealityEngine_CI#963,
# #839): the hook's refusals and its remove path, the rust/go port templates,
# that every comparison stage drops role: follower, so a follower changes no
# quorum result, and that rust and go, voters since 2026-12-09, are registered
# without a role and counted. No engines, no Docker, no network.
set -euo pipefail
if [ "${BASH_VERSINFO[0]}" -lt 4 ]; then
  echo "test-engine-instance.sh needs bash 4+" >&2; exit 2
fi

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOOK="$CI_DIR/scripts/engine-instance.sh"
PASS=0; FAIL=0
ok()  { echo "  ok   $1"; PASS=$((PASS + 1)); }
bad() { echo "  FAIL $1"; FAIL=$((FAIL + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

T="$(mktemp -d)"
SLEEPERS=()
cleanup() {
  [ "${#SLEEPERS[@]}" -eq 0 ] || kill "${SLEEPERS[@]}" 2>/dev/null || true
  rm -rf "$T"
}
trap cleanup EXIT
export RE_REGISTRY_FILE="$T/re-registry.json"
export INSTANCE_CLOCK_DIR="$T/state/clock" INSTANCE_KLINE_DIR="$T/state/klines"
export RE_INSTANCE_STATE_DIR="$T/state"
mkdir -p "$INSTANCE_CLOCK_DIR" "$INSTANCE_KLINE_DIR"

echo "== the hook's refusals"
set +e
out="$("$HOOK" add cpp --json 2>/dev/null)"; code=$?
set -e
check "add cpp is refused: a voter starts with its universe (exit 2)" '[ "$code" = 2 ]'
check "  and says so in the JSON" 'python3 -c "import json,sys; d=json.loads(sys.argv[1]); sys.exit(0 if not d[\"ok\"] and \"started with its universe\" in d[\"error\"] else 1)" "$out"'
check "rust and go are voters: the hook registers them without a role" \
  '( source "$CI_DIR/scripts/lib/voting_set.sh"; is_voting_runtime rust && is_voting_runtime go && ! is_voting_runtime ts )'
set +e
"$HOOK" add fortran >/dev/null 2>&1; code=$?
set -e
check "add of an unknown runtime is a usage error (exit 2)" '[ "$code" = 2 ]'
set +e
out="$("$HOOK" add rust --json 2>/dev/null)"; code=$?
set -e
check "add with no instance registry: no universe (exit 3)" '[ "$code" = 3 ]'
check "  ok:false in the JSON" 'python3 -c "import json,sys; sys.exit(0 if json.loads(sys.argv[1])[\"ok\"] is False else 1)" "$out"'

# shellcheck source=../registry.sh
source "$CI_DIR/scripts/registry.sh"
registry_add cpp-1 cpp https://127.0.0.1:5301 https://127.0.0.1:5300 "" "" "" >/dev/null
set +e
"$HOOK" remove cpp-1 >/dev/null 2>&1; code=$?
set -e
check "remove of a voter is refused (exit 1)" '[ "$code" = 1 ]'
check "  and the voter stays registered" 'registry_get cpp-1 >/dev/null'
set +e
"$HOOK" remove rust-9 >/dev/null 2>&1; code=$?
set -e
check "remove of an unregistered id fails (exit 1)" '[ "$code" = 1 ]'

echo "== remove stops a follower's RE, PE and fronts and unregisters it"
for _ in 1 2 3 4; do sleep 300 & SLEEPERS+=("$!"); done
registry_add go-1 go https://127.0.0.1:5851 https://127.0.0.1:5850 "${SLEEPERS[0]}" "${SLEEPERS[1]}" \
  0190c0de-0000-7000-8000-00000000c0de follower >/dev/null
registry_set_field go-1 pid_fronts "[${SLEEPERS[2]}, ${SLEEPERS[3]}]"
check "registry_set_field records pid_fronts" \
  '[ "$(registry_get go-1 | python3 -c "import json,sys; print(len(json.load(sys.stdin)[\"pid_fronts\"]))")" = 2 ]'
mkdir -p "$INSTANCE_KLINE_DIR/0190c0de-0000-7000-8000-00000000c0de" "$INSTANCE_KLINE_DIR/0190c0de-0000-7000-8000-0000000000aa"
out="$("$HOOK" remove go-1 --purge-klines --json 2>/dev/null)"
check "remove answers ok" 'python3 -c "import json,sys; sys.exit(0 if json.loads(sys.argv[1])[\"ok\"] else 1)" "$out"'
alive=0
for p in "${SLEEPERS[@]}"; do kill -0 "$p" 2>/dev/null && alive=$((alive + 1)); done
check "its four processes are gone" '[ "$alive" = 0 ]'
check "it is no longer in the instance registry" '! registry_get go-1 >/dev/null 2>&1'
check "its K-line store is removed" '[ ! -d "$INSTANCE_KLINE_DIR/0190c0de-0000-7000-8000-00000000c0de" ]'
check "  and no other instance's store" '[ -d "$INSTANCE_KLINE_DIR/0190c0de-0000-7000-8000-0000000000aa" ]'
check "the hook's lock is released" '[ ! -d "$T/.engine-instance.lock" ]'

echo "== remove keeps a follower's K-line store by default (#1215)"
KEEP_PIDS=()
for _ in 1 2; do sleep 300 & KEEP_PIDS+=("$!"); SLEEPERS+=("$!"); done
registry_add go-2 go https://127.0.0.1:5861 https://127.0.0.1:5860 "${KEEP_PIDS[0]}" "${KEEP_PIDS[1]}" \
  0190c0de-0000-7000-8000-0000000000bb follower >/dev/null
mkdir -p "$INSTANCE_KLINE_DIR/0190c0de-0000-7000-8000-0000000000bb"
out="$("$HOOK" remove go-2 --json 2>/dev/null)"
check "remove without a flag answers ok" 'python3 -c "import json,sys; sys.exit(0 if json.loads(sys.argv[1])[\"ok\"] else 1)" "$out"'
check "  and keeps its K-line store" '[ -d "$INSTANCE_KLINE_DIR/0190c0de-0000-7000-8000-0000000000bb" ]'

echo "== the followers' port templates"
# shellcheck source=../allocate-ports.sh
source "$CI_DIR/scripts/allocate-ports.sh"
check "rust-1 is RE 5801, PE 5800" '[ "$(RE_FREE_PORTS=false allocate_ports rust 1 2>/dev/null || echo busy)" = "5801 5800" ] || lsof -i :5800 -i :5801 -sTCP:LISTEN >/dev/null 2>&1'
check "go-2 is RE 5951, PE 5950" '[ "$(RE_FREE_PORTS=false allocate_ports go 2 2>/dev/null || echo busy)" = "5951 5950" ] || lsof -i :5950 -i :5951 -sTCP:LISTEN >/dev/null 2>&1'
check "free mode takes rust" 'RE_FREE_PORTS=true allocate_ports rust 1 >/dev/null'

echo "== no comparison stage counts a follower"
# The published instance registry of a universe started with rust:1,go:1, and
# the same universe without them. Each stage's loader must give the same
# instances for both: the voters.
python3 - "$T/with.json" "$T/without.json" <<'PY'
import json, sys
voters = [{"id": f"{r}-1", "runtime": r, "status": "running",
           "re_url": f"https://127.0.0.1:{p + 1}", "pe_url": f"https://127.0.0.1:{p}"}
          for r, p in (("cpp", 5300), ("lsp", 5600), ("scala", 5000))]
followers = [{"id": f"{r}-1", "runtime": r, "status": "running", "role": "follower",
              "re_url": f"https://127.0.0.1:{p + 1}", "pe_url": f"https://127.0.0.1:{p}"}
             for r, p in (("rust", 5800), ("go", 5850))]
json.dump({"host": "127.0.0.1", "instances": voters + followers}, open(sys.argv[1], "w"))
json.dump({"host": "127.0.0.1", "instances": voters}, open(sys.argv[2], "w"))
PY
if python3 - "$CI_DIR/scripts" "$T/with.json" "$T/without.json" <<'PY'
import importlib.util, json, sys
from pathlib import Path
scripts, with_f, without_f = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
sys.path.insert(0, str(scripts / "lib"))
def load(rel):
    spec = importlib.util.spec_from_file_location(rel.replace("/", "_").replace("-", "_")[:-3], scripts / rel)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
def ids(rows):
    return sorted(str(r[0] if isinstance(r, tuple) else r.get("id")) for r in rows)
loaders = {
    "regression-trajectory-parity.py": lambda m, f: m.load_instances(f),
    "regression-perceive-selector.py": lambda m, f: m.read_instances(f),
    "regression-local-ai.py": lambda m, f: m.load_instances(Path(f)),
    "regression-pe-step-contract.py": lambda m, f: m.load_instances(Path(f)),
    "regression-arbiter.py": lambda m, f: m.load_instances(Path(f)),
    "lib/mqtt_sensors.py": lambda m, f: m.pes(f),
}
failed = 0
for rel, call in loaders.items():
    m = load(rel)
    a, b = ids(call(m, with_f)), ids(call(m, without_f))
    good = a == b == ["cpp-1", "lsp-1", "scala-1"]
    print(f"  {'ok  ' if good else 'FAIL'} {rel}: {a}")
    failed += not good
# The joint registry the follower lane builds strips the role, so a joint run
# still holds the follower as one more instance.
import followers
doc = json.load(open(with_f))
joint = [{k: v for k, v in i.items() if k != "role"} for i in doc["instances"]]
json.dump({"instances": joint}, open(with_f + ".joint", "w"))
m = load("regression-pe-step-contract.py")
n = len(m.load_instances(Path(with_f + ".joint")))
print(f"  {'ok  ' if n == 5 else 'FAIL'} the follower lane's joint registry still holds the followers ({n})")
failed += n != 5
# Rust and Go as voters (#839): registered without a role, every stage counts them.
for rel, call in loaders.items():
    m = load(rel)
    got = ids(call(m, with_f + ".joint"))
    good = got == ["cpp-1", "go-1", "lsp-1", "rust-1", "scala-1"]
    print(f"  {'ok  ' if good else 'FAIL'} {rel} counts rust and go as voters: {got}")
    failed += not good
sys.exit(1 if failed else 0)
PY
then ok "the Python stages"; else bad "the Python stages"; fi
# The shell stages embed their loader; each must name the follower filter.
for f in verify-metrics-parity.sh verify-audit-chain.sh verify-semantic-parity.sh test-three-engine-full.sh \
         test-corpus-parity-loop.sh record-ces-contract-shards.sh record-ces-contracts.py; do
  check "$f drops role: follower" "grep -q 'role.*follower' '$CI_DIR/scripts/$f'"
done

echo
echo "test-engine-instance.sh: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
