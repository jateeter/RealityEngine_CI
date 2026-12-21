"""K-line windows (re-kline/2 and /3), phases 1 and 2: the stage's comparison
helpers, its fixture checks, the splice checks and the flow-window checks
(SURFACE_SPEC "Windows: what bounds a K-line", "Splices", order of work, and
"Readings that pin the rules"; RealityEngine_CI#911, #1103).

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
REF_KEYS = ("chain", "continues")  # chain: a stored re-kline/2 record's
# The splice fixtures (#1103): checked when the Machines checkout has them.
SPLICE_FIXTURES = ("KLFX-TWO", "KLFX-D1", "KLFX-D2")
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
    if record.get("format") in ("re-kline/2", "re-kline/3", "re-kline/4"):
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
    """Each K-line id a record names (`chain`, `continues`, `fedBy`, `episodes`,
    and a splice's `from.kline` and `into.kline`, kept as `from.of`/`into.of`)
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
        if isinstance(r.get("splice"), dict):
            sp = dict(r["splice"])
            for end in ("from", "into"):
                if isinstance(sp.get(end), dict):
                    sp[end] = {**sp[end], "of": name(sp[end].get("kline"))}
            r["splice"] = sp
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
    splice = {n: json.loads((d / f"{n}.json").read_text(encoding="utf-8"))
              for n in SPLICE_FIXTURES if (d / f"{n}.json").is_file()}
    bad = d / "invalid" / "KLFX-NOT-DISJOINT.json"
    if bad.is_file():
        out["KLFX-NOT-DISJOINT"] = json.loads(bad.read_text(encoding="utf-8"))
    if len(out) != len(FIXTURES) + 1:
        return None
    # Phase 2's fixture, checked when the Machines checkout has it.
    flow = d / "KLFX-FLOW.json"
    if flow.is_file():
        out["KLFX-FLOW"] = json.loads(flow.read_text(encoding="utf-8"))
    if len(splice) == len(SPLICE_FIXTURES):
        out.update(splice)
    return out


def _find(recs: list[dict], machine: str, *, outcome: str | None = None, reason: str | None = None,
          open_step: int | None = None) -> dict | None:
    for r in recs:
        if r["focal"]["machine"] != machine or r.get("kind") == "splice":
            continue
        if outcome and r["outcome"] != outcome:
            continue
        if reason and r["open"].get("reason") != reason:
            continue
        if open_step is not None and r["open"]["step"] != open_step:
            continue
        return r
    return None


def _splice(recs: list[dict], frm: dict | None, into: dict | None) -> dict | None:
    if not (frm and into):
        return None
    for r in recs:
        sp = r.get("splice") if r.get("kind") == "splice" else None
        if sp and sp["from"]["kline"] == frm["id"] and sp["into"]["kline"] == into["id"]:
            return r
    return None


def _abs_word(r: dict | None) -> list[str]:
    return [f"{p['event']}@{p['step']}" for p in (r or {}).get("path", [])]


def _word(r: dict | None) -> list[str]:
    if not r:
        return []
    return [f"{p['event']}@{p['step'] - r['open']['step']}" + (f"x{p['repeat'] + 1}" if p.get("repeat") else "")
            for p in r.get("path", [])]


def run_checks(voters_: list[Any], fixtures: dict[str, dict], http: Http) -> dict:
    """The eight checks, on every voter, then the voters' fixture K-lines compared."""
    rs, loop, self_, long_, flow = 17800, 17810, 17820, 17830, 17838
    two, dom = 17842, 17845
    has_flow = "KLFX-FLOW" in fixtures
    has_splice = all(n in fixtures for n in SPLICE_FIXTURES)
    report: dict[str, Any] = {"checks": {}, "agreement": {}}
    seen: dict[str, list[dict]] = {}
    for v in voters_:
        rig = Rig(v, http)
        checks: dict[str, Any] = {}
        status, body = rig.post(fixtures["KLFX-NOT-DISJOINT"])
        checks["refusesNotDisjoint"] = status == 422 and isinstance(body, dict) and \
            body.get("error") == "CESs are not disjoint"
        v.check(checks["refusesNotDisjoint"], f"windows: a non-disjoint machine answered {status} {str(body)[:120]}")
        rig.add(fixtures, FIXTURES + (("KLFX-FLOW",) if has_flow else ()) + (SPLICE_FIXTURES if has_splice else ()))
        v.reset()
        rig.control("klineCapture", True)
        since = v.commit() + 1
        try:
            # 1-2. Splices (#1103): RS1's milestone at base+1 is read by RS2's
            # departure at base+2; RS2's completion at base+3 is read by RS1's
            # c at base+4, which completes RS1's K-line.
            base = rig.drive([{rs: 1}, {rs: 1}] + [{rs: 1, rs + 2: 1}] * 2 + [{rs + 1: 1}])[0]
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
            # Splice changes (#1103): two CESs of one machine, and two domains.
            two_steps = rig.drive([{two: 1}, {two: 1}, {two + 1: 1}, {two + 1: 1}, {}]) if has_splice else []
            dom_steps = rig.drive([{dom: 1}, {dom: 1}, {dom + 1: 1}, {dom + 1: 1}, {}]) if has_splice else []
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

        episodes = [r for r in recs if r.get("kind") != "splice"]
        x = _find(episodes, "KLFX RS1", outcome="completed", open_step=base)
        y = _find(episodes, "KLFX RS2", outcome="completed", open_step=base + 2)
        xy, yx = _splice(recs, x, y), _splice(recs, y, x)
        b = base
        checks["splice"] = bool(
            x and y and xy and x["close"]["step"] == b + 4 and y["close"]["step"] == b + 3
            and xy["format"] == "re-kline/4" and xy["splice"]["step"] == b + 2
            and xy["splice"]["cells"] == [[rs + 2, 1]] and xy["splice"]["change"] == "machine"
            and xy["splice"]["from"]["machine"] == "KLFX RS1" and xy["splice"]["into"]["machine"] == "KLFX RS2"
            and xy["open"]["step"] == b and xy["open"]["reason"] == "splice" and xy["close"]["step"] == b + 3
            and xy["outcome"] == "completed"
            and _abs_word(xy) == [f"rs1-a@{b}", f"rs1-b@{b + 1}", f"rs2-a@{b + 2}", f"rs2-b@{b + 3}"]
            and "chain" not in x and "fedBy" not in x and "splice" not in x)
        checks["spliceBack"] = bool(
            yx and yx["splice"]["step"] == b + 4 and yx["splice"]["cells"] == [[rs + 1, 1]]
            and yx["open"]["step"] == b + 2 and yx["close"]["step"] == b + 4
            and _abs_word(yx) == [f"rs2-a@{b + 2}", f"rs2-b@{b + 3}", f"rs1-c@{b + 4}"]
            and not any(r["outcome"] == "fed-back" or r["open"].get("reason") == "feedback" for r in recs))
        if has_splice and two_steps and dom_steps:
            t0, d0 = two_steps[0], dom_steps[0]
            p = _find(episodes, "KLFX Two", outcome="completed", open_step=t0)
            q = _find(episodes, "KLFX Two", outcome="completed", open_step=t0 + 2)
            pq = _splice(recs, p, q)
            checks["spliceSequence"] = bool(
                pq and pq["splice"]["change"] == "sequence"
                and pq["splice"]["from"] == {**pq["splice"]["from"], "machine": "KLFX Two", "sequence": "two-p",
                                             "domain": "klfx-alpha"}
                and pq["splice"]["into"] == {**pq["splice"]["into"], "machine": "KLFX Two", "sequence": "two-q",
                                             "domain": "klfx-alpha"})
            d1 = _find(episodes, "KLFX D1", outcome="completed", open_step=d0)
            d2 = _find(episodes, "KLFX D2", outcome="completed", open_step=d0 + 2)
            dd = _splice(recs, d1, d2)
            checks["spliceDomain"] = bool(
                dd and dd["splice"]["change"] == "domain" and dd["splice"]["from"]["domain"] == "klfx-alpha"
                and dd["splice"]["into"]["domain"] == "klfx-beta")
        lp = _find(recs, "KLFX Loop", outcome="completed")
        checks["loop"] = bool(lp and _word(lp) == ["loop-a@0", "loop-b@1x2", "loop-a@3", "loop-c@4"]
                              and path_word_ok(lp, fixtures["KLFX-LOOP"]["machine"]) is None
                              # Episode K-lines only: since 1.6.5 a restore re-instantiates the
                              # loop's held output region, whose -1 cells deviate from the zero
                              # rest pair, so a later flow capture opens a flow K-line on it
                              # (RealityEngine_CI#1108). That is the flow rule, not the loop's.
                              and sum(1 for r in recs if r["focal"]["machine"] == "KLFX Loop"
                                      and r.get("kind") != "flow") == 1)
        # Opened during its own drive: later, capture restarting and the restore
        # each find its final event still active and unheld, and open an entry
        # that completes at once, as reading 5's rule says.
        sf = [r for r in recs if r["focal"]["machine"] == "KLFX Self-feed"
              and self_steps[0] <= r["open"]["step"] <= self_steps[-1]]
        checks["selfFeed"] = bool(len(sf) == 1 and sf[0]["outcome"] == "completed" and sf[0].get("kind") != "splice"
                                  and _word(sf[0]) == ["self-a@0", "self-b@1x3", "self-c@4"])
        w = _find(recs, "KLFX Long", outcome="windowed")
        c = _find(recs, "KLFX Long", reason="continuation")
        checks["windowed"] = bool(w and c and c["continues"] == w["id"]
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
        seen[v.runtime] = sorted((strip(r) for r in resolve_refs(recs)),
                                 key=lambda r: (r["focal"]["machine"], seq_key(r), r["open"]["step"],
                                                r["close"]["step"], r.get("kind") == "splice", jcs(r)))
    first = voters_[0].runtime
    for rt in [v.runtime for v in voters_[1:]]:
        differ = sum(1 for a, b in zip(seen[first], seen[rt]) if jcs(a) != jcs(b)) + abs(len(seen[first]) - len(seen[rt]))
        report["agreement"][f"{first}-{rt}"] = differ
        if differ:
            voters_[0].check(False, f"windows: {first} and {rt} fixture K-lines differ in {differ} record(s)")
    return report
