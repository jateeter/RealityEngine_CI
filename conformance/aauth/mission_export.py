#!/usr/bin/env python3
"""AAUTH-19: Local mission preview (dispatch/frame -> mission JSON + mission_s256)
and deterministic AAuth audit export from K8 ContextEntry chains.

Claim boundary: local preview aligned with AAuth Protocol 1.0 draft 00
(self-tested). Person-Server mission approval and Supervision binding belong to
v0.0.5 (AAUTH-27, AAUTH-28).
"""

from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

# Reuse canonical RFC 8785 JCS, K8 audit-chain verifier, and the single-source
# voting set (QUORUM_CONTRACT.md v2.0). Keep _A2A_HARNESS ahead of _SCRIPTS_LIB
# so conformance/a2a/harness/jcs.py is resolved rather than scripts/lib/jcs.py.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_CONFORMANCE_ROOT = _REPO_ROOT / "conformance"
_A2A_HARNESS = _CONFORMANCE_ROOT / "a2a" / "harness"
_SCRIPTS_LIB = _REPO_ROOT / "scripts" / "lib"
if str(_SCRIPTS_LIB) not in sys.path:
    sys.path.append(str(_SCRIPTS_LIB))
if str(_A2A_HARNESS) not in sys.path:
    sys.path.insert(0, str(_A2A_HARNESS))

from jcs import (  # noqa: E402
    PARITY_MASK,
    jcs_bytes,
    jcs_dumps,
    sha256_jcs,
    verify_audit_chain,
)
from voting_set import VOTING_RUNTIMES  # noqa: E402

MISSION_SCHEMA_VERSION = "re-aauth-mission-v0.1"
AUDIT_SCHEMA_VERSION = "re-aauth-audit-v0.1"

# Agent identifier, AAuth draft 00 §5.2 / §11.1.1 (graded by the AAUTH-03
# community vectors, conformance/aauth/vendor/): `aauth:<local>@<domain>`. The
# local part is case-sensitive [A-Za-z0-9._-], optionally `+<discriminator>` for
# a sub-agent (both sides non-empty), 1-255 characters in all. The domain is a
# server identifier host: lowercase LDH labels of 1-63 characters, no leading or
# trailing hyphen, no empty label, no scheme, port or path.
_LOCAL_RE = re.compile(r"[A-Za-z0-9._-]+(?:\+[A-Za-z0-9._-]+)?")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN_RE = re.compile(rf"{_LABEL}(?:\.{_LABEL})*")
AAUTH_LOCAL_MAX = 255
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
BEARER_LEAK_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}")

ALLOWED_PROFILES = frozenset({"dispatch", "frame"})
ALLOWED_SCOPES = frozenset({"frame", "continuation", "span", "dispatch"})
ALLOWED_DISPOSITIONS = frozenset({"allow", "deny", "ask", "defer", "modify"})

# Keys that must never leak into exported AAuth mission/audit records.
FORBIDDEN_SECRET_KEYS = frozenset({
    "authorization",
    "bearer",
    "capability",
    "privatekey",
    "private_key",
    "secret",
    "token",
})


class MissionExportError(ValueError):
    """Fail-closed error raised on invalid extension, broken chain, or secret leak."""


def _is_aauth_identifier(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith("aauth:"):
        return False
    local, sep, domain = value[len("aauth:"):].rpartition("@")
    return (
        bool(sep)
        and 0 < len(local) <= AAUTH_LOCAL_MAX
        and _LOCAL_RE.fullmatch(local) is not None
        and _DOMAIN_RE.fullmatch(domain) is not None
    )


def validate_aauth_identifier(value: str, label: str = "agent") -> str:
    if not _is_aauth_identifier(value):
        raise MissionExportError(
            f"{label} must match aauth:<local>@<domain>, got {value!r}"
        )
    return value


def _require_nonempty_str(obj: dict[str, Any], key: str, path: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise MissionExportError(f"{path}.{key} must be a non-empty string")
    return val


def _require_nonneg_int(obj: dict[str, Any], key: str, path: str) -> int:
    val = obj.get(key)
    if not isinstance(val, int) or isinstance(val, bool) or val < 0:
        raise MissionExportError(f"{path}.{key} must be a non-negative integer")
    return val


def _assert_no_secret_leak(node: Any, path: str = "$") -> None:
    """Fail closed if input carries bearer credentials or private JWK material."""
    if isinstance(node, dict):
        # Detect private JWK member `d` alongside `kty`.
        if "kty" in node and "d" in node:
            raise MissionExportError(f"{path}: private JWK member 'd' is forbidden")
        for k, v in node.items():
            kl = str(k).lower()
            if kl in FORBIDDEN_SECRET_KEYS and v not in (None, "", PARITY_MASK):
                raise MissionExportError(f"{path}.{k}: secret/credential field is forbidden")
            _assert_no_secret_leak(v, f"{path}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_no_secret_leak(item, f"{path}[{idx}]")
    elif isinstance(node, str):
        if BEARER_LEAK_RE.search(node):
            raise MissionExportError(f"{path}: raw Bearer credential is forbidden")


def _canonical_asset_refs(items: Any, path: str) -> list[dict[str, str]]:
    if not isinstance(items, list):
        raise MissionExportError(f"{path} must be a list")
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for idx, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise MissionExportError(f"{path}[{idx}] must be an object")
        uri = _require_nonempty_str(raw, "uri", f"{path}[{idx}]")
        rev = _require_nonempty_str(raw, "revision", f"{path}[{idx}]")
        digest = _require_nonempty_str(raw, "sha256", f"{path}[{idx}]").lower()
        if not HEX64_RE.match(digest):
            raise MissionExportError(f"{path}[{idx}].sha256 must be 64 lowercase hex chars")
        key = (uri, rev, digest)
        if key in seen:
            continue
        seen.add(key)
        out.append({"uri": uri, "revision": rev, "sha256": digest})
    out.sort(key=lambda r: (r["uri"], r["revision"], r["sha256"]))
    return out


def build_mission(
    extension: dict[str, Any],
    *,
    agent: str | None = None,
) -> dict[str, Any]:
    """Deterministically project a re-a2a-v0.1 extension (dispatch + optional frame)
    into a canonical AAuth mission JSON document (re-aauth-mission-v0.1).
    """
    if not isinstance(extension, dict):
        raise MissionExportError("extension must be a JSON object")
    _assert_no_secret_leak(extension, "extension")

    raw_profile = extension.get("profile")
    if not isinstance(raw_profile, list) or not raw_profile:
        raise MissionExportError("extension.profile must be a non-empty list")
    profile = sorted(set(str(p) for p in raw_profile))
    if not set(profile).issubset(ALLOWED_PROFILES):
        raise MissionExportError(f"extension.profile contains unknown entries: {profile!r}")

    dispatch = extension.get("dispatch")
    if not isinstance(dispatch, dict):
        raise MissionExportError("extension.dispatch must be an object")
    context = extension.get("context")
    if not isinstance(context, dict):
        raise MissionExportError("extension.context must be an object")

    mission_id = _require_nonempty_str(dispatch, "dispatchId", "extension.dispatch")
    machine_id = _require_nonempty_str(dispatch, "machineId", "extension.dispatch")
    skill = _require_nonempty_str(dispatch, "skill", "extension.dispatch")

    raw_seqs = dispatch.get("sequenceIds")
    if not isinstance(raw_seqs, list) or any(
        not isinstance(s, str) or not s.strip() for s in raw_seqs
    ):
        raise MissionExportError("extension.dispatch.sequenceIds must be a list of non-empty strings")
    sequence_ids = sorted(set(raw_seqs))

    scope = _require_nonempty_str(context, "scope", "extension.context")
    if scope not in ALLOWED_SCOPES:
        raise MissionExportError(f"extension.context.scope invalid: {scope!r}")
    context_id = _require_nonempty_str(context, "contextId", "extension.context")

    mission: dict[str, Any] = {
        "schemaVersion": MISSION_SCHEMA_VERSION,
        "missionId": mission_id,
        "profile": profile,
        "contextScope": scope,
        "contextId": context_id,
        "machineId": machine_id,
        "sequenceIds": sequence_ids,
        "skill": skill,
    }

    if agent is not None:
        mission["agent"] = validate_aauth_identifier(agent, "agent")

    raw_frame = extension.get("frame")
    if raw_frame is not None:
        if not isinstance(raw_frame, dict):
            raise MissionExportError("extension.frame must be an object")
        cont = raw_frame.get("continuation")
        if not isinstance(cont, dict):
            raise MissionExportError("extension.frame.continuation must be an object")
        generation = _require_nonneg_int(cont, "generation", "extension.frame.continuation")

        frame_obj: dict[str, Any] = {
            "assetId": _require_nonempty_str(raw_frame, "assetId", "extension.frame"),
            "delimiter": _require_nonempty_str(raw_frame, "delimiter", "extension.frame"),
            "action": _require_nonempty_str(raw_frame, "action", "extension.frame"),
            "continuationId": _require_nonempty_str(cont, "continuationId", "extension.frame.continuation"),
            "generation": generation,
            "onStale": _require_nonempty_str(cont, "onStale", "extension.frame.continuation"),
            "documents": _canonical_asset_refs(raw_frame.get("documents"), "extension.frame.documents"),
        }

        if raw_frame.get("upstreamRefs") is not None:
            frame_obj["upstreamRefs"] = _canonical_asset_refs(
                raw_frame["upstreamRefs"], "extension.frame.upstreamRefs"
            )

        cap_scope = raw_frame.get("capabilityScope")
        if isinstance(cap_scope, dict) and isinstance(cap_scope.get("scopes"), list):
            scopes = sorted(
                set(str(s) for s in cap_scope["scopes"] if isinstance(s, str) and s.strip())
            )
            frame_obj["scopes"] = scopes

        case_keys = raw_frame.get("caseKeys")
        if isinstance(case_keys, dict) and case_keys:
            if any(not isinstance(k, str) or not isinstance(v, str) for k, v in case_keys.items()):
                raise MissionExportError("extension.frame.caseKeys must map strings to strings")
            frame_obj["caseKeys"] = {k: case_keys[k] for k in sorted(case_keys)}

        mission["frame"] = frame_obj

    return mission


def compute_mission_s256(mission: dict[str, Any]) -> str:
    """Compute mission_s256 = unpadded base64url(SHA-256(JCS(mission)))."""
    digest = hashlib.sha256(jcs_bytes(mission)).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def export_aauth_audit_record(
    extension: dict[str, Any],
    audit_chain: list[dict[str, Any]],
    *,
    agent: str | None = None,
    parent_agent: str | None = None,
    session_key: bytes | None = None,
) -> dict[str, Any]:
    """Verify a K8 ContextEntry audit chain and export a deterministic AAuth
    audit record bound to mission_s256.
    """
    if not isinstance(audit_chain, list) or not audit_chain:
        raise MissionExportError("audit_chain must be a non-empty list")
    _assert_no_secret_leak(audit_chain, "audit_chain")

    chain_errors = verify_audit_chain(audit_chain, session_key=session_key)
    if chain_errors:
        raise MissionExportError("audit chain verification failed: " + "; ".join(chain_errors))

    mission = build_mission(extension, agent=agent)
    mission_s256 = compute_mission_s256(mission)

    if parent_agent is not None:
        validate_aauth_identifier(parent_agent, "parent_agent")
        if agent is None:
            raise MissionExportError("parent_agent requires agent to be set")
        if parent_agent == agent:
            raise MissionExportError("parent_agent must differ from agent")

    policy_digest = str(audit_chain[0].get("policyDigest") or "").lower()
    if not HEX64_RE.match(policy_digest):
        raise MissionExportError(f"invalid policyDigest in audit chain: {policy_digest!r}")

    exported_entries: list[dict[str, Any]] = []
    for idx, item in enumerate(audit_chain):
        if not isinstance(item, dict):
            raise MissionExportError(f"audit_chain[{idx}] must be an object")
        item_pd = str(item.get("policyDigest") or "").lower()
        if item_pd != policy_digest:
            raise MissionExportError(
                f"audit_chain[{idx}].policyDigest {item_pd!r} differs from root {policy_digest!r}"
            )
        disp = str(item.get("disposition") or "")
        if disp not in ALLOWED_DISPOSITIONS:
            raise MissionExportError(f"audit_chain[{idx}].disposition invalid: {disp!r}")
        clock = item.get("clock")
        if not isinstance(clock, dict):
            raise MissionExportError(f"audit_chain[{idx}].clock must be an object")
        exported_entries.append({
            "seq": _require_nonneg_int(item, "seq", f"audit_chain[{idx}]"),
            "hook": _require_nonempty_str(item, "hook", f"audit_chain[{idx}]"),
            "disposition": disp,
            "reason": str(item.get("reason") or ""),
            "requestHash": _require_nonempty_str(item, "requestHash", f"audit_chain[{idx}]").lower(),
            "prevHash": _require_nonempty_str(item, "prevHash", f"audit_chain[{idx}]").lower(),
            "chainHash": _require_nonempty_str(item, "chainHash", f"audit_chain[{idx}]").lower(),
            "klineRef": item.get("klineRef"),
            "clock": {
                "instance": _require_nonempty_str(clock, "instance", f"audit_chain[{idx}].clock"),
                "lamport": _require_nonneg_int(clock, "lamport", f"audit_chain[{idx}].clock"),
                "step": _require_nonneg_int(clock, "step", f"audit_chain[{idx}].clock"),
            },
        })

    record: dict[str, Any] = {
        "schemaVersion": AUDIT_SCHEMA_VERSION,
        "missionId": mission["missionId"],
        "mission_s256": mission_s256,
        "mission": mission,
        "contextScope": mission["contextScope"],
        "contextId": mission["contextId"],
        "machineId": mission["machineId"],
        "skill": mission["skill"],
        "policyDigest": policy_digest,
        "chainLength": len(exported_entries),
        "headChainHash": exported_entries[-1]["chainHash"],
        "entries": exported_entries,
    }
    if agent is not None:
        record["agent"] = agent
    if parent_agent is not None:
        record["parentAgent"] = parent_agent
    if "frame" in mission:
        record["assetId"] = mission["frame"]["assetId"]
    return record


def mask_export_for_parity(record: dict[str, Any]) -> dict[str, Any]:
    """Mask per-instance ephemeral fields on an exported AAuth audit record (or
    mission preview) so exports from independent voting instances can be
    compared byte-for-byte in RFC 8785 JCS form.

    Masks instance-local identifiers (`missionId`, dispatch-scoped `contextId`,
    chain hashes, `clock.instance`, `clock.lamport`, and non-null per-instance
    `klineRef`) while preserving logical mission structure, `clock.step`,
    `hook`, `disposition`, `reason`, `requestHash`, and `policyDigest`.
    """
    cloned = copy.deepcopy(record)

    # Mask mission-level per-instance IDs and recompute canonical digest over
    # the masked mission so mission_s256 itself is parity-comparable.
    if "mission" in cloned and isinstance(cloned["mission"], dict):
        m = cloned["mission"]
        m["missionId"] = PARITY_MASK
        if m.get("contextScope") == "dispatch":
            m["contextId"] = PARITY_MASK
        cloned["missionId"] = PARITY_MASK
        if cloned.get("contextScope") == "dispatch":
            cloned["contextId"] = PARITY_MASK
        cloned["mission_s256"] = compute_mission_s256(m)
    elif cloned.get("schemaVersion") == MISSION_SCHEMA_VERSION:
        cloned["missionId"] = PARITY_MASK
        if cloned.get("contextScope") == "dispatch":
            cloned["contextId"] = PARITY_MASK

    if "headChainHash" in cloned:
        cloned["headChainHash"] = PARITY_MASK
    if isinstance(cloned.get("entries"), list):
        for entry in cloned["entries"]:
            if not isinstance(entry, dict):
                continue
            if "prevHash" in entry:
                entry["prevHash"] = PARITY_MASK
            if "chainHash" in entry:
                entry["chainHash"] = PARITY_MASK
            if entry.get("klineRef") is not None:
                entry["klineRef"] = PARITY_MASK
            if isinstance(entry.get("clock"), dict):
                if "instance" in entry["clock"]:
                    entry["clock"]["instance"] = PARITY_MASK
                if "lamport" in entry["clock"]:
                    entry["clock"]["lamport"] = PARITY_MASK

    return cloned


def _runtime_of(instance_id: str) -> str:
    """Extract the runtime prefix from an instance id (e.g. 'cpp-1' -> 'cpp')."""
    return instance_id.split("-", 1)[0]


def compare_exports_parity(
    exports_by_engine: dict[str, dict[str, Any]],
    *,
    expected_runtimes: tuple[str, ...] = VOTING_RUNTIMES,
) -> dict[str, Any]:
    """Verify N-of-N quorum agreement across the voting set (QUORUM_CONTRACT v2.0).

    - No voter is treated as a reference or baseline (#138 rule).
    - Every runtime in `expected_runtimes` must be present; any missing voter
      fails quorum with `missingVoters`.
    - Exports are partitioned into equivalence groups by masked RFC 8785 JCS.
      A split carries every group's member list and masked digest (plus masked
      emission) without singling out any member as ground truth.
    """
    if not isinstance(exports_by_engine, dict) or not exports_by_engine:
        raise MissionExportError("compare_exports_parity requires a non-empty mapping of engine exports")

    present_runtimes = {_runtime_of(name) for name in exports_by_engine}
    missing = [r for r in expected_runtimes if r not in present_runtimes]

    groups_by_jcs: dict[str, dict[str, Any]] = {}
    for name in sorted(exports_by_engine):
        masked = mask_export_for_parity(exports_by_engine[name])
        canonical = jcs_dumps(masked)
        group = groups_by_jcs.get(canonical)
        if group is None:
            group = {
                "digest": sha256_jcs(masked),
                "members": [],
                "masked": masked,
            }
            groups_by_jcs[canonical] = group
        group["members"].append(name)

    groups = sorted(
        groups_by_jcs.values(),
        key=lambda g: (g["digest"], g["members"]),
    )
    agreed = (len(missing) == 0) and (len(groups) == 1)
    return {
        "agreed": agreed,
        "expectedRuntimes": list(expected_runtimes),
        "presentEngines": sorted(exports_by_engine.keys()),
        "missingVoters": missing,
        "groupCount": len(groups),
        "groups": groups,
    }


def _cmd_mission(args: argparse.Namespace) -> int:
    ext = json.loads(Path(args.extension).read_text(encoding="utf-8"))
    mission = build_mission(ext, agent=args.agent)
    out = {"mission": mission, "mission_s256": compute_mission_s256(mission)}
    sys.stdout.write(jcs_dumps(out) + "\n")
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    ext = json.loads(Path(args.extension).read_text(encoding="utf-8"))
    chain = json.loads(Path(args.chain).read_text(encoding="utf-8"))
    rec = export_aauth_audit_record(
        ext,
        chain,
        agent=args.agent,
        parent_agent=args.parent_agent,
    )
    sys.stdout.write(jcs_dumps(rec) + "\n")
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    exports: dict[str, dict[str, Any]] = {}
    for p in args.files:
        path = Path(p)
        exports[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    verdict = compare_exports_parity(exports)
    summary = {
        "parity": "ok" if verdict["agreed"] else "disagreement",
        "expectedRuntimes": verdict["expectedRuntimes"],
        "presentEngines": verdict["presentEngines"],
        "missingVoters": verdict["missingVoters"],
        "groups": [
            {"digest": g["digest"], "members": g["members"]}
            for g in verdict["groups"]
        ],
    }
    if not verdict["agreed"]:
        sys.stderr.write(json.dumps(summary) + "\n")
        return 1
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AAUTH-19 mission preview and audit exporter")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_m = sub.add_parser("mission", help="Project an A2A extension to canonical mission JSON + mission_s256")
    p_m.add_argument("--extension", required=True, help="Path to re-a2a-v0.1 extension JSON")
    p_m.add_argument("--agent", default=None, help="Optional AAuth agent identifier (aauth:local@domain)")
    p_m.set_defaults(func=_cmd_mission)

    p_a = sub.add_parser("audit", help="Export an AAuth audit record from an extension and K8 ContextEntry chain")
    p_a.add_argument("--extension", required=True, help="Path to re-a2a-v0.1 extension JSON")
    p_a.add_argument("--chain", required=True, help="Path to K8 ContextEntry audit chain JSON array")
    p_a.add_argument("--agent", default=None, help="Optional AAuth agent identifier")
    p_a.add_argument("--parent-agent", default=None, help="Optional parent AAuth agent identifier for clones")
    p_a.set_defaults(func=_cmd_audit)

    p_c = sub.add_parser("compare", help="Verify N-of-N voting-set parity across exported AAuth audit records")
    p_c.add_argument("files", nargs="+", help="Exported audit JSON files (one per voter)")
    p_c.set_defaults(func=_cmd_compare)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except MissionExportError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
