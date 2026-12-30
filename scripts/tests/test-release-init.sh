#!/usr/bin/env bash
# Unit tests for release/init/reinit.py (ReleaseRoadmap C1, C2) — no Docker, no
# network. Runs `configure` against a scratch install directory, with the files
# the re-init image carries laid out from this checkout. OpenClaw's step runs
# localOpenClawStack's scripts and is skipped here (--skip-openclaw); the live
# install test covers it.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PASS=0; FAIL=0

assert_eq() {
  if [ "$1" = "$2" ]; then echo "  PASS: $3"; PASS=$((PASS+1))
  else echo "  FAIL: $3 (expected $2, got $1)"; FAIL=$((FAIL+1)); fi
}
assert_contains() {
  case "$1" in *"$2"*) echo "  PASS: $3"; PASS=$((PASS+1)) ;;
    *) echo "  FAIL: $3"; echo "        expected to contain: $2"; echo "        actual: $(echo "$1" | head -c 300)"; FAIL=$((FAIL+1)) ;; esac
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# The image's /opt, from this checkout (release/init/Dockerfile).
OPT="$TMP/opt"
mkdir -p "$OPT/release/config" "$OPT/ci/scripts/lib" "$OPT/ci/config"
cp "$CI_DIR/release/compose.yml" "$CI_DIR/release/images.json" "$CI_DIR/release/ollama-tls-front.mjs" "$OPT/release/"
cp "$CI_DIR"/release/config/* "$OPT/release/config/"
cp "$CI_DIR/scripts/lib/instance_uuids.py" "$CI_DIR/scripts/lib/acs_keys.py" "$CI_DIR/scripts/lib/re_pki.py" "$CI_DIR/scripts/lib/re_tls_server.py" \
   "$CI_DIR/scripts/lib/tls_proxy_lane_conf.py" "$CI_DIR/scripts/lib/obs_front_conf.py" "$OPT/ci/scripts/lib/"
cp "$CI_DIR"/config/{transport-profile.json,prometheus-web.lane.yml,prometheus-health.lane.yml,grafana-datasources.lane.yml} "$OPT/ci/config/"
mkdir -p "$OPT/ci/mcp/src" && cp "$CI_DIR/mcp/src/lane-tls.js" "$OPT/ci/mcp/src/"
cp "$CI_DIR/scripts/bridge-metrics-exporter.mjs" "$OPT/ci/scripts/"
# realityengine sandbox (#605): CI's sandbox code and its imports.
cp "$CI_DIR/scripts/sandbox.py" "$OPT/ci/scripts/"
cp "$CI_DIR"/scripts/lib/{jcs.py,kline_archive.py,kline_restart.py,re_tls.py,voting_set.py} "$OPT/ci/scripts/lib/"
cp "$CI_DIR"/config/{integrations.example.json,loki-config.yml,grafana-datasources.yml,grafana-dashboards.yml,acs-mcp-policy.json} "$OPT/ci/config/"
cp -R "$CI_DIR/config/dashboards" "$OPT/ci/config/dashboards"
# localAssetStorageStack's files (the init image's `assets` build context).
LASS="$CI_DIR/../localAssetStorageStack"
mkdir -p "$OPT/assets/scripts" "$OPT/assets/lifecycle" "$OPT/assets/css"
cp "$LASS/scripts/accounts.js" "$LASS/scripts/grant-assets.js" "$OPT/assets/scripts/"
cp -R "$LASS/scripts/lib" "$OPT/assets/scripts/lib"
cp -R "$LASS/lifecycle/src" "$OPT/assets/lifecycle/src"
cp "$LASS/css/config.json" "$OPT/assets/css/"

INSTALL="$TMP/install"
reinit() {
  set +e
  OUT="$(REINIT_OPT="$OPT" HOST_IP=192.0.2.10 python3 "$CI_DIR/release/init/reinit.py" "$@" 2>&1)"
  RC=$?
  set -e
}
json() { python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))" "$@"; }

echo "a multi-instance spec"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw
assert_eq "$RC" 0 "configure exits 0"
for f in compose.yml compose.engines.yml .env release.json registry/re-registry.json \
         registry/re-registry.internal.json config/integrations.json config/prometheus.yml \
         config/file_sd/reality-engine-targets.json certs/ca.crt certs/server.crt state/secrets.json \
         engines/cpp-1.env engines/cpp-2.env engines/lsp-1.env engines/scala-1.env; do
  [ -f "$INSTALL/$f" ] && { PASS=$((PASS+1)); } || { echo "  FAIL: $f was not written"; FAIL=$((FAIL+1)); }
done
echo "  PASS: every install file was written"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "[i['id'] for i in d['instances']]")" \
  "['scala-1', 'cpp-1', 'cpp-2', 'lsp-1']" "the instance registry lists every instance, in band order"

echo "ports: a band per engine type, a stride of 10 per instance, PE then RE"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "[(i['id'],i['pe_port'],i['re_port']) for i in d['instances']]")" \
  "[('scala-1', 6100, 6101), ('cpp-1', 6300, 6301), ('cpp-2', 6310, 6311), ('lsp-1', 6600, 6601)]" "host ports"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "d['instances'][2]['pe_url']")" "https://localhost:6310" "host view: localhost addresses, https by default (#729)"
assert_eq "$(json "$INSTALL/registry/re-registry.internal.json" "d['instances'][2]['pe_url']")" "https://engine-cpp-2-pe:3004" "internal view: container addresses"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "d['host']")" "192.0.2.10" "the registry's host is the Mac's LAN address"

echo "the services block is the native instance registry's contract"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "sorted(d['services'])")" \
  "['langchain_agent', 'localai_api', 'manager_backend', 'manager_frontend', 'mcp', 'openclaw_gateway', 'qdrant', 'registry']" "host view service names"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "d['services']['localai_api']")" \
  "{'url': 'https://localhost:4000', 'port': 4000}" "each service is {url, port} over https when --tls on (#834)"
assert_eq "$(json "$INSTALL/registry/re-registry.internal.json" "d['services']['localai_api']['url']")" \
  "https://localai-api:8000" "internal view: container https address when --tls on (#834)"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "all(v['url'].startswith('https://') for v in d['services'].values())")" \
  "True" "host view: zero http:// URLs in services when --tls on (#834)"
assert_eq "$(json "$INSTALL/registry/re-registry.internal.json" "all(v['url'].startswith('https://') for v in d['services'].values())")" \
  "True" "internal view: zero http:// URLs in services when --tls on (#834)"

echo "instance UUIDs (#296)"
U1="$(json "$INSTALL/registry/re-registry.json" "[i['instance_uuid'] for i in d['instances']]")"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "len(set(i['instance_uuid'] for i in d['instances']))")" 4 "four instances, four UUIDs"
assert_contains "$(cat "$INSTALL/engines/cpp-2.env")" "INSTANCE_CLOCK_DIR=/var/lib/reality-engine/clock" "the env file names the clock"
assert_contains "$(cat "$INSTALL/engines/cpp-2.env")" "MQTT_CLIENT_ID=re-pe-cpp-2-" "the env file names the PE's MQTT client id"
assert_eq "$(cat "$INSTALL"/engines/*.env | grep -c '^MQTT_CLIENT_ID=')" 4 "every instance has an MQTT client id"
assert_eq "$(cat "$INSTALL"/engines/*.env | grep '^MQTT_CLIENT_ID=' | sort -u | wc -l | tr -d ' ')" 4 "no two PEs share an MQTT client id"
CPP2="$(json "$INSTALL/registry/re-registry.json" "d['instances'][2]['instance_uuid']")"
assert_contains "$(cat "$INSTALL/engines/cpp-2.env")" "INSTANCE_UUID=$CPP2" "and the instance's UUID"
# Each PE is a participant of its own (#600): its UUID, distinct from every RE's.
CPP2PE="$(json "$INSTALL/registry/re-registry.json" "d['instances'][2]['pe_uuid']")"
assert_contains "$(cat "$INSTALL/engines/cpp-2.pe.env")" "PE_INSTANCE_UUID=$CPP2PE" "the PE env file names the PE's UUID"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "len(set([i['instance_uuid'] for i in d['instances']] + [i['pe_uuid'] for i in d['instances']]))")" 8 "four REs and four PEs, eight UUIDs"
assert_eq "$(python3 "$CI_DIR/scripts/lib/instance_uuids.py" check-registry "$INSTALL/registry/re-registry.json" >/dev/null 2>&1; echo $?)" 0 "the instance registry passes check-registry"
assert_contains "$(cat "$INSTALL/compose.engines.yml")" "cpp-2.pe.env" "the PE service loads its env file"
# The K-line and ISRE composition stores (#603): named volumes, one per role.
assert_contains "$(cat "$INSTALL/engines/cpp-2.env")" "INSTANCE_KLINE_DIR=/var/lib/reality-engine/klines" "the RE env file names the K-line store"
assert_contains "$(cat "$INSTALL/engines/cpp-2.pe.env")" "INSTANCE_ISRE_DIR=/var/lib/reality-engine/isre" "the PE env file names the ISRE store"
assert_eq "$(grep -c 'engine-klines:/var/lib/reality-engine/klines' "$INSTALL/compose.engines.yml")" 4 "every RE mounts the K-line store volume"
assert_eq "$(grep -c 'pe-isre:/var/lib/reality-engine/isre' "$INSTALL/compose.engines.yml")" 4 "every PE mounts the ISRE store volume"
# K-line capture at boot (#603): off unless configured, both halves together.
assert_contains "$(cat "$INSTALL/engines/cpp-2.env")" "RE_KLINE_CAPTURE=0" "K-line capture is off at boot by default (RE)"
assert_contains "$(cat "$INSTALL/engines/cpp-2.pe.env")" "RE_ISRE_CAPTURE=0" "K-line capture is off at boot by default (PE)"
assert_contains "$(cat "$INSTALL/.env")" "RE_KLINE_CAPTURE=off" "the install records capture off"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw --kline-capture on >/dev/null
assert_contains "$(cat "$INSTALL/engines/lsp-1.env")" "RE_KLINE_CAPTURE=1" "--kline-capture on boots the REs capturing"
assert_contains "$(cat "$INSTALL/engines/lsp-1.pe.env")" "RE_ISRE_CAPTURE=1" "--kline-capture on boots the PEs capturing"
assert_contains "$(cat "$INSTALL/.env")" "RE_KLINE_CAPTURE=on" "the install records capture on, so up and upgrade keep it"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw >/dev/null
assert_contains "$(cat "$INSTALL/engines/lsp-1.env")" "RE_KLINE_CAPTURE=0" "reconfiguring without the flag returns to off"
assert_contains "$(cat "$INSTALL/compose.yml")" "--klines" "prepare makes the K-line store writable"
LOCALAI_UUID="$(sed -n 's/^LOCALAI_INSTANCE_UUID=//p' "$INSTALL/engines/localai.env")"
assert_eq "$(python3 -c "import uuid,sys; print(str(uuid.UUID(sys.argv[1])) == sys.argv[1])" "$LOCALAI_UUID" 2>/dev/null)" "True" \
  "localAI gets its clock participant UUID (localAIStack#140)"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "'$LOCALAI_UUID' in [i['instance_uuid'] for i in d['instances']] + [i['pe_uuid'] for i in d['instances']]")" \
  "False" "localAI's UUID is no engine participant's"
assert_contains "$(cat "$INSTALL/compose.engines.yml")" "localai.env" "the localAI service loads its env file"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw
assert_eq "$(json "$INSTALL/registry/re-registry.json" "[i['instance_uuid'] for i in d['instances']]")" "$U1" "a re-run keeps every UUID"
reinit configure --install "$INSTALL" --engines cpp:1 --version dev --skip-openclaw
assert_eq "$(json "$INSTALL/registry/re-registry.json" "[i['id'] for i in d['instances']]")" "['cpp-1']" "a smaller spec registers only its instances"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw
assert_eq "$(json "$INSTALL/registry/re-registry.json" "d['instances'][2]['instance_uuid']")" "$CPP2" "an instance that returns keeps its UUID"

echo "the generated engine services"
ENG="$(cat "$INSTALL/compose.engines.yml")"
for s in engine-scala-1-re engine-scala-1-pe engine-cpp-1-re engine-cpp-2-pe engine-lsp-1-re engine-lsp-1-pe; do
  assert_contains "$ENG" "  $s:" "$s"
done
assert_contains "$ENG" '"https://engine-cpp-2-re:3000"' "a PE is paired with its own RE"
assert_contains "$ENG" '"6310:3004"' "and published on its band port"
assert_contains "$ENG" '${RE_IMAGE_SCALA_PE}' "the Scala PE uses its own image"
assert_eq "$(grep -c 'OLLAMA_BASE_URL.*https://host.docker.internal:11443' "$INSTALL/compose.engines.yml")" 4 \
  "every PE reaches native Ollama on the host through its TLS front (TLS on by default)"
assert_contains "$(cat "$INSTALL/ollama-front/profile.env" 2>/dev/null)" "RE_TLS_GROUPS=X25519MLKEM768" "the front serves the profile's groups"
python3 - "$INSTALL/compose.engines.yml" <<'PY' && { echo "  PASS: compose.engines.yml parses as YAML"; PASS=$((PASS+1)); } || { echo "  FAIL: compose.engines.yml is not valid YAML"; FAIL=$((FAIL+1)); }
import sys
try:
    import yaml
except ImportError:
    sys.exit(0)
d = yaml.safe_load(open(sys.argv[1]))
# Four instances' RE and PE, localAI, and Manager's TypeScript PE with its own RE.
assert len(d["services"]) == 11, d["services"].keys()
assert {"ts-pe-re", "perception-engine-backend"} <= set(d["services"])
assert set(d["services"]["localai-api"]["depends_on"]) == {s for s in d["services"] if s.endswith("-pe")}
PY

echo "Prometheus targets follow the spec"
assert_eq "$(json "$INSTALL/config/file_sd/perception-engine-targets.json" "[t['targets'][0] for t in d]")" \
  "['engine-scala-1-pe:3004', 'engine-cpp-1-pe:3004', 'engine-cpp-2-pe:3004', 'engine-lsp-1-pe:3004']" "PE targets"
assert_eq "$(json "$INSTALL/config/file_sd/reality-engine-targets.json" "d[1]['labels']['instance']")" "cpp-1" "labelled by instance"

echo ".env, secrets and certificates"
ENV="$(cat "$INSTALL/.env")"
assert_contains "$ENV" "COMPOSE_FILE=compose.yml:compose.engines.yml:compose.assets.yml:compose.tls.yml" "COMPOSE_FILE joins the files, the TLS overlay by default"
assert_contains "$ENV" "RE_IMAGE_CPP=ghcr.io/jateeter/re-cpp:dev" "without an images file, images are by tag"
assert_contains "$ENV" "HEALTHKIT_PE_SCOPE_URLS=https://engine-scala-1-pe:3004,https://engine-cpp-1-pe:3004" "PIM reaches every PE"
# GNU stat first: on Linux, BSD `stat -f` is a filesystem query that succeeds.
assert_eq "$(stat -c %a "$INSTALL/.env" 2>/dev/null || stat -f %Lp "$INSTALL/.env")" 600 ".env is 0600"
S1="$(json "$INSTALL/state/secrets.json" "d['OPENCLAW_GATEWAY_TOKEN']")"
reinit configure --install "$INSTALL" --engines cpp:1 --version dev --skip-openclaw
assert_eq "$(json "$INSTALL/state/secrets.json" "d['OPENCLAW_GATEWAY_TOKEN']")" "$S1" "secrets are generated once and kept"
SAN="$(openssl x509 -in "$INSTALL/certs/server.crt" -noout -ext subjectAltName)"
assert_contains "$SAN" "IP Address:192.0.2.10" "the certificate covers the LAN address"
assert_contains "$SAN" "DNS:visualizer-backend" "and the TLS backend's name"
openssl verify -CAfile "$INSTALL/certs/ca.crt" "$INSTALL/certs/server.crt" >/dev/null 2>&1 \
  && { echo "  PASS: signed by the install's CA"; PASS=$((PASS+1)); } || { echo "  FAIL: not signed by the CA"; FAIL=$((FAIL+1)); }
# One CA per install (#729): certs/ is issued from pki/, re-init's own RSA CA is retired.
cmp -s "$INSTALL/certs/ca.crt" "$INSTALL/pki/ca/ca.crt" \
  && { echo "  PASS: certs/ca.crt is the install's re_pki CA"; PASS=$((PASS+1)); } || { echo "  FAIL: certs/ca.crt is not pki/ca/ca.crt"; FAIL=$((FAIL+1)); }
assert_eq "$([ -e "$INSTALL/certs/ca.key" ] && echo present || echo absent)" absent "no CA private key in certs/"
assert_contains "$(openssl pkey -in "$INSTALL/certs/server.key" -noout -text 2>/dev/null | head -1)" "Private-Key: (384 bit" "the server key is the profile's P-384, not RSA"
printf 'stale' > "$INSTALL/certs/ca.key"
REINIT_OPT="$OPT" HOST_IP=192.0.2.11 python3 "$CI_DIR/release/init/reinit.py" configure --install "$INSTALL" --engines cpp:1 --version dev --skip-openclaw >/dev/null 2>&1
assert_contains "$(openssl x509 -in "$INSTALL/certs/server.crt" -noout -ext subjectAltName)" "IP Address:192.0.2.11" "a new LAN address re-issues the certificate"
assert_eq "$([ -e "$INSTALL/certs/ca.key" ] && echo present || echo absent)" absent "an upgraded install loses the retired RSA CA key"
reinit configure --install "$INSTALL" --engines cpp:1 --version dev --skip-openclaw >/dev/null

echo "an images file pins by digest"
cat > "$TMP/images.json" <<'J'
{"images": [{"name": "re-cpp", "ref": "ghcr.io/jateeter/re-cpp", "digest": "sha256:aaaa"}]}
J
reinit configure --install "$INSTALL" --engines cpp:1 --version release-v0.0.1 --images "$TMP/images.json" --skip-openclaw
assert_contains "$(cat "$INSTALL/.env")" "RE_IMAGE_CPP=ghcr.io/jateeter/re-cpp@sha256:aaaa" "a digest from the images file"
assert_contains "$(cat "$INSTALL/.env")" "RE_IMAGE_LSP=ghcr.io/jateeter/re-lsp:release-v0.0.1" "others fall back to the version tag"

echo "bad specs are refused"
for bad in "cpp" "cpp:21" "cpp:1,cpp:2" "cpp:0" ""; do
  reinit configure --install "$TMP/bad" --engines "$bad" --version dev --skip-openclaw
  assert_eq "$RC" 1 "refused: '$bad'"
done

echo "the integration registry uses container addresses"
INT="$(cat "$INSTALL/config/integrations.json")"
case "$INT" in *"localhost:4000"*) echo "  FAIL: integrations.json still names localhost:4000"; FAIL=$((FAIL+1)) ;;
  *) echo "  PASS: no host address left"; PASS=$((PASS+1)) ;; esac
assert_contains "$INT" "wss://host.docker.internal:18789" "the ACP gateway is the Mac's native gateway, reached from the containers"

echo
# ── The gateway is native: no gateway image, and the CDP port is allocated ───
assert_eq "$(python3 -c 'import json,sys; print(any(i["name"]=="re-openclaw-gateway" for i in json.load(open(sys.argv[1]))["images"]))' "$CI_DIR/release/images.json")" "False" "images.json has no gateway image"
assert_eq "$(grep -c '^  openclaw-gateway:' "$CI_DIR/release/compose.yml" || true)" "0" "compose.yml has no gateway service"
assert_contains "$(cat "$CI_DIR/release/compose.yml")" '127.0.0.1:${RE_PORT_BROWSER_CDP:-9222}:9223' "the browser publishes CDP on loopback only"


echo "the Grafana dashboards have data in a release install"
# rc3 showed No Data on four dashboards: their Loki panels selected only the
# native lane's source="host" while the release's Promtail labels its streams
# source="compose", and the AI bridge metrics came from an exporter only the
# native lane ran.
assert_eq "$(grep -l 'source=\\"host\\"' "$INSTALL"/config/dashboards/*.json 2>/dev/null | wc -l | tr -d ' ')" "0" \
  "no dashboard selects the native lane's log streams alone"
assert_contains "$(cat "$INSTALL/config/promtail.yml")" "replacement: compose" "the release's Promtail labels its streams source=compose"
assert_eq "$([ -f "$INSTALL/config/bridge-metrics-exporter.mjs" ] && echo yes || echo no)" "yes" "re-init writes the bridge exporter"
assert_contains "$(cat "$INSTALL/config/prometheus.yml")" "bridge-metrics:7342" "Prometheus scrapes the bridge exporter"
assert_contains "$(cat "$INSTALL/compose.yml")" "./config/bridge-metrics-exporter.mjs:/opt/bridge/bridge-metrics-exporter.mjs:ro" \
  "the bridge-metrics service runs it"
assert_contains "$(cat "$CI_DIR/release/init/Dockerfile")" "COPY scripts/bridge-metrics-exporter.mjs /opt/ci/scripts/" \
  "the re-init image carries it"

echo "lane certificates (#729): issued on every configure, used only with --tls on"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw --tls off
assert_eq "$RC" 0 "configure --tls off exits 0"
[ -f "$INSTALL/pki/ca/ca.crt" ] && [ -f "$INSTALL/pki/issued/cpp-2/chain.pem" ] && [ -f "$INSTALL/pki/issued/registry/chain.pem" ] \
  && [ -f "$INSTALL/pki/issued/manager/chain.pem" ] && [ -f "$INSTALL/pki/issued/harness/cert.pem" ]
assert_eq "$?" 0 "the install CA and every certificate are issued with TLS off"
assert_eq "$(grep -c RE_TLS_CERT "$INSTALL/compose.engines.yml" || true)" 0 "TLS off: no engine carries RE_TLS_*"
uuid="$(json "$INSTALL/release.json" "[i['instance_uuid'] for i in d['instances'] if i['id']=='cpp-2'][0]")"
[ -n "$uuid" ]; assert_eq "$?" 0 "cpp-2 has an instance UUID"
assert_contains "$(openssl x509 -in "$INSTALL/pki/issued/cpp-2/cert.pem" -noout -ext subjectAltName)" \
  "URI:urn:uuid:$uuid" "an instance certificate carries its urn:uuid"
assert_contains "$(openssl x509 -in "$INSTALL/pki/issued/cpp-2/cert.pem" -noout -ext subjectAltName)" "DNS:engine-cpp-2-re" \
  "and its compose service names"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw --tls on
assert_eq "$RC" 0 "configure --tls on exits 0"
assert_contains "$(cat "$INSTALL/compose.engines.yml")" "RE_TLS_CERT" "TLS on: the engines carry RE_TLS_*"
assert_contains "$(cat "$INSTALL/compose.engines.yml")" "./pki/issued/cpp-2:/run/re-tls/instance:ro" "each mounts its own certificate"
assert_eq "$(grep -c 'pki/ca/ca.key' "$INSTALL/compose.engines.yml" "$INSTALL/compose.tls.yml" | awk -F: '{s+=$2} END {print s}')" 0 "the CA key is mounted nowhere"
assert_contains "$(cat "$INSTALL/compose.engines.yml")" "https://engine-cpp-2-re:3000" "a PE reaches its RE over https"
assert_contains "$(cat "$INSTALL/compose.engines.yml")" "--certificate=/run/re-tls/instance/chain.pem" "health checks present the certificate"
assert_contains "$(cat "$INSTALL/.env")" "COMPOSE_FILE=compose.yml:compose.engines.yml:compose.assets.yml:compose.tls.yml" "the TLS overlay is in COMPOSE_FILE"
assert_contains "$(cat "$INSTALL/.env")" "RE_TLS=on" ".env records the switch"
assert_contains "$(cat "$INSTALL/compose.tls.yml")" "registry" "the instance registry serves TLS"
# Rust and Go, voters since 2026-12-09 (owner, #839): in the instance
# registry without a role, each on its own band; either alone configures.
reinit configure --install "$TMP/rust" --engines cpp:1,lsp:1,scala:1,rust:1 --version dev --skip-openclaw
assert_eq "$RC" 0 "a spec with rust:1 configures"
assert_eq "$(python3 -c "import json; print([(i['id'], i.get('role', 'voter'), i['pe_port']) for i in json.load(open('$TMP/rust/registry/re-registry.json'))['instances'] if i['runtime']=='rust'])")" "[('rust-1', 'voter', 6900)]" "rust-1 is a voter on 6900"
assert_contains "$(cat "$TMP/rust/compose.engines.yml")" "/app/bin/perception-engine" "rust-1's PE runs from re-rust"
reinit configure --install "$TMP/rustonly" --engines rust:1 --version dev --skip-openclaw
assert_eq "$RC" 0 "a spec of rust alone configures: rust is a voter"
# Go (#968): its own band, its image's entrypoint.
reinit configure --install "$TMP/go" --engines cpp:1,lsp:1,scala:1,rust:1,go:1 --version dev --skip-openclaw
assert_eq "$RC" 0 "a spec with go:1 configures"
assert_eq "$(python3 -c "import json; print([(i['id'], i.get('role', 'voter'), i['pe_port'], i['re_port']) for i in json.load(open('$TMP/go/registry/re-registry.json'))['instances'] if i['runtime']=='go'])")" "[('go-1', 'voter', 5850, 5851)]" "go-1 is a voter on its reserved 5850/5851 (#838)"
# The Go band never lands on another fixed release port (the instance registry's 5999 among them).
GO_CLASH="$(REINIT_OPT="$OPT" python3 - "$CI_DIR/release/init" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import reinit as r
def ports(rt):
    return set(p for i in r.instances([(rt, r.MAX_PER_RUNTIME)]) for p in (i["pe_port"], i["re_port"]))
others = set(r.HOST_PORTS.values())
for rt in r.RUNTIMES:
    if rt != "go":
        others |= ports(rt)
print(sorted(ports("go") & others))
PY
)"
assert_eq "$GO_CLASH" "[]" "20 Go instances collide with no other band or service port"
GOY="$(python3 -c "import re,sys; y=open('$TMP/go/compose.engines.yml').read(); print('\n'.join(b for b in re.split(r'(?m)^  (?=\S)', y) if b.startswith('engine-go-1')))")"
assert_contains "$GOY" "RE_IMAGE_GO" "go-1 runs from re-go"
assert_contains "$GOY" "RE_TLS_CERT" "go-1's services take the instance certificate, which its entrypoint fronts"
assert_contains "$GOY" "RE_URL" "go-1's PE names its RE"
reinit configure --install "$TMP/goonly" --engines go:1,rust:1 --version dev --skip-openclaw
assert_eq "$RC" 0 "a spec of Go and Rust alone configures: both vote"
# The default install carries all five voters from release-v0.0.3 (owner, 2026-12-03; #839).
assert_contains "$(grep '^ENGINES="${ENGINES:-' "$CI_DIR/release/realityengine")" "cpp:1,lsp:1,scala:1,rust:1,go:1" "the installer defaults to the five voters"

# The asset storage stack and Rust (owner, 2026-11-12).
ASSETSY="$(cat "$INSTALL/compose.assets.yml" 2>/dev/null)"
assert_contains "$ASSETSY" "solidproject/community-server:7.3.1@sha256:" "assets-css runs the pinned upstream CSS"
assert_contains "$ASSETSY" "RE_IMAGE_DOKIELI" "assets-dokieli runs the release image"
assert_contains "$ASSETSY" "RE_IMAGE_LIFECYCLE" "the lifecycle runs the release image"
assert_contains "$ASSETSY" "assets-grant" "a one-shot grants the lifecycle its access"
assert_contains "$ASSETSY" "LIFECYCLE_URL" "Manager's instantiation reaches the lifecycle"
# Each workflow step's agent is dispatched over A2A (#841): Manager's
# instantiation runs the a2a driver against langchain-agent, which derives the
# clone's agent against the agent corpus the corpus job seeds.
assert_contains "$ASSETSY" "INSTANTIATION_AGENT: \"a2a\"" "workflow steps dispatch over A2A"
assert_contains "$ASSETSY" "langchain-agent:8090" "to localLangChainStack on the install network"
assert_contains "$(cat "$CI_DIR/release/compose.yml")" "agent-corpus:/RealityEngine_Machines:ro" "langchain-agent mounts the agent corpus"
assert_contains "$(cat "$CI_DIR/release/corpus/Dockerfile")" "/corpus/agent-corpus/machine_factory/domains/ifrs-accounting/templates/" "the corpus image carries the IFRS templates the derivation binds to"
# The lifecycle enacts the domains' review rules on a release install (#1056):
# the corpus image carries domains/review-rules/, the corpus job seeds the
# review-rules volume, and the lifecycle mounts it as REVIEW_RULES_DIR.
RR="$(python3 -c 'import json, sys, yaml
svc = yaml.safe_load(open(sys.argv[1]))["services"]["lifecycle"]
print(svc["environment"].get("REVIEW_RULES_DIR"), "review-rules:/review-rules:ro" in svc["volumes"],
      svc["depends_on"].get("corpus", {}).get("condition"))' "$INSTALL/compose.assets.yml")"
assert_eq "$RR" "/review-rules True service_completed_successfully" "the lifecycle reads the review rules the corpus job seeded"
RRC="$(python3 -c 'import sys, yaml
c = yaml.safe_load(open(sys.argv[1]))
print("review-rules:/volumes/review-rules" in c["services"]["corpus"]["volumes"], "review-rules" in c["volumes"])' "$CI_DIR/release/compose.yml")"
assert_eq "$RRC" "True True" "the corpus job writes the review-rules volume"
assert_contains "$(cat "$CI_DIR/release/corpus/Dockerfile")" "COPY --from=machines domains/review-rules/ /corpus/review-rules/" "the corpus image carries the review rules"
assert_contains "$(cat "$CI_DIR/release/corpus/Dockerfile")" "for d in boot localai-machines review-rules agent-corpus; do" "and refreshes them, and the agent corpus, every boot"
assert_contains "$(cat "$INSTALL/.env")" "COMPOSE_FILE=compose.yml:compose.engines.yml:compose.assets.yml" "the asset stack is in COMPOSE_FILE"
assert_contains "$(cat "$INSTALL/assets/runtime/registry.json" 2>/dev/null)" "https://lifecycle:8443/" "the stack's service file names the lifecycle"
assert_eq "$([ -f "$INSTALL/assets/scripts/grant-assets.js" ] && echo yes)" yes "the provisioning scripts are in the install"
# Every relative import of the install's asset scripts resolves inside the
# install: grant-assets.js imported scripts/lib/secrets-home.js, which neither
# the image nor the install carried, and assets-grant failed on the first line
# of e1-rc1-cert-20261119c.
MISSING="$(node -e '
const fs = require("fs"), path = require("path");
const root = process.argv[1], seen = new Set(), missing = [];
const walk = (f) => {
  if (seen.has(f)) return; seen.add(f);
  if (!fs.existsSync(f)) { missing.push(path.relative(root, f)); return; }
  const src = fs.readFileSync(f, "utf8");
  for (const m of src.matchAll(/(?:from\s+|import\s*\(\s*)["\x27](\.{1,2}\/[^"\x27]+)["\x27]/g)) walk(path.resolve(path.dirname(f), m[1]));
};
for (const n of ["accounts.js", "grant-assets.js"]) walk(path.join(root, "scripts", n));
console.log(missing.join(" "));
' "$INSTALL/assets")"
assert_eq "$MISSING" "" "every relative import of the install's asset scripts is in the install"
# assets-grant finds the accounts where the install keeps them: the directory
# the install's own secrets-home.js resolves from the service's environment is
# the mount of ./assets/.secrets. It resolved /root/.reality-engine/secrets/
# localAssetStorageStack, which nothing mounted (e1-rc2-cert-20261119a).
GRANT_HOME="$(python3 -c '
import json, sys, yaml
svc = yaml.safe_load(open(sys.argv[1]))["services"]["assets-grant"]
print(json.dumps(svc.get("environment") or {}))' "$INSTALL/compose.assets.yml" \
  | HOME=/root node --input-type=module -e '
let s = ""; for await (const c of process.stdin) s += c;
const { secretsHome } = await import(process.argv[1]);
console.log(secretsHome({ HOME: "/root", ...JSON.parse(s) }));' "$INSTALL/assets/scripts/lib/secrets-home.js")"
GRANT_MOUNT="$(python3 -c '
import sys, yaml
svc = yaml.safe_load(open(sys.argv[1]))["services"]["assets-grant"]
print(next((v.split(":")[1] for v in svc.get("volumes", []) if v.split(":")[0] == "./assets/.secrets"), ""))' "$INSTALL/compose.assets.yml")"
assert_eq "$GRANT_HOME" "$GRANT_MOUNT" "assets-grant's secrets home is the mount of the install's assets/.secrets"
# The Go observability services behind OpenSSL fronts (#729, #1067): each
# service joins its front's network namespace (matching Qdrant's front in #1062)
# so restarting the service never strands the front in a dead namespace.
OBS_TLS="$(python3 -c '
import json, sys, yaml
class L(yaml.SafeLoader): pass
L.add_constructor("!reset", lambda l, n: "RESET")
s = yaml.load(open(sys.argv[1]), Loader=L)["services"]
print(json.dumps({k: s[k] for k in ("loki", "loki-front", "prometheus", "prometheus-front", "grafana", "grafana-front")}))' "$INSTALL/compose.tls.yml")"
assert_contains "$OBS_TLS" '"network_mode": "service:loki-front"' "Loki joins its front's network namespace (#1067)"
assert_contains "$OBS_TLS" '"network_mode": "service:prometheus-front"' "Prometheus joins its front's network namespace (#1067)"
assert_contains "$OBS_TLS" '"network_mode": "service:grafana-front"' "Grafana joins its front's network namespace (#1067)"
assert_contains "$OBS_TLS" '"loki-front": {"condition": "service_started", "restart": true}' "Loki restarts when loki-front recreates"
assert_contains "$OBS_TLS" '"prometheus-front": {"condition": "service_started", "restart": true}' "Prometheus restarts when prometheus-front recreates"
assert_contains "$OBS_TLS" '"grafana-front": {"condition": "service_started", "restart": true}' "Grafana restarts when grafana-front recreates"
assert_contains "$OBS_TLS" '"aliases": ["loki"]' "loki-front holds the network name loki"
assert_contains "$OBS_TLS" '"aliases": ["prometheus"]' "prometheus-front holds the network name prometheus"
assert_contains "$OBS_TLS" '"aliases": ["grafana"]' "grafana-front holds the network name grafana"
assert_contains "$OBS_TLS" '"127.0.0.1:${RE_PORT_PROMETHEUS:-9090}:9090"' "prometheus-front publishes Prometheus host port"
assert_contains "$OBS_TLS" '"127.0.0.1:${RE_PORT_GRAFANA:-3002}:3000"' "grafana-front publishes Grafana host port"
assert_contains "$OBS_TLS" '127.0.0.1:9091' "Prometheus listens on its container's loopback"
assert_contains "$(cat "$INSTALL/config/fronts/loki.conf" 2>/dev/null)" "ssl_verify_client      on;" "Loki's front requires the lane certificate"
# Dev/native lane observability TLS overlay parses cleanly with the same
# reversed namespace joins (#1067).
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  DEV_OBS_CFG="$( (cd "$CI_DIR" && COMPOSE_FILE=docker-compose.yml:docker-compose.observability-tls.yml \
    OBS_TLS_DIR="$TMP/obs-tls" MACHINES_DIR="$CI_DIR/../RealityEngine_Machines" \
    docker compose config) 2>&1)"
  assert_eq "$?" 0 "docker compose reads the dev observability TLS overlay (#1067)"
  assert_contains "$DEV_OBS_CFG" "network_mode: service:loki-front" "dev overlay: loki joins loki-front"
  assert_contains "$DEV_OBS_CFG" "network_mode: service:prometheus-front" "dev overlay: prometheus joins prometheus-front"
  assert_contains "$DEV_OBS_CFG" "network_mode: service:grafana-front" "dev overlay: grafana joins grafana-front"
fi
assert_contains "$(cat "$CI_DIR/scripts/regression-test.sh")" "for svc in browser loki-front prometheus-front grafana-front qdrant-front;" "release transport-probe joins front namespaces (#1067)"
assert_contains "$(cat "$CI_DIR/scripts/regression-test.sh")" "com.docker.compose.service=loki-front" "native transport-probe joins loki-front namespace (#1067)"
assert_contains "$(cat "$INSTALL/compose.tls.yml")" "https://registry:8000/re-registry.internal.json" "Manager reads the registry over https"
assert_contains "$(cat "$INSTALL/compose.tls.yml")" "./pki/issued/manager:/run/re-tls/instance:ro" "Manager carries its lane certificate"
assert_contains "$(cat "$INSTALL/compose.tls.yml")" "./pki/issued/langchain-agent:/run/re-tls/instance:ro" "langchain-agent carries its lane certificate"
assert_contains "$(cat "$INSTALL/config/nginx.lane.conf")" "ssl_protocols       TLSv1.3;" "tls-proxy's lane config: TLS 1.3 only"
# Third-party listeners and the signature list (#1062): Qdrant behind its front,
# joining the front's namespace; CSS, PIM's bootstrap and Redis read the list
# through OPENSSL_CONF from the install's copy of release/config/openssl-profile.cnf.
LOCALAI_TLS="$(python3 -c '
import json, sys, yaml
class L(yaml.SafeLoader): pass
L.add_constructor("!reset", lambda l, n: "RESET")
s = yaml.load(open(sys.argv[1]), Loader=L)["services"]
print(json.dumps({k: s[k] for k in ("qdrant", "qdrant-front", "redis", "css", "pim-bootstrap")}))' "$INSTALL/compose.tls.yml")"
assert_contains "$LOCALAI_TLS" '"network_mode": "service:qdrant-front"' "Qdrant joins its front's network namespace"
assert_contains "$LOCALAI_TLS" '"QDRANT__SERVICE__HOST": "127.0.0.1"' "Qdrant listens on loopback only"
assert_contains "$LOCALAI_TLS" '"aliases": ["qdrant"]' "the front holds the network name qdrant"
assert_contains "$LOCALAI_TLS" '"ports": "RESET"' "Qdrant's own ports are reset (the front publishes)"
assert_contains "$LOCALAI_TLS" '"127.0.0.1:${RE_PORT_QDRANT:-4333}:6333"' "the front publishes Qdrant's host port"
assert_eq "$(grep -o 'OPENSSL_CONF' "$INSTALL/compose.tls.yml" | wc -l | tr -d ' ')" 3 "PIM's CSS, its bootstrap and Redis read the signature list"
assert_contains "$(cat "$INSTALL/compose.assets.yml")" "openssl-profile.cnf:/etc/re-tls/openssl-profile.cnf:ro" "assets-css reads the signature list"
assert_contains "$(cat "$INSTALL/config/openssl-profile.cnf" 2>/dev/null)" "ClientSignatureAlgorithms = " "the install carries the signature list's OpenSSL config"
assert_contains "$(cat "$INSTALL/config/qdrant-front.conf" 2>/dev/null)" "grpc_pass                    grpcs://127.0.0.1:6344;" "the install carries Qdrant's front"
# Compose itself reads the overlay as written (`!reset`, a network_mode joined to
# a service that holds the ports and the name).
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  CC_ERR="$( (cd "$INSTALL" && docker compose config -q) 2>&1)"
  assert_eq "$?" 0 "docker compose reads the TLS install's files ${CC_ERR:+($CC_ERR)}"
else
  echo "  SKIP docker compose is not installed: the install's compose files were not parsed"
fi
LAS_FRONT="$CI_DIR/../localAIStack/config/qdrant-front.conf"
if [ -f "$LAS_FRONT" ]; then
  assert_eq "$(cmp -s "$LAS_FRONT" "$CI_DIR/release/config/qdrant-front.conf"; echo $?)" 0 "release/config/qdrant-front.conf is localAIStack's, unchanged"
else
  echo "  SKIP localAIStack has no config/qdrant-front.conf beside this checkout: the vendored copy was not compared"
fi
# PIM's device listener for the iPhone (PIM#91, #808): TLS on only, on every
# interface (no 127.0.0.1 bind), with the lane certificate naming the LAN IP.
PIM_TLS="$(python3 -c '
import json, sys, yaml
class L(yaml.SafeLoader): pass
L.add_constructor("!reset", lambda l, n: None)
print(json.dumps(yaml.load(open(sys.argv[1]), Loader=L)["services"]["pim"]))' "$INSTALL/compose.tls.yml")"
assert_contains "$PIM_TLS" '"PIM_DEVICE_PORT": "8443"' "PIM opens its device listener on the lane"
assert_contains "$PIM_TLS" '"${RE_PORT_PIM_DEVICE:-8091}:8443"' "and publishes it on every interface"
assert_contains "$(cat "$INSTALL/.env")" "RE_PORT_PIM_DEVICE=8091" "the device port is an install port"
assert_eq "$(grep -c 'PIM_DEVICE_PORT' "$INSTALL/compose.yml" 2>/dev/null || true)" "0" "the plaintext base never opens it"
assert_eq "$(grep -c 'certs/server' "$INSTALL/config/nginx.lane.conf")" 0 "and not the legacy certificate"
assert_eq "$(json "$INSTALL/registry/re-registry.json" "d['instances'][2]['pe_url']")" "https://localhost:6310" "host view: https"
assert_eq "$(json "$INSTALL/registry/re-registry.internal.json" "d['services']['registry']['url']")" "https://registry:8000" "internal view: https registry"
assert_eq "$(json "$INSTALL/release.json" "d['tls']['enabled']")" "True" "release.json records TLS on"
assert_eq "$(json "$INSTALL/release.json" "d['tls']['profile']")" "re-transport-2026.11" "and the profile it runs under"
reinit configure --install "$INSTALL" --engines cpp:2,lsp:1,scala:1 --version dev --skip-openclaw --tls off
[ ! -f "$INSTALL/compose.tls.yml" ]; assert_eq "$?" 0 "turning TLS off removes the overlay"
reinit configure --install "$TMP/fresh-tls" --engines cpp:1 --version dev --skip-openclaw --tls on
assert_eq "$RC" 0 "a fresh install configures with --tls on"

echo "realityengine sandbox (#605): prepare a replica of cpp-1"
TLSI="$TMP/fresh-tls"
SRC_UUID="$(json "$TLSI/registry/re-registry.internal.json" "d['instances'][0]['instance_uuid']")"
# A sealed re-kline-bundle/1 from cpp-1: one abandoned K-line.
bundle() { # file source-uuid
  python3 - "$1" "$2" <<'PY'
import hashlib, json, sys
rec = json.dumps({"format": "re-kline/1", "id": "k1", "outcome": "abandoned", "focal": {"machine": "M", "sequence": "s"},
                  "open": {"step": 1}, "scope": ["M"], "activeBefore": [], "pairs": [], "difference": {"cell": 3}})
body = rec + "\n"
head = {"format": "re-kline-bundle/1", "source": {"instance": sys.argv[2]}, "count": 1,
        "corpus": {"algorithm": "sha256/resident-declared-v1", "fingerprint": "f" * 64},
        "controls": {"klineCapture": True}, "sha256": hashlib.sha256(body.encode()).hexdigest()}
open(sys.argv[1], "w").write(json.dumps(head) + "\n" + body)
PY
}
mkdir -p "$TLSI/state/sandbox/incoming"
bundle "$TLSI/state/sandbox/incoming/b.jsonl" "$SRC_UUID"
REINIT_INSTALL="$TLSI" reinit sandbox-prepare --from cpp-1 --bundle "$TLSI/state/sandbox/incoming/b.jsonl" --name t1 --whole-corpus
assert_eq "$RC" 0 "sandbox-prepare --whole-corpus accepts cpp-1's own bundle"
assert_contains "$OUT" "NAME=t1" "and prints the replica's name for the CLI"
SB="$TLSI/state/sandbox/t1"
RENV="$(cat "$SB/replica.env" 2>/dev/null)"
REPLICA="$(sed -n 's/^INSTANCE_UUID=//p' "$SB/replica.env" 2>/dev/null)"
[ -n "$REPLICA" ] && [ "$REPLICA" != "$SRC_UUID" ]; assert_eq "$?" 0 "the replica has a UUID of its own, never cpp-1's"
assert_contains "$(cat "$TLSI/state/instance-uuids.json")" "sandbox/t1/cpp-1" "allocated in the sandbox lane"
assert_contains "$RENV" "RE_KLINE_CAPTURE=1" "it captures K-lines"
assert_contains "$RENV" "RE_TLS_CERT=/run/re-tls/instance/chain.pem" "and serves TLS with its own certificate"
assert_contains "$RENV" "MACHINES_DIR=/app/corpus/machines" "it boots the install's corpus"
assert_eq "$(grep -c 'QDRANT_URL\|ACP_\|OPENCLAW_\|LOCAL_AI\|OLLAMA\|HEALTHKIT\|MQTT' "$SB/replica.env")" 0 "and is wired to no provider"
assert_eq "$(grep -c '\${' "$SB/replica.env" "$SB/replica.args" | awk -F: '{s+=$2} END {print s}')" 0 "every compose variable is resolved"
assert_eq "$(head -1 "$SB/replica.args")" "/app/bin/reality_engine_server" "it runs the runtime's own RE command"
assert_eq "$(sed -n 's/^IMAGE=//p' "$SB/replica.launch")" "$(sed -n 's/^RE_IMAGE_CPP=//p' "$TLSI/.env")" "from the instance's own image"
[ -f "$TLSI/pki/issued/sandbox-t1/chain.pem" ]; assert_eq "$?" 0 "its certificate is issued from the install's CA"
assert_contains "$(openssl x509 -in "$TLSI/pki/issued/sandbox-t1/cert.pem" -noout -ext subjectAltName 2>/dev/null)" "sandbox-t1" "naming the replica's container"
bundle "$TLSI/state/sandbox/incoming/other.jsonl" "01a2aaaa-0000-7000-8000-00000000dead"
REINIT_INSTALL="$TLSI" reinit sandbox-prepare --from cpp-1 --bundle "$TLSI/state/sandbox/incoming/other.jsonl" --name t2
assert_eq "$RC" 1 "a bundle from another instance is refused"
assert_contains "$OUT" "not cpp-1" "naming the instance"
REINIT_INSTALL="$TLSI" reinit sandbox-prepare --from cpp-1 --bundle "$TLSI/state/sandbox/incoming/b.jsonl" --name "../x"
assert_eq "$RC" 1 "a replica name is never a path"
# By default the replica's corpus is cloned from the source (#935, #943): a source
# that cannot be reached refuses the replica rather than booting the install's corpus.
REINIT_INSTALL="$TLSI" reinit sandbox-prepare --from cpp-1 --bundle "$TLSI/state/sandbox/incoming/b.jsonl" --name t4
assert_eq "$RC" 1 "by default sandbox-prepare clones the K-lines' machines, so an unreachable source is refused"
assert_contains "$OUT" "GET /api/machines" "naming the request that failed"
[ ! -f "$TLSI/state/sandbox/t4/plan.json" ]; assert_eq "$?" 0 "and leaves no plan behind"
AFFECTED="$(python3 -c '
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sb", sys.argv[1]); sb = importlib.util.module_from_spec(spec); spec.loader.exec_module(sb)
recs = [{"format": "re-kline/2", "focal": {"machine": "F"}, "scope": ["F", "S"], "contributors": [{"machine": "C"}]},
        {"format": "re-kline-event/1", "kline": "x"}]
print(",".join(sb.affected_machines(recs)), sb.scoped_fingerprint([("b", "2"), ("a", "1")]) == sb.scoped_fingerprint([("a", "1"), ("b", "2")]))
' "$CI_DIR/scripts/sandbox.py")"
assert_eq "$AFFECTED" "C,F,S True" "the affected machines are focal, scope and contributors, and the scoped fingerprint is order-free"
REINIT_INSTALL="$INSTALL" reinit sandbox-prepare --from cpp-1 --bundle "$TLSI/state/sandbox/incoming/b.jsonl" --name t3
assert_eq "$RC" 1 "an install with TLS off has no replicas"
assert_contains "$OUT" "TLS only" "and says why"

echo "the install's ACS keys (#1175)"
# Its own install: the checks after this one read the shared one's TLS switch.
ACSI="$TMP/acs-install"
reinit configure --install "$ACSI" --engines cpp:1,lsp:1,scala:1,rust:1,go:1 --version dev --skip-openclaw
assert_eq "$RC" 0 "configure exits 0"
MK="$ACSI/state/acs-master.key"
VK="$ACSI/assets/.secrets/acs-voter-keys.json"
assert_eq "$(grep -cE '^[0-9a-f]{64}$' "$MK" 2>/dev/null)" 1 "the ACS master key is 32 random bytes as hex"
assert_eq "$(stat -c %a "$MK" 2>/dev/null || stat -f %Lp "$MK")" 600 "and only the owner reads it"
assert_eq "$(json "$VK" "sorted(d)")" "['cpp-1', 'go-1', 'lsp-1', 'rust-1', 'scala-1']" "the lifecycle's voter keys name the five voters"
assert_eq "$(json "$VK" "all(len(bytes.fromhex(v)) == 32 for v in d.values())")" True "each voter key is 32 bytes"
assert_eq "$(json "$VK" "len(set(d.values()))")" 5 "no two voters share a key"
assert_eq "$(stat -c %a "$VK" 2>/dev/null || stat -f %Lp "$VK")" 600 "and only the owner reads them"
TRUST_RESULT="$(node --input-type=module - "$ACSI" "$LASS" <<'JS'
import path from 'node:path';
import { pathToFileURL } from 'node:url';
const [install, assets] = process.argv.slice(2);
const { loadVoterKeys, createSignedEntryVote, evaluateFrameEntryPolicy } =
  await import(pathToFileURL(path.join(assets, 'lifecycle/src/frame-policy.js')).href);
const voterKeys = loadVoterKeys(path.join(install, 'assets/.secrets/acs-voter-keys.json'));
const entryVote = createSignedEntryVote({ voterKeys, voteId: 'release-generated-trust' });
const accepted = evaluateFrameEntryPolicy({ voterKeys, entryVote }).allow;
const badVote = structuredClone(entryVote);
badVote.votes[0].signature = '0'.repeat(64);
const refused = !evaluateFrameEntryPolicy({ voterKeys, entryVote: badVote }).allow;
console.log(accepted, refused, entryVote.votes.length);
JS
)"
assert_eq "$TRUST_RESULT" "true true 5" "generated lifecycle trust accepts five matching signatures and refuses a bad signature"
MK1="$(cat "$MK")"; VK1="$(cat "$VK")"
reinit configure --install "$ACSI" --engines cpp:1,lsp:1,scala:1,rust:1,go:1 --version dev --skip-openclaw
assert_eq "$(cat "$MK")" "$MK1" "a re-run keeps the master key"
assert_eq "$(cat "$VK")" "$VK1" "a re-run keeps the voter keys"
assert_eq "$(grep -c "ACS_MASTER\|acs-voter\|$(head -c 16 "$MK")" "$ACSI/.env")" 0 "neither key is written into .env"
ACSMOUNT="$(python3 -c 'import sys, yaml
c = yaml.safe_load(open(sys.argv[1]))
for s in ("mcp", "visualizer-backend", "localai-api"):
    svc = c["services"][s]
    print(s, svc["environment"].get("RE_ACS_MASTER_KEY_FILE"), "./state/acs-master.key:/run/re-acs/master.key:ro" in svc["volumes"])' "$ACSI/compose.yml")"
assert_eq "$ACSMOUNT" "mcp /run/re-acs/master.key True
visualizer-backend /run/re-acs/master.key True
localai-api /run/re-acs/master.key True" "mcp, Manager and localAI read the one master key"
VOTERS="$(python3 -c 'import sys, yaml
c = yaml.safe_load(open(sys.argv[1]))
svc = c["services"]["lifecycle"]
print(svc["environment"].get("ACS_VOTER_KEYS_FILE"), "assets-acs-voter-keys" in svc["secrets"], c["secrets"]["assets-acs-voter-keys"]["file"])' "$ACSI/compose.assets.yml")"
assert_eq "$VOTERS" "/run/secrets/assets-acs-voter-keys True ./assets/.secrets/acs-voter-keys.json" "the lifecycle verifies entry votes against the install's voter keys"
assert_eq "$(cmp -s "$CI_DIR/config/acs-mcp-policy.json" "$ACSI/config/acs-mcp-policy.json" && echo same)" same "the install carries the MCP per-call policy"
assert_eq "$(python3 -c 'import sys, yaml
svc = yaml.safe_load(open(sys.argv[1]))["services"]["visualizer-backend"]
print(svc["environment"].get("RE_ACS_POLICY_PATH"), "./config/acs-mcp-policy.json:/etc/re-acs/acs-mcp-policy.json:ro" in svc["volumes"])' "$ACSI/compose.yml")" \
  "/etc/re-acs/acs-mcp-policy.json True" "Manager's Guardian reads it"
assert_contains "$(cat "$CI_DIR/release/init/Dockerfile")" "config/acs-mcp-policy.json" "the init image carries it"
# ACS asks are reviewed in the lifecycle (#1187, localAssetStorageStack#77):
# the Guardian's own service token, given to the lifecycle and mounted for
# Manager, and the ask ledger on Manager's state volume.
GT="$ACSI/state/lifecycle-guardian-token"
assert_eq "$(python3 -c 'import json, sys
s = json.load(open(sys.argv[1]))
t = s.get("ASSETS_GUARDIAN_TOKEN", "")
print(len(t.encode()) >= 32, open(sys.argv[2]).read() == t, t != s.get("ASSETS_ENGINE_TOKEN"))' "$ACSI/state/secrets.json" "$GT" 2>/dev/null)" \
  "True True True" "the install has a guardian token of its own, and Manager's copy is it"
assert_eq "$(stat -c %a "$GT" 2>/dev/null || stat -f %Lp "$GT")" 600 "and only the owner reads Manager's copy"
assert_eq "$(python3 -c 'import sys, yaml
c = yaml.safe_load(open(sys.argv[1]))["services"]
lc, mgr = c["lifecycle"], c["visualizer-backend"]
print(lc["environment"].get("GUARDIAN_TOKEN"), mgr["environment"].get("LIFECYCLE_GUARDIAN_TOKEN_FILE"),
      "./state/lifecycle-guardian-token:/run/assets/guardian-token:ro" in mgr["volumes"])' "$ACSI/compose.assets.yml")" \
  '${ASSETS_GUARDIAN_TOKEN} /run/assets/guardian-token True' "the lifecycle takes the guardian token and Manager's Guardian holds it"
# Settings › AAuth verification (AAUTH_PROFILE § 5.5, lass#82): Manager holds
# the lifecycle's narrow aauth-policy token, not its admin token.
PT="$ACSI/state/lifecycle-aauth-policy-token"
assert_eq "$(python3 -c 'import json, sys
s = json.load(open(sys.argv[1]))
t = s.get("ASSETS_AAUTH_POLICY_TOKEN", "")
others = [v for k, v in s.items() if k.endswith("_TOKEN") and k != "ASSETS_AAUTH_POLICY_TOKEN"]
print(len(t.encode()) >= 32, open(sys.argv[2]).read() == t, t not in others)' "$ACSI/state/secrets.json" "$PT" 2>/dev/null)" \
  "True True True" "the install has an aauth-policy token of its own, and Manager's copy is it"
assert_eq "$(stat -c %a "$PT" 2>/dev/null || stat -f %Lp "$PT")" 600 "and only the owner reads it"
assert_eq "$(python3 -c 'import sys, yaml
c = yaml.safe_load(open(sys.argv[1]))["services"]
lc, mgr = c["lifecycle"], c["visualizer-backend"]
print(lc["environment"].get("AAUTH_POLICY_TOKEN"), mgr["environment"].get("LIFECYCLE_AAUTH_POLICY_TOKEN_FILE"),
      "./state/lifecycle-aauth-policy-token:/run/assets/aauth-policy-token:ro" in mgr["volumes"],
      "ADMIN_TOKEN" not in " ".join(map(str, mgr["environment"].values())))' "$ACSI/compose.assets.yml")" \
  '${ASSETS_AAUTH_POLICY_TOKEN} /run/assets/aauth-policy-token True True' "the lifecycle takes the aauth-policy token and Manager holds it, never the admin token"
assert_eq "$(python3 -c 'import sys, yaml
lc = yaml.safe_load(open(sys.argv[1]))["services"]["lifecycle"]
print(lc["environment"].get("AAUTH_ALLOW_LEGACY_BEARER_CAPABILITY"))' "$ACSI/compose.assets.yml")" \
  '${AAUTH_ALLOW_LEGACY_BEARER_CAPABILITY:-true}' "Phase C Bearer opt-in is explicit on lifecycle until CI#1212 removes it"
# The PEs' frame starters (#972, #1198): the lifecycle's keys, each PE's own
# directory (its address, the shared key and its own key only), the harness's
# copy and the instance accounts the CLI provisions.
FS="$(python3 -c 'import json, os, sys, yaml
inst = sys.argv[1]
sec = json.load(open(os.path.join(inst, "state/secrets.json")))
held = json.load(open(os.path.join(inst, "state/starter-tokens.json")))
ids = json.load(open(os.path.join(inst, "assets/runtime/instances.json")))
shared = sec.get("ASSETS_STARTER_TOKEN", "")
ok = [len(shared.encode()) >= 32, sorted(held) == sorted(ids.values()), len(set(held.values()) | {shared}) == len(held) + 1]
eng = yaml.safe_load(open(os.path.join(inst, "compose.engines.yml")))["services"]
pes = 0
for iid, uuid in ids.items():
    d = os.path.join(inst, "state/frame-starter", iid, "RealityEngine_CI")
    names = sorted(os.listdir(d))
    ok.append(names == sorted(["lifecycle-starter.url", "lifecycle-starter-shared.token", f"lifecycle-starter-{uuid}.token"]))
    ok.append(open(os.path.join(d, "lifecycle-starter.url")).read().strip() == "https://lifecycle:8443/")
    ok.append(open(os.path.join(d, f"lifecycle-starter-{uuid}.token")).read().strip() == held[uuid])
    ok.append(oct(os.stat(d).st_mode & 0o777) == "0o700")
    for svc in eng.values():
        if f"./state/frame-starter/{iid}:/run/re-secrets:ro" in svc.get("volumes", []):
            pes += 1
            ok.append(svc["environment"].get("RE_SECRETS_DIR") == "/run/re-secrets")
host = os.path.join(inst, "state/frame-starter/host/RealityEngine_CI")
ok.append(len(os.listdir(host)) == len(ids) + 2)
ok.append(open(os.path.join(host, "lifecycle-starter.url")).read().startswith("https://localhost:"))
ok.append(pes == len(ids))
lc = yaml.safe_load(open(os.path.join(inst, "compose.assets.yml")))
env = lc["services"]["lifecycle"]["environment"]
ok.append(env.get("STARTER_TOKEN") == "${ASSETS_STARTER_TOKEN}" and env.get("STARTER_TOKENS_FILE") == "/run/secrets/assets-starter-tokens"
          and env.get("INSTANCE_PODS_FILE") == "/registry/instance-pods.json")
ok.append(lc["secrets"]["assets-starter-tokens"]["file"] == "./state/starter-tokens.json" and "assets-starter-tokens" in lc["services"]["lifecycle"]["secrets"])
print(all(ok), len(ids), [i for i, v in enumerate(ok) if not v])' "$ACSI" 2>&1)"
assert_eq "$FS" "True $(python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$ACSI/assets/runtime/instances.json") []" "each PE holds its frame-starter address, the shared key and its own key only; the lifecycle and the harness hold them all"
KEYS_BEFORE="$(cat "$ACSI/state/starter-tokens.json")"
REINIT_OPT="$OPT" HOST_IP=192.0.2.10 python3 "$CI_DIR/release/init/reinit.py" configure --install "$ACSI" --engines cpp:1,lsp:1,scala:1,rust:1,go:1 --version dev --skip-openclaw >/dev/null 2>&1
assert_eq "$(python3 -c 'import json, sys; a, b = json.loads(sys.argv[1]), json.load(open(sys.argv[2])); print(all(b.get(k) == v for k, v in a.items()))' "$KEYS_BEFORE" "$ACSI/state/starter-tokens.json")" True "a reconfigure keeps every issued starter key"
assert_contains "$(cat "$CI_DIR/release/realityengine")" "instances.json" "the CLI provisions an account and pod per instance"
assert_eq "$(python3 -c 'import sys, yaml
svc = yaml.safe_load(open(sys.argv[1]))["services"]["visualizer-backend"]
print(svc["environment"].get("RE_ACS_ASK_LEDGER"), "manager-state:/var/lib/reality-engine/manager" in svc["volumes"])' "$CI_DIR/release/compose.yml")" \
  "/var/lib/reality-engine/manager/acs-asks.jsonl True" "pending asks persist on Manager's state volume"
# The engine-signed vote (SURFACE_SPEC 1.7.0): each RE its own key, Manager the map.
ENGVOTE="$(python3 -c 'import json, os, sys, yaml
inst = sys.argv[1]
c = yaml.safe_load(open(os.path.join(inst, "compose.engines.yml")))
keys = json.load(open(os.path.join(inst, "state/acs-keys/instance-keys.json")))
res = []
for name, svc in sorted(c["services"].items()):
    if svc.get("environment", {}).get("INSTANCE_ACS_KEY_FILE") is None:
        continue
    uuid = next(l.split("=", 1)[1].strip() for l in open(os.path.join(inst, svc["env_file"][0]["path"])) if l.startswith("INSTANCE_UUID="))
    mounted = f"./state/acs-keys/{uuid}.key:/run/re-acs/instance.key:ro" in svc["volumes"]
    policy = "./config/acs-mcp-policy.json:/etc/re-acs/acs-mcp-policy.json:ro" in svc["volumes"]
    res.append(mounted and policy and uuid in keys and svc["environment"]["RE_ACS_POLICY_PATH"] == "/etc/re-acs/acs-mcp-policy.json")
print(len(res), all(res), len(keys), len(set(keys.values())))' "$ACSI")"
assert_eq "$ENGVOTE" "5 True 5 5" "each of the five REs mounts its own ACS key and the policy, and the map holds five distinct keys"
assert_eq "$(stat -c %a "$ACSI/state/acs-keys/instance-keys.json" 2>/dev/null || stat -f %Lp "$ACSI/state/acs-keys/instance-keys.json")" 600 "the key map is the owner's alone"
assert_eq "$(python3 -c 'import sys, yaml
svc = yaml.safe_load(open(sys.argv[1]))["services"]["visualizer-backend"]
print(svc["environment"].get("RE_ACS_INSTANCE_KEYS_FILE"), "./state/acs-keys/instance-keys.json:/run/re-acs/instance-keys.json:ro" in svc["volumes"])' "$ACSI/compose.yml")" \
  "/run/re-acs/instance-keys.json True" "Manager verifies the voters against the map"
assert_contains "$(cat "$CI_DIR/release/init/Dockerfile")" "scripts/lib/acs_keys.py" "the init image carries the key helper"
assert_contains "$(cat "$CI_DIR/scripts/regression-test.sh")" 'cp "$install/assets/.secrets/acs-voter-keys.json" "$home/localAssetStorageStack/acs-voter-keys.json"' \
  "the release asset-workflow checks sign with the same voter keys"

echo "machines-load preserves TLS switch from .env (#829)"
TLS_CHECK="$(python3 -c '
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("reinit", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
print(m.install_tls_enabled(pathlib.Path(sys.argv[2])), m.install_tls_enabled(pathlib.Path(sys.argv[3])))
' "$CI_DIR/release/init/reinit.py" "$TLSI" "$INSTALL")"
assert_eq "$TLS_CHECK" "True False" "install_tls_enabled reads RE_TLS=on/off from install .env"

echo "openclaw off disables gateway dependents (#847)"
NOOC="$TMP/no-openclaw"
reinit configure --install "$NOOC" --engines cpp:1 --version dev --skip-openclaw --tls on --openclaw off
assert_eq "$RC" 0 "configure with --openclaw off succeeds"
assert_contains "$(cat "$NOOC/.env")" "RE_OPENCLAW=off" ".env records RE_OPENCLAW=off"
assert_contains "$(cat "$NOOC/.env")" "compose.no-openclaw.yml" "COMPOSE_FILE appends compose.no-openclaw.yml"
assert_contains "$(cat "$NOOC/compose.engines.yml")" 'ACP_ENABLED: "false"' "PE ACP_ENABLED is false when OpenClaw is off"
NOOC_YML="$(cat "$NOOC/compose.no-openclaw.yml")"
assert_contains "$NOOC_YML" '"openclaw"' "browser sidecar gated behind openclaw compose profile"
assert_contains "$NOOC_YML" 'ENABLE_OPENAI_API: "false"' "Open WebUI OpenAI backend disabled when OpenClaw is off"
assert_contains "$NOOC_YML" 'OPENCLAW_ENABLED: "false"' "bridge-metrics skips OpenClaw probes when OpenClaw is off"
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  NOOC_SVCS="$( (cd "$NOOC" && docker compose config --services) 2>&1)"
  assert_eq "$?" 0 "docker compose parses --tls on --openclaw off install"
  case "$NOOC_SVCS" in
    *browser*) FAIL=$((FAIL+1)); echo "  FAIL: browser sidecar should not be in default services when --openclaw off" ;;
    *) PASS=$((PASS+1)); echo "  PASS: browser sidecar excluded from default services when --openclaw off" ;;
  esac
  for vote_mode in off on; do
    RENDERED_VOTE_MODE="$(cd "$NOOC" && RE_ACS_VOTE_ORCHESTRATOR="$vote_mode" docker compose config --format json |
      python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["visualizer-backend"]["environment"]["RE_ACS_VOTE_ORCHESTRATOR"])')"
    assert_eq "$RENDERED_VOTE_MODE" "$vote_mode" "release Manager receives the selected ACS orchestrator mode: $vote_mode"
  done
fi
reinit configure --install "$NOOC" --engines cpp:1 --version dev --skip-openclaw --tls on --openclaw on
[ ! -f "$NOOC/compose.no-openclaw.yml" ]; assert_eq "$?" 0 "turning --openclaw back on removes compose.no-openclaw.yml"

echo "$PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
