#!/usr/bin/env bash
# Runner for the OWASP ACS v0.1.5 Core + Audit + Signing conformance suite (CI#932).
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
exec node --test "$CI_DIR/scripts/tests/acs-conformance.test.mjs"
