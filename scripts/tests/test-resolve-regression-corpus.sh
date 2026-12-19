#!/usr/bin/env bash
# Unit tests for scripts/lib/resolve-regression-corpus.sh (RealityEngine_CI#1024).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CI_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
HELPER="$CI_ROOT/scripts/lib/resolve-regression-corpus.sh"

TMP="$(mktemp -d "${TMPDIR:-/tmp}/test-rrc.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

git_commit() {
  local dir="$1" msg="$2"
  GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.com \
  GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.com \
    git -C "$dir" commit --quiet -m "$msg"
}

# Build synthetic upstream CI and Machines git repos.
mkdir -p "$TMP/up/ci/config" "$TMP/up/machines/machines/domains/a" "$TMP/up/machines/machines/domains/b"
git -C "$TMP/up/ci" init --quiet -b main
printf '# synthetic manifest\ndomains/a/M1.json\nrag_corrective_cycle.json\n' > "$TMP/up/ci/config/regression-corpus.txt"
git -C "$TMP/up/ci" add config/regression-corpus.txt
git_commit "$TMP/up/ci" "init manifest"
CI_SHA="$(git -C "$TMP/up/ci" rev-parse --short=12 HEAD)"

git -C "$TMP/up/machines" init --quiet -b main
printf '{"name":"M1"}\n' > "$TMP/up/machines/machines/domains/a/M1.json"
printf '{"name":"M2"}\n' > "$TMP/up/machines/machines/domains/b/M2.json"
printf '{}\n' > "$TMP/up/machines/semantics-manifest.json"
git -C "$TMP/up/machines" add .
git_commit "$TMP/up/machines" "init machines"
M_SHA="$(git -C "$TMP/up/machines" rev-parse --short=12 HEAD)"

# 1. Step 3: no siblings -> fetches current upstream manifest & named files.
EMPTY_WS="$TMP/empty_ws"
mkdir -p "$EMPTY_WS"
eval "$(
  RE_CORPUS_MANIFEST="" RE_MACHINES_DIR="" \
  RE_UPSTREAM_CI_REPO="$TMP/up/ci" \
  RE_UPSTREAM_MACHINES_REPO="$TMP/up/machines" \
  bash "$HELPER" --workspace "$EMPTY_WS"
)"
[ "$RESOLVED_MANIFEST_SOURCE" = "upstream:$CI_SHA" ] || { echo "FAIL step3 manifest source: $RESOLVED_MANIFEST_SOURCE" >&2; exit 1; }
[ "$RESOLVED_CORPUS_SOURCE" = "upstream:$M_SHA" ] || { echo "FAIL step3 corpus source: $RESOLVED_CORPUS_SOURCE" >&2; exit 1; }
[ "$RESOLVED_FILE_COUNT" = "1" ] || { echo "FAIL step3 file count: $RESOLVED_FILE_COUNT" >&2; exit 1; }
[ "$RESOLVED_EXCLUDED_COUNT" = "1" ] || { echo "FAIL step3 excluded count: $RESOLVED_EXCLUDED_COUNT" >&2; exit 1; }
[ -n "$RESOLVED_TMP_ROOT" ] && rm -rf "$RESOLVED_TMP_ROOT"

# 2. Upstream manifest update changes next run with no edit to helper.
printf 'domains/a/M1.json\ndomains/b/M2.json\n' > "$TMP/up/ci/config/regression-corpus.txt"
git -C "$TMP/up/ci" add config/regression-corpus.txt
git_commit "$TMP/up/ci" "add M2"
eval "$(
  RE_CORPUS_MANIFEST="" RE_MACHINES_DIR="" \
  RE_UPSTREAM_CI_REPO="$TMP/up/ci" \
  RE_UPSTREAM_MACHINES_REPO="$TMP/up/machines" \
  bash "$HELPER" --workspace "$EMPTY_WS"
)"
[ "$RESOLVED_FILE_COUNT" = "2" ] || { echo "FAIL upstream growth file count: $RESOLVED_FILE_COUNT" >&2; exit 1; }
[ -n "$RESOLVED_TMP_ROOT" ] && rm -rf "$RESOLVED_TMP_ROOT"

# 3. Step 2: sibling off origin/main reports commit, branch, and behind/ahead.
SIB_WS="$TMP/sib_ws"
mkdir -p "$SIB_WS"
git clone --quiet "$TMP/up/ci" "$SIB_WS/RealityEngine_CI"
git clone --quiet "$TMP/up/machines" "$SIB_WS/RealityEngine_Machines"
git -C "$SIB_WS/RealityEngine_CI" checkout --quiet -b feature-branch
STDERR_FILE="$TMP/sib.err"
eval "$(
  RE_CORPUS_MANIFEST="" RE_MACHINES_DIR="" \
  bash "$HELPER" --workspace "$SIB_WS" 2>"$STDERR_FILE"
)"
grep -q "branch=feature-branch" "$STDERR_FILE" || { echo "FAIL off-main sibling warning missing" >&2; cat "$STDERR_FILE" >&2; exit 1; }
[ "$RESOLVED_FILE_COUNT" = "2" ] || { echo "FAIL step2 file count: $RESOLVED_FILE_COUNT" >&2; exit 1; }

# 4. Step 1: explicit env vars win.
eval "$(
  RE_CORPUS_MANIFEST="$TMP/up/ci/config/regression-corpus.txt" \
  RE_MACHINES_DIR="$TMP/up/machines/machines" \
  RE_CORPUS_NO_UPSTREAM=1 \
  bash "$HELPER" --workspace "$EMPTY_WS"
)"
case "$RESOLVED_MANIFEST_SOURCE" in env:*) ;; *) echo "FAIL step1 manifest: $RESOLVED_MANIFEST_SOURCE" >&2; exit 1 ;; esac
case "$RESOLVED_CORPUS_SOURCE" in env:*) ;; *) echo "FAIL step1 corpus: $RESOLVED_CORPUS_SOURCE" >&2; exit 1 ;; esac

# 5. Step 4: hard failure when unresolved (no silent fallback).
if RE_CORPUS_MANIFEST="" RE_MACHINES_DIR="" RE_CORPUS_NO_UPSTREAM=1 \
   bash "$HELPER" --workspace "$EMPTY_WS" >/dev/null 2>&1; then
  echo "FAIL step4 should have exited non-zero" >&2
  exit 1
fi

echo "PASS: resolve-regression-corpus.sh contract tests (all 5 checks)"
