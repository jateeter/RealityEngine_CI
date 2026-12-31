"""The in-PE commit check of the clock-causality stage (#916).

A stub PE serves a ledger record and both provider dispatch routes; the check
must pass a PE whose own commit is caused by the dispatch, fail one that commits
with `causedBy: null` (every PE before #916), and call a route whose provider
refuses not evaluable rather than passing it.
"""
import importlib.util
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "regression-clock-causality.py"
spec = importlib.util.spec_from_file_location("clock_causality", SCRIPT)
CC = importlib.util.module_from_spec(spec)
sys.modules["clock_causality"] = CC
spec.loader.exec_module(CC)

INSTANCE = "0193b2c4-0000-7000-8000-000000000001"
RECORD_CLOCK = {"instance": INSTANCE, "lamport": 100}


def stub(mode):
    """mode: 'linked' (fixed), 'null' (pre-#916), 'refused' (provider down)."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body):
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/api/dispatch/ledger":
                return self.reply(200, {"records": [{"id": "dispatch-1", "clock": RECORD_CLOCK}]})
            self.reply(404, {})

        def do_DELETE(self):
            self.reply(200, {})

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            assert body["dispatchId"] == "dispatch-1" and body["commitCompletion"] is True
            if mode == "refused":
                return self.reply(502, {"success": False, "error": "provider unreachable"})
            caused = RECORD_CLOCK if mode == "linked" else None
            completion = {"sensorId": "agent.ollama.completion", "causedBy": caused,
                          "clock": {"instance": INSTANCE, "lamport": 107}}
            self.reply(200, {"success": True, "completion": {"success": True, "completion": completion}})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


class InPeCommit(unittest.TestCase):
    def run_mode(self, mode):
        server, url = stub(mode)
        try:
            return CC.check_in_pe_commit(url)
        finally:
            server.shutdown()
            server.server_close()

    def test_linked_commit_passes(self):
        r = self.run_mode("linked")
        self.assertTrue(r["pass"], r)
        self.assertEqual(r["routes"], {"ollama": "evaluated", "openai": "evaluated"})

    def test_null_caused_by_fails_both_routes(self):
        r = self.run_mode("null")
        self.assertFalse(r["pass"])
        self.assertEqual(len([d for d in r["detail"] if "causedBy None" in d]), 2, r)

    def test_refused_provider_is_not_evaluable(self):
        r = self.run_mode("refused")
        self.assertEqual(r["routes"], {"ollama": "not-evaluable", "openai": "not-evaluable"})

    def test_find_completion_nesting(self):
        c = {"causedBy": None}
        self.assertIs(CC.find_completion({"completion": {"completion": c}}), c)
        self.assertIs(CC.find_completion({"record": c}), c)
        self.assertIs(CC.find_completion(c), c)
        self.assertIsNone(CC.find_completion({"other": c}))


if __name__ == "__main__":
    unittest.main()
