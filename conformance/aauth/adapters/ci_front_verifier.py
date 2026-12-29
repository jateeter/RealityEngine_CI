#!/usr/bin/env python3
"""AAUTH-03 conformance adapter for scripts/lib/aauth_front.py (AAUTH-15, CI#1118).

Reads one JSON case per line on stdin and emits one JSON result per line on
stdout for `signature-key`, `signature-error`, and `http-signature` community
vectors. Uses pure stdlib Python (`aauth_front.py`).
"""

from __future__ import annotations

import json
import sys
import urllib.parse
from pathlib import Path

CI_DIR = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(CI_DIR / "scripts" / "lib"))

import aauth_front as af  # noqa: E402


def handle_case(case: dict) -> dict:
    cid = case["id"]
    kind = case["kind"]
    inp = case["input"]

    if kind == "signature-key":
        try:
            scheme, params = af.parse_signature_key_header(inp["header"], label="sig")
            return {"id": cid, "value": {"scheme": scheme, "jwt": params.get("jwt")}}
        except af.AAuthFrontError as exc:
            return {"id": cid, "value": {"error": exc.code}}

    if kind == "signature-error":
        try:
            parsed = af.parse_signature_error(inp["header"])
            if inp.get("canonical") and "params" not in parsed:
                rebuilt = af.format_signature_error(parsed["code"], parsed.get("required_input"))
                if rebuilt != inp["header"]:
                    return {"id": cid, "value": {"error": "canonical_mismatch", "rebuilt": rebuilt}}
            return {"id": cid, "value": parsed}
        except Exception as exc:
            return {"id": cid, "value": {"error": str(exc)}}

    if kind == "http-signature":
        sk = inp["signing_key"]
        if sk.get("kty") != "OKP" or sk.get("crv") != "Ed25519":
            return {"id": cid, "not_offered": f"{sk.get('kty')}/{sk.get('crv')} key"}
        req = inp["request"]
        method = req["method"]
        url = req["url"]
        headers = dict(req.get("headers") or {})
        body = req.get("body", "").encode("utf-8") if req.get("body") else b""
        headers.update(inp["signed"])
        tamper = inp.get("tamper") or {}
        if tamper.get("method"):
            method = tamper["method"]
        if tamper.get("url"):
            url = tamper["url"]
        if "body" in tamper and tamper["body"] is not None:
            body = tamper["body"].encode("utf-8")
        for hk, hv in (tamper.get("headers") or {}).items():
            headers[hk] = hv
        vopts = inp.get("verify") or {}
        win = int(vopts.get("window_seconds", 60))
        pub = {k: v for k, v in sk.items() if k != "d"}
        try:
            _, params, _ = af.parse_signature_input(headers.get("Signature-Input", ""), label="sig")
            now_ts = int(params.get("created", 0)) + int(vopts.get("at_offset", 0))
            verifier = af.AAuthFrontVerifier(signature_window_seconds=win)
            parsed = urllib.parse.urlsplit(url)
            auth = af.derive_authority(url)
            verifier.verify_http_signature_with_key(
                method=method,
                authority=auth,
                path=parsed.path or "/",
                query=parsed.query,
                headers=headers,
                body=body,
                public_jwk=pub,
                now=now_ts,
                enforce_authority=False,
                required_components=vopts.get("required_components"),
                require_body_coverage=vopts.get("require_body_coverage", True),
            )
            return {"id": cid, "value": "valid"}
        except af.AAuthFrontError as exc:
            return {"id": cid, "value": exc.code}

    return {"id": cid, "not_offered": f"unsupported kind {kind}"}


def main() -> int:
    for line in sys.stdin:
        if not line.strip():
            continue
        case = json.loads(line)
        print(json.dumps(handle_case(case)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
