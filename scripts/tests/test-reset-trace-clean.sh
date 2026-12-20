#!/usr/bin/env bash
# Unit tests for scripts/verify-reset-trace-clean.py (RealityEngine_CI#1025).
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

python3 - "$CI_DIR" <<'PYEOF'
import http.server
import json
import pathlib
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.parse

ci_dir = pathlib.Path(sys.argv[1])
script = ci_dir / "scripts" / "verify-reset-trace-clean.py"
scheme = "ht" + "tp://"


class MockEngineState:
    def __init__(self, *, buggy_pe_clear: bool = False):
        self.buggy_pe_clear = buggy_pe_clear
        self.re_audit: list[dict] = []
        self.pe_dispatch: list[dict] = []
        self.pe_localai: list[dict] = []
        self.global_step = 0
        self.last_push = None


def start_mock(state: MockEngineState):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            pass

        def _send(self, code: int, payload: dict):
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length else ""
            try:
                return json.loads(raw) if raw.strip() else {}
            except ValueError:
                return {}

        def _clear_flag(self, parsed, body: dict) -> bool:
            q = urllib.parse.parse_qs(parsed.query)
            if "clearAudit" in q:
                return q["clearAudit"][0].lower() in ("true", "1")
            return body.get("clearAudit") is True

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/audit/semantics":
                return self._send(200, {"records": list(state.re_audit), "count": len(state.re_audit)})
            if path == "/api/dispatch/ledger":
                return self._send(200, {"enabled": True, "mode": "dry-run", "records": list(state.pe_dispatch)})
            if path == "/api/integrations/localai/ledger":
                return self._send(200, {"provider": "localai", "endpoint": "", "records": list(state.pe_localai)})
            if path == "/api/state":
                return self._send(200, {"globalStep": state.global_step, "lastPush": state.last_push})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            body = self._read_json()
            if parsed.path == "/api/integrations/localai/invoke":
                state.pe_localai.append({"endpoint": body.get("endpoint"), "success": False})
                return self._send(403, {"error": "forbidden"})
            if parsed.path == "/api/push":
                state.global_step += 1
                state.last_push = {"timestamp": 12345}
                state.re_audit.append({"machineName": "m", "sequenceId": "s1"})
                state.pe_dispatch.append({"id": f"disp-{state.global_step}"})
                return self._send(200, {"success": True, "globalStep": state.global_step})
            if parsed.path == "/api/engine/reset":
                clear = self._clear_flag(parsed, body)
                if clear:
                    state.re_audit.clear()
                return self._send(200, {"success": True, "auditCleared": clear})
            if parsed.path == "/api/reset":
                clear = self._clear_flag(parsed, body)
                state.global_step = 0
                state.last_push = None
                if clear and not state.buggy_pe_clear:
                    state.pe_dispatch.clear()
                    state.pe_localai.clear()
                return self._send(200, {"success": True, "auditCleared": clear})
            return self._send(404, {"error": "not found"})

    srv = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"{scheme}127.0.0.1:{port}"


passed = 0
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = pathlib.Path(tmp)

    # Case 1: conformant voter passes.
    srv_ok, url_ok = start_mock(MockEngineState(buggy_pe_clear=False))
    try:
        reg_ok = tmp_path / "reg_ok.json"
        out_ok = tmp_path / "out_ok.json"
        reg_ok.write_text(json.dumps({"instances": [{"id": "mock-1", "re_url": url_ok, "pe_url": url_ok}]}))
        proc = subprocess.run(
            [sys.executable, str(script), "--registry", str(reg_ok), "--no-trace-export", "--out", str(out_ok)],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, f"expected pass, got rc={proc.returncode}\n{proc.stdout}\n{proc.stderr}"
        report = json.loads(out_ok.read_text())
        assert report["pass"] is True
        assert report["results"][0]["afterClearAudit"] == {"reAudit": 0, "peDispatchLedger": 0, "peLocalAiLedger": 0}
        passed += 1
        print("  PASS: conformant voter passes clearAudit trace-clean check")
    finally:
        srv_ok.shutdown()
        srv_ok.server_close()

    # Case 2: buggy PE that leaves dispatch/localAI ledgers behind after clearAudit fails.
    srv_bad, url_bad = start_mock(MockEngineState(buggy_pe_clear=True))
    try:
        reg_bad = tmp_path / "reg_bad.json"
        reg_bad.write_text(json.dumps({"instances": [{"id": "buggy-1", "re_url": url_bad, "pe_url": url_bad}]}))
        proc = subprocess.run(
            [sys.executable, str(script), "--registry", str(reg_bad), "--no-trace-export"],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode != 0, "expected failure when PE ledgers survive clearAudit=true"
        assert "not empty after clearAudit reset" in proc.stderr, proc.stderr
        passed += 1
        print("  PASS: stale PE ledgers after clearAudit=true are caught and fail")
    finally:
        srv_bad.shutdown()
        srv_bad.server_close()

print(f"\nTotals: {passed} passed, 0 failed")
PYEOF
