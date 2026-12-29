"""RFC 8785 JSON Canonicalization Scheme (JCS), SHA-256/HKDF/HMAC signing, and K8 audit chains."""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import math
from typing import Any

GENESIS_PREV_HASH = "0" * 64
RE_A2A_VERSION = "re-a2a-v0.1"
PARITY_MASK = "<MASKED>"
MASKED_FIELDS = frozenset({
    "instanceUuid",
    "dispatchId",
    "envelopeId",
    "correlationId",
    "messageId",
    "contextId",
    "instance",
    "capability",
    "token",
    "aauthToken",
    "aauthAccess",
    "signatureKey",
    "signatureInput",
    "chain_hash",
    "chainHash",
    "signature",
})


def _jcs_number(value: int | float) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise ValueError(f"JCS does not permit non-finite numbers: {value!r}")
    if value == 0.0:
        return "0"
    if value.is_integer() and abs(value) < (1 << 53):
        return str(int(value))
    text = repr(value)
    if "e" in text or "E" in text:
        mantissa, exp = text.lower().split("e", 1)
        exp_num = int(exp)
        sign = "+" if exp_num >= 0 else "-"
        return f"{mantissa}e{sign}{abs(exp_num)}"
    return text


def jcs_dumps(value: Any) -> str:
    """Serialize any JSON-compatible value according to RFC 8785 (JCS)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _jcs_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    if isinstance(value, list):
        return "[" + ",".join(jcs_dumps(item) for item in value) + "]"
    if isinstance(value, dict):
        items = sorted(value.items(), key=lambda kv: str(kv[0]).encode("utf-16-be"))
        parts = [
            f"{json.dumps(str(k), ensure_ascii=False, allow_nan=False)}:{jcs_dumps(v)}"
            for k, v in items
        ]
        return "{" + ",".join(parts) + "}"
    raise TypeError(f"Unsupported type for JCS serialization: {type(value).__name__}")


def jcs_bytes(value: Any) -> bytes:
    """UTF-8 encoded RFC 8785 JCS bytes."""
    return jcs_dumps(value).encode("utf-8")


def sha256_jcs(value: Any) -> str:
    """Lowercase hex SHA-256 digest of JCS(value)."""
    return hashlib.sha256(jcs_bytes(value)).hexdigest()


def hkdf_sha256(ikm: bytes, info: bytes, length: int = 32, salt: bytes = b"") -> bytes:
    """RFC 5869 HKDF-SHA256."""
    actual_salt = salt if salt else (b"\x00" * 32)
    prk = hmac.new(actual_salt, ikm, hashlib.sha256).digest()
    blocks: list[bytes] = []
    prev = b""
    counter = 1
    while sum(len(b) for b in blocks) < length:
        prev = hmac.new(prk, prev + info + bytes([counter]), hashlib.sha256).digest()
        blocks.append(prev)
        counter += 1
    return b"".join(blocks)[:length]


def derive_session_key(master_key: bytes, session_id: str) -> bytes:
    """Derive a per-session 32-byte HMAC key via HKDF-SHA256."""
    info = f"{RE_A2A_VERSION}:session:{session_id}".encode("utf-8")
    return hkdf_sha256(master_key, info=info, length=32)


def hmac_sha256_jcs(key: bytes, value: Any) -> str:
    """Lowercase hex HMAC-SHA256 signature over JCS(value)."""
    return hmac.new(key, jcs_bytes(value), hashlib.sha256).hexdigest()


def sign_instance_verdict(instance_key: bytes, vote_payload: dict[str, Any]) -> str:
    """Sign canonical CI#929 verdict tuple over vote/corpus/context/chain."""
    canonical_tuple = {
        "voteId": vote_payload["voteId"],
        "instanceUuid": vote_payload["instanceUuid"],
        "corpusDigest": vote_payload["corpusDigest"],
        "contextDigest": vote_payload["contextDigest"],
        "verdict": vote_payload["verdict"],
        "chainHash": vote_payload["chainHash"],
    }
    return hmac_sha256_jcs(instance_key, canonical_tuple)


def verify_instance_verdict(
    instance_key: bytes, vote_payload: dict[str, Any], signature_hex: str
) -> bool:
    """Constant-time verification of a signed instance verdict."""
    expected = sign_instance_verdict(instance_key, vote_payload)
    return hmac.compare_digest(expected, str(signature_hex or "").lower())


def mask_for_parity(value: Any) -> Any:
    """Mask per-instance ephemeral fields for N-of-N parity comparison (§ 6.6 / § 8)."""
    cloned = copy.deepcopy(value)
    return _mask_inplace(cloned)


def _mask_inplace(node: Any) -> Any:
    if isinstance(node, list):
        return [_mask_inplace(item) for item in node]
    if isinstance(node, dict):
        masked: dict[str, Any] = {}
        for k, v in node.items():
            if k in MASKED_FIELDS:
                masked[k] = PARITY_MASK
            else:
                masked[k] = _mask_inplace(v)
        return masked
    return node


def build_audit_chain(
    steps: list[dict[str, Any]], session_key: bytes | None = None
) -> list[dict[str, Any]]:
    """Construct an ACS § 8.2/8.6 ContextEntry chain with optional HMAC signatures."""
    chain: list[dict[str, Any]] = []
    prev_hash = GENESIS_PREV_HASH
    for seq, step in enumerate(steps):
        req_hash = sha256_jcs(step["requestPayload"])
        record: dict[str, Any] = {
            "seq": seq,
            "prevHash": prev_hash,
            "requestHash": req_hash,
            "hook": step["hook"],
            "disposition": step["disposition"],
            "reason": step.get("reason", ""),
            "policyDigest": step["policyDigest"],
            "klineRef": step.get("klineRef"),
            "clock": step["clock"],
            "entry": step.get("entry", {}),
        }
        chain_hash = sha256_jcs(record)
        full_entry = dict(record)
        full_entry["chainHash"] = chain_hash
        if session_key is not None:
            full_entry["signature"] = hmac_sha256_jcs(session_key, record)
        chain.append(full_entry)
        prev_hash = chain_hash
    return chain


def verify_audit_chain(
    entries: list[dict[str, Any]], session_key: bytes | None = None
) -> list[str]:
    """Verify hash linking, sequence monotonicity, and signatures of a ContextEntry chain."""
    errors: list[str] = []
    expected_prev = GENESIS_PREV_HASH
    for idx, item in enumerate(entries):
        if item.get("seq") != idx:
            errors.append(f"entry[{idx}]: expected seq={idx}, got {item.get('seq')!r}")
        if item.get("prevHash") != expected_prev:
            errors.append(
                f"entry[{idx}]: prevHash {item.get('prevHash')!r} != {expected_prev!r}"
            )
        core = {
            k: item[k]
            for k in (
                "seq",
                "prevHash",
                "requestHash",
                "hook",
                "disposition",
                "reason",
                "policyDigest",
                "klineRef",
                "clock",
                "entry",
            )
            if k in item
        }
        computed_chain_hash = sha256_jcs(core)
        if item.get("chainHash") != computed_chain_hash:
            errors.append(
                f"entry[{idx}]: chainHash mismatch ({item.get('chainHash')} != {computed_chain_hash})"
            )
        if session_key is not None:
            sig = str(item.get("signature") or "")
            expected_sig = hmac_sha256_jcs(session_key, core)
            if not hmac.compare_digest(sig.lower(), expected_sig):
                errors.append(f"entry[{idx}]: invalid HMAC signature")
        expected_prev = computed_chain_hash
    return errors
