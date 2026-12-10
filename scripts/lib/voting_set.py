"""The voting set: the runtimes whose agreement is a quorum.

docs/QUORUM_CONTRACT.md section 1. This module is the one place the set is
named; every harness that compares runtimes imports it, and
scripts/lib/voting_set.sh is generated from the same values and checked
against them (scripts/tests/test-voting-set.sh).

The quorum is N-of-N over this set: every runtime in it must answer `active`
and agree, or the signature is a disagreement. There is no majority.

History: C++, LSP and Scala voted 3-of-3 from 2026-09-11 (#327). Rust and Go
were promoted from conformance followers on 2026-12-09 (owner, #839), and the
quorum became 5-of-5. Manager's TypeScript PE remains a follower; it is not a
runtime in the instance registry and is never in this set.
"""

from __future__ import annotations

# Order is the order instances are started and reported in. It carries no
# authority: no member is a reference, a baseline or a tie-breaker.
VOTING_RUNTIMES: tuple[str, ...] = ("cpp", "lsp", "scala", "rust", "go")

# One instance of each voter: the default universe for every lane that proves
# parity (regression, the release install, the hosted runs).
DEFAULT_ENGINE_SPEC = ",".join(f"{r}:1" for r in VOTING_RUNTIMES)

# The quorum's name as recorded in derived artifacts (ces-contracts, manifests).
QUORUM_NAME = f"{len(VOTING_RUNTIMES)}-of-{len(VOTING_RUNTIMES)}"


def is_voting_runtime(runtime: str) -> bool:
    return runtime in VOTING_RUNTIMES


if __name__ == "__main__":  # `python3 voting_set.py` prints the shell form
    print(f'VOTING_RUNTIMES=({" ".join(VOTING_RUNTIMES)})')
    print(f'DEFAULT_ENGINE_SPEC="{DEFAULT_ENGINE_SPEC}"')
    print(f'QUORUM_NAME="{QUORUM_NAME}"')
