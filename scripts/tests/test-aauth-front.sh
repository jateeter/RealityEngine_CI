#!/usr/bin/env bash
# AAUTH-15 (CI#1118): engine ingress AAuth verifying front, runtime policy, and 5-of-5 metadata parity.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
python3 "$CI_DIR/scripts/tests/test_aauth_front.py"
