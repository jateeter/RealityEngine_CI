"""The in-PE commit check of the clock-causality stage (#916).

A stub PE answers the ledger and both provider dispatch routes. The check must
pass a PE whose own commit is caused by the dispatch; fail one that commits
with `causedBy: null` (every PE before #916) or refuses the dispatch; and call
the check not evaluable, never ok, only when the PE reports its provider
unreachable or holds no record.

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
    """mode: 'linked' (fixed), 'null' (pre-#916), 'refused' (the engine refuses),
    'unreachable' (the PE reports its provider down), 'empty' (no ledger record),
    'ledger-500' and 'ledger-malformed' (an unreadable ledger), 'same-clock' (the
    completion's lamport is not later), 'other-instance' (another participant's clock)."""
    seen = []

    def call(method, url, payload=None, clock=None, timeout=30):
        seen.append((method, url))
        path = url[len(PE):]
        if method == "GET" and path == "/api/dispatch/ledger":
            if mode == "ledger-500":
                return CC.Reply(500, {"error": "boom"}, None)
            if mode == "ledger-malformed":
                return CC.Reply(200, {"entries": []}, None)
            if mode == "ledger-clockless":
                return CC.Reply(200, {"records": [{"id": "dispatch-1"}]}, None)
            records = [] if mode == "empty" else [{"id": "dispatch-1", "clock": RECORD_CLOCK}]
            return CC.Reply(200, {"records": records}, None)
        if method == "GET" and path.endswith("/status"):
            return CC.Reply(200, {"reachable": mode != "unreachable", "error": None}, None)
        if method == "DELETE":
            return CC.Reply(200, {}, None)
        if method == "POST" and path in ("/api/integrations/ollama/dispatch", "/api/integrations/openai/dispatch"):
            assert payload["dispatchId"] == "dispatch-1" and payload["commitCompletion"] is True
            assert payload["values"] == CC.IN_PE_VALUES
            if mode == "refused":
                return CC.Reply(502, {"success": False, "error": "provider unreachable"}, None)
            own = {"instance": INSTANCE, "lamport": 107}
            if mode == "same-clock":
                own = dict(RECORD_CLOCK)
            if mode == "other-instance":
                own = {"instance": "0193b2c4-0000-7000-8000-0000000000ff", "lamport": 107}
            completion = {"sensorId": "agent.ollama.completion",
                          "causedBy": None if mode == "null" else RECORD_CLOCK,
                          "clock": own}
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
        self.assertEqual(r["verdict"], "pass", r)
        self.assertNotIn("pass", r, "one verdict, no separate pass flag")
        self.assertEqual(r["routes"], {"ollama": "evaluated", "openai": "evaluated"})
        self.assertIn(("DELETE", f"{PE}/api/sources/agent.ollama.completion"), seen)

    def test_null_caused_by_fails_both_routes(self):
        r, _ = self.run_mode("null")
        self.assertEqual(r["verdict"], "fail")
        self.assertEqual(len([d for d in r["detail"] if "causedBy None" in d]), 2, r)

    def test_a_refused_dispatch_fails(self):
        r, _ = self.run_mode("refused")
        self.assertEqual(r["verdict"], "fail")
        self.assertEqual(r["routes"], {"ollama": "evaluated", "openai": "evaluated"})

    def test_an_unreachable_provider_is_not_evaluable_and_never_ok(self):
        r, seen = self.run_mode("unreachable")
        self.assertEqual(r["verdict"], "not-evaluable")
        self.assertEqual(r["routes"], {"ollama": "not-evaluable", "openai": "not-evaluable"})
        self.assertFalse(any(m == "POST" for m, _ in seen), "nothing is dispatched")

    def test_no_ledger_record_is_not_evaluable(self):
        r, _ = self.run_mode("empty")
        self.assertEqual(r["verdict"], "not-evaluable")
        self.assertNotIn("pass", r)

    def test_an_unreadable_ledger_fails(self):
        for mode in ("ledger-500", "ledger-malformed", "ledger-clockless"):
            r, seen = self.run_mode(mode)
            self.assertEqual(r["verdict"], "fail", mode)
            self.assertFalse(any(m == "POST" for m, _ in seen), mode)

    def test_a_completion_clock_not_later_or_not_the_pes_fails(self):
        for mode in ("same-clock", "other-instance"):
            r, _ = self.run_mode(mode)
            self.assertEqual(r["verdict"], "fail", mode)
            self.assertTrue(any("not the PE's, later than" in d for d in r["detail"]), r)

    def test_find_completion_nesting(self):
        c = {"causedBy": None}
        self.assertIs(CC.find_completion({"completion": {"completion": c}}), c)
        self.assertIs(CC.find_completion({"record": c}), c)
        self.assertIs(CC.find_completion(c), c)
        self.assertIsNone(CC.find_completion({"other": c}))


if __name__ == "__main__":
    unittest.main()
