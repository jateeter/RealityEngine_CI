"""The follower release gate (#842): a follower that does not agree blocks.

docs/QUORUM_CONTRACT.md section 1. A follower never votes: quorum is N-of-N
over the voters (scripts/lib/voting_set.py; 5-of-5 since 2026-12-09, when
rust-1 and go-1, the followers this gate was written for, became voters, #839),
and a follower can neither form nor break it. What a follower decides is the gate: since 2026-11-22 (owner) a run fails,
and a release is refused, unless every follower agrees with the voters.

The follower lane (`follower-conformance.sh`) writes, per follower,
`reports/follower-<name>/summary.json` with a verdict per stage, and the
regression run appends `<id>\t<lane exit>` to `reports/follower-results.tsv`.
This module reads both and says what blocks.

| verdict / lane result     | a regression run | a release (strict) |
|---------------------------|------------------|--------------------|
| agrees                    | passes           | passes             |
| differs                   | fails            | refused            |
| unsupported               | fails            | refused            |
| not-compared              | passes (1)       | refused (2)        |
| lane unavailable (exit 3) | fails            | refused            |
| lane failed (exit 1)      | fails            | refused            |
| required follower absent  | --               | refused            |

(1) The voters disagree, which already fails the run on the voters' own stage,
    or the lane skipped the stage (the hosted run has no localAI slice). Either
    way it is not the follower's failure.
(2) A release needs every follower to have agreed on every stage it ran. A
    stage nobody compared is not evidence of agreement.

The TypeScript PE is not read here. It is bound to Manager, and its deviations
are decided case by case by the owner (2026-11-22), never blocked automatically.

No network and no lane TLS: this reads files only, so release-manifest.py and
regression-report.py can import it.

CLI:
    follower_gate.py check <run_dir> [--strict] [--require ID[,ID...]]
        print one "<id>\t<problem>" line per problem; exit 1 if any, else 0
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable

AGREES = "agrees"
DIFFERS = "differs"
UNSUPPORTED = "unsupported"
NOT_COMPARED = "not-compared"

# The followers a release must carry (#842). Rust and Go were (owner,
# 2026-11-22) until they became voters (owner, 2026-12-09, #839); a release
# now requires them as voters (release-manifest.py voter_problems), and no
# follower. A follower that runs is still held strictly.
RELEASE_FOLLOWERS: tuple[str, ...] = ()

LANE_EXITS = {0: "agrees", 1: "differs, a stale build, or would not start", 3: "unavailable"}


def _load(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def collect(run_dir: Path) -> dict[str, Any]:
    """Every follower the run held against the voters, by instance id.

    Each entry: `stages` (stage -> verdict), `laneExit` (int or None) and
    `report` (summary.json relative to the run directory, or "").
    """
    reports = Path(run_dir) / "reports"
    exits: dict[str, int] = {}
    tsv = reports / "follower-results.tsv"
    if tsv.is_file():
        for line in tsv.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) == 2 and parts[1].lstrip("-").isdigit():
                exits[parts[0]] = int(parts[1])
    followers: dict[str, Any] = {}
    for summary in sorted(reports.glob("follower-*/summary.json")):
        doc = _load(summary)
        name = str(doc.get("follower") or summary.parent.name)
        try:
            report = str(summary.relative_to(run_dir))
        except ValueError:
            report = str(summary)
        followers[name] = {
            "stages": doc.get("stages") or {},
            "laneExit": exits.get(name),
            "report": report,
        }
    for name, code in exits.items():
        followers.setdefault(name, {"stages": {}, "laneExit": code, "report": ""})
    return followers


def problems(followers: dict[str, Any], *, strict: bool = False,
             required: Iterable[str] = ()) -> list[tuple[str, str]]:
    """What blocks, as (follower id, reason) pairs; empty when nothing does.

    `strict` is the release reading: every stage must be `agrees`. `required`
    names followers that must be present (a release's RELEASE_FOLLOWERS).
    """
    out: list[tuple[str, str]] = []
    for fid in required:
        if fid not in followers:
            out.append((fid, "not run: a release needs every follower to agree (#842)"))
    for fid, block in sorted(followers.items()):
        stages = block.get("stages") or {}
        code = block.get("laneExit")
        if code is not None and code != 0:
            out.append((fid, f"follower lane exit {code} ({LANE_EXITS.get(code, 'failed')})"))
        if not stages:
            if code in (None, 0):
                out.append((fid, "no stage verdicts recorded"))
            continue
        for stage, verdict in sorted(stages.items()):
            if verdict in (DIFFERS, UNSUPPORTED):
                out.append((fid, f"{stage}: {verdict}"))
            elif verdict == AGREES:
                continue
            elif verdict == NOT_COMPARED:
                if strict:
                    out.append((fid, f"{stage}: not-compared (no agreement on record)"))
            else:
                out.append((fid, f"{stage}: unknown verdict {verdict!r}"))
    return out


def failing_ids(found: list[tuple[str, str]]) -> list[str]:
    return sorted({fid for fid, _ in found})


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="follower_gate.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check")
    check.add_argument("run_dir", type=Path)
    check.add_argument("--strict", action="store_true")
    check.add_argument("--require", default="")
    args = parser.parse_args(argv)
    required = [r for r in args.require.split(",") if r]
    found = problems(collect(args.run_dir), strict=args.strict, required=required)
    for fid, why in found:
        print(f"{fid}\t{why}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
