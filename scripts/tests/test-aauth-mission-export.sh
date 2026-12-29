#!/usr/bin/env bash
# Unit tests for AAUTH-19 (CI#1122): deterministic mission preview, mission_s256,
# K8 audit-chain -> AAuth audit export, fail-closed checks, and N-of-N voter parity.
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
sys.path.append(str(CI_DIR / "scripts" / "lib"))
sys.path.insert(0, str(CI_DIR / "conformance" / "a2a" / "harness"))
sys.path.insert(0, str(CI_DIR / "conformance" / "aauth"))

import jcs  # noqa: E402
import mission_export as me  # noqa: E402
from voting_set import VOTING_RUNTIMES  # noqa: E402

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


def make_chain(
    instance_uuid: str,
    session_key: bytes | None = None,
    disp_step1: str = "allow",
    lamport_base: int = 1,
) -> list[dict]:
    steps = [
        {
            "hook": "steps/sessionStart",
            "disposition": "allow",
            "reason": "session-open",
            "policyDigest": POLICY_DIGEST,
            "klineRef": f"kline:{instance_uuid}:001",
            "clock": {"instance": instance_uuid, "lamport": lamport_base, "step": 1},
            "requestPayload": {"event": "start", "machineId": "ai-document-review-workflow"},
            "entry": {"phase": "start"},
        },
        {
            "hook": "steps/toolCallRequest",
            "disposition": disp_step1,
            "reason": "rule-match" if disp_step1 == "allow" else "denied-by-policy",
            "policyDigest": POLICY_DIGEST,
            "klineRef": f"kline:{instance_uuid}:002",
            "clock": {"instance": instance_uuid, "lamport": lamport_base + 1, "step": 2},
            "requestPayload": {"tool": "read_asset", "assetId": "asset-01"},
            "entry": {"tool": "read_asset"},
        },
        {
            "hook": "steps/sessionEnd",
            "disposition": "allow",
            "reason": "session-close",
            "policyDigest": POLICY_DIGEST,
            "klineRef": f"kline:{instance_uuid}:003",
            "clock": {"instance": instance_uuid, "lamport": lamport_base + 2, "step": 2},
            "requestPayload": {"event": "end"},
            "entry": {"phase": "end"},
        },
    ]
    return jcs.build_audit_chain(steps, session_key=session_key)


# 2. Deterministic mission JSON and mission_s256 regardless of input ordering.
ext_a = make_frame_extension("inst-a", "disp-42", reversed_lists=False)
ext_b = make_frame_extension("inst-b", "disp-42", reversed_lists=True)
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
        "instanceUuid": "inst-disp",
        "dispatchId": "disp-99",
        "envelopeId": "env-99",
        "correlationId": "corr-99",
        "machineId": "health-dispatcher",
        "sequenceIds": ["seq-1"],
        "skill": "re.notify",
        "clock": {"instance": "inst-disp", "lamport": 1, "step": 1},
    },
    "context": {
        "scope": "dispatch",
        "contextId": "re:inst-disp:disp-99",
        "opened": {"instance": "inst-disp", "lamport": 1, "step": 1},
    },
}
m_disp = me.build_mission(dispatch_only)
check("frame" not in m_disp and m_disp["contextScope"] == "dispatch", "dispatch-only mission omits frame")

# 4. K8 audit chain -> AAuth audit export (with HMAC session key verification).
session_key = jcs.derive_session_key(b"test-master-secret-32-bytes-0000", "sess-1")
chain_a = make_chain("inst-a", session_key=session_key)
audit_a = me.export_aauth_audit_record(
    ext_a, chain_a, agent=agent_id, parent_agent=parent_id, session_key=session_key
)
check(audit_a["schemaVersion"] == "re-aauth-audit-v0.1", "audit export declares schemaVersion")
check(audit_a["mission_s256"] == s256_a, "audit export carries matching mission_s256")
check(audit_a["chainLength"] == 3, "audit export records chainLength=3")
check(audit_a["headChainHash"] == chain_a[-1]["chainHash"], "headChainHash matches chain head")
check(audit_a["assetId"] == "asset-01", "frame assetId surfaced at audit record top level")
check(audit_a["parentAgent"] == parent_id, "sub-agent parentAgent preserved")

# 5. Fail-closed checks: tampered chain, bad HMAC, missing clock field, invalid agent id, secret leak.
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

bad_clock_steps = [
    {
        "hook": "steps/sessionStart",
        "disposition": "allow",
        "reason": "session-open",
        "policyDigest": POLICY_DIGEST,
        "klineRef": None,
        "clock": {"instance": "inst-x", "step": 1},  # missing lamport
        "requestPayload": {"event": "start"},
        "entry": {},
    }
]
bad_clock_chain = jcs.build_audit_chain(bad_clock_steps)
expect_error(
    lambda: me.export_aauth_audit_record(ext_a, bad_clock_chain),
    "audit_chain[0].clock.lamport must be a non-negative integer",
    "missing clock.lamport raises MissionExportError (not KeyError)",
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

# 6. N-of-N voting-set deterministic parity (imported from voting_set.py).
# Every voter gets a distinct lamport base, per-instance klineRef, instanceUuid,
# dispatchId, and alternating input list order to prove real per-instance fields
# mask cleanly while logical semantics remain byte-identical.
voters = tuple(f"{r}-1" for r in VOTING_RUNTIMES)
exports = {}
for idx, voter in enumerate(voters):
    ext_v = make_frame_extension(f"uuid-{voter}", f"disp-{voter}-001", reversed_lists=(idx % 2 == 1))
    chain_v = make_chain(f"uuid-{voter}", lamport_base=100 * (idx + 1) + 7)
    exports[voter] = me.export_aauth_audit_record(ext_v, chain_v, agent=agent_id)

verdict_ok = me.compare_exports_parity(exports)
check(
    verdict_ok["agreed"] and verdict_ok["groupCount"] == 1 and verdict_ok["missingVoters"] == [],
    f"{len(voters)}-of-{len(voters)} voters agree despite distinct lamport clocks and klineRefs",
)

# Missing voter fails quorum and names the missing runtime (QUORUM_CONTRACT v2.0).
partial_exports = {k: v for k, v in exports.items() if k != voters[-1]}
verdict_missing = me.compare_exports_parity(partial_exports)
check(
    (not verdict_missing["agreed"]) and verdict_missing["missingVoters"] == [VOTING_RUNTIMES[-1]],
    "missing voter fails quorum and reports missing runtime",
)

# 4-1 split where the first-sorted voter is the odd one out: no reference member
# is assumed; both equivalence groups and all members are reported neutrally.
first_voter = sorted(voters)[0]
split_exports = dict(exports)
split_ext = make_frame_extension(f"uuid-{first_voter}", f"disp-{first_voter}-001", reversed_lists=False)
split_chain = make_chain(f"uuid-{first_voter}", disp_step1="deny", lamport_base=999)
split_exports[first_voter] = me.export_aauth_audit_record(split_ext, split_chain, agent=agent_id)
verdict_split = me.compare_exports_parity(split_exports)
group_member_sets = [set(g["members"]) for g in verdict_split["groups"]]
check(
    (not verdict_split["agreed"])
    and verdict_split["groupCount"] == 2
    and {first_voter} in group_member_sets
    and (set(voters) - {first_voter}) in group_member_sets
    and all("digest" in g and "masked" in g for g in verdict_split["groups"]),
    "4-1 split reports both equivalence groups with digests and no reference voter (#138)",
)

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
    check(r_c.returncode == 0 and json.loads(r_c.stdout)["parity"] == "ok", "CLI compare passes for full voting set")

    r_missing = subprocess.run(
        [sys.executable, str(CI_DIR / "conformance/aauth/mission_export.py"), "compare", *files[:-1]],
        capture_output=True, text=True, check=False,
    )
    check(
        r_missing.returncode == 1 and len(json.loads(r_missing.stderr)["missingVoters"]) == 1,
        "CLI compare fails closed when a voter is missing",
    )

print(f"\naauth-mission-export: {PASS} passed, {FAIL} failed")
sys.exit(0 if FAIL == 0 else 1)
PY
