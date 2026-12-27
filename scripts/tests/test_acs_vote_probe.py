"""Non-network tests for the local certification vote receipt."""
import copy
import importlib.util
import json
import sys
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/lib"))
from acs_vote import vote
from acs_vote_probe import verify_votes
from voting_set import VOTING_RUNTIMES


class VoteProbeTests(unittest.TestCase):
    def setUp(self):
        self.policy = json.loads((ROOT / "config/acs-mcp-policy.json").read_text())
        self.cases = json.loads((ROOT / "config/acs-vote-golden.json").read_text())["cases"]
        self.instances = [{"id": f"{r}-1", "runtime": r, "instance_uuid": f"uuid-{r}",
                           "re_url": f"https://{r}.test"} for r in VOTING_RUNTIMES]
        self.keys = {i["instance_uuid"]: f"{n + 1:02x}" * 32 for n, i in enumerate(self.instances)}
        self.calls = []

    def run_probe(self, mode="good", *, instances=None, keys=None, cases=None):
        clocks = {}
        def request(method, url, body=None):
            self.calls.append((method, url))
            runtime = url.split("//")[1].split(".")[0]
            if method == "GET":
                clocks[runtime] = clocks.get(runtime, 0) + 1
                committed = mode == "committed" and runtime == VOTING_RUNTIMES[0] and clocks[runtime] == 2
                return {"step": 4 + int(committed), "commit": 9 + int(committed), "lamport": clocks[runtime]}
            identity = f"uuid-{runtime}"
            actual = vote(self.policy, self.keys[identity], identity, body["acsVote"])
            if runtime == VOTING_RUNTIMES[0]:
                if mode == "signature": actual["signature"] = "0" * 64
                if mode == "context": actual["contextDigest"] = "f" * 64
                if mode == "disposition": actual["disposition"] = "allow"
                if mode == "missing": actual = None
            return {"result": {"acsVerdict": actual}}
        return verify_votes(instances if instances is not None else self.instances,
                            self.policy, keys if keys is not None else self.keys,
                            cases if cases is not None else self.cases, request)

    def test_records_five_verified_voters_and_all_three_dispositions_without_keys(self):
        report = self.run_probe()
        self.assertEqual(report["status"], "passed")
        self.assertEqual(len(report["instances"]), len(VOTING_RUNTIMES))
        for result in report["instances"].values():
            self.assertEqual(len(result["votes"]), len(self.cases))
            self.assertEqual(result["before"], result["after"])
        for index in range(len(self.cases)):
            votes = [r["votes"][index] for r in report["instances"].values()]
            for field in ("voteId", "corpusDigest", "contextDigest", "verdict", "chainHash", "disposition"):
                self.assertEqual(len({v[field] for v in votes}), 1, field)
        text = json.dumps(report)
        for secret in self.keys.values(): self.assertNotIn(secret, text)

    def test_invalid_signature_context_disposition_and_missing_reply_fail_closed(self):
        for mode in ("signature", "context", "disposition", "missing"):
            with self.subTest(mode=mode):
                report = self.run_probe(mode)
                self.assertEqual(report["status"], "failed")
                self.assertTrue(report["failures"])

    def test_a_committing_vote_is_rejected(self):
        report = self.run_probe("committed")
        self.assertEqual(report["status"], "failed")
        self.assertIn("committing clock", " ".join(report["failures"]))

    def test_missing_runtime_and_duplicate_identity_are_rejected_before_requests(self):
        self.assertEqual(self.run_probe(instances=self.instances[:-1])["status"], "failed")
        duplicate = copy.deepcopy(self.instances)
        duplicate[1]["instance_uuid"] = duplicate[0]["instance_uuid"]
        self.assertEqual(self.run_probe(instances=duplicate)["status"], "failed")
        self.assertEqual(self.calls, [])

    def test_missing_keys_and_incomplete_decision_coverage_are_rejected(self):
        self.assertEqual(self.run_probe(keys={})["status"], "failed")
        report = self.run_probe(cases=self.cases[:1])
        self.assertEqual(report["status"], "failed")
        self.assertIn("allow, deny and ask", " ".join(report["failures"]))

    def test_vote_failure_overrides_a_passing_surface_probe_in_the_stage_receipt(self):
        spec = importlib.util.spec_from_file_location("acs_stage", ROOT / "scripts/regression-acs-a2a.py")
        stage = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stage)
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            registry, keys, out = (folder / n for n in ("registry.json", "keys.json", "report.json"))
            registry.write_text(json.dumps({"instances": self.instances}))
            keys.write_text(json.dumps(self.keys))
            with patch.object(stage, "evaluate_stage", return_value={"status": "passed"}), \
                 patch.object(stage, "verify_votes", return_value={"status": "failed", "failures": ["invalid signature"]}), \
                 patch.object(stage.re_tls, "install_lane_opener", return_value=False):
                rc = stage.main(["--registry", str(registry), "--instance-keys", str(keys),
                                 "--verify-votes", "--out", str(out)])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(out.read_text())["status"], "failed")


if __name__ == "__main__": unittest.main()
