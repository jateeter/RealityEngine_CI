#!/usr/bin/env bash
# stopUniverse.sh's stop_asset_stack stops the asset storage stack whichever
# checkout started it (#1170; owner, 2026-12-25).
#
# --assets writes .universe-assets in the CI checkout that started the
# universe; a regression run's is its run worktree, so a stop from the
# operator checkout found no stamp and left the stack holding the release
# ports (13443, 13444) that the next containerized run's preflight refused.
#
# The function is taken from stopUniverse.sh and run against a stub docker on
# PATH that records each call; no container is touched. Volumes are kept in
# every case: no call may carry -v or --volumes.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

PASS=0; FAIL=0
check() { if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1)); else echo "  FAIL: $3 (expected '$2', got '$1')"; FAIL=$((FAIL+1)); fi; }

# The function under test, verbatim from stopUniverse.sh.
sed -n '/^ASSETS_PROJECT=/p; /^stop_asset_stack() {/,/^}/p' "$CI_DIR/stopUniverse.sh" > "$TMP/fn.sh"
grep -q '^stop_asset_stack() {' "$TMP/fn.sh" || { echo "stop_asset_stack not found in stopUniverse.sh"; exit 1; }

# The stub docker: `ps -q` answers $STUB_IDS, `inspect` answers $STUB_WORKDIR,
# and every call is logged with the directory it ran in.
mkdir -p "$TMP/bin"
cat > "$TMP/bin/docker" <<'EOF'
#!/usr/bin/env bash
echo "$PWD|$*" >> "$STUB_LOG"
case "$1" in
  ps) [ -n "${STUB_IDS:-}" ] && printf '%s\n' "$STUB_IDS" ;;
  inspect) printf '%s\n' "${STUB_WORKDIR:-}" ;;
  compose) exit 0 ;;
esac
exit 0
EOF
chmod +x "$TMP/bin/docker"

run_case() {  # <name> -> leaves $TMP/<name>.log
  local name="$1"
  : > "$TMP/$name.log"
  (
    export PATH="$TMP/bin:$PATH" STUB_LOG="$TMP/$name.log"
    # Called from the sourced function, which shellcheck cannot see.
    # shellcheck disable=SC2329
    info() { :; }
    # shellcheck disable=SC2329
    ok() { :; }
    # shellcheck disable=SC2329
    fail() { echo "FAIL-CALLED $*" >> "$STUB_LOG"; }
    CI_DIR="$TMP/$name-ci"; mkdir -p "$CI_DIR"
    export RE_SECRETS_DIR="$TMP/secrets"
    [ -n "${STAMP_DIR:-}" ] && printf '%s\n' "$STAMP_DIR" > "$CI_DIR/.universe-assets"
    # shellcheck disable=SC1091
    source "$TMP/fn.sh"
    stop_asset_stack
    [ -f "$CI_DIR/.universe-assets" ] && echo "STAMP-LEFT" >> "$STUB_LOG"
    true
  )
}
downs() { grep -c '|compose.*down' "$TMP/$1.log" || true; }

STACK="$TMP/localAssetStorageStack"; mkdir -p "$STACK"; touch "$STACK/docker-compose.yml"

echo "== stamped: the stack this checkout started"
STAMP_DIR="$STACK" STUB_IDS="" STUB_WORKDIR="" run_case stamped
check "$(downs stamped)" 1 "one compose down"
check "$(grep '|compose' "$TMP/stamped.log" | cut -d'|' -f1)" "$STACK" "run in the stamped directory"
check "$(grep -c 'STAMP-LEFT' "$TMP/stamped.log" || true)" 0 "stamp removed"

echo "== unstamped, running, its checkout present (a regression run worktree)"
STAMP_DIR="" STUB_IDS="abc123" STUB_WORKDIR="$STACK" run_case worktree
check "$(downs worktree)" 1 "one compose down"
check "$(grep '|compose' "$TMP/worktree.log" | cut -d'|' -f1)" "$STACK" "run in the container's working_dir"
check "$(grep -c -- '--filter label=com.docker.compose.project=localassetstoragestack' "$TMP/worktree.log" || true)" 1 "found by its compose project"

echo "== unstamped, running, its checkout gone (a pruned run)"
STAMP_DIR="" STUB_IDS="abc123" STUB_WORKDIR="$TMP/pruned/localAssetStorageStack" run_case pruned
check "$(downs pruned)" 1 "one compose down"
check "$(grep -c '|compose -p localassetstoragestack down' "$TMP/pruned.log" || true)" 1 "down by project name"

echo "== unstamped, nothing running"
STAMP_DIR="" STUB_IDS="" STUB_WORKDIR="" run_case idle
check "$(downs idle)" 0 "no compose call"

echo "== no case removes volumes"
check "$(cat "$TMP"/*.log | grep '|compose' | grep -cE -- ' -v( |$)|--volumes' || true)" 0 "no -v / --volumes"
check "$(cat "$TMP"/*.log | grep -c 'FAIL-CALLED' || true)" 0 "no failure reported"

echo
echo "stop-asset-stack: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
