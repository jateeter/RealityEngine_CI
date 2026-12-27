"""Verify the real engines' non-committing ACS votes during certification.

Keys are read by the caller, never included in receipts. All vote inputs are
the public golden examples evaluated against the deployment's actual policy.
"""
from __future__ import annotations

import copy
import hmac
import uuid
from typing import Any, Callable

from acs_vote import policy_errors, vote
from voting_set import VOTING_RUNTIMES


def verify_votes(instances: list[dict], policy: dict, keys: dict,
                 cases: list[dict], request: Callable[..., Any]) -> dict:
    failures = policy_errors(policy)
    runtimes = [i.get("runtime") for i in instances]
    identities = [i.get("instance_uuid") for i in instances]
    if set(runtimes) != set(VOTING_RUNTIMES):
        failures.append("vote verification requires every voting runtime")
    if not all(isinstance(u, str) and u for u in identities) or len(set(identities)) != len(identities):
        failures.append("vote verification requires distinct instance UUIDs")
    if not cases:
        failures.append("vote verification requires nonempty golden cases")
    report: dict = {"status": "failed", "kind": "synthetic-policy-votes", "instances": {}, "failures": failures}
    if failures:
        return report
    prepared_cases = copy.deepcopy(cases)
    for case in prepared_cases:
        case["acsVote"]["voteId"] = "cert-" + str(uuid.uuid4())
    for inst in instances:
        iid, identity = inst["id"], inst["instance_uuid"]
        result = {"status": "failed", "runtime": inst["runtime"], "instanceUuid": identity, "votes": []}
        report["instances"][iid] = result
        try:
            key = keys.get(identity)
            if not isinstance(key, str) or len(key) != 64 or len(bytes.fromhex(key)) != 32:
                raise ValueError("missing or invalid instance signing key")
            base = inst["re_url"].rstrip("/")
            if not base.startswith("https://"):
                raise ValueError("vote verification requires a TLS endpoint")
            before = request("GET", base + "/api/engine/clock")
            dispositions = set()
            for case in prepared_cases:
                body = case["acsVote"]
                expected = vote(policy, key, identity, body)
                actual = request("POST", base + "/api/engine/process", {"acsVote": body})["result"]["acsVerdict"]
                if not isinstance(actual, dict):
                    raise ValueError("engine returned no verdict object")
                mismatched = [k for k, v in expected.items() if k != "signature" and actual.get(k) != v]
                signature = actual.get("signature")
                if not isinstance(signature, str) or not hmac.compare_digest(signature, expected["signature"]):
                    mismatched.append("signature")
                if mismatched:
                    raise ValueError(f"{case['name']}: mismatched verdict fields {', '.join(mismatched)}")
                dispositions.add(expected["disposition"])
                result["votes"].append({"case": case["name"], "verified": True,
                                        **{k: actual[k] for k in expected}})
            after = request("GET", base + "/api/engine/clock")
            # Clock observations themselves may tick Lamport. Committing
            # counters must remain stable; do not claim a stronger invariant.
            counters = lambda c: {k: c[k] for k in ("step", "commit")}
            result["before"], result["after"] = counters(before), counters(after)
            if result["before"] != result["after"]:
                raise ValueError("ACS votes changed committing clock counters")
            if dispositions != {"allow", "deny", "ask"}:
                raise ValueError("golden cases did not exercise allow, deny and ask under the deployed policy")
            result["status"] = "passed"
        except (ValueError, TypeError, KeyError, OSError) as exc:
            failures.append(f"{iid}: {exc}")
    report["status"] = "failed" if failures else "passed"
    return report
