#!/usr/bin/env python3
"""Reset live RE+PE audit ledgers (clearAudit=true) before Machines contracts (#564).

When `scripts/run-all-tests.sh` runs `Machines contracts` (including
`tests/contracts/dynamic_validation_test.py`) against a reused live stack,
earlier runs or suites may have left audit/invocation entries in the PE
ledgers. Mirrors `scripts/run-live-trace.py` (`#1025`, `Machines#514`):

1. Resolves the instance registry URL (`--registry-url` or `RE_REGISTRY_URL`).
2. If no live instance registry is reachable, exits 0 without side effects so
   offline runs remain completely offline.
3. Otherwise resets every running RE+PE pair listed by the registry via
   `reset_contract.reset_instances(..., clear_audit=True)` and fails non-zero
   if any instance refuses or omits `auditCleared: true`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

LIB_DIR = Path(__file__).resolve().parent / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import re_tls  # noqa: E402
from reset_contract import reset_instances  # noqa: E402


def _http_get_json(url: str, timeout: float = 5.0) -> Any:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else {}


def _http_post_json(url: str, body: Any, timeout: float = 15.0) -> tuple[int, Any]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8")
            payload = json.loads(raw) if raw.strip() else {}
        except Exception:
            payload = {}
        return exc.code, payload
    except (urllib.error.URLError, OSError) as exc:
        return 0, {"error": str(exc)}


def _running_instances(registry_doc: Any) -> list[dict[str, Any]]:
    if not isinstance(registry_doc, dict):
        return []
    raw_list = registry_doc.get("instances")
    if not isinstance(raw_list, list):
        return []
    out: list[dict[str, Any]] = []
    for inst in raw_list:
        if not isinstance(inst, dict):
            continue
        status = inst.get("status")
        if status is not None and status != "running":
            continue
        re_url = (inst.get("re_url") or inst.get("reUrl") or "").rstrip("/")
        pe_url = (inst.get("pe_url") or inst.get("peUrl") or "").rstrip("/")
        if not re_url and not pe_url:
            continue
        out.append(
            {
                "id": inst.get("id") or inst.get("instanceId") or re_url or pe_url,
                "re_url": re_url or None,
                "pe_url": pe_url or None,
                "pe_participation": inst.get("pe_participation"),
            }
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry-url",
        default=os.environ.get("RE_REGISTRY_URL", "").strip(),
        help="Instance registry URL (defaults to RE_REGISTRY_URL)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        help="Registry reachability timeout in seconds (default: 5.0)",
    )
    args = parser.parse_args(argv)

    registry_url = args.registry_url.strip()
    if not registry_url:
        print("reset-live-audit: no registry URL configured — offline skip")
        return 0

    re_tls.install_lane_opener()

    try:
        registry_doc = _http_get_json(registry_url, timeout=args.timeout)
    except (urllib.error.URLError, OSError, ValueError):
        print(f"reset-live-audit: no live instance registry at {registry_url} — offline skip")
        return 0

    instances = _running_instances(registry_doc)
    if not instances:
        print(f"reset-live-audit: registry at {registry_url} lists 0 running instances — nothing to reset")
        return 0

    failures = reset_instances(
        _http_post_json,
        instances,
        re_key="re_url",
        pe_key="pe_url",
        id_key="id",
        clear_audit=True,
    )
    if failures:
        for failure in failures:
            print(f"reset-live-audit: FAIL — {failure}", file=sys.stderr)
        return 1

    print(
        f"reset-live-audit: cleared RE/PE audit ledgers (clearAudit=true) on "
        f"{len(instances)} running instance(s)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
