#!/usr/bin/env bash
# install.sh finds an nvm Node at the pinned version, and passes over an
# OpenClaw installed on another Node (#1203).
#
# On the release-v0.0.3 clean install the official .pkg's Node 26.12.1 in
# /usr/local/bin hid nvm's 26.15.0, so install.sh ran the .pkg installer, and it
# updated an OpenClaw in nvm's 26.12.1 prefix in place, recording a node
# mismatch. This runs install.sh's Node step (check only) and its OpenClaw
# filter against fake node binaries, so it needs no Node and no network.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
S="$CI_DIR/install.sh"
PASS=0; FAIL=0
check() { if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1)); else echo "  FAIL: $3 (expected '$2', got '$1')"; FAIL=$((FAIL+1)); fi; }
const() { sed -n "s/^$1=\"\\(.*\\)\"\$/\\1/p" "$S"; }
V="$(const NODE_VERSION)"

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
fake_node() {  # dir version
  mkdir -p "$1"; printf '#!/bin/sh\necho v%s\n' "$2" > "$1/node"; chmod +x "$1/node"
}
sh=bash; [ -x /bin/bash ] && sh=/bin/bash   # install.sh runs on the stock macOS bash 3.2

# install.sh's Node step alone, check only; prints the Node it settled on.
node_step="$T/node-step.sh"
{ echo 'set -euo pipefail'
  echo 'CHECK=true; B=""; G=""; Y=""; R=""; N=""'
  echo 'step() { :; }; ok() { echo "OK $*"; }; todo() { echo "TODO $*"; }'
  echo "NODE_VERSION=$V"
  sed -n '/^# ── 4\. Node/,/^# ── 5\. OpenClaw/p' "$S"
  # shellcheck disable=SC2016  # written into the script, expanded there
  echo 'echo "NODE_BIN=$NODE_BIN"'
} > "$node_step"

echo "install.sh Node search"
fake_node "$T/old/bin" 26.12.1
fake_node "$T/nvm/versions/node/v$V/bin" "$V"
out="$(PATH="$T/old/bin:/usr/bin:/bin" NVM_DIR="$T/nvm" HOME="$T" "$sh" "$node_step")"
check "$(echo "$out" | sed -n 's/^NODE_BIN=//p')" "$T/nvm/versions/node/v$V/bin/node" \
  "an nvm Node $V is used when another Node is first on PATH"
check "$(echo "$out" | grep -c '^TODO install Node' || true)" 0 "the official installer is not proposed"

fake_node "$T/.nvm/versions/node/v$V/bin" "$V"
out="$(env -u NVM_DIR PATH="$T/old/bin:/usr/bin:/bin" HOME="$T" "$sh" "$node_step")"
check "$(echo "$out" | sed -n 's/^NODE_BIN=//p')" "$T/.nvm/versions/node/v$V/bin/node" \
  "NVM_DIR defaults to ~/.nvm"
rm -rf "$T/.nvm"

rm -rf "$T/nvm"
out="$(PATH="$T/old/bin:/usr/bin:/bin" NVM_DIR="$T/nvm" HOME="$T" "$sh" "$node_step")"
if [ -x /usr/local/bin/node ] && [ "$(/usr/local/bin/node --version)" = "v$V" ] \
   || [ -x /opt/homebrew/bin/node ] && [ "$(/opt/homebrew/bin/node --version)" = "v$V" ]; then
  echo "  SKIP: this host has Node $V installed system-wide, so 'none found' cannot be shown"
else
  check "$(echo "$out" | grep -c '^TODO install Node' || true)" 1 "without Node $V anywhere, the official installer is proposed"
fi

echo "install.sh OpenClaw on the pinned Node"
filter="$T/filter.sh"
{ echo "NODE_VERSION=$V"; sed -n '/^oc_on_pinned_node() {/,/^}/p' "$S"; } > "$filter"
check "$(grep -c '^oc_on_pinned_node' "$filter")" 1 "install.sh defines the filter"
mkdir -p "$T/oc-old/bin" "$T/oc-pinned/bin" "$T/oc-bare/bin"
fake_node "$T/oc-old/bin" 26.12.1; fake_node "$T/oc-pinned/bin" "$V"
for d in oc-old oc-pinned oc-bare; do printf '#!/bin/sh\n' > "$T/$d/bin/openclaw"; chmod +x "$T/$d/bin/openclaw"; done
on() { if "$sh" -c ". '$filter'; oc_on_pinned_node '$1'"; then echo yes; else echo no; fi; }
check "$(on "$T/oc-old/bin/openclaw")" no "an OpenClaw beside Node 26.12.1 is passed over"
check "$(on "$T/oc-pinned/bin/openclaw")" yes "an OpenClaw beside Node $V is kept"
check "$(on "$T/oc-bare/bin/openclaw")" yes "an OpenClaw with no node beside it (a user prefix) runs on the pinned Node first on PATH"

# shellcheck disable=SC2016  # a literal $NODE_DIR in install.sh
check "$(grep -c '^for cand in "\$NODE_DIR/openclaw"' "$S")" 1 \
  "the pinned Node's own prefix is the first OpenClaw candidate"

echo ""
echo "install-node-search: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
