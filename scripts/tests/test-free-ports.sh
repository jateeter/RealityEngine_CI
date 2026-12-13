#!/usr/bin/env bash
# shellcheck disable=SC2319  # check "name" $? reads the test just before it, on purpose
# The release CLI's --free-ports (owner, 2026-12-13): every engine instance and
# movable service on a free port, probed on the Mac, kept across `up` and
# `upgrade`; and the fixed engine bands, which the CLI mirrors from re-init.
# No Docker: `realityengine ports` runs the same assignment check_ports does.
# lsof is stubbed so "in use" is under the test's control.
#
# Runs the CLI under /bin/bash (3.2 on macOS) because that is what ships.
set -uo pipefail  # no -e: each check reports its own result
CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CLI="$CI_DIR/release/realityengine"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fails=0; passes=0
ok()   { echo "  ok   $1"; passes=$((passes + 1)); }
bad()  { echo "  FAIL $1"; [ -z "${2:-}" ] || echo "       $2"; fails=$((fails + 1)); }
check() { if [ "$2" -eq 0 ]; then ok "$1"; else bad "$1" "${3:-}"; fi; }

echo "free ports"

# lsof: a port is "in use" when it is below LSOF_BUSY_BELOW (default: none).
BIN="$T/bin"; mkdir -p "$BIN"
cat > "$BIN/lsof" <<'EOF'
#!/bin/bash
p="$(printf '%s\n' "$@" | sed -n 's/^-iTCP:\([0-9]*\)$/\1/p')"
[ -n "$p" ] && [ "$p" -lt "${LSOF_BUSY_BELOW:-0}" ] && exit 0
exit 1
EOF
chmod +x "$BIN/lsof"
run() { # dir args...
  local d="$1"; shift
  env -u RE_PORT_MANAGER_UI REALITYENGINE_DIR="$d" PATH="$BIN:/usr/bin:/bin" /bin/bash "$CLI" ports "$@" 2>&1
}
ports_of() { sed -n 's/^[A-Za-z_0-9-]*=//p' "$1/state/free-ports.env" | tr ':' '\n' | sort -n; }

# ── 1. the CLI's bands are re-init's ─────────────────────────────────────────
want="$(python3 -I - "$CI_DIR/release/init/reinit.py" <<'PY'
import ast, sys
tree = ast.parse(open(sys.argv[1]).read())
for node in tree.body:
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "BAND":
        band = ast.literal_eval(node.value)
    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "HOST_PORTS":
        hp = ast.literal_eval(node.value)
print(" ".join(f"{k}={v}" for k, v in sorted(band.items())))
print(" ".join(sorted(hp)))
PY
)"
got_band="$(for rt in cpp go lsp rust scala; do
  printf '%s=%s ' "$rt" "$(awk '/^engine_band\(\)/ { f = 1 } f && /^}/ { f = 0 } f' "$CLI" | grep -o "$rt) echo [0-9]*" | awk '{print $3}')"; done | sed 's/ $//')"
[ "$(sed -n 1p <<<"$want")" = "$got_band" ]; check "engine bands equal reinit.py BAND" $? "want $(sed -n 1p <<<"$want") / got $got_band"
got_svc="$(sed -n 's/^SERVICE_PORTS="\(.*\)"$/\1/p' "$CLI" | tr ' ' '\n' | sort | tr '\n' ' ' | sed 's/ $//')"
[ "$(sed -n 2p <<<"$want")" = "$got_svc" ]; check "movable services equal reinit.py HOST_PORTS" $? "want $(sed -n 2p <<<"$want") / got $got_svc"

# ── 2. fixed: the bands, go-1 on its reserved 5850/5851 ──────────────────────
out="$(run "$T/fixed" --engines cpp:2,go:1)"
grep -q "Engine instances (PE RE, in spec order): 6300 6301 6310 6311 5850 5851" <<<"$out"
check "fixed ports: cpp-1, cpp-2, go-1 on their bands" $? "$out"
[ ! -e "$T/fixed/state/free-ports.env" ]; check "...and nothing is recorded" $?

# ── 3. --free-ports: free, unique, off every fixed port ──────────────────────
D="$T/free"
out="$(run "$D" --engines cpp:2,lsp:1,scala:1,rust:1,go:1 --free-ports)"
[ -f "$D/state/free-ports.env" ]; check "the allocation is recorded" $? "$out"
n="$(ports_of "$D" | wc -l | tr -d ' ')"
[ "$n" = 30 ]; check "18 services and 6 instances x 2 = 30 ports" $? "got $n"
[ "$(ports_of "$D" | sort -u | wc -l | tr -d ' ')" = "$n" ]; check "...all distinct" $?
[ "$n" -gt 0 ] && [ -z "$(ports_of "$D" | awk '$1 < 20000 || $1 > 52767')" ]; check "...all in 20000-52767, clear of the fixed ports" $?
grep -q '^INSTANCE_go-1=[0-9]*:[0-9]*$' "$D/state/free-ports.env"; check "go-1 has a PE and an RE port" $?

# ── 4. stable across runs; a recorded instance outside the spec is kept ──────
cp "$D/state/free-ports.env" "$T/first"
run "$D" --engines cpp:2,lsp:1,scala:1,rust:1,go:1 --free-ports >/dev/null
cmp -s "$T/first" "$D/state/free-ports.env"; check "a second run reuses every port" $? "$(diff "$T/first" "$D/state/free-ports.env")"
run "$D" --engines cpp:1 --free-ports >/dev/null
grep -q "^$(grep '^INSTANCE_cpp-2=' "$T/first")$" "$D/state/free-ports.env"
check "an instance dropped from the spec keeps its ports for its return" $?

# ── 5. busy ports are skipped; RE_PORT_<NAME> wins ───────────────────────────
D2="$T/busy"
LSOF_BUSY_BELOW=40000 run "$D2" --engines go:1 --free-ports >/dev/null
[ "$(ports_of "$D2" | wc -l)" -gt 0 ] && [ -z "$(ports_of "$D2" | awk '$1 < 40000')" ]; check "no port that lsof reports in use is chosen" $?
D3="$T/override"
REALITYENGINE_DIR="$D3" RE_PORT_MANAGER_UI=5174 PATH="$BIN:/usr/bin:/bin" /bin/bash "$CLI" ports --engines go:1 --free-ports >/dev/null 2>&1
grep -q '^RE_PORT_MANAGER_UI=5174$' "$D3/state/free-ports.env"; check "an RE_PORT_<NAME> in the environment wins" $?

# ── 6. sticky through cli.conf; --fixed-ports turns it off ───────────────────
mkdir -p "$T/sticky/state"
printf 'CONF_ENGINES=go:1\nCONF_FREE_PORTS=true\n' > "$T/sticky/cli.conf"
out="$(run "$T/sticky")"
grep -q "Free ports (--free-ports)" <<<"$out"; check "an install made with --free-ports keeps it" $? "$out"
out="$(run "$T/sticky" --fixed-ports)"
grep -q "Fixed ports. Engine instances (PE RE, in spec order): 5850 5851" <<<"$out"; check "--fixed-ports goes back to the bands" $? "$out"

# ── 7. re-init takes the CLI's instance ports ────────────────────────────────
python3 -I - "$CI_DIR/release/init" <<'PY' && ok "re-init's instances() honours RE_INSTANCE_PORTS" || bad "re-init's instances() honours RE_INSTANCE_PORTS"
import os, sys
sys.path.insert(0, sys.argv[1])
os.environ["RE_INSTANCE_PORTS"] = "go-1=31000:31001,cpp-2=32000:32001"
import reinit as r
got = {i["id"]: (i["pe_port"], i["re_port"]) for i in r.instances([("cpp", 2), ("go", 1)])}
assert got == {"cpp-1": (6300, 6301), "cpp-2": (32000, 32001), "go-1": (31000, 31001)}, got
os.environ["RE_INSTANCE_PORTS"] = "go-1=nope"
try:
    r.instances([("go", 1)])
except SystemExit:
    pass
else:
    raise AssertionError("a malformed entry was accepted")
PY

echo
if [ "$fails" -eq 0 ]; then echo "all ok ($passes)"; else echo "$fails failed, $passes passed"; exit 1; fi
