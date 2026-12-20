"""One definition of a defined starting state (RealityEngine_CI#211).

`POST {pe}/api/reset` is layer-local: it resets the Perception Engine and does
not touch the Reality Engine's Critical Event Sequence state, its ISRE/OSRE
histories or its step counter. That is the settled contract — every runtime
already implements it, and a PE that reached into the RE would make reset a
cross-service side effect on a surface whose rule is that the PE does not own
the RE. See SURFACE_SPEC.md, "Reset is layer-local".

The consequence is that **a defined starting point costs two calls, and the
obligation is the caller's**. Resetting one half leaves the other holding
whatever earlier traffic armed, and a stage that then compares runtimes is
comparing accumulated history rather than a defined start:

* A PE-only reset produced an apparent 6-event step-0 divergence across three
  runtimes, six of them `isInitial: false`. After a full reset all three agreed
  exactly, with zero non-initial events active — which is the contract. The
  whole divergence was residue (#211).
* The mirror case is just as costly and was live in this repo: stages that reset
  the RE and left PE run state alone, so `globalStep`, the persistent vector and
  the test cursors carried over between stages.

Stated once here because it was previously restated in three stages and omitted
in two, which is how the asymmetry survived. Mirrors `parity_identity.py`: the
rule lives in one place and every probe point applies it.

No HTTP of its own — the caller passes its poster, so this stays testable
without a live universe and each stage keeps its own timeouts and error shape.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

# (status, payload) — the shape every regression stage's poster already returns.
Poster = Callable[[str, Any], tuple[int, Any]]


def reset_pair(
    post: Poster,
    re_url: str | None,
    pe_url: str | None,
    label: str,
    pe_unsupported: bool = False,
    clear_audit: bool = False,
) -> list[str]:
    """Return the engine to a defined starting state. Returns failure strings.

    Both halves are attempted even when the first fails: a partial reset is
    worth reporting in full, and stopping at the first error would leave the
    caller unable to tell "the RE refused" from "the RE refused and so did the
    PE". A missing url is reported rather than skipped silently — a stage that
    thinks it reset and did not is the exact failure this module exists to
    prevent. The one exception is declared, not silent: an instance whose PE
    participation is `unsupported` (a conformance follower with no PE, such as
    RealityEngine_Rust) has no PE half to reset (SURFACE_SPEC.md, "Participation
    States").

    When `clear_audit=True` (RealityEngine_CI#1025), both halves receive
    `?clearAudit=true` and `{"clearAudit": True}` so the RE semantic audit
    buffer and the PE dispatch and localAI invocation ledgers are emptied for a
    clean trace floor, and both replies must report `auditCleared: true`.
    """
    failures: list[str] = []
    suffix = "?clearAudit=true" if clear_audit else ""
    body: dict[str, Any] = {"clearAudit": True} if clear_audit else {}

    if re_url:
        status, payload = post(f"{re_url}/api/engine/reset{suffix}", body)
        if not 200 <= status < 300:
            failures.append(f"{label}: POST /api/engine/reset{suffix} returned {status}")
        elif clear_audit and isinstance(payload, dict) and payload.get("auditCleared") is not True:
            failures.append(
                f"{label}: POST /api/engine/reset{suffix} did not report auditCleared=true "
                f"(got {payload.get('auditCleared')!r})"
            )
    else:
        failures.append(f"{label}: no re_url — RE state was not reset")

    if pe_url:
        status, payload = post(f"{pe_url}/api/reset{suffix}", body)
        if not 200 <= status < 300:
            failures.append(f"{label}: POST /api/reset{suffix} returned {status}")
        elif clear_audit and isinstance(payload, dict) and payload.get("auditCleared") is not True:
            failures.append(
                f"{label}: POST /api/reset{suffix} did not report auditCleared=true "
                f"(got {payload.get('auditCleared')!r})"
            )
    elif not pe_unsupported:
        failures.append(f"{label}: no pe_url — PE run state was not reset")

    return failures


def reset_instances(
    post: Poster,
    instances: Iterable[dict[str, Any]],
    re_key: str = "re",
    pe_key: str = "pe",
    id_key: str = "id",
    clear_audit: bool = False,
) -> list[str]:
    """`reset_pair` across a registry listing. Returns every failure string.

    The url keys are parameters because the stages disagree on them — the
    registry calls them `re_url`/`pe_url` and the parity modules carry them as
    `re`/`pe`. Renaming either would be a wider change than this contract needs.
    """
    failures: list[str] = []
    for instance in instances:
        failures.extend(
            reset_pair(
                post,
                instance.get(re_key),
                instance.get(pe_key),
                str(instance.get(id_key, "<unidentified>")),
                pe_unsupported=instance.get("pe_participation") == "unsupported",
                clear_audit=clear_audit,
            )
        )
    return failures
