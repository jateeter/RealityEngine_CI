#!/usr/bin/env bash
# Unit tests for AAUTH-19 (CI#1122): deterministic mission preview, mission_s256,
# K8 audit-chain -> AAuth audit export, fail-closed checks, and 5-voter parity.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export CI_DIR

python3 - <<'PY'
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

CI_DIR = Path(os.environ["CI_DIR"])
sys.path.insert(0, str(CI_DIR / "conformance" / "aauth"))
sys.path.insert(0, str(CI_DIR / "conformance" / "a2a" / "harness"))

import jcs  # noqa: E402
import mission_export as me  # noqa: E402

PASS = 0
FAIL = 0


def check(cond: bool, msg: str) -> None:
    global PASS, FAIL
    if cond:
        print(f"  PASS: {msg}")
        PASS += 1
    else:
        print(f"  FAIL: {msg}")
        FAIL += 1


def expect_error(fn, substr: str, msg: str) -> None:
    try:
        fn()
    except me.MissionExportError as exc:
        check(substr in str(exc), f"{msg} (got: {exc})")
        return
    check(False, f"{msg} (expected MissionExportError containing {substr!r})")


# 1. Both schemas parse as valid JSON Schema 2020-12 documents.
for name in ("mission-preview.schema.json", "aauth-audit-record.schema.json"):
    p = CI_DIR / "conformance" / "aauth" / "schemas" / name
    doc = json.loads(p.read_text(encoding="utf-8"))
    check(doc.get("$schema") == "https://json-schema.org/draft/2020-12/schema", f"{name} declares draft 2020-12")
    check("required" in doc and "properties" in doc, f"{name} defines required and properties")

POLICY_DIGEST = "a" * 64
DOC_HASH_1 = "1" * 64
DOC_HASH_2 = "2" * 64
UPSTREAM_HASH = "3" * 64


def make_frame_extension(instance_uuid: str, dispatch_id: str, reversed_lists: bool = False) -> dict:
    seqs = ["seq-b", "seq-a"] if reversed_lists else ["seq-a", "seq-b"]
    docs = [
        {"uri": "https://assets.example.invalid/doc-2", "revision": "r2", "sha256": DOC_HASH_2, "etag": "e2"},
        {"uri": "https://assets.example.invalid/doc-1", "revision": "r1", "sha256": DOC_HASH_1, "etag": "e1"},
    ]
    if not reversed_lists:
        docs.reverse()
    scopes = ["frame.return.write", "frame.read"] if reversed_lists else ["frame.read", "frame.return.write"]
    return {
        "profile": ["frame", "dispatch"] if reversed_lists else ["dispatch", "frame"],
        "dispatch": {
            "instanceUuid": instance_uuid,
            "dispatchId": dispatch_id,
            "envelopeId": f"env-{instance_uuid}",
            "correlationId": f"corr-{instance_uuid}",
            "machineId": "ai-document-review-workflow",
            "sequenceIds": seqs,
            "skill": "re.review",
            "clock": {"instance": instance_uuid, "lamport": 4, "step": 2},
        },
        "context": {
            "scope": "continuation",
            "contextId": "re:ctx:cont:asset-01:delim-1",
            "opened": {"instance": instance_uuid, "lamport": 1, "step": 1},
        },
        "frame": {
            "assetId": "asset-01",
            "delimiter": "delim-1",
            "caseKeys": {"zKey": "2", "aKey": "1"} if reversed_lists else {"aKey": "1", "zKey": "2"},
            "documents": docs,
            "upstreamRefs": [
                {"uri": "https://assets.example.invalid/up-1", "revision": "r0", "sha256": UPSTREAM_HASH}
            ],
            "action": "review",
            "continuation": {
                "continuationId": "cont-01",
                "generation": 1,
                "onStale": "park",
            },
            "capabilityScope": {
                "frameId": "asset-01",
                "continuationId": "cont-01",
                "scopes": scopes,
            },
        },
    }


def make_chain(instance_uuid: str, session_key: bytes | None = None, disp_step1: str = "allow") -> list[dict]:
    steps = [
        {
            "hook": "steps/sessionStart",
            "disposition": "allow",
            "reason": "session-open",
            "policyDigest": POLICY_DIGEST,
            "klineRef": "kline:001",
            "clock": {"instance": instance_uuid, "lamport": 1, "step": 1},
            "requestPayload": {"event": "start", "machineId": "ai-document-review-workflow"},
            "entry": {"phase": "start"},
        },
        {
            "hook": "steps/toolCallRequest",
            "disposition": disp_step1,
            "reason": "rule-match" if disp_step1 == "allow" else "denied-by-policy",
            "policyDigest": POLICY_DIGEST,
            "klineRef": "kline:002",
            "clock": {"instance": instance_uuid, "lamport": 2, "step": 2},
            "requestPayload": {"tool": "read_asset", "assetId": "asset-01"},
            "entry": {"tool": "read_asset"},
        },
        {
            "hook": "steps/sessionEnd",
            "disposition": "allow",
            "reason": "session-close",
            "policyDigest": POLICY_DIGEST,
            "klineRef": "kline:003",
            "clock": {"instance": instance_uuid, "lamport": 3, "step": 2},
            "requestPayload": {"event": "end"},
            "entry": {"phase": "end"},
        },
    ]
    return jcs.build_audit_chain(steps, session_key=session_key)


# 2. Deterministic mission JSON and mission_s256 regardless of input ordering.
ext_a = make_frame_extension("inst-cpp-1", "disp-42", reversed_lists=False)
ext_b = make_frame_extension("inst-lsp-1", "disp-42", reversed_lists=True)
agent_id = "aauth:doc-reviewer@agents.realityengine.local"
parent_id = "aauth:doc-parent@agents.realityengine.local"

m_a = me.build_mission(ext_a, agent=agent_id)
m_b = me.build_mission(ext_b, agent=agent_id)
check(jcs.jcs_dumps(m_a) == jcs.jcs_dumps(m_b), "mission JSON is byte-identical across reordered inputs")

s256_a = me.compute_mission_s256(m_a)
s256_b = me.compute_mission_s256(m_b)
expected_s256 = base64.urlsafe_b64encode(hashlib.sha256(jcs.jcs_bytes(m_a)).digest()).rstrip(b"=").decode("ascii")
check(s256_a == s256_b == expected_s256, "mission_s256 matches base64url(SHA-256(JCS(mission)))")
check(len(s256_a) == 43 and "=" not in s256_a, "mission_s256 is 43-char unpadded base64url")
check(m_a["missionId"] == "disp-42", "missionId binds to dispatch.dispatchId (D4)")
check([d["uri"] for d in m_a["frame"]["documents"]] == [
    "https://assets.example.invalid/doc-1",
    "https://assets.example.invalid/doc-2",
], "frame documents are deterministically sorted")

# 3. Dispatch-only extension (no frame) works cleanly.
dispatch_only = {
    "profile": ["dispatch"],
    "dispatch": {
        "instanceUuid": "inst-go-1",
        "dispatchId": "disp-99",
        "envelopeId": "env-99",
        "correlationId": "corr-99",
        "machineId": "health-dispatcher",
        "sequenceIds": ["seq-1"],
        "skill": "re.notify",
        "clock": {"instance": "inst-go-1", "lamport": 1, "step": 1},
    },
    "context": {
        "scope": "dispatch",
        "contextId": "re:inst-go-1:disp-99",
        "opened": {"instance": "inst-go-1", "lamport": 1, "step": 1},
    },
}
m_disp = me.build_mission(dispatch_only)
check("frame" not in m_disp and m_disp["contextScope"] == "dispatch", "dispatch-only mission omits frame")

# 4. K8 audit chain -> AAuth audit export (with HMAC session key verification).
session_key = jcs.derive_session_key(b"test-master-secret-32-bytes-0000", "sess-1")
chain_a = make_chain("inst-cpp-1", session_key=session_key)
audit_a = me.export_aauth_audit_record(
    ext_a, chain_a, agent=agent_id, parent_agent=parent_id, session_key=session_key
)
check(audit_a["schemaVersion"] == "re-aauth-audit-v0.1", "audit export declares schemaVersion")
check(audit_a["mission_s256"] == s256_a, "audit export carries matching mission_s256")
check(audit_a["chainLength"] == 3, "audit export records chainLength=3")
check(audit_a["headChainHash"] == chain_a[-1]["chainHash"], "headChainHash matches chain head")
check(audit_a["assetId"] == "asset-01", "frame assetId surfaced at audit record top level")
check(audit_a["parentAgent"] == parent_id, "sub-agent parentAgent preserved")

# 5. Fail-closed checks: tampered chain, bad HMAC, invalid agent id, secret leak.
tampered_chain = json.loads(json.dumps(chain_a))
tampered_chain[1]["reason"] = "tampered"
expect_error(
    lambda: me.export_aauth_audit_record(ext_a, tampered_chain, session_key=session_key),
    "audit chain verification failed",
    "refuses tampered ContextEntry chain",
)

wrong_key = jcs.derive_session_key(b"wrong-master-secret-32-bytes-000", "sess-1")
expect_error(
    lambda: me.export_aauth_audit_record(ext_a, chain_a, session_key=wrong_key),
    "invalid HMAC signature",
    "refuses invalid session HMAC signature",
)

expect_error(
    lambda: me.build_mission(ext_a, agent="not-an-aauth-id"),
    "must match aauth:<local>@<domain>",
    "refuses non-AAuth agent identifier",
)

expect_error(
    lambda: me.export_aauth_audit_record(ext_a, chain_a, agent=agent_id, parent_agent=agent_id),
    "parent_agent must differ from agent",
    "refuses self-parented sub-agent audit record",
)

leaked_ext = json.loads(json.dumps(ext_a))
leaked_ext["frame"]["arguments"] = {"header": "Bearer supersecrettokenvalue"}
expect_error(
    lambda: me.build_mission(leaked_ext),
    "raw Bearer credential is forbidden",
    "refuses raw Bearer credential in extension",
)

leaked_jwk_chain = json.loads(json.dumps(chain_a))
leaked_jwk_chain[0]["entry"] = {"kty": "OKP", "crv": "Ed25519", "d": "private-key-bytes"}
expect_error(
    lambda: me.export_aauth_audit_record(ext_a, leaked_jwk_chain),
    "private JWK member 'd' is forbidden",
    "refuses private JWK material in audit chain",
)

# 6. Five-voter deterministic parity across cpp-1, lsp-1, scala-1, rust-1, go-1.
voters = ("cpp-1", "lsp-1", "scala-1", "rust-1", "go-1")
exports = {}
for idx, voter in enumerate(voters):
    ext_v = make_frame_extension(f"uuid-{voter}", f"disp-{voter}-001", reversed_lists=(idx % 2 == 1))
    chain_v = make_chain(f"uuid-{voter}")
    exports[voter] = me.export_aauth_audit_record(ext_v, chain_v, agent=agent_id)

ok, diffs = me.compare_exports_parity(exports)
check(ok and not diffs, "5-voter AAuth audit exports are byte-identical after parity masking")

# Negative parity check: one voter diverges in disposition.
diverged = dict(exports)
div_ext = make_frame_extension("uuid-go-1", "disp-go-1-001", reversed_lists=False)
div_chain = make_chain("uuid-go-1", disp_step1="deny")
diverged["go-1"] = me.export_aauth_audit_record(div_ext, div_chain, agent=agent_id)
ok_div, diffs_div = me.compare_exports_parity(diverged)
check((not ok_div) and any("go-1" in d for d in diffs_div), "parity comparison catches single-voter divergence")

# 7. CLI smoke tests (mission, audit, compare).
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    ext_path = tmp / "ext.json"
    chain_path = tmp / "chain.json"
    ext_path.write_text(json.dumps(ext_a), encoding="utf-8")
    chain_path.write_text(json.dumps(chain_a), encoding="utf-8")

    r_m = subprocess.run(
        [sys.executable, str(CI_DIR / "conformance/aauth/mission_export.py"),
         "mission", "--extension", str(ext_path), "--agent", agent_id],
        capture_output=True, text=True, check=False,
    )
    check(r_m.returncode == 0 and json.loads(r_m.stdout)["mission_s256"] == s256_a, "CLI mission subcommand succeeds")

    r_a = subprocess.run(
        [sys.executable, str(CI_DIR / "conformance/aauth/mission_export.py"),
         "audit", "--extension", str(ext_path), "--chain", str(chain_path), "--agent", agent_id],
        capture_output=True, text=True, check=False,
    )
    check(r_a.returncode == 0 and json.loads(r_a.stdout)["headChainHash"] == chain_a[-1]["chainHash"], "CLI audit subcommand succeeds")

    files = []
    for voter, rec in exports.items():
        p = tmp / f"{voter}.json"
        p.write_text(json.dumps(rec), encoding="utf-8")
        files.append(str(p))
    r_c = subprocess.run(
        [sys.executable, str(CI_DIR / "conformance/aauth/mission_export.py"), "compare", *files],
        capture_output=True, text=True, check=False,
    )
    check(r_c.returncode == 0 and json.loads(r_c.stdout)["parity"] == "ok", "CLI compare subcommand passes for 5 voters")

print(f"\naauth-mission-export: {PASS} passed, {FAIL} failed")
sys.exit(0 if FAIL == 0 else 1)
PY
