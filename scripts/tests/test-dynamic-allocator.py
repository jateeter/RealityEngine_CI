#!/usr/bin/env python3
"""Unit tests for scripts/lib/dynamic_allocator.py (owner rulings D1-D7), the non-normative reference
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

    def test_serialization_is_jcs_and_checksum_is_its_sha256(self):  # D4, P-1
        lay = layout_of([machine("a", (0, 2), (10, 1))])
        want = ('{"edges":[],"isre":[{"length":2,"offset":0,"ownerId":"a","ownerKind":"machine","portId":"input"}],'
                '"osre":[{"length":1,"offset":0,"ownerId":"a","ownerKind":"machine","portId":"output"}]}')
        self.assertEqual(A.serialize(lay), want)
        self.assertEqual(A.layout_checksum(lay), hashlib.sha256(want.encode()).hexdigest())

    def test_owner_kind_enum_is_locked(self):  # §3
        with self.assertRaises(ValueError):
            A.Reservation("ISRE", "Machine", "a", "input", 1)

    def test_tuple_order_rules_where_line_order_would_differ(self):  # D1
        # The case that made §3 and §4.3 disagree: "in" < "in_step1" by tuple.
        lay = A.pack([A.Reservation("ISRE", "machine", "m", "in_step1", 1),
                      A.Reservation("ISRE", "machine", "m", "in", 1)])
        self.assertEqual([(s.reservation.port_id, s.offset) for s in lay["ISRE"]], [("in", 0), ("in_step1", 1)])
        self.assertEqual([r["portId"] for r in A.document(lay)["isre"]], ["in", "in_step1"])  # not re-sorted

    def test_owner_id_is_bytewise_with_names_containing_spaces(self):  # D2
        lay = layout_of([machine("AI Capacity Throttler", (0, 1)), machine("AI Capacity", (5, 1))])
        self.assertEqual([s.reservation.owner_id for s in lay["ISRE"]], ["AI Capacity", "AI Capacity Throttler"])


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
        # The compose edge survives the repack, and Stage 4 delivers OSRE(N) into the
        # downstream window of epoch N+1 (composeDeliveryTick).
        res, edges = A.from_corpus([up, down, fresh])
        self.assertEqual([(e.src[1], e.dst[1]) for e in edges], [("upstream_compose_a", "downstream_compose_b")])
        lay = A.pack(res)
        osre = [0.0] * A.cell_counts(lay)["osrePackedCells"]
        osre[next(s.offset for s in lay["OSRE"] if s.reservation.owner_id == "upstream_compose_a")] = 1.0
        isre = A.scatter(lay, edges, [0.0] * A.cell_counts(lay)["isrePackedCells"], osre)
        at = next(s.offset for s in lay["ISRE"] if s.reservation.owner_id == "downstream_compose_b")
        self.assertEqual(isre[at], 1.0)

    def test_length_change_copies_the_overlap(self):  # D5
        n, n1 = layout_of([machine("a", (0, 3))]), layout_of([machine("a", (0, 5))])
        self.assertEqual(A.migration(n, n1)["ISRE"], [(0, 0, 3)])
        self.assertEqual(A.apply_migration([1.0, 2.0, 3.0], A.migration(n, n1)["ISRE"], 5), [1.0, 2.0, 3.0, 0.0, 0.0])
        shrunk = layout_of([machine("a", (0, 2))])
        self.assertEqual(A.apply_migration([1.0, 2.0, 3.0], A.migration(n, shrunk)["ISRE"], 2), [1.0, 2.0])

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
        self.assertEqual(edges, [A.Edge("osre-to-isre", ("machine", "p", "output", 2), ("machine", "c", "input", 0), 2)])

    def test_source_scatters_to_every_reading_window(self):  # D6
        # Two machines share legacy cells 2..3; one Source covers 0..3.
        a, b = machine("a", (0, 4)), machine("b", (2, 4))
        res, edges = A.from_corpus([a, b], [{"id": "s1", "offset": 0, "length": 4}])
        self.assertEqual([(e.kind, e.src[3], e.dst[1], e.dst[3], e.length) for e in edges],
                         [("source-to-isre", 0, "a", 0, 4), ("source-to-isre", 2, "b", 0, 2)])
        lay = A.pack(res)
        isre = [0.0] * A.cell_counts(lay)["isrePackedCells"]
        s1 = next(s.offset for s in lay["ISRE"] if s.reservation.owner_kind == "source")
        isre[s1:s1 + 4] = [1.0, 2.0, 3.0, 4.0]
        out = A.scatter(lay, edges, isre)
        win = {s.reservation.owner_id: out[s.offset:s.offset + s.reservation.length] for s in lay["ISRE"]}
        self.assertEqual(win["a"], [1.0, 2.0, 3.0, 4.0])
        self.assertEqual(win["b"][:2], [3.0, 4.0])  # the shared cells agree after the scatter

    def test_edges_are_in_the_checksum(self):  # D7
        a, b = machine("a", None, (0, 2)), machine("b", (0, 2))
        res, edges = A.from_corpus([a, b])
        lay = A.pack(res)
        self.assertNotEqual(A.layout_checksum(lay, edges), A.layout_checksum(lay, []))
        moved = [A.Edge(e.kind, e.src, (e.dst[0], e.dst[1], e.dst[2], 1), 1) for e in edges]
        self.assertNotEqual(A.layout_checksum(lay, edges), A.layout_checksum(lay, moved))

    def test_edge_outside_its_port_is_refused(self):
        lay = layout_of([machine("b", (0, 2))])
        with self.assertRaises(ValueError):
            A.document(lay, [A.Edge("source-to-isre", ("source", "s", "value", 0), ("machine", "b", "input", 1), 2)])

    def test_shared_input_cells_counted(self):
        self.assertEqual(A.shared_input_cells([machine("a", (0, 4)), machine("b", (2, 4))]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
