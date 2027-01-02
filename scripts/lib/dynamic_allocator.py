"""Reference oracle for the owner's dynamic ISRE/OSRE allocator draft (CI#1267, v3).

NON-NORMATIVE. The spec is the owner's draft (docs/DYNAMIC_ISRE_OSRE_ALLOCATOR_SPEC-v3.md
on CI#1267); where the two disagree, the spec wins and this module is wrong. It
implements only the parts that are deterministic, so five engines can be checked
against values rather than against each other:

  pack()            §4.3 canonical packing order -> contiguous offsets per side
  document()        §3   the layout as a JSON document (reservations + edges)
  serialize()       §3   RFC 8785 JCS of document()
  layout_checksum() §3   SHA-256 over serialize()
  migration()       §4.2 Migrate[N -> N+1]
  topk()            §6.1 deterministic TopK with sentinel padding
  from_corpus()     §3   machine and Source reservations, and the OSRE->ISRE and
                         Source->ISRE edges derived once at load time

Owner rulings, 2026-12-31 (CI#1267, the answers to determinism findings D1-D7):

  D1  Tuple order (ownerKind, ownerId, portId), byte-wise, rules packing, and the
      checksum's tables are written in that same order, not re-sorted.
  D2  A machine's ownerId is its `name`.
  D3  A legacy machine has two ports, `input` (ISRE) and `output` (OSRE), one per
      perceptualMapping region.
  D4  The layout is serialized with RFC 8785 JCS (lib/jcs.py) and hashed with
      SHA-256; the line format is gone.
  D5  A port whose length changes between epochs copies the overlap (the leading
      min(old, new) cells); new cells zero-fill. (The zero-fill is superseded by the
      -1 seed below; the overlap copy stands.)
  D6  Explicit Source->ISRE scatter edges, derived at load from the legacy overlap
      the same way OSRE->ISRE edges are; the PE scatters each Source value to every
      reading window in Stage 4.
  D7  The edge tables are part of layoutChecksum.

Owner rulings P-1..P-8 (2027-01-01, adopted as proposed on CI#1267; the spec text is
the owner's to write before the 2027-01-08 freeze):

  P-1  The document's shape: {"edges": [...], "isre": [...], "osre": [...]}, each
       reservation {ownerKind, ownerId, portId, offset, length}, each edge
       {kind, from: {ownerKind, ownerId, portId, offset}, to: {...}, length} with
       port-relative offsets. JCS orders the keys; this module orders the arrays.
  P-2  Edges are ordered by (kind, from, to, length), strings byte-wise and offsets
       numerically, from-tuple before to-tuple.
  P-3  A Source has one port, `value`; a Source's legacy region is its offset and
       length in today's ISRE.
  P-4  Offsets start at 0 on each side, in packing order, with no gaps or alignment.
  P-5  TopK candidates mixing string and integer nodeIds: §6.1(2) orders each kind, not
       a mix, so topk() refuses the set.
  P-6  Duplicate TopK nodeIds: the tie-break is undefined, so topk() refuses the set.
  P-7  §6.1(2) "ascending integer index when numeric" is read as the numeric nodeId's
       own value (which is then the vocabulary index), not nodeIndex.
  P-8  K = 0 is refused (a TopK node with no lanes reserves nothing); nodeIndex is
       bounded by 2**53 - 1 so float64 packing is exact (the TypeScript PE's
       MAX_SAFE_INTEGER).

Owner ruling, 2027-01-01 (CI#1289; spec §3 "Unasserted Cells"): a cell nothing
asserts holds -1 (UNASSERTED), not 0. Newly allocated and resize-grown cells are
-1, empty TopK slots are (-1, -1), and a frame has one canonical run-length form
(rle_encode / rle_decode): maximal, sorted, non-touching runs of asserted cells.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jcs  # noqa: E402  (RFC 8785, shared with the snapshot digest)

OWNER_KINDS = ("machine", "clone", "source", "a2a", "topk")  # §3, locked lowercase enum
SIDES = ("ISRE", "OSRE")
EDGE_KINDS = ("osre-to-isre", "source-to-isre")
SOURCE_PORT = "value"  # P-3


@dataclass(frozen=True)
class Reservation:
    side: str        # "ISRE" | "OSRE"
    owner_kind: str  # one of OWNER_KINDS
    owner_id: str
    port_id: str
    length: int

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.owner_kind, self.owner_id, self.port_id)

    def __post_init__(self) -> None:
        if self.side not in SIDES:
            raise ValueError(f"side {self.side!r}")
        if self.owner_kind not in OWNER_KINDS:
            raise ValueError(f"ownerKind {self.owner_kind!r} is not in {OWNER_KINDS}")
        if not isinstance(self.length, int) or isinstance(self.length, bool) or self.length <= 0:
            raise ValueError(f"length {self.length!r} for {self.key}")
        if any(not isinstance(p, str) or p == "" for p in self.key):
            raise ValueError(f"empty key part in {self.key}")


@dataclass(frozen=True)
class Edge:
    kind: str                       # one of EDGE_KINDS
    src: tuple[str, str, str, int]  # (ownerKind, ownerId, portId, port-relative offset)
    dst: tuple[str, str, str, int]
    length: int

    def __post_init__(self) -> None:
        if self.kind not in EDGE_KINDS:
            raise ValueError(f"edge kind {self.kind!r}")
        if self.length <= 0:
            raise ValueError("edge length must be positive")


@dataclass(frozen=True)
class Slot:
    reservation: Reservation
    offset: int


def _b(s: str) -> bytes:
    return s.encode("utf-8")


def _tuple_key(r: Reservation) -> tuple[bytes, bytes, bytes]:
    return (_b(r.owner_kind), _b(r.owner_id), _b(r.port_id))  # D1


def _edge_key(e: Edge) -> tuple:
    end = lambda t: (_b(t[0]), _b(t[1]), _b(t[2]), t[3])
    return (_b(e.kind), end(e.src), end(e.dst), e.length)  # P-2


def pack(reservations: Iterable[Reservation]) -> dict[str, list[Slot]]:
    """D1 tuple order, P-4 contiguous offsets. Returns {side: [Slot, ...]}."""
    by_side: dict[str, list[Reservation]] = {s: [] for s in SIDES}
    seen: set[tuple[str, tuple[str, str, str]]] = set()
    for r in reservations:
        if (r.side, r.key) in seen:
            raise ValueError(f"duplicate reservation {r.side} {r.key}")
        seen.add((r.side, r.key))
        by_side[r.side].append(r)
    out: dict[str, list[Slot]] = {}
    for side, rs in by_side.items():
        off, slots = 0, []
        for r in sorted(rs, key=_tuple_key):
            slots.append(Slot(r, off))
            off += r.length
        out[side] = slots
    return out


def cell_counts(layout: dict[str, list[Slot]]) -> dict[str, int]:
    return {"isrePackedCells": sum(s.reservation.length for s in layout["ISRE"]),
            "osrePackedCells": sum(s.reservation.length for s in layout["OSRE"])}


def check_edges(layout: dict[str, list[Slot]], edges: Iterable[Edge]) -> None:
    """Every edge's ends are reserved ports and stay inside them."""
    ports = {(side, s.reservation.key): s.reservation.length for side in SIDES for s in layout[side]}
    for e in edges:
        src_side = "OSRE" if e.kind == "osre-to-isre" else "ISRE"
        for side, end in ((src_side, e.src), ("ISRE", e.dst)):
            n = ports.get((side, end[:3]))
            if n is None:
                raise ValueError(f"{e.kind} edge names an unreserved {side} port {end[:3]}")
            if end[3] < 0 or end[3] + e.length > n:
                raise ValueError(f"{e.kind} edge leaves {side} port {end[:3]} (length {n})")


def document(layout: dict[str, list[Slot]], edges: Iterable[Edge] = ()) -> dict[str, Any]:
    """P-1 shape; tables in D1 order, edges in P-2 order (D7: edges included)."""
    edges = sorted(edges, key=_edge_key)
    check_edges(layout, edges)
    row = lambda s: {"ownerKind": s.reservation.owner_kind, "ownerId": s.reservation.owner_id,
                     "portId": s.reservation.port_id, "offset": s.offset, "length": s.reservation.length}
    end = lambda t: {"ownerKind": t[0], "ownerId": t[1], "portId": t[2], "offset": t[3]}
    return {"isre": [row(s) for s in layout["ISRE"]],
            "osre": [row(s) for s in layout["OSRE"]],
            "edges": [{"kind": e.kind, "from": end(e.src), "to": end(e.dst), "length": e.length} for e in edges]}


def serialize(layout: dict[str, list[Slot]], edges: Iterable[Edge] = ()) -> str:
    return jcs.dumps(document(layout, edges))  # D4


def layout_checksum(layout: dict[str, list[Slot]], edges: Iterable[Edge] = ()) -> str:
    return hashlib.sha256(_b(serialize(layout, edges))).hexdigest()


def migration(old: dict[str, list[Slot]], new: dict[str, list[Slot]]) -> dict[str, list[tuple[int, int, int]]]:
    """§4.2 Migrate[N -> N+1]: per side, (oldOffset, newOffset, length) for every key
    owned in both epochs, copying min(old, new) leading cells (D5). Everything else in
    `new` is unasserted (-1, CI#1289); everything only in `old` is dropped."""
    out: dict[str, list[tuple[int, int, int]]] = {}
    for side in SIDES:
        before = {s.reservation.key: s for s in old[side]}
        moves = []
        for s in new[side]:
            o = before.get(s.reservation.key)
            if o is not None:
                moves.append((o.offset, s.offset, min(o.reservation.length, s.reservation.length)))
        out[side] = moves
    return out


def apply_migration(vector: list[float], moves: list[tuple[int, int, int]], new_size: int) -> list[float]:
    nxt = [UNASSERTED] * new_size  # §4.2: new cells start unasserted (CI#1289)
    for src, dst, n in moves:
        nxt[dst:dst + n] = vector[src:src + n]
    return nxt


def scatter(layout: dict[str, list[Slot]], edges: Iterable[Edge], isre: list[float],
            osre: list[float] | None = None) -> list[float]:
    """Stage 4 fold of the edges into ISRE(N+1): each edge copies its source cells
    (a Source lane in ISRE, or an OSRE port) onto its reading window (D6)."""
    at = {(side, s.reservation.key): s.offset for side in SIDES for s in layout[side]}
    nxt = list(isre)
    for e in sorted(edges, key=_edge_key):
        if e.kind == "source-to-isre":
            base, buf = at[("ISRE", e.src[:3])], isre
        else:
            if osre is None:
                continue
            base, buf = at[("OSRE", e.src[:3])], osre
        dst = at[("ISRE", e.dst[:3])] + e.dst[3]
        nxt[dst:dst + e.length] = buf[base + e.src[3]:base + e.src[3] + e.length]
    return nxt


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# The largest bound under which every integer survives float64 packing exactly
# (2**53 - 1, JavaScript's Number.MAX_SAFE_INTEGER, so the TypeScript PE agrees).
MAX_EXACT_INDEX = 2**53 - 1

#: The value of a cell nothing asserts (CI#1289). Never a letter or an output value.
UNASSERTED = -1.0


def _float64(v: Any) -> float:
    """v as an IEEE-754 float64, or NaN when it is not a number (bool and text that is
    not a number included) or does not fit (OverflowError on a huge integer)."""
    if isinstance(v, bool):
        return math.nan
    try:
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return math.nan


def topk(candidates: Iterable[dict[str, Any]], k: int, min_score: float | None = 0.0,
         sentinel: float = UNASSERTED, vocab_size: int | None = None,
         ) -> tuple[list[float], list[dict[str, Any]], list[Any]]:
    """§6.1. Returns (2K packed cells, selected candidates in order, rejected nodeIds).

    Configuration errors raise ValueError, so no wrong-width frame is ever emitted:
    - K is an integer >= 1 (bool excluded). The frame is 2K cells; a TopK node with no
      lanes would reserve nothing, so K = 0 is refused rather than given a meaning.
    - min_score is a number representable as a float64 other than NaN (+-inf allowed),
      or None for the spec's "unconfigured" -inf.
    - vocab_size, when given, is an integer in [1, 2**53] bounding nodeIndex.

    Ingress refusal (the candidate is dropped and its nodeId returned in `rejected`):
    - a score that is not a finite float64 (NaN, inf, a string that parses to one, or
      an integer too large for a float64);
    - a nodeIndex that is not an integer (bool and fractional refused), is negative, is
      >= vocab_size, or exceeds MAX_EXACT_INDEX (2**53 - 1), above which float64 packing
      would emit a different integer than the one selected. Indices are vocabulary
      positions, so the -1.0 padding sentinel can never be a valid index;
    - a nodeId that is neither a string nor an integer.

    Ordering (§6.1(2)): score DESC, then ascending byte-wise nodeId, or ascending integer
    when the nodeIds are numeric. The spec defines each ordering but not a mix of the two,
    so a candidate set mixing string and integer nodeIds raises, as does a duplicate nodeId
    (its tie-break would be undefined). -0.0 becomes +0.0; the threshold is
    score >= min_score; unused slots are unasserted: (sentinel, -1.0), both -1 by
    default (CI#1289), so no CES letter can match an empty rank."""
    if not _is_int(k) or k < 1:
        raise ValueError(f"TopK K must be an integer >= 1, got {k!r}")
    if min_score is None:
        threshold = -math.inf
    else:
        threshold = _float64(min_score) if isinstance(min_score, (int, float)) else math.nan
        if math.isnan(threshold):
            raise ValueError(f"TopK minScore must be a float64 number or None, got {min_score!r}")
    if vocab_size is not None and (not _is_int(vocab_size) or not 1 <= vocab_size <= MAX_EXACT_INDEX + 1):
        raise ValueError(f"TopK vocabulary size must be an integer in [1, 2**53], got {vocab_size!r}")
    kept: list[dict[str, Any]] = []
    rejected: list[Any] = []
    for c in candidates:
        node_id, index = c.get("nodeId"), c.get("nodeIndex")
        s = _float64(c.get("score"))  # "NaN"/"inf" strings parse to non-finite
        if (not math.isfinite(s)
                or not (isinstance(node_id, str) or _is_int(node_id))
                or not _is_int(index) or not 0 <= index <= MAX_EXACT_INDEX
                or (vocab_size is not None and index >= vocab_size)):
            rejected.append(node_id)
            continue
        s = 0.0 if s == 0.0 else s  # -0.0 -> +0.0
        if s >= threshold:
            kept.append({"nodeId": node_id, "nodeIndex": index, "score": s})
    numeric = {_is_int(c["nodeId"]) for c in kept}
    if len(numeric) > 1:
        raise ValueError("TopK candidates mix string and integer nodeIds; §6.1(2) orders each, not a mix")
    ids = [c["nodeId"] for c in kept]
    if len(ids) != len(set(ids)):
        raise ValueError(f"TopK nodeIds must be unique: {sorted({i for i in ids if ids.count(i) > 1}, key=str)}")
    if numeric == {True}:
        kept.sort(key=lambda c: (-c["score"], c["nodeId"]))
    else:
        kept.sort(key=lambda c: (-c["score"], _b(c["nodeId"])))
    chosen = kept[:k]
    cells: list[float] = []
    for c in chosen:
        packed = float(c["nodeIndex"])
        assert int(packed) == c["nodeIndex"]  # exact by MAX_EXACT_INDEX
        cells += [packed, c["score"]]
    cells += [sentinel, UNASSERTED] * (k - len(chosen))
    assert len(cells) == 2 * k
    return cells, chosen, rejected


# ── run-length form (CI#1289; spec §3 "Unasserted Cells") ──────────────────

def rle_encode(dense: list[float]) -> list[dict[str, Any]]:
    """The canonical run-length form of a frame: maximal runs of consecutive asserted
    (not -1) cells, sorted by offset. Every cell outside a run is -1."""
    runs: list[dict[str, Any]] = []
    for i, v in enumerate(dense):
        if v == UNASSERTED:
            continue
        if runs and runs[-1]["offset"] + len(runs[-1]["values"]) == i:
            runs[-1]["values"].append(v)
        else:
            runs.append({"offset": i, "values": [v]})
    return runs


def rle_decode(runs: Iterable[dict[str, Any]], size: int) -> list[float]:
    """Expand a run-length frame of `size` cells. Refuses a non-canonical form (unsorted,
    touching or overlapping runs, an empty run, -1 inside a run, or a run past the end), so
    one frame has exactly one accepted encoding."""
    if not _is_int(size) or size < 0:
        raise ValueError(f"frame size must be an integer >= 0, got {size!r}")
    dense = [UNASSERTED] * size
    end = -1  # the first cell after the previous run; a new run must start after it
    for r in runs:
        off, vals = r.get("offset"), r.get("values")
        if not _is_int(off) or off < 0 or not isinstance(vals, list) or not vals:
            raise ValueError(f"malformed run {r!r}")
        if off <= end:
            raise ValueError(f"run at {off} is unsorted, overlaps or touches the previous run (non-canonical)")
        if off + len(vals) > size:
            raise ValueError(f"run at {off} of {len(vals)} cells passes the frame end {size}")
        for v in vals:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v == UNASSERTED:
                raise ValueError(f"run at {off} holds {v!r}; a run holds only asserted finite values")
        dense[off:off + len(vals)] = [float(v) for v in vals]
        end = off + len(vals)
    return dense


# ── corpus ──────────────────────────────────────────────────────────────────

def _region(r: Any) -> tuple[int, int] | None:
    if isinstance(r, dict) and isinstance(r.get("offset"), int) and isinstance(r.get("length"), int) and r["length"] > 0:
        return r["offset"], r["length"]
    return None


def read_machine(path: Path) -> dict[str, Any] | None:
    doc = json.loads(path.read_text())
    m = doc.get("machine") if isinstance(doc, dict) and isinstance(doc.get("machine"), dict) else doc
    if not isinstance(m, dict) or not isinstance(m.get("perceptualMapping"), dict):
        return None
    pm = m["perceptualMapping"]
    return {"name": m.get("name") or path.stem,  # D2
            "input": _region(pm.get("input")), "output": _region(pm.get("output"))}


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> tuple[int, int, int] | None:
    lo, hi = max(a[0], b[0]), min(a[0] + a[1], b[0] + b[1])
    return (lo - a[0], lo - b[0], hi - lo) if lo < hi else None


def from_corpus(machines: list[dict[str, Any]], sources: Iterable[dict[str, Any]] = ()) -> tuple[list[Reservation], list[Edge]]:
    """§3 load rule with D3 ports and D6 Source edges. `sources` are
    {"id", "offset", "length"} in today's ISRE coordinates (P-3)."""
    res: list[Reservation] = []
    for m in machines:
        if m["input"]:
            res.append(Reservation("ISRE", "machine", m["name"], "input", m["input"][1]))
        if m["output"]:
            res.append(Reservation("OSRE", "machine", m["name"], "output", m["output"][1]))
    srcs = [(s["id"], (s["offset"], s["length"])) for s in sources]
    for sid, (_, n) in srcs:
        res.append(Reservation("ISRE", "source", sid, SOURCE_PORT, n))
    edges: list[Edge] = []
    readers = [m for m in machines if m["input"]]
    for p in machines:
        if p["output"]:
            for c in readers:
                hit = _overlaps(p["output"], c["input"])
                if hit:
                    edges.append(Edge("osre-to-isre", ("machine", p["name"], "output", hit[0]),
                                      ("machine", c["name"], "input", hit[1]), hit[2]))
    for sid, region in srcs:
        for c in readers:
            hit = _overlaps(region, c["input"])
            if hit:
                edges.append(Edge("source-to-isre", ("source", sid, SOURCE_PORT, hit[0]),
                                  ("machine", c["name"], "input", hit[1]), hit[2]))
    return res, sorted(edges, key=_edge_key)


def shared_input_cells(machines: list[dict[str, Any]]) -> int:
    """Legacy ISRE cells inside more than one machine's input window: under packing
    each window has its own copy, kept equal by the D6 Source->ISRE scatter."""
    seen: dict[int, int] = {}
    for m in machines:
        if m["input"]:
            for c in range(m["input"][0], m["input"][0] + m["input"][1]):
                seen[c] = seen.get(c, 0) + 1
    return sum(1 for v in seen.values() if v > 1)


# ── golden layouts for real corpora ─────────────────────────────────────────

def _manifest_files(machines_dir: Path, manifest: Path | None, extra: list[Path]) -> list[Path]:
    if manifest is None:
        return sorted(machines_dir.rglob("*.json"))
    out = []
    for line in manifest.read_text().splitlines():
        rel = line.strip()
        if not rel or rel.startswith("#"):
            continue
        f = machines_dir / rel
        if not f.is_file():  # localAI's own machines, named by basename
            f = next((h for d in extra for h in sorted(d.rglob(Path(rel).name)) if h.is_file()), f)
        out.append(f)
    return out


def golden(machines_dir: Path, manifest: Path | None, extra: list[Path],
           sources: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    machines, skipped = [], []
    for f in _manifest_files(machines_dir, manifest, extra):
        try:
            m = read_machine(f)
        except (OSError, ValueError) as e:
            skipped.append(f"{f.name}: {e.__class__.__name__}")
            continue
        if m is None:
            skipped.append(f"{f.name}: no perceptualMapping")
        else:
            machines.append(m)
    res, edges = from_corpus(machines, sources or ())
    layout = pack(res)
    by_kind = {k: sum(1 for e in edges if e.kind == k) for k in EDGE_KINDS}
    return {"format": "re-dynamic-layout-oracle/2",
            "spec": "CI#1267 allocator v3 + owner rulings D1-D7 (2026-12-31) and P-1..P-8 (2027-01-01)",
            "corpus": str(manifest.name) if manifest else "full",
            "machines": len(machines), "sources": len(sources or ()), "skipped": skipped,
            **cell_counts(layout),
            "edges": by_kind,
            "layoutChecksum": layout_checksum(layout, edges),
            "sharedLegacyInputCells": shared_input_cells(machines)}


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Golden packed layouts under the CI#1267 draft and rulings (non-normative).")
    ap.add_argument("--machines", required=True, type=Path)
    ap.add_argument("--manifest", action="append", type=Path, default=[])
    ap.add_argument("--extra-dir", action="append", type=Path, default=[])
    ap.add_argument("--sources", type=Path, help='JSON list of {"id","offset","length"} in today\'s ISRE coordinates')
    a = ap.parse_args(argv)
    sources = json.loads(a.sources.read_text()) if a.sources else None
    for mf in (a.manifest or [None]):
        print(json.dumps(golden(a.machines, mf, a.extra_dir, sources), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
