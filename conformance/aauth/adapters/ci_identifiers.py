#!/usr/bin/env python3
"""AAUTH-03 adapter: RealityEngine_CI's own AAuth identifier check.

    python3 ci_identifiers.py

conformance/aauth/mission_export.py validates the `agent` and `parent_agent`
identifiers it binds into mission and audit records (AAUTH-19). Reads one JSON
case per stdin line and answers with the function's own result.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mission_export  # noqa: E402


def agent_identifier(inp: dict) -> dict:
    mission_export.validate_aauth_identifier(inp["identifier"])
    return {"result": "accept"}


RUN = {"agent-identifier": agent_identifier}

for line in sys.stdin:
    if not line.strip():
        continue
    case = json.loads(line)
    fn = RUN.get(case["kind"])
    if fn is None:
        answer = {"not_offered": case["kind"]}
    else:
        try:
            answer = fn(case["input"])
        except Exception as exc:
            answer = {"result": "reject", "detail": f"{type(exc).__name__}: {exc}"}
    sys.stdout.write(json.dumps({"id": case["id"], **answer}) + "\n")
    sys.stdout.flush()
