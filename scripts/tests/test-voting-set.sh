#!/usr/bin/env bash
# The voting set is named once (scripts/lib/voting_set.py). The shell copy must
# carry the same values, and no harness may name its own list of voters.
set -euo pipefail
CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
fails=0
check() { if eval "$2"; then echo "  ok   $1"; else echo "  FAIL $1"; fails=$((fails + 1)); fi; }

echo "voting set"
want="$(python3 -I "$CI_DIR/scripts/lib/voting_set.py")"
got="$(grep -E '^(VOTING_RUNTIMES|DEFAULT_ENGINE_SPEC|QUORUM_NAME)=' "$CI_DIR/scripts/lib/voting_set.sh")"
check "voting_set.sh carries voting_set.py's values" '[ "$want" = "$got" ]'

# shellcheck source=../lib/voting_set.sh
. "$CI_DIR/scripts/lib/voting_set.sh"
check "rust votes" 'is_voting_runtime rust'
check "go votes" 'is_voting_runtime go'
check "ts is not a runtime in the voting set" '! is_voting_runtime ts'

ts_list="$(sed -n "s/^export const RUNTIMES = \\[\\(.*\\)\\] as const;$/\\1/p" "$CI_DIR/e2e/lib/parity-surface.ts" | tr -d "' " | tr , "\\n" | sort | xargs)"
py_list="$(printf "%s\\n" "${VOTING_RUNTIMES[@]}" | sort | xargs)"
check "e2e/lib/parity-surface.ts RUNTIMES is the voting set" '[ -n "$ts_list" ] && [ "$ts_list" = "$py_list" ]'

# A harness that writes out its own voter tuple drifts the next time the set
# changes, which is how the 3-of-3 lists reached a dozen files.
stray="$(cd "$CI_DIR" && git grep -n -E "^(VOTERS|NATIVE_QUORUM) *= *\(" -- '*.py' || true)"
check "no stage defines its own VOTERS or NATIVE_QUORUM tuple" '[ -z "$stray" ]'
[ -z "$stray" ] || printf '       %s\n' "$stray"

[ "$fails" -eq 0 ] && { echo "all ok"; exit 0; }
echo "$fails failure(s)"; exit 1
