"""Per-runtime step-cost gate for the corpus parity sweep (RealityEngine_CI#1167).

The sweep pushes every runtime through the same steps, so their per-step push
times are directly comparable. A runtime whose time grows faster than the
others' as machines are added is a cost regression even while parity holds:
on run 20261224T143824Z Scala reached 3.1x and lsp 3.8x the fastest runtime,
and that was found by reading the log.

The gate compares each runtime's push time per step with the fastest
runtime's in the same iteration. A runtime breaches when, over the last
`window` iterations, both of these hold:

- the median of its ratio to the fastest is above `ceiling`;
- the median of its own time is above `floor_ms`.

Taking the median over a window keeps one slow iteration (a GC pause, a cold
JIT) from tripping it. The floor keeps small absolute differences from
tripping it: at a handful of machines a few milliseconds can be a large ratio
and mean nothing.

A ceiling of 0 turns the gate off.
"""
from __future__ import annotations

import statistics
from collections import deque
from typing import Any

DEFAULT_CEILING = 3.5
DEFAULT_FLOOR_MS = 50.0
DEFAULT_WINDOW = 5


def push_ms_per_step(record: dict[str, Any]) -> dict[str, float]:
    """Each runtime's PE push time per step, in ms, from an iteration record's
    stepBreakdown. Runtimes that took no steps are left out."""
    out: dict[str, float] = {}
    for runtime, bd in (record.get("stepBreakdown") or {}).items():
        steps = bd.get("steps") or 0
        if steps > 0 and isinstance(bd.get("push"), (int, float)):
            out[runtime] = 1000.0 * bd["push"] / steps
    return out


def ratios_to_fastest(ms: dict[str, float]) -> dict[str, float]:
    """Each runtime's time over the fastest runtime's. Empty when fewer than two
    runtimes report, or the fastest reports no time."""
    if len(ms) < 2:
        return {}
    fastest = min(ms.values())
    if fastest <= 0:
        return {}
    return {runtime: value / fastest for runtime, value in ms.items()}


class StepRatioGate:
    def __init__(self, ceiling: float = DEFAULT_CEILING, floor_ms: float = DEFAULT_FLOOR_MS,
                 window: int = DEFAULT_WINDOW) -> None:
        self.ceiling = ceiling
        self.floor_ms = floor_ms
        self.window = max(1, window)
        self._ratios: dict[str, deque[float]] = {}
        self._ms: dict[str, deque[float]] = {}
        self.breaches: dict[str, dict[str, Any]] = {}
        self.worst: dict[str, float] = {}

    @property
    def enabled(self) -> bool:
        return self.ceiling > 0

    def observe(self, position: int, record: dict[str, Any]) -> dict[str, Any]:
        """Take one iteration's record and return this iteration's reading:
        {"msPerStep", "ratio", "breaching"}. "breaching" lists the runtimes
        whose window currently breaches."""
        ms = push_ms_per_step(record)
        ratio = ratios_to_fastest(ms)
        breaching: list[str] = []
        for runtime, value in ratio.items():
            r = self._ratios.setdefault(runtime, deque(maxlen=self.window))
            m = self._ms.setdefault(runtime, deque(maxlen=self.window))
            r.append(value)
            m.append(ms[runtime])
            if len(r) < self.window:
                continue
            median_ratio = statistics.median(r)
            median_ms = statistics.median(m)
            self.worst[runtime] = max(self.worst.get(runtime, 0.0), median_ratio)
            if self.enabled and median_ratio > self.ceiling and median_ms > self.floor_ms:
                breaching.append(runtime)
                b = self.breaches.setdefault(runtime, {
                    "firstPosition": position, "iterations": 0,
                    "worstMedianRatio": 0.0, "msPerStepAtWorst": 0.0})
                b["iterations"] += 1
                if median_ratio > b["worstMedianRatio"]:
                    b["worstMedianRatio"] = round(median_ratio, 2)
                    b["msPerStepAtWorst"] = round(median_ms, 1)
        return {"msPerStep": {k: round(v, 1) for k, v in ms.items()},
                "ratio": {k: round(v, 2) for k, v in ratio.items()},
                "breaching": sorted(breaching)}

    @property
    def failed(self) -> bool:
        return self.enabled and bool(self.breaches)

    def summary(self) -> dict[str, Any]:
        return {
            "ceiling": self.ceiling,
            "floorMs": self.floor_ms,
            "window": self.window,
            "enabled": self.enabled,
            "verdict": ("off" if not self.enabled else "fail" if self.breaches else "pass"),
            "breaches": self.breaches,
            "worstMedianRatio": {k: round(v, 2) for k, v in sorted(self.worst.items())},
        }
