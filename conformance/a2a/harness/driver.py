#!/usr/bin/env python3
"""Conformance kit verification driver for RealityEngine re-a2a-v0.1 (task K12)."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import re
import sys
from pathlib import Path
from typing import Any

_FORBIDDEN_EXTENSION_KEYS = frozenset({
    "token",
    "bearertoken",
    "bearer_token",
    "bearer-token",
    "accesstoken",
    "access_token",
    "access-token",
    "authorization",
    "aauthtoken",
    "aauth-token",
    "aauth_token",
    "aauthaccess",
    "aauth-access",
    "aauth_access",
    "signature-key",
    "signaturekey",
    "signature_key",
    "signature-input",
    "signatureinput",
    "signature_input",
    "privatekey",
    "private_key",
})
_COMPACT_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")


def _ascii_lower(text: str) -> str:
    """Fold ASCII A-Z to a-z only; leave all non-ASCII codepoints untouched (CI#1270)."""
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in text)


def _extension_leaks_credential(node: Any) -> bool:
    """Detect leaked AAuth tokens, HTTP signature material, private JWKs, or Bearer tokens (V-X2)."""
    if isinstance(node, dict):
        if "kty" in node and "d" in node:
            return True
        for k, v in node.items():
            kl = _ascii_lower(str(k))
            if kl in _FORBIDDEN_EXTENSION_KEYS:
                return True
            if _extension_leaks_credential(v):
                return True
        return False
    if isinstance(node, list):
        return any(_extension_leaks_credential(item) for item in node)
    if isinstance(node, str):
        if _COMPACT_JWT_RE.search(node):
            return True
        low = _ascii_lower(node)
        if "bearer " in low or "sig=jwt;" in low:
            return True
    return False

HARNESS_DIR = Path(__file__).resolve().parent
KIT_DIR = HARNESS_DIR.parent
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

from jcs import (  # noqa: E402
    build_audit_chain,
    derive_session_key,
    hmac_sha256_jcs,
    jcs_dumps,
    mask_for_parity,
    sha256_jcs,
    sign_instance_verdict,
    verify_audit_chain,
    verify_instance_verdict,
)
from mock_agent import RE_EXTENSION_URI, run_mock_agent  # noqa: E402
from policy_eval import evaluate_egress_sequence, evaluate_egress_result, evaluate_policy, policy_digest, validate_policy  # noqa: E402
from test_caller import probe_compatible_service, probe_pe_k2  # noqa: E402


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _fixture_bytes(vec: dict[str, Any], hex_field: str, label_field: str) -> bytes:
    if label_field in vec:
        return hashlib.sha256(str(vec[label_field]).encode("utf-8")).digest()
    return bytes.fromhex(vec[hex_field])


def _verify_schemas() -> list[str]:
    errors: list[str] = []
    expected = (
        "extension.schema.json",
        "return-data.schema.json",
        "policy.schema.json",
        "decision-record.schema.json",
        "audit-entry.schema.json",
        "k2-routes.schema.json",
    )
    schemas_dir = KIT_DIR / "schemas"
    for name in expected:
        p = schemas_dir / name
        if not p.is_file():
            errors.append(f"missing schema {name}")
            continue
        try:
            doc = _load_json(p)
        except Exception as exc:
            errors.append(f"{name}: invalid JSON ({exc})")
            continue
        if doc.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
            errors.append(f"{name}: unexpected $schema {doc.get('$schema')!r}")
        if RE_EXTENSION_URI.split("/docs/")[0] not in str(doc.get("$id") or ""):
            errors.append(f"{name}: $id must point to RealityEngine_CI re-a2a-v0.1")
    return errors


def _verify_golden_vectors() -> list[str]:
    errors: list[str] = []
    golden_dir = KIT_DIR / "vectors/golden"
    files = sorted(golden_dir.glob("*.json"))
    if len(files) < 5:
        return [f"expected at least 5 golden vectors, found {len(files)}"]

    for vf in files:
        vec = _load_json(vf)
        vid = vec.get("id", vf.name)
        kind = vec.get("kind")
        if kind == "dispatch-basic":
            ext = vec["extension"]
            if vec["expect"]["messageId"] != (
                f"re:{ext['dispatch']['instanceUuid']}:{ext['dispatch']['dispatchId']}:{vec['attempt']}"
            ):
                errors.append(f"{vid}: messageId mismatch")
            if mask_for_parity(ext) != vec["expect"]["maskedExtension"]:
                errors.append(f"{vid}: maskedExtension mismatch")
        elif kind == "frame-continuation":
            ext = vec["extension"]
            if "frame" not in ext or ext["context"]["scope"] != vec["expect"]["scope"]:
                errors.append(f"{vid}: frame context scope mismatch")
            if vec["expect"]["wallClockForbidden"] and ("wallClock" in ext["dispatch"] or "timestamp" in ext["dispatch"]):
                errors.append(f"{vid}: unexpected wall-clock field in dispatch")
        elif kind == "jcs-canonical":
            canon = jcs_dumps(vec["input"])
            if canon != vec["expect"]["jcs"]:
                errors.append(f"{vid}: JCS mismatch\n  got:  {canon}\n  want: {vec['expect']['jcs']}")
            if sha256_jcs(vec["input"]) != vec["expect"]["sha256"]:
                errors.append(f"{vid}: sha256 mismatch")
            if mask_for_parity(vec["engineA"]) != mask_for_parity(vec["engineB"]):
                errors.append(f"{vid}: masked parity mismatch between engineA and engineB")
        elif kind == "policy-evaluation":
            pol = vec["policy"]
            val_errs = validate_policy(pol)
            if val_errs:
                errors.append(f"{vid}: policy invalid: {val_errs}")
                continue
            if policy_digest(pol) != vec["expect"]["policyDigest"]:
                errors.append(f"{vid}: policyDigest mismatch")
            for case in vec["cases"]:
                rec, eff = evaluate_policy(pol, case["hook"], case["payload"], clock=vec["clock"])
                if rec["disposition"] != case["expectDisposition"] or rec["reason"] != case["expectReason"]:
                    errors.append(f"{vid} ({case['name']}): got {rec}, expected {case['expectDisposition']}/{case['expectReason']}")
                if "expectValues" in case and eff.get("values") != case["expectValues"]:
                    errors.append(f"{vid} ({case['name']}): values modified unexpectedly")
        elif kind == "egress-sequence":
            pol = vec["policy"]
            val_errs = validate_policy(pol, allow_runtime_modify_check=True)
            if val_errs:
                errors.append(f"{vid}: policy invalid: {val_errs}")
                continue
            if policy_digest(pol) != vec["expect"]["policyDigest"]:
                errors.append(f"{vid}: policyDigest mismatch")
            for case in vec["cases"]:
                got = evaluate_egress_sequence(pol, case["payload"], message_id=vec["messageId"],
                                               clock=vec["clock"])
                hooks = [r["hook"] for r in got["records"]]
                if hooks != case["expectHooks"]:
                    errors.append(f"{vid} ({case['name']}): decided {hooks}, expected {case['expectHooks']}")
                if got["outcome"] != case["expectOutcome"]:
                    errors.append(f"{vid} ({case['name']}): outcome {got['outcome']}, expected {case['expectOutcome']}")
                ids = [r["requestId"] for r in got["records"]]
                if ids != [f"{vec['messageId']}:{h}" for h in hooks]:
                    errors.append(f"{vid} ({case['name']}): requestIds {ids}")
                for reply in case.get("replies", []):
                    res = evaluate_egress_result(
                        pol, reply["state"], message_id=vec["messageId"],
                        dispatch_id=case["payload"]["request"]["sessionId"],
                        timestamp_ms=case["payload"]["request"]["timestampMs"], clock=vec["clock"])
                    if got["outcome"] != {"status": "sent"}:
                        errors.append(f"{vid} ({case['name']}): a reply on a dispatch that was not sent")
                    if res["record"]["requestId"] != f"{vec['messageId']}:result":
                        errors.append(f"{vid} ({case['name']}): toolCallResult requestId {res['record']['requestId']}")
                    if res["result"] != reply["expectResult"]:
                        errors.append(f"{vid} ({case['name']}, {reply['state']}): result {res['result']}, expected {reply['expectResult']}")
        elif kind == "audit-and-verdict":
            master_key = _fixture_bytes(vec, "masterKeyHex", "masterSeedLabel")
            instance_key = _fixture_bytes(vec, "instanceKeyHex", "instanceSeedLabel")
            session_key = derive_session_key(master_key, vec["sessionId"])
            built = build_audit_chain(vec["steps"], session_key=session_key)
            if built != vec["expect"]["chain"]:
                errors.append(f"{vid}: built audit chain mismatch")
            chain_errs = verify_audit_chain(built, session_key=session_key)
            if chain_errs:
                errors.append(f"{vid}: chain verify errors: {chain_errs}")
            head_hash = built[-1]["chainHash"]
            vote_payload = {**vec["verdictInput"], "chainHash": head_hash}
            sig = sign_instance_verdict(instance_key, vote_payload)
            if sig != vec["expect"]["verdictSignature"]:
                errors.append(f"{vid}: verdict signature mismatch")
            if not verify_instance_verdict(instance_key, vote_payload, sig):
                errors.append(f"{vid}: verdict verify returned False")
        else:
            errors.append(f"{vid}: unknown golden vector kind {kind!r}")
    return errors


def _verify_negative_vectors() -> list[str]:
    errors: list[str] = []
    neg_dir = KIT_DIR / "vectors/negative"
    files = sorted(neg_dir.glob("*.json"))
    if len(files) < 11:
        return [f"expected at least 11 negative vectors, found {len(files)}"]

    for vf in files:
        vec = _load_json(vf)
        vid = vec.get("id", vf.name)
        kind = vec.get("kind")
        if kind == "receiver-check":
            chk = vec["check"]
            expected_escape = vec["expect"]["outcome"]
            if chk == "stale-generation":
                is_bad = vec["actualGeneration"] != vec["expectedGeneration"]
            elif chk == "changed-pin":
                is_bad = vec["actualSha256"] != vec["expectedSha256"]
            elif chk == "echo-mismatch":
                is_bad = jcs_dumps(vec["dispatchedEcho"]) != jcs_dumps(vec["returnedEcho"])
            elif chk == "token-in-extension":
                cases = vec.get("cases") or [{"name": "default", "extension": vec["extension"]}]
                is_bad = _extension_leaks_credential(vec["extension"]) and all(
                    _extension_leaks_credential(c["extension"]) for c in cases
                )
                for allowed in vec.get("allowedCases") or []:
                    if _extension_leaks_credential(allowed["extension"]):
                        errors.append(
                            f"{vid}: allowedCases entry {allowed.get('name', '?')!r} falsely triggered V-X2"
                        )
                # Ensure a clean frame extension never false-positives V-X2.
                clean_vec = _load_json(KIT_DIR / "vectors/golden/V-X1-X7-frame-continuation.json")
                if _extension_leaks_credential(clean_vec["extension"]):
                    errors.append(f"{vid}: clean frame extension falsely triggered V-X2")
                    continue
            elif chk == "unauthenticated-caller":
                is_bad = not vec["authenticated"]
            elif chk == "bad-extension-version":
                is_bad = vec["headerUri"] != RE_EXTENSION_URI or vec["a2aVersion"] != "1.0"
            else:
                errors.append(f"{vid}: unknown receiver-check {chk!r}")
                continue
            if not is_bad or not expected_escape:
                errors.append(f"{vid}: negative condition did not trigger refusal")
        elif kind == "fail-closed":
            for case in vec["cases"]:
                rec, _ = evaluate_policy(
                    case.get("policy"),
                    case["hook"],
                    case["payload"],
                    simulate_error=case.get("simulateError"),
                )
                if rec["disposition"] != "deny":
                    errors.append(f"{vid} ({case['name']}): expected deny fail-closed, got {rec}")
        elif kind == "modify-forbidden":
            pol = vec["policy"]
            if not validate_policy(pol, allow_runtime_modify_check=False):
                errors.append(f"{vid}: validate_policy should reject forbidden modify/immutable target at load")
            for case in vec["runtimeCases"]:
                rec, eff = evaluate_policy(pol, case["hook"], case["payload"])
                if rec["disposition"] != "deny" or rec["reason"] != case["expectReason"]:
                    errors.append(f"{vid} ({case['name']}): expected deny/{case['expectReason']}, got {rec}")
                if eff.get("values") != case["payload"].get("values"):
                    errors.append(f"{vid} ({case['name']}): values mutated despite deny")
        elif kind == "forbidden-policy-field":
            val_errs = validate_policy(vec["policy"])
            if not val_errs:
                errors.append(f"{vid}: policy using forbidden field passed validation")
        elif kind == "replay-and-principal":
            cache: dict[str, set[str]] = {}
            rec1, _ = evaluate_policy(
                vec["policy"],
                vec["hook"],
                vec["firstPayload"],
                replay_cache=cache,
                now_ms=vec["nowMs"],
            )
            rec2, _ = evaluate_policy(
                vec["policy"],
                vec["hook"],
                vec["firstPayload"],
                replay_cache=cache,
                now_ms=vec["nowMs"],
            )
            rec_skew, _ = evaluate_policy(
                vec["policy"],
                vec["hook"],
                vec["skewedPayload"],
                replay_cache=cache,
                now_ms=vec["nowMs"],
            )
            if rec1["disposition"] != "allow":
                errors.append(f"{vid}: first non-replayed request failed: {rec1}")
            if rec2["disposition"] != "deny" or rec2["reason"] != "replay_detected":
                errors.append(f"{vid}: replayed request not denied: {rec2}")
            if rec_skew["disposition"] != "deny" or rec_skew["reason"] != "clock_skew":
                errors.append(f"{vid}: skewed timestamp not denied: {rec_skew}")
            if vec["principal"] in vec["resumableBy"]:
                errors.append(f"{vid}: principal unexpectedly in resumableBy")
        elif kind == "bad-signature":
            master = _fixture_bytes(vec, "masterKeyHex", "masterSeedLabel")
            sk = derive_session_key(master, vec["sessionId"])
            entries = build_audit_chain(vec["steps"], session_key=sk)
            tampered = [dict(entries[0], signature="f" * 64)]
            if not verify_audit_chain(tampered, session_key=sk):
                errors.append(f"{vid}: tampered audit signature was not rejected")
            if hmac_sha256_jcs(sk, {"check": 1}) == hmac_sha256_jcs(b"acp-session-key", {"check": 1}):
                errors.append(f"{vid}: session key collided with literal fallback")
            if verify_instance_verdict(
                _fixture_bytes(vec, "instanceKeyHex", "instanceSeedLabel"),
                {**vec["verdictInput"], "chainHash": entries[-1]["chainHash"]},
                "0" * 64,
            ):
                errors.append(f"{vid}: bogus verdict signature accepted")
        else:
            errors.append(f"{vid}: unknown negative vector kind {kind!r}")
    return errors


def _verify_mock_agent_roundtrip() -> list[str]:
    errors: list[str] = []
    vec = _load_json(KIT_DIR / "vectors/golden/V-X1-X7-frame-continuation.json")
    ext = vec["extension"]
    with run_mock_agent({"mode": "return", "values": {"signal": 1.0}}) as (_srv, state):
        conn = http.client.HTTPConnection("127.0.0.1", state.port, timeout=5)
        try:
            conn.request("GET", "/.well-known/agent-card.json")
            card_resp = conn.getresponse()
            card_data = json.loads(card_resp.read().decode("utf-8"))
            if card_resp.status != 200 or not any(
                e.get("uri") == RE_EXTENSION_URI for e in (card_data.get("capabilities") or {}).get("extensions", [])
            ):
                errors.append("mock_agent: invalid agent card response")

            rpc_body = json.dumps({
                "jsonrpc": "2.0",
                "id": "req-1",
                "method": "message/send",
                "params": {
                    "message": {
                        "messageId": f"re:{ext['dispatch']['instanceUuid']}:{ext['dispatch']['dispatchId']}:1",
                        "contextId": ext["context"]["contextId"],
                        "role": "ROLE_USER",
                        "parts": [{"text": "Evaluate frame step"}],
                        "metadata": {RE_EXTENSION_URI: ext},
                    }
                },
            })
            conn.request(
                "POST",
                "/a2a",
                body=rpc_body,
                headers={
                    "Content-Type": "application/json",
                    "A2A-Version": "1.0",
                    "A2A-Extensions": RE_EXTENSION_URI,
                },
            )
            rpc_resp = conn.getresponse()
            rpc_json = json.loads(rpc_resp.read().decode("utf-8"))
            if rpc_resp.status != 200:
                errors.append(f"mock_agent: /a2a returned {rpc_resp.status}: {rpc_json}")
            else:
                task = (rpc_json.get("result") or {}).get("task") or {}
                ret_ext = ((task.get("artifacts") or [{}])[0].get("metadata") or {}).get(RE_EXTENSION_URI)
                if jcs_dumps(ret_ext) != jcs_dumps(ext):
                    errors.append("mock_agent: returned extension bytes did not match dispatched extension")
        finally:
            conn.close()
    return errors


def run_self_test(*, skip_socket: bool = False) -> int:
    failures = []
    failures.extend(_verify_schemas())
    failures.extend(_verify_golden_vectors())
    failures.extend(_verify_negative_vectors())
    if not skip_socket:
        failures.extend(_verify_mock_agent_roundtrip())
    if failures:
        for msg in failures:
            print(f"FAIL: {msg}", file=sys.stderr)
        return 1
    counts = {d: len(list((KIT_DIR / f"vectors/{d}").glob("*.json"))) for d in ("golden", "negative")}
    schemas = len(list((KIT_DIR / "schemas").glob("*.json")))
    print(
        f"PASS: conformance/a2a self-test verified {schemas} schemas, {counts['golden']} golden vectors, "
        f"{counts['negative']} negative vectors"
        + (" (offline)" if skip_socket else " + mock agent roundtrip")
    )
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--self-test", action="store_true", help="Verify schemas, vectors, and local mock roundtrip")
    group.add_argument("--pe-url", help="Probe a live PE URL for K2 alignment")
    group.add_argument("--service-url", help="Probe a compatible A2A service URL")
    parser.add_argument("--offline", action="store_true", help="Skip loopback socket test during --self-test")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test(skip_socket=args.offline)
    if args.pe_url:
        code, msgs = probe_pe_k2(args.pe_url)
        for m in msgs:
            print(m)
        return code
    if args.service_url:
        code, msgs = probe_compatible_service(args.service_url)
        for m in msgs:
            print(m)
        return code
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
