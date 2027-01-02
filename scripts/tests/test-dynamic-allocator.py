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
        self.assertEqual(by["fresh_zero_machine_c"], [-1.0, -1.0])  # newlyAllocatedDefaultValue (CI#1289)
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
        self.assertEqual(A.apply_migration([1.0, 2.0, 3.0], A.migration(n, n1)["ISRE"], 5), [1.0, 2.0, 3.0, -1.0, -1.0])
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
        self.assertEqual(cells, [7.0, 0.75, 12.0, 0.75, 3.0, 0.0, -1.0, -1.0])  # expectedPaddingSlot4 (CI#1289)


class TopK(unittest.TestCase):
    """§6.1 ingress and configuration refusals (Codex review of d0e6dda, CI#1278)."""

    def test_numeric_node_ids_tie_break_by_ascending_integer(self):  # §6.1(2)
        cells, chosen, rejected = A.topk([
            {"nodeId": 10, "nodeIndex": 10, "score": 0.5},
            {"nodeId": 2, "nodeIndex": 2, "score": 0.5},
        ], k=2)
        self.assertEqual(rejected, [])
        self.assertEqual([c["nodeId"] for c in chosen], [2, 10])  # integer order, not "10" < "2"
        self.assertEqual(cells, [2.0, 0.5, 10.0, 0.5])

    def test_string_node_ids_stay_bytewise(self):
        _, chosen, _ = A.topk([{"nodeId": "10", "nodeIndex": 1, "score": 0.5},
                               {"nodeId": "2", "nodeIndex": 0, "score": 0.5}], k=2)
        self.assertEqual([c["nodeId"] for c in chosen], ["10", "2"])

    def test_invalid_node_index_is_refused_at_ingress(self):
        bad = [float("nan"), float("inf"), -1, -3, 2.5, 7.0, True, "7", None]
        cands = [{"nodeId": f"bad{i}", "nodeIndex": v, "score": 1.0} for i, v in enumerate(bad)]
        cands.append({"nodeId": "ok", "nodeIndex": 0, "score": 0.25})
        cells, chosen, rejected = A.topk(cands, k=2)
        self.assertEqual(rejected, [f"bad{i}" for i in range(len(bad))])
        self.assertEqual(cells, [0.0, 0.25, -1.0, -1.0])  # index 0 valid, the sentinel never emitted as data
        for v in cells[0::2]:
            self.assertTrue(v == -1.0 or (v >= 0 and float(v).is_integer()))

    def test_node_index_outside_the_vocabulary_is_refused(self):  # §6.1(4)
        _, chosen, rejected = A.topk([{"nodeId": "in", "nodeIndex": 3, "score": 1.0},
                                      {"nodeId": "out", "nodeIndex": 4, "score": 1.0}], k=1, vocab_size=4)
        self.assertEqual(rejected, ["out"])
        self.assertEqual([c["nodeId"] for c in chosen], ["in"])

    def test_invalid_scores_and_ids_are_refused(self):
        _, _, rejected = A.topk([
            {"nodeId": "s_nan", "nodeIndex": 1, "score": float("nan")},
            {"nodeId": "s_inf", "nodeIndex": 1, "score": "inf"},
            {"nodeId": "s_text", "nodeIndex": 1, "score": "high"},
            {"nodeId": "s_bool", "nodeIndex": 1, "score": True},
            {"nodeId": 1.5, "nodeIndex": 1, "score": 1.0},
            {"nodeId": True, "nodeIndex": 1, "score": 1.0},
        ], k=1)
        self.assertEqual(rejected, ["s_nan", "s_inf", "s_text", "s_bool", 1.5, True])

    def test_invalid_k_is_a_configuration_error_never_a_wrong_width_frame(self):
        cands = [{"nodeId": "a", "nodeIndex": 0, "score": 1.0}, {"nodeId": "b", "nodeIndex": 1, "score": 0.5}]
        for k in (-1, 0, True, False, 1.5, "2", None):
            with self.assertRaises(ValueError, msg=repr(k)):
                A.topk(cands, k=k)
        for k in (1, 2, 5):
            self.assertEqual(len(A.topk(cands, k=k)[0]), 2 * k)

    def test_mixed_id_kinds_and_duplicates_are_refused(self):  # not defined by §6.1(2)
        with self.assertRaises(ValueError):
            A.topk([{"nodeId": "a", "nodeIndex": 0, "score": 1.0}, {"nodeId": 1, "nodeIndex": 1, "score": 1.0}], k=2)
        with self.assertRaises(ValueError):
            A.topk([{"nodeId": "a", "nodeIndex": 0, "score": 1.0}, {"nodeId": "a", "nodeIndex": 1, "score": 0.5}], k=2)

    def test_min_score(self):  # §6.1(3): default 0.0, unconfigured -inf
        cands = [{"nodeId": "neg", "nodeIndex": 0, "score": -0.5}, {"nodeId": "pos", "nodeIndex": 1, "score": 0.5}]
        self.assertEqual([c["nodeId"] for c in A.topk(cands, k=2)[1]], ["pos"])
        self.assertEqual([c["nodeId"] for c in A.topk(cands, k=2, min_score=None)[1]], ["pos", "neg"])
        for bad in (float("nan"), "0", True):
            with self.assertRaises(ValueError):
                A.topk(cands, k=2, min_score=bad)
        with self.assertRaises(ValueError):
            A.topk(cands, k=2, vocab_size=0)

    # Codex re-review of 85694a1: the float64 boundary.
    def test_node_index_must_survive_float64_packing_exactly(self):
        top = A.MAX_EXACT_INDEX  # 2**53 - 1
        cells, chosen, rejected = A.topk([{"nodeId": "edge", "nodeIndex": top, "score": 1.0}], k=1)
        self.assertEqual(rejected, [])
        self.assertEqual(int(cells[0]), chosen[0]["nodeIndex"])
        for index in (2**53, 2**53 + 1, 10**400):
            cells, chosen, rejected = A.topk([{"nodeId": "big", "nodeIndex": index, "score": 1.0}], k=1)
            self.assertEqual((cells, chosen, rejected), ([-1.0, -1.0], [], ["big"]), index)
        # Codex reproduction: admitted 2**53+1 used to pack as 2**53.
        cells, chosen, rejected = A.topk([{"nodeId": "large", "nodeIndex": 2**53 + 1, "score": 1}],
                                         1, vocab_size=2**53)
        self.assertEqual(rejected, ["large"])
        for bad in (2**53 + 1, 2**53 + 2):
            with self.assertRaises(ValueError):
                A.topk([], 1, vocab_size=bad)
        self.assertEqual(A.topk([], 1, vocab_size=2**53)[0], [-1.0, -1.0])

    def test_scores_and_thresholds_beyond_float64_are_refused_not_raised(self):
        cells, chosen, rejected = A.topk([{"nodeId": "huge", "nodeIndex": 1, "score": 10**400},
                                          {"nodeId": "ok", "nodeIndex": 2, "score": 2**60}], k=1)
        self.assertEqual(rejected, ["huge"])
        self.assertEqual(cells, [2.0, float(2**60)])  # a large but representable score is normalized
        with self.assertRaises(ValueError):
            A.topk([], 1, min_score=10**400)
        self.assertEqual(A.topk([{"nodeId": "a", "nodeIndex": 0, "score": 5.0}], 1, min_score=float("inf"))[1], [])
        self.assertEqual(len(A.topk([{"nodeId": "a", "nodeIndex": 0, "score": -5.0}], 1,
                                    min_score=float("-inf"))[1]), 1)
        self.assertEqual(len(A.topk([{"nodeId": "a", "nodeIndex": 0, "score": 3}], 1, min_score=2)[1]), 1)


class UnassertedSeed(unittest.TestCase):  # CI#1289, spec §3 "Unasserted Cells", DYN-10
    def test_a_grown_port_keeps_its_overlap_and_the_rest_is_unasserted(self):
        self.assertEqual(A.UNASSERTED, -1.0)
        self.assertEqual(A.apply_migration([0.0, 1.0], [(0, 0, 2)], 4), [0.0, 1.0, -1.0, -1.0])
        self.assertEqual(A.apply_migration([], [], 3), [-1.0, -1.0, -1.0])  # a new space: all unasserted

    def test_dyn10_run_length_round_trip(self):
        dense = [1.0, 0.0, -1.0, -1.0, -1.0, 1.0]
        runs = [{"offset": 0, "values": [1.0, 0.0]}, {"offset": 5, "values": [1.0]}]
        self.assertEqual(A.rle_encode(dense), runs)
        self.assertEqual(A.rle_decode(runs, len(dense)), dense)
        self.assertEqual(A.rle_encode([-1.0, -1.0, -1.0]), [])  # nothing asserted
        self.assertEqual(A.rle_encode([0.0, -1.0, -1.0]), [{"offset": 0, "values": [0.0]}])  # 0 is asserted

    def test_encode_is_the_one_canonical_form(self):
        for dense in ([], [0.0], [-1.0], [0.0, 0.0, 0.0], [1.0, -1.0, 1.0], [-1.0, 0.5, 0.25, -1.0, 2.0]):
            self.assertEqual(A.rle_decode(A.rle_encode(dense), len(dense)), dense, dense)

    def test_non_canonical_runs_are_refused(self):
        bad = {
            "touching": [{"offset": 0, "values": [1.0]}, {"offset": 1, "values": [0.0]}],
            "overlapping": [{"offset": 0, "values": [1.0, 1.0]}, {"offset": 1, "values": [0.0]}],
            "unsorted": [{"offset": 3, "values": [1.0]}, {"offset": 0, "values": [1.0]}],
            "empty run": [{"offset": 0, "values": []}],
            "-1 inside a run": [{"offset": 0, "values": [1.0, -1.0, 1.0]}],
            "past the end": [{"offset": 4, "values": [1.0, 1.0]}],
            "NaN": [{"offset": 0, "values": [float("nan")]}],
            "bool": [{"offset": 0, "values": [True]}],
            "negative offset": [{"offset": -1, "values": [1.0]}],
        }
        for name, runs in bad.items():
            with self.assertRaises(ValueError, msg=name):
                A.rle_decode(runs, 5)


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
