#!/usr/bin/env python3
"""What a regression stage's outcome was, for reports/stage-results.tsv (#1214).

run_stage recorded every stage that exited 0 as `passed`. A stage that skipped
exits 0, and so does one whose own report says it tested nothing, so on the
release-v0.0.3 certification runs arbiter-sweep, openclaw, acs-ask-review and
sandbox read `passed` though each was skipped, and on the containerized lane
frame-starter (`not-applicable`) and kline-boundaries' restart leg
(`notEvaluated` on all five voters, #1198) read `passed` too.

The outcome, from the exit status and what the stage itself wrote:

  failed          the stage exited non-zero; nothing below overrides it
  skipped         reports/<name>-skipped.json says so (write_skip_report)
  not-applicable  reports/<name>.json has result not-applicable
  not-evaluable   reports/<name>.json has result not-evaluable
  partial         reports/<name>.json passed with a non-empty skippedLegs
                  list: it ran, but a leg it could have tested this run was
                  skipped (kline-boundaries' restart leg, snapshots' Qdrant
                  leg). notEvaluated is not read: frame-starter, redeploy and
                  snapshots list static scope notes there on every clean pass
  passed          otherwise

Usage: stage_outcome.py classify REPORTS_DIR NAME EXIT
Prints "<outcome>\t<reason>", the reason on one line, possibly empty.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HOLLOW_RESULTS = ("not-applicable", "not-evaluable")


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _one_line(text: Any) -> str:
    return " ".join(str(text or "").split())


def classify(reports: Path, name: str, exit_code: int) -> tuple[str, str]:
    if exit_code != 0:
        return "failed", f"exit {exit_code}"
    skip = _load(reports / f"{name}-skipped.json")
    if isinstance(skip, dict) and skip.get("status") == "skipped":
        return "skipped", _one_line(skip.get("reason"))
    report = _load(reports / f"{name}.json")
    if isinstance(report, dict):
        result = report.get("result")
        if result in HOLLOW_RESULTS:
            return str(result), _one_line(report.get("reason"))
        if report.get("status") == "skipped":
            return "skipped", _one_line(report.get("reason"))
        skipped = report.get("skippedLegs")
        if result == "pass" and isinstance(skipped, list) and skipped:
            return "partial", _one_line("not evaluated: " + "; ".join(str(m) for m in skipped))
    return "passed", ""


def main(argv: list[str]) -> int:
    if len(argv) != 5 or argv[1] != "classify" or not argv[4].lstrip("-").isdigit():
        print(__doc__.strip().splitlines()[-3], file=sys.stderr)
        return 2
    outcome, reason = classify(Path(argv[2]), argv[3], int(argv[4]))
    print(f"{outcome}\t{reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
