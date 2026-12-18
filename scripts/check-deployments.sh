#!/usr/bin/env bash
# Deployment drift gate (RealityEngine_CI#1083):
# Verifies every domains/deployments/<d>/current.json in the pinned
# RealityEngine_Machines checkout against its frozen factory payload, approval
# evidence, and runtime machines/domains/<d>/ files.
#
# - PRODUCTION deployments fail hard (exit 1) on any runtime or receipt drift.
# - Historical TEST_ONLY rehearsals verify immutable receipt/payload/evidence
#   hashes and report runtime drift transparently.
# - Pre-deployment runtime domains without receipts are listed and allowed.
set -euo pipefail

CI_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
MACHINES_DIR="${MACHINES_DIR:-$CI_DIR/../RealityEngine_Machines}"
EXTRA_ARGS=()

while (( $# > 0 )); do
  case "$1" in
    --machines)
      shift
      MACHINES_DIR="${1:?--machines requires a path}"
      ;;
    --json)
      EXTRA_ARGS+=("--json")
      ;;
    -h|--help)
      echo "Usage: $(basename "$0") [--machines <RealityEngine_Machines path>] [--json]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
  shift
done

if [ ! -d "$MACHINES_DIR" ]; then
  echo "STOP: RealityEngine_Machines directory not found: $MACHINES_DIR" >&2
  exit 1
fi

APPROVAL_PY="$MACHINES_DIR/scripts/domain-approval/approval.py"
if [ ! -f "$APPROVAL_PY" ]; then
  echo "STOP: approval.py not found at $APPROVAL_PY" >&2
  exit 1
fi

exec python3 "$APPROVAL_PY" check-deployments --repo "$MACHINES_DIR" "${EXTRA_ARGS[@]}"
