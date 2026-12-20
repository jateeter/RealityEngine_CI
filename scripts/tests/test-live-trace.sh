#!/usr/bin/env bash
# Unit tests for scripts/run-live-trace.py (RealityEngine_Machines#514).
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

python3 - "$CI_DIR" <<'PYEOF'
import json
import os
import pathlib
import stat
import subprocess
import sys
import tempfile

ci_dir = pathlib.Path(sys.argv[1])
runner = ci_dir / "scripts" / "run-live-trace.py"


def make_fake_robot(directory: pathlib.Path) -> pathlib.Path:
    bin_path = directory / "robot"
    bin_path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    bin_path.chmod(bin_path.stat().st_mode | stat.S_IXUSR)
    return bin_path


def write_contract_stubs(root: pathlib.Path, rt_body: str, dv_body: str) -> None:
    contracts = root / "tests" / "contracts"
    contracts.mkdir(parents=True, exist_ok=True)
    (contracts / "runtime_trace_test.py").write_text(rt_body, encoding="utf-8")
    (contracts / "dynamic_validation_test.py").write_text(dv_body, encoding="utf-8")


passed = 0
with tempfile.TemporaryDirectory() as tmp:
    tmp_path = pathlib.Path(tmp)
    fake_robot = make_fake_robot(tmp_path)

    # Case 1: Missing ROBOT exits 3 and writes a skipped report with reason.
    repo1 = tmp_path / "repo1"
    write_contract_stubs(
        repo1,
        "import unittest\nclass TraceExportTests(unittest.TestCase):\n    def test_ok(self): pass\n",
        "import unittest\nclass LiveTraceValidationTests(unittest.TestCase):\n    def test_ok(self): pass\n",
    )
    out1 = tmp_path / "out1.json"
    env_no_robot = {k: v for k, v in os.environ.items() if k != "ROBOT_BIN"}
    env_no_robot["PATH"] = "/nonexistent-empty-bin"
    proc = subprocess.run(
        [sys.executable, str(runner), "--machines-repo", str(repo1), "--no-reset", "--out", str(out1)],
        env=env_no_robot, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 3, f"expected rc=3 without ROBOT, got {proc.returncode}\n{proc.stdout}\n{proc.stderr}"
    rep1 = json.loads(out1.read_text(encoding="utf-8"))
    assert rep1["status"] == "skipped" and "ROBOT" in rep1["reason"], rep1
    passed += 1
    print("  PASS: missing ROBOT exits 3 with structured skip report")

    # Case 2: Both TraceExportTests and LiveTraceValidationTests pass with 0 skips.
    out2 = tmp_path / "out2.json"
    env_with_robot = dict(os.environ, ROBOT_BIN=str(fake_robot))
    proc = subprocess.run(
        [sys.executable, str(runner), "--machines-repo", str(repo1), "--no-reset", "--out", str(out2)],
        env=env_with_robot, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, f"expected pass, got {proc.returncode}\n{proc.stdout}\n{proc.stderr}"
    rep2 = json.loads(out2.read_text(encoding="utf-8"))
    assert rep2["status"] == "passed" and rep2["testsRun"] == 2 and rep2["skipped"] == [], rep2
    passed += 1
    print("  PASS: passing TraceExportTests + LiveTraceValidationTests exits 0")

    # Case 3: Any skipped test (e.g. TLS probe skip) fails the stage (exit 1).
    repo3 = tmp_path / "repo3"
    write_contract_stubs(
        repo3,
        "import unittest\nclass TraceExportTests(unittest.TestCase):\n"
        "    @classmethod\n    def setUpClass(cls): raise unittest.SkipTest('no instance registry')\n"
        "    def test_ok(self): pass\n",
        "import unittest\nclass LiveTraceValidationTests(unittest.TestCase):\n    def test_ok(self): pass\n",
    )
    out3 = tmp_path / "out3.json"
    proc = subprocess.run(
        [sys.executable, str(runner), "--machines-repo", str(repo3), "--no-reset", "--out", str(out3)],
        env=env_with_robot, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 1, f"expected rc=1 on skipped test, got {proc.returncode}"
    rep3 = json.loads(out3.read_text(encoding="utf-8"))
    assert rep3["status"] == "failed" and len(rep3["skipped"]) == 1, rep3
    passed += 1
    print("  PASS: skipped test in TraceExportTests fails the stage (exit 1)")

    # Case 4: A TLS or trace assertion failure fails the stage (exit 1).
    repo4 = tmp_path / "repo4"
    write_contract_stubs(
        repo4,
        "import unittest\nclass TraceExportTests(unittest.TestCase):\n    def test_ok(self): pass\n",
        "import unittest\nclass LiveTraceValidationTests(unittest.TestCase):\n"
        "    def test_tls_fail(self): raise AssertionError('TLS verify failed')\n",
    )
    out4 = tmp_path / "out4.json"
    proc = subprocess.run(
        [sys.executable, str(runner), "--machines-repo", str(repo4), "--no-reset", "--out", str(out4)],
        env=env_with_robot, capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 1, f"expected rc=1 on assertion failure, got {proc.returncode}"
    rep4 = json.loads(out4.read_text(encoding="utf-8"))
    assert rep4["status"] == "failed" and len(rep4["failures"]) == 1, rep4
    passed += 1
    print("  PASS: assertion/TLS failure in LiveTraceValidationTests fails the stage (exit 1)")

print(f"\nTotals: {passed} passed, 0 failed")
PYEOF
