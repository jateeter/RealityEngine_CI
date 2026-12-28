# Shared-PE review remediation (V0.0.4)

This successor packet preserves the [original review](historical-review/review-summary.md)
and its confirmed pre-fix observations. The earlier shared-source qualification
packet remains immutable historical evidence. Its bounded pass does not qualify
the additional failing cases identified by non-author automated review.

The fixes cover atomic Scala reply/ownership publication, single-snapshot Source
and zero-cell verification, Rust numeric wire snapshots, empty foreign intervals,
empty attribution, explicit output-oracle assertions and Scala refusal regressions.
The native runner adds all-five HTTP probes and actual PE restart between readbacks.

## Fresh execution

The [fresh run](fresh-run/summary.json) passes **166 checks**: 33 named cases
per voter plus one completion check; 25 numeric measures agree 5-of-5 and 55
native HTTP refusals return exactly the expected 409 response. All task-owned
children stopped. The declared output oracle is now asserted on every push.
The five actual PE restarts between Source and state reads all remain HOLD,
without inventing a READY/fence receipt. See [evidence index](evidence.json) and
[repository validation](repository-validation.json) for hashes, exact native
heads, counts and exclusions. Eleven shared receiver and three matrix tests pass.

The first remediation run failed because its test transport wrapper omitted the
pinned-peer attribute. The receiver correctly refused it before restarting.
[That attempt](failed-harness-attempt/summary.json) and its executed harness are
preserved; the successor adds the attribute and exercises the actual restart.
Initial restricted-sandbox build attempts could not access caches or bind test
ports; authorized reruns passed. Lisp oracle parity was skipped (no oracle set),
and 30 Rust corpus cases lacked declared oracles; neither is counted as proof.

## Fresh review

Fresh exact-head automated non-author review is pending. API requests returned
success without a new review-request/work-started event; success is not a review.
The earlier changes-recommended reviews remain preserved and are not approval.
No approval or organizational certification is inferred. V0.0.3 stays closed;
remaining Mosquitto, production authorization and domain-admission work stays open.
