"""The in-PE commit check of the clock-causality stage (#916).

A stub PE answers the ledger and both provider dispatch routes. The check must
pass a PE whose own commit is caused by the dispatch, fail one that commits
with `causedBy: null` (every PE before #916), and call a route whose provider
refuses not evaluable rather than passing it.

The stage's `call` is replaced in-process, as tests/test-kline-archive.sh does,
so no plaintext listener is needed (#727).
"""
import importlib.util
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "regression-clock-causality.py"
spec = importlib.util.spec_from_file_location("clock_causality", SCRIPT)
CC = importlib.util.module_from_spec(spec)
sys.modules["clock_causality"] = CC
spec.loader.exec_module(CC)

PE = "https://pe.invalid"
INSTANCE = "0193b2c4-0000-7000-8000-000000000001"
RECORD_CLOCK = {"instance": INSTANCE, "lamport": 100}


def stub(mode):
    """mode: 'linked' (fixed), 'null' (pre-#916), 'refused' (provider down)."""
    seen = []

    def call(method, url, payload=None, clock=None, timeout=30):
        seen.append((method, url))
        path = url[len(PE):]
        if method == "GET" and path == "/api/dispatch/ledger":
            return CC.Reply(200, {"records": [{"id": "dispatch-1", "clock": RECORD_CLOCK}]}, None)
        if method == "DELETE":
            return CC.Reply(200, {}, None)
        if method == "POST" and path in ("/api/integrations/ollama/dispatch", "/api/integrations/openai/dispatch"):
            assert payload["dispatchId"] == "dispatch-1" and payload["commitCompletion"] is True
            assert payload["values"] == CC.IN_PE_VALUES
            if mode == "refused":
                return CC.Reply(502, {"success": False, "error": "provider unreachable"}, None)
            completion = {"sensorId": "agent.ollama.completion",
                          "causedBy": RECORD_CLOCK if mode == "linked" else None,
                          "clock": {"instance": INSTANCE, "lamport": 107}}
            return CC.Reply(200, {"success": True, "completion": {"success": True, "completion": completion}}, None)
        return CC.Reply(404, {}, None)

    return call, seen


class InPeCommit(unittest.TestCase):
    def run_mode(self, mode):
        original = CC.call
        CC.call, seen = stub(mode)
        try:
            return CC.check_in_pe_commit(PE), seen
        finally:
            CC.call = original

    def test_linked_commit_passes(self):
        r, seen = self.run_mode("linked")
        self.assertTrue(r["pass"], r)
        self.assertEqual(r["routes"], {"ollama": "evaluated", "openai": "evaluated"})
        self.assertIn(("DELETE", f"{PE}/api/sources/agent.ollama.completion"), seen)

    def test_null_caused_by_fails_both_routes(self):
        r, _ = self.run_mode("null")
        self.assertFalse(r["pass"])
        self.assertEqual(len([d for d in r["detail"] if "causedBy None" in d]), 2, r)

    def test_refused_provider_is_not_evaluable(self):
        r, _ = self.run_mode("refused")
        self.assertEqual(r["routes"], {"ollama": "not-evaluable", "openai": "not-evaluable"})

    def test_find_completion_nesting(self):
        c = {"causedBy": None}
        self.assertIs(CC.find_completion({"completion": {"completion": c}}), c)
        self.assertIs(CC.find_completion({"record": c}), c)
        self.assertIs(CC.find_completion(c), c)
        self.assertIsNone(CC.find_completion({"other": c}))


if __name__ == "__main__":
    unittest.main()
