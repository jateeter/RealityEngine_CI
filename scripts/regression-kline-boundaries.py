#!/usr/bin/env python3
"""Stage `kline-boundaries`: both halves of a K-line, N-of-N (RealityEngine_CI#603).

SURFACE_SPEC.md "K-lines and runtime snapshots". The boundaries are set by the
corpus, so every voter must open and close the same K-lines, and every PE must
record the same ISRE composition for the same drive. No runtime is a reference
(docs/QUORUM_CONTRACT.md).

On each voter, from its own reset, with `klineCapture` (RE, /api/engine/config)
and `isreCapture` (PE, /api/config) turned on for the stage and restored after:

  stimulus   after the reset, no PE holds a sensor value inside its TTL: a value
             an earlier stage wrote (localAI's broadcast, a HealthKit sample)
             lapses at a different step on each engine, because the voters are
             driven one after another, so the stage waits until every such
             value has expired (at most --sensor-quiesce-s) before it drives;
  drive      --steps pushes through the PE (`POST /api/push`), each observed at
             its completion point (lib/step_observer.py);
  reset      the K-lines open after the drive close `interrupted`
             (`reason: "reset"`) when the pair is reset, every one of them;
  recovery   after a second, shorter drive, capture turned off and on again
             closes what the checkpoint holds `interrupted` (`reason:
             "shutdown"`), as a boot does (SURFACE_SPEC "Controls"); an off
             capture leaves the store untouched;
  restart    while capture is off, a fresh RE of each runtime is spawned on the
             same corpus with a copy of its voter's store (a half-written record
             planted at its end), so the store is applied at a real boot: every
             stored K-line survives unchanged, every checkpointed one closes
             interrupted/shutdown, the half record is truncated, and the three
             spawned engines recover the same K-lines (lib/kline_restart.py).
             The voters are never restarted; each fresh engine takes a sandbox
             UUID and is brought down after (owner, 2026-11-27);
  schema     every record validates against its format, re-kline/4 (or a
             stored re-kline/1, /2 or /3) and re-isre-composition/1 (RealityEngine_Machines
             schemas/, with its ajv), when --machines names a checkout that has
             them installed;
  corpus     every record agrees with the corpus the universe booted from
             (--corpus, repeatable: its declared files, and localAIStack's
             data/machines for the localai/* machines; a machine no file
             declares, such as localAI's runtime topology machines, against
             its registration, GET /api/machines/:id): the focal sequence is the machine's,
             every path event is one of its events, its steps never decrease,
             and `open.step`/`close.step` bound it. Where it starts and ends is
             not checked against the CES: a K-line is bounded by a temporal
             window over the interesting flow of ISREs into the dFSAs, not
             aligned with a CES's initial or final events, so it may start at
             any active event and end at any event (owner, 2026-11-28);
  taxonomy   every composition record names re-source-kinds/2.

  windows    re-kline/4, phase 1 (#911, #1103, #1134; lib/kline_windows.py): with
             RealityEngine_Machines tests/fixtures/kline POSTed to each voter
             and driven with explicit vectors, a non-disjoint machine answers
             422, RS1's K-line splices into RS2's, RS2's answer splices back
             into RS1's, which runs on and completes (nothing closes
             fed-back), and, when the checkout has KLFX-TWO/-D1/-D2, a splice
             between two CESs of one machine is change `sequence` and one
             across domains is change `domain`; a loop (a b b a c) stays one K-line whose path walks its
             CES, a self-feeding machine is one member with one run, a path
             longer than klineMaxSpan closes windowed with a contiguous
             continuation, a klineMaxSpan changed mid-drive leaves the open
             K-line's window, and capture turned on mid-drive and a restore
             each open an entry for the path in flight. Phase 2, when the
             checkout has KLFX-FLOW: with klineFlowCapture on, a cell moving
             alone opens a flow K-line with no episode that quiet steps close
             quiescent, and a path through the machine lies inside a flow
             K-line that lists the episode and names each entry's sequence.
             The voters' fixture K-lines must agree record for record. These
             run first, before the drive: a corpus fingerprint is its engine's
             last captured step's, so the drive's capture leaves it naming the
             resident corpus without the fixtures (#935).

Across voters:

  klines       the same K-lines by the parity key (focal, sequence, open.step,
               close.step, outcome, kind, open.reason, path with repeat), and
               the same records once id, instance, lamport, commit, kline and
               subsumedBy are removed and chain, continues, fedBy, episodes and
               a splice's from/into K-lines are resolved to the named K-lines'
               (focal, open.step); a stored
               re-kline/1 record is folded into runs first;
  composition  the same records by re.step, on sources (cells, kind, provider,
               class) and folds (source id removed).

Covered elsewhere: the self-verification replay (restore `activeBefore`, replay
the pairs) is the `snapshots` stage (#287), and the replay of near-misses on a
sandboxed replica is the `sandbox` stage (#605).

Usage:
  regression-kline-boundaries.py --registry FILE --out REPORT [--steps N] [--machines DIR] [--corpus DIR]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib import error, parse, request

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import re_tls  # noqa: E402
re_tls.install_lane_opener()  # the lane CA and harness certificate when RE_TLS=on (#732)
from followers import voters  # noqa: E402
from reset_contract import reset_pair  # noqa: E402
import numeric_agreement as NA  # noqa: E402  (#1139)
from step_observer import DEFAULT_WINDOW_MS, StepNotResolved, StepNotRetained, StepObserver  # noqa: E402
import kline_restart  # noqa: E402
import kline_windows  # noqa: E402

from voting_set import QUORUM_NAME, VOTING_RUNTIMES as VOTERS  # noqa: E402  (QUORUM_CONTRACT.md section 1)
TAXONOMY = "re-source-kinds/2"
STRIPPED = ("id", "instance", "lamport", "commit", "kline", "subsumedBy")
# The self-verification replay is the `snapshots` stage (#287); near-misses
# replayed on a replica are the `sandbox` stage (#605).
NOT_EVALUATED: list[str] = []
VALIDATOR = r"""
import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
const [machines, file] = process.argv.slice(2);
const require = createRequire(machines + "/package.json");
const Ajv2020 = require("ajv/dist/2020.js").default ?? require("ajv/dist/2020.js");
const ajv = new Ajv2020({ strict: false, allErrors: true });
for (const f of readdirSync(machines + "/schemas").filter((f) => f.endsWith(".schema.json")))
  ajv.addSchema(JSON.parse(readFileSync(`${machines}/schemas/${f}`, "utf8")));
const base = "https://realityengine.example.org/schemas/";
const out = {};
for (const [kind, records] of Object.entries(JSON.parse(readFileSync(file, "utf8")))) {
  const v = ajv.getSchema(base + kind + ".schema.json");
  if (!v) { out[kind] = { error: "no schema " + kind }; continue; }
  const bad = [];
  for (const r of records) if (!v(r)) bad.push(JSON.stringify(v.errors.slice(0, 2)));
  out[kind] = { valid: records.length - bad.length, invalid: bad.length, first: bad.slice(0, 3) };
}
console.log(JSON.stringify(out));
"""


def http(method: str, url: str, payload: Any = None, timeout: int = 120) -> tuple[int, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = request.Request(url, data=data, method=method,
                          headers={"content-type": "application/json", "accept": "application/json"})
    try:
        with request.urlopen(req, timeout=timeout) as response:
            raw = response.read()
            status = response.status
    except error.HTTPError as exc:
        raw, status = exc.read(), exc.code
    except Exception as exc:  # noqa: BLE001 -- a dead engine is a result, not a crash
        return 0, str(exc)
    try:
        return status, json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return status, raw.decode("utf-8", "replace")


def strip(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: strip(v) for k, v in x.items() if k not in STRIPPED}
    if isinstance(x, list):
        return [strip(v) for v in x]
    return x


def parity_key(k: dict) -> str:
    """SURFACE_SPEC "Identity, clock and parity": under re-kline/2 the key adds
    kind, open.reason and each entry's repeat (the rest of the record, interest
    and window included, is compared whole, references resolved)."""
    k = kline_windows.fold_runs(k)
    sp = k.get("splice") or {}
    return json.dumps([k["focal"]["machine"], k["focal"]["sequence"], k["open"]["step"], k["close"]["step"],
                       k["outcome"], k.get("kind", "episode"), k["open"].get("reason", "departure"),
                       [[p.get("event"), p.get("step"), p.get("repeat", 0)] for p in k.get("path", [])],
                       [sp.get("step"), sp.get("change"), sp.get("cells"),
                        [(sp.get("from") or {}).get(f) for f in ("machine", "sequence", "domain")],
                        [(sp.get("into") or {}).get(f) for f in ("machine", "sequence", "domain")]] if sp else None])


def record_order(k: dict) -> tuple:
    return (k["close"]["step"], k["focal"]["machine"], kline_windows.seq_key(k), k["open"]["step"], parity_key(k))


def composition_view(r: dict) -> dict:
    sources = [{k: s.get(k) for k in ("cells", "kind", "provider", "class")} for s in r.get("sources", [])]
    folds = []
    for f in r.get("folds", []):
        f = dict(f)
        f["source"] = {k: v for k, v in (f.get("source") or {}).items() if k != "id"}
        folds.append(f)
    return {"step": r["re"]["step"], "taxonomy": r.get("taxonomy"), "sources": sources, "folds": folds,
            "delta": r.get("delta")}


class Voter:
    def __init__(self, instance: dict, window_ms: int):
        self.id = instance.get("id", instance["runtime"])
        self.runtime = instance["runtime"]
        self.re = instance["re_url"].rstrip("/")
        self.pe = instance["pe_url"].rstrip("/")
        self.failures: list[str] = []
        self.observer = StepObserver(lambda url: http("GET", url), self.re, window_ms)
        self.steps: list[dict] = []  # the drive's step objects, for the step facts (#972)

    def check(self, condition: bool, message: str) -> bool:
        if not condition:
            self.failures.append(f"{self.id}: {message}")
        return condition

    def reset(self) -> None:
        for failure in reset_pair(lambda url, body: http("POST", url, body), self.re, self.pe, self.id):
            self.check(False, failure)
        self.observer.last_step = None

    def capture(self, on: bool) -> None:
        status, body = http("PUT", f"{self.re}/api/engine/config/klineCapture", {"value": on})
        self.check(status == 200, f"PUT klineCapture {on} -> {status} {str(body)[:120]}")
        status, body = http("PATCH", f"{self.pe}/api/config", {"isreCapture": on})
        self.check(status == 200 and isinstance(body, dict) and body.get("isreCapture") is on,
                   f"PATCH /api/config isreCapture {on} -> {status} {str(body)[:120]}")

    def restore(self) -> None:
        http("DELETE", f"{self.re}/api/engine/config/klineCapture")
        http("PATCH", f"{self.pe}/api/config", {"isreCapture": False})

    def commit(self) -> int:
        status, body = http("GET", f"{self.re}/api/engine/clock")
        if status != 200 or not isinstance(body, dict) or not isinstance(body.get("commit"), int):
            raise RuntimeError(f"GET /api/engine/clock -> {status}")
        return body["commit"]

    def drive(self, steps: int) -> int:
        for index in range(steps):
            status, payload = http("POST", f"{self.pe}/api/push", {"compact": True})
            if not self.check(status == 200, f"push {index} -> {status}"):
                return index
            step = payload.get("step") if isinstance(payload, dict) else None
            if isinstance(step, dict):
                self.steps.append(step)
            try:
                self.observer.observe_push(payload)
            except (StepNotResolved, StepNotRetained, RuntimeError) as exc:
                self.check(False, f"push {index}: {exc}")
                return index
        for v in self.observer.violations:
            self.check(False, f"exclusivity: {v}")
        return steps

    def registered(self, name: str) -> dict | None:
        """A machine no corpus file declares (localAI's topology machines are built
        at runtime), as this RE registered it: GET /api/machines/:id, in full."""
        if not hasattr(self, "_registered"):
            self._registered: dict[str, dict] = {}
            status, body = http("GET", f"{self.re}/api/machines")
            self._ids = {m.get("name"): m.get("id") for m in (body.get("machines", []) if isinstance(body, dict) else [])}
        if name not in self._registered and self._ids.get(name):
            status, body = http("GET", f"{self.re}/api/machines/{parse.quote(self._ids[name])}")
            if status == 200 and isinstance(body, dict) and isinstance(body.get("machine"), dict):
                self._registered[name] = body["machine"]
        return self._registered.get(name)

    def live_sensor_expiry(self) -> tuple[float, list[str]]:
        """The latest wall-clock ms at which a sensor value this PE holds lapses, and the sensors."""
        status, body = http("GET", f"{self.pe}/api/sources")
        sources = body.get("sources", body) if isinstance(body, dict) else body
        latest, names = 0.0, []
        for src in sources if isinstance(sources, list) else []:
            if (src.get("origin") == "lifecycle" or str(src.get("sensorId") or "").startswith("lifecycle.")) and not any(src.get("lastValue") or []):
                continue
            updated, ttl = src.get("lastUpdated"), src.get("ttlMs")
            if src.get("type") == "sensor" and isinstance(updated, (int, float)) and isinstance(ttl, (int, float)):
                if updated + ttl > time.time() * 1000:
                    latest = max(latest, float(updated + ttl))
                    names.append(src.get("sensorId") or src.get("id") or "?")
        return latest, names

    def open_table(self) -> list[dict]:
        status, body = http("GET", f"{self.re}/api/klines/open")
        self.check(status == 200 and isinstance(body, dict), f"GET /api/klines/open -> {status}")
        return body.get("open", []) if isinstance(body, dict) else []

    def klines(self, since: int) -> list[dict]:
        out, cursor = [], since
        while True:
            status, body = http("GET", f"{self.re}/api/klines?since={cursor}&limit=1000")
            if not self.check(status == 200 and isinstance(body, dict), f"GET /api/klines -> {status}"):
                return out
            out += body.get("klines", [])
            if body.get("next") is None:
                return out
            cursor = body["next"]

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


def load_corpus(roots: list[Path] | None) -> dict[str, dict] | None:
    """The booted corpus by machine name, read from its files: the declared form,
    the same for every voter (machine-set-parity), never an engine's served copy."""
    roots = [r for r in roots or [] if r.is_dir()]
    if not roots:
        return None
    out: dict[str, dict] = {}
    for f in sorted(p for r in roots for p in r.rglob("*.json")):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        m = doc.get("machine") if isinstance(doc, dict) else None
        if isinstance(m, dict) and m.get("name") and isinstance(m.get("sequences"), list):
            out[m["name"]] = m
    return out


def differing_paths(a: Any, b: Any, pre: str = ""):
    """The paths at which A and B differ; list indexes collapsed to []."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                yield from differing_paths(a.get(k), b.get(k), f"{pre}.{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for x, y in zip(a, b):
            if x != y:
                yield from differing_paths(x, y, f"{pre}[]")
    else:
        yield pre or "."


def corpus_check(corpus: dict[str, dict], k: dict, registered=None) -> str | None:
    """Why K-line K disagrees with the corpus, or None. A machine no corpus file
    declares is checked against REGISTERED(name), the engine's registration."""
    m = corpus.get(k["focal"]["machine"])
    if m is None and registered is not None:
        m = registered(k["focal"]["machine"])
    if m is None:
        return f"focal machine {k['focal']['machine']!r} is neither in the corpus nor registered"
    seq = next((s for s in m.get("sequences", []) if s.get("id") == k["focal"]["sequence"]), None)
    if seq is None:
        return f"{k['focal']['machine']!r} has no sequence {k['focal']['sequence']!r}"
    events = {e.get("id"): e for e in seq.get("events", [])}
    if k.get("kind") == "splice":
        # A splice's path is K_i's prefix, then K_j's (#1103): its events are
        # those of both CESs it names.
        frm = (k.get("splice") or {}).get("from") or {}
        fm = corpus.get(frm.get("machine")) or (registered(frm.get("machine")) if registered else None)
        fs = next((s for s in (fm or {}).get("sequences", []) if s.get("id") == frm.get("sequence")), None)
        if fs is None:
            return f"splice from {frm.get('machine')!r}/{frm.get('sequence')!r} is not in the corpus"
        events = {**events, **{e.get("id"): e for e in fs.get("events", [])}}
    path = k.get("path", [])
    if not path:
        # An entry or continuation K-line that failed at its first
        # step has no path entry (re-kline/2); a departure always has one.
        if k["open"].get("reason", "departure") != "departure" and k["open"]["step"] == k["close"]["step"]:
            return None
        return "empty path"
    for p in path:
        if p.get("event") not in events:
            return f"path event {p.get('event')!r} is not in {k['focal']['sequence']!r}"
    steps = [p.get("step") for p in path]
    if any(b < a for a, b in zip(steps, steps[1:])):
        return f"path steps decrease: {steps}"
    last = max(p.get("step") + p.get("repeat", 0) for p in path)  # a run covers step..step+repeat
    if steps[0] < k["open"]["step"] or last > k["close"]["step"]:
        return f"path steps {steps[0]}..{steps[-1]} outside open {k['open']['step']} .. close {k['close']['step']}"
    # No boundary rule. A K-line is bounded by a temporal window over the
    # interesting flow of ISREs into the dFSAs, not by the CES: it may start at
    # any active event and end at any event, initial, final or neither
    # (owner, 2026-11-28).
    return None


def validate(machines: Path | None, kl: list[dict], comp: list[dict]) -> dict:
    if machines is None or not (machines / "node_modules" / "ajv").is_dir():
        return {"notEvaluated": "no RealityEngine_Machines checkout with ajv installed (--machines)"}
    with tempfile.TemporaryDirectory() as tmp:
        records = Path(tmp) / "records.json"
        records.write_text(json.dumps({"re-kline": [k for k in kl if k.get("format") == "re-kline/1"],
                                       "re-kline-v2": [k for k in kl if k.get("format") == "re-kline/2"],
                                       "re-kline-v3": [k for k in kl if k.get("format") == "re-kline/3"],
                                       "re-kline-v4": [k for k in kl if k.get("format") == "re-kline/4"],
                                       "re-isre-composition": comp}))
        script = Path(tmp) / "validate.mjs"
        script.write_text(VALIDATOR)
        done = subprocess.run(["node", str(script), str(machines), str(records)],
                              capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        return {"error": done.stderr.strip()[-400:]}
    return json.loads(done.stdout)


def quiesce(voters_: list[Voter], limit_s: float) -> dict:
    """Wait until no PE holds a live sensor value, so every voter is driven alike."""
    deadline = time.time() + limit_s
    waited: dict[str, list[str]] = {}
    while True:
        live = {v.id: v.live_sensor_expiry() for v in voters_}
        for vid, (_, names) in live.items():
            if names:
                waited.setdefault(vid, sorted(set(names)))
        latest = max(t for t, _ in live.values())
        if latest == 0.0:
            return {"waitedFor": waited, "quiet": True}
        if latest / 1000 > deadline:
            for v in voters_:
                v.check(not live[v.id][1], f"stimulus: sensor value(s) {live[v.id][1]} stay live past "
                                           f"--sensor-quiesce-s {limit_s:g}; the voters would be driven unequally")
            return {"waitedFor": waited, "quiet": False}
        time.sleep(min(5.0, max(0.25, latest / 1000 - time.time() + 0.25)))


def restart_checks(voters_: list[Voter], restart: dict | None, report: dict) -> None:
    """The fresh-engine restart check per runtime, then the recovered K-lines N-of-N."""
    if not restart:
        report["restartNotEvaluated"] = ["restart: no --repo for the runtimes"]
        return
    results = {}
    if restart.get("volume"):
        # The containerized lane's stores are in its K-line volume (#1198):
        # copied out now, while capture is off and every store is quiet.
        uuids = []
        for v in voters_:
            status, clock = http("GET", f"{v.re}/api/engine/clock")
            if status == 200 and (clock or {}).get("instance"):
                uuids.append(str(clock["instance"]).lower())
        missed = kline_restart.stage_from_volume(*restart["volume"], uuids, restart["store"])
        report["restartStoreSource"] = {"volume": restart["volume"][0], "mount": restart["volume"][1],
                                        "copied": len(uuids) - len(missed), "missed": missed}
    for v in voters_:
        repo = restart["repos"].get(v.runtime)
        if repo is None:
            results[v.runtime] = {"notEvaluable": f"no --repo {v.runtime}=..."}
            continue
        results[v.runtime] = kline_restart.check(v.runtime, repo, {"re_url": v.re}, restart["store"],
                                                 restart["machines"], lambda url: http("GET", url), restart["logs"])
        for f in results[v.runtime].get("failures", []):
            v.check(False, f"restart: {f}")
    report["restart"] = results
    skipped = [f"{rt}: {r['notEvaluable']}" for rt, r in results.items() if r.get("notEvaluable")]
    if skipped:
        report["restartNotEvaluated"] = [f"restart: {s}" for s in skipped]
    keys = {rt: [r.get("recoveredKeys"), r.get("sustainEnded")] for rt, r in results.items() if "recoveredKeys" in r}
    if len(keys) == len(voters_) and len({json.dumps(k) for k in keys.values()}) != 1:
        voters_[0].check(False, "restart: the fresh engines recovered different K-lines "
                                + json.dumps({rt: len(k) for rt, k in keys.items()}))


def step_facts_view(steps: list[dict]) -> tuple[list[dict], list[str]]:
    """The drive's step facts (SURFACE_SPEC 1.3.0, #972) with every K-line id
    resolved to (focal machine, focal sequence, open.step): ids are
    instance-scoped, so they are compared by what they name. Returns the view and
    any shape problem (a missing key)."""
    names: dict[str, list] = {}
    for s in steps:
        for o in ((s.get("klines") or {}).get("opened") or []):
            names[o["id"]] = [o["focal"]["machine"], o["focal"]["sequence"], o["open"]["step"]]
    name = lambda i: names.get(i, ["<not opened in the drive>"]) if i is not None else None
    view, problems = [], []
    for s in steps:
        n = s.get("stepNumber")
        for key in ("corpus", "klines", "redeployed"):
            if key not in s:
                problems.append(f"step {n}: no {key}")
        d = s.get("klines") or {}
        entries = []
        for e in s.get("mergeBatch") or []:
            for key in ("outputMergeTransformation", "klines"):
                if key not in e:
                    problems.append(f"step {n}: {e.get('machineName')}: no {key}")
            entries.append([e.get("machineName"), e.get("outputMergeTransformation"),
                            [name(k) for k in e.get("klines") or []]])
        view.append({
            "step": n,
            "fingerprint": (s.get("corpus") or {}).get("fingerprint"),
            "redeployed": s.get("redeployed"),
            "opened": [dict(o, id=name(o["id"]), continues=name(o.get("continues")),
                            **({"chain": name(o.get("chain"))} if "chain" in o else {}),
                            **({"fedBy": [name(x) for x in o.get("fedBy") or []]} if "fedBy" in o else {}))
                       for o in d.get("opened") or []],
            "closed": [dict(c, id=name(c["id"]), subsumedBy=name(c.get("subsumedBy"))) for c in d.get("closed") or []],
            "sustainEnded": [name(x) for x in d.get("sustainEnded") or []],
            "entries": entries})
    return view, problems[:5]


def run(voters_: list[Voter], steps: int, machines: Path | None, corpus: dict[str, dict] | None,
        quiesce_s: float = 120.0, restart: dict | None = None) -> dict:
    report: dict[str, Any] = {"runtimes": {}, "corpusMachines": len(corpus) if corpus is not None else None}
    # Windows (#911): the fixture checks first, on every instance. They intern
    # their fixtures and remove them, but an engine's corpus fingerprint is that of
    # its last captured step, so checks run last would leave every K-line export
    # (the sandbox stage's bundle) naming a corpus that held the fixtures (#935).
    # The corpus drive below captures after them, on the resident corpus.
    fixtures = kline_windows.load_fixtures(machines)
    if fixtures is None:
        report["windowsNotEvaluated"] = ["windows: no RealityEngine_Machines tests/fixtures/kline (--machines)"]
    else:
        report["windows"] = kline_windows.run_checks(voters_, fixtures, http)
    for v in voters_:
        v.capture(True)
        v.reset()
    report["stimulus"] = quiesce(voters_, quiesce_s)
    since = {v.id: v.commit() + 1 for v in voters_}

    # The drive, then a reset with K-lines open.
    for v in voters_:
        v.drive(steps)
    open_at_reset = {v.id: v.open_table() for v in voters_}
    for v in voters_:
        v.reset()

    # A shorter drive, then the checkpoint closed by the capture toggle.
    for v in voters_:
        v.drive(max(4, steps // 4))
    open_at_toggle = {v.id: v.open_table() for v in voters_}
    for v in voters_:
        status, _ = http("PUT", f"{v.re}/api/engine/config/klineCapture", {"value": False})
        v.check(status == 200, f"PUT klineCapture false -> {status}")
    stored_off = {v.id: len(v.klines(since[v.id])) for v in voters_}
    for v in voters_:
        http("POST", f"{v.pe}/api/push", {"compact": True})  # one step with capture off
        v.observer.last_step = None
    for v in voters_:
        v.check(len(v.klines(since[v.id])) == stored_off[v.id], "capture off still wrote K-lines")
    # With capture off every store is quiet: apply each to a fresh engine's boot.
    restart_checks(voters_, restart, report)
    for v in voters_:
        status, _ = http("PUT", f"{v.re}/api/engine/config/klineCapture", {"value": True})
        v.check(status == 200, f"PUT klineCapture true -> {status}")

    views: dict[str, list] = {}
    comps: dict[str, list] = {}
    keys: dict[str, list] = {}
    facts: dict[str, list] = {}
    for v in voters_:
        facts[v.runtime], problems = step_facts_view(v.steps)
        for p in problems:
            v.check(False, f"step facts: {p}")
        kl = sorted(v.klines(since[v.id]), key=record_order)
        comp = sorted(v.compositions(since[v.id]), key=lambda r: (r["re"]["commit"]))
        by_reason = {}
        for k in kl:
            if k["outcome"] == "interrupted":
                by_reason.setdefault(k.get("reason"), []).append(k)
        # Reset: every K-line open after the drive closed interrupted/reset.
        opened = sorted((o["focal"]["machine"], kline_windows.seq_key(o), o["open"]["step"]) for o in open_at_reset[v.id])
        reset_closed = sorted((k["focal"]["machine"], kline_windows.seq_key(k), k["open"]["step"])
                              for k in by_reason.get("reset", []))
        v.check(opened == reset_closed,
                f"reset closed {len(reset_closed)} K-lines interrupted/reset; {len(opened)} were open")
        toggled = sorted((o["focal"]["machine"], kline_windows.seq_key(o), o["open"]["step"]) for o in open_at_toggle[v.id])
        shut = sorted((k["focal"]["machine"], kline_windows.seq_key(k), k["open"]["step"])
                      for k in by_reason.get("shutdown", []))
        v.check(toggled == shut,
                f"capture on closed {len(shut)} K-lines interrupted/shutdown; the checkpoint held {len(toggled)}")
        bad = [(k["focal"], why) for k in kl for why in [corpus_check(corpus, k, v.registered)] if why] \
            if corpus is not None else []
        by_registration = sum(1 for k in kl if corpus is not None and k["focal"]["machine"] not in corpus)
        for focal, why in bad[:5]:
            v.check(False, f"corpus: {focal['machine']}/{focal['sequence']}: {why}")
        v.check(not bad, f"corpus: {len(bad)} K-line(s) disagree with the booted corpus")
        wrong = [r for r in comp if r.get("taxonomy") != TAXONOMY]
        v.check(not wrong, f"{len(wrong)} composition record(s) do not name {TAXONOMY}")
        v.check(len(comp) > 0, "no composition records")
        v.check(len(kl) > 0, "no K-lines")
        schema = validate(machines, kl, comp)
        for kind, res in schema.items():
            if isinstance(res, dict) and res.get("invalid"):
                v.check(False, f"schema {kind}: {res['invalid']} invalid, first {res['first'][:1]}")
            if isinstance(res, dict) and res.get("error"):
                v.check(False, f"schema {kind}: {res['error']}")
        views[v.runtime] = [strip(k) for k in kline_windows.resolve_refs([kline_windows.fold_runs(k) for k in kl])]
        keys[v.runtime] = [parity_key(k) for k in kl]
        comps[v.runtime] = [composition_view(r) for r in comp]
        outcomes: dict[str, int] = {}
        for k in kl:
            label = k["outcome"] + (f"/{k['reason']}" if k.get("reason") else "")
            outcomes[label] = outcomes.get(label, 0) + 1
        report["runtimes"][v.id] = {"klines": len(kl), "outcomes": outcomes, "compositions": len(comp),
                                    "checkedAgainstRegistration": by_registration,
                                    "openAtReset": len(opened), "openAtToggle": len(toggled),
                                    "schema": schema, "failures": v.failures}

    # Every instance against the first voter: the voters, then any follower the
    # lane's joint registry adds (follower-conformance.sh).
    base = voters_[0].runtime
    agreement: dict[str, Any] = {}
    for rt in [v.runtime for v in voters_[1:]]:
        key_diff = sorted(set(keys[base]) ^ set(keys[rt]))
        rec_diff = sum(1 for a, b in zip(views[base], views[rt]) if a != b) + abs(len(views[base]) - len(views[rt]))
        comp_diff = sum(1 for a, b in zip(comps[base], comps[rt]) if a != b) + abs(len(comps[base]) - len(comps[rt]))
        first_records = [{"focal": a.get("focal"), "open": (a.get("open") or {}).get("step"),
                          "paths": sorted(set(differing_paths(a, b)))[:4]}
                         for a, b in zip(views[base], views[rt]) if a != b][:3]
        first_comps = [{"step": a["step"], "paths": sorted(set(differing_paths(a, b)))[:4]}
                       for a, b in zip(comps[base], comps[rt]) if a != b][:3]
        facts_diff = [a["step"] for a, b in zip(facts[base], facts[rt]) if a != b]
        facts_diff += ["<length>"] * abs(len(facts[base]) - len(facts[rt]))
        agreement[f"{base}-{rt}"] = {"parityKeyDiffer": len(key_diff), "recordsDiffer": rec_diff,
                                     "compositionsDiffer": comp_diff, "stepFactsDiffer": len(facts_diff),
                                     "firstStepFacts": facts_diff[:3], "firstKeys": key_diff[:3],
                                     "firstRecords": first_records, "firstCompositions": first_comps}
    report["agreement"] = agreement

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=120)
    parser.add_argument("--machines", type=Path, help="a RealityEngine_Machines checkout with node_modules (schemas)")
    parser.add_argument("--corpus", type=Path, action="append",
                        help="a machines/ directory the universe loaded from; repeat for each root")
    parser.add_argument("--repo", action="append", default=[], metavar="RUNTIME=DIR",
                        help="an instance's repository, for the fresh-engine restart check "
                             "(cpp=..., lsp=..., scala=...; rust=... or go=... for a follower)")
    parser.add_argument("--kline-store", type=Path,
                        help="the voters' K-line store parent (default: beside the instance clock directory)")
    parser.add_argument("--kline-volume", metavar="NAME",
                        help="a containerized lane's K-line volume (a release install's engine-klines); each "
                             "voter's store is copied out of it with docker cp for the restart check (#1198)")
    parser.add_argument("--kline-mount", default="/var/lib/reality-engine/klines",
                        help="where --kline-volume is mounted in the RE containers")
    parser.add_argument("--sensor-quiesce-s", type=float, default=120.0,
                        help="how long to wait for live sensor values to lapse before the drive")
    parser.add_argument("--step-window-ms", type=int, default=DEFAULT_WINDOW_MS)
    args = parser.parse_args()

    document = json.loads(args.registry.read_text(encoding="utf-8"))
    by_runtime: dict[str, dict] = {}
    for i in voters(document.get("instances", [])):
        rt = i.get("runtime")
        if rt in VOTERS and rt not in by_runtime and i.get("re_url") and i.get("pe_url"):
            by_runtime[rt] = i
    missing = [rt for rt in VOTERS if rt not in by_runtime]
    # A follower in the lane's joint registry, listed without its role.
    extra = [i for i in voters(document.get("instances", []))
             if i.get("runtime") not in VOTERS and i.get("re_url") and i.get("pe_url")]
    report: dict[str, Any] = {"stage": "kline-boundaries", "issue": "RealityEngine_CI#603", "steps": args.steps,
                              "notEvaluated": NOT_EVALUATED}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if missing:
        report["result"] = "not-applicable"
        report["reason"] = f"{QUORUM_NAME} needs {', '.join(VOTERS)}; this deployment lacks {', '.join(missing)}"
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        print(f"kline-boundaries: SKIP {report['reason']}")
        return 0

    vs = [Voter(by_runtime[rt], args.step_window_ms) for rt in VOTERS] + \
         [Voter(i, args.step_window_ms) for i in extra]
    restart = None
    try:
        corpus = load_corpus(args.corpus)
        if corpus is None:
            report["notEvaluated"] = NOT_EVALUATED + ["corpus: no --corpus directory"]
            report["skippedLegs"] = ["corpus: no --corpus directory"]
        if args.repo:
            store = args.kline_store or Path(kline_restart.instance_uuids.clock_dir()).parent / "klines"
            if args.kline_volume:
                # Filled at the restart check, once capture is off (stage_from_volume).
                store = Path(tempfile.mkdtemp(prefix="kline-volume-"))
            restart = {"repos": {k: Path(v) for k, v in (r.split("=", 1) for r in args.repo)}, "store": store,
                       "machines": str(args.corpus[0]) if args.corpus else "", "logs": args.out.parent,
                       "volume": (args.kline_volume, args.kline_mount) if args.kline_volume else None}
        report.update(run(vs, args.steps, args.machines, corpus, args.sensor_quiesce_s, restart))
        # Legs skipped at run time (restart, windows, corpus) are also listed
        # in skippedLegs, which the stage outcome reads as partial (#1214).
        runtime_skips = report.pop("restartNotEvaluated", []) + report.pop("windowsNotEvaluated", [])
        report["notEvaluated"] = report.get("notEvaluated", NOT_EVALUATED) + runtime_skips
        report["skippedLegs"] = report.get("skippedLegs", []) + runtime_skips
    finally:
        for v in vs:
            v.restore()
        if restart and restart.get("volume"):
            shutil.rmtree(restart["store"], ignore_errors=True)  # the copies out of the volume
    failures = [f for v in vs for f in v.failures]
    # #1139: each per-runtime count is held to agreement across every
    # instance, all at once rather than against the first voter. The machine
    # registry holds no value for a K-line count, and the line says so.
    runtimes = report.get("runtimes", {})
    for measure in ("klines", "compositions", "openAtReset", "openAtToggle"):
        verdict = NA.judge(f"K-line stage {measure}", {i: r.get(measure) for i, r in runtimes.items()},
                           list(runtimes))
        if runtimes and verdict["failure"]:
            failures.append(verdict["failure"])
    for pair, a in report.get("agreement", {}).items():
        if a["parityKeyDiffer"] or a["recordsDiffer"] or a["compositionsDiffer"] or a["stepFactsDiffer"]:
            failures.append(f"{pair}: {a['parityKeyDiffer']} parity keys, {a['recordsDiffer']} K-line records, "
                            f"{a['compositionsDiffer']} composition records, {a['stepFactsDiffer']} steps' facts differ")
    report["failures"] = failures
    report["result"] = "pass" if not failures else "fail"
    args.out.write_text(json.dumps(report, indent=2) + "\n")

    for rid, r in report.get("runtimes", {}).items():
        print(f"  {rid:8} klines={r['klines']} {r['outcomes']} compositions={r['compositions']} "
              f"openAtReset={r['openAtReset']} openAtToggle={r['openAtToggle']}")
    if report.get("stimulus", {}).get("waitedFor"):
        print(f"  stimulus: waited for live sensor values to lapse: {report['stimulus']['waitedFor']}")
    for rid, checks in report.get("windows", {}).get("checks", {}).items():
        print(f"  {rid:8} windows: " + " ".join(f"{k}={'ok' if ok else 'FAIL'}" for k, ok in checks.items()))
    for pair, a in report.get("agreement", {}).items():
        print(f"  {pair}: parity keys {a['parityKeyDiffer']}, records {a['recordsDiffer']}, "
              f"compositions {a['compositionsDiffer']}, step facts {a['stepFactsDiffer']} differ")
        for d in a.get("firstRecords", []) + a.get("firstCompositions", []):
            print(f"    e.g. {d}")
    for f in failures:
        print(f"  FAIL {f}")
    for why in report["notEvaluated"]:
        print(f"  not evaluated: {why}")
    print(f"kline-boundaries: {report['result'].upper()}")
    return 0 if report["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
