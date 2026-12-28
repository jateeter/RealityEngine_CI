#!/bin/bash
# install.sh — install RealityEngine on a Mac, start to finish.
#
#   curl -fsSL -o install.sh https://raw.githubusercontent.com/jateeter/RealityEngine_CI/main/install.sh
#   bash install.sh
#
# One command for a fresh Mac. It does what INSTALL.md describes step by step:
# Docker Desktop, Ollama and its two models, Node, optional OpenClaw, then the release
# itself, checked against the digests it was certified with. Each step is
# skipped when the Mac already satisfies it, so running it again is safe: it
# brings an existing install up, or upgrades it to this release. Ollama, its
# models and OpenClaw are looked for first, wherever they were installed (the
# app, Homebrew, an npm prefix): one at or above this release's minimum is kept,
# with a note when a newer release exists, and is never reinstalled.
#
# The details go to ~/RealityEngine/install.log; the terminal shows one line per
# step. macOS asks for your password when something is installed system-wide
# (Docker Desktop, Node) and when the local certificate is trusted.
#
#   bash install.sh [--engines SPEC] [--dir DIR] [--check] [--with-openclaw]
#     --engines SPEC  engine instances, default cpp:1,lsp:1,scala:1,rust:1,go:1
#                     (5-of-5 voting quorum)
#     --dir DIR       install directory, default ~/.realityengine
#     --check         report what would be done, change nothing
#     --with-openclaw install/enable the optional OpenClaw deployment
#     --without-openclaw skip/disable OpenClaw (default)
#     --update-host-services update compatible host services to current releases
#
# Runs on the stock macOS /bin/bash (3.2): a fresh Mac has nothing else.

set -euo pipefail

# ── The release this script installs ──────────────────────────────────────────
# Moving to the next candidate changes these five lines and nothing else
# (RELEASE.md §2). Each value is the certified one: the installer at the commit
# the images were built from, and the images file committed under
# release/candidates/, both checked by sha256 before they are used.
RELEASE_TAG="release-v0.0.3"
INSTALLER_COMMIT="b0a18d8d59439008a16c247ba9a4da5200f7dd36"
INSTALLER_SHA256="3cf18e48f0c6320bacc6b794cac1efaf7b0a21085c04585c518e36a554b376ca"
IMAGES_COMMIT="28118238956ab78de36942f5d5a1314201bd1591"
IMAGES_SHA256="02f8b9248da387a5d6aecda5b06acf2f5bf3d4ea8da0fbd507d6032d5daafb0a"

# Host requirements (release/host-requirements.json for this release).
NODE_VERSION="26.15.0"
NODE_PKG_SHA256="2fc13a2c6e32b393d0d088edfab3751c8fe965651c353108e2f788f984e563fb"
OLLAMA_MIN="0.40.13"
OPENCLAW_MIN="2026.10.5"
MODELS="nemotron-3-nano:4b-mlx embeddinggemma-2:270m"
MACOS_MIN=26
DISK_MIN_GB=30
# What this release takes, measured on the release-v0.0.3 clean install
# (2026-12-28, #1204/#1205): about 40 images, 17.2 GB unpacked in Docker's disk
# image plus 4.4 GB of volumes. DISK_MIN_GB covers them with headroom.
IMAGES_COUNT_ABOUT=40
IMAGES_GB_ABOUT=17
DOCKER_MEM_MIN_GB=8

REPO_RAW="https://raw.githubusercontent.com/jateeter/RealityEngine_CI"
WORK="$HOME/RealityEngine"
LOG="$WORK/install.log"

ENGINES=""
INSTALL_DIR=""
CHECK=false
OPENCLAW_MODE="${RE_OPENCLAW:-}"
UPDATE_HOST_SERVICES=false
while [ $# -gt 0 ]; do
  case "$1" in
    --engines) ENGINES="${2:?--engines needs a value}"; shift 2 ;;
    --engines=*) ENGINES="${1#*=}"; shift ;;
    --dir) INSTALL_DIR="${2:?--dir needs a value}"; shift 2 ;;
    --dir=*) INSTALL_DIR="${1#*=}"; shift ;;
    --with-openclaw) OPENCLAW_MODE=on; shift ;;
    --without-openclaw) OPENCLAW_MODE=off; shift ;;
    --update-host-services) UPDATE_HOST_SERVICES=true; shift ;;
    --check) CHECK=true; shift ;;
    -h|--help) sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Unknown option: $1 (see: bash install.sh --help)" >&2; exit 2 ;;
  esac
done
RE_DIR="${INSTALL_DIR:-$HOME/.realityengine}"
if [ -z "$OPENCLAW_MODE" ] && [ -f "$RE_DIR/cli.conf" ]; then
  OPENCLAW_MODE="$(sed -n 's/^CONF_OPENCLAW=//p' "$RE_DIR/cli.conf" | tail -1)"
fi
if [ -z "$OPENCLAW_MODE" ] && [ -f "$RE_DIR/.env" ]; then
  OPENCLAW_MODE="$(sed -n 's/^RE_OPENCLAW=//p' "$RE_DIR/.env" | tail -1)"
fi
OPENCLAW_MODE="${OPENCLAW_MODE:-off}"
case "$OPENCLAW_MODE" in on|off) ;; *) echo "RE_OPENCLAW must be on or off" >&2; exit 2 ;; esac
export RE_OPENCLAW="$OPENCLAW_MODE"
RE_HOST_UPDATE_POLICY=needed
$UPDATE_HOST_SERVICES && RE_HOST_UPDATE_POLICY=latest
export RE_HOST_UPDATE_POLICY
# The bootstrap has already reconciled the chosen host services. Do not let a
# CLI pinned to an earlier release repeat updates (including declined OpenClaw).
export RE_HOST_UPDATE=0

# ── Output ────────────────────────────────────────────────────────────────────
if [ -t 1 ]; then B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; N=$'\033[0m'
else B=""; G=""; Y=""; R=""; N=""; fi
step()  { printf '%s▸ %s%s\n' "$B" "$*" "$N"; echo "== $* ($(date -u +%FT%TZ))" >> "$LOG"; }
ok()    { printf '  %s✓%s %s\n' "$G" "$N" "$*"; echo "ok: $*" >> "$LOG"; }
todo()  { printf '  %s→%s %s\n' "$Y" "$N" "$*"; echo "would: $*" >> "$LOG"; }
fail()  {
  printf '\n%s✗ %s%s\n' "$R" "$*" "$N" >&2
  printf '  The full log is %s. Its last lines:\n' "$LOG" >&2
  tail -n 15 "$LOG" 2>/dev/null | sed 's/^/    /' >&2
  exit 1
}
# A requirement this Mac does not meet: fatal, except under --check, which
# reports every unmet requirement and carries on.
UNMET=0
require() {  # condition-already-tested-false message
  if $CHECK; then printf '  %s✗%s %s\n' "$R" "$N" "$1"; echo "unmet: $1" >> "$LOG"; UNMET=$((UNMET + 1))
  else fail "$1"; fi
}
# Run a command with its output in the log only.
quiet() { echo "+ $*" >> "$LOG"; "$@" >> "$LOG" 2>&1; }
# Run a long command with its output in the log, showing elapsed time.
long() {
  local label="$1"; shift
  echo "+ $*" >> "$LOG"
  "$@" >> "$LOG" 2>&1 &
  local pid=$! start; start=$(date +%s)
  while kill -0 "$pid" 2>/dev/null; do
    [ -t 1 ] && printf '\r  … %s (%dm%02ds)' "$label" $(( ($(date +%s) - start) / 60 )) $(( ($(date +%s) - start) % 60 ))
    sleep 2
  done
  [ -t 1 ] && printf '\r\033[K'
  wait "$pid"
}

# version_ge A B: true when version A >= version B (numeric, dot-separated).
version_ge() {
  awk -v a="$1" -v b="$2" 'BEGIN {
    n = split(a, x, "."); m = split(b, y, ".");
    for (i = 1; i <= (n > m ? n : m); i++) {
      if ((x[i] + 0) > (y[i] + 0)) exit 0;
      if ((x[i] + 0) < (y[i] + 0)) exit 1;
    }
    exit 0 }'
}
# json_get FILE KEYPATH: a value from a JSON file, with macOS's own plutil (a
# fresh Mac has no python3 until the Command Line Tools are installed).
json_get() { plutil -extract "$2" raw -o - "$1" 2>/dev/null || true; }
sha256_is() { [ "$(shasum -a 256 "$1" | awk '{print $1}')" = "$2" ]; }
need_sudo() {
  $CHECK && return 0
  if ! sudo -n true 2>/dev/null; then
    printf '  macOS will ask for your password: %s\n' "$1"
    sudo -v || fail "Administrator access is needed to $1."
  fi
}

mkdir -p "$WORK"
: >> "$LOG"
echo "" >> "$LOG"
echo "######## install.sh $RELEASE_TAG $(date -u +%FT%TZ) check=$CHECK" >> "$LOG"

printf '%sRealityEngine %s%s\n' "$B" "$RELEASE_TAG" "$N"
$CHECK && printf 'Check only: nothing on this Mac is changed.\n'
printf 'Details are logged to %s\n\n' "$LOG"

# ── 1. This Mac ───────────────────────────────────────────────────────────────
step "Checking this Mac"
[ "$(uname -s)" = Darwin ] || fail "This installer is for macOS."
[ "$(uname -m)" = arm64 ] || fail "An Apple Silicon Mac (M1 or later) is required; the images are arm64 only."
macos="$(sw_vers -productVersion)"
[ "${macos%%.*}" -ge "$MACOS_MIN" ] || require "macOS $MACOS_MIN or later is required; this Mac runs $macos."
free_gb="$(df -g "$HOME" | awk 'NR==2 {print $4}')"
disk_hint() {  # where the space usually went, when the floor is not met
  printf '  The images and volumes (about %s GB) go into Docker Desktop'"'"'s disk image.\n' "$IMAGES_GB_ABOUT"
  printf '  To find space: docker system df; a staged macOS update holds local snapshots (tmutil listlocalsnapshots /).\n'
}
if [ "${free_gb:-0}" -lt "$DISK_MIN_GB" ]; then
  disk_hint
  require "At least $DISK_MIN_GB GB of free disk is needed; $free_gb GB is free."
fi
mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
[ "$mem_gb" -ge 16 ] || printf '  %s!%s %s GB of memory; 16 GB is recommended.\n' "$Y" "$N" "$mem_gb"
ok "macOS $macos, Apple Silicon, $mem_gb GB memory, $free_gb GB free"

# ── 2. Docker Desktop ─────────────────────────────────────────────────────────
step "Docker Desktop"
if [ ! -d /Applications/Docker.app ]; then
  if $CHECK; then todo "install Docker Desktop"; else
    long "downloading Docker Desktop" curl -fL -o "$WORK/Docker.dmg" https://desktop.docker.com/mac/main/arm64/Docker.dmg \
      || fail "Docker Desktop could not be downloaded."
    need_sudo "install Docker Desktop"
    quiet sudo hdiutil attach "$WORK/Docker.dmg" -nobrowse || fail "The Docker Desktop disk image could not be opened."
    long "installing Docker Desktop" sudo /Volumes/Docker/Docker.app/Contents/MacOS/install --accept-license \
      || { quiet sudo hdiutil detach /Volumes/Docker || true; fail "Docker Desktop did not install."; }
    quiet sudo hdiutil detach /Volumes/Docker || true
    rm -f "$WORK/Docker.dmg"
    ok "Docker Desktop installed"
  fi
fi
export PATH="/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
if ! $CHECK; then
  if ! docker info >/dev/null 2>&1; then
    quiet open -a Docker || true
    printf '  Starting Docker Desktop. If it opens a window, accept or skip it.\n'
    n=0
    until docker info >/dev/null 2>&1; do
      n=$((n + 1)); [ "$n" -le 150 ] || fail "Docker Desktop did not start within 5 minutes. Start it, then run this again."
      sleep 2
    done
  fi
  mem_bytes="$(docker info --format '{{.MemTotal}}' 2>/dev/null || echo 0)"
  docker_gb=$(( (mem_bytes + 536870912) / 1073741824 ))
  [ "$docker_gb" -ge "$DOCKER_MEM_MIN_GB" ] || fail "Docker Desktop has ${docker_gb} GB of memory; it needs at least $DOCKER_MEM_MIN_GB GB.
  Open Docker Desktop → Settings → Resources, set Memory to $DOCKER_MEM_MIN_GB GB or more, Apply & restart, then run this again."
  ok "Docker Desktop $(docker version --format '{{.Server.Version}}' 2>/dev/null) running, ${docker_gb} GB memory"
elif docker info >/dev/null 2>&1; then
  ok "Docker Desktop running"
else
  todo "start Docker Desktop and check it has at least $DOCKER_MEM_MIN_GB GB of memory"
fi

# ── 3. Ollama and its models ──────────────────────────────────────────────────
# Looked for first, wherever it was installed (the app or Homebrew). Ollama is
# kept current, never pinned (RealityEngine_CI#663): one behind the current
# release is updated the way it was installed, one below the minimum is
# installed, and when the current release can't be looked up the installed one
# is kept and that is said. Models are asked of the running Ollama, so none is
# pulled twice.
step "Ollama and its models"
OLLAMA_API="http://127.0.0.1:11434"
ollama_version() {  # a CLI's client version; "" when it does not run
  "$1" --version 2>/dev/null | awk '/version/ {v = $NF} END {sub(/^v/, "", v); print v}'
}
OLLAMA_CLI=""; ollama_have=""
for cand in "$(command -v ollama 2>/dev/null || true)" /opt/homebrew/bin/ollama /usr/local/bin/ollama \
    /Applications/Ollama.app/Contents/Resources/ollama; do
  [ -n "$cand" ] && [ -x "$cand" ] || continue
  v="$(ollama_version "$cand")"
  [ -n "$v" ] && { OLLAMA_CLI="$cand"; ollama_have="$v"; break; }
done
# The server that is running answers for itself, if one is.
running="$(curl -fsS --max-time 3 "$OLLAMA_API/api/version" 2>/dev/null | sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' || true)"
[ -n "$running" ] && ollama_have="$running"
# Read the whole response before parsing it: an awk that exits at its match
# makes curl fail on SIGPIPE, which pipefail turns into the script's exit.
ollama_release="$(curl -fsS --max-time 10 https://api.github.com/repos/ollama/ollama/releases/latest 2>/dev/null || true)"
ollama_latest="$(printf '%s\n' "$ollama_release" | awk -F'"' '/"tag_name"/ {print $4}' | sed 's/^v//' | sed -n 1p)"
ollama_behind=false
[ -n "$ollama_have" ] && [ -n "$ollama_latest" ] && ! version_ge "$ollama_have" "$ollama_latest" && ollama_behind=true
[ -n "$ollama_latest" ] || [ -z "$ollama_have" ] || \
  printf '  %s!%s The current Ollama release could not be looked up; keeping %s.\n' "$Y" "$N" "$ollama_have"
if [ -n "$ollama_have" ] && version_ge "$ollama_have" "$OLLAMA_MIN" && { ! $ollama_behind || ! $UPDATE_HOST_SERVICES; }; then
  ok "Ollama $ollama_have already installed${OLLAMA_CLI:+ ($OLLAMA_CLI)}"
elif $CHECK; then
  if $ollama_behind && version_ge "$ollama_have" "$OLLAMA_MIN"; then
    todo "update Ollama $ollama_have → $ollama_latest"
  else
    todo "install Ollama ${ollama_latest:-current}${ollama_have:+ (installed: $ollama_have, below the minimum $OLLAMA_MIN)}"
  fi
elif $ollama_behind && [ ! -d /Applications/Ollama.app ] && command -v brew >/dev/null 2>&1 \
    && brew list --versions ollama >/dev/null 2>&1; then
  # A Homebrew Ollama is updated by Homebrew, and restarted if it runs as a service.
  long "updating Ollama $ollama_have → $ollama_latest (Homebrew)" brew upgrade ollama || fail "Homebrew could not update Ollama."
  if brew services list 2>/dev/null | awk '$1 == "ollama" && $2 == "started"' | grep -q .; then
    quiet brew services restart ollama || true
  fi
  ollama_have="$(ollama_version "$(brew --prefix)/bin/ollama")"
  ok "Ollama updated to $ollama_have"
  # Homebrew restarts sh.brew.ollama asynchronously after upgrade; wait briefly
  # for it to come up on :11434 before spawning a second `ollama serve` (#827).
  for _ in 1 2 3 4 5; do
    curl -fsS --max-time 3 "$OLLAMA_API/api/version" >/dev/null 2>&1 && break
    sleep 3
  done
else
  quiet osascript -e 'quit app "Ollama"' || true
  long "downloading Ollama ${ollama_latest:-current}" curl -fL -o "$WORK/Ollama.dmg" \
    https://github.com/ollama/ollama/releases/latest/download/Ollama.dmg || fail "Ollama could not be downloaded."
  mnt="$(hdiutil attach -nobrowse -readonly "$WORK/Ollama.dmg" | awk -F'\t' '/\/Volumes\// {print $NF}')"
  [ -n "$mnt" ] || fail "The Ollama disk image could not be opened."
  # Signed and notarized by Ollama (Developer ID team 3MU9H2V9Y9) before it
  # replaces anything.
  if ! codesign --verify --deep --strict "$mnt/Ollama.app" 2>/dev/null \
      || ! codesign -dv "$mnt/Ollama.app" 2>&1 | grep -q '^TeamIdentifier=3MU9H2V9Y9$'; then
    quiet hdiutil detach "$mnt" || true
    fail "The downloaded Ollama.app is not signed by Ollama; nothing was replaced."
  fi
  # A running app keeps serving the old version from the replaced bundle.
  pkill -f '/Applications/Ollama.app/Contents/' 2>/dev/null || true
  rm -rf /Applications/Ollama.app && cp -R "$mnt/Ollama.app" /Applications/ || fail "Ollama could not be copied to /Applications."
  quiet hdiutil detach "$mnt" || true
  rm -f "$WORK/Ollama.dmg"
  OLLAMA_CLI="/Applications/Ollama.app/Contents/Resources/ollama"
  ollama_have="$(ollama_version "$OLLAMA_CLI")"
  ok "Ollama $ollama_have installed"
fi
if ! $CHECK && ! curl -fsS --max-time 3 "$OLLAMA_API/api/version" >/dev/null 2>&1; then
  # The app if there is one; a Homebrew or command-line Ollama serves itself.
  if [ -d /Applications/Ollama.app ]; then quiet open -a Ollama || true
  else nohup "$OLLAMA_CLI" serve >> "$LOG" 2>&1 & fi
  n=0
  until curl -fsS --max-time 3 "$OLLAMA_API/api/version" >/dev/null 2>&1; do
    n=$((n + 1)); [ "$n" -le 60 ] || fail "Ollama did not start. Start it, then run this again."
    sleep 2
  done
fi
# The models the running Ollama has; the CLI's list when none is running (--check).
have_models="$WORK/ollama-models.txt"
: > "$have_models"
if curl -fsS --max-time 10 -o "$WORK/ollama-tags.json" "$OLLAMA_API/api/tags" 2>/dev/null; then
  i=0
  while name="$(json_get "$WORK/ollama-tags.json" "models.$i.name")" && [ -n "$name" ]; do
    echo "$name" >> "$have_models"; i=$((i + 1))
  done
elif [ -n "$OLLAMA_CLI" ]; then
  "$OLLAMA_CLI" list 2>/dev/null | awk 'NR > 1 {print $1}' > "$have_models" || true
fi
for m in $MODELS; do
  if grep -qx "$m" "$have_models"; then
    ok "model $m already pulled"
  elif $CHECK; then
    todo "pull model $m"
  else
    long "downloading model $m" "$OLLAMA_CLI" pull "$m" || fail "The model $m could not be pulled."
    ok "model $m"
  fi
done

# ── 4. Node ───────────────────────────────────────────────────────────────────
step "Node $NODE_VERSION"
NODE_BIN=""
# An nvm-managed Node at the pinned version counts (INSTALL.md, #1203), even
# when the official .pkg's /usr/local/bin, put first on PATH above, hides it.
for cand in "$(command -v node 2>/dev/null || true)" "${NVM_DIR:-$HOME/.nvm}/versions/node/v$NODE_VERSION/bin/node" \
    /usr/local/bin/node /opt/homebrew/bin/node; do
  [ -n "$cand" ] && [ -x "$cand" ] && [ "$("$cand" --version 2>/dev/null)" = "v$NODE_VERSION" ] && { NODE_BIN="$cand"; break; }
done
if [ -n "$NODE_BIN" ]; then
  ok "Node $NODE_VERSION ($NODE_BIN)"
elif $CHECK; then
  todo "install Node $NODE_VERSION (the official installer, checked by sha256)"
else
  long "downloading Node $NODE_VERSION" curl -fL -o "$WORK/node-v$NODE_VERSION.pkg" \
    "https://nodejs.org/dist/v$NODE_VERSION/node-v$NODE_VERSION.pkg" || fail "Node could not be downloaded."
  sha256_is "$WORK/node-v$NODE_VERSION.pkg" "$NODE_PKG_SHA256" \
    || fail "The Node installer does not match its published sha256; it was not run."
  need_sudo "install Node $NODE_VERSION"
  long "installing Node $NODE_VERSION" sudo installer -pkg "$WORK/node-v$NODE_VERSION.pkg" -target / \
    || fail "Node did not install."
  rm -f "$WORK/node-v$NODE_VERSION.pkg"
  NODE_BIN=/usr/local/bin/node
  ok "Node $NODE_VERSION installed"
fi
NODE_DIR="$(dirname "${NODE_BIN:-/usr/local/bin/node}")"
export PATH="$NODE_DIR:$PATH"

# ── 5. OpenClaw ───────────────────────────────────────────────────────────────
# Looked for first, wherever npm put it: one at or above this release's minimum
# is kept, with a note when a newer release exists; otherwise the current
# release is installed into a user-owned prefix, without sudo.
if [ "$OPENCLAW_MODE" = on ]; then
step "OpenClaw (optional deployment enabled)"
NPM="$NODE_DIR/npm"
openclaw_version() {  # "2026.10.8"; "" when it does not run
  "$1" --version 2>/dev/null | awk '/^OpenClaw/ {print $2}' | sed -n 1p
}
# An OpenClaw installed into another Node's prefix (npm -g puts it beside that
# node: ~/.nvm/versions/node/v26.12.1/bin) runs on that Node. It is neither kept
# nor updated there; it is passed over, and OpenClaw is installed on the pinned
# Node instead (#1203), so the install records no node mismatch.
oc_on_pinned_node() {  # openclaw-path
  local beside; beside="$(dirname "$1")/node"
  [ ! -x "$beside" ] || [ "$("$beside" --version 2>/dev/null)" = "v$NODE_VERSION" ]
}
OC_BIN=""; oc_have=""
# The pinned Node's own prefix first: nvm's v$NODE_VERSION may already hold an
# OpenClaw while another nvm Node is the default on PATH.
for cand in "$NODE_DIR/openclaw" "$(command -v openclaw 2>/dev/null || true)" "$HOME/.npm-global/bin/openclaw" \
    /opt/homebrew/bin/openclaw /usr/local/bin/openclaw; do
  [ -n "$cand" ] && [ -x "$cand" ] || continue
  if ! oc_on_pinned_node "$cand"; then
    printf '  %s!%s %s runs on Node %s, not %s; OpenClaw is installed on Node %s instead.\n' \
      "$Y" "$N" "$cand" "$("$(dirname "$cand")/node" --version 2>/dev/null)" "$NODE_VERSION" "$NODE_VERSION"
    continue
  fi
  v="$(PATH="$NODE_DIR:$PATH" openclaw_version "$cand")"
  [ -n "$v" ] && { OC_BIN="$cand"; oc_have="$v"; break; }
done
oc_latest="$("$NPM" view openclaw@latest version 2>/dev/null || true)"
# Kept current, never pinned (RealityEngine_CI#663): behind the current release
# is updated in place; an unreadable npm keeps what is installed, and says so.
oc_behind=false
[ -n "$oc_have" ] && [ -n "$oc_latest" ] && ! version_ge "$oc_have" "$oc_latest" && oc_behind=true
[ -n "$oc_latest" ] || [ -z "$oc_have" ] || \
  printf '  %s!%s The current OpenClaw release could not be looked up; keeping %s.\n' "$Y" "$N" "$oc_have"
if [ -n "$oc_have" ] && version_ge "$oc_have" "$OPENCLAW_MIN" && { ! $oc_behind || ! $UPDATE_HOST_SERVICES; }; then
  ok "OpenClaw $oc_have already installed ($OC_BIN)"
  PATH="$(dirname "$OC_BIN"):$PATH"; export PATH
elif $oc_behind && version_ge "$oc_have" "$OPENCLAW_MIN" && $CHECK; then
  todo "update OpenClaw $oc_have → $oc_latest ($OC_BIN)"
elif $oc_behind && version_ge "$oc_have" "$OPENCLAW_MIN"; then
  # In place, into the prefix it is already in, named: the Node found above can
  # be another install whose npm has a root-owned global prefix (the official
  # .pkg's /usr/local while OpenClaw is under nvm), and npm -g there is EACCES.
  # npm 11 skips install scripts unless allowed; OpenClaw's own postinstall
  # prunes the old version's files.
  oc_prefix="$(dirname "$(dirname "$OC_BIN")")"
  [ -d "$oc_prefix/lib/node_modules/openclaw" ] || oc_prefix="$("$NPM" prefix -g 2>/dev/null || true)"
  [ -w "$oc_prefix/lib/node_modules" ] \
    || fail "OpenClaw $oc_have is in $oc_prefix, which $(id -un) cannot write. Update it there with the npm that installed it, then run install.sh again."
  long "updating OpenClaw $oc_have → $oc_latest" "$NPM" install -g --prefix "$oc_prefix" "openclaw@$oc_latest" --allow-scripts=openclaw \
    || fail "OpenClaw could not be updated."
  hash -r
  oc_have="$(PATH="$NODE_DIR:$PATH" openclaw_version "$OC_BIN")"
  ok "OpenClaw updated to $oc_have"
  PATH="$(dirname "$OC_BIN"):$PATH"; export PATH
else
  # A user-owned global prefix, so OpenClaw installs without sudo, unless the
  # current one is already writable (Homebrew's is).
  npm_prefix="$("$NPM" prefix -g 2>/dev/null || true)"
  if [ -z "$npm_prefix" ] || { [ ! -w "$npm_prefix/lib" ] && [ ! -w "$npm_prefix" ]; }; then
    npm_prefix="$HOME/.npm-global"
  fi
  if $CHECK; then
    todo "install OpenClaw ${oc_latest:-latest}${oc_have:+ (installed: $oc_have, below the minimum $OPENCLAW_MIN)} into $npm_prefix"
  else
    if [ "$npm_prefix" = "$HOME/.npm-global" ]; then
      mkdir -p "$npm_prefix"
      quiet "$NPM" config set prefix "$npm_prefix"
      grep -qs 'npm-global/bin' "$HOME/.zprofile" \
        || echo 'export PATH="$HOME/.npm-global/bin:$PATH"' >> "$HOME/.zprofile"
    fi
    long "installing OpenClaw ${oc_latest:-latest}" "$NPM" install -g "openclaw@${oc_latest:-latest}" --allow-scripts=openclaw \
      || fail "OpenClaw did not install."
    export PATH="$npm_prefix/bin:$PATH"
    hash -r
    OC_BIN="$npm_prefix/bin/openclaw"
    [ -x "$OC_BIN" ] || fail "OpenClaw installed, but $OC_BIN is missing."
    oc_have="$(openclaw_version "$OC_BIN")"
    ok "OpenClaw $oc_have installed"
  fi
fi
export OPENCLAW_BIN="${OC_BIN:-}" OPENCLAW_NODE="$NODE_DIR/node"
else
  step "OpenClaw (optional)"
  ok "Skipped; enable with --with-openclaw (the A2A agent remains available)"
fi

# ── 6. The release files ──────────────────────────────────────────────────────
step "Release $RELEASE_TAG"
if $CHECK; then
  # Fetched to a scratch directory and checked, so --check proves both are
  # reachable and certified without touching the install.
  tmp="$(mktemp -d)"
  if curl -fsSL -o "$tmp/re" "$REPO_RAW/$INSTALLER_COMMIT/release/realityengine" 2>>"$LOG" \
      && sha256_is "$tmp/re" "$INSTALLER_SHA256"; then ok "installer reachable, sha256 matches"
  else require "The release installer is unreachable or does not match its sha256."; fi
  if curl -fsSL -o "$tmp/im" "$REPO_RAW/$IMAGES_COMMIT/release/candidates/$RELEASE_TAG.images.json" 2>>"$LOG" \
      && sha256_is "$tmp/im" "$IMAGES_SHA256"; then ok "images file reachable, sha256 matches"
  else require "The images file is unreachable or does not match its sha256."; fi
  rm -rf "$tmp"
else
  quiet curl -fsSL -o "$WORK/realityengine.new" \
    "$REPO_RAW/$INSTALLER_COMMIT/release/realityengine" || fail "The release installer could not be downloaded."
  sha256_is "$WORK/realityengine.new" "$INSTALLER_SHA256" \
    || fail "The release installer does not match its certified sha256; it was not used."
  mv "$WORK/realityengine.new" "$WORK/realityengine" && chmod +x "$WORK/realityengine"
  quiet curl -fsSL -o "$WORK/images.json.new" \
    "$REPO_RAW/$IMAGES_COMMIT/release/candidates/$RELEASE_TAG.images.json" || fail "The images file could not be downloaded."
  sha256_is "$WORK/images.json.new" "$IMAGES_SHA256" \
    || fail "The images file does not match its certified sha256; it was not used."
  mv "$WORK/images.json.new" "$WORK/images.json"
  ok "installer and images file match their certified sha256"
fi

# ── 7. Install, start or upgrade ──────────────────────────────────────────────
RE="$WORK/realityengine"
args=(--images "$WORK/images.json")
# RE_OPENCLAW and RE_HOST_UPDATE_POLICY carry the selection to the CLI.
# Candidate pin refresh is required for the new CLI pull/update behavior.
[ -n "$INSTALL_DIR" ] && args+=(--dir "$INSTALL_DIR")
[ -n "$ENGINES" ] && args+=(--engines "$ENGINES")
installed=""
[ -f "$RE_DIR/release.json" ] && installed="$(json_get "$RE_DIR/release.json" version)"
if [ -z "$installed" ]; then
  action="install"; cmd=(install --version "$RELEASE_TAG" "${args[@]}")
elif [ "$installed" = "$RELEASE_TAG" ]; then
  action="start"; cmd=(up "${args[@]}")
else
  action="upgrade from $installed"; cmd=(upgrade --to "$RELEASE_TAG" "${args[@]}")
fi
step "RealityEngine: $action"
if $CHECK; then
  todo "realityengine ${cmd[*]}"
  if [ "$UNMET" -gt 0 ]; then
    printf '\nCheck complete: %d requirement(s) above are not met; fix them, then run without --check.\n' "$UNMET"
    exit 1
  fi
  printf '\nCheck complete. Run without --check to install.\n'
  exit 0
fi
# Free space can drop between the first check and here (a staged macOS update
# took 7 GB in 20 minutes on the v0.0.3 clean install, #1205): check again
# before anything is pulled.
if [ "$action" != start ]; then
  free_gb="$(df -g "$HOME" | awk 'NR==2 {print $4}')"
  if [ "${free_gb:-0}" -lt "$DISK_MIN_GB" ]; then
    disk_hint
    fail "At least $DISK_MIN_GB GB of free disk is needed before the images are pulled; $free_gb GB is free."
  fi
fi
[ "$action" = install ] && printf '  The first install pulls about %s images (about %s GB once unpacked). How long it takes\n  depends on your connection: about 100 minutes at a few hundred KB/s. Progress: %s\n' \
  "$IMAGES_COUNT_ABOUT" "$IMAGES_GB_ABOUT" "$LOG"
long "$action" "$RE" "${cmd[@]}" || fail "realityengine ${cmd[0]} did not finish."
ok "RealityEngine $RELEASE_TAG is running"

if [ "$action" = install ]; then
  step "Trusting the local certificate"
  printf '  macOS asks for your password so the browser accepts Manager'"'"'s certificate.\n'
  "$RE" trust-ca ${INSTALL_DIR:+--dir "$INSTALL_DIR"} >> "$LOG" 2>&1 \
    && ok "local certificate trusted" \
    || printf '  %s!%s Not trusted; run later: %s trust-ca\n' "$Y" "$N" "$RE"
fi

# ── 8. Check it ───────────────────────────────────────────────────────────────
step "Checking the services"
# Follows the install's own settings (#1201): its ports and RE_TLS from its
# .env and, with TLS on, its CA and the harness client certificate, since the
# instance registry, localAI, the A2A agent and the engines require mTLS.
env_get() { sed -n "s/^$1=//p" "$RE_DIR/.env" 2>/dev/null | tail -1; }
s=http; tls=()
if [ "$(env_get RE_TLS)" = on ]; then
  s=https
  tls=(--cacert "$RE_DIR/pki/ca/ca.crt" --cert "$RE_DIR/pki/issued/harness/cert.pem"
       --key "$RE_DIR/pki/issued/harness/key.pem")
fi
p_registry="$(env_get RE_PORT_REGISTRY)"; p_localai="$(env_get RE_PORT_LOCALAI)"
p_manager="$(env_get RE_PORT_MANAGER_UI)"; p_langchain="$(env_get RE_PORT_LANGCHAIN)"
p_openclaw="$(env_get RE_PORT_OPENCLAW)"
REGISTRY_URL="$s://localhost:${p_registry:-${RE_PORT_REGISTRY:-5999}}/re-registry.json"
bad=0
fetch() {  # url [curl args]; the stock bash 3.2 cannot expand an empty array under set -u
  local url="$1"; shift
  curl -fsS --max-time 10 ${tls[@]+"${tls[@]}"} "$@" "$url" 2>>"$LOG"
}
check() {  # name url [curl args]
  local name="$1" url="$2"; shift 2
  if fetch "$url" -o /dev/null ${1+"$@"}; then ok "$name"
  else printf '  %s✗%s %s (%s)\n' "$R" "$N" "$name" "$url"; bad=$((bad + 1)); fi
}
reg="$WORK/re-registry.json"
if fetch "$REGISTRY_URL" -o "$reg"; then
  ok "instance registry"
  i=0
  while id="$(json_get "$reg" "instances.$i.id")" && [ -n "$id" ]; do
    for kind in re pe; do
      url="$(json_get "$reg" "instances.$i.${kind}_url")"
      [ -n "$url" ] && check "$id $(echo "$kind" | tr a-z A-Z)" "$url/api/health"
    done
    i=$((i + 1))
  done
  [ "$i" -gt 0 ] || { printf '  %s✗%s the instance registry lists no engine\n' "$R" "$N"; bad=$((bad + 1)); }
else
  # Without the instance registry no engine can be checked: say so, rather
  # than report the services around them and nothing about the engines.
  printf '  %s✗%s instance registry (%s); the engines were not checked\n' "$R" "$N" "$REGISTRY_URL"
  bad=$((bad + 1))
fi
check "Manager" "https://localhost:${p_manager:-5173}" -k
check "localAI" "$s://localhost:${p_localai:-4000}/health"
check "A2A agent (LangChain)" "$s://localhost:${p_langchain:-8095}/healthz"
# OpenClaw is optional (#847): the gateway is checked only where it was asked for.
if [ "$OPENCLAW_MODE" = on ]; then
  check "OpenClaw gateway" "$s://localhost:${p_openclaw:-18789}/healthz"
fi

printf '\n%sRealityEngine %s is installed.%s\n' "$B" "$RELEASE_TAG" "$N"
# The addresses come from the CLI, which reads the install's ports and TLS
# setting. A CLI without the urls command (release-v0.0.3) printed them at the
# end of its install, start or upgrade, which went to the log.
if grep -q '^  urls)' "$RE" 2>/dev/null; then
  "$RE" urls ${INSTALL_DIR:+--dir "$INSTALL_DIR"} || true
else
  cat <<EOF

  Manager (Visualizer)   https://localhost:${p_manager:-5173}
  Instance registry      $REGISTRY_URL
  localAI API            $s://localhost:${p_localai:-4000}
  A2A agent (LangChain)  $s://localhost:${p_langchain:-8095}
  Every address:         the end of $LOG
EOF
fi
cat <<EOF

  Passwords and tokens:  $RE_DIR/state/secrets.json
  Day to day:            $RE status | logs | down | up | uninstall
  Install log:           $LOG
EOF
[ "$bad" -eq 0 ] || { printf '\n%s%d service(s) did not answer.%s Give them a minute, then: %s status\n' "$Y" "$bad" "$N" "$RE"; exit 1; }
