#!/usr/bin/env bash
# AAUTH-16 (CI#1119): engine egress AAuth agent signing relay end-to-end tests.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 "$CI_DIR/scripts/tests/test_aauth_egress.py"
