#!/usr/bin/env python3
"""scripts/measure-reality-event-utilization.py on a hand-built corpus whose
every figure is worked out below."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "measure-reality-event-utilization.py"
spec = importlib.util.spec_from_file_location("util", SCRIPT)
U = importlib.util.module_from_spec(spec)
spec.loader.exec_module(U)


def machine(name, inp, out, elements, vectors):
    return {"version": "1", "machine": {
        "name": name, "perceptualMapping": {"input": {"offset": inp[0], "length": inp[1]},
                                            "output": {"offset": out[0], "length": out[1]}},
        "sequences": [{"id": f"{name}-s", "events": [
            {"id": f"{name}-e{i}", "elements": [{"value": v} for v in els],
             "outputEvents": [{"id": "o", "vector": vec}] if vec else []}
            for i, (els, vec) in enumerate(zip(elements, vectors))]}]}}


class Utilization(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.machines = root / "machines"
        (self.machines / "domains" / "alpha").mkdir(parents=True)
        (self.machines / "domains" / "beta").mkdir(parents=True)
        self.extra = root / "extra"
        self.extra.mkdir()
        # alpha/a1: input [10,14) tests cells 10 and 12 (-1 elsewhere); output [100,102) both written.
        (self.machines / "domains/alpha/a1.json").write_text(json.dumps(machine(
            "a1", (10, 4), (100, 2), [[1, -1, 0, -1], [-1, -1, 1, -1]], [[1, 0], None])))
        # alpha/a2: input [12,16) overlaps a1 on 12-13; output [101,103) overlaps a1 on 101.
        (self.machines / "domains/alpha/a2.json").write_text(json.dumps(machine(
            "a2", (12, 4), (101, 2), [[1, 1, 1, 1]], [[0, 1]])))
        # beta/b1: far away; output vector writes only its first cell.
        (self.machines / "domains/beta/b1.json").write_text(json.dumps(machine(
            "b1", (1000, 2), (2000, 2), [[0, 0]], [[1, -1]])))
        (self.machines / "broken.json").write_text("{not json")
        (self.extra / "x1.json").write_text(json.dumps(machine("x1", (50, 1), (60, 1), [[1]], [[1]])))
        self.manifest = root / "manifest.txt"
        self.manifest.write_text("# comment\ndomains/alpha/a1.json\nx1.json\n\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_full_corpus(self):
        r = U.measure(self.machines, None, [])
        self.assertEqual(r["machines"], 3)
        self.assertEqual(len(r["skipped"]), 1, "the unparsable file is reported, not counted")
        i, o = r["isre"], r["osre"]
        self.assertEqual(i["extent"], 1002)
        self.assertEqual(i["reservedCells"], 4 + 4 - 2 + 2)          # 10..15 and 1000..1001
        self.assertEqual(i["usedCells"], len({10, 12, 13, 14, 15, 1000, 1001}))
        self.assertEqual(i["sharedCells"], 2)                         # 12, 13
        self.assertEqual(i["maxOwnersOfOneCell"], 2)
        self.assertEqual(o["extent"], 2002)
        self.assertEqual(o["reservedCells"], 3 + 2)                   # 100..102 and 2000..2001
        self.assertEqual(o["usedCells"], 4, "b1's -1 output cell is not written")
        self.assertEqual(o["sharedCells"], 1)

    def test_domains_are_directories_with_spans(self):
        by = {d["domain"]: d for d in U.measure(self.machines, None, [])["domains"]}
        self.assertEqual(set(by), {"alpha", "beta"})
        self.assertEqual(by["alpha"]["isre"], {"reservedCells": 6, "usedCells": 5, "span": 6, "spanOffset": 10})
        self.assertEqual(by["beta"]["osre"], {"reservedCells": 2, "usedCells": 1, "span": 2, "spanOffset": 2000})

    def test_manifest_with_extra_dir(self):
        r = U.measure(self.machines, self.manifest, [self.extra])
        self.assertEqual(r["machines"], 2)
        self.assertEqual(r["skipped"], [])
        self.assertEqual(r["isre"]["reservedCells"], 4 + 1)
        r = U.measure(self.machines, self.manifest, [])
        self.assertEqual(len(r["skipped"]), 1, "an entry no directory holds is reported")

    def test_cli_writes_json(self):
        out = Path(self.tmp.name) / "r.json"
        sys.argv = ["x", "--machines", str(self.machines), "--manifest", str(self.manifest),
                    "--extra-dir", str(self.extra), "--json", str(out)]
        self.assertEqual(U.main(), 0)
        rep = json.loads(out.read_text())
        self.assertEqual(rep["format"], "re-utilization/1")
        self.assertEqual(len(rep["corpora"]), 2)


if __name__ == "__main__":
    unittest.main()
