#!/usr/bin/env python3
"""AAUTH-03 adapter: localLangChainStack capability.py JOSE hygiene (AAUTH-05).

    python3 llcs_capability.py <localLangChainStack checkout>

Reads one JSON case per stdin line ({"id","kind","input"}) and answers one line
per case with the library's own result; it never sees the expected result.
capability.py's token verifier is the D8 bearer path that D5 removes, so only
its public-JWK validation and thumbprint are graded here. Needs `cryptography`
(capability.py imports it).
"""

from __future__ import annotations

import json
import sys

if len(sys.argv) != 2:
    sys.stderr.write("usage: llcs_capability.py <localLangChainStack>\n")
    sys.exit(2)
sys.path.insert(0, sys.argv[1])

import capability  # noqa: E402


def public_jwk(inp: dict) -> dict:
    # validate_public_jwk accepts only Ed25519, the profile's one algorithm; an
    # expectedAlg other than that is not something this library offers.
    if inp.get("expectedAlg") not in (None, capability.ALLOWED_ALG):
        return {"not_offered": f"expectedAlg {inp.get('expectedAlg')}"}
    capability.validate_public_jwk(inp["jwk"], require_alg=True)
    return {"result": "accept"}


def thumbprint(inp: dict) -> dict:
    # jwk_thumbprint is defined for OKP/Ed25519 keys only (the profile's one
    # algorithm); another key type is outside the library, not a refusal.
    if inp["jwk"].get("kty") != "OKP":
        return {"not_offered": f"kty {inp['jwk'].get('kty')}"}
    return {"value": capability.jwk_thumbprint(inp["jwk"])}


RUN = {
    "public-jwk": public_jwk,
    "jwk-thumbprint": thumbprint,
}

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
        except Exception as exc:  # the library's refusal, passed back as data
            answer = {"result": "reject", "detail": f"{type(exc).__name__}: {exc}"}
    sys.stdout.write(json.dumps({"id": case["id"], **answer}) + "\n")
    sys.stdout.flush()
