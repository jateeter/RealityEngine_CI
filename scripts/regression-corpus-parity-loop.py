#!/usr/bin/env python3
"""Incremental corpus parity: does the corpus stay equivalent across engines as it grows?

`regression-trajectory-parity.py` answers whether the C++, LSP and Scala
runtimes evolve identically under one seed sequence against whatever corpus
happens to be loaded. It says nothing about *which* corpus, and a stack that
agrees on twelve machines has not been shown to agree on 1328 — divergence that
only appears once a particular machine is present is exactly the defect a
single whole-corpus run cannot locate.

This stage adds one machine at a time and re-runs the trajectory comparison
after each, so the corpus grows through every state between one machine and the
whole thing and the first machine whose presence splits the runtimes is named.

Each iteration:

1. `POST {re}/api/engine/reset` and `POST {pe}/api/reset` on every runtime, so
   the histories about to be compared start empty. Engine reset clears the
   ISRE/OSRE histories *and* zeroes the step counter — without the latter,
   `stepNumber` means something different per runtime after the first reset
   (RealityEngine_CI#148) and every iteration after the first would report a
   spurious split.
2. `POST {re}/api/machines` with the corpus JSON verbatim, on every runtime.
3. `POST {pe}/api/sources/bootstrap-from-machines`, so the PE half of the pair
   sees the machine too.
4. Activate every interned test source, push, and compare ISRE/OSRE histories.

The stimulus is the corpus's own. Loading a machine interns its
`inputSequences` as a test source over the machine's own region, so at
iteration n the sequences of machines 1..n are all interned and activating them
applies the merged set — one push advances every machine's sequence a step at
once. Iteration 1 runs machine 1's sequences, iteration 2 runs machines 1 and 2
merged, and so on, which is both the stimulus the app actually uses and a
harder test than a synthetic seed: it exercises the machines against each other
in the shared space rather than one at a time in isolation.

The step count defaults to the longest interned sequence, so a machine added
late is walked right through its own pattern instead of being truncated by a
fixed count.

Three result classes are kept apart, per the CI verification posture. They fail
independently and conflating them has repeatedly turned one defect into a
misdiagnosis of another:

* **load parity** — did every runtime accept the machine, and does every
  runtime now report the same machine count?
* **trajectory parity** — do the ISRE/OSRE histories agree?
* **iteration health** — did the seed sequence apply without transport errors?

No engine is a baseline. Runtimes are grouped into agreement clusters and a
split is reported as the split it is, so a two-to-one disagreement never
silently anoints the majority (#138).

Machine identity is matched by corpus `name`, never by id. The corpus declares
no id; each runtime mints its own (`machine-1787…`, `machine-1U358SX…`), so any
check that reaches for an id reports divergence unconditionally (#145).
"""

from __future__ import annotations
import sys
from pathlib import Path

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from registry_url import registry_url  # noqa: E402
import numeric_agreement as NA  # noqa: E402  (#1139)
import step_ratio_gate as SRG  # noqa: E402  (#1167)


def load_trajectory_module() -> Any:
    """Import the trajectory-parity stage as a module.

    Its filename is hyphenated, so it cannot be imported by name. Reusing it
    rather than restating the comparison keeps one definition of what parity
    means — a second implementation would drift from it and the drift would
    read as an engine defect.
    """
    path = Path(__file__).with_name("regression-trajectory-parity.py")
    spec = importlib.util.spec_from_file_location("trajectory_parity", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot import trajectory parity stage from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TP = load_trajectory_module()


# ── corpus ────────────────────────────────────────────────────────────────────

def corpus_entries(machines_root: Path) -> list[str]:
    """Every machine JSON under machines/, as sorted machines/-relative paths.

    Sorted so a run is reproducible and `--start-index` means the same thing
    across invocations.
    """
    if not machines_root.is_dir():
        raise SystemExit(f"machine corpus directory not found: {machines_root}")
    return sorted(
        str(p.relative_to(machines_root))
        for p in machines_root.rglob("*.json")
    )


def read_machine(machines_root: Path, rel: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Corpus file -> (wrapper, machine). None if it is not a machine document."""
    try:
        wrapper = json.loads((machines_root / rel).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(wrapper, dict):
        return None
    machine = wrapper.get("machine")
    if not isinstance(machine, dict) or "version" not in wrapper:
        return None
    return wrapper, machine


def non_binary_reason(machine: dict[str, Any]) -> str | None:
    """What this machine's multi-valued alphabet is, or None if it is binary.

    A machine's `perceptualMapping.bitsPerElement` declares the width of an
    element, and so the alphabet its cells range over. One bit is a Boolean
    cell; more than one is a multi-valued cell, whatever values the machine
    happens to use today.

    That declaration is the discriminator, and it is trustworthy: across the
    1582-machine corpus (2026-12-26) no machine declaring `bitsPerElement: 1`
    carries a declared value outside {0, 1} anywhere in its elements or output
    vectors. 1286 machines declare 1, 295 declare 8, and 1 declares 4.

    Segregating on the declaration rather than on observed values is
    deliberate: a value-based rule would admit a wide machine and then be
    surprised the first time it emitted a 2 — which is exactly how
    FallDetection was reached at machine #691 after 691 apparently clean
    passes.

    The answer labels a machine; it does not decide whether it is tested. A
    multi-valued machine is loaded, driven and compared like any other. Every
    engine folds a machine's outputs over its declared output alphabet (the
    multi-valued fold over the chain {0..k}, RealityEngine_CPP#250 and its
    counterparts), so parity at the machine level is claimed for these machines
    too. Until 2027-01-01 this sweep set them aside on the grounds of
    RealityEngine_CI#158, when the fold was still Boolean; that left 296
    machines, every IFRS machine among them, with no corpus parity coverage.
    The label is kept on the record (`multiValued`) so a divergence on one of
    them can be read against its alphabet.

    The reason names what the machine's declared values show, because that is
    what decides whether it is wide only on paper. A value is read from every
    element's `value` and `threshold`, every output vector and every
    `inputSequences` event; the don't care `-1` is not a letter and is not
    counted. Three answers, most specific first:

    - `N declared value(s) above 1`: demonstrably multi-valued (FallDetection);
    - `N fractional declared value(s) in (0,1)`: a scalar or ternary alphabet
      (every IFRS machine's `{0, 0.5, 1}`, the [0,1] scalars of the monitor
      domains, the continuous watchdogs of GOV-R11);
    - `all declared values 0/1`: Boolean in use, wide only by declaration — the
      one class a corpus re-declaration to `bitsPerElement: 1` would admit.

    Until RealityEngine_Machines#603 this rule counted only values above 1 and
    reported the second class as the third, so 294 scalar and ternary machines
    read as Boolean-in-use. On the 2026-12-26 corpus the third class is empty.
    """
    bits = (machine.get("perceptualMapping") or {}).get("bitsPerElement")
    if not isinstance(bits, (int, float)) or bits <= 1:
        return None
    # Noted separately because it distinguishes a machine that merely *may* be
    # multi-valued from one that demonstrably *is*, which matters when picking
    # where to start on the mathematics.
    above = 0
    fractional = 0

    def see(value: Any) -> None:
        nonlocal above, fractional
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return
        if value > 1:
            above += 1
        elif 0 < value < 1:
            fractional += 1

    for sequence in machine.get("sequences") or []:
        for vector in (sequence.get("events") or []):
            for element in vector.get("elements") or []:
                see(element.get("value"))
                see(element.get("threshold"))
            for output in (vector.get("outputEvents") or []):
                for cell in output.get("vector") or []:
                    see(cell)
    for fixture in machine.get("inputSequences") or []:
        for event in (fixture.get("events") or []):
            if isinstance(event, list):
                for cell in event:
                    see(cell)
    if above:
        return f"bitsPerElement={int(bits)}, {above} declared value(s) above 1"
    if fractional:
        return f"bitsPerElement={int(bits)}, {fractional} fractional declared value(s) in (0,1)"
    return f"bitsPerElement={int(bits)}, all declared values 0/1"


def region_span(machine: dict[str, Any], side: str) -> tuple[int, int] | None:
    """(start, end) of a machine's input or output region, or None."""
    region = (machine.get("perceptualMapping") or {}).get(side)
    if not isinstance(region, dict):
        return None
    try:
        offset, length = int(region["offset"]), int(region["length"])
    except (KeyError, TypeError, ValueError):
        return None
    return (offset, offset + length) if length > 0 else None


def spans_overlap(a: tuple[int, int] | None, b: tuple[int, int] | None) -> bool:
    return bool(a and b and a[0] < b[1] and b[0] < a[1])


# Pairs whose feedback ring is deliberate. RSRingLatchStage A and B are a test
# machine: an RS bistable split across two stages so the minimal provable
# feedback ring can be exercised end to end. Their descriptions say so, but
# nothing in the corpus marks it machine-readably, so the exemption is named
# here rather than inferred.
INTENTIONAL_RINGS: set[frozenset[str]] = {
    frozenset({"RS Ring Latch Stage A", "RS Ring Latch Stage B"}),
}


def guardrail_violations(machine: dict[str, Any],
                         loaded: dict[str, tuple[Any, Any]]) -> list[str]:
    """Cycles where a machine's response overwrites the stimulus that caused it.

    A response must never land on the cells that initiated it: that closes a
    stimulation -> response -> stimulation loop which re-fires every step. It is
    explorable on purpose in digital-logic and not permitted otherwise.

    Reported as its own class. A loop is a corpus defect, and every runtime
    would chase it identically, so surfacing it as a trajectory divergence would
    name the wrong thing.

    Upstream output feeding a *different* machine's input is the integration
    mechanism and is not a violation — only the cycle back onto the initiator is.
    """
    name = machine.get("name") or ""
    mine_in, mine_out = region_span(machine, "input"), region_span(machine, "output")
    violations = []

    if spans_overlap(mine_in, mine_out):
        violations.append(
            f"{name}: output {mine_out} overlaps its own input {mine_in} — self-stimulating")

    for other_name, (other_in, other_out) in loaded.items():
        if other_name == name:
            continue
        if spans_overlap(mine_out, other_in) and spans_overlap(other_out, mine_in):
            if frozenset({name, other_name}) in INTENTIONAL_RINGS:
                continue
            violations.append(
                f"{name} out{mine_out} -> in{other_in} {other_name}, and "
                f"{other_name} out{other_out} -> in{mine_in} {name} — response "
                f"overwrites the stimulus that caused it")
    return violations


def input_region(machine: dict[str, Any]) -> dict[str, int] | None:
    region = (machine.get("perceptualMapping") or {}).get("input")
    if not isinstance(region, dict):
        return None
    try:
        offset, length = int(region["offset"]), int(region["length"])
    except (KeyError, TypeError, ValueError):
        return None
    return {"offset": offset, "length": length} if length > 0 else None


# ── engine operations ─────────────────────────────────────────────────────────

def reset_instances(instances: list[dict[str, Any]]) -> list[str]:
    """Clear RE engine state (and its histories) and PE push state.

    Delegated to the shared contract rather than restated. This loop already did
    both halves, correctly, while two other stages did only one — the asymmetry
    survived precisely because each stage carried its own copy (#211).
    """
    return TP.reset_instances(TP.post_json, instances)


def machine_names(instance: dict[str, Any]) -> tuple[list[str], str | None]:
    """Machine names currently loaded on one runtime, in the order presented.

    Names, not ids: the corpus declares names and every runtime mints its own
    ids, so names are the only cross-runtime handle (#145).
    """
    status, payload = TP.get_json(f"{instance['re']}/api/machines")
    if status != 200:
        return [], f"{instance['id']}: GET /api/machines returned {status}"
    machines = payload.get("machines")
    if not isinstance(machines, list):
        return [], f"{instance['id']}: /api/machines payload has no machines array"
    return [str(m.get("name")) for m in machines if isinstance(m, dict)], None


def space_width(instance: dict[str, Any]) -> int | None:
    """Width of this runtime's perceptual space, or None if it will not say.

    Read from `GET /api/config`, where the key is **`eventDimension`** on all
    three runtimes. This asked for `vectorDimension`, which none of them emits,
    so it returned None on every runtime and every capacity check built on it
    did nothing — including the one that would have caught the undersized space
    in RealityEngine_CI#422. `vectorDimension` is still accepted, second, in
    case a runtime ever adds it; a width that is absent under both names is
    None rather than 0, because 0 is a width and "would not say" is not.

    `GET /api/engine/stats` also carries a width but only on LSP — cpp returns
    `totalMachines`/`totalVectors`/`domainWorkerPool` and scala returns
    `sequenceStats`, so a capacity check written against stats silently does
    nothing on two engines of three. That is the same failure one endpoint over,
    which is why the key is named in a docstring rather than assumed.
    """
    status, payload = TP.get_json(f"{instance['re']}/api/config")
    if status != 200 or not isinstance(payload, dict):
        return None
    width = payload.get("eventDimension", payload.get("vectorDimension"))
    return int(width) if isinstance(width, (int, float)) else None


def clear_machines(instances: list[dict[str, Any]]) -> list[str]:
    """Remove every machine from every runtime (isolated mode only).

    Ids are fetched per runtime because each runtime minted its own.
    """
    failures = []
    for instance in instances:
        status, payload = TP.get_json(f"{instance['re']}/api/machines")
        if status != 200:
            failures.append(f"{instance['id']}: GET /api/machines returned {status}")
            continue
        for machine in payload.get("machines") or []:
            mid = machine.get("id") if isinstance(machine, dict) else None
            if not mid:
                continue
            status, _ = TP.delete_json(f"{instance['re']}/api/machines/{mid}")
            if status != 200:
                failures.append(f"{instance['id']}: DELETE /api/machines/{mid} returned {status}")
    return failures


def quarantine_machine(instances: list[dict[str, Any]], name: str) -> list[str]:
    """Unload one machine, by corpus name, from every runtime (--quarantine-failures).

    In cumulative mode a machine that broke parity stays loaded, so every
    iteration after it inherits the break and the sweep stops saying anything
    about the machines that follow. Removing it lets the walk continue against
    the corpus without it. Its interned test source goes with it: the PE source
    set is cleared and the next iteration's bootstrap rebuilds it from the
    machines still loaded.
    """
    failures = []
    for instance in instances:
        status, payload = TP.get_json(f"{instance['re']}/api/machines")
        if status != 200:
            failures.append(f"{instance['id']}: GET /api/machines returned {status}")
            continue
        for machine in payload.get("machines") or []:
            if not isinstance(machine, dict) or machine.get("name") != name:
                continue
            mid = machine.get("id")
            if not mid:
                continue
            status, _ = TP.delete_json(f"{instance['re']}/api/machines/{mid}")
            if status != 200:
                failures.append(f"{instance['id']}: DELETE /api/machines/{mid} returned {status}")
    failures.extend(clear_sources(instances))
    return failures


def unhealthy_endpoints(instances: list[dict[str, Any]]) -> list[str]:
    """RE/PE halves that no longer answer /api/health."""
    down = []
    for instance in instances:
        for half in ("re", "pe"):
            status, _ = TP.get_json(f"{instance[half]}/api/health")
            if status != 200:
                down.append(f"{instance['id']} {half.upper()} {instance[half]} (status {status})")
    return down


def load_machine(instances: list[dict[str, Any]], wrapper: dict[str, Any]) -> list[str]:
    failures = []
    for instance in instances:
        status, payload = TP.post_json(f"{instance['re']}/api/machines", wrapper)
        if status not in (200, 201):
            detail = payload.get("error") or payload.get("message") or ""
            failures.append(
                f"{instance['id']}: POST /api/machines returned {status}"
                + (f" ({detail})" if detail else "")
            )
    return failures


def patch_json(url: str, payload: Any, timeout: int = 20) -> tuple[int, Any]:
    """PATCH helper; the trajectory-parity module carries GET/POST/DELETE only."""
    from urllib import request
    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="PATCH",
        headers={"content-type": "application/json", "accept": "application/json"},
    )
    return TP.request_json(req, timeout)


def pe_sources(instance: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None]:
    status, payload = TP.get_json(f"{instance['pe']}/api/sources")
    if status != 200:
        return [], f"{instance['id']}: GET /api/sources returned {status}"
    sources = payload.get("sources")
    if not isinstance(sources, list):
        return [], f"{instance['id']}: /api/sources payload has no sources array"
    return [s for s in sources if isinstance(s, dict)], None


def source_signature(source: dict[str, Any]) -> tuple[Any, ...]:
    """What a source *is*, with the runtime-minted id stripped.

    Two PEs presenting the same source must compare equal even though they
    numbered it differently, so identity is (name, region, type, active) — the
    things that determine what the source contributes to a push.
    """
    region = source.get("region") or {}
    return (source.get("name"), region.get("offset"), region.get("length"),
            source.get("type"), bool(source.get("active")))


def clear_sources(instances: list[dict[str, Any]]) -> list[str]:
    """Remove every source from every PE.

    Trajectory parity compares what each engine *did* with what it was given.
    That only means anything if they were given the same thing: an active source
    on one PE and not another writes its own values into that engine's ISRE on
    every push, and the comparison then reports a difference in configuration as
    a difference in behaviour. Observed on this stack as cpp-1 carrying 25
    sources (9 active) against lsp-1's 1 (0 active) and scala-1's 18 (2 active),
    where cpp's active `localai/rag_corrective_cycle` at [52:60] put 0.5 into
    cell 52 and split cpp from its peers on every machine tested.
    """
    failures = []
    for instance in instances:
        sources, err = pe_sources(instance)
        if err:
            failures.append(err)
            continue
        for source in sources:
            sid = source.get("id")
            if not sid:
                continue
            status, _ = TP.delete_json(f"{instance['pe']}/api/sources/{sid}")
            if status != 200:
                failures.append(f"{instance['id']}: DELETE /api/sources/{sid} returned {status}")
    return failures


def set_test_sources_active(instance: dict[str, Any], active: bool) -> tuple[int, int, list[str]]:
    """Force every test source to `active`. Returns (changed, total, failures).

    Loading a machine interns its `inputSequences` as a test source over the
    machine's own region. Iteration n therefore has the sequences of machines
    1..n interned, and activating all of them applies the merged set: one push
    advances every machine's sequence by one step at once. That merged stimulus
    is the thing under test, so it is set explicitly rather than inherited from
    whatever state each runtime's reset happened to leave behind.

    `changed` is the drift each runtime needed corrected — see the reset
    semantics documented below.

    `POST /api/reset` leaves the three runtimes in three different states, so
    the source set cannot be equalised by resetting and must be stated:

        cpp    keeps its sources; reports them inactive (GET /api/sources
               re-syncs them from the RE machine list at activateOnLoad=false,
               masking the `s.active = true` its own reset performs)
        lsp    discards its sources entirely
        scala  keeps its sources and activates every one of them
               (PerceptionEngine.scala reset(): `if (!t.active) … active = true`)

    An active test source replays its machine's input vectors into its region on
    every push, so this difference feeds the engines different inputs and lands
    as a trajectory divergence — machine #2 of the corpus split scala from
    cpp+lsp at ISRE cell 40, which is machine #1's region, not its own.

    The count returned is the drift itself and is reported rather than silently
    corrected: a runtime needing a change here disagreed with its peers about
    what a reset means.
    """
    sources, err = pe_sources(instance)
    if err:
        return 0, 0, [err]
    failures, changed, total = [], 0, 0
    for source in sources:
        if source.get("type") != "test":
            continue
        total += 1
        if bool(source.get("active")) == active:
            continue
        sid = source.get("id")
        if not sid:
            continue
        status, _ = patch_json(f"{instance['pe']}/api/sources/{sid}", {"active": active})
        if status != 200:
            failures.append(f"{instance['id']}: PATCH /api/sources/{sid} returned {status}")
        else:
            changed += 1

    # Verify the write survived a read. cpp answers this PATCH 200 with the new
    # value echoed back and then reports the old one on the next GET: its
    # GET /api/sources runs sync_test_sources_from_reality(), which rebuilds
    # every test source at `sourceActivateOnLoad` and discards the change. A
    # caller has no way to tell from the response that nothing happened, so the
    # discrepancy is checked rather than assumed.
    after, err = pe_sources(instance)
    if not err:
        stuck = sum(1 for s in after
                    if s.get("type") == "test" and bool(s.get("active")) == active)
        if total and stuck != total:
            failures.append(
                f"{instance['id']}: PATCH active={active} did not persist — "
                f"{stuck}/{total} test sources hold the value after a re-read; "
                f"start the PE with PE_SOURCE_ACTIVATE_ON_LOAD={str(active).lower()}")
    return changed, total, failures


def queue_head(history: list[dict[str, Any]], cells: int = 8) -> dict[str, Any] | None:
    """The head of an Input State Event Vector queue, as a comparable summary.

    The full entry carries the whole sparse vector, which is too wide to sit in
    a per-iteration record for 1328 iterations; the head is summarised as its
    step number, width, how many cells are set, and the first few of them in
    index order. Truncation is reported (`nonZeroCount` vs the listed cells) so
    a summary is never mistaken for the whole entry.
    """
    if not history:
        return None
    entry = history[0]
    non_zero = entry.get("nonZero") or []
    ordered = sorted(non_zero, key=lambda c: int(c.get("index", 0)))
    return {
        "stepNumber": entry.get("stepNumber"),
        "length": entry.get("length"),
        "nonZeroCount": len(ordered),
        "cells": [[int(c["index"]), float(c["value"])] for c in ordered[:cells]],
    }


def longest_sequence(instances: list[dict[str, Any]]) -> int:
    """Longest interned test sequence across the runtimes.

    Taken as a max over runtimes rather than from one: if they disagree about
    how many vectors a machine interned, the sweep must still walk the longest
    of them so the disagreement shows up as divergence instead of going
    unexercised.
    """
    longest = 0
    for instance in instances:
        sources, _ = pe_sources(instance)
        for source in sources:
            if source.get("type") != "test":
                continue
            inputs = source.get("inputs")
            if isinstance(inputs, list):
                longest = max(longest, len(inputs))
    return longest


def _engine_reported_ms(payload: Any) -> dict[str, float]:
    """Numeric duration fields the push response reports about itself, if any.

    Runtimes differ in what they report, so this takes whatever `*ms*` /
    `*duration*` numbers sit at the top of the response or under `step`
    rather than naming one runtime's field.
    """
    found: dict[str, float] = {}
    if not isinstance(payload, dict):
        return found
    for prefix, block in (("", payload), ("step.", payload.get("step"))):
        if not isinstance(block, dict):
            continue
        for key, value in block.items():
            low = key.lower()
            if (isinstance(value, (int, float)) and not isinstance(value, bool)
                    and ("ms" in low or "duration" in low or "elapsed" in low)
                    and "timeout" not in low):
                found[prefix + key] = float(value)
    return found


def push(instance: dict[str, Any], steps: int, window_ms: int,
         breakdown: dict[str, Any] | None = None) -> list[str]:
    """Advance every active source `steps` times, reading each step at its
    completion point (RealityEngine_CI#375).

    No sensor writes: the interned test sources carry the stimulus and advance
    themselves one vector per push, so a push is the whole step.

    `breakdown`, when given, receives where the step loop spent its time on
    this runtime: `push` is POST PE /api/push (PE assembly over the active
    sources plus the RE step it drives), `pair` is the wait on
    GET RE /api/engine/steps/:n/pair for that step's completion point, and
    `engineReported` sums any duration the push response states about itself.
    """
    failures = []
    observer = TP.StepObserver(TP.get_json, instance["re"], window_ms)
    bd = breakdown if breakdown is not None else {}
    bd.update({"steps": 0, "push": 0.0, "pushMax": 0.0, "pair": 0.0, "pairMax": 0.0,
               "engineReported": {}})
    for index in range(steps):
        _p0 = time.perf_counter()
        status, payload = TP.post_json(f"{instance['pe']}/api/push", {"compact": True})
        _p1 = time.perf_counter()
        bd["push"] += _p1 - _p0
        bd["pushMax"] = max(bd["pushMax"], _p1 - _p0)
        for key, ms in _engine_reported_ms(payload).items():
            bd["engineReported"][key] = bd["engineReported"].get(key, 0.0) + ms
        if status != 200:
            failures.append(f"{instance['id']}: push {index} failed (status {status})")
            break
        try:
            observer.observe_push(payload)
        except (TP.StepNotResolved, TP.StepNotRetained, RuntimeError) as exc:
            failures.append(f"{instance['id']}: push {index}: {exc}")
            break
        finally:
            _p2 = time.perf_counter()
            bd["pair"] += _p2 - _p1
            bd["pairMax"] = max(bd["pairMax"], _p2 - _p1)
            bd["steps"] += 1
    for key in ("push", "pushMax", "pair", "pairMax"):
        bd[key] = round(bd[key], 4)
    bd["engineReported"] = {k: round(v, 2) for k, v in bd["engineReported"].items()}
    failures.extend(f"{instance['id']}: {v}" for v in observer.violations)
    return failures


def bootstrap_pe_sources(instances: list[dict[str, Any]]) -> list[str]:
    failures = []
    for instance in instances:
        status, _ = TP.post_json(f"{instance['pe']}/api/sources/bootstrap-from-machines", {})
        if status != 200:
            failures.append(
                f"{instance['id']}: POST /api/sources/bootstrap-from-machines returned {status}")
    return failures


# ── one iteration ─────────────────────────────────────────────────────────────

def run_iteration(instances: list[dict[str, Any]], machines_root: Path, rel: str,
                  index: int, args: argparse.Namespace,
                  loaded_regions: dict[str, tuple[Any, Any]] | None = None) -> dict[str, Any]:
    record: dict[str, Any] = {
        "index": index,
        "machineFile": rel,
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "loadParity": {"ok": None, "failures": []},
        "guardrail": {"ok": None, "failures": []},
        "nonBinary": None,
        "capacity": {"ok": None, "failures": [], "space": {}},
        "sourceParity": {"ok": None, "failures": [], "counts": {}},
        "trajectoryParity": {"ok": None, "trajectories": {}, "failures": []},
        "health": {"failures": []},
        # Wall-clock seconds per phase. A 1328-iteration sweep is long enough
        # that "it is slow" is not actionable — this says which phase.
        "timings": {},
        "status": "pass",
    }

    parsed = read_machine(machines_root, rel)
    if parsed is None:
        record["status"] = "skipped"
        record["skipReason"] = "not a versioned machine document"
        return record
    wrapper, machine = parsed
    record["machineName"] = machine.get("name")

    # A multi-valued machine is tested like any other; the label only says what
    # its alphabet is, so a divergence on it can be read against that.
    reason = non_binary_reason(machine)
    if reason is not None:
        record["multiValued"] = reason

    # Checked before the machine is loaded: a machine that closes a
    # response -> stimulus cycle with something already loaded is a corpus
    # defect, and running it would re-fire every step on every runtime.
    if loaded_regions is not None:
        record["guardrail"]["failures"] = guardrail_violations(machine, loaded_regions)
        record["guardrail"]["ok"] = not record["guardrail"]["failures"]
        if not record["guardrail"]["ok"]:
            record["status"] = "guardrail"
            return record

    region = input_region(machine)
    if region is None:
        record["status"] = "skipped"
        record["skipReason"] = "machine declares no perceptualMapping.input region"
        return record
    record["seedRegion"] = region

    # Registered only once the machine is going to be loaded. A machine the
    # guardrail refused, or one skipped above, never reaches the engines, and
    # checking later machines for cycles against it reports cycles with
    # something no runtime holds.
    if loaded_regions is not None:
        loaded_regions[machine.get("name") or rel] = (
            region_span(machine, "input"), region_span(machine, "output"))

    if args.mode == "isolated":
        record["health"]["failures"].extend(clear_machines(instances))

    # Reset before loading: the comparison that follows reads histories, and
    # they must contain this iteration's steps and nothing else.
    _t0 = time.time()
    record["health"]["failures"].extend(reset_instances(instances))
    record["timings"]["reset"] = round(time.time() - _t0, 2)

    _t0 = time.time()
    load_failures = load_machine(instances, wrapper)
    record["timings"]["ingestMachine"] = round(time.time() - _t0, 2)
    record["loadParity"]["failures"].extend(load_failures)

    # Machine-count parity is a contract result, separate from trajectory
    # agreement: runtimes can hold different corpora and still walk identical
    # histories for a machine they all have, and reporting that as one result
    # hides which of the two actually broke.
    counts: dict[str, int] = {}
    present: dict[str, bool] = {}
    for instance in instances:
        names, err = machine_names(instance)
        if err:
            record["loadParity"]["failures"].append(err)
            continue
        counts[instance["id"]] = len(names)
        present[instance["id"]] = machine.get("name") in names
    record["loadParity"]["machineCounts"] = counts
    record["loadParity"]["machinePresent"] = present

    # #1139: the instances agree or the iteration fails. The loop loads the
    # corpus a machine at a time, so the machine registry (the whole corpus)
    # holds no value for an iteration's count and the line says so.
    verdict = NA.judge("machine count", counts, [i["id"] for i in instances])
    if verdict["failure"]:
        record["loadParity"]["failures"].append(verdict["failure"])
    for name, ok in present.items():
        if not ok:
            record["loadParity"]["failures"].append(
                f"{name}: machine {machine.get('name')!r} absent from /api/machines after load")
    record["loadParity"]["ok"] = not record["loadParity"]["failures"]

    # Does the space this machine was just added to actually hold it?
    region_end = region["offset"] + region["length"]
    for instance in instances:
        width = space_width(instance)
        record["capacity"]["space"][instance["id"]] = width
        if width is not None and region_end > width:
            record["capacity"]["failures"].append(
                f"{instance['id']}: machine maps to [{region['offset']}:{region_end}] but the "
                f"perceptual space is {width} wide — raise VECTOR_DIMENSION; "
                f"this is a capacity limit, not a parity result")
    record["capacity"]["ok"] = not record["capacity"]["failures"]
    if not record["capacity"]["ok"]:
        # Seeding a region outside the space would compare noise. Report the
        # capacity limit and move on rather than manufacture a parity verdict.
        record["status"] = "capacity"
        return record

    # The PE half of loading the machine. Whether it produces the same source
    # set on every runtime is a contract result in its own right.
    _t0 = time.time()
    record["health"]["failures"].extend(bootstrap_pe_sources(instances))
    record["timings"]["bootstrapSources"] = round(time.time() - _t0, 2)

    # Activate every interned sequence: iteration n applies machines 1..n merged.
    # Set explicitly on all three so the stimulus is stated rather than inherited
    # from whatever each runtime's reset left behind.
    reactivated: dict[str, int] = {}
    interned: dict[str, int] = {}
    _t0 = time.time()
    for instance in instances:
        changed, total, failures = set_test_sources_active(instance, True)
        reactivated[instance["id"]] = changed
        interned[instance["id"]] = total
        record["health"]["failures"].extend(failures)
    record["timings"]["activateSources"] = round(time.time() - _t0, 2)
    record["sourceParity"]["reactivatedByReset"] = reactivated
    record["sourceParity"]["internedSequences"] = interned
    # A runtime that interns a different number of sources than its peers
    # disagreed with them about what loading a machine leaves behind. That is an
    # engine defect and is reported as one.
    #
    # Measured on `interned` — the sources each runtime holds — and not on
    # `reactivated`, the number it had to flip to get there. The two are easy to
    # confuse and only the first is a statement about loading:
    #
    #     interned    {cpp-1: 1340, lsp-1: 1340, scala-1: 1340}   agree
    #     reactivated {cpp-1: 1,    lsp-1: 1340, scala-1: 1}      differ
    #
    # That is one real observation. All three interned the same 1340 sources;
    # they differed in how many were still active when the loop looked, because
    # `POST /api/reset` deactivates them on lsp and does not on cpp or scala.
    # A reset-semantics difference (RealityEngine_CI#163), not a loading one —
    # and it is already reported as exactly that by the `resetSemanticsDrift`
    # note at the end of the run, whose wording has always been right:
    # "normalised before each comparison, but the runtimes disagree on what a
    # reset does".
    #
    # Failing here on the delta reported the same signal twice, described it
    # wrongly the second time, and halted the sweep at iteration 2 of 1316 under
    # --stop-on-fail — so nothing downstream of it could be measured at all
    # (RealityEngine_CI#253).
    #
    # The earlier reasoning still holds and is why this compares a state rather
    # than dropping the check: equalising state left by a previous run is test
    # hygiene, equalising a difference the engines themselves produce deletes the
    # result. A genuine disagreement about what loading interns still fails here,
    # and still halts.
    if len(set(interned.values())) > 1:
        shape = " | ".join("+".join(members) for members in TP.cluster(interned))
        record["sourceParity"]["failures"].append(
            f"runtimes disagree on how many sources loading a machine interns "
            f"{interned}: {shape}")

    signatures: dict[str, list[list[Any]]] = {}
    for instance in instances:
        sources, err = pe_sources(instance)
        if err:
            record["sourceParity"]["failures"].append(err)
            continue
        signatures[instance["id"]] = sorted(
            [list(source_signature(s)) for s in sources], key=repr)
    record["sourceParity"]["counts"] = {k: len(v) for k, v in signatures.items()}
    if len(signatures) >= 2 and len({repr(v) for v in signatures.values()}) > 1:
        shape = " | ".join("+".join(members)
                           for members in TP.cluster({k: v for k, v in signatures.items()}))
        record["sourceParity"]["failures"].append(
            f"PE source sets differ after bootstrap: {shape}")
    record["sourceParity"]["ok"] = not record["sourceParity"]["failures"]

    # Apply the merged stimulus. Enough pushes to walk the longest interned
    # sequence right through, so a machine added late is exercised to the end of
    # its own pattern rather than truncated by a fixed step count.
    _t0 = time.time()
    steps = args.steps if args.steps > 0 else max(longest_sequence(instances), 1)
    record["timings"]["longestSequenceProbe"] = round(time.time() - _t0, 2)
    record["steps"] = steps
    _t0 = time.time()
    record["stepBreakdown"] = {}
    for instance in instances:
        bd: dict[str, Any] = {}
        record["health"]["failures"].extend(push(instance, steps, args.step_window_ms, bd))
        record["stepBreakdown"][instance["id"]] = bd
    _elapsed = time.time() - _t0
    record["timings"]["stepCycle"] = round(_elapsed, 2)
    # Per step per runtime — the number that stays comparable as the step count
    # and the instance count change between runs.
    _denom = max(steps * len(instances), 1)
    record["timings"]["perStepPerRuntime"] = round(_elapsed / _denom, 4)

    _t0 = time.time()
    trajectory_failures: list[str] = []
    for kind in TP.TRAJECTORIES:
        histories: dict[str, list[dict[str, Any]]] = {}
        for instance in instances:
            history, err = TP.fetch_history(instance, kind)
            if err:
                trajectory_failures.append(err)
                continue
            histories[instance["id"]] = history

        entry: dict[str, Any] = {
            "lengths": {name: len(h) for name, h in histories.items()},
            # Head of the queue: the oldest entry each runtime still holds.
            # The histories are queues trimmed from the front, so the head is
            # where a runtime that stopped stepping, started late, or trimmed
            # differently shows up — and it is the entry a divergence at step 0
            # is reported against. Carried alongside the current state so a
            # record says both what the queue starts with and how long it is.
            "head": {name: queue_head(h) for name, h in histories.items()},
            "divergence": None,
        }
        if len(histories) < 2:
            trajectory_failures.append(
                f"{kind}-history: fewer than two runtimes answered; parity not demonstrated")
        elif not any(histories.values()):
            trajectory_failures.append(
                f"{kind}-history: empty on every runtime after {steps} pushes")
        else:
            divergence = TP.first_divergence(histories)
            entry["divergence"] = divergence
            if divergence:
                shape = " | ".join("+".join(members) for members in divergence["clusters"])
                where = f"step {divergence['step']}"
                if "cell" in divergence:
                    where += f" cell {divergence['cell']}"
                trajectory_failures.append(
                    f"{kind}-history diverges at {where} ({divergence['kind']}): {shape}")
        record["trajectoryParity"]["trajectories"][kind] = entry

    record["trajectoryParity"]["failures"] = trajectory_failures
    record["timings"]["trajectoryCompare"] = round(time.time() - _t0, 2)
    record["timings"]["total"] = round(sum(
        v for k, v in record["timings"].items() if k != "perStepPerRuntime"), 2)
    record["trajectoryParity"]["ok"] = not trajectory_failures

    if (not record["loadParity"]["ok"] or not record["trajectoryParity"]["ok"]
            or not record["sourceParity"]["ok"]):
        record["status"] = "fail"
    elif record["health"]["failures"]:
        record["status"] = "error"
    return record


# ── driver ────────────────────────────────────────────────────────────────────

def completed_indices(path: Path) -> set[int]:
    """Indices already recorded, for --resume.

    A `non-binary` row, written by runs before 2027-01-01, recorded a
    multi-valued machine that was set aside and never tested, so it is not
    complete: resuming such a run tests it now.
    """
    done: set[int] = set()
    if not path.exists():
        return done
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            if row.get("status") == "non-binary":
                continue
            done.add(int(row["index"]))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
            continue
    return done


def multi_valued_listing(path: Path) -> list[dict[str, Any]]:
    """Every tested multi-valued machine in the results file, latest verdict per index.

    Built from the accumulated results rather than one invocation, so a resumed
    run's listing agrees with its JSONL history.
    """
    latest: dict[int, dict[str, Any]] = {}
    if not path.exists():
        return []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
            index = int(row["index"])
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue
        if not isinstance(row, dict) or not row.get("multiValued"):
            continue
        latest[index] = {"index": index,
                         "machineFile": row.get("machineFile"),
                         "machineName": row.get("machineName"),
                         "alphabet": row["multiValued"],
                         "status": row.get("status")}
    return [latest[i] for i in sorted(latest)]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--registry", default=registry_url())
    parser.add_argument("--machines-root", type=Path, required=True,
                        help="RealityEngine_Machines/machines directory")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--run-id", default=time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
    parser.add_argument("--mode", choices=("cumulative", "isolated"), default="cumulative",
                        help="cumulative: corpus grows one machine per iteration (default). "
                             "isolated: every machine is removed before the next is loaded")
    parser.add_argument("--steps", type=int, default=0,
                        help="pushes per iteration; 0 (default) walks the longest interned "
                             "sequence right through")
    parser.add_argument("--step-window-ms", type=int, default=TP.DEFAULT_WINDOW_MS,
                        help="how long to wait for each step's (ISRE, OSRE) pair "
                             "(RealityEngine_CI#375)")
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--limit", type=int, default=0, help="0 runs the whole corpus")
    parser.add_argument("--skip", action="append", default=[],
                        help="corpus-relative path to skip; repeatable. Use for the machine the "
                             "universe already booted with")
    parser.add_argument("--multi-valued-only", action="store_true",
                        help="walk only the machines declaring bitsPerElement > 1")
    parser.add_argument("--resume", action="store_true",
                        help="append to an existing results file, skipping recorded indices")
    parser.add_argument("--stop-on-fail", action="store_true",
                        help="halt at the first machine that breaks parity")
    parser.add_argument("--keep-sources", action="store_true",
                        help="skip the run-start source quarantine. Diagnostic only: sources left "
                             "over from an earlier run are stimulus one runtime has and another "
                             "does not, and read as engine divergence")
    parser.add_argument("--step-ratio-ceiling", type=float, default=SRG.DEFAULT_CEILING,
                        help="fail the sweep when a runtime's per-step push time stays above this "
                             "multiple of the fastest runtime's (median over --step-ratio-window "
                             f"iterations); 0 turns the gate off (default {SRG.DEFAULT_CEILING})")
    parser.add_argument("--step-ratio-floor-ms", type=float, default=SRG.DEFAULT_FLOOR_MS,
                        help="ignore a runtime whose median per-step push time is at or below this "
                             f"many ms, however large its ratio (default {SRG.DEFAULT_FLOOR_MS:g})")
    parser.add_argument("--step-ratio-window", type=int, default=SRG.DEFAULT_WINDOW,
                        help=f"iterations the median is taken over (default {SRG.DEFAULT_WINDOW})")
    parser.add_argument("--quarantine-failures", action="store_true",
                        help="on a fail or error, append the machine and its record to "
                             "defects-queue.jsonl, unload it from every runtime, and continue, "
                             "so one break does not fail every iteration after it")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    results_path = args.out / "corpus-parity-loop.jsonl"
    summary_path = args.out / "corpus-parity-summary.json"
    defects_path = args.out / "defects-queue.jsonl"

    instances = TP.load_instances(args.registry)
    if len(instances) < 2:
        print(f"FAIL corpus parity needs at least two runtimes, found {len(instances)}",
              file=sys.stderr)
        return 1

    entries = corpus_entries(args.machines_root)
    skip = set(args.skip)
    already = completed_indices(results_path) if args.resume else set()
    if not args.resume:
        for stale in (results_path, defects_path):
            if stale.exists():
                stale.unlink()

    selected = [(i, rel) for i, rel in enumerate(entries)
                if i >= args.start_index and rel not in skip and i not in already]
    if args.multi_valued_only:
        def multi_valued(rel: str) -> bool:
            parsed = read_machine(args.machines_root, rel)
            return parsed is not None and non_binary_reason(parsed[1]) is not None
        selected = [(i, rel) for i, rel in selected if multi_valued(rel)]
    if args.limit > 0:
        selected = selected[:args.limit]

    print(f"Corpus parity loop — {len(instances)} runtimes: {', '.join(i['id'] for i in instances)}")
    print(f"  corpus     {args.machines_root} ({len(entries)} machines)")
    print(f"  selected   {len(selected)} iteration(s), mode={args.mode}")
    print(f"  results    {results_path}")

    # Once, before anything is measured: bring every PE to the same empty source
    # set. Whatever a previous run, a bootstrap, or a runtime's own start-up
    # left behind is otherwise an input one engine has and another does not.
    if not args.keep_sources:
        before = {}
        for instance in instances:
            sources, _ = pe_sources(instance)
            before[instance["id"]] = len(sources)
        if len(set(before.values())) > 1:
            print(f"  sources    clearing pre-existing PE sources "
                  f"({', '.join(f'{k}={v}' for k, v in sorted(before.items()))}) "
                  f"— unequal source sets would read as engine divergence")
        for failure in clear_sources(instances):
            print(f"             {failure}")
    print()

    tally = {"pass": 0, "fail": 0, "error": 0, "skipped": 0, "capacity": 0,
             "guardrail": 0}
    # Regions of every machine loaded so far, so a machine closing a
    # response -> stimulus cycle is caught as it is added.
    loaded_regions: dict[str, tuple] = {}
    reset_drift = {"iterations": 0, "byRuntime": {}}
    first_failure: dict[str, Any] | None = None
    quarantined: list[dict[str, Any]] = []
    halted_reason: str | None = None
    # A cost gate, not a vote: it never decides agreement, so measuring against
    # the fastest runtime is not a reference member (docs/QUORUM_CONTRACT.md).
    step_gate = SRG.StepRatioGate(args.step_ratio_ceiling, args.step_ratio_floor_ms,
                                  args.step_ratio_window)
    started = time.time()

    with results_path.open("a", encoding="utf-8") as sink:
        for position, (index, rel) in enumerate(selected, start=1):
            parsed = read_machine(args.machines_root, rel)
            label = (parsed[1].get("name") if parsed else None) or rel
            print(f"Machine #{index + 1}: {label}  [{position}/{len(selected)}] {rel}",
                  flush=True)
            loaded_before = len(loaded_regions)
            record = run_iteration(instances, args.machines_root, rel, index, args,
                                   loaded_regions)
            # Marked before the record is written, so the results file says
            # which machines left the corpus: corpus-parity-checkpoint.py
            # rebuilds the resident set from it, and a quarantined machine is
            # not resident after its own iteration.
            record["stepRatio"] = step_gate.observe(position, record)
            unload = (args.quarantine_failures and record["status"] in ("fail", "error")
                      and bool(record.get("machineName")))
            if unload:
                record["quarantined"] = True
            # Written and flushed per iteration: a 1328-machine run is long
            # enough that partial results must be readable while it is running.
            sink.write(json.dumps(record, sort_keys=True) + "\n")
            sink.flush()

            tally[record["status"]] = tally.get(record["status"], 0) + 1
            activated = record["sourceParity"].get("reactivatedByReset") or {}
            if len(set(activated.values())) > 1:
                reset_drift["iterations"] += 1
                for name, count in activated.items():
                    reset_drift["byRuntime"][name] = reset_drift["byRuntime"].get(name, 0) + count
            marker = {"pass": "PASS", "fail": "FAIL", "error": "ERR ",
                      "skipped": "SKIP", "capacity": "CAP ", "guardrail": "LOOP"}[record["status"]]
            mv = " (multi-valued)" if record.get("multiValued") else ""
            print(f"[{position}/{len(selected)}] {marker} {rel}{mv}")
            # Where the time went. A sweep this long needs the slow phase named
            # per iteration, not inferred from a total at the end.
            tm = record.get("timings") or {}
            if tm:
                ordered = ("reset", "ingestMachine", "bootstrapSources",
                           "activateSources", "longestSequenceProbe",
                           "stepCycle", "trajectoryCompare")
                parts = " ".join(f"{k}={tm[k]}s" for k in ordered if k in tm)
                print(f"          {tm.get('total', 0)}s total — {parts} "
                      f"[{record.get('steps', 0)} steps, "
                      f"{tm.get('perStepPerRuntime', 0)}s/step/runtime]")
                # Inside stepCycle, per runtime: PE push (assembly + RE step)
                # against the wait for the step's pair at its completion point.
                ratio = record["stepRatio"]["ratio"]
                for iid, bd in (record.get("stepBreakdown") or {}).items():
                    n = max(bd.get("steps", 0), 1)
                    eng = " ".join(f"{k}={v}ms" for k, v in bd.get("engineReported", {}).items())
                    x = f", {ratio[iid]:.1f}x fastest" if iid in ratio else ""
                    print(f"          step {iid}: push={bd['push']}s "
                          f"({bd['push'] / n * 1000:.0f}ms/step{x}, max {bd['pushMax'] * 1000:.0f}) "
                          f"pair={bd['pair']}s ({bd['pair'] / n * 1000:.0f}ms/step, "
                          f"max {bd['pairMax'] * 1000:.0f})" + (f" engine: {eng}" if eng else ""))
            for iid in record["stepRatio"]["breaching"]:
                print(f"          step-ratio: {iid} median over the last {step_gate.window} "
                      f"iterations is above {step_gate.ceiling:g}x the fastest runtime")
            for failures in (record["loadParity"]["failures"],
                             record["guardrail"]["failures"],
                             record["capacity"]["failures"],
                             record["sourceParity"]["failures"],
                             record["trajectoryParity"]["failures"],
                             record["health"]["failures"]):
                for item in failures:
                    print(f"          {item}")

            # On a break, print the head of each ISEV queue next to the current
            # depth. A divergence names one step and cell; the head says what
            # the queue those steps came out of actually starts with, which is
            # what separates "stepped to a different value" from "never
            # started" or "trimmed differently".
            if record["status"] == "fail":
                for kind, data in record["trajectoryParity"]["trajectories"].items():
                    for name in sorted(data.get("head") or {}):
                        head = data["head"][name]
                        depth = data["lengths"].get(name)
                        if head is None:
                            print(f"          {kind} {name}: queue empty (depth {depth})")
                        else:
                            cells = ", ".join(f"{i}={v:g}" for i, v in head["cells"])
                            more = ("+%d more" % (head["nonZeroCount"] - len(head["cells"]))
                                    if head["nonZeroCount"] > len(head["cells"]) else "")
                            print(f"          {kind} {name}: head step={head['stepNumber']} "
                                  f"depth={depth} set={head['nonZeroCount']} [{cells}{more}]")

            # Defects queue: every machine that did not come through, with what
            # was loaded around it, so each one can be picked up on its own.
            # Non-binary and skipped machines are set aside by design, not
            # defects, and stay in the summary only.
            if args.quarantine_failures and record["status"] in (
                    "fail", "error", "guardrail", "capacity"):
                defect = {
                    "index": index,
                    "machineFile": rel,
                    "machineName": record.get("machineName"),
                    "status": record["status"],
                    "corpusLoadedBefore": loaded_before,
                    "quarantinedBefore": [q["machineName"] for q in quarantined],
                    "record": record,
                    "machine": parsed[0] if parsed else None,
                }
                if unload:
                    defect["quarantineFailures"] = quarantine_machine(
                        instances, record["machineName"])
                    loaded_regions.pop(record["machineName"], None)
                    quarantined.append({"index": index, "machineName": record["machineName"]})
                    print(f"          quarantined {record['machineName']!r} — unloaded from "
                          f"every runtime, walk continues without it")
                    for item in defect["quarantineFailures"]:
                        print(f"          {item}")
                defect["engineDown"] = unhealthy_endpoints(instances)
                with defects_path.open("a", encoding="utf-8") as queue:
                    queue.write(json.dumps(defect, sort_keys=True) + "\n")
                if defect["engineDown"]:
                    halted_reason = "engine endpoint(s) down: " + "; ".join(defect["engineDown"])
                    print(f"\nHalting — {halted_reason}")
                    break

            if record["status"] == "fail" and first_failure is None:
                first_failure = {"index": index, "machineFile": rel,
                                 "machineName": record.get("machineName"),
                                 "loadParity": record["loadParity"]["failures"],
                                 "trajectoryParity": record["trajectoryParity"]["failures"]}
                if args.stop_on_fail:
                    print("\nHalting at first parity break (--stop-on-fail)")
                    break

    multi_valued = multi_valued_listing(results_path)
    summary = {
        "runId": args.run_id,
        "mode": args.mode,
        "instances": [i["id"] for i in instances],
        "corpusSize": len(entries),
        "iterationsRun": sum(tally.values()),
        "tally": tally,
        "firstFailure": first_failure,
        "resetSemanticsDrift": reset_drift,
        "multiValuedMachines": multi_valued,
        "quarantined": quarantined,
        "haltedReason": halted_reason,
        "defectsQueue": str(defects_path) if args.quarantine_failures else None,
        "stepRatioGate": step_gate.summary(),
        "elapsedSeconds": round(time.time() - started, 1),
        "results": str(results_path),
    }
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")

    print()
    listing = args.out / "multi-valued-machines.json"
    if not multi_valued and listing.exists():
        listing.unlink()
    if multi_valued:
        listing.write_text(json.dumps(multi_valued, indent=2, sort_keys=True), encoding="utf-8")
        mv_pass = sum(1 for m in multi_valued if m["status"] == "pass")
        print(f"\ntested {len(multi_valued)} multi-valued machine(s), {mv_pass} pass -> {listing}")
    print(f"pass {tally['pass']}  fail {tally['fail']}  error {tally['error']}  "
          f"capacity {tally['capacity']}  guardrail {tally['guardrail']}  "
          f"skipped {tally['skipped']}  "
          f"({summary['elapsedSeconds']}s)")
    print(summary_path)

    if reset_drift["iterations"]:
        # Surfaced once, with its scale, rather than once per iteration — and
        # this is now the *only* place it is reported. It used to also fail the
        # iteration as a source-parity defect, which described it wrongly and
        # halted the sweep; see the note beside the `interned` comparison
        # (RealityEngine_CI#253).
        print(f"\nreset-semantics drift on {reset_drift['iterations']} iteration(s): "
              f"test sources left active after POST /api/reset "
              f"{reset_drift['byRuntime']} — normalised before each comparison, but the "
              f"runtimes disagree on what a reset does (RealityEngine_CI#163)",
              file=sys.stderr)

    if tally["capacity"]:
        # Loud, and deliberately not a parity verdict: these machines were not
        # evaluated, so the run does not speak for them either way.
        print(f"\n{tally['capacity']} machine(s) map outside the perceptual space and were not "
              f"evaluated — re-run with a larger VECTOR_DIMENSION to cover them", file=sys.stderr)

    if first_failure:
        # The corpus is incremental, so everything after the first break is
        # downstream of it. Naming that machine is the finding.
        print(f"\nFAIL parity first breaks at #{first_failure['index']} "
              f"{first_failure['machineFile']}", file=sys.stderr)
        return 1
    if tally["error"]:
        print(f"\nFAIL {tally['error']} iteration(s) hit transport errors; parity not demonstrated",
              file=sys.stderr)
        return 1
    if tally["capacity"]:
        print(f"\nFAIL corpus not fully verified: {tally['pass']} machine(s) passed but "
              f"{tally['capacity']} were never evaluated", file=sys.stderr)
        return 1
    if step_gate.failed:
        # After every parity verdict, so a parity break is always what a failing
        # run reports first. Parity held; a runtime's cost did not (#1167).
        for iid, b in sorted(step_gate.breaches.items()):
            print(f"\nFAIL step cost: {iid} ran above {step_gate.ceiling:g}x the fastest runtime "
                  f"per step from iteration {b['firstPosition']} ({b['iterations']} iteration(s); "
                  f"worst median {b['worstMedianRatio']}x at {b['msPerStepAtWorst']} ms/step)",
                  file=sys.stderr)
        print(f"parity held: {tally['pass']} machine(s) verified across {len(instances)} runtimes",
              file=sys.stderr)
        return 3
    print(f"\nPASS corpus parity: {tally['pass']} machine(s) verified across "
          f"{len(instances)} runtimes")
    if step_gate.enabled:
        worst = step_gate.summary()["worstMedianRatio"]
        print(f"step cost within {step_gate.ceiling:g}x of the fastest runtime: "
              + ", ".join(f"{k} {v}x" for k, v in worst.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
