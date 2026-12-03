#!/bin/bash
# =============================================================================
# verify-metrics-parity.sh
#
# Byte-equivalence check for the Perception Engine metrics exposition
# (RealityEngine_Machines docs/PE_METRICS_CONTRACT.md).
#
# Every PE in the runtime registry must serve GET /api/metrics, and the whole
# exposition (core gauges, semantic_* block, mqtt_* block) must be
# byte-identical across runtimes once the runtime label is normalized. Sample values are dropped before comparison because
# engines legitimately differ in state (source counts, step counters); what
# must match is the structure: metric names, HELP/TYPE wording, label sets,
# label ordering, and series ordering.
#
# Usage:
#   ./scripts/verify-metrics-parity.sh [--with-values] [--warn-only]
#
#   --with-values  also require sample values to match (only meaningful when
#                  engines are known to be in identical state, e.g. freshly
#                  started with no pushes)
#
# Env:
#   RE_REGISTRY_URL   registry endpoint (default: scripts/lib/registry-url.sh —
#                     .universe-registry-url, then :5999)
#
# Exit: 0 parity (or skipped with --warn-only), 1 drift.
# =============================================================================
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=scripts/lib/registry-url.sh
source "$CI_DIR/scripts/lib/registry-url.sh"
REGISTRY_URL="$(registry_url)"
WARN_ONLY=false
WITH_VALUES=false

while [ $# -gt 0 ]; do
  case "$1" in
    --warn-only) WARN_ONLY=true; shift ;;
    --with-values) WITH_VALUES=true; shift ;;
    --help) sed -n '2,26p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

fail() {
  if [ "$WARN_ONLY" = true ]; then
    echo "metrics-parity: WARN $1"
    exit 0
  fi
  echo "metrics-parity: FAIL $1" >&2
  exit 1
}

# shellcheck source=lib/lane-get.sh
. "$CI_DIR/scripts/lib/lane-get.sh"
registry_json="$(lane_get "$REGISTRY_URL" -f --max-time 5 || true)"
if [ -z "$registry_json" ]; then
  fail "registry unreachable at $REGISTRY_URL"
fi

set +e
REGISTRY_JSON="$registry_json" WITH_VALUES="$WITH_VALUES" CI_DIR="$CI_DIR" python3 <<'PYEOF'
import difflib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.environ.get("CI_DIR", "."), "scripts", "lib"))
from re_tls import tls_context  # noqa: E402

_TLS = tls_context()
import os
import re
import urllib.error
import urllib.request

RUNTIME = re.compile(r'runtime="[^"]*"')
SEMANTIC_REQUIRED = [
    "semantic_manifest_available",
    "semantic_manifest_machines",
    "semantic_audit_buffer_records",
    "semantic_dispatch_records_total",
    "semantic_dispatch_records_iri_joined_total",
]
# The MQTT bridge block (PE_METRICS_CONTRACT.md, "MQTT bridge"). The two gauges
# are emitted whether or not a bridge is configured; the counters only when one
# is, which is configuration and so compared like any other series.
MQTT_REQUIRED = [
    "mqtt_bridge_enabled",
    "mqtt_bridge_connected",
]

registry = json.loads(os.environ["REGISTRY_JSON"])
with_values = os.environ.get("WITH_VALUES") == "true"
instances = [i for i in registry.get("instances", []) if i.get("pe_url") and i.get("role") != "follower"]
if not instances:
    print("metrics-parity: no PE instances in the registry")
    raise SystemExit(1)


def normalize(text):
    out = []
    for line in text.splitlines():
        line = RUNTIME.sub('runtime="RT"', line)
        if not with_values and not line.startswith("#"):
            line = line.rsplit(" ", 1)[0]
        out.append(line)
    return out


blocks, failures = {}, []
unmeasurable = []
for inst in instances:
    label = inst.get("id") or inst.get("runtime") or inst["pe_url"]
    url = inst["pe_url"].rstrip("/") + "/api/metrics"
    try:
        with urllib.request.urlopen(url, timeout=15, context=_TLS) as resp:
            body = resp.read().decode()
    except (urllib.error.URLError, OSError) as exc:
        # Unreachable is not drift. A PE that did not answer has exposed no
        # metrics to compare, so this is recorded apart from the exposition
        # differences and reported as its own verdict.
        unmeasurable.append(f"{label}: /api/metrics unreachable ({exc})")
        continue
    missing = [m for m in SEMANTIC_REQUIRED + MQTT_REQUIRED if f"# TYPE {m} " not in body]
    if missing:
        failures.append(f"{label}: missing required metrics: {', '.join(missing)}")
        continue
    blocks[label] = normalize(body)
    print(f"metrics-parity: {label}: {len(body)} bytes, "
          f"{sum(1 for l in body.splitlines() if l.startswith('# TYPE'))} metric(s)")

# Which multi-series counters exist is state, not exposition. The contract
# (docs/PE_METRICS_CONTRACT.md, "Zero-state requirement") has a counter with no
# observed label values emit nothing, so an `integration` or `rag` series appears
# only once a PE has seen that value. Byte parity is defined at the zero state,
# but this check runs after deployment, when the engines have taken different
# traffic: the regression lane's HealthKit leg posts to one PE only. Comparing
# the raw set then reports drift between engines whose exposition is identical
# (RealityEngine_Machines#126: cpp carried healthkit/sensor/openclaw series that
# lsp/scala had not seen; restricted to shared values the three blocks were
# byte-identical). So, unless --with-values asserts equal state, compare only
# series whose label value every PE has emitted, and report the rest.
STATE_LABEL = re.compile(r'(integration|rag)="([^"]*)"')


def series_groups(lines):
    """Split an exposition into HELP/TYPE/sample groups, one per series."""
    groups, cur = [], []
    for line in lines:
        cur.append(line)
        if not line.startswith("#"):
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def state_key(group):
    m = STATE_LABEL.search(group[-1]) if group and not group[-1].startswith("#") else None
    if not m:
        return None
    return (group[-1].split("{", 1)[0], m.group(1), m.group(2))


if len(blocks) >= 2 and not with_values:
    seen = {label: {k for k in map(state_key, series_groups(lines)) if k}
            for label, lines in blocks.items()}
    shared = set.intersection(*seen.values())
    for label in sorted(blocks):
        extra = sorted(seen[label] - shared)
        if extra:
            print(f"metrics-parity: STATE — {label} has series the others have not "
                  f"emitted yet (compared only where shared): "
                  + ", ".join(f"{n}{{{k}={v}}}" for n, k, v in extra))
        blocks[label] = [line for g in series_groups(blocks[label])
                         if state_key(g) is None or state_key(g) in shared
                         for line in g]

if len(blocks) >= 2:
    names = sorted(blocks)
    ref = names[0]
    for other in names[1:]:
        if blocks[ref] != blocks[other]:
            failures.append(f"{ref} != {other}: exposition differs")
            diff = list(difflib.unified_diff(blocks[ref], blocks[other], ref, other, lineterm=""))
            for line in diff[:20]:
                print("   ", line)

if unmeasurable:
    for line in unmeasurable:
        print(f"metrics-parity: UNMEASURABLE — {line}")
    print("metrics-parity: UNMEASURABLE — no exposition verdict can be formed; "
          "this is a harness or availability finding, not drift.")
    raise SystemExit(1)

if len(blocks) < 2 and not failures:
    only = next(iter(blocks), "none")
    print(f"metrics-parity: NOT-APPLICABLE — only {only} answered; comparing "
          "exposition needs at least two PEs. Run the multi-engine lane.")
    raise SystemExit(0)

if failures:
    for line in failures:
        print(f"metrics-parity: {line}")
    raise SystemExit(1)
if len(blocks) < 2:
    print("metrics-parity: only one PE reachable — nothing to compare")
    raise SystemExit(1)
print(f"metrics-parity: OK ({len(blocks)} PEs byte-identical after runtime-label "
      f"normalization{'' if with_values else '; values excluded'})")
PYEOF
status=$?
set -e
if [ $status -ne 0 ]; then
  fail "metrics parity not established — see the verdict above (drift and UNMEASURABLE are different findings)"
fi
