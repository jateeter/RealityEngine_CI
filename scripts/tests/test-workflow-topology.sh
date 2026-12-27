#!/usr/bin/env bash
# Verify that independent hosted engine jobs are not serialized accidentally.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORKFLOW="${CI_WORKFLOW_TEST_PATH:-$CI_DIR/.github/workflows/e2e-tests.yml}"

job_block() {
  local job="$1"
  awk -v job="$job" '
    $0 == "  " job ":" { in_job = 1 }
    in_job && $0 ~ /^  [A-Za-z0-9_-]+:/ && $0 != "  " job ":" { exit }
    in_job { print }
  ' "$WORKFLOW"
}

core="$(job_block multi-engine-and-parity-tests)"

grep -q '^    needs: \[shellcheck, scripts-unit-tests, dry-run-validate\]$' <<<"$core"
grep -q 'Run smoke tests against shared core' <<<"$core"
grep -q 'Run integration and e2e tests against shared core' <<<"$core"
grep -q 'Run all CI e2e specs against shared core' <<<"$core"
grep -Fq '. scripts/lib/voting_set.sh' <<<"$core"
# shellcheck disable=SC2016 # Compare literal workflow source, not expanded variables.
grep -Fq 'engine_spec="${DEFAULT_ENGINE_SPEC/cpp:1/cpp:2}"' <<<"$core"
# shellcheck disable=SC2016 # Compare literal workflow source.
grep -Fq -- '--engines="$engine_spec"' <<<"$core"
for runtime in Rust GO; do grep -q "repository:.*RealityEngine_$runtime" <<<"$core"; done
grep -q 'go-version-file: RealityEngine_GO/.go-version' <<<"$core"
grep -q 'rustup show active-toolchain' <<<"$core"
parity="$(awk '/- name: Byte-equivalence parity/{p=1;print;next} p && /- name:/{exit} p{print}' <<<"$core")"
if grep -q 'continue-on-error:' <<<"$parity"; then echo 'parity cannot ignore errors' >&2; exit 1; fi
if grep -q '^    continue-on-error:' <<<"$core"; then echo 'core job cannot ignore errors' >&2; exit 1; fi
grep -q 'python3 scripts/verify-parity-execution.py tri-runtime-results.json' <<<"$parity"
if grep -q '^  smoke-tests:' "$WORKFLOW"; then exit 1; fi
if grep -q '^  e2e-tests:' "$WORKFLOW"; then exit 1; fi

echo "workflow topology: all suites run in one shared core using the instance registry"
