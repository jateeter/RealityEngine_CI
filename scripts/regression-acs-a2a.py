#!/usr/bin/env python3
"""acs-a2a regression stage (re-a2a-v0.1, task V8 / G9).

Drives every PE in the instance registry through `conformance/a2a/harness/driver.py`,
checks N-of-N agreement among the voting engines (every instance without
`role: "follower"`: cpp, lsp, scala, rust and go since #839), and records
non-voting follower verdicts (any `role: "follower"` entry).

Until Phase 3 (V9 / K4-K11) implements K2/A2A routes on each PE, a PE answering
501 `participation: "unsupported"` exits cleanly as `unsupported` (exit 3 on the
follower probe), never a false-green pass.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

CI_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CI_DIR / "scripts" / "lib"))
from acs_vote_probe import verify_votes
import re_tls
DRIVER = CI_DIR / "conformance" / "a2a" / "harness" / "driver.py"


def load_instances(registry_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    doc = json.loads(registry_path.read_text(encoding="utf-8"))
    instances = doc.get("instances") or []
    voters = [i for i in instances if i.get("role") != "follower"]
    followers = [i for i in instances if i.get("role") == "follower"]
    return voters, followers


def probe_instance(pe_url: str) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(DRIVER), "--pe-url", pe_url],
        capture_output=True,
        text=True,
        check=False,
    )
    verdict = {0: "passed", 3: "unsupported"}.get(proc.returncode, "failed")
    return {
        "peUrl": pe_url,
        "exitCode": proc.returncode,
        "status": verdict,
        "output": (proc.stdout or proc.stderr or "").strip(),
    }


def probe_service(service_url: str) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(DRIVER), "--service-url", service_url],
        capture_output=True,
        text=True,
        check=False,
    )
    verdict = {0: "passed", 3: "unsupported"}.get(proc.returncode, "failed")
    return {
        "serviceUrl": service_url,
        "exitCode": proc.returncode,
        "status": verdict,
        "output": (proc.stdout or proc.stderr or "").strip(),
    }


def load_service_urls(integrations_config: Path | None, explicit_urls: list[str]) -> dict[str, str]:
    services: dict[str, str] = {}
    if integrations_config and integrations_config.is_file():
        cfg = json.loads(integrations_config.read_text(encoding="utf-8"))
        agents = ((cfg.get("a2a") or {}).get("agents")) or {}
        if isinstance(agents, dict):
            for name, entry in agents.items():
                if isinstance(entry, dict) and entry.get("url"):
                    services[str(name)] = str(entry["url"])
    for idx, url in enumerate(explicit_urls, start=1):
        if url:
            services[f"service-{idx}"] = url
    return services


def evaluate_stage(
    registry_path: Path,
    *,
    allow_unsupported: bool = False,
    service_urls: dict[str, str] | None = None,
) -> dict[str, Any]:
    voters, followers = load_instances(registry_path)
    voter_results: dict[str, Any] = {}
    follower_results: dict[str, Any] = {}
    service_results: dict[str, Any] = {}

    for inst in voters:
        fid = str(inst.get("id") or "unknown")
        pe_url = str(inst.get("pe_url") or "")
        voter_results[fid] = probe_instance(pe_url) if pe_url else {
            "peUrl": "", "exitCode": 3, "status": "unsupported", "output": "missing pe_url"
        }

    for inst in followers:
        fid = str(inst.get("id") or "unknown")
        pe_url = str(inst.get("pe_url") or "")
        res = probe_instance(pe_url) if pe_url else {
            "peUrl": "", "exitCode": 3, "status": "unsupported", "output": "missing pe_url"
        }
        res["verdict"] = "agrees" if res["status"] == "passed" else (
            "unsupported" if res["status"] == "unsupported" else "differs"
        )
        follower_results[fid] = res

    for sname, surl in (service_urls or {}).items():
        service_results[sname] = probe_service(surl)

    voter_statuses = [v["status"] for v in voter_results.values()]
    services_ok = all(s["status"] == "passed" for s in service_results.values())
    if not voter_results:
        overall = "skipped"
    elif all(s == "passed" for s in voter_statuses) and services_ok:
        overall = "passed"
    elif allow_unsupported and all(s == "unsupported" for s in voter_statuses):
        overall = "unsupported"
    else:
        overall = "failed"

    return {
        "stage": "acs-a2a",
        "version": "re-a2a-v0.1",
        "status": overall,
        "voters": voter_results,
        "followers": follower_results,
        "services": service_results,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True, help="Instance registry JSON file")
    parser.add_argument("--out", type=Path, help="Output report JSON path")
    parser.add_argument("--service-url", action="append", default=[], help="Compatible A2A service URL to probe")
    parser.add_argument("--integrations-config", type=Path, help="Optional integrations.json declaring a2a.agents")
    parser.add_argument("--verify-votes", action="store_true", help="Verify engine signatures and unchanged committing counters")
    parser.add_argument("--policy", type=Path, default=CI_DIR / "config/acs-mcp-policy.json")
    parser.add_argument("--instance-keys", type=Path, help="Deployment UUID-to-key map; never written into the report")
    parser.add_argument(
        "--allow-unsupported",
        action="store_true",
        help="Return 0 with status='unsupported' when all voters return 501 unsupported",
    )
    args = parser.parse_args(argv)

    services = load_service_urls(args.integrations_config, args.service_url)
    report = evaluate_stage(
        args.registry,
        allow_unsupported=args.allow_unsupported,
        service_urls=services,
    )
    if args.verify_votes:
        try:
            if args.instance_keys is None:
                raise ValueError("--instance-keys is required with --verify-votes")
            re_tls.install_lane_opener()
            def request(method, url, body=None):
                data = json.dumps(body).encode() if body is not None else None
                req = urllib.request.Request(url, data=data, method=method,
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as response:
                    return json.load(response)
            voters, _ = load_instances(args.registry)
            report["engineVotes"] = verify_votes(
                voters, json.loads(args.policy.read_text()),
                json.loads(args.instance_keys.read_text()),
                json.loads((CI_DIR / "config/acs-vote-golden.json").read_text())["cases"], request)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            report["engineVotes"] = {"status": "failed", "failures": [str(exc)]}
        if report["engineVotes"]["status"] != "passed":
            report["status"] = "failed"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    else:
        print(json.dumps(report, indent=2))

    if report["status"] == "passed":
        return 0
    if report["status"] == "unsupported":
        return 0 if args.allow_unsupported else 3
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
