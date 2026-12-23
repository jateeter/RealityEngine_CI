"""The #1139 numeric comparison rule (scripts/lib/numeric_agreement.py)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "lib"
sys.path.insert(0, str(LIB))
import numeric_agreement as NA  # noqa: E402

# A stand-in for RealityEngine_Machines/scripts/corpus_contract.py with the two
# functions the registry calls, the same signatures and the same rules.
CORPUS_CONTRACT = '''
import hashlib, json
def entry(data):
    m = json.loads(data)["machine"]; md = m.get("metadata", {})
    return dict(sha256=hashlib.sha256(data).hexdigest(), name=m["name"], agentExpected=True,
                agentBinding=bool(md.get("agentBinding")), projection=bool(md.get("openClawProjection")))
def counts(members):
    return dict(machines=len(members), domains=len({p.split("/")[1] for p in members}),
                agents=sum(m["agentExpected"] for m in members.values()),
                agentBindings=sum(m["agentBinding"] for m in members.values()),
                projections=sum(m["projection"] for m in members.values()))
'''


def registry(values):
    return NA.MachineRegistry(values, "test")


class Judge(unittest.TestCase):
    def test_agreement_is_the_result(self):
        v = NA.judge("machine count", {"cpp-1": 28, "lsp-1": 28}, registry=registry({"machines": 30}), key="machines")
        self.assertTrue(v["ok"])
        self.assertEqual(v["value"], 28)  # the registry never overrides agreement
        self.assertIsNone(v["failure"])

    def test_disagreement_fails_even_when_the_registry_matches_one(self):
        v = NA.judge("machine count", {"cpp-1": 28, "lsp-1": 27, "go-1": 28},
                     registry=registry({"machines": 28}), key="machines")
        self.assertFalse(v["ok"])
        self.assertIn("cpp-1=28, go-1=28, lsp-1=27", v["failure"])
        self.assertIn("machine registry machines=28; matches cpp-1, go-1", v["failure"])
        self.assertIn(NA.RULE, v["failure"])

    def test_disagreement_fails_when_every_instance_matches_its_declaration(self):
        v = NA.judge("x", {"a": 3, "b": 4}, registry=registry({"machines": 3}), key=None)
        self.assertFalse(v["ok"])
        self.assertIn("the machine registry holds no value for x", v["failure"])

    def test_no_instance_matches(self):
        v = NA.judge("machine count", {"a": 1, "b": 2}, registry=registry({"machines": 9}), key="machines")
        self.assertIn("no instance matches it", v["failure"])

    def test_no_registry_given(self):
        self.assertIn("no machine registry given", NA.judge("x", {"a": 1, "b": 2})["failure"])

    def test_silence_is_a_disagreement(self):
        v = NA.judge("x", {"a": 3}, instances=["a", "b"])
        self.assertFalse(v["ok"])
        self.assertIn("b=nothing", v["failure"])
        for bad in (None, True, float("nan")):
            self.assertFalse(NA.judge("x", {"a": bad, "b": bad})["ok"])


class Registry(unittest.TestCase):
    def test_counts_come_from_corpus_contract_over_the_booted_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "repo/scripts").mkdir(parents=True)
            (t / "repo/scripts/corpus_contract.py").write_text(CORPUS_CONTRACT)
            corpus = t / "corpus/machines"
            for rel, name, md in (("domains/a/A.json", "A", {"agentBinding": True}),
                                  ("domains/b/B.json", "B", {}),
                                  ("top.json", "Top", {})):
                (corpus / rel).parent.mkdir(parents=True, exist_ok=True)
                (corpus / rel).write_text(json.dumps({"machine": {"name": name, "metadata": md}}))
            (corpus / "schema.json").write_text(json.dumps({"type": "object"}))  # not a machine
            extra = t / "localai/machines"
            extra.mkdir(parents=True)
            (extra / "agent.json").write_text(json.dumps({"machine": {"name": "Agent"}}))
            r = NA.MachineRegistry.from_corpus(t / "repo", [corpus, extra])
            self.assertEqual(r.get("machines"), 4)
            self.assertEqual((r.get("domains"), r.get("agentBindings")), (2, 1))
            self.assertIsNone(r.get("klines"))

    def test_from_args_needs_both(self):
        self.assertIsNone(NA.MachineRegistry.from_args(None, [Path("/x")]))
        self.assertIsNone(NA.MachineRegistry.from_args(Path("/x"), []))


if __name__ == "__main__":
    unittest.main()
