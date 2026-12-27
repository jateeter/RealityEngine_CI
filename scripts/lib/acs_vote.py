"""The ACS Guardian vote, as SURFACE_SPEC 1.7.0 defines it (RealityEngine_CI#1175).

The reference the five voters are held to: `POST /api/engine/process` with
`acsVote` decides one hook by the instance's per-call policy (a K7 decision
table, docs/A2A_FRAMEWORK_SPEC.md § 7.1) and returns a CI#929 verdict signed
with the instance's own key. scripts/acs-vote-golden.py writes the vectors in
config/acs-vote-golden.json from this module; the regression's acs-vote stage
recomputes each live verdict with it.
"""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

from jcs import dumps as jcs

POLICY_VERSION = "re-a2a-policy-v0.1"
FORBIDDEN = {"triggerConfig", "severity", "paging", "runbook", "sla", "slaSeconds"}
OPS = {"eq", "ne", "in", "notIn", "prefix", "exists", "absent"}
DISPOSITIONS = {"allow", "deny", "ask"}
# The hooks a per-call policy may name: A2A_FRAMEWORK_SPEC § 7's table.
HOOKS = {
    "steps/sessionStart", "steps/agentTrigger", "steps/userMessage", "steps/turnStart",
    "steps/toolCallRequest", "steps/toolCallResult", "steps/agentResponse", "steps/memoryStore",
    "steps/turnEnd", "steps/sessionEnd",
    "protocols/MCP/initialize", "protocols/MCP/notifications/initialized", "protocols/MCP/ping",
    "protocols/MCP/tools/list", "protocols/MCP/resources/list", "protocols/MCP/prompts/list",
    "protocols/MCP/tools/call", "protocols/MCP/resources/read", "protocols/MCP/prompts/get",
    "protocols/MCP/notifications/resources/updated", "protocols/MCP/notifications/progress",
}


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _pred_errors(node: Any, path: str) -> list[str]:
    if not isinstance(node, dict) or not node:
        return [f"{path}: predicate must be a non-empty object"]
    for k in ("all", "any"):
        if k in node:
            if not isinstance(node[k], list):
                return [f"{path}.{k}: must be a list"]
            return [e for i, ch in enumerate(node[k]) for e in _pred_errors(ch, f"{path}.{k}[{i}]")]
    if "not" in node:
        return _pred_errors(node["not"], f"{path}.not")
    errs = []
    field = node.get("field")
    if not isinstance(field, str) or not field:
        errs.append(f"{path}.field: missing string field")
    elif field.split(".")[0] in FORBIDDEN:
        errs.append(f"{path}: forbidden policy field '{field}'")
    if node.get("op") not in OPS:
        errs.append(f"{path}.op: invalid operator {node.get('op')!r}")
    return errs


def policy_errors(doc: Any) -> list[str]:
    """Every reason an instance refuses the document at boot; [] when it loads."""
    if not isinstance(doc, dict):
        return ["policy document must be a JSON object"]
    errs = []
    if doc.get("policyVersion") != POLICY_VERSION:
        errs.append(f"policyVersion must equal '{POLICY_VERSION}'")
    d = doc.get("default")
    if not isinstance(d, dict) or d.get("disposition") not in ("allow", "deny"):
        errs.append("default.disposition must be 'allow' or 'deny'")
    rules = doc.get("rules")
    if not isinstance(rules, list):
        return errs + ["'rules' must be a list"]
    for i, r in enumerate(rules):
        if not isinstance(r, dict):
            errs.append(f"rules[{i}]: rule must be an object")
            continue
        if r.get("hook") not in HOOKS:
            errs.append(f"rules[{i}].hook: unknown hook {r.get('hook')!r}")
        errs += _pred_errors(r.get("when"), f"rules[{i}].when")
        then = r.get("then")
        if not isinstance(then, dict) or then.get("disposition") not in DISPOSITIONS:
            errs.append(f"rules[{i}].then.disposition must be one of allow, deny, ask")
    return errs


_MISSING = object()


def _lookup(ctx: Any, dotted: str) -> Any:
    cur = ctx
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return _MISSING
        cur = cur[part]
    return cur


def holds(pred: dict, ctx: dict) -> bool:
    if "all" in pred:
        return all(holds(c, ctx) for c in pred["all"])
    if "any" in pred:
        return any(holds(c, ctx) for c in pred["any"])
    if "not" in pred:
        return not holds(pred["not"], ctx)
    op, val = pred["op"], _lookup(ctx, pred["field"])
    if op == "exists":
        return val is not _MISSING
    if op == "absent":
        return val is _MISSING
    if val is _MISSING:
        return False
    target = pred.get("value")
    if op == "eq":
        return jcs(val) == jcs(target)
    if op == "ne":
        return jcs(val) != jcs(target)
    if op == "in":
        return isinstance(target, list) and any(jcs(t) == jcs(val) for t in target)
    if op == "notIn":
        return isinstance(target, list) and all(jcs(t) != jcs(val) for t in target)
    if op == "prefix":
        return isinstance(val, str) and isinstance(target, str) and val.startswith(target)
    raise ValueError(op)


def decide(policy: dict, hook: str, ctx: dict) -> tuple[str, str, str]:
    """(disposition, ruleId, reason): the first rule that matches, else default."""
    for r in policy["rules"]:
        if r["hook"] == hook and holds(r["when"], ctx):
            return r["then"]["disposition"], str(r.get("id", "")), str(r["then"].get("reason", r.get("id", "")))
    d = policy["default"]
    return d["disposition"], "", str(d.get("reason", "default"))


def vote(policy: dict, key_hex: str, instance_uuid: str, acs_vote: dict) -> dict:
    """The acsVerdict an instance returns for one `acsVote` body."""
    obj = lambda k: acs_vote.get(k) if isinstance(acs_vote.get(k), dict) else {}
    ctx = {"hook": acs_vote["hook"], "request": obj("request"), "metadata": obj("metadata"), "caller": obj("caller")}
    disposition, rule_id, reason = decide(policy, ctx["hook"], ctx)
    signed = {
        "voteId": acs_vote["voteId"],
        "instanceUuid": instance_uuid,
        "corpusDigest": sha256_hex(jcs(policy)),
        "contextDigest": sha256_hex(jcs(ctx)),
        "verdict": "allow" if disposition == "allow" else "deny",
        "chainHash": sha256_hex(jcs({"voteId": acs_vote["voteId"], "hook": ctx["hook"],
                                     "disposition": disposition, "ruleId": rule_id})),
    }
    signature = hmac.new(bytes.fromhex(key_hex), jcs(signed).encode("utf-8"), hashlib.sha256).hexdigest()
    return {**signed, "signature": signature, "disposition": disposition, "ruleId": rule_id, "reason": reason}
