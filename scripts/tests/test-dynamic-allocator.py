#!/usr/bin/env python3
"""Unit tests for scripts/lib/dynamic_allocator.py, the non-normative reference
oracle for the owner's allocator draft (CI#1267). Each test names the draft
section or conformance fixture (DYN-nn) it encodes. Offline; no engine."""

from __future__ import annotations

import hashlib
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import dynamic_allocator as A  # noqa: E402


def machine(name, inp=None, out=None):
    return {"name": name, "input": inp, "output": out}


def layout_of(machines):
    res, _ = A.from_corpus(machines)
    return A.pack(res)


class Packing(unittest.TestCase):
    def test_order_is_canonical_regardless_of_load_order(self):  # §4.3
        ms = [machine(f"m{i:02d}", (i * 10, 3), (5000 + i, 1)) for i in range(20)]
        want = A.layout_checksum(layout_of(ms))
        for seed in range(5):
            shuffled = ms[:]
            random.Random(seed).shuffle(shuffled)
            self.assertEqual(A.layout_checksum(layout_of(shuffled)), want)

    def test_offsets_are_contiguous_from_zero(self):  # A-4
        lay = layout_of([machine("b", (100, 4)), machine("a", (900, 2))])
        self.assertEqual([(s.reservation.owner_id, s.offset) for s in lay["ISRE"]], [("a", 0), ("b", 2)])

    def test_serialization_and_checksum_format(self):  # §3, A-3
        lay = layout_of([machine("a", (0, 2), (10, 1))])
        self.assertEqual(A.serialize(lay), "ISRE\nmachine|a|input|0|2\nOSRE\nmachine|a|output|0|1")
        ck = A.layout_checksum(lay)
        self.assertRegex(ck, r"^[0-9a-f]{64}$")
        self.assertEqual(ck, hashlib.sha256(b"ISRE\nmachine|a|input|0|2\nOSRE\nmachine|a|output|0|1").hexdigest())

    def test_owner_kind_enum_is_locked(self):  # §3
        with self.assertRaises(ValueError):
            A.Reservation("ISRE", "Machine", "a", "input", 1)

    def test_tuple_and_line_order_disagreement_is_refused(self):  # §3 vs §4.3
        # tuple: "in" < "in_step1"; line: "...|in_step1|" < "...|in|" because '_' < '|'.
        rs = [A.Reservation("ISRE", "machine", "m", "in", 1),
              A.Reservation("ISRE", "machine", "m", "in_step1", 1)]
        with self.assertRaises(A.SpecAmbiguity):
            A.pack(rs)

    def test_separator_in_a_key_is_refused(self):
        with self.assertRaises(A.SpecAmbiguity):
            A.Reservation("ISRE", "machine", "a|b", "input", 1)


class Fixtures(unittest.TestCase):
    BASE = [machine("baseline_arbiter_02", (40, 3), (7000, 2)), machine("baseline_sensor_01", (10, 4), (7010, 1))]

    def test_dyn02_unload_then_reload_restores_the_checksum(self):
        before = layout_of(self.BASE)
        unloaded = layout_of(self.BASE[:1])
        reloaded = layout_of(self.BASE[:1] + self.BASE[1:])
        self.assertNotEqual(A.layout_checksum(unloaded), A.layout_checksum(before))
        self.assertEqual(A.layout_checksum(reloaded), A.layout_checksum(before))
        self.assertEqual(A.cell_counts(reloaded), {"isrePackedCells": 7, "osrePackedCells": 3})

    def test_dyn03_unloading_a_preceding_machine_shifts_the_offset(self):
        pad, ces = machine("a_padding_machine", (0, 5)), machine("ces_two_step_a", (100, 2))
        n, n1 = layout_of([pad, ces]), layout_of([ces])
        off = lambda lay: next(s.offset for s in lay["ISRE"] if s.reservation.owner_id == "ces_two_step_a")
        self.assertEqual((off(n), off(n1)), (5, 0))  # tick2ExpectedOffsetShift
        # CES state is keyed by (machineId, sequenceId), not offset (§4.2), so the
        # surviving machine's cells move with it.
        moves = A.migration(n, n1)["ISRE"]
        self.assertEqual(moves, [(5, 0, 2)])
        self.assertEqual(A.apply_migration([0, 0, 0, 0, 0, 1.0, 0], moves, 2), [1.0, 0])

    def test_dyn04_latched_cells_migrate_new_cells_zero_unloaded_omitted(self):
        up, spacer, down = machine("upstream_compose_a", (0, 1), (500, 1)), machine("spacer_x", (5, 3)), machine("downstream_compose_b", (500, 1))
        fresh = machine("fresh_zero_machine_c", (900, 2))
        n, n1 = layout_of([up, spacer, down]), layout_of([up, down, fresh])
        isre_n = [0.0] * A.cell_counts(n)["isrePackedCells"]
        for s in n["ISRE"]:  # latch every surviving cell to a recognisable value
            isre_n[s.offset:s.offset + s.reservation.length] = [7.0] * s.reservation.length
        out = A.apply_migration(isre_n, A.migration(n, n1)["ISRE"], A.cell_counts(n1)["isrePackedCells"])
        by = {s.reservation.owner_id: out[s.offset:s.offset + s.reservation.length] for s in n1["ISRE"]}
        self.assertEqual(by["upstream_compose_a"], [7.0])
        self.assertEqual(by["downstream_compose_b"], [7.0])
        self.assertEqual(by["fresh_zero_machine_c"], [0.0, 0.0])  # newlyAllocatedDefaultValue
        self.assertNotIn("spacer_x", by)  # unloadedCellsPresent: false
        # The compose edge survives the repack (re-indexed, not dropped).
        _, edges = A.from_corpus([up, down, fresh])
        self.assertEqual([(e["producer"], e["consumer"]) for e in edges], [("upstream_compose_a", "downstream_compose_b")])

    def test_length_change_is_not_a_persisting_cell(self):  # A-5
        n, n1 = layout_of([machine("a", (0, 2))]), layout_of([machine("a", (0, 3))])
        self.assertEqual(A.migration(n, n1)["ISRE"], [])

    def test_dyn07_topk(self):
        cells, chosen, rejected = A.topk([
            {"nodeId": "tok_b", "nodeIndex": 12, "score": 0.75},
            {"nodeId": "tok_a", "nodeIndex": 7, "score": 0.75},
            {"nodeId": "tok_negzero", "nodeIndex": 3, "score": -0.0},
            {"nodeId": "tok_nan", "nodeIndex": 99, "score": "NaN"},
        ], k=4, min_score=0.0)
        self.assertEqual(rejected, ["tok_nan"])
        self.assertEqual([(c["nodeId"], c["nodeIndex"], c["score"]) for c in chosen],
                         [("tok_a", 7, 0.75), ("tok_b", 12, 0.75), ("tok_negzero", 3, 0.0)])
        self.assertEqual(str(chosen[2]["score"]), "0.0")  # +0.0, not -0.0
        self.assertEqual(cells, [7.0, 0.75, 12.0, 0.75, 3.0, 0.0, -1.0, 0.0])  # expectedPaddingSlot4


class Corpus(unittest.TestCase):
    def test_overlap_edges_are_per_overlapping_run(self):  # §3 load rule
        p, c = machine("p", None, (100, 4)), machine("c", (102, 4))
        _, edges = A.from_corpus([p, c])
        self.assertEqual(edges, [{"producer": "p", "outPort": "output", "outOffset": 2,
                                  "consumer": "c", "inPort": "input", "inOffset": 0, "length": 2}])

    def test_shared_input_cells_counted(self):
        self.assertEqual(A.shared_input_cells([machine("a", (0, 4)), machine("b", (2, 4))]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
