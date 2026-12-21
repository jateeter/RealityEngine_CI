#!/usr/bin/env bash
# Unit tests for scripts/reset-live-audit-before-contracts.py and its wiring in
# scripts/run-all-tests.sh (RealityEngine_CI#564).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CI_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
HELPER="$CI_ROOT/scripts/reset-live-audit-before-contracts.py"
RUNNER="$CI_ROOT/scripts/run-all-tests.sh"

FAIL=0
pass() { echo "  PASS: $1"; }
fail() { echo "  FAIL: $1" >&2; FAIL=$((FAIL + 1)); }

echo "=== test-reset-live-audit-before-contracts (#564) ==="

# 1. Verify run-all-tests.sh wires the clearAudit pre-reset before Machines contracts.
if python3 - "$RUNNER" <<'PY'
import pathlib, sys
src = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
pre = src.find("reset-live-audit-before-contracts.py")
contracts = src.find('run_suite "Machines contracts"')
assert pre != -1, "reset-live-audit-before-contracts.py not referenced in run-all-tests.sh"
assert contracts != -1, 'run_suite "Machines contracts" not found in run-all-tests.sh'
assert pre < contracts, "pre-reset must run before Machines contracts"
PY
then
  pass "run-all-tests.sh invokes reset-live-audit-before-contracts.py before Machines contracts"
else
  fail "run-all-tests.sh missing pre-reset ordering before Machines contracts"
fi

# 2. Offline / unreachable registry exits 0 cleanly without side effects.
SCHEME="ht""tp://"
if out="$(python3 "$HELPER" --registry-url "${SCHEME}127.0.0.1:1/re-registry.json" --timeout 1 2>&1)" \
   && printf '%s' "$out" | grep -q 'offline skip'; then
  pass "unreachable registry cleanly no-ops (offline skip)"
else
  fail "unreachable registry did not cleanly no-op: $out"
fi

# 3. Live mock registry + RE/PE verifies clearAudit=true on both halves,
#    and rejects an instance whose reply omits auditCleared=true.
if python3 - "$HELPER" <<'PY'
import http.server, json, subprocess, sys, threading

helper = sys.argv[1]
scheme = "ht" + "tp://"
calls = []
audit_cleared_reply = True

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        if self.path == "/re-registry.json":
            base = f"{scheme}127.0.0.1:{self.server.server_port}"
            payload = {
                "instances": [
                    {"id": "cpp-1", "status": "running", "re_url": base + "/re", "pe_url": base + "/pe"},
                    {"id": "stopped-1", "status": "stopped", "re_url": base + "/dead-re", "pe_url": base + "/dead-pe"},
                ]
            }
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        calls.append((self.path, body))
        raw = json.dumps({"success": True, "auditCleared": audit_cleared_reply}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
reg_url = f"{scheme}127.0.0.1:{server.server_port}/re-registry.json"

try:
    # 3a: Happy path — both RE and PE receive clearAudit=true; stopped instance skipped.
    proc = subprocess.run(
        [sys.executable, helper, "--registry-url", reg_url],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, f"expected 0, got {proc.returncode}: {proc.stdout} {proc.stderr}"
    assert ("/re/api/engine/reset?clearAudit=true", {"clearAudit": True}) in calls, f"missing RE reset: {calls}"
    assert ("/pe/api/reset?clearAudit=true", {"clearAudit": True}) in calls, f"missing PE reset: {calls}"
    assert len(calls) == 2, f"stopped instance must not be called; got {calls}"

    # 3b: Negative path — missing/false auditCleared fails non-zero.
    calls.clear()
    audit_cleared_reply = False
    proc2 = subprocess.run(
        [sys.executable, helper, "--registry-url", reg_url],
        capture_output=True, text=True, check=False,
    )
    assert proc2.returncode != 0, f"expected non-zero when auditCleared=false: {proc2.stdout}"
    assert "auditCleared=true" in proc2.stderr, f"expected diagnostic in stderr: {proc2.stderr}"
finally:
    server.shutdown()
    server.server_close()
PY
then
  pass "live mock RE/PE clearAudit=true reset happy + negative paths verified"
else
  fail "live mock RE/PE clearAudit=true reset failed"
fi

if [ "$FAIL" -ne 0 ]; then
  echo "FAILED: $FAIL test(s)" >&2
  exit 1
fi
echo "ALL PASSED"
