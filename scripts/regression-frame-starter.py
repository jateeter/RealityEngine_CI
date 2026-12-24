#!/usr/bin/env python3
"""Stage `frame-starter`: PEs start K-line frames in the document lifecycle,
N-of-N (RealityEngine_CI#972, option A C2; SURFACE_SPEC "Frame starter";
CONTINUATIONS_APPROVAL_CHAIN "Frames started by a Perception Engine").

No runtime is a reference (docs/QUORUM_CONTRACT.md). It needs the asset
storage stack (`startUniverse.sh --assets`), which writes the lifecycle's
address and the starter keys where every PE reads them. No K-line is framed
unless selected (`frameSelect`, owner 2026-12-04). With K-line capture on for
the stage, from each voter's reset:
  default    a self starter with no selection frames nothing over a drive;
  choose     --machines machines (default 2), the first by name whose K-lines
             every voter opened in that drive, become every PE's frameSelect;
  self       each PE starts with its instance's sole-use key: over --steps
             pushes the frames it opens, closes and resumes equal its RE's
             K-lines on the selected machines (opened, closed), with no
             starter errors; the lifecycle's throughput is reported;
  oracle     one voter's PE holds the shared key and the others delegate to
             it, resolved through the instance registry, all driven in
             lockstep: every delegated K-line is recorded as a concurrence,
             none as a divergence, nothing undelivered;
  refusals   a delegate without an oracle is 409, and an unknown role 400.
Across voters: the same counts. Every starter is set back to off, capture
restored and every voter reset when it ends.

Not evaluated: a sandbox replica's refusal (it has no PE, scripts/sandbox.py),
and C3's deadlines (the lifecycle's own tests).

Usage:
  regression-frame-starter.py --registry FILE --out REPORT [--steps N] [--machines N]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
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

from voting_set import QUORUM_NAME, VOTING_RUNTIMES as VOTERS  # noqa: E402  (QUORUM_CONTRACT.md section 1)
COUNTS = ("started", "resumed", "closed", "concurrences", "divergences", "undelivered", "errors")
NOT_EVALUATED = [
    "a sandbox replica's refusal: a replica runs no PE (scripts/sandbox.py)",
    "C3 deadlines and escalation: the lifecycle's own tests (localAssetStorageStack#45)",
]


def http(method: str, url: str, payload: Any = None, timeout: int = 120,
         extra_headers: dict[str, str] | None = None) -> tuple[int, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"content-type": "application/json", "accept": "application/json"}
    if extra_headers:
        headers.update(extra_headers)
    req = request.Request(url, data=data, method=method, headers=headers)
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


def post(url: str, body: Any = None) -> tuple[int, Any]:
    return http("POST", url, body or {})


class Voter:
    def __init__(self, instance: dict):
        self.id = instance.get("id", instance["runtime"])
        self.uuid = instance.get("instance_uuid", "")
        self.re = instance["re_url"].rstrip("/")
        self.pe = (instance.get("pe_url") or "").rstrip("/")
        self.failures: list[str] = []
        self.capture_was: Any = None

    def check(self, ok: bool, what: str) -> bool:
        if not ok:
            self.failures.append(f"{self.id}: {what}")
        return ok

    def select(self, entries: list[dict]) -> tuple[int, Any]:
        return http("PATCH", f"{self.pe}/api/config", {"frameSelect": entries})

    def machine_klines(self, machine: str) -> dict:
        """The RE's K-lines on one machine: closed (from stats byMachine) and open now."""
        status, body = http("GET", f"{self.re}/api/klines/stats")
        raw = ((body.get("byMachine") or {}).get(machine) or {}) if status == 200 and isinstance(body, dict) else {}
        closed = sum(raw.values()) if isinstance(raw, dict) else int(raw)
        completed = raw.get("completed", 0) if isinstance(raw, dict) else 0
        status, opened = http("GET", f"{self.re}/api/klines/open")
        open_ = [k for k in (opened.get("open", []) if isinstance(opened, dict) else []) if k.get("focal", {}).get("machine") == machine]
        return {"closed": closed, "open": len(open_), "completed": completed}

    def by_machine(self) -> dict:
        """K-lines per machine: the store's closed counts plus those open now."""
        status, body = http("GET", f"{self.re}/api/klines/stats")
        # byMachine is {<name>: {<outcome>: n}} (SURFACE_SPEC "Routes").
        raw = (body.get("byMachine") or {}) if status == 200 and isinstance(body, dict) else {}
        out = {m: sum(v.values()) if isinstance(v, dict) else int(v) for m, v in raw.items()}
        status, opened = http("GET", f"{self.re}/api/klines/open")
        for k in opened.get("open", []) if isinstance(opened, dict) else []:
            m = k.get("focal", {}).get("machine")
            if m:
                out[m] = out.get(m, 0) + 1
        return out

    def role(self, role: str, oracle: str | None = None) -> tuple[int, Any]:
        body: dict[str, Any] = {"frameStarter": role}
        if oracle:
            body["frameOracle"] = oracle
        return http("PATCH", f"{self.pe}/api/config", body)

    def started(self) -> dict:
        status, body = http("GET", f"{self.pe}/api/frames/started")
        return body if status == 200 and isinstance(body, dict) else {}

    def settled(self, limit_s: float = 1800) -> dict:
        """The starter's counts once its queue has drained (`queued` 0: no step
        waiting or in progress). The starter works off the push path, and
        against real pods a single firing or close can take seconds, so quiet
        counters are not evidence of a drained queue (run 20261205T234153Z)."""
        deadline = time.time() + limit_s
        while time.time() < deadline:
            body = self.started()
            if body.get("queued") == 0:
                return {k: body.get(k) for k in COUNTS}
            time.sleep(1)
        self.check(False, f"the starter's queue did not drain within {limit_s:.0f}s")
        return {k: self.started().get(k) for k in COUNTS}

    def klines(self) -> dict:
        status, body = http("GET", f"{self.re}/api/klines/stats")
        out = body.get("byOutcome", {}) if status == 200 and isinstance(body, dict) else {}
        status, opened = http("GET", f"{self.re}/api/klines/open")
        n_open = len(opened.get("open", [])) if status == 200 and isinstance(opened, dict) else 0
        return {"closed": sum(out.values()), "completed": out.get("completed", 0), "open": n_open}

    def live_sensor_expiry(self) -> tuple[float, list[str]]:
        """The latest wall-clock ms at which a sensor value this PE holds lapses
        (as regression-kline-boundaries.py)."""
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

    def push(self) -> None:
        status, _ = post(f"{self.pe}/api/push", {"compact": True})
        self.check(status == 200, f"push -> {status}")

    def capture(self, on: bool) -> None:
        if self.capture_was is None:
            _, body = http("GET", f"{self.re}/api/engine/config")
            controls = body.get("controls", []) if isinstance(body, dict) else []
            self.capture_was = next((c.get("value") for c in controls if c.get("name") == "klineCapture"), False)
        status, body = http("PUT", f"{self.re}/api/engine/config/klineCapture", {"value": on})
        self.check(status == 200, f"PUT klineCapture {on} -> {status} {str(body)[:120]}")

    def restore(self) -> None:
        self.role("off")
        self.select([])
        if self.capture_was is not None:
            http("PUT", f"{self.re}/api/engine/config/klineCapture", {"value": bool(self.capture_was)})
        reset_pair(post, self.re, self.pe, self.id)


def quiesce(vs: list[Voter], limit_s: float = 120) -> None:
    """Wait until no PE holds a live sensor value, so every voter is driven
    alike (as regression-kline-boundaries.py: a value an earlier stage wrote
    would lapse at a different step on each voter)."""
    deadline = time.time() + limit_s
    while True:
        live = {v.id: v.live_sensor_expiry() for v in vs}
        latest = max(t for t, _ in live.values())
        if latest == 0.0:
            return
        if latest / 1000 > deadline:
            for v in vs:
                v.check(not live[v.id][1], f"stimulus: sensor value(s) {live[v.id][1]} stay live past {limit_s:g}s")
            return
        time.sleep(min(5.0, max(0.25, latest / 1000 - time.time() + 0.25)))


def delta(after: dict, before: dict) -> dict:
    return {k: (after.get(k) or 0) - (before.get(k) or 0) for k in after}


def default_and_choose(vs: list[Voter], steps: int, count: int, report: dict) -> list[dict]:
    """No selection frames nothing; then the machines to select: the first
    `count` by name whose K-lines every voter opened in that drive."""
    quiesce(vs)
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(post, v.re, v.pe, v.id))
        v.capture(True)
        v.select([])
        status, body = v.role("self")
        v.check(status == 200, f"frameStarter self -> {status} {str(body)[:200]}")
    before = {v.id: v.settled() for v in vs}
    counted = {v.id: v.by_machine() for v in vs}
    for _ in range(steps):
        for v in vs:
            v.push()
    seen = None
    for v in vs:
        d = delta(v.settled(), before[v.id])
        v.check(d.get("started") == 0, f"no selection, yet {d.get('started')} frame(s) started")
        after = v.by_machine()
        names = {m for m, n in after.items() if n > counted[v.id].get(m, 0)}  # opened in this drive
        seen = names if seen is None else seen & names
        v.role("off")
    chosen = sorted(seen or [], key=lambda n: n.encode())[:count]
    report["default"] = {"framedWithoutSelection": 0, "candidates": len(seen or []), "chosen": chosen}
    if not chosen:
        vs[0].check(False, "no machine opened K-lines on every voter: nothing to select")
    return [{"machine": m} for m in chosen]


def next_step_offset(secrets: Path, all_vs: list[Voter]) -> int:
    """Compute a warmup step count past any step already recorded in lifecycle kline frames
    or PE started history so repeated frame-starter runs do not collide on re-frame-key/1."""
    url_file = secrets / "lifecycle-starter.url"
    tok_file = secrets / "lifecycle-starter-shared.token"
    seen_steps: list[int] = []
    if url_file.exists() and tok_file.exists():
        url = url_file.read_text(encoding="utf-8").strip().rstrip("/")
        token = tok_file.read_text(encoding="utf-8").strip()
        auth = {"authorization": f"Bearer {token}"}
        st, body = http("GET", f"{url}/frames", extra_headers=auth)
        if st == 200 and isinstance(body, dict):
            kframes = [f for f in body.get("frames", [])
                       if isinstance(f, dict) and (f.get("case") or {}).get("delimiter") == "kline"]
            kframes.sort(key=lambda f: str(f.get("createdAt") or ""))
            for f in kframes[-10:]:
                fid = f.get("frameId")
                if not fid:
                    continue
                fst, fbody = http("GET", f"{url}/frames/{parse.quote(str(fid), safe='')}", extra_headers=auth)
                if fst == 200 and isinstance(fbody, dict):
                    ostep = ((fbody.get("kline") or {}).get("open") or {}).get("step")
                    if isinstance(ostep, int):
                        seen_steps.append(ostep)
                    cstep = ((fbody.get("close") or {}).get("step"))
                    if isinstance(cstep, int):
                        seen_steps.append(cstep)
    for v in all_vs:
        for e in (v.started().get("last") or []):
            if isinstance(e, dict) and isinstance(e.get("step"), int):
                seen_steps.append(e["step"])
    return (max(seen_steps) + 2) if seen_steps else 0


def advance_warmup(vs: list[Voter], selection: list[dict], warmup: int) -> None:
    """Advance RE steps past prior frame steps with starter off, then flush open selected K-lines."""
    if warmup <= 0:
        return
    for _ in range(warmup):
        for v in vs:
            v.push()
    for _ in range(4):
        if not any(v.machine_klines(e["machine"])["open"] > 0 for v in vs for e in selection):
            break
        for v in vs:
            v.push()


def self_leg(vs: list[Voter], steps: int, selection: list[dict], report: dict, warmup: int = 0) -> None:
    per: dict[str, dict] = {}
    quiesce(vs)
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(post, v.re, v.pe, v.id))
        v.capture(True)
        v.role("off")
        v.select([])
    advance_warmup(vs, selection, warmup)
    for v in vs:
        status, body = v.select(selection)
        v.check(status == 200, f"frameSelect -> {status} {str(body)[:200]}")
        status, body = v.role("self")
        if not v.check(status == 200 and isinstance(body, dict) and body.get("frameStarter") == "self",
                       f"frameStarter self -> {status} {str(body)[:200]}"):
            continue
    s0 = {v.id: v.settled() for v in vs}
    k0 = {v.id: {e["machine"]: v.machine_klines(e["machine"]) for e in selection} for v in vs}
    t0 = time.time()
    for _ in range(steps):
        for v in vs:
            v.push()
    s1 = {v.id: v.settled() for v in vs}
    elapsed = max(0.001, time.time() - t0)
    ops = 0
    for v in vs:
        k1 = {e["machine"]: v.machine_klines(e["machine"]) for e in selection}
        ds = delta(s1[v.id], s0[v.id])
        closed = sum(k1[m]["closed"] - k0[v.id][m]["closed"] for m in k1)
        opened = closed + sum(k1[m]["open"] - k0[v.id][m]["open"] for m in k1)
        dk = {"opened": opened, "closed": closed}
        per[v.id] = {"starter": ds, "klines": dk}
        ops += (ds.get("started") or 0) + (ds.get("closed") or 0) + 2 * (ds.get("resumed") or 0)
        v.check(ds.get("errors") == 0, f"{ds.get('errors')} starter error(s)")
        v.check(ds.get("started") == opened, f"started {ds.get('started')} frames for {opened} opened K-lines on the selection")
        v.check(ds.get("closed") == closed, f"closed {ds.get('closed')} frames for {closed} closed K-lines on the selection")
        v.role("off")
    report["self"] = per
    # Opens, closes, and a firing plus a resume per resumed frame, over the
    # drive and the drain: what the lifecycle sustained, with real pods.
    report["lifecycleThroughput"] = {"operations": ops, "seconds": round(elapsed, 1),
                                     "perSecond": round(ops / elapsed, 2) if elapsed else None}
    # #1139: each counter is held to agreement across the voters; the machine
    # registry holds no value for a starter counter, and the line says so.
    ids = [v.id for v in vs]
    for half in ("starter", "klines"):
        for field in sorted({f for p in per.values() for f in (p.get(half) or {})}):
            verdict = NA.judge(f"self {half}.{field}",
                               {i: (per[i].get(half) or {}).get(field) for i in per}, ids)
            if verdict["failure"]:
                vs[0].failures.append(verdict["failure"])


def oracle_leg(vs: list[Voter], steps: int, selection: list[dict], report: dict, warmup: int = 0) -> None:
    oracle, delegates = vs[0], vs[1:]
    quiesce(vs)
    for v in vs:
        v.failures.extend(f"{v.id}: {p}" for p in reset_pair(post, v.re, v.pe, v.id))
        v.capture(True)
        v.role("off")
        v.select([])
    advance_warmup(vs, selection, warmup)
    for v in vs:
        v.select(selection)
    status, body = oracle.role("oracle")
    if not oracle.check(status == 200, f"frameStarter oracle -> {status} {str(body)[:200]}"):
        return
    for d in delegates:
        status, body = d.role("delegate", oracle.id)
        d.check(status == 200, f"frameStarter delegate of {oracle.id} -> {status} {str(body)[:200]}")
    before = {v.id: v.settled() for v in vs}
    for _ in range(steps):
        for v in vs:
            v.push()
    d_dl = {d.id: delta(d.settled(), before[d.id]) for d in delegates}
    d_or = delta(oracle.settled(), before[oracle.id])
    report["oracle"] = {"oracle": oracle.id, "oracleCounts": d_or, "delegates": d_dl}
    oracle.check(d_or.get("errors") == 0, f"{d_or.get('errors')} oracle error(s)")
    oracle.check(d_or.get("divergences") == 0, f"{d_or.get('divergences')} divergence(s)")
    oracle.check(d_or.get("concurrences") == len(delegates) * (d_or.get("started") or 0),
                 f"{d_or.get('concurrences')} concurrences for {d_or.get('started')} frames x {len(delegates)} delegates")
    for d in delegates:
        d.check(d_dl[d.id].get("undelivered") == 0, f"{d_dl[d.id].get('undelivered')} request(s) undelivered")
        d.check(d_dl[d.id].get("started") == 0, "a delegate started frames of its own")
    for v in vs:
        v.role("off")
        v.select([])


def refusals(vs: list[Voter], report: dict) -> None:
    out = {}
    for v in vs:
        a, _ = v.role("delegate")
        b, _ = v.role("on")
        c, _ = v.select([{"sequence": "x"}])
        out[v.id] = [a, b, c]
        v.check(c == 400, f"a malformed frameSelect -> {c}, not 400")
        v.check(a == 409, f"a delegate without an oracle -> {a}, not 409")
        v.check(b == 400, f"an unknown role -> {b}, not 400")
        v.check(v.started().get("role") == "off", "a refusal changed the role")
    report["refusals"] = out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--registry", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--machines", type=int, default=2, help="how many machines the self and oracle legs frame")
    args = ap.parse_args()
    doc = json.loads(args.registry.read_text(encoding="utf-8"))
    by_runtime: dict[str, dict] = {}
    for i in voters(doc.get("instances", [])):
        if i.get("runtime") in VOTERS and i["runtime"] not in by_runtime and i.get("re_url") and i.get("pe_url"):
            by_runtime[i["runtime"]] = i
    missing = [rt for rt in VOTERS if rt not in by_runtime]
    report: dict[str, Any] = {"stage": "frame-starter", "issue": "RealityEngine_CI#972", "notEvaluated": NOT_EVALUATED}
    args.out.parent.mkdir(parents=True, exist_ok=True)

    def skip(reason: str) -> int:
        report.update(result="not-applicable", reason=reason)
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        print(f"frame-starter: SKIP {reason}")
        return 0

    if missing:
        return skip(f"{QUORUM_NAME} needs {', '.join(VOTERS)}; this deployment lacks {', '.join(missing)}")
    secrets = Path(os.environ.get("RE_SECRETS_DIR") or Path.home() / ".reality-engine" / "secrets") / "RealityEngine_CI"
    if not (secrets / "lifecycle-starter.url").exists() or not (secrets / "lifecycle-starter-shared.token").exists():
        return skip(f"no lifecycle address or shared starter key in {secrets}: the universe was started without --assets")
    extra = [i for i in voters(doc.get("instances", []))
             if i.get("runtime") not in VOTERS and i.get("re_url") and i.get("pe_url")]
    all_vs = [Voter(by_runtime[rt]) for rt in VOTERS] + [Voter(i) for i in extra]
    self_vs = [v for v in all_vs if v.uuid and (secrets / f"lifecycle-starter-{v.uuid}.token").exists()]
    if not self_vs:
        # The shared key can outlive the universe that wrote it (a native run
        # before a containerized one); the per-instance keys are named by the
        # instance UUID, so they say whether this deployment was provisioned.
        # A release install writes none yet.
        return skip(f"no voter has a frame-starter key (lifecycle-starter-<uuid>.token) in {secrets}: "
                    "this deployment did not provision the PEs' frame starters")
    if any(v.started().get("role") is None for v in all_vs):
        return skip("a voter's PE does not serve GET /api/frames/started")
    try:
        refusals(all_vs, report)
        selection = default_and_choose(self_vs, args.steps, args.machines, report)
        if selection:
            warmup = next_step_offset(secrets, all_vs)
            report["warmupSteps"] = warmup
            self_leg(self_vs, args.steps, selection, report, warmup=warmup)
            oracle_leg(all_vs, args.steps, selection, report, warmup=next_step_offset(secrets, all_vs))
    finally:
        for v in all_vs:
            v.restore()
    failures = [f for v in all_vs for f in v.failures]
    report["failures"] = failures
    report["result"] = "pass" if not failures else "fail"
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(f"frame-starter: {report['result'].upper()} ({len(failures)} failure(s))")
    print(f"  default: {json.dumps(report.get('default', {}), sort_keys=True)[:400]}")
    print(f"  self: {json.dumps(report.get('self', {}), sort_keys=True)[:600]}")
    print(f"  lifecycle: {json.dumps(report.get('lifecycleThroughput', {}), sort_keys=True)}")
    print(f"  oracle: {json.dumps(report.get('oracle', {}), sort_keys=True)[:600]}")
    for f in failures[:20]:
        print(f"  {f}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
