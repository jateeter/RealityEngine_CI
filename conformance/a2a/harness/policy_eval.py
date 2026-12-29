"""Normative K7 policy validator and evaluator (re-a2a-v0.1)."""

from __future__ import annotations

import copy
from typing import Any

from jcs import jcs_dumps, sha256_jcs

POLICY_VERSION = "re-a2a-policy-v0.1"
FORBIDDEN_FIELD_PREFIXES = (
    "triggerConfig",
    "severity",
    "paging",
    "runbook",
    "sla",
    "slaSeconds",
)
VALID_OPS = frozenset({"eq", "ne", "in", "notIn", "prefix", "exists", "absent"})
HOOK_ALLOWED_DISPOSITIONS: dict[str, frozenset[str]] = {
    "steps/sessionStart": frozenset({"allow", "deny"}),
    "steps/agentTrigger": frozenset({"allow", "deny", "ask", "defer"}),
    "steps/userMessage": frozenset({"allow", "deny", "modify", "ask"}),
    "steps/turnStart": frozenset({"allow", "deny", "ask", "defer"}),
    "steps/toolCallRequest": frozenset({"allow", "deny", "modify", "ask", "defer"}),
    "steps/toolCallResult": frozenset({"allow", "deny"}),
    "steps/agentResponse": frozenset({"allow", "deny"}),
    "steps/memoryStore": frozenset({"allow", "deny"}),
    "steps/turnEnd": frozenset({"allow"}),
    "steps/sessionEnd": frozenset({"allow"}),
}
IMMUTABLE_MODIFY_PREFIXES = (
    "values",
    "sourceMappingId",
    "region",
    "ttl",
    "ttlMs",
    "target",
    "extension",
)
MUTABLE_MODIFY_PREFIXES = ("prompt", "metadata", "toolArgs")


def _extract_fields(node: Any) -> list[str]:
    fields: list[str] = []
    if not isinstance(node, dict):
        return fields
    if "field" in node and isinstance(node["field"], str):
        fields.append(node["field"])
    for key in ("all", "any"):
        if isinstance(node.get(key), list):
            for child in node[key]:
                fields.extend(_extract_fields(child))
    if "not" in node:
        fields.extend(_extract_fields(node["not"]))
    return fields


def _validate_predicate(node: Any, path: str, errors: list[str]) -> None:
    if not isinstance(node, dict) or not node:
        errors.append(f"{path}: predicate must be a non-empty object")
        return
    if "all" in node:
        if not isinstance(node["all"], list):
            errors.append(f"{path}.all: must be a list")
        else:
            for idx, child in enumerate(node["all"]):
                _validate_predicate(child, f"{path}.all[{idx}]", errors)
        return
    if "any" in node:
        if not isinstance(node["any"], list):
            errors.append(f"{path}.any: must be a list")
        else:
            for idx, child in enumerate(node["any"]):
                _validate_predicate(child, f"{path}.any[{idx}]", errors)
        return
    if "not" in node:
        _validate_predicate(node["not"], f"{path}.not", errors)
        return
    field = node.get("field")
    op = node.get("op")
    if not isinstance(field, str) or not field:
        errors.append(f"{path}.field: missing string field")
        return
    top_segment = field.split(".", 1)[0]
    if top_segment in FORBIDDEN_FIELD_PREFIXES:
        errors.append(f"{path}: forbidden policy field {field!r} (invariant 2.3)")
    if op not in VALID_OPS:
        errors.append(f"{path}.op: invalid operator {op!r}")


def validate_policy(policy: Any, *, allow_runtime_modify_check: bool = False) -> list[str]:
    """Validate a K7 policy table document; returns a list of errors (empty = valid)."""
    errors: list[str] = []
    if not isinstance(policy, dict):
        return ["policy document must be a JSON object"]
    if policy.get("policyVersion") != POLICY_VERSION:
        errors.append(f"policyVersion must equal {POLICY_VERSION!r}")
    default_block = policy.get("default")
    if not isinstance(default_block, dict):
        errors.append("missing mandatory 'default' block (policy must be total)")
    else:
        d_disp = default_block.get("disposition")
        if d_disp not in ("allow", "deny"):
            errors.append(f"default.disposition must be 'allow' or 'deny', got {d_disp!r}")
    rules = policy.get("rules")
    if not isinstance(rules, list):
        errors.append("'rules' must be a list")
        return errors
    for idx, rule in enumerate(rules):
        prefix = f"rules[{idx}]"
        if not isinstance(rule, dict):
            errors.append(f"{prefix}: rule must be an object")
            continue
        hook = rule.get("hook")
        allowed = HOOK_ALLOWED_DISPOSITIONS.get(hook)
        if allowed is None:
            errors.append(f"{prefix}.hook: unknown hook {hook!r}")
        _validate_predicate(rule.get("when"), f"{prefix}.when", errors)
        then = rule.get("then")
        if not isinstance(then, dict):
            errors.append(f"{prefix}.then: must be an object")
            continue
        disp = then.get("disposition")
        if allowed is not None and disp not in allowed:
            if not (allow_runtime_modify_check and disp == "modify"):
                errors.append(
                    f"{prefix}.then.disposition: {disp!r} is not allowed on hook {hook!r}"
                )
        if disp == "modify" and not allow_runtime_modify_check:
            for redact_path in then.get("redact") or []:
                root_key = str(redact_path).split(".", 1)[0]
                if root_key in IMMUTABLE_MODIFY_PREFIXES or root_key not in MUTABLE_MODIFY_PREFIXES:
                    errors.append(
                        f"{prefix}.then.redact: path {redact_path!r} violates modify invariance"
                    )
    return errors


def policy_digest(policy: dict[str, Any]) -> str:
    """Compute SHA-256 digest of JCS-canonical policy document."""
    return sha256_jcs(policy)


def _lookup_path(payload: dict[str, Any], dotted_path: str) -> tuple[bool, Any]:
    cur: Any = payload
    for part in dotted_path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _eval_predicate(pred: dict[str, Any], payload: dict[str, Any]) -> bool:
    if "all" in pred:
        return all(_eval_predicate(child, payload) for child in pred["all"])
    if "any" in pred:
        return any(_eval_predicate(child, payload) for child in pred["any"])
    if "not" in pred:
        return not _eval_predicate(pred["not"], payload)

    field = pred["field"]
    if field.split(".", 1)[0] in FORBIDDEN_FIELD_PREFIXES:
        raise ValueError(f"Forbidden field {field!r}")
    op = pred["op"]
    found, val = _lookup_path(payload, field)
    if op == "exists":
        return found
    if op == "absent":
        return not found
    if not found:
        return False
    target = pred.get("value")
    if op == "eq":
        return jcs_dumps(val) == jcs_dumps(target)
    if op == "ne":
        return jcs_dumps(val) != jcs_dumps(target)
    if op == "in":
        if not isinstance(target, list):
            return False
        canon_val = jcs_dumps(val)
        return any(jcs_dumps(item) == canon_val for item in target)
    if op == "notIn":
        if not isinstance(target, list):
            return False
        canon_val = jcs_dumps(val)
        return all(jcs_dumps(item) != canon_val for item in target)
    if op == "prefix":
        return isinstance(val, str) and isinstance(target, str) and val.startswith(target)
    raise ValueError(f"Unsupported operator: {op!r}")


def _redact_path(payload: dict[str, Any], dotted_path: str) -> None:
    parts = dotted_path.split(".")
    cur: Any = payload
    for part in parts[:-1]:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return
    if isinstance(cur, dict) and parts[-1] in cur:
        cur[parts[-1]] = "[REDACTED]"


def _deny_record(
    *,
    hook: str,
    reason: str,
    digest: str,
    request_id: str,
    session_id: str,
    clock: dict[str, Any],
) -> dict[str, Any]:
    return {
        "hook": hook,
        "disposition": "deny",
        "reason": reason,
        "policyDigest": digest,
        "requestId": request_id,
        "sessionId": session_id,
        "clock": clock,
    }


def evaluate_policy(
    policy: dict[str, Any] | None,
    hook: str,
    payload: dict[str, Any],
    *,
    clock: dict[str, Any] | None = None,
    replay_cache: dict[str, set[str]] | None = None,
    now_ms: int | None = None,
    skew_ms: int = 30000,
    defer_max_ms: int = 86400000,
    simulate_error: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Evaluate a K7 governance hook deterministically and fail closed on errors."""
    effective_clock = clock or {"instance": "test-instance", "lamport": 1, "step": 0}
    req = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    request_id = str(req.get("requestId") or payload.get("requestId") or "missing-request-id")
    session_id = str(req.get("sessionId") or payload.get("sessionId") or "missing-session-id")
    effective_payload = copy.deepcopy(payload)

    if policy is None:
        return (
            _deny_record(
                hook=hook,
                reason="missing_policy_fail_closed",
                digest="0" * 64,
                request_id=request_id,
                session_id=session_id,
                clock=effective_clock,
            ),
            effective_payload,
        )

    digest = policy_digest(policy)
    if simulate_error:
        return (
            _deny_record(
                hook=hook,
                reason=simulate_error,
                digest=digest,
                request_id=request_id,
                session_id=session_id,
                clock=effective_clock,
            ),
            effective_payload,
        )

    load_errors = validate_policy(policy, allow_runtime_modify_check=True)
    if load_errors:
        return (
            _deny_record(
                hook=hook,
                reason="invalid_policy_fail_closed",
                digest=digest,
                request_id=request_id,
                session_id=session_id,
                clock=effective_clock,
            ),
            effective_payload,
        )

    if replay_cache is not None:
        nonce = str(req.get("nonce") or "")
        ts_ms = req.get("timestampMs")
        if now_ms is not None and isinstance(ts_ms, (int, float)):
            if abs(now_ms - int(ts_ms)) > skew_ms:
                return (
                    _deny_record(
                        hook=hook,
                        reason="clock_skew",
                        digest=digest,
                        request_id=request_id,
                        session_id=session_id,
                        clock=effective_clock,
                    ),
                    effective_payload,
                )
        seen_ids = replay_cache.setdefault("requestIds", set())
        seen_nonces = replay_cache.setdefault("nonces", set())
        req_key = f"{session_id}:{request_id}"
        nonce_key = f"{session_id}:{nonce}"
        if req_key in seen_ids or (nonce and nonce_key in seen_nonces):
            return (
                _deny_record(
                    hook=hook,
                    reason="replay_detected",
                    digest=digest,
                    request_id=request_id,
                    session_id=session_id,
                    clock=effective_clock,
                ),
                effective_payload,
            )
        seen_ids.add(req_key)
        if nonce:
            seen_nonces.add(nonce_key)

    matched_then: dict[str, Any] | None = None
    try:
        for rule in policy.get("rules", []):
            if rule.get("hook") != hook:
                continue
            if _eval_predicate(rule["when"], effective_payload):
                matched_then = rule["then"]
                break
    except Exception:
        return (
            _deny_record(
                hook=hook,
                reason="evaluation_error_fail_closed",
                digest=digest,
                request_id=request_id,
                session_id=session_id,
                clock=effective_clock,
            ),
            effective_payload,
        )

    decision_src = matched_then or policy["default"]
    disposition = decision_src["disposition"]
    reason = str(decision_src.get("reason") or "")

    allowed = HOOK_ALLOWED_DISPOSITIONS.get(hook, frozenset())
    if disposition == "modify":
        if "modify" not in allowed:
            return (
                _deny_record(
                    hook=hook,
                    reason="modify_unsupported",
                    digest=digest,
                    request_id=request_id,
                    session_id=session_id,
                    clock=effective_clock,
                ),
                effective_payload,
            )
        for path_to_redact in decision_src.get("redact") or []:
            root_key = str(path_to_redact).split(".", 1)[0]
            if root_key in IMMUTABLE_MODIFY_PREFIXES or root_key not in MUTABLE_MODIFY_PREFIXES:
                return (
                    _deny_record(
                        hook=hook,
                        reason="modify_immutable_field_refused",
                        digest=digest,
                        request_id=request_id,
                        session_id=session_id,
                        clock=effective_clock,
                    ),
                    effective_payload,
                )
            _redact_path(effective_payload, str(path_to_redact))

    record: dict[str, Any] = {
        "hook": hook,
        "disposition": disposition,
        "reason": reason,
        "policyDigest": digest,
        "requestId": request_id,
        "sessionId": session_id,
        "clock": effective_clock,
    }
    if disposition == "defer":
        raw_defer = int(decision_src.get("deferMs") or defer_max_ms)
        record["deferMs"] = min(raw_defer, defer_max_ms)
    return record, effective_payload


# The egress pre-send hooks, in the normative order of § 7.3 (RealityEngine_CI#1229).
EGRESS_PRE_SEND_HOOKS = (
    "steps/sessionStart",
    "steps/agentTrigger",
    "steps/userMessage",
    "steps/turnStart",
    "steps/toolCallRequest",
)

# What the dispatch becomes when a pre-send hook stops it (§ 4.3, § 7.3).
_STOP_STATUS = {"deny": "failed", "ask": "parked", "defer": "parked"}


def evaluate_egress_sequence(
    policy: dict[str, Any] | None,
    payload: dict[str, Any],
    *,
    message_id: str,
    clock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """§ 7.3: decide the five pre-send hooks in order against one dispatch payload.

    Each hook's requestId is `<messageId>:<hook>`. `allow` goes on to the next
    hook; `modify` redacts and goes on, and later hooks see the redacted
    payload; `deny`, `ask` and `defer` stop the dispatch at that hook, and no
    later hook is decided. Returns the decision records in order, the outcome
    (`sent`, or the stop's status, hook and reason), and the payload as sent.
    """
    current = copy.deepcopy(payload)
    records: list[dict[str, Any]] = []
    for hook in EGRESS_PRE_SEND_HOOKS:
        hook_payload = copy.deepcopy(current)
        req = dict(hook_payload.get("request") or {})
        req["requestId"] = f"{message_id}:{hook}"
        hook_payload["request"] = req
        rec, eff = evaluate_policy(policy, hook, hook_payload, clock=clock)
        records.append(rec)
        disposition = rec["disposition"]
        if disposition in _STOP_STATUS:
            outcome: dict[str, Any] = {"status": _STOP_STATUS[disposition], "hook": hook,
                                       "disposition": disposition, "reason": rec["reason"]}
            if disposition == "deny":
                outcome["error"] = f"acs:deny:{hook}:{rec['reason']}"
            return {"records": records, "outcome": outcome, "payload": current}
        if disposition == "modify":
            current = eff
    return {"records": records, "outcome": {"status": "sent"}, "payload": current}


_REPLY_STATUS = {
    "TASK_STATE_COMPLETED": ("delivered", None), "completed": ("delivered", None),
    "TASK_STATE_INPUT_REQUIRED": ("parked", None), "input-required": ("parked", None),
    "TASK_STATE_CANCELED": ("failed", "a2a:canceled"), "canceled": ("failed", "a2a:canceled"),
    "TASK_STATE_REJECTED": ("failed", "a2a:rejected"), "rejected": ("failed", "a2a:rejected"),
}


def evaluate_egress_result(
    policy: dict[str, Any] | None,
    reply_state: str,
    *,
    message_id: str,
    dispatch_id: str,
    timestamp_ms: int,
    clock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """§ 7.4: map a reply's task state to the ledger status, then decide
    `steps/toolCallResult` once; anything but `allow` makes the dispatch failed.
    Returns the decision record and the reported status and error.
    """
    status, error = _REPLY_STATUS.get(reply_state, ("failed", f"a2a:failed:{reply_state}"))
    payload = {"request": {"requestId": f"{message_id}:result", "sessionId": dispatch_id,
                           "nonce": "", "timestampMs": timestamp_ms},
               "ledgerStatus": status}
    rec, _ = evaluate_policy(policy, "steps/toolCallResult", payload, clock=clock)
    if rec["disposition"] != "allow":
        status, error = "failed", "acs:deny:steps/toolCallResult"
    out: dict[str, Any] = {"status": status}
    if error:
        out["error"] = error
    return {"record": rec, "result": out}

