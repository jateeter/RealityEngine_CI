"""regression-report.py states the per-instance measures a run's instances disagree on (#1139)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "regression-report.py"
spec = importlib.util.spec_from_file_location("regression_report", SCRIPT)
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)


class InstanceDisagreements(unittest.TestCase):
    def run_dir(self, registry=None):
        d = Path(tempfile.mkdtemp())
        if registry is not None:
            p = d / "responses" / "reset-contract"
            p.mkdir(parents=True)
            (p / "reset-contract-summary.json").write_text(json.dumps(
                {"loadParity": {"corpus": {"machineRegistry": registry}}}))
        return d

    def test_agreement_states_nothing(self):
        self.assertEqual(rr.instance_disagreements({"machines": {"cpp-1": 48, "go-1": 48}}, self.run_dir()), [])

    def test_machines_carry_the_recorded_registry(self):
        lines = rr.instance_disagreements({"machines": {"cpp-1": 48, "go-1": 46}},
                                          self.run_dir({"machines": 46}))
        self.assertEqual(len(lines), 1)
        self.assertIn("cpp-1=48, go-1=46", lines[0])
        self.assertIn("machine registry machines=46; matches go-1", lines[0])

    def test_other_measures_have_no_registry_value(self):
        lines = rr.instance_disagreements({"localAi.x": {"cpp-1": 1, "lsp-1": 2}}, self.run_dir({"machines": 46}))
        self.assertIn("the machine registry holds no value for localAi.x", lines[0])

    def test_only_per_instance_numeric_maps_are_judged(self):
        measures = {"engineProcess.outputs": {"agreed": 3, "disagreement": 1},
                    "escalation.machines": {"cpp-1": ["a"], "lsp-1": ["b"]},
                    "localAi.peSensors": 12}
        self.assertEqual(rr.instance_disagreements(measures, self.run_dir()), [])


if __name__ == "__main__":
    unittest.main()
