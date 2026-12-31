#!/usr/bin/env python3
"""Measure how much of the Reality Event space a corpus uses (plan A1 step 1).

The baseline the dynamic ISRE/OSRE allocator (CI#1076, CI#1267) is judged
against. Three levels, for the ISRE (machine input regions) and the OSRE
(machine output regions):

  extent     the space a static layout needs: max(offset + length) over
             every region, i.e. the dimension the engines grow to;
  reserved   cells inside some machine's region (what static allocation
             holds for the corpus);
  tested     ISRE cells some CES element tests (a value other than the
             don't-care -1, SURFACE_SPEC 1.6.2); OSRE cells some output
             event's vector writes.

Also: cells reserved by more than one machine (shared), per-domain figures,
and the per-domain span (max - min + 1) a domain-relative relocation would
pack. Counts come from the corpus at hand; nothing here is a pinned constant
(owner, 2026-12-20).

Usage:
  python3 scripts/measure-reality-event-utilization.py \
      --machines ../RealityEngine_Machines/machines \
      [--manifest config/regression-corpus.txt ...] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

DONT_CARE = -1


def region(r: Any) -> tuple[int, int] | None:
    if isinstance(r, dict) and isinstance(r.get("offset"), (int, float)) and isinstance(r.get("length"), (int, float)):
        o, n = int(r["offset"]), int(r["length"])
        return (o, n) if n > 0 else None
    return None


def domain_of(rel: str) -> str:
    """The corpus domain: the machines/domains/<name>/ directory (a machine's
    metadata category is a finer label, not its domain)."""
    parts = Path(rel).parts
    if len(parts) > 2 and parts[0] == "domains":
        return parts[1]
    return parts[0] if len(parts) > 1 else "(top level)"


def resolve(machines_dir: Path, extra: list[Path], rel: str) -> tuple[Path, str]:
    """A manifest entry: under the corpus, else by basename in an extra directory
    (localAIStack/data/machines holds localAI's own machines, which the
    regression manifest names)."""
    f = machines_dir / rel
    if f.is_file():
        return f, rel
    for d in extra:
        hit = next((p for p in sorted(d.rglob(Path(rel).name)) if p.is_file()), None)
        if hit:
            return hit, f"{d.name}/{hit.relative_to(d)}"
    return f, rel


def load(machines_dir: Path, manifest: Path | None, extra: list[Path]) -> tuple[list[dict[str, Any]], list[str]]:
    if manifest:
        rels = [ln.strip() for ln in manifest.read_text().splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        files = [resolve(machines_dir, extra, r) for r in rels]
    else:
        files = [(f, str(f.relative_to(machines_dir))) for f in sorted(machines_dir.rglob("*.json"))]
    out, skipped = [], []
    for f, rel in files:
        try:
            doc = json.loads(f.read_text())
        except (OSError, ValueError) as e:
            skipped.append(f"{rel}: {e.__class__.__name__}")
            continue
        m = doc.get("machine") if isinstance(doc, dict) and isinstance(doc.get("machine"), dict) else doc
        if not isinstance(m, dict) or not isinstance(m.get("perceptualMapping"), dict):
            skipped.append(f"{rel}: no perceptualMapping")
            continue
        pm = m["perceptualMapping"]
        inp, outp = region(pm.get("input")), region(pm.get("output"))
        tested_in: set[int] = set()
        written_out: set[int] = set()
        for seq in m.get("sequences") or []:
            for ev in seq.get("events") or []:
                if inp:
                    for i, el in enumerate(ev.get("elements") or []):
                        v = el.get("value") if isinstance(el, dict) else el
                        if v != DONT_CARE and i < inp[1]:
                            tested_in.add(inp[0] + i)
                if outp:
                    for oe in ev.get("outputEvents") or []:
                        for i, v in enumerate(oe.get("vector") or []):
                            if v != DONT_CARE and i < outp[1]:
                                written_out.add(outp[0] + i)
        out.append({"name": m.get("name") or rel, "rel": rel, "domain": domain_of(rel),
                    "input": inp, "output": outp, "testedIn": tested_in, "writtenOut": written_out})
    return out, skipped


def cells(r: tuple[int, int] | None) -> range:
    return range(r[0], r[0] + r[1]) if r else range(0)


def side(machines: list[dict[str, Any]], key: str, used_key: str) -> dict[str, Any]:
    owners: dict[int, int] = defaultdict(int)
    used: set[int] = set()
    extent = 0
    for m in machines:
        for c in cells(m[key]):
            owners[c] += 1
        used |= m[used_key]
        if m[key]:
            extent = max(extent, m[key][0] + m[key][1])
    reserved = len(owners)
    pct = lambda n: round(100.0 * n / extent, 2) if extent else 0.0
    return {"extent": extent, "reservedCells": reserved, "reservedPct": pct(reserved),
            "usedCells": len(used), "usedPct": pct(len(used)),
            "usedOfReservedPct": round(100.0 * len(used) / reserved, 2) if reserved else 0.0,
            "sharedCells": sum(1 for n in owners.values() if n > 1),
            "maxOwnersOfOneCell": max(owners.values(), default=0)}


def per_domain(machines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in machines:
        by[m["domain"]].append(m)
    rows = []
    for d, ms in sorted(by.items()):
        row: dict[str, Any] = {"domain": d, "machines": len(ms)}
        for key, used_key, label in (("input", "testedIn", "isre"), ("output", "writtenOut", "osre")):
            res = set().union(*(set(cells(m[key])) for m in ms))
            used = set().union(*(m[used_key] for m in ms))
            span = (max(res) - min(res) + 1) if res else 0
            row[label] = {"reservedCells": len(res), "usedCells": len(used), "span": span,
                          "spanOffset": min(res) if res else None}
        rows.append(row)
    return rows


def git_head(path: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "--short=12", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def measure(machines_dir: Path, manifest: Path | None, extra: list[Path]) -> dict[str, Any]:
    ms, skipped = load(machines_dir, manifest, extra)
    return {"corpus": str(manifest) if manifest else f"{machines_dir} (all)", "machines": len(ms),
            "skipped": skipped, "isre": side(ms, "input", "testedIn"), "osre": side(ms, "output", "writtenOut"),
            "domains": per_domain(ms)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--machines", required=True, type=Path)
    ap.add_argument("--manifest", action="append", type=Path, default=[],
                    help="a corpus manifest (relative paths under --machines); repeatable; the full directory is always measured")
    ap.add_argument("--extra-dir", action="append", type=Path, default=[],
                    help="also resolve a manifest entry by basename here (e.g. localAIStack/data/machines); repeatable")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    if not a.machines.is_dir():
        print(f"no machines directory at {a.machines}", file=sys.stderr)
        return 2
    report = {"format": "re-utilization/1", "machinesCommit": git_head(a.machines),
              "corpora": [measure(a.machines, None, [])] + [measure(a.machines, m, a.extra_dir) for m in a.manifest]}
    for c in report["corpora"]:
        i, o = c["isre"], c["osre"]
        print(f"{c['corpus']}: {c['machines']} machines ({len(c['skipped'])} skipped)")
        print(f"  ISRE extent {i['extent']}: reserved {i['reservedCells']} ({i['reservedPct']}%), "
              f"tested {i['usedCells']} ({i['usedPct']}%; {i['usedOfReservedPct']}% of reserved), shared {i['sharedCells']}")
        print(f"  OSRE extent {o['extent']}: reserved {o['reservedCells']} ({o['reservedPct']}%), "
              f"written {o['usedCells']} ({o['usedPct']}%; {o['usedOfReservedPct']}% of reserved), shared {o['sharedCells']}")
    if a.json:
        a.json.write_text(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
