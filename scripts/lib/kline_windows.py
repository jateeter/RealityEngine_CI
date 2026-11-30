"""K-line windows (re-kline/2), phases 1 and 2: the stage's comparison helpers,
its eight fixture checks and the flow-window checks (SURFACE_SPEC "Windows: what bounds a K-line", order of
work, and "Readings that pin the rules"; RealityEngine_CI#911).

The fixtures are RealityEngine_Machines tests/fixtures/kline/, never corpus
machines: each check POSTs the ones it needs to every voter, drives them with
explicit vectors through `POST /api/perceive`, reads the K-lines they closed
and deletes them again. Every voter is driven alike, and no runtime is a
reference: a check passes only when each voter shows the expected shape and
the voters' fixture K-lines agree record for record.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

Http = Callable[..., tuple[int, Any]]

FIXTURES = ("KLFX-RS1", "KLFX-RS2", "KLFX-LOOP", "KLFX-SELF", "KLFX-LONG")
REF_KEYS = ("chain", "continues")
# Instance facts and identity, removed before the voters are compared, as the
# stage removes them everywhere (`STRIPPED`).
STRIPPED = ("id", "instance", "lamport", "commit", "kline", "subsumedBy")


def strip(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k not in STRIPPED}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x
REF_LISTS = ("fedBy", "episodes")


def seq_key(r: dict) -> tuple:
    """A record's focal sequence for sorting: a flow K-line's null sorts after
    every sequence id (reading 20)."""
    sq = r["focal"].get("sequence")
    return (sq is None, sq or "")


def jcs(x: Any) -> str:
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fold_runs(record: dict) -> dict:
    """Reading 7: identical consecutive steps folded into a run with `repeat`.
    A re-kline/2 record is already folded; a re-kline/1 record is folded by the
    same rule before it is compared (SURFACE_SPEC "Runs", canonical)."""
    if record.get("format") == "re-kline/2":
        return record
    groups: dict[int, list] = {}
    for e in record.get("path", []):
        groups.setdefault(e["step"], []).append({k: v for k, v in e.items() if k != "repeat"})

    def pair_key(p: dict) -> str:
        q = {k: v for k, v in p.items() if k not in ("stepNumber", "repeat")}
        for side in ("isre", "osre"):
            if isinstance(q.get(side), dict):
                q[side] = {k: v for k, v in q[side].items() if k != "stepNumber"}
        return jcs(q)

    pairs_out, repeat_of, folded = [], {}, set()
    run_start, prev_step, prev_key, prev_empty = -1, -2, None, True
    for p in record.get("pairs", []):
        s = p["stepNumber"]
        empty = s not in groups
        key = jcs([{k: v for k, v in e.items() if k != "step"} for e in groups.get(s, [])]) + "|" + pair_key(p)
        if run_start >= 0 and s == prev_step + 1 and key == prev_key and empty == prev_empty:
            repeat_of[run_start] += 1
            folded.add(s)
            pairs_out[-1]["repeat"] = repeat_of[run_start]
        else:
            run_start = s
            repeat_of[s] = 0
            pairs_out.append({**p, "repeat": 0})
        prev_step, prev_key, prev_empty = s, key, empty
    path_out = [{**e, "repeat": repeat_of.get(step, 0)}
                for step in sorted(groups) if step not in folded for e in groups[step]]
    return {**record, "path": path_out, "pairs": pairs_out}


def resolve_refs(records: list[dict]) -> list[dict]:
    """Each K-line id a record names (`chain`, `continues`, `fedBy`, `episodes`)
    replaced by the named K-line's (focal, open.step), as the parity key says:
    ids carry the instance and its lamport, so they differ by runtime. An id
    whose K-line is outside the population read is `["outside"]` on every
    runtime alike."""
    where = {r["id"]: [r["focal"]["machine"], r["focal"]["sequence"], r["open"]["step"]]
             for r in records if r.get("id")}

    def name(i: Any) -> Any:
        return where.get(i, ["outside"]) if isinstance(i, str) else i

    out = []
    for r in records:
        r = dict(r)
        for k in REF_KEYS:
            if k in r:
                r[k] = name(r[k])
        for k in REF_LISTS:
            if isinstance(r.get(k), list):
                r[k] = [name(i) for i in r[k]]
        out.append(r)
    return out


def path_word_ok(record: dict, machine: dict) -> str | None:
    """Why the path is not a walk of its CES's next-active graph, or None. Each
    consecutive pair of path events is an edge, or two events matched on one
    step (a fork); a run repeats one step."""
    seq = next((s for s in machine.get("sequences", []) if s.get("id") == record["focal"]["sequence"]), None)
    if seq is None:
        return "no such sequence"
    nxt = {e["id"]: set(e.get("nextEventIds") or []) for e in seq.get("events", [])}
    path = record.get("path", [])
    for a, b in zip(path, path[1:]):
        if a["step"] == b["step"]:
            continue
        if b["event"] not in nxt.get(a["event"], set()) and not any(
                b["event"] in nxt.get(x["event"], set()) for x in path if x["step"] == a["step"]):
            return f"{a['event']}@{a['step']} -> {b['event']}@{b['step']} is not an edge"
    return None


class Rig:
    """One voter, driven with explicit vectors."""

    def __init__(self, voter: Any, http: Http):
        self.v = voter
        self.http = http
        self.ids: dict[str, str] = {}

    def control(self, name: str, value: Any) -> None:
        status, body = self.http("PUT", f"{self.v.re}/api/engine/config/{name}", {"value": value})
        self.v.check(status == 200, f"windows: PUT {name} {value} -> {status} {str(body)[:120]}")

    def post(self, doc: dict) -> tuple[int, Any]:
        return self.http("POST", f"{self.v.re}/api/machines", doc)

    def add(self, fixtures: dict[str, dict], names: tuple[str, ...]) -> None:
        for n in names:
            status, body = self.post(fixtures[n])
            mid = ((body or {}).get("machine") or {}).get("id") if isinstance(body, dict) else None
            self.v.check(status == 200 and bool(mid), f"windows: POST {n} -> {status} {str(body)[:120]}")
            if mid:
                self.ids[n] = mid

    def remove_all(self) -> None:
        for n, mid in list(self.ids.items()):
            self.http("DELETE", f"{self.v.re}/api/machines/{mid}")
            self.ids.pop(n)

    def width(self) -> int:
        status, body = self.http("GET", f"{self.v.re}/api/config")
        return int(body["eventDimension"]) if status == 200 and isinstance(body, dict) else 0

    def step(self, cells: Mapping[int, float]) -> int:
        width = self.width()
        vector = [0.0] * width
        for i, x in cells.items():
            if i < width:
                vector[i] = x
        status, body = self.http("POST", f"{self.v.re}/api/perceive", {"vector": vector, "compact": True})
        if not self.v.check(status == 200 and isinstance(body, dict), f"windows: POST /api/perceive -> {status}"):
            return -1
        n = body.get("stepNumber", (body.get("step") or {}).get("stepNumber"))
        if not self.v.check(isinstance(n, int), f"windows: POST /api/perceive named no step: {str(body)[:120]}"):
            return -1
        self.http("GET", f"{self.v.re}/api/engine/steps/{n}/pair?timeoutMs=5000")
        return int(n)

    def drive(self, steps: Sequence[Mapping[int, float]]) -> list[int]:
        return [self.step(c) for c in steps]

    def fixture_klines(self, since: int) -> list[dict]:
        return [k for k in self.v.klines(since) if k["focal"]["machine"].startswith("KLFX ")]


def load_fixtures(machines: Path | None) -> dict[str, dict] | None:
    d = machines / "tests" / "fixtures" / "kline" if machines else None
    if d is None or not d.is_dir():
        return None
    out = {n: json.loads((d / f"{n}.json").read_text(encoding="utf-8")) for n in FIXTURES if (d / f"{n}.json").is_file()}
    bad = d / "invalid" / "KLFX-NOT-DISJOINT.json"
    if bad.is_file():
        out["KLFX-NOT-DISJOINT"] = json.loads(bad.read_text(encoding="utf-8"))
    if len(out) != len(FIXTURES) + 1:
        return None
    # Phase 2's fixture, checked when the Machines checkout has it.
    flow = d / "KLFX-FLOW.json"
    if flow.is_file():
        out["KLFX-FLOW"] = json.loads(flow.read_text(encoding="utf-8"))
    return out


def _find(recs: list[dict], machine: str, *, outcome: str | None = None, reason: str | None = None,
          open_step: int | None = None) -> dict | None:
    for r in recs:
        if r["focal"]["machine"] != machine:
            continue
        if outcome and r["outcome"] != outcome:
            continue
        if reason and r["open"].get("reason") != reason:
            continue
        if open_step is not None and r["open"]["step"] != open_step:
            continue
        return r
    return None


def _word(r: dict | None) -> list[str]:
    if not r:
        return []
    return [f"{p['event']}@{p['step'] - r['open']['step']}" + (f"x{p['repeat'] + 1}" if p.get("repeat") else "")
            for p in r.get("path", [])]


def run_checks(voters_: list[Any], fixtures: dict[str, dict], http: Http) -> dict:
    """The eight checks, on every voter, then the voters' fixture K-lines compared."""
    rs, loop, self_, long_, flow = 17800, 17810, 17820, 17830, 17838
    has_flow = "KLFX-FLOW" in fixtures
    report: dict[str, Any] = {"checks": {}, "agreement": {}}
    seen: dict[str, list[dict]] = {}
    for v in voters_:
        rig = Rig(v, http)
        checks: dict[str, Any] = {}
        status, body = rig.post(fixtures["KLFX-NOT-DISJOINT"])
        checks["refusesNotDisjoint"] = status == 422 and isinstance(body, dict) and \
            body.get("error") == "CESs are not disjoint"
        v.check(checks["refusesNotDisjoint"], f"windows: a non-disjoint machine answered {status} {str(body)[:120]}")
        rig.add(fixtures, FIXTURES + (("KLFX-FLOW",) if has_flow else ()))
        v.reset()
        rig.control("klineCapture", True)
        since = v.commit() + 1
        try:
            # 1-2. The chain, its fed-back close and its feedback K-line.
            base = rig.drive([{rs: 1}, {rs: 1}] + [{rs: 1, rs + 2: 1}] * 4 + [{rs + 1: 1}])[0]
            # 5. A loop, a dwell and a return to the initial event: a b b a c.
            rig.drive([{loop: 1, loop + 1: 1}, {loop: 1}, {loop: 1}, {loop: 1, loop + 1: 1}, {loop + 1: 1}])
            # 6. Self-feed: one member, one run.
            self_steps = rig.drive([{self_: 1}] + [{self_: 1, self_ + 1: 1}] * 3 + [{}])
            # 7-8. A small span, changed mid-drive.
            rig.control("klineMaxSpan", 3)
            rig.drive([{long_: 1, long_ + 1: 1}])
            rig.control("klineMaxSpan", 100)
            rig.drive([{long_: 1}, {long_ + 1: 1}, {long_: 1}, {long_ + 1: 1}, {}])
            # 3. Capture turned on mid-drive.
            rig.control("klineCapture", False)
            rig.drive([{long_: 1, long_ + 1: 1}, {long_: 1}])
            rig.control("klineCapture", True)
            entry_at = rig.drive([{long_ + 1: 1}, {long_: 1}, {long_ + 1: 1}, {}])[0]
            # 4. A restore followed by a drive.
            n = rig.drive([{long_: 1, long_ + 1: 1}, {long_: 1}])[-1]
            status, snap = http("POST", f"{v.re}/api/runtime/snapshot", {"from": n, "to": n})
            sid = snap.get("id") if status == 200 and isinstance(snap, dict) else None
            restored_at = None
            if v.check(bool(sid), f"windows: POST /api/runtime/snapshot -> {status} {str(snap)[:120]}"):
                _, full = http("GET", f"{v.re}/api/runtime/snapshot/{sid}")
                status, _ = http("POST", f"{v.re}/api/runtime/restore", {"snapshot": full})
                v.check(status == 200, f"windows: POST /api/runtime/restore -> {status}")
                restored_at = rig.drive([{long_ + 1: 1}, {long_: 1}, {long_ + 1: 1}, {}])[0]
                http("DELETE", f"{v.re}/api/runtime/snapshot/{sid}")
            # 9-10. Phase 2: flow windows, quiescent without and with an episode.
            flow_steps: list[int] = []
            if has_flow:
                rig.control("klineFlowCapture", True)
                flow_steps = rig.drive([{flow: 1}] + [{}] * 4 + [{flow: 1, flow + 1: 1}, {flow: 1}] + [{}] * 4)
                rig.control("klineFlowCapture", False)
            recs = rig.fixture_klines(since)
        finally:
            http("DELETE", f"{v.re}/api/engine/config/klineMaxSpan")
            http("DELETE", f"{v.re}/api/engine/config/klineFlowCapture")
            rig.remove_all()

        x = _find(recs, "KLFX RS1", outcome="fed-back", open_step=base)
        y = _find(recs, "KLFX RS2", outcome="completed", open_step=base + 2)
        z = _find(recs, "KLFX RS1", reason="feedback", open_step=base + 5)
        checks["chain"] = bool(x and y and y["chain"] == x["id"] and y["fedBy"] == [x["id"]])
        checks["fedBack"] = bool(x and z and x["close"]["step"] == base + 4 and z["continues"] == x["id"]
                                 and z["chain"] == z["id"] and y and z["fedBy"] == [y["id"]]
                                 and jcs(z["activeBefore"]) == jcs(x["activeAfter"]))
        lp = _find(recs, "KLFX Loop", outcome="completed")
        checks["loop"] = bool(lp and _word(lp) == ["loop-a@0", "loop-b@1x2", "loop-a@3", "loop-c@4"]
                              and path_word_ok(lp, fixtures["KLFX-LOOP"]["machine"]) is None
                              and sum(1 for r in recs if r["focal"]["machine"] == "KLFX Loop") == 1)
        # Opened during its own drive: later, capture restarting and the restore
        # each find its final event still active and unheld, and open an entry
        # that completes at once, as reading 5's rule says.
        sf = [r for r in recs if r["focal"]["machine"] == "KLFX Self-feed"
              and self_steps[0] <= r["open"]["step"] <= self_steps[-1]]
        checks["selfFeed"] = bool(len(sf) == 1 and sf[0]["outcome"] == "completed" and sf[0]["fedBy"] == []
                                  and _word(sf[0]) == ["self-a@0", "self-b@1x3", "self-c@4"])
        w = _find(recs, "KLFX Long", outcome="windowed")
        c = _find(recs, "KLFX Long", reason="continuation")
        checks["windowed"] = bool(w and c and c["continues"] == w["id"] and c["chain"] == w["chain"]
                                  and w["close"]["step"] - w["open"]["step"] == 2
                                  and jcs(c["activeBefore"]) == jcs(w["activeAfter"]))
        checks["spanAtOpen"] = bool(w and c and w["window"]["maxSpan"] == 3 and c["window"]["maxSpan"] == 100)
        checks["entryMidDrive"] = bool(_find(recs, "KLFX Long", reason="entry", open_step=entry_at))
        checks["entryAfterRestore"] = bool(restored_at is not None
                                           and _find(recs, "KLFX Long", reason="entry", open_step=restored_at))
        if has_flow and flow_steps:
            f0 = flow_steps[0]
            fa = _find(recs, "KLFX Flow", outcome="quiescent", open_step=f0)
            fb = _find(recs, "KLFX Flow", outcome="quiescent", open_step=f0 + 5)
            fe = _find(recs, "KLFX Flow", outcome="completed", open_step=f0 + 5)
            checks["flowQuiescent"] = bool(fa and fa.get("kind") == "flow" and fa["focal"]["sequence"] is None
                                           and fa["close"]["step"] == f0 + 4 and fa["episodes"] == [] and fa["path"] == []
                                           and fa["window"]["quietSteps"] == 3)
            checks["flowEpisodes"] = bool(fb and fe and fb["close"]["step"] == f0 + 10 and fb["episodes"] == [fe["id"]]
                                          and _word(fb) == ["f1@0", "f2@1"]
                                          and all(p.get("sequence") == "flow-seq" for p in fb["path"])
                                          and fb["interest"]["rest"] == f0 + 4)
        for name, ok in checks.items():
            v.check(ok, f"windows: {name} not as specified")
        report["checks"][v.id] = checks
        # Each voter was reset before its drive, so step numbers agree.
        seen[v.runtime] = [strip(r) for r in sorted(resolve_refs(recs),
                                                    key=lambda r: (r["focal"]["machine"], seq_key(r),
                                                                   r["open"]["step"], r["close"]["step"]))]
    first = voters_[0].runtime
    for rt in [v.runtime for v in voters_[1:]]:
        differ = sum(1 for a, b in zip(seen[first], seen[rt]) if jcs(a) != jcs(b)) + abs(len(seen[first]) - len(seen[rt]))
        report["agreement"][f"{first}-{rt}"] = differ
        if differ:
            voters_[0].check(False, f"windows: {first} and {rt} fixture K-lines differ in {differ} record(s)")
    return report
