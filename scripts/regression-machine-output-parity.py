#!/usr/bin/env python3
"""Cross-runtime parity of a machine transition's pick and fold (#678).

`POST /api/machines/:id/process` answers with two things (SURFACE_SPEC.md, "A
machine transition reports both the fold and the arbiter's pick"):

  machineOutput  the representative member. Its order is canonical (owner
                 ruling 2026-12-02, #678): the first asserting member walking
                 the machine's sequences by id and, within each, events by id.
  mergedOutput   the collection folded by outputMergeTransformation, which is
                 what the machine presents.

No stage compared either before this one. The regression lanes compare the
OSRE, which is the fold, so the 2-1 splits on the pick (FallDetection on LSP,
five AI-services machines on Scala) were found only by
RealityEngine_Rust/scripts/differential.py.

WHAT IT DOES

For every corpus machine resident on every runtime, and every input sequence
that machine declares: reset each RE (POST /api/engine/reset), then drive the
sequence event by event through the single-machine route. Each step's
`machineOutput` and `mergedOutput` are compared across runtimes FIELD BY FIELD,
with engine identity left out: ids, timestamps, clocks and the other keys of
lib/parity_identity.py's rule (strip_engine_identity). Everything else is
compared, the pick's metadata included. Numbers compare to within 1e-9.

Quorum is N-of-N (docs/QUORUM_CONTRACT.md): every runtime must agree, and a
difference carries every runtime's emission, none as the reference. A follower
never votes (followers.voters); the follower lane runs this stage jointly.

Machines are matched across runtimes by the corpus `name`, never by id: ids are
minted per runtime (#677 noted one that differs).

Exit: 0 every compared step agrees; 1 a difference or an error; 3 nothing was
compared (no runtime, or no machine resident on all of them).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from urllib import error, parse, request

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from voting_set import QUORUM_NAME  # noqa: E402  (QUORUM_CONTRACT.md section 1)
import re_tls  # noqa: E402

re_tls.install_lane_opener()
from followers import voters  # noqa: E402
from parity_identity import strip_engine_identity  # noqa: E402

TOLERANCE = 1e-9


def call(method: str, url: str, body: Any = None, timeout: int = 120) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"null")
        except ValueError:
            return exc.code, None


def load_instances(registry: Path) -> list[dict[str, str]]:
    document = json.loads(registry.read_text(encoding="utf-8"))
    out = []
    for instance in voters(document.get("instances", [])):
        re_url = (instance.get("re_url") or instance.get("reUrl") or "").rstrip("/")
        if re_url:
            out.append({"id": instance.get("id") or re_url, "re_url": re_url})
    return out


def comparable_step(body: Any) -> dict[str, Any]:
    """One step's pick and fold, engine identity removed, everything else kept."""
    body = body if isinstance(body, dict) else {}
    return {
        "machineOutput": strip_engine_identity(body.get("machineOutput")),
        "mergedOutput": strip_engine_identity(body.get("mergedOutput")),
    }


def same(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= TOLERANCE
    return a == b


def first_difference(runs: dict[str, list[Any]]) -> int | None:
    """The first step at which the runtimes do not all agree, or None.

    A run that stops early (an error) differs at the step it is missing.
    """
    names = list(runs)
    longest = max((len(r) for r in runs.values()), default=0)
    for step in range(longest):
        values = [runs[n][step] if step < len(runs[n]) else None for n in names]
        if any(not same(values[0], v) for v in values[1:]):
            return step
    return None


def corpus_machines(corpus: Path) -> list[tuple[str, str, list[Any]]]:
    """(relative file, machine name, input sequences) for each corpus machine."""
    out = []
    for path in sorted(corpus.rglob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        machine = document.get("machine") if isinstance(document, dict) else None
        if not isinstance(machine, dict) or not machine.get("name"):
            continue
        sequences = machine.get("inputSequences") or []
        if sequences:
            out.append((path.relative_to(corpus).as_posix(), machine["name"], sequences))
    return out


def ids_by_name(re_url: str) -> dict[str, str] | None:
    status, body = call("GET", f"{re_url}/api/machines")
    if status != 200 or not isinstance(body, dict):
        return None
    out: dict[str, str] = {}
    for machine in body.get("machines") or []:
        name, mid = machine.get("name"), machine.get("id")
        if name and mid and name not in out:
            out[name] = mid
    return out


def drive(re_url: str, machine_id: str, events: list[Any]) -> tuple[list[Any], str | None]:
    status, _ = call("POST", f"{re_url}/api/engine/reset")
    if status != 200:
        return [], f"reset answered {status}"
    steps = []
    path = f"{re_url}/api/machines/{parse.quote(machine_id, safe='')}/process"
    for event in events:
        status, body = call("POST", path, {"inputEvent": event})
        if status != 200:
            return steps, f"process answered {status}: {(body or {}).get('error') if isinstance(body, dict) else body}"
        steps.append(comparable_step(body))
    return steps, None


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True, help="the machines directory the universe booted")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=0, help="compare at most N sequences (0: all)")
    args = parser.parse_args()

    report: dict[str, Any] = {"status": "failed", "rule": f"{QUORUM_NAME}; machineOutput and mergedOutput field by field, "
                              "engine identity removed (parity_identity); pick order: sequences by id, then "
                              "events by id (#678)", "instances": [], "counts": {}, "differences": [],
                              "errors": [], "notResident": 0}

    def finish(code: int) -> int:
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return code

    instances = load_instances(args.registry)
    report["instances"] = [i["id"] for i in instances]
    if len(instances) < 2:
        report["status"] = "not-compared"
        print(f"machine-output-parity: needs at least two runtimes; the instance registry lists {len(instances)}")
        return finish(3)
    ids: dict[str, dict[str, str]] = {}
    for instance in instances:
        listed = ids_by_name(instance["re_url"])
        if listed is None:
            report["errors"].append(f"{instance['id']}: GET /api/machines did not answer 200")
            report["status"] = "not-compared"
            print(f"machine-output-parity: {instance['id']} could not list its machines; nothing compared")
            return finish(3)
        ids[instance["id"]] = listed

    identical = compared = 0
    for rel, name, sequences in corpus_machines(args.corpus):
        if any(name not in ids[i["id"]] for i in instances):
            report["notResident"] += len(sequences)
            continue
        for index, sequence in enumerate(sequences):
            if args.limit and compared >= args.limit:
                break
            events = (sequence or {}).get("events") or []
            runs: dict[str, list[Any]] = {}
            failed: dict[str, str] = {}
            for instance in instances:
                steps, why = drive(instance["re_url"], ids[instance["id"]][name], events)
                runs[instance["id"]] = steps
                if why:
                    failed[instance["id"]] = why
            compared += 1
            key = f"{rel}#{index}"
            if failed:
                report["errors"].append({"sequence": key, "machine": name, "errors": failed})
                continue
            step = first_difference(runs)
            if step is None:
                identical += 1
                continue
            # Every party's emission at the first differing step; none is the reference.
            report["differences"].append({
                "sequence": key, "machine": name, "step": step,
                "input": events[step] if step < len(events) else None,
                "emissions": {rid: (r[step] if step < len(r) else None) for rid, r in runs.items()},
            })

    report["counts"] = {"compared": compared, "identical": identical,
                        "different": len(report["differences"]), "error": len(report["errors"])}
    print(f"machine-output-parity: {identical} of {compared} sequences agree on every step across "
          f"{'+'.join(report['instances'])}; {len(report['differences'])} differ, {len(report['errors'])} error, "
          f"{report['notResident']} not resident on every runtime")
    for diff in report["differences"][:10]:
        print(f"  FAIL {diff['sequence']} ({diff['machine']}) step {diff['step']}: "
              + " | ".join(f"{rid} {json.dumps((e or {}).get('machineOutput'), sort_keys=True)[:120]}"
                           for rid, e in diff["emissions"].items()))
    for err in report["errors"][:10]:
        print(f"  ERROR {err['sequence'] if isinstance(err, dict) else err}: "
              f"{err['errors'] if isinstance(err, dict) else ''}")
    if compared == 0:
        report["status"] = "not-compared"
        return finish(3)
    report["status"] = "passed" if not report["differences"] and not report["errors"] else "failed"
    return finish(0 if report["status"] == "passed" else 1)


if __name__ == "__main__":
    sys.exit(main())
