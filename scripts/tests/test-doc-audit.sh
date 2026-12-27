#!/usr/bin/env bash
# Fixture unit tests for scripts/doc-audit.py (#1081, #611).
#
# Proves every failure class named in docs/DOCUMENTATION_SWEEP_PLAN.md actually
# fails (and historical / clean fixtures pass):
#   1. clean fixture passes (exit 0)
#   2. missing link fails (exit 1, missing-link)
#   3. bad anchor fails (exit 1, bad-anchor)
#   4. wrong filename case fails even on case-insensitive APFS (exit 1, wrong-case)
#   5. stale pointer (oversized copy or missing master marker) fails (exit 1, stale-pointer)
#   6. deliberately historical link is recorded as historical without failing (exit 0)
#   7. inaccessible remote returns unavailable (exit 2, inaccessible-remote; never passes)
#   8. conflict with current scope fails (exit 1, scope-conflict)
#   9. workspace root CLAUDE.md staleness check (#611) fails on stale map and passes on current map
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOOL="$CI_DIR/scripts/doc-audit.py"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

fails=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; fails=$((fails + 1)); }

run_expect() {
  local name="$1" want_rc="$2" want_grep="$3"
  shift 3
  local out rc=0
  out="$("$@" 2>&1)" || rc=$?
  if [ "$rc" -ne "$want_rc" ]; then
    fail "$name (expected exit $want_rc, got $rc)"
    printf '       %s\n' "$out"
    return
  fi
  if [ -n "$want_grep" ] && ! printf '%s\n' "$out" | grep -qF "$want_grep"; then
    fail "$name (output missing '$want_grep')"
    printf '       %s\n' "$out"
    return
  fi
  pass "$name"
}

echo "doc-audit fixtures (#1081, #611)"

# 1. Clean fixture (includes footnote definition + inline LaTeX math)
mkdir -p "$work/clean/docs"
cat > "$work/clean/README.md" <<'MD'
# Clean Repo

See [Guide](docs/Guide.md#getting-started).

If $[\mathbf{p}_t](\mathcal H) > \theta$, escalate.[^1]

[^1]: *Authoritative Note:* Footnote definitions are not URL links.
MD
cat > "$work/clean/docs/Guide.md" <<'MD'
# Guide

## Getting Started

All good.
MD
run_expect "clean fixture passes" 0 "findings=0" \
  python3 "$TOOL" check --single-repo "$work/clean" --check-scope

# 2. Missing link
mkdir -p "$work/missing"
cat > "$work/missing/README.md" <<'MD'
# Broken
See [Nowhere](docs/does-not-exist.md).
MD
run_expect "missing link fails" 1 "[missing-link]" \
  python3 "$TOOL" check --single-repo "$work/missing"

# 3. Bad anchor
mkdir -p "$work/bad-anchor"
cat > "$work/bad-anchor/README.md" <<'MD'
# Bad Anchor
See [Missing Section](Target.md#nonexistent-heading).
MD
cat > "$work/bad-anchor/Target.md" <<'MD'
# Target

## Actual Heading
MD
run_expect "bad anchor fails" 1 "[bad-anchor]" \
  python3 "$TOOL" check --single-repo "$work/bad-anchor"

# 4. Wrong filename case (must fail even on case-insensitive macOS APFS)
mkdir -p "$work/wrong-case/docs"
cat > "$work/wrong-case/README.md" <<'MD'
# Case Mismatch
See [Spec](docs/surface_spec.md).
MD
cat > "$work/wrong-case/docs/SURFACE_SPEC.md" <<'MD'
# Surface Spec
MD
run_expect "wrong filename case fails" 1 "[wrong-case]" \
  python3 "$TOOL" check --single-repo "$work/wrong-case"

# 5. Stale pointer (oversized copy + missing master marker)
mkdir -p "$work/ptr/RealityEngine_CI/docs" "$work/ptr/RealityEngine_CPP/docs"
echo "# Master Contract" > "$work/ptr/RealityEngine_CI/docs/CONTRACT.md"
cat > "$work/ptr/RealityEngine_CPP/docs/CONTRACT.md" <<'MD'
# Forked Local Copy
This file forgot to point to the master.
MD
cat > "$work/ptr/manifest.json" <<'JSON'
[
  {
    "master": "docs/CONTRACT.md",
    "pointers": [{"repo": "RealityEngine_CPP", "path": "docs/CONTRACT.md"}]
  }
]
JSON
run_expect "stale pointer without master reference fails" 1 "[stale-pointer]" \
  python3 "$TOOL" --root "$work/ptr" --ci-dir "$work/ptr/RealityEngine_CI" \
  check --working-tree --repos RealityEngine_CI,RealityEngine_CPP --pointers-manifest "$work/ptr/manifest.json"

# Fix pointer -> must pass
echo "Pointer: see RealityEngine_CI/docs/CONTRACT.md" > "$work/ptr/RealityEngine_CPP/docs/CONTRACT.md"
run_expect "valid pointer passes" 0 "findings=0" \
  python3 "$TOOL" --root "$work/ptr" --ci-dir "$work/ptr/RealityEngine_CI" \
  check --working-tree --repos RealityEngine_CI,RealityEngine_CPP --pointers-manifest "$work/ptr/manifest.json"

# 6. Deliberately historical link (recorded as historical, does not fail active gate)
mkdir -p "$work/hist/releases"
cat > "$work/hist/releases/release-v0.0.1.md" <<'MD'
# Release v0.0.1
Historical note referencing [Old Prototype](old-proto.md).
MD
run_expect "deliberately historical link does not fail active gate" 0 "historical=1" \
  python3 "$TOOL" check --single-repo "$work/hist"

# 7. Inaccessible remote (must return exit 2 unavailable, never exit 0)
mkdir -p "$work/remote"
cat > "$work/remote/README.md" <<'MD'
# Remote Check
See [Docs](https://docs.example.invalid/unreachable).
MD
cat > "$work/remote/mock.json" <<'JSON'
{
  "https://docs.example.invalid/unreachable": 503
}
JSON
run_expect "inaccessible remote exits 2 (unavailable)" 2 "[inaccessible-remote]" \
  python3 "$TOOL" check --single-repo "$work/remote" --check-remote --remote-mock-json "$work/remote/mock.json"

# Reachable remote passes
cat > "$work/remote/mock-ok.json" <<'JSON'
{
  "https://docs.example.invalid/unreachable": 200
}
JSON
run_expect "reachable remote exits 0" 0 "findings=0" \
  python3 "$TOOL" check --single-repo "$work/remote" --check-remote --remote-mock-json "$work/remote/mock-ok.json"

# 8. Conflict with current scope
mkdir -p "$work/scope"
cat > "$work/scope/INTEGRATED_SPECIFICATION.md" <<'MD'
# Spec
Copies must be byte-identical across all three native engines.
MD
run_expect "conflict with current scope fails" 1 "[scope-conflict]" \
  python3 "$TOOL" check --single-repo "$work/scope" --check-scope

# 9. Root workspace CLAUDE.md staleness check (#611)
mkdir -p "$work/ws/RealityEngine_CI/docs"
echo "# Doc" > "$work/ws/RealityEngine_CI/docs/QUORUM_CONTRACT.md"
cat > "$work/ws/CLAUDE-stale.md" <<'MD'
# Application Map
Last reviewed: 2026-12-09
- `RealityEngine_CI`: ci
- `localLangChainStack` (being built, owner 2026-11-23)
OpenClaw PE integration can pass on all three engines.
See `RealityEngine_CI/docs/NONEXISTENT.md`.
MD
run_expect "stale workspace CLAUDE.md fails (#611)" 1 "[stale-root-map]" \
  python3 "$TOOL" --root "$work/ws" --ci-dir "$work/ws/RealityEngine_CI" \
  check --working-tree --repos RealityEngine_CI --check-root-map \
  --root-map "$work/ws/CLAUDE-stale.md" --expected-repos RealityEngine_CI,RealityEngine_GO

cat > "$work/ws/CLAUDE-fresh.md" <<'MD'
# Application Map
Last reviewed: 2026-12-26
- `RealityEngine_CI`: orchestration
- `RealityEngine_GO`: voter runtime
See `RealityEngine_CI/docs/QUORUM_CONTRACT.md`.
MD
run_expect "current workspace CLAUDE.md passes (#611)" 0 "findings=0" \
  python3 "$TOOL" --root "$work/ws" --ci-dir "$work/ws/RealityEngine_CI" \
  check --working-tree --repos RealityEngine_CI --check-root-map \
  --root-map "$work/ws/CLAUDE-fresh.md" --expected-repos RealityEngine_CI,RealityEngine_GO

# 10. Explicit waiver policy (DOC-07): waived finding passes, unwaived finding still fails
cat > "$work/missing/waivers.json" <<'JSON'
{
  "waivers": [
    {
      "category": "missing-link",
      "repo": "missing",
      "path": "README.md",
      "reason": "fixture waiver",
      "issue": "#1081"
    }
  ]
}
JSON
run_expect "explicit waiver suppresses only matching finding (DOC-07)" 0 "waived=1" \
  python3 "$TOOL" check --single-repo "$work/missing" --waivers "$work/missing/waivers.json"

echo "Also broken: [Other](docs/other-missing.md)" > "$work/missing/OTHER.md"
run_expect "unwaived finding in another file still fails with waivers active (DOC-07)" 1 "[missing-link]" \
  python3 "$TOOL" check --single-repo "$work/missing" --waivers "$work/missing/waivers.json"

[ "$fails" -eq 0 ] && { echo "all ok"; exit 0; }
echo "$fails failure(s)"; exit 1
