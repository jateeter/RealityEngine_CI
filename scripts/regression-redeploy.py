#!/usr/bin/env python3
"""Stage `redeploy`: a machine re-deployed through its mutation Source, N-of-N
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

from voting_set import QUORUM_NAME, VOTING_RUNTIMES as VOTERS  # noqa: E402  (QUORUM_CONTRACT.md section 1)
OBSERVE_PUSHES = 4
NOT_EVALUATED = [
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


TAXONOMY = "re-source-kinds/2"


def moved_threshold(doc: dict, sequence_index: int = 0) -> dict | None:
    """The declared form with the first thresholded element in sequence_index moved by 0.01."""
    changed = copy.deepcopy(doc)
    seqs = changed.get("machine", {}).get("sequences", [])
    targets = [seqs[sequence_index]] if 0 <= sequence_index < len(seqs) else []
    for sequence in targets:
        for event in sequence.get("events", []):
            for element in event.get("elements", []):
                t = element.get("threshold")
                if isinstance(t, (int, float)):
                    element["threshold"] = round(t - 0.01 if t >= 0.5 else t + 0.01, 6)
                    return changed
    return None


def without_last_sequence(doc: dict) -> dict | None:
    """The declared form with its final CES sequence removed (requires >= 2 sequences)."""
    seqs = doc.get("machine", {}).get("sequences", [])
    if len(seqs) < 2:
        return None
    changed = copy.deepcopy(doc)
    changed["machine"]["sequences"] = copy.deepcopy(seqs[:-1])
    return changed


def with_agent_binding(doc: dict, agent: str) -> dict | None:
    """The declared form with metadata.agentBinding.agent (and dispatchableAgent) updated."""
    meta = doc.get("machine", {}).get("metadata", {})
    binding = meta.get("agentBinding") if isinstance(meta, dict) else None
    if not isinstance(binding, dict):
        return None
    changed = copy.deepcopy(doc)
    changed_meta = changed["machine"]["metadata"]
    changed_meta["agentBinding"]["agent"] = agent
    if "dispatchableAgent" in changed_meta:
        changed_meta["dispatchableAgent"] = agent
    return changed


def composition_view(r: dict, base_step: int = 0) -> dict:
    sources = [
        {k: s.get(k) for k in ("cells", "kind", "provider", "class")}
        for s in r.get("sources", [])
        if not str(s.get("id") or "").startswith("lifecycle-")
    ]
    folds = []
    for f in r.get("folds", []):
        f = dict(f)
        f["source"] = {k: v for k, v in (f.get("source") or {}).items() if k != "id"}
        folds.append(f)
    return {"step": r["re"]["step"] - base_step, "taxonomy": r.get("taxonomy"), "sources": sources, "folds": folds,
            "delta": r.get("delta")}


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

    def redeploy_close_sequences(self, name: str) -> list[str]:
        status, body = http("GET", f"{self.re}/api/klines?machine={seg(name)}&limit=1000")
        if status != 200 or not isinstance(body, dict):
            return []
        return sorted(
            str((k.get("focal") or {}).get("sequence"))
            for k in body.get("klines", [])
            if k.get("outcome") == "interrupted" and k.get("reason") == "machine-redeployed"
        )

    def prepared_info(self, name: str) -> tuple[int, Any]:
        return http("GET", f"{self.re}/api/machines/{seg(name)}/prepared")

    def machine_sequence_count(self, machine_id: str) -> int | None:
        status, body = http("GET", f"{self.re}/api/machines/{seg(machine_id)}")
        if status != 200 or not isinstance(body, dict):
            return None
        m = body.get("machine") if isinstance(body.get("machine"), dict) else body
        seqs = m.get("sequences")
        return len(seqs) if isinstance(seqs, list) else None

    def isre_capture(self, on: bool) -> None:
        status, body = http("PATCH", f"{self.pe}/api/config", {"isreCapture": on})
        self.check(status == 200 and isinstance(body, dict) and body.get("isreCapture") is on,
                   f"PATCH /api/config isreCapture {on} -> {status} {str(body)[:120]}")

    def commit(self) -> int:
        status, body = http("GET", f"{self.re}/api/engine/clock")
        if not self.check(status == 200 and isinstance(body, dict) and isinstance(body.get("commit"), int),
                          f"GET /api/engine/clock -> {status}"):
            raise RuntimeError(f"{self.id}: clock failed")
        return body["commit"]

    def compositions(self, since: int) -> list[dict]:
        out, cursor = [], since
        while True:
            status, body = http("GET", f"{self.pe}/api/isre-composition?from={cursor}&limit=1000")
            if not self.check(status == 200 and isinstance(body, dict), f"GET /api/isre-composition -> {status}"):
                return out
            out += body.get("records", [])
            if body.get("next") is None:
                return out
            cursor = body["next"]

    def ledger_records(self) -> list[dict]:
        status, body = http("GET", f"{self.pe}/api/dispatch/ledger?limit=256")
        if not self.check(status == 200 and isinstance(body, dict) and isinstance(body.get("records"), list),
                          f"GET /api/dispatch/ledger -> {status}"):
            return []
        return body["records"]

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
        http("PATCH", f"{self.pe}/api/config", {"isreCapture": False})
        reset_pair(lambda url, body=None: http("POST", url, body or {}), self.re, self.pe, self.id)


def choose(vs: list[Voter], corpus: Path, min_sequences: int = 1) -> tuple[str, dict, dict, int, str] | None:
    """The first corpus machine by name with >= min_sequences, a thresholded event
    in sequences[0], and a notification cell on every voter:
    (name, form, changed form, cell, runtime_machine_id)."""
    forms: list[tuple[str, dict, dict]] = []
    for path in sorted(corpus.rglob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        m = doc.get("machine", {}) if isinstance(doc, dict) else {}
        name = m.get("name")
        seqs = m.get("sequences") if isinstance(m.get("sequences"), list) else []
        changed = moved_threshold(doc, 0) if len(seqs) >= min_sequences else None
        if isinstance(name, str) and changed is not None:
            forms.append((name, doc, changed))
    for name, doc, changed in sorted(forms, key=lambda f: f[0].encode()):
        cells = set()
        mids = set()
        for v in vs:
            status, body = v.prepared_info(name)
            cells.add(body.get("notificationCell") if status == 200 and isinstance(body, dict) else None)
            mids.add(body.get("id") if status == 200 and isinstance(body, dict) else None)
        if len(cells) == 1 and isinstance(next(iter(cells)), int) and len(mids) == 1 and isinstance(next(iter(mids)), str):
            return name, doc, changed, next(iter(cells)), next(iter(mids))
    return None


def find_corpus_machine(corpus: Path, target_name: str) -> dict | None:
    for path in sorted(corpus.rglob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and doc.get("machine", {}).get("name") == target_name:
            return doc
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


def check_unprepared_swap_refusal(vs: list[Voter], name: str, report: dict) -> None:
    """B2: POST /api/machines/:id/swap with an unprepared digest returns 409 and leaves live untouched."""
    bad_digest = "0" * 64
    per: dict[str, dict] = {}
    for v in vs:
        st0, p0 = v.prepared_info(name)
        live0 = p0.get("live") if isinstance(p0, dict) else None
        v.check(st0 == 200 and isinstance(live0, str), f"prepared before refusal check -> {st0}")
        st_swap, body_swap = http("POST", f"{v.re}/api/machines/{seg(name)}/swap", {"digest": bad_digest})
        v.check(st_swap == 409, f"unprepared swap returned {st_swap}, expected 409 ({str(body_swap)[:120]})")
        st1, p1 = v.prepared_info(name)
        live1 = p1.get("live") if isinstance(p1, dict) else None
        v.check(st1 == 200 and live1 == live0, "unprepared swap changed live digest")
        per[v.id] = {"status": st_swap, "liveUnchanged": live1 == live0}
    report["unpreparedSwapRefusal"] = per


def check_isre_composition(vs: list[Voter], name: str, form: dict, changed: dict, cell: int, report: dict) -> None:
    """B3 & B2: Primary redeploy with ISRE composition capture N-of-N and cell verification."""
    per: dict[str, dict] = {}
    comps_view: dict[str, list[dict]] = {}
    for v in vs:
        v.isre_capture(True)
        booted = v.push().get("corpus", {}).get("fingerprint")
        since = v.commit() + 1
        mutated = redeploy(v, name, changed, cell, booted)
        raw_comps = sorted(v.compositions(since), key=lambda r: r["re"]["commit"])
        base_step = raw_comps[0]["re"]["step"] if raw_comps else 0
        view = [composition_view(r, base_step) for r in raw_comps]
        wrong_tax = [r for r in raw_comps if r.get("taxonomy") != TAXONOMY]
        v.check(not wrong_tax, f"{len(wrong_tax)} ISRE composition record(s) do not name {TAXONOMY}")
        has_mutation_source = any(
            s.get("id") == mutated["source"] and cell in (s.get("cells") or [])
            for r in raw_comps for s in (r.get("sources") or [])
        )
        v.check(has_mutation_source, f"ISRE composition has no {mutated['source']} record with notification cell {cell}")
        has_clearer_feedback = any(
            s.get("kind") == "feedback" and cell in (s.get("cells") or [])
            for r in raw_comps for s in (r.get("sources") or [])
        )
        v.check(has_clearer_feedback, f"ISRE composition has no feedback clearer record with notification cell {cell}")
        comps_view[v.id] = view
        mutated["redeployCloses"] = v.redeploy_closes(name)
        restored = redeploy(v, name, form, cell, mutated.get("fingerprint"))
        v.check(restored.get("fingerprint") == booted, "the original form did not restore the booted fingerprint")
        v.isre_capture(False)
        per[v.id] = {"booted": booted, "mutated": mutated, "restored": restored,
                     "compositionRecords": len(raw_comps), "hasMutationSource": has_mutation_source,
                     "hasClearerFeedback": has_clearer_feedback}
    report["perVoter"] = per
    def shape(p: dict) -> dict:
        return {phase: {k: p[phase].get(k) for k in ("source", "redeployedAt", "fingerprintMoved", "cellAt", "cellAfter",
                                                     "redeployCloses", "fingerprint", "steps")}
                for phase in ("mutated", "restored")} | {"booted": p["booted"]}
    shapes = {vid: shape(p) for vid, p in per.items()}
    if len({json.dumps(s, sort_keys=True) for s in shapes.values()}) != 1:
        vs[0].failures.append("voters differ: " + json.dumps(shapes, sort_keys=True)[:1500])
    report["agreement"] = len({json.dumps(s, sort_keys=True) for s in shapes.values()}) == 1
    comp_agree = len({json.dumps(v, sort_keys=True) for v in comps_view.values()}) == 1
    if not comp_agree:
        base_id = vs[0].id
        base_recs = comps_view[base_id]
        diff_note = ""
        for vid, recs in comps_view.items():
            if recs != base_recs:
                for idx, (a, b) in enumerate(zip(base_recs, recs)):
                    if a != b:
                        s_diff = [s for s in (b.get("sources") or []) if s not in (a.get("sources") or [])][:2]
                        s_miss = [s for s in (a.get("sources") or []) if s not in (b.get("sources") or [])][:2]
                        diff_note = f" ({base_id} vs {vid} at step_idx={idx}: +={s_diff} -={s_miss})"[:480]
                        break
                break
        vs[0].failures.append("ISRE composition records differ across instances" + diff_note)
    report["isreComposition"] = {"taxonomy": TAXONOMY,
                                 "recordCounts": {vid: len(v) for vid, v in comps_view.items()},
                                 "agreement": comp_agree}


def check_multi_sequence(vs: list[Voter], corpus: Path, report: dict) -> None:
    """B2: Multi-sequence partial mutation + last-sequence removal + restore across instances."""
    picked = choose(vs, corpus, min_sequences=2)
    if picked is None:
        vs[0].check(False, "no corpus machine with >=2 sequences and a notification cell on every voter")
        return
    mname, mform, mchanged, mcell, mid = picked
    removed_form = without_last_sequence(mform)
    orig_seqs = len(mform["machine"]["sequences"])
    per: dict[str, dict] = {}
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(lambda url, body=None: http("POST", url, body or {}), v.re, v.pe, v.id))
        v.capture(True)
        booted_fp = v.push().get("corpus", {}).get("fingerprint")
        count0 = v.machine_sequence_count(mid)
        expected_live0 = orig_seqs + 1
        v.check(count0 == expected_live0, f"multi-seq initial live sequence count {count0} != {expected_live0} (declared {orig_seqs} + clearer)")
        p1 = redeploy(v, mname, mchanged, mcell, booted_fp)
        p1["closeSeqs"] = v.redeploy_close_sequences(mname)
        p2 = redeploy(v, mname, removed_form, mcell, p1.get("fingerprint"))
        count_removed = v.machine_sequence_count(mid)
        v.check(count_removed == expected_live0 - 1, f"sequence removal count {count_removed} != {expected_live0 - 1}")
        p2["closeSeqs"] = v.redeploy_close_sequences(mname)
        p3 = redeploy(v, mname, mform, mcell, p2.get("fingerprint"))
        count_restored = v.machine_sequence_count(mid)
        v.check(count_restored == expected_live0, f"sequence restore count {count_restored} != {expected_live0}")
        v.check(p3.get("fingerprint") == booted_fp, "multi-sequence restore did not return to booted fingerprint")
        per[v.id] = {"booted": booted_fp, "mutated": p1, "removed": p2, "restored": p3,
                     "counts": [count0, count_removed, count_restored]}
    shapes = {
        vid: {
            phase: {k: p[phase].get(k) for k in ("source", "redeployedAt", "fingerprintMoved", "cellAt",
                                                 "cellAfter", "fingerprint", "steps", "closeSeqs")}
            for phase in ("mutated", "removed")
        } | {"counts": p["counts"], "restoredFp": p["restored"].get("fingerprint")}
        for vid, p in per.items()
    }
    agree = len({json.dumps(s, sort_keys=True) for s in shapes.values()}) == 1
    if not agree:
        vs[0].failures.append("multi-sequence redeploy differs across instances: " + json.dumps(shapes, sort_keys=True)[:1200])
    report["multiSequence"] = {"machine": mname, "id": mid, "originalSequences": orig_seqs, "agreement": agree}


def check_binding_cache_invalidation(vs: list[Voter], corpus: Path, report: dict) -> None:
    """A3: Mutating metadata.agentBinding.agent invalidates PE binding cache on swap at step k+1."""
    oc_name = "OpenClaw Completion E2E"
    oc_form = find_corpus_machine(corpus, oc_name)
    if oc_form is None:
        report["bindingCacheInvalidation"] = {"skipped": True, "reason": f"{oc_name} not present in corpus"}
        return
    # Ensure trigger dispatch is active and prepared info provides machine id & notification cell.
    preps: dict[str, dict] = {}
    for v in vs:
        st_ts, ts = http("GET", f"{v.pe}/api/triggers/status")
        if st_ts != 200 or not isinstance(ts, dict) or ts.get("participation") != "active":
            report["bindingCacheInvalidation"] = {
                "skipped": True,
                "reason": f"{v.id} triggers participation is not active ({st_ts})",
            }
            return
        st_p, p = v.prepared_info(oc_name)
        if not v.check(st_p == 200 and isinstance(p, dict) and isinstance(p.get("notificationCell"), int) and p.get("id"),
                       f"prepared info for {oc_name} -> {st_p}"):
            return
        preps[v.id] = p

    new_agent = "openclaw_e2e_agent_redeployed"
    mutated_form = with_agent_binding(oc_form, new_agent)
    if mutated_form is None:
        report["bindingCacheInvalidation"] = {"skipped": True, "reason": f"{oc_name} has no agentBinding"}
        return
    orig_agent = oc_form["machine"]["metadata"]["agentBinding"]["agent"]

    def push_until_agent_record(v: Voter, mid: str, max_pushes: int = 4) -> str | None:
        seen = {str(r.get("id")) for r in v.ledger_records()}
        for _ in range(max_pushes):
            v.push()
            for r in v.ledger_records():
                rid = str(r.get("id"))
                if rid not in seen and r.get("machineId") == mid:
                    agent = r.get("target") or ((r.get("envelope") or {}).get("dispatch") or {}).get("agent")
                    if agent:
                        return str(agent)
        return None

    per: dict[str, dict] = {}
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(lambda url, body=None: http("POST", url, body or {}), v.re, v.pe, v.id))
        mid = preps[v.id]["id"]
        cell = preps[v.id]["notificationCell"]
        before_agent = push_until_agent_record(v, mid)
        v.check(before_agent == orig_agent, f"warm ledger agent {before_agent!r} != {orig_agent!r}")
        booted_fp = v.push().get("corpus", {}).get("fingerprint")
        mut = redeploy(v, oc_name, mutated_form, cell, booted_fp)
        after_agent = push_until_agent_record(v, mid)
        v.check(after_agent == new_agent, f"post-swap ledger agent {after_agent!r} != {new_agent!r} (stale bindingCache)")
        res = redeploy(v, oc_name, oc_form, cell, mut.get("fingerprint"))
        v.check(res.get("fingerprint") == booted_fp, f"{oc_name} restore did not return to booted fingerprint")
        per[v.id] = {"beforeAgent": before_agent, "afterAgent": after_agent}
    report["bindingCacheInvalidation"] = {"machine": oc_name, "originalAgent": orig_agent,
                                          "redeployedAgent": new_agent, "perVoter": per}


def run(vs: list[Voter], corpus: Path, report: dict) -> None:
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(lambda url, body=None: http("POST", url, body or {}), v.re, v.pe, v.id))
        v.capture(True)
    chosen = choose(vs, corpus)
    if chosen is None:
        vs[0].check(False, "no corpus machine has a thresholded event and a notification cell on every voter")
        return
    name, form, changed, cell, _ = chosen
    report["machine"] = {"name": name, "notificationCell": cell}
    check_unprepared_swap_refusal(vs, name, report)
    check_isre_composition(vs, name, form, changed, cell, report)
    check_multi_sequence(vs, corpus, report)
    check_binding_cache_invalidation(vs, corpus, report)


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
        report.update(result="not-applicable", reason=f"{QUORUM_NAME} needs {', '.join(VOTERS)}; this deployment lacks {', '.join(missing)}")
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
