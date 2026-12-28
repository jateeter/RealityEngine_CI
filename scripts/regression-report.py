#!/usr/bin/env python3
"""Generate regression run summary, comparison, and optional archive artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import time
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import run_history  # noqa: E402
import follower_gate  # noqa: E402


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def status_word(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("status") or ("passed" if value.get("ok") else "failed"))
    return str(value or "not-run")


# Stages whose result the summary already reports under a named section. The
# section keeps its label so existing failure signatures (and the issues keyed
# on them) are unchanged; every other stage gets a line of its own.
STAGE_SECTIONS = {
    "service-inventory": "serviceInventory",
    "trajectory-parity": "trajectoryParity",
    "universal-vectors": "universalVectors",
    "mqtt-yuma": "mqtt",
    "mcp": "mcp",
    "arbiter": "arbiter",
    "openclaw": "openclaw",
}


def load_stage_results(path: Path) -> dict[str, dict[str, Any]]:
    """Every run_stage outcome, in run order (#350). Absent for older runs."""
    stages: dict[str, dict[str, Any]] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return stages
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 2 or not parts[0]:
            continue
        exit_code = int(parts[2]) if len(parts) > 2 and parts[2].lstrip("-").isdigit() else None
        stages[parts[0]] = {"status": parts[1], "exit": exit_code}
        # The fourth column (#1214): why a stage was skipped, not applicable,
        # not evaluable or partial. Older runs have three.
        if len(parts) > 3 and parts[3]:
            stages[parts[0]]["reason"] = parts[3]
    return stages


def collect_report_statuses(run_dir: Path) -> dict[str, Any]:
    reports = run_dir / "reports"
    responses = run_dir / "responses"
    manifest = load_json(run_dir / "manifest.json", {})

    service = load_json(reports / "service-inventory.json", {})
    # The parity result. ISRE/OSRE are the observation points the multi-engine
    # equivalence claim is made at; universal-vectors below is a contract check,
    # not a parity measurement (#148, and it diffs a debug projection).
    trajectory = load_json(responses / "trajectory-parity" / "trajectory-summary.json", {})
    universal = load_json(responses / "universal-vectors" / "summary.json", {})
    vector_comparison = load_json(responses / "universal-vectors" / "normalized-comparison.json", {})
    mcp = load_json(reports / "mcp-smoke.json", {})
    # Never read, so "Arbiter conformance" said `not-run` on every run while
    # arbiter.json said passed, 9a and 9b asserted 3/3 (pr544-1639). A lane
    # without contended cells writes arbiter-skipped.json instead.
    arbiter = load_json(reports / "arbiter.json", {}) or load_json(reports / "arbiter-skipped.json", {})

    mqtt_reports = sorted(reports.glob("mqtt-yuma*.json"))
    openclaw_reports = sorted(reports.glob("openclaw*.json"))

    statuses = {
        "manifest": manifest,
        "build": build_status(manifest),
        "serviceInventory": section_status(service),
        "trajectoryParity": section_status(trajectory, failure_key="failures"),
        "universalVectors": section_status(universal, failure_key="failures"),
        "universalVectorComparison": section_status(vector_comparison, failure_key="failures"),
        "mqtt": aggregate_reports(mqtt_reports),
        "mcp": section_status(mcp, failure_key="failures"),
        "arbiter": section_status(arbiter, failure_key="failures"),
        "openclaw": aggregate_reports(openclaw_reports),
        "deployment": {"status": "not-run", "reason": "deployment suite is not yet wired into regression-test.sh"},
        "reportFiles": {
            "serviceInventory": rel(run_dir, reports / "service-inventory.json"),
            "trajectoryParity": rel(run_dir, responses / "trajectory-parity" / "trajectory-summary.json"),
            "universalVectors": rel(run_dir, responses / "universal-vectors" / "summary.json"),
            "universalVectorComparison": rel(run_dir, responses / "universal-vectors" / "normalized-comparison.json"),
            "mcp": rel(run_dir, reports / "mcp-smoke.json"),
            "arbiter": rel(run_dir, reports / "arbiter.json") or rel(run_dir, reports / "arbiter-skipped.json"),
            "mqtt": [rel(run_dir, path) for path in mqtt_reports],
            "openclaw": [rel(run_dir, path) for path in openclaw_reports],
            "acsA2a": rel(run_dir, reports / "acs-a2a.json") or rel(run_dir, reports / "acs-a2a-skipped.json"),
        },
    }
    stages = load_stage_results(reports / "stage-results.tsv")
    # A skip returns 0, so run_stage records it as passed. The stage's own
    # <name>-skipped.json is what says it did not run: arbiter-sweep read
    # `passed` in pr544-1639 though --arbiter-sweep was never given. A skip is
    # not coverage, and the summary must not present it as such.
    for name, block in stages.items():
        if block.get("status") != "passed":
            continue
        skip = load_json(reports / f"{name}-skipped.json", {})
        if skip.get("status") == "skipped":
            block["status"] = "skipped"
            block["reason"] = skip.get("reason", "")
    statuses["stages"] = stages
    statuses["measures"] = collect_measures(run_dir)
    statuses["measureDisagreements"] = instance_disagreements(statuses["measures"], run_dir)
    # A stage that exited non-zero failed, whatever its section's report says:
    # the exit status is what failed the run, and the summary must agree with it.
    for stage, key in STAGE_SECTIONS.items():
        if stages.get(stage, {}).get("status") == "failed" and status_word(statuses.get(key)) != "failed":
            section = dict(statuses.get(key) or {})
            section["status"] = "failed"
            section["stageExit"] = stages[stage].get("exit")
            statuses[key] = section
    return statuses


# What a run measured, as opposed to whether each section passed. The status
# comparison below cannot see a change of corpus: a run on 26 machines that
# passes reads exactly like a run on 23 that passed, and the 2026-10-26 lane
# after the escalation trio joined the regression corpus reported "Changed
# sections: 0" while every engine held three more machines, three more PE
# sensors and three more OpenClaw agents. Each measure is a value read from the
# run's own reports; one a run did not produce is absent rather than zero, and
# only a measure both runs carry is compared.
_AGENTS_CHECKED = re.compile(r"checked (\d+) agent")


def collect_measures(run_dir: Path) -> dict[str, Any]:
    reports = run_dir / "reports"
    measures: dict[str, Any] = {}

    def put(name: str, value: Any) -> None:
        if value not in (None, {}, []):
            measures[name] = value

    machine_set = load_json(reports / "machine-set-parity.json", {})
    put("machines", machine_set.get("counts"))

    trajectory = load_json(run_dir / "responses" / "trajectory-parity" / "trajectory-summary.json", {})
    put("trajectory.internedTestSources", trajectory.get("internedTestSources"))
    put("trajectory.seedSteps", trajectory.get("seedSteps"))
    put("trajectory.contendedCells",
        {iid: cfg.get("registryEntries") for iid, cfg in (trajectory.get("arbiterConfig") or {}).items()
         if isinstance(cfg, dict)})

    process = load_json(reports / "engine-process-parity.json", {})
    put("engineProcess.outputs", process.get("counts"))

    local_ai = load_json(reports / "local-ai.json", {})
    services = ((local_ai.get("stack") or {}).get("body") or {}).get("services") or {}
    put("localAi.peSensors", (services.get("pe") or {}).get("sensor_count"))
    put("localAi.reMachines", (services.get("re") or {}).get("machine_count"))

    try:
        found = _AGENTS_CHECKED.search((run_dir / "logs" / "agent-corpus-current.log").read_text(encoding="utf-8"))
        put("openclaw.agents", int(found.group(1)) if found else None)
    except OSError:
        pass

    escalation = load_json(reports / "escalation-dispatch.json", {})
    put("escalation.dispatches", escalation.get("escalations"))
    put("escalation.machines",
        {iid: sorted(machines) for iid, machines in (escalation.get("escalatingMachines") or {}).items()})
    return measures


_INSTANCE_ID = re.compile(r"^[a-z][a-z0-9]*-\d+$")


def instance_disagreements(measures: dict[str, Any], run_dir: Path) -> list[str]:
    """#1139 within one run: a per-instance numeric measure whose instances
    disagree, as a line carrying every instance's value and the rule.

    A measure is per-instance when every key is an instance id and every value
    a number or nothing. `machines` is annotated with the machine registry the
    reset-contract stage recorded for the booted corpus; no other measure has a
    registry value. The report states these; the stages that gate on them fail
    on their own lines.
    """
    import numeric_agreement as NA  # scripts/lib, on sys.path (top of file)

    recorded = (((load_json(run_dir / "responses" / "reset-contract" / "reset-contract-summary.json", {})
                  .get("loadParity") or {}).get("corpus") or {}).get("machineRegistry"))
    registry = NA.MachineRegistry(recorded, "reset-contract") if isinstance(recorded, dict) else None
    lines = []
    for name, value in sorted(measures.items()):
        if not (isinstance(value, dict) and value and all(_INSTANCE_ID.match(str(k)) for k in value)):
            continue
        if not all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)) for v in value.values()):
            continue
        verdict = NA.judge(name, value, registry=registry, key="machines" if name == "machines" else None)
        if verdict["failure"]:
            lines.append(verdict["failure"])
    return lines


def compare_measures(current: dict[str, Any], previous: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"measure": name, "previous": previous[name], "current": current[name]}
            for name in sorted(set(current) & set(previous)) if current[name] != previous[name]]


def describe_measure(value: Any) -> str:
    """One line. A per-instance map whose instances agree collapses to the value."""
    if isinstance(value, dict) and value:
        rendered = {json.dumps(v, sort_keys=True) for v in value.values()}
        if len(rendered) == 1:
            return f"{rendered.pop()} on every instance"
    if isinstance(value, list) and len(value) > 6:
        return f"{len(value)} entries"
    return json.dumps(value, sort_keys=True)


def describe_change(change: dict[str, Any]) -> str:
    previous, current = change["previous"], change["current"]
    if isinstance(previous, list) and isinstance(current, list):
        added = sorted(set(map(str, current)) - set(map(str, previous)))
        removed = sorted(set(map(str, previous)) - set(map(str, current)))
        parts = [f"+{item}" for item in added] + [f"-{item}" for item in removed]
        if parts:
            return f"{change['measure']}: {', '.join(parts)}"
    return f"{change['measure']}: {describe_measure(previous)} -> {describe_measure(current)}"


def unsectioned_stages(stages: dict[str, dict[str, Any]]) -> list[tuple[str, str]]:
    return [(name, str(block.get("status", "not-run")))
            for name, block in stages.items() if name not in STAGE_SECTIONS]


def rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root)) if path.exists() else ""
    except ValueError:
        return str(path)


def build_status(manifest: dict[str, Any]) -> dict[str, Any]:
    repos = manifest.get("repos", []) if isinstance(manifest, dict) else []
    build_entries = []
    failures = []
    for repo in repos:
        commands = repo.get("commands", [])
        builds = [item for item in commands if item.get("phase") == "build"]
        status = repo.get("buildStatus")
        if builds and not status:
            status = "passed" if all(item.get("status") == "passed" for item in builds) else "failed"
        if status == "failed":
            failures.append(repo.get("name", "unknown"))
        build_entries.append(
            {
                "name": repo.get("name"),
                "originMainSha": repo.get("originMainSha"),
                "worktreeSha": repo.get("worktreeSha"),
                "buildStatus": status or "not-run",
                "commands": builds,
            }
        )
    overall = "failed" if failures else ("passed" if any(item["buildStatus"] == "passed" for item in build_entries) else "not-run")
    return {"status": overall, "repos": build_entries, "failures": failures}


def section_status(payload: dict[str, Any], failure_key: str = "failures") -> dict[str, Any]:
    if not payload:
        return {"status": "not-run", "failures": []}
    failures = payload.get(failure_key) or []
    status = payload.get("status") or ("failed" if failures else "passed")
    return {"status": status, "failures": failures, "warnings": payload.get("warnings", [])}


def aggregate_reports(paths: list[Path]) -> dict[str, Any]:
    if not paths:
        return {"status": "not-run", "reports": [], "failures": []}
    reports = []
    failures = []
    skipped = 0
    for path in paths:
        payload = load_json(path, {})
        status = payload.get("status", "unknown")
        if status == "skipped":
            skipped += 1
        if status not in ("passed", "skipped"):
            failures.extend(payload.get("failures", []) or payload.get("checks", {}).get("errors", []) or [path.name])
        reports.append({"file": path.name, "status": status, "payload": payload})
    if failures:
        status = "failed"
    elif skipped == len(paths):
        status = "skipped"
    else:
        status = "passed"
    return {"status": status, "reports": reports, "failures": failures}


def failure_key(item: Any) -> str:
    """A failure's identity, stable across runs.

    `compare_runs` diffs failure strings as sets, so anything varying between
    two runs of the same ongoing failure makes it appear as *both* a new failure
    and a resolved one — noise shaped exactly like the churn the comparison
    exists to surface.

    Since #174 the universal-vectors failure line carries the stimulus verdict
    and the per-runtime source counts:

        event-1 parity mismatch: cpp-1+scala-1 | lsp-1 [stimulus DIFFERS — source counts {…}]

    Those counts legitimately move run to run. The bracketed annotation is
    dropped for identity and kept for display, so the diff tracks "this event
    still mismatches with this cluster shape" while the reader still sees the
    detail (#230).

    Bare digit runs are normalised for the same reason — a failure naming a cell
    count or a step index is the same failure at a different depth.
    """
    text = str(item)
    text = re.sub(r"\s*\[[^\]]*\]\s*$", "", text)      # trailing [annotation]
    text = re.sub(r"\b\d+\b", "N", text)                # counts, indices, ports
    return " ".join(text.split())


def load_baseline(history_dir: Path, current_run_id: str, compare_run: str,
                  baseline_status: Path | None) -> tuple[dict[str, Any] | None, str]:
    """The previous run's section statuses, and the id they came from.

    Two sources, in order of preference:

    1. `--baseline-status`, a `regression-status.json` carried forward from the
       previous run. This is what the hosted lane uses: its workspace is fresh
       every run, so there is never a previous run *directory* to find, and the
       comparison reported `not-compared` on every scheduled run since it was
       written (#230). One small file is all `compare_runs` needs, so the whole
       run directory does not have to be persisted.
    2. A previous run directory under `history_dir/runs`, which is what the
       local lane has.
    """
    if baseline_status and baseline_status.is_file():
        payload = load_json(baseline_status, {})
        if payload:
            return payload, str(payload.get("runId") or baseline_status.stem)
    path = find_compare_run(history_dir, current_run_id, compare_run)
    if path is None:
        return None, compare_run
    return collect_report_statuses(path), path.name


def find_compare_run(history_dir: Path, current_run_id: str, compare_run: str) -> Path | None:
    runs_dir = history_dir / "runs"
    if compare_run:
        candidate = runs_dir / compare_run
        return candidate if candidate.is_dir() else None
    # The newest certifying run by time, not the last run id by name: names are
    # free-form, and sorting them compared main-1007 against pr544-1639 rather
    # than main-1006. A build-only run is never the baseline.
    return run_history.baseline(runs_dir, current_run_id)


def compare_runs(current: dict[str, Any], previous: dict[str, Any] | None, previous_id: str | None) -> dict[str, Any]:
    if previous is None:
        return {"status": "not-compared", "previousRunId": previous_id or "", "changes": [], "measureChanges": [],
                "newFailures": [], "resolvedFailures": []}
    sections = ["build", "serviceInventory", "trajectoryParity", "universalVectors", "mqtt", "mcp",
                "arbiter", "openclaw", "deployment"]
    changes = []
    new_failures = []
    resolved_failures = []
    for section in sections:
        cur_status = status_word(current.get(section))
        prev_status = status_word(previous.get(section))
        if cur_status != prev_status:
            changes.append({"section": section, "previous": prev_status, "current": cur_status})
        # Keyed, not compared verbatim: an ongoing failure whose message
        # carries run-varying detail would otherwise report as both new and
        # resolved every night (#230). Display keeps the full string.
        cur_failures = {failure_key(f): str(f) for f in current.get(section, {}).get("failures", [])}
        prev_failures = {failure_key(f): str(f) for f in previous.get(section, {}).get("failures", [])}
        for key in sorted(set(cur_failures) - set(prev_failures)):
            new_failures.append({"section": section, "failure": cur_failures[key]})
        for key in sorted(set(prev_failures) - set(cur_failures)):
            resolved_failures.append({"section": section, "failure": prev_failures[key]})
    cur_stages = dict(unsectioned_stages(current.get("stages") or {}))
    prev_stages = dict(unsectioned_stages(previous.get("stages") or {}))
    for name in sorted(set(cur_stages) | set(prev_stages)):
        cur_status, prev_status = cur_stages.get(name, "not-run"), prev_stages.get(name, "not-run")
        if cur_status != prev_status:
            changes.append({"section": f"stage:{name}", "previous": prev_status, "current": cur_status})
        if cur_status == "failed" and prev_status != "failed":
            new_failures.append({"section": "stages", "failure": name})
        if prev_status == "failed" and cur_status != "failed":
            resolved_failures.append({"section": "stages", "failure": name})
    # A baseline written before measures existed carries none, and comparing
    # against nothing would report every measure as new; it reports none.
    measure_changes = compare_measures(current.get("measures") or {}, previous.get("measures") or {})
    return {
        "status": "compared",
        "previousRunId": previous_id or "",
        "changes": changes,
        "measureChanges": measure_changes,
        "newFailures": new_failures,
        "resolvedFailures": resolved_failures,
    }


# Followers (R3, docs/RUST_VALIDATION_WORKFLOW.md): an engine held against the
# voters that never votes (docs/QUORUM_CONTRACT.md section 1). Collected apart
# from every voters' status block, so no follower forms or breaks a quorum. A
# follower that does not agree fails the run (#842, owner 2026-11-22): the gate
# (lib/follower_gate.py) adds it to failingSections as follower:<id> and gives
# it a top-level ## Results line, which the issue filer keys on.
def collect_followers(run_dir: Path) -> dict[str, Any]:
    return follower_gate.collect(run_dir)


# Where a follower's stage verdict is shown beside the voters' result (owner,
# 2026-11-18: Rust ships in release-v0.0.2, still non-voting). The keys are the
# follower lane's stage names (rust-conformance.sh); the values, the ## Results
# line it belongs under: a section key of the first loop, or a stage name.
FOLLOWER_RESULT_LINES = {
    "trajectory": "trajectoryParity",
    "mqtt-yuma": "mqtt",
    "arbiter": "arbiter",
    "machine-set": "machine-set-parity",
    "export": "export-parity",
    "engine-process": "engine-process-parity",
    "machine-output": "machine-output-parity",
    "pe-step-contract": "pe-step-contract",
    "escalation-dispatch": "escalation-dispatch",
    "arbitration-retention": "arbitration-retention",
    "reset-contract": "reset-contract",
    "acs-a2a": "acs-a2a",
}


def follower_result_lines(followers: dict[str, Any], result: str) -> list[str]:
    """Each follower's verdict on the stage behind one ## Results line.

    Indented, so the issue filer (which reads only top-level `- <label>: `status``
    lines) never sees it: a follower is shown beside the voters and never
    decides the run (docs/QUORUM_CONTRACT.md section 1).
    """
    lines = []
    for stage, line in FOLLOWER_RESULT_LINES.items():
        if line != result:
            continue
        for name, block in followers.items():
            verdict = (block.get("stages") or {}).get(stage)
            if verdict:
                lines.append(f"  - Follower {name} (non-voting; blocks the release): `{verdict}`")
    return lines


def follower_markdown(followers: dict[str, Any]) -> list[str]:
    if not followers:
        return []
    lines = ["", "## Followers (non-voting; block the release)", "",
             "Held against the voters and shown beside their results above. A follower never votes "
             "(docs/QUORUM_CONTRACT.md section 1), but one that does not agree fails this run and blocks "
             "the release (#842). Every stage the follower lane ran:", ""]
    for name, block in followers.items():
        stages = block.get("stages") or {}
        counts: dict[str, int] = {}
        for verdict in stages.values():
            counts[verdict] = counts.get(verdict, 0) + 1
        tally = ", ".join(f"{n} {v}" for v, n in sorted(counts.items())) or "no stage reported"
        lines.append(f"- {name} (lane exit {block.get('laneExit')}): {tally}")
        lines.extend(f"  - {stage} {verdict}" for stage, verdict in stages.items())
    return lines


def summary_markdown(run_dir: Path, status: dict[str, Any], comparison: dict[str, Any]) -> str:
    manifest = status.get("manifest", {})
    lines = [
        f"# Regression Test Run {manifest.get('runId', run_dir.name)}",
        "",
        f"- Status: `{manifest.get('status', 'unknown')}`",
        f"- Branch: `{manifest.get('branch', '')}`",
        f"- Run branch: `{manifest.get('worktreeBranch', '')}`",
        f"- Engine spec: `{manifest.get('engineSpec', '')}`",
        f"- Finished at: `{manifest.get('finishedAt', '')}`",
        "",
        "## Results",
        "",
    ]
    followers = collect_followers(run_dir)
    for label, key in (
        ("Build", "build"),
        ("Service readiness", "serviceInventory"),
        ("ISRE/OSRE trajectory parity", "trajectoryParity"),
        ("Universal vectors (contract)", "universalVectors"),
        ("MQTT Yuma", "mqtt"),
        ("MCP", "mcp"),
        ("Arbiter conformance", "arbiter"),
        ("OpenClaw", "openclaw"),
        ("Deployment suite", "deployment"),
    ):
        section = status.get(key, {})
        lines.append(f"- {label}: `{section.get('status', 'not-run')}`")
        failures = section.get("failures", [])
        if failures:
            lines.append(f"  - Failures: {len(failures)}")
        lines.extend(follower_result_lines(followers, key))
    # Same "- <label>: `<status>`" shape, inside ## Results, so the issue filer
    # keys a failure here on the stage's own name rather than "unspecified".
    all_stages = status.get("stages") or {}
    for name, stage_status in unsectioned_stages(all_stages):
        # Why a stage did not fully run (#1214); the issue filer reads only
        # `failed` lines, which keep their exact shape.
        reason = all_stages.get(name, {}).get("reason", "") if stage_status not in ("passed", "failed") else ""
        lines.append(f"- {name}: `{stage_status}`" + (f" ({reason})" if reason else ""))
        lines.extend(follower_result_lines(followers, name))
    # The gate (#842): one top-level line per follower, in the shape the issue
    # filer reads, so a blocking follower is filed under its own name.
    blocking = follower_gate.failing_ids(follower_gate.problems(followers))
    for name in sorted(followers):
        lines.append(f"- Follower {name}: `{'failed' if name in blocking else 'passed'}`")
    lines.extend([
        "",
        "## Comparison",
        "",
        f"- Previous run: `{comparison.get('previousRunId', '')}`",
        f"- Status: `{comparison.get('status', 'not-compared')}`",
        f"- Changed sections: `{len(comparison.get('changes', []))}`",
        f"- New failures: `{len(comparison.get('newFailures', []))}`",
        f"- Resolved failures: `{len(comparison.get('resolvedFailures', []))}`",
        f"- Changed measures: `{len(comparison.get('measureChanges', []))}`",
    ])
    lines.extend(f"  - {describe_change(change)}" for change in comparison.get("measureChanges", []))
    disagreements = status.get("measureDisagreements") or []
    lines.append(f"- Measures the instances disagree on (#1139): `{len(disagreements)}`")
    lines.extend(f"  - {line}" for line in disagreements)
    lines.extend(follower_markdown(followers))
    lines.extend([
        "",
        "## Artifacts",
        "",
        "- `manifest.json`",
        "- `summary.md`",
        "- `reports/`",
        "- `responses/`",
        "- `logs/`",
    ])
    return "\n".join(lines) + "\n"


def archive_run(run_dir: Path, archive_root: Path) -> Path:
    target = archive_root / run_dir.name
    if target.exists():
        shutil.rmtree(target)
    ignore = shutil.ignore_patterns("worktrees", "node_modules", "*.sock")
    shutil.copytree(run_dir, target, ignore=ignore)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--history-dir", type=Path, required=True)
    parser.add_argument("--compare-run", default="")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--baseline-status", type=Path,
                        help="regression-status.json from the previous run. The hosted lane has "
                             "no previous run directory — its workspace is fresh every run — so "
                             "this is how it gets a baseline (#230).")
    args = parser.parse_args()

    manifest = load_json(args.run_dir / "manifest.json", {})
    current = collect_report_statuses(args.run_dir)
    previous, previous_id = load_baseline(
        args.history_dir, manifest.get("runId", args.run_dir.name), args.compare_run, args.baseline_status
    )
    comparison = compare_runs(current, previous, previous_id)
    comparison["generatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    # The machine-readable status, written for two consumers that both had to
    # parse summary.md otherwise: the next run's comparison baseline (#230) and
    # the failure-signature the issue filer keys on (#229).
    status_doc = dict(current)
    status_doc["runId"] = manifest.get("runId", args.run_dir.name)
    status_doc["failingSections"] = sorted(
        # The manifest carries the run's overall status, not a section's, so a
        # failed run listed "manifest" as one of its failing sections.
        [name for name, block in current.items()
         if name != "manifest" and isinstance(block, dict) and block.get("status") == "failed"]
        + [name for name, st in unsectioned_stages(current.get("stages") or {}) if st == "failed"]
        + [f"follower:{fid}" for fid in follower_gate.failing_ids(
            follower_gate.problems(collect_followers(args.run_dir)))]
    )
    status_doc["followers"] = collect_followers(args.run_dir)
    write_json(args.run_dir / "reports" / "regression-status.json", status_doc)

    write_json(args.run_dir / "reports" / "regression-comparison.json", comparison)
    (args.run_dir / "summary.md").write_text(summary_markdown(args.run_dir, current, comparison), encoding="utf-8")
    if args.archive:
        target = archive_run(args.run_dir, args.archive)
        comparison["archivePath"] = str(target)
        write_json(args.run_dir / "reports" / "regression-comparison.json", comparison)
    print(args.run_dir / "summary.md")
    print(args.run_dir / "reports" / "regression-comparison.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
