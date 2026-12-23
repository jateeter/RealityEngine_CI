"""How a regression stage compares a number across instances (#1139).

Owner direction, 2026-12-21 (step 1) and 2026-12-22 (step 2):

1. Do all instances agree? If every instance reports the same value, that
   value is the result. No pinned constant or floor is involved (the
   no-count-constants rule, 2026-12-20).
2. Otherwise the stage fails, and its failure line adds the value the
   **machine registry** holds for the measure: the Machines corpus inventory,
   as `RealityEngine_Machines/scripts/corpus_contract.py` computes it over the
   corpus the run booted. The line names the instances that match that value.
   The registry annotates only. It never makes a disagreement pass and never
   picks a winner. Where it holds no value for the measure (K-lines, replica
   counts, starter counters, ...), the line says so.

An instance that reports nothing counts as a disagreement, not an abstention.
Silence is a finding (QUORUM_CONTRACT).
"""

from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path
from typing import Any, Iterable

RULE = "CI#1139: instances must agree; the machine registry annotates, never decides"


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


class MachineRegistry:
    """The machine registry's values for one run's corpus, recomputed and never recorded.

    `values` maps a measure name to a number: `machines` (distinct machine
    names across the corpus directories), and the domain-inventory counts
    corpus_contract.counts() gives over the `domains/<d>/<file>.json` members
    (`domains`, `agents`, `agentBindings`, `projections`).
    """

    def __init__(self, values: dict[str, int], source: str):
        self.values = dict(values)
        self.source = source

    def get(self, measure: str | None) -> int | None:
        return self.values.get(measure) if measure else None

    @classmethod
    def from_corpus(cls, machines_repo: Path, corpus_dirs: Iterable[Path]) -> "MachineRegistry":
        helper = Path(machines_repo) / "scripts" / "corpus_contract.py"
        spec = importlib.util.spec_from_file_location("machine_registry_corpus_contract", helper)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {helper}")
        cc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cc)
        names: set[str] = set()
        members: dict[str, dict[str, Any]] = {}
        dirs = [Path(d) for d in corpus_dirs]
        for root in dirs:
            if not root.is_dir():
                raise FileNotFoundError(f"corpus directory not found: {root}")
            for p in sorted(root.rglob("*.json")):
                try:
                    e = cc.entry(p.read_bytes())
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue  # not a machine document
                names.add(e["name"])
                rel = p.relative_to(root).as_posix()
                parts = rel.split("/")
                if len(parts) == 3 and parts[0] == "domains":
                    members[rel] = e
        values = {"machines": len(names)}
        if members:
            values.update(cc.counts(members))
            values["machines"] = len(names)  # counts() counts domain members only
        return cls(values, "corpus_contract over " + ", ".join(str(d) for d in dirs))

    @classmethod
    def from_args(cls, machines_repo: Path | None, corpus_dirs: Iterable[Path] | None) -> "MachineRegistry | None":
        """None when the stage was not given a corpus; the failure line then says so."""
        dirs = list(corpus_dirs or [])
        if machines_repo is None or not dirs:
            return None
        return cls.from_corpus(machines_repo, dirs)


def judge(measure: str, values: dict[str, Any], instances: Iterable[str] | None = None,
          registry: MachineRegistry | None = None, key: str | None = None) -> dict[str, Any]:
    """Compare one measure across instances.

    `values` maps instance id to the number it reported. `instances` names
    every instance expected to report (default: the keys of `values`).
    `key` is the measure's name in the machine registry, or None when the
    registry holds no value for it.

    Returns {"ok", "value", "values", "registry", "failure"}. On agreement,
    `value` is the agreed number and `failure` is None.
    """
    expected = sorted(set(instances) if instances is not None else set(values))
    seen = {i: values.get(i) for i in expected}
    silent = [i for i in expected if not _number(seen[i])]
    agreed = not silent and len(expected) >= 1 and len({json.dumps(v) for v in seen.values()}) == 1
    reg = registry.get(key) if registry is not None else None
    out: dict[str, Any] = {"ok": agreed, "value": seen[expected[0]] if agreed else None,
                           "values": seen, "registry": reg, "failure": None}
    if agreed:
        return out
    shown = ", ".join(f"{i}={seen[i] if i not in silent else 'nothing'}" for i in expected)
    if registry is None:
        note = "no machine registry given to this stage"
    elif reg is None:
        note = f"the machine registry holds no value for {measure}"
    else:
        match = [i for i in expected if i not in silent and seen[i] == reg]
        note = (f"machine registry {key}={reg}; "
                + (f"matches {', '.join(match)}" if match else "no instance matches it"))
    out["failure"] = f"{measure}: instances disagree ({shown}); {note} [{RULE}]"
    return out


def add_corpus_args(parser: Any) -> None:
    """The two options a stage takes to annotate with the machine registry."""
    parser.add_argument("--machines-repo", type=Path, default=None,
                        help="RealityEngine_Machines checkout whose corpus_contract computes "
                             "the machine registry (#1139); a disagreement's failure line "
                             "carries its value")
    parser.add_argument("--registry-corpus", type=Path, action="append", default=[],
                        help="corpus directory the run booted (repeatable); the machine "
                             "registry is computed over these")
