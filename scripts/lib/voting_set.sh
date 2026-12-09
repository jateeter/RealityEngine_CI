# shellcheck shell=bash disable=SC2034  # the caller reads these
# The voting set, for shell. scripts/lib/voting_set.py is the authority; this
# file carries the same values (scripts/tests/test-voting-set.sh keeps them
# equal) because a script sourced under /bin/bash 3.2 cannot ask Python.
# docs/QUORUM_CONTRACT.md section 1: the quorum is N-of-N over this set.
VOTING_RUNTIMES=(cpp lsp scala rust go)
DEFAULT_ENGINE_SPEC="cpp:1,lsp:1,scala:1,rust:1,go:1"
QUORUM_NAME="5-of-5"

# is_voting_runtime RUNTIME: success when RUNTIME votes.
is_voting_runtime() {
    local r
    for r in "${VOTING_RUNTIMES[@]}"; do [ "$r" = "$1" ] && return 0; done
    return 1
}
