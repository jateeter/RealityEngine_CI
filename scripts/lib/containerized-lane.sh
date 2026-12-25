#!/usr/bin/env bash
# The local-containerized lane (RealityEngine_CI#165; ReleaseRoadmap E1).
#
# Sourced by scripts/regression-test.sh under --profile local-containerized.
# The lane runs the local lane's live stages against the RELEASE IMAGES
# instead of native processes: the same corpus, the same instance registry
# contract, the same stages, on the same hardware, so a difference between the
# two lanes is a difference between the deployments and nothing else.
#
#   --images FILE   install that images file (a published candidate, by digest)
#                   — the certifying form;
#   (no --images)   build the images from the run's worktrees with
#                   release/build-images.py and install them locally — the
#                   development form, which certifies the source, not a
#                   published artifact.
#
# The install lives in <run>/install under the fixed compose project
# re-regression; whatever that project holds is removed first, by label.
# Like the native lane, the universe is left running at the end for
# inspection; `RE_REGRESSION_KEEP=0` removes it.

CONTAINERIZED_PROJECT="${CONTAINERIZED_PROJECT:-re-regression}"

containerized_cli() {
  # The installer, from the run's own CI worktree, against the run's install.
  REALITYENGINE_DIR="$RUN_DIR/install" REALITYENGINE_PROJECT="$CONTAINERIZED_PROJECT" \
    bash "$(repo_root RealityEngine_CI)/release/realityengine" "$@"
}

# The release lane's CA, kept across runs (#808): each install adopts it
# (re_pki.py adopt, its own serial book) instead of minting a CA of its own, so
# the iPhone trusts the installs once, through the profile
# localHealthkitBridge/scripts/ca_profile.sh writes for this certificate.
# RE_RELEASE_CA_DIR moves it; the default is the release lane's PKI home.
containerized_release_ca() {
  local pki ca_dir
  pki="$(repo_root RealityEngine_CI)/scripts/lib/re_pki.py"
  ca_dir="${RE_RELEASE_CA_DIR:-$HOME/.reality-engine/pki/release}"
  RE_PKI_DIR="$ca_dir" python3 "$pki" init >/dev/null || return 1
  RE_PKI_DIR="$RUN_DIR/install/pki" python3 "$pki" adopt "$ca_dir" >/dev/null || return 1
  log "release CA: $ca_dir/ca/ca.crt ($(openssl x509 -in "$ca_dir/ca/ca.crt" -noout -fingerprint -sha256 | cut -d= -f2)); the phone trusts this one"
}

# The install's engines and localAI reach the host's Ollama through the
# release's TLS front; nothing on this lane started Ollama, and stopping a
# native universe stops it (e1-rc3-cert-20261119a). Started as startUniverse.sh
# starts it, when :11434 does not answer.
containerized_host_ollama() {
  command -v ollama >/dev/null || { log "Ollama is not installed; the install's Ollama links will fail"; return 0; }
  # `ollama list` asks the server, and fails when none answers.
  ollama list >/dev/null 2>&1 && return 0
  log "Starting the host's Ollama (:11434 did not answer)"
  ollama serve > /tmp/ollama_universe.log 2>&1 &
  for _ in $(seq 1 20); do
    ollama list >/dev/null 2>&1 && return 0
    sleep 1
  done
  log "Ollama did not answer on :11434 after 20s (log: /tmp/ollama_universe.log)"
}

# The release's Ollama TLS front is a LaunchAgent with a fixed label, serving
# :11443, the port the native lane's own front needs. The lane unloads it when
# the run ends, whether the install came up or not (#803); the install's
# containers are kept for inspection. The plist stays and the next install
# rewrites it.
containerized_front_down() {
  launchctl bootout "gui/$(id -u)/org.realityengine.ollama-tls-front" >/dev/null 2>&1 \
    && log "Unloaded the release's Ollama TLS front (org.realityengine.ollama-tls-front)"
  return 0
}

containerized_image_tag() {
  # dev-<run id>, lower-cased to the image tag alphabet.
  printf 'dev-%s' "$(printf '%s' "$RUN_ID" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9.-' '-')"
}

_containerized_port_in_use() {
  local port="$1"
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
    return $?
  fi
  python3 -c 'import socket,sys
for af,host in ((socket.AF_INET,"127.0.0.1"),(socket.AF_INET6,"::1")):
  try:
    s=socket.socket(af,socket.SOCK_STREAM); s.settimeout(0.2)
    if s.connect_ex((host,int(sys.argv[1]))) == 0:
      s.close(); sys.exit(0)
    s.close()
  except OSError:
    pass
sys.exit(1)' "$port"
}

_containerized_busy_ports() {
  local ports="${CONTAINERIZED_PREFLIGHT_PORTS:-${RE_PORT_MANAGER_UI:-5173} ${RE_PORT_MANAGER_API:-3001} ${RE_PORT_LOCALAI:-4000} ${RE_PORT_OPENCLAW:-18789} ${RE_PORT_WEBUI:-8080} ${RE_PORT_PIM:-8090} ${RE_PORT_CSS:-13000} ${RE_PORT_MCP:-7331} ${RE_PORT_REGISTRY:-5999} ${RE_PORT_GRAFANA:-3002} ${RE_PORT_PROMETHEUS:-9090} ${RE_PORT_QDRANT:-4333} ${RE_PORT_BROWSER_CDP:-9222} 13443 13444 ${RE_PORT_LIFECYCLE:-13445} ${RE_PORT_TS_PE:-3004} ${RE_PORT_GRAFANA_PROXY:-3000} ${RE_PORT_PIM_DEVICE:-8091}}"
  local owned="" busy="" p
  if [ "${CONTAINERIZED_SKIP_DOCKER_CHECK:-0}" != 1 ] && command -v docker >/dev/null 2>&1; then
    owned="$(docker ps --filter "label=com.docker.compose.project=$CONTAINERIZED_PROJECT" --format '{{.Ports}}' 2>/dev/null || true)"
  fi
  for p in $ports; do
    if _containerized_port_in_use "$p"; then
      case "$owned" in
        *":$p->"*) continue ;;
      esac
      busy="$busy $p"
    fi
  done
  printf '%s' "${busy# }"
}

# Check release host ports before building images so a running native universe
# fails fast instead of aborting after a full multi-repo image build (#819).
containerized_preflight_ports() {
  local ci="$1" busy
  busy="$(_containerized_busy_ports)"
  [ -z "$busy" ] && return 0

  if [ "${RE_CONTAINERIZED_STOP_NATIVE:-false}" = true ]; then
    log "Containerized preflight: release port(s) $busy are in use — stopping native universe first (#819)"
    if [ -n "${RE_STOP_UNIVERSE_CMD:-}" ]; then
      "$RE_STOP_UNIVERSE_CMD" || true
    else
      bash "$ci/stopUniverse.sh" --keep-ollama || true
    fi
    busy="$(_containerized_busy_ports)"
    [ -z "$busy" ] && return 0
  fi

  log "Containerized preflight failed: release port(s) $busy are already in use (likely a running native universe)."
  # Name what holds them when it is a container (#1170: a leftover asset stack).
  local p holder
  for p in $busy; do
    holder="$(docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null | awk -v p=":$p->" 'index($0, p) {print $1}' | head -1 || true)"
    [ -n "$holder" ] && log "  port $p: container $holder"
  done
  log "Stop it with './stopUniverse.sh --keep-ollama' or re-run with RE_CONTAINERIZED_STOP_NATIVE=true."
  return 1
}

# Build every release image from the run's worktrees (no --images), or take the
# given images file; either way leave <run>/reports/images.json naming exactly
# what will be installed, and check each image's revision label against the
# commit its repo was checked out at. A mismatch is a different source than
# the run certifies, and fails the build phase.
containerized_build_images() {
  local ci images
  ci="$(repo_root RealityEngine_CI)"
  containerized_preflight_ports "$ci" || return 1
  images="$REPORT_DIR/images.json"
  mkdir -p "$REPORT_DIR"
  if [ -n "$RELEASE_IMAGES_FILE" ]; then
    step "Release images: the published candidate"
    cp "$RELEASE_IMAGES_FILE" "$images"
  else
    step "Release images: build from the run's worktrees"
    run_cmd "build-release-images" python3 "$ci/release/build-images.py" \
      --workspace "$(dirname "$ci")" --tag "$(containerized_image_tag)" --out "$images" || return 1
  fi
  run_cmd "release-images-provenance" python3 - "$images" "$RUN_DIR/manifest.json" <<'PYEOF'
import json, sys
images = json.load(open(sys.argv[1]))["images"]
repos = {r["name"]: r.get("worktreeSha") for r in json.load(open(sys.argv[2])).get("repos", [])}
bad = [f"{i['name']}: built from {i['repo']} {i.get('revision','')[:12]}, run pins {str(repos.get(i['repo']))[:12]}"
       for i in images if repos.get(i["repo"]) and i.get("revision") != repos[i["repo"]]]
print(f"{len(images)} image(s); revision labels checked against the run's pins")
if bad:
    print("\n".join("  " + b for b in bad))
    sys.exit(1)
PYEOF
}

# Remove every container, volume and network of the lane's compose project,
# found by label. A previous run leaves its install up, and its run directory
# may already be gone: the run-history prune deletes old runs, which left
# e1-20261019c's volumes behind, and the next install's PIM bootstrap met a CSS
# account holding the old run's password (e1-20261019e). Only this project's
# label is matched, so nothing else on the host is touched.
containerized_remove_project() {
  local label="label=com.docker.compose.project=$CONTAINERIZED_PROJECT" ids
  ids="$(docker ps -aq --filter "$label")"
  # shellcheck disable=SC2086 # word-splitting the id list is intended
  [ -z "$ids" ] || docker rm -f $ids >/dev/null || return 1
  ids="$(docker volume ls -q --filter "$label")"
  # shellcheck disable=SC2086
  [ -z "$ids" ] || docker volume rm $ids >/dev/null || return 1
  ids="$(docker network ls -q --filter "$label")"
  # shellcheck disable=SC2086
  [ -z "$ids" ] || docker network rm $ids >/dev/null || return 1
  [ -z "$(docker ps -aq --filter "$label")$(docker volume ls -q --filter "$label")" ] || {
    log "Could not remove compose project $CONTAINERIZED_PROJECT"; return 1; }
  log "compose project $CONTAINERIZED_PROJECT: nothing left from an earlier run"
}

containerized_start() {
  local tag args=()
  step "Install the release images"
  containerized_remove_project || return 1
  if [ -n "$RELEASE_IMAGES_FILE" ]; then
    tag="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["tag"])' "$REPORT_DIR/images.json")"
    args=(--images "$REPORT_DIR/images.json")
  else
    tag="$(containerized_image_tag)"
    args=(--local)
  fi
  # The boot corpus, materialized here from the run's own worktrees by the same
  # script and manifest that built re-corpus: the stages that read machine
  # files (universal-vectors) read exactly what the engines booted.
  MACHINE_CORPUS_WORK_DIR="$RUN_DIR/corpus"
  run_cmd "materialize-boot-corpus" bash "$(repo_root RealityEngine_CI)/scripts/materialize-machine-corpus.sh" \
    "$(repo_root RealityEngine_Machines)" "$MACHINE_CORPUS_MANIFEST" "$MACHINE_CORPUS_WORK_DIR" \
    "$(repo_root localAIStack)/data/machines" || return 1
  containerized_host_ollama
  if [ "${RE_TLS:-on}" != off ]; then
    run_cmd "release-ca" containerized_release_ca || return 1
  fi
  run_cmd "install-release" containerized_cli install --version "$tag" --engines "$ENGINES_SPEC" "${args[@]}" \
    || { containerized_front_down; return 1; }
  REGISTRY_FILE="$RUN_DIR/install/registry/re-registry.json"
  RE_REGISTRY_URL="http://localhost:${RE_PORT_REGISTRY:-5999}/re-registry.json"
  # The install's TLS switch (#729, on by default): the stages reach it over
  # https, with the install's own CA and its CLI harness certificate (re_tls.py
  # and lane_curl read RE_HARNESS_TLS_*), as they do the native lane's.
  if grep -qx 'RE_TLS=on' "$RUN_DIR/install/.env" 2>/dev/null; then
    RE_REGISTRY_URL="https://localhost:${RE_PORT_REGISTRY:-5999}/re-registry.json"
    containerized_lane_tls "$RUN_DIR/install/pki"
    log "the install serves TLS 1.3 (RE_TLS=on): stages use its CA and harness certificate"
  fi
  export RE_REGISTRY_URL
  log "instance registry: $REGISTRY_FILE"
}

# containerized_lane_tls PKI_DIR: the harness's trust for the install. The
# Python stages read RE_HARNESS_TLS_* (re_tls.py). The shell stages' https calls
# go through lane_curl_get (lib/lane-tls.sh), which reads LANE_TLS_*, and
# prepare_lane_tls loads that library only on the native lane: here it was
# never defined, mqtt_bridges fell back to a bare curl with no CA or
# certificate, every mute returned 000, and the bridges stayed live through
# every stage (E1 e1go-20261224 and -b). So the library is loaded from the
# run's CI worktree and pointed at the install's PKI.
containerized_lane_tls() {
  local pki="$1" ci
  ci="$(repo_root RealityEngine_CI)"
  export RE_TLS=on RE_PKI_LANE=release RE_HARNESS_TLS_CA="$pki/ca/ca.crt" \
    RE_HARNESS_TLS_CERT="$pki/issued/harness/cert.pem" RE_HARNESS_TLS_KEY="$pki/issued/harness/key.pem"
  # shellcheck disable=SC2034  # read by lib/lane-tls.sh
  LANE_TLS_PKI="$ci/scripts/lib/re_pki.py"
  # shellcheck source-path=SCRIPTDIR source=lane-tls.sh
  . "$ci/scripts/lib/lane-tls.sh"
  # shellcheck disable=SC2034  # read by lib/lane-tls.sh's lane_curl_get
  LANE_TLS_CA="$RE_HARNESS_TLS_CA" LANE_TLS_CRL="$pki/ca/ca.crl"
  # shellcheck disable=SC2034
  LANE_TLS_HARNESS_CERT="$RE_HARNESS_TLS_CERT" LANE_TLS_HARNESS_KEY="$RE_HARNESS_TLS_KEY" LANE_TLS_READY=1
}

containerized_finish() {
  containerized_front_down
  if [ "${RE_REGRESSION_KEEP:-1}" = "0" ]; then
    containerized_remove_project || true
    log "Removed the install (RE_REGRESSION_KEEP=0)."
  else
    log "The install is left running: $RUN_DIR/install (project $CONTAINERIZED_PROJECT)."
  fi
}
