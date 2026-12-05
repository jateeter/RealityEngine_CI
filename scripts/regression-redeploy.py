#!/usr/bin/env python3
"""Stage `redeploy`: a machine re-deployed through its mutation Source, 3-of-3
(RealityEngine_CI#972, option A B2 and B3; SURFACE_SPEC "Re-deployment").

No runtime is a reference (docs/QUORUM_CONTRACT.md). On each voter, from its
own reset, with K-line capture on for the stage and restored after:
  choose     one corpus machine, the same on every voter: the first by name
             whose declared form has a thresholded event and which every RE
             gives a notification cell (GET /api/machines/:id/prepared);
  mutate     its declared form with one event threshold moved, handed to the
             PE's `POST /api/machines/:id/mutation` (202, the machine's Source
             `mutation-<16 hex of sha256(name)>`);
  observe    the pushes that follow: exactly one step reports the machine in
             `redeployed`, the corpus fingerprint moves at that step, the
             notification cell is 1.0 in that step's ISRE and 0 in the next
             (the machine's clearer ends the notice; the PE never writes 0),
             and the machine's K-lines closed `interrupted/machine-redeployed`;
  restore    the original form, the same way: the fingerprint returns to the
             one the universe booted with.
Across voters: the same machine, source id, step offsets, cell values,
fingerprint moves and K-line closes. The stage resets every voter when it ends.

Not evaluated: the RE's prepare/swap refusals (each engine's unit tests and
the B2 probes cover them), and a machine without a notification cell.

Usage:
  regression-redeploy.py --registry FILE --corpus DIR --out REPORT
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any
from urllib import error, parse, request

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import re_tls  # noqa: E402

re_tls.install_lane_opener()  # the lane CA and harness certificate when RE_TLS=on (#732)
from followers import voters  # noqa: E402
from reset_contract import reset_pair  # noqa: E402

VOTERS = ("cpp", "lsp", "scala")
OBSERVE_PUSHES = 4
NOT_EVALUATED = [
    "prepare/swap refusals: each engine's unit tests and the B2 probes cover them",
    "a machine without a notification cell: B1 gives every corpus machine one",
]


def http(method: str, url: str, payload: Any = None, timeout: int = 120) -> tuple[int, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = request.Request(url, data=data, method=method,
                          headers={"content-type": "application/json", "accept": "application/json"})
    try:
        with request.urlopen(req, timeout=timeout) as r:
            raw, status = r.read(), r.status
    except error.HTTPError as exc:
        raw, status = exc.read(), exc.code
    except Exception as exc:  # noqa: BLE001 -- a dead engine is a result, not a crash
        return 0, str(exc)
    try:
        return status, json.loads(raw) if raw else None
    except (json.JSONDecodeError, UnicodeDecodeError):
        return status, raw.decode("utf-8", "replace")


def seg(name: str) -> str:
    return parse.quote(name, safe="")


def moved_threshold(doc: dict) -> dict | None:
    """The declared form with the first thresholded element moved by 0.01."""
    changed = copy.deepcopy(doc)
    for sequence in changed.get("machine", {}).get("sequences", []):
        for event in sequence.get("events", []):
            for element in event.get("elements", []):
                t = element.get("threshold")
                if isinstance(t, (int, float)):
                    element["threshold"] = round(t - 0.01 if t >= 0.5 else t + 0.01, 6)
                    return changed
    return None


class Voter:
    def __init__(self, instance: dict):
        self.id = instance.get("id", instance["runtime"])
        self.re = instance["re_url"].rstrip("/")
        self.pe = (instance.get("pe_url") or "").rstrip("/")
        self.failures: list[str] = []
        self.capture_was: bool | None = None

    def check(self, ok: bool, what: str) -> bool:
        if not ok:
            self.failures.append(f"{self.id}: {what}")
        return ok

    def push(self) -> dict:
        status, payload = http("POST", f"{self.pe}/api/push", {"compact": True})
        if not self.check(status == 200 and isinstance(payload, dict), f"push -> {status}"):
            raise RuntimeError(f"{self.id}: push failed")
        step = payload.get("step", payload)
        return step if isinstance(step, dict) else {}

    def isre_cell(self, step_number: int, cell: int) -> float | None:
        status, body = http("GET", f"{self.re}/api/engine/isre-history")
        if status != 200 or not isinstance(body, dict):
            return None
        for h in body.get("history", []):
            if h.get("stepNumber") == step_number:
                for nz in h.get("nonZero") or []:
                    if nz.get("index") == cell:
                        return nz.get("value")
                return 0
        return None

    def redeploy_closes(self, name: str) -> int:
        status, body = http("GET", f"{self.re}/api/klines?machine={seg(name)}&limit=1000")
        if status != 200 or not isinstance(body, dict):
            return -1
        return sum(1 for k in body.get("klines", [])
                   if k.get("outcome") == "interrupted" and k.get("reason") == "machine-redeployed")

    def capture(self, on: bool) -> None:
        if self.capture_was is None:
            status, body = http("GET", f"{self.re}/api/engine/config")
            controls = body.get("controls", []) if isinstance(body, dict) else []
            self.capture_was = next((c.get("value") for c in controls if c.get("name") == "klineCapture"), False)
        status, body = http("PUT", f"{self.re}/api/engine/config/klineCapture", {"value": on})
        self.check(status == 200, f"PUT klineCapture {on} -> {status} {str(body)[:120]}")

    def restore(self) -> None:
        if self.capture_was is not None:
            http("PUT", f"{self.re}/api/engine/config/klineCapture", {"value": bool(self.capture_was)})
        reset_pair(lambda url, body=None: http("POST", url, body or {}), self.re, self.pe, self.id)


def choose(vs: list[Voter], corpus: Path) -> tuple[str, dict, dict, int] | None:
    """The first corpus machine by name with a thresholded event and a
    notification cell on every voter: (name, form, changed form, cell)."""
    forms: list[tuple[str, dict]] = []
    for path in sorted(corpus.rglob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name = doc.get("machine", {}).get("name") if isinstance(doc, dict) else None
        if isinstance(name, str) and moved_threshold(doc) is not None:
            forms.append((name, doc))
    for name, doc in sorted(forms, key=lambda f: f[0].encode()):
        cells = set()
        for v in vs:
            status, body = http("GET", f"{v.re}/api/machines/{seg(name)}/prepared")
            cells.add(body.get("notificationCell") if status == 200 and isinstance(body, dict) else None)
        if len(cells) == 1 and isinstance(next(iter(cells)), int):
            return name, doc, moved_threshold(doc), next(iter(cells))
    return None


def redeploy(v: Voter, name: str, form: dict, cell: int, before: str) -> dict:
    """One mutation through the PE, and the pushes that follow it."""
    out: dict[str, Any] = {}
    status, accepted = http("POST", f"{v.pe}/api/machines/{seg(name)}/mutation", {"form": form})
    v.check(status == 202, f"mutation -> {status} {str(accepted)[:160]}")
    out["source"] = accepted.get("source") if isinstance(accepted, dict) else None
    want = "mutation-" + hashlib.sha256(name.encode()).hexdigest()[:16]
    v.check(out["source"] == want, f"source {out['source']} is not {want}")
    steps = [v.push() for _ in range(OBSERVE_PUSHES)]
    first = steps[0].get("stepNumber", 0)
    hits = [i for i, s in enumerate(steps) if any(r.get("machine") == name for r in s.get("redeployed") or [])]
    v.check(len(hits) == 1, f"redeployed names {name} in {len(hits)} of {OBSERVE_PUSHES} steps")
    out["redeployedAt"] = hits[0] if hits else None
    if hits:
        i = hits[0]
        at = steps[i]
        out["fingerprintMoved"] = (steps[i - 1] if i else {"corpus": {"fingerprint": before}}).get("corpus", {}).get("fingerprint") \
            != at.get("corpus", {}).get("fingerprint")
        v.check(out["fingerprintMoved"], "the corpus fingerprint did not move at the re-deployment")
        out["cellAt"] = v.isre_cell(at.get("stepNumber"), cell)
        out["cellAfter"] = v.isre_cell(at.get("stepNumber") + 1, cell) if i + 1 < len(steps) else None
        v.check(out["cellAt"] == 1, f"notification cell {cell} is {out['cellAt']} in the re-deployment step's ISRE, not 1")
        v.check(out["cellAfter"] == 0, f"notification cell {cell} is {out['cellAfter']} in the next ISRE, not 0 (the clearer)")
    out["fingerprint"] = steps[-1].get("corpus", {}).get("fingerprint")
    out["steps"] = [s.get("stepNumber", 0) - first for s in steps]
    return out


def run(vs: list[Voter], corpus: Path, report: dict) -> None:
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(lambda url, body=None: http("POST", url, body or {}), v.re, v.pe, v.id))
        v.capture(True)
    chosen = choose(vs, corpus)
    if chosen is None:
        vs[0].check(False, "no corpus machine has a thresholded event and a notification cell on every voter")
        return
    name, form, changed, cell = chosen
    report["machine"] = {"name": name, "notificationCell": cell}
    per: dict[str, dict] = {}
    for v in vs:
        booted = v.push().get("corpus", {}).get("fingerprint")
        mutated = redeploy(v, name, changed, cell, booted)
        mutated["redeployCloses"] = v.redeploy_closes(name)
        restored = redeploy(v, name, form, cell, mutated.get("fingerprint"))
        v.check(restored.get("fingerprint") == booted, "the original form did not restore the booted fingerprint")
        per[v.id] = {"booted": booted, "mutated": mutated, "restored": restored}
    report["perVoter"] = per
    # Across voters: everything but the fingerprints' own values, which are the
    # corpus's and equal anyway, is compared as observed.
    def shape(p: dict) -> dict:
        return {phase: {k: p[phase].get(k) for k in ("source", "redeployedAt", "fingerprintMoved", "cellAt", "cellAfter",
                                                     "redeployCloses", "fingerprint", "steps")}
                for phase in ("mutated", "restored")} | {"booted": p["booted"]}
    shapes = {vid: shape(p) for vid, p in per.items()}
    if len({json.dumps(s, sort_keys=True) for s in shapes.values()}) != 1:
        vs[0].failures.append("voters differ: " + json.dumps(shapes, sort_keys=True)[:1500])
    report["agreement"] = len({json.dumps(s, sort_keys=True) for s in shapes.values()}) == 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--registry", type=Path, required=True)
    ap.add_argument("--corpus", type=Path, required=True, help="the machines/ directory the universe booted from")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    doc = json.loads(args.registry.read_text(encoding="utf-8"))
    by_runtime: dict[str, dict] = {}
    for i in voters(doc.get("instances", [])):
        if i.get("runtime") in VOTERS and i["runtime"] not in by_runtime and i.get("re_url") and i.get("pe_url"):
            by_runtime[i["runtime"]] = i
    missing = [rt for rt in VOTERS if rt not in by_runtime]
    report: dict[str, Any] = {"stage": "redeploy", "issue": "RealityEngine_CI#972", "notEvaluated": NOT_EVALUATED}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if missing:
        report.update(result="not-applicable", reason=f"3-of-3 needs cpp, lsp and scala; this deployment lacks {', '.join(missing)}")
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        print(f"redeploy: SKIP {report['reason']}")
        return 0
    # The follower lane's joint registry lists a follower without its role: it
    # is held to the voters as one more instance.
    extra = [i for i in voters(doc.get("instances", []))
             if i.get("runtime") not in VOTERS and i.get("re_url") and i.get("pe_url")]
    allocation = args.corpus / ".." / "domains" / "mutation-bus-allocation.json"
    if not allocation.exists():
        report.update(result="not-applicable",
                      reason=f"the corpus has no notification-cell allocation ({allocation.resolve()}): B1, RealityEngine_Machines#450")
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        print(f"redeploy: SKIP {report['reason']}")
        return 0
    vs = [Voter(by_runtime[rt]) for rt in VOTERS] + [Voter(i) for i in extra]
    try:
        run(vs, args.corpus, report)
    except RuntimeError as exc:
        vs[0].check(False, str(exc))
    finally:
        for v in vs:
            v.restore()
    failures = [f for v in vs for f in v.failures]
    report["failures"] = failures
    report["result"] = "pass" if not failures else "fail"
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"redeploy: {report['result'].upper()} {report.get('machine', {}).get('name', '')} "
          f"({len(vs)} instances, {len(failures)} failure(s))")
    for f in failures[:20]:
        print(f"  {f}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
