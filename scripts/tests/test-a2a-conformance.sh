#!/usr/bin/env bash
# Unit tests for conformance/a2a (K12 kit) and scripts/regression-acs-a2a.py.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DRIVER="$CI_DIR/conformance/a2a/harness/driver.py"
STAGE="$CI_DIR/scripts/regression-acs-a2a.py"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "1. A2A conformance kit self-test"
python3 "$DRIVER" --self-test
python3 "$CI_DIR/scripts/tests/test_acs_vote_probe.py"

echo "2. acs-a2a regression stage CLI and quorum/follower aggregation tests"
python3 "$STAGE" --help >/dev/null

python3 - "$CI_DIR" "$TMP" <<'PY'
import importlib.util
import json
import socket
import subprocess
import sys
from pathlib import Path

ci_dir = Path(sys.argv[1])
tmp_dir = Path(sys.argv[2])
stage_path = ci_dir / "scripts" / "regression-acs-a2a.py"

spec = importlib.util.spec_from_file_location("regression_acs_a2a", stage_path)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)

# Pick a closed ephemeral loopback port to exercise CLI unavailable -> unsupported (exit 3 / 0 with --allow-unsupported)
sock = socket.socket()
sock.bind(("127.0.0.1", 0))
unused_port = sock.getsockname()[1]
sock.close()

reg = tmp_dir / "registry.json"
out = tmp_dir / "report.json"
reg.write_text(
    json.dumps({
        "instances": [
            {"id": "cpp-1", "pe_url": f"https://127.0.0.1:{unused_port}"},
            {"id": "lsp-1", "pe_url": f"https://127.0.0.1:{unused_port}"},
            {"id": "scala-1", "pe_url": f"https://127.0.0.1:{unused_port}"},
            {"id": "rust-1", "role": "follower", "pe_url": f"https://127.0.0.1:{unused_port}"},
        ]
    }),
    encoding="utf-8",
)

proc = subprocess.run(
    [sys.executable, str(stage_path), "--registry", str(reg), "--out", str(out), "--allow-unsupported"],
    capture_output=True,
    text=True,
    check=False,
)
assert proc.returncode == 0, f"expected 0 with --allow-unsupported, got {proc.returncode}: {proc.stderr}"
rep = json.loads(out.read_text(encoding="utf-8"))
assert rep["stage"] == "acs-a2a"
assert rep["status"] == "unsupported", rep
assert rep["followers"]["rust-1"]["verdict"] == "unsupported", rep

# Test evaluate_stage classification with mocked probe results
orig_probe = mod.probe_instance
try:
    mod.probe_instance = lambda url: {
        "peUrl": url,
        "exitCode": 0 if "follower" not in url else 1,
        "status": "passed" if "follower" not in url else "failed",
        "output": "ok",
    }
    reg2 = tmp_dir / "reg2.json"
    reg2.write_text(
        json.dumps({
            "instances": [
                {"id": "cpp-1", "pe_url": "https://127.0.0.1:5300"},
                {"id": "lsp-1", "pe_url": "https://127.0.0.1:5600"},
                {"id": "scala-1", "pe_url": "https://127.0.0.1:5100"},
                {"id": "rust-1", "role": "follower", "pe_url": "https://127.0.0.1:5800/follower"},
            ]
        }),
        encoding="utf-8",
    )
    rep2 = mod.evaluate_stage(reg2)
    assert rep2["status"] == "passed", "voters agree even when follower differs (gate handles release block)"
    assert rep2["followers"]["rust-1"]["verdict"] == "differs"

    # follower-conformance.sh runs two registries: voters-only, then a joint registry where the follower has no role field
    reg_voters = tmp_dir / "reg-voters.json"
    reg_voters.write_text(
        json.dumps({
            "instances": [
                {"id": "cpp-1", "pe_url": "https://127.0.0.1:5300"},
                {"id": "lsp-1", "pe_url": "https://127.0.0.1:5600"},
                {"id": "scala-1", "pe_url": "https://127.0.0.1:5100"},
            ]
        }),
        encoding="utf-8",
    )
    assert mod.main(["--registry", str(reg_voters)]) == 0

    reg_joint_pass = tmp_dir / "reg-joint-pass.json"
    reg_joint_pass.write_text(
        json.dumps({
            "instances": [
                {"id": "cpp-1", "pe_url": "https://127.0.0.1:5300"},
                {"id": "lsp-1", "pe_url": "https://127.0.0.1:5600"},
                {"id": "scala-1", "pe_url": "https://127.0.0.1:5100"},
                {"id": "rust-1", "pe_url": "https://127.0.0.1:5800"},
            ]
        }),
        encoding="utf-8",
    )
    assert mod.main(["--registry", str(reg_joint_pass)]) == 0

    reg_joint_fail = tmp_dir / "reg-joint-fail.json"
    reg_joint_fail.write_text(
        json.dumps({
            "instances": [
                {"id": "cpp-1", "pe_url": "https://127.0.0.1:5300"},
                {"id": "lsp-1", "pe_url": "https://127.0.0.1:5600"},
                {"id": "scala-1", "pe_url": "https://127.0.0.1:5100"},
                {"id": "rust-1", "pe_url": "https://127.0.0.1:5800/follower"},
            ]
        }),
        encoding="utf-8",
    )
    assert mod.main(["--registry", str(reg_joint_fail)]) == 1

    # Compatible A2A service probing via --integrations-config (localLangChainStack, #847)
    orig_service_probe = mod.probe_service
    try:
        mod.probe_service = lambda url: {
            "serviceUrl": url,
            "exitCode": 0 if "good" in url else 1,
            "status": "passed" if "good" in url else "failed",
            "output": "ok",
        }
        good_cfg = tmp_dir / "integrations-good.json"
        good_cfg.write_text(
            json.dumps({
                "a2a": {
                    "agents": {
                        "localLangChainStack": {"url": "https://127.0.0.1:8090/good"}
                    }
                }
            }),
            encoding="utf-8",
        )
        assert mod.main(["--registry", str(reg_voters), "--integrations-config", str(good_cfg)]) == 0

        bad_cfg = tmp_dir / "integrations-bad.json"
        bad_cfg.write_text(
            json.dumps({
                "a2a": {
                    "agents": {
                        "localLangChainStack": {"url": "https://127.0.0.1:8090/bad"}
                    }
                }
            }),
            encoding="utf-8",
        )
        assert mod.main(["--registry", str(reg_voters), "--integrations-config", str(bad_cfg)]) == 1
    finally:
        mod.probe_service = orig_service_probe
finally:
    mod.probe_instance = orig_probe

print("PASS: regression-acs-a2a stage checks passed")
PY
