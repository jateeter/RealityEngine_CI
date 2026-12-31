"""Reference oracle for the owner's dynamic ISRE/OSRE allocator draft (CI#1267, v3).

NON-NORMATIVE. The spec is the owner's draft (docs/DYNAMIC_ISRE_OSRE_ALLOCATOR_SPEC-v3.md
on CI#1267) and this module tracks it; where the two disagree, the spec wins and this
module is wrong. It implements only the parts the draft makes deterministic, so that
five engines can be checked against values rather than against each other:

  pack()            §4.3 canonical packing order -> contiguous offsets per side
  serialize()       §3   canonical reservation-table text
  layout_checksum() §3   SHA-256 over serialize()
  migration()       §4.2 Migrate[N -> N+1] (persisting keys copy, new cells zero-fill,
                         unloaded cells omitted)
  topk()            §6.1 deterministic TopK with sentinel padding
  from_corpus()     §3   machine reservations and the implicit OSRE->ISRE overlap edges
                         derived once at corpus-load time

Every place the draft does not decide is an ASSUMPTION below, named A-<n>, and raised
on CI#1267 for the owner. The module refuses to guess where a choice would change the
bytes: it raises SpecAmbiguity instead.

  A-1  ownerId for a machine is its `name` (the key the engines use today). 10 corpus
       machines have a distinct `id` and file stem; each choice is a different checksum.
  A-2  A legacy machine has exactly two ports: `input` (ISRE) and `output` (OSRE),
       one per perceptualMapping region. The draft's port names (`in_step1`,
       `trigger`) have no derivation from machine JSON.
  A-3  The section header lines are the bare words `ISRE` and `OSRE`; lines are joined
       with LF and there is no LF after the last line.
  A-4  Offsets start at 0 on each side and are assigned in packing order with no gaps
       or alignment.
  A-5  A key whose length changes between epochs is not a persisting cell: it is
       deallocated and reallocated, so it zero-fills (§4.2 only speaks of cells
       "owned across both" epochs).
  A-6  Edges are not part of layoutChecksum (§3 serializes reservations only).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

OWNER_KINDS = ("machine", "clone", "source", "a2a", "topk")  # §3, locked lowercase enum
SIDES = ("ISRE", "OSRE")
DONT_CARE = -1


class SpecAmbiguity(ValueError):
    """The draft does not determine the bytes for this input."""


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
        if not isinstance(self.length, int) or self.length <= 0:
            raise ValueError(f"length {self.length!r} for {self.key}")
        for part in self.key:
            # The line format is `kind|id|port|offset|length`: a `|` or LF in a key
            # would make two different tables serialize alike.
            if "|" in part or "\n" in part or part == "":
                raise SpecAmbiguity(f"key part {part!r} cannot be serialized unambiguously")


@dataclass(frozen=True)
class Slot:
    reservation: Reservation
    offset: int


def _b(s: str) -> bytes:
    return s.encode("utf-8")


def _tuple_key(r: Reservation) -> tuple[bytes, bytes, bytes]:
    # §4.3: sort by (ownerKind, ownerId, portId), byte-wise lexicographic.
    return (_b(r.owner_kind), _b(r.owner_id), _b(r.port_id))


def _line_prefix(r: Reservation) -> bytes:
    return _b(f"{r.owner_kind}|{r.owner_id}|{r.port_id}|")


def pack(reservations: Iterable[Reservation]) -> dict[str, list[Slot]]:
    """§4.3 canonical order, A-4 contiguous offsets. Returns {side: [Slot, ...]}."""
    by_side: dict[str, list[Reservation]] = {s: [] for s in SIDES}
    seen: set[tuple[str, tuple[str, str, str]]] = set()
    for r in reservations:
        if (r.side, r.key) in seen:
            raise ValueError(f"duplicate reservation {r.side} {r.key}")
        seen.add((r.side, r.key))
        by_side[r.side].append(r)
    out: dict[str, list[Slot]] = {}
    for side, rs in by_side.items():
        ordered = sorted(rs, key=_tuple_key)
        # §3 sorts the serialized *lines*; §4.3 sorts the *tuple*. They differ when
        # one id is a prefix of another followed by a byte below `|` (0x7C), e.g.
        # `a` / `a-b` or port `in` / `in_step1`. Then packing order and checksum line
        # order disagree and an engine following either reading is "correct".
        if [_line_prefix(r) for r in ordered] != sorted(_line_prefix(r) for r in rs):
            raise SpecAmbiguity(f"{side}: tuple order (§4.3) and line order (§3) disagree")
        off, slots = 0, []
        for r in ordered:
            slots.append(Slot(r, off))
            off += r.length
        out[side] = slots
    return out


def cell_counts(layout: dict[str, list[Slot]]) -> dict[str, int]:
    return {"isrePackedCells": sum(s.reservation.length for s in layout["ISRE"]),
            "osrePackedCells": sum(s.reservation.length for s in layout["OSRE"])}


def serialize(layout: dict[str, list[Slot]]) -> str:
    """§3 canonical text (A-3 header words, no trailing LF)."""
    lines: list[str] = []
    for side in SIDES:
        lines.append(side)
        rows = [f"{s.reservation.owner_kind}|{s.reservation.owner_id}|{s.reservation.port_id}|"
                f"{s.offset}|{s.reservation.length}" for s in layout[side]]
        lines.extend(sorted(rows, key=_b))
    return "\n".join(lines)


def layout_checksum(layout: dict[str, list[Slot]]) -> str:
    return hashlib.sha256(_b(serialize(layout))).hexdigest()


def migration(old: dict[str, list[Slot]], new: dict[str, list[Slot]]) -> dict[str, list[tuple[int, int, int]]]:
    """§4.2 Migrate[N -> N+1]: per side, (oldOffset, newOffset, length) for every key
    owned in both epochs with the same length (A-5). Everything else in `new`
    zero-fills; everything only in `old` is dropped."""
    out: dict[str, list[tuple[int, int, int]]] = {}
    for side in SIDES:
        before = {s.reservation.key: s for s in old[side]}
        moves = []
        for s in new[side]:
            o = before.get(s.reservation.key)
            if o is not None and o.reservation.length == s.reservation.length:
                moves.append((o.offset, s.offset, s.reservation.length))
        out[side] = moves
    return out


def apply_migration(vector: list[float], moves: list[tuple[int, int, int]], new_size: int) -> list[float]:
    nxt = [0.0] * new_size  # §4.2 zero-fill invariant
    for src, dst, n in moves:
        nxt[dst:dst + n] = vector[src:src + n]
    return nxt


def topk(candidates: Iterable[dict[str, Any]], k: int, min_score: float = 0.0,
         sentinel: float = -1.0) -> tuple[list[float], list[dict[str, Any]], list[str]]:
    """§6.1. Returns (2K packed cells, selected pairs in order, rejected nodeIds).

    NaN/non-finite scores are rejected at ingress; -0.0 becomes +0.0; order is score
    DESC then nodeId ASC (byte-wise); threshold is score >= min_score; unused slots
    are padded with (sentinel, 0.0)."""
    kept, rejected = [], []
    for c in candidates:
        s = float(c["score"])  # "NaN" and "inf" strings parse to non-finite and are rejected
        if not math.isfinite(s):
            rejected.append(c["nodeId"])
            continue
        s = 0.0 if s == 0.0 else s  # -0.0 -> +0.0
        if s >= min_score:
            kept.append({"nodeId": c["nodeId"], "nodeIndex": c["nodeIndex"], "score": s})
    kept.sort(key=lambda c: (-c["score"], _b(c["nodeId"])))
    chosen = kept[:k]
    cells: list[float] = []
    for c in chosen:
        cells += [float(c["nodeIndex"]), c["score"]]
    cells += [sentinel, 0.0] * (k - len(chosen))
    return cells, chosen, rejected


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
    return {"name": m.get("name") or path.stem,  # A-1
            "input": _region(pm.get("input")), "output": _region(pm.get("output"))}


def from_corpus(machines: list[dict[str, Any]]) -> tuple[list[Reservation], list[dict[str, Any]]]:
    """§3 load rule. Reservations (A-2) plus the implicit OSRE->ISRE edges: wherever a
    producer's legacy output range overlaps a consumer's legacy input range, one edge
    per overlapping run, in port-relative coordinates."""
    res: list[Reservation] = []
    for m in machines:
        if m["input"]:
            res.append(Reservation("ISRE", "machine", m["name"], "input", m["input"][1]))
        if m["output"]:
            res.append(Reservation("OSRE", "machine", m["name"], "output", m["output"][1]))
    edges = []
    for p in machines:
        if not p["output"]:
            continue
        po, pl = p["output"]
        for c in machines:
            if not c["input"]:
                continue
            co, cl = c["input"]
            lo, hi = max(po, co), min(po + pl, co + cl)
            if lo < hi:
                edges.append({"producer": p["name"], "outPort": "output", "outOffset": lo - po,
                              "consumer": c["name"], "inPort": "input", "inOffset": lo - co,
                              "length": hi - lo})
    edges.sort(key=lambda e: (_b(e["producer"]), _b(e["consumer"]), e["outOffset"]))
    return res, edges


def shared_input_cells(machines: list[dict[str, Any]]) -> int:
    """Legacy ISRE cells inside more than one machine's input window. Under packing
    each machine gets its own copy; the draft defines no ISRE->ISRE (or Source ->
    machine input) binding that keeps the copies equal (raised on CI#1267)."""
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


def golden(machines_dir: Path, manifest: Path | None, extra: list[Path]) -> dict[str, Any]:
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
    res, edges = from_corpus(machines)
    layout = pack(res)
    return {"format": "re-dynamic-layout-oracle/1",
            "spec": "CI#1267 DYNAMIC_ISRE_OSRE_ALLOCATOR_SPEC-v3 (owner draft; assumptions A-1..A-6)",
            "corpus": str(manifest.name) if manifest else "full",
            "machines": len(machines), "skipped": skipped,
            **cell_counts(layout),
            "layoutChecksum": layout_checksum(layout),
            "implicitEdges": len(edges),
            "sharedLegacyInputCells": shared_input_cells(machines)}


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Golden packed layouts under the CI#1267 draft (non-normative).")
    ap.add_argument("--machines", required=True, type=Path)
    ap.add_argument("--manifest", action="append", type=Path, default=[])
    ap.add_argument("--extra-dir", action="append", type=Path, default=[])
    a = ap.parse_args(argv)
    for mf in (a.manifest or [None]):
        print(json.dumps(golden(a.machines, mf, a.extra_dir), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
