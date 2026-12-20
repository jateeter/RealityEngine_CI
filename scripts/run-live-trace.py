#!/usr/bin/env python3
"""Local-lane live runtime-trace regression runner (RealityEngine_Machines#514).

Runs M4 `TraceExportTests` (`tests/contracts/runtime_trace_test.py`) and M5
`LiveTraceValidationTests` (`tests/contracts/dynamic_validation_test.py`)
against the live universe with the lane harness TLS trust
(`RE_TLS`, `RE_HARNESS_TLS_CA`, `RE_HARNESS_TLS_CERT`, `RE_HARNESS_TLS_KEY`):

1. Checks ROBOT availability (`ROBOT_BIN` or `robot` on PATH). When absent,
   records a structured skip JSON report and exits 3 (unavailable prerequisite)
   so the caller records a skip with that reason rather than passing.
2. Resets every voting RE+PE pair with `clearAudit=true` (RealityEngine_CI#1025)
   so prior stage traffic never contaminates the trace export.
3. Executes `TraceExportTests` and `LiveTraceValidationTests` and treats ANY
   skipped test, error, failure, or zero-test run as a hard stage failure (exit 1).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pathlib
import shutil
import sys
import unittest
import urllib.error
import urllib.request
from typing import Any

CI_DIR = pathlib.Path(__file__).resolve().parents[1]
LIB_DIR = CI_DIR / "scripts" / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

from reset_contract import reset_instances  # noqa: E402

SKIP_EXIT_CODE = 3


def _resolve_robot() -> str | None:
    env_bin = os.environ.get("ROBOT_BIN", "").strip()
    if env_bin:
        return env_bin if os.path.isfile(env_bin) and os.access(env_bin, os.X_OK) else None
    return shutil.which("robot")


def _install_tls() -> None:
    try:
        import re_tls

        re_tls.install_lane_opener()
    except Exception:
        pass


def _post_json(url: str, body: Any, timeout: float = 30.0) -> tuple[int, Any]:
    _install_tls()
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except ValueError:
            payload = {"raw": raw}
        return err.code, payload


def _load_module(name: str, path: pathlib.Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if not spec or not spec.loader:
        raise RuntimeError(f"cannot load test module from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_report(out: str | None, payload: dict[str, Any]) -> None:
    if not out:
        return
    path = pathlib.Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run live M4/M5 runtime-trace contract tests with zero-skip enforcement.")
    ap.add_argument("--machines-repo", required=True, help="Path to RealityEngine_Machines checkout")
    ap.add_argument("--registry", default=None, help="Path to registry.json for pre-run clearAudit reset")
    ap.add_argument("--registry-url", default=None, help="Override RE_REGISTRY_URL for the live trace tests")
    ap.add_argument("--no-reset", action="store_true", help="Skip pre-run clearAudit reset")
    ap.add_argument("--out", default=None, help="Optional JSON report path")
    args = ap.parse_args(argv)

    robot_bin = _resolve_robot()
    if not robot_bin:
        reason = "ROBOT not on PATH and ROBOT_BIN unset (reference_semantic_toolchain required)"
        _write_report(args.out, {"status": "skipped", "reason": reason})
        print(f"live-trace: SKIP — {reason}")
        return SKIP_EXIT_CODE

    if args.registry_url:
        os.environ["RE_REGISTRY_URL"] = args.registry_url
    os.environ.setdefault("REALITY_ENGINE_CI_DIR", str(CI_DIR))

    reset_failures: list[str] = []
    if not args.no_reset and args.registry:
        reg_path = pathlib.Path(args.registry)
        if not reg_path.is_file():
            reason = f"registry file not found: {reg_path}"
            _write_report(args.out, {"status": "failed", "reason": reason, "resetFailures": [reason]})
            print(f"live-trace: FAIL — {reason}", file=sys.stderr)
            return 1
        registry = json.loads(reg_path.read_text(encoding="utf-8"))
        instances = [
            inst
            for inst in registry.get("instances", [])
            if inst.get("re_url") and inst.get("pe_url")
            and inst.get("pe_participation") != "unsupported"
        ]
        if not instances:
            reason = "registry lists no RE+PE voting instances"
            _write_report(args.out, {"status": "failed", "reason": reason, "resetFailures": [reason]})
            print(f"live-trace: FAIL — {reason}", file=sys.stderr)
            return 1
        reset_failures = reset_instances(
            _post_json,
            instances,
            re_key="re_url",
            pe_key="pe_url",
            clear_audit=True,
        )
        if reset_failures:
            _write_report(args.out, {
                "status": "failed",
                "reason": "pre-run clearAudit reset failed",
                "resetFailures": reset_failures,
            })
            for f in reset_failures:
                print(f"live-trace: FAIL (reset) — {f}", file=sys.stderr)
            return 1

    machines_repo = pathlib.Path(args.machines_repo)
    rt_path = machines_repo / "tests" / "contracts" / "runtime_trace_test.py"
    dv_path = machines_repo / "tests" / "contracts" / "dynamic_validation_test.py"
    missing = [str(p) for p in (rt_path, dv_path) if not p.is_file()]
    if missing:
        reason = f"missing live trace test file(s): {', '.join(missing)}"
        _write_report(args.out, {"status": "failed", "reason": reason})
        print(f"live-trace: FAIL — {reason}", file=sys.stderr)
        return 1

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    rt_mod = _load_module("live_trace_runtime_trace_test", rt_path)
    dv_mod = _load_module("live_trace_dynamic_validation_test", dv_path)
    suite.addTests(loader.loadTestsFromTestCase(rt_mod.TraceExportTests))
    suite.addTests(loader.loadTestsFromTestCase(dv_mod.LiveTraceValidationTests))

    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2)
    result = runner.run(suite)

    skipped = [{"test": str(t), "reason": r} for t, r in result.skipped]
    failures = [{"test": str(t), "trace": tb} for t, tb in result.failures]
    errors = [{"test": str(t), "trace": tb} for t, tb in result.errors]

    passed = (
        result.testsRun > 0
        and len(failures) == 0
        and len(errors) == 0
        and len(skipped) == 0
    )
    report: dict[str, Any] = {
        "status": "passed" if passed else "failed",
        "robotBin": robot_bin,
        "registryUrl": os.environ.get("RE_REGISTRY_URL", ""),
        "testsRun": result.testsRun,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "resetFailures": reset_failures,
    }
    _write_report(args.out, report)

    if skipped:
        print(
            f"live-trace: FAIL — {len(skipped)} test(s) skipped (a skip in live-trace is a stage failure, Machines#514):",
            file=sys.stderr,
        )
        for item in skipped:
            print(f"  SKIPPED {item['test']}: {item['reason']}", file=sys.stderr)
        return 1
    if result.testsRun == 0:
        print("live-trace: FAIL — zero tests executed", file=sys.stderr)
        return 1
    if not passed:
        return 1
    print(f"live-trace: PASS ({result.testsRun} tests, 0 skipped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
