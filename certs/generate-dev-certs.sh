#!/usr/bin/env bash
# Generates dev TLS certificates for TLS-off dev lanes using the suite's re_pki
# (ECDSA P-384 / SHA-384, RealityEngine_CI#1037).
#
# The CA private key lives in $RE_PKI_DIR (default ~/.reality-engine/pki/dev),
# never in the repository's certs/ directory.
#
# Outputs (all in $CERTS_OUT_DIR, default certs/):
#   ca.crt          Dev CA certificate (install this as trusted on the host)
#   server.key      Service private key (ECDSA P-384)
#   server.crt      Service certificate (signed by ca.crt, valid for all service names)
#   keystore.p12    PKCS12 keystore for JVM services (server cert + key + CA chain)
#
# Run from the repo root:  bash certs/generate-dev-certs.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CI_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
RE_PKI="${CI_DIR}/scripts/lib/re_pki.py"
PKI_DIR="${RE_PKI_DIR:-${HOME}/.reality-engine/pki/dev}"
OUT_DIR="${CERTS_OUT_DIR:-${SCRIPT_DIR}}"
KEYSTORE_PASS="realityengine"

echo "Issuing Reality Engine dev certificates from re_pki (${PKI_DIR})..."

mkdir -p "${OUT_DIR}"

RE_PKI_DIR="${PKI_DIR}" python3 "${RE_PKI}" init >/dev/null
RE_PKI_DIR="${PKI_DIR}" python3 "${RE_PKI}" issue dev-server \
  --kind server \
  --dns localhost \
  --dns reality-engine \
  --dns visualizer-backend \
  --dns perception-engine-backend \
  --dns qdrant \
  --dns loki \
  --dns grafana \
  --dns visualizer-frontend \
  --dns perception-engine-frontend \
  --dns tls-proxy \
  --dns registry \
  --ip 127.0.0.1 >/dev/null

install_cert_file() {
  local src="$1" dst="$2" mode="$3"
  local tmp="${dst}.tmp.$$"
  cp "${src}" "${tmp}"
  chmod "${mode}" "${tmp}"
  mv -f "${tmp}" "${dst}"
}

install_cert_file "${PKI_DIR}/ca/ca.crt"                  "${OUT_DIR}/ca.crt"     644
install_cert_file "${PKI_DIR}/issued/dev-server/cert.pem" "${OUT_DIR}/server.crt" 644
install_cert_file "${PKI_DIR}/issued/dev-server/key.pem"  "${OUT_DIR}/server.key" 644

# ── PKCS12 keystore for JVM services (server cert + key + CA chain) ───────────
tmp_p12="${OUT_DIR}/keystore.p12.tmp.$$"
openssl pkcs12 -export \
  -out      "${tmp_p12}" \
  -inkey    "${OUT_DIR}/server.key" \
  -in       "${OUT_DIR}/server.crt" \
  -certfile "${OUT_DIR}/ca.crt" \
  -name     "reality-engine" \
  -passout  pass:"${KEYSTORE_PASS}"
chmod 600 "${tmp_p12}"
mv -f "${tmp_p12}" "${OUT_DIR}/keystore.p12"

# ── Remove retired RSA CA/CSR artifacts if present ────────────────────────────
rm -f "${OUT_DIR}/ca.key" "${OUT_DIR}/ca.srl" "${OUT_DIR}/server.csr" "${OUT_DIR}/server.ext"

echo ""
echo "✓ ${OUT_DIR}/ca.crt          (re_pki ECDSA P-384 dev CA — install as trusted)"
echo "✓ ${OUT_DIR}/server.key      (service private key, ECDSA P-384)"
echo "✓ ${OUT_DIR}/server.crt      (service certificate from ${PKI_DIR})"
echo "✓ ${OUT_DIR}/keystore.p12    (JVM PKCS12 keystore, password: ${KEYSTORE_PASS})"
echo ""
echo "SANs: localhost, reality-engine, visualizer-backend, perception-engine-backend,"
echo "      qdrant, loki, grafana, visualizer-frontend, perception-engine-frontend,"
echo "      tls-proxy, registry, 127.0.0.1"
echo ""
echo "── Trust the CA on the host to silence browser/client warnings ──────────"
echo "  macOS:   sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain certs/ca.crt"
echo "  Linux:   sudo cp certs/ca.crt /usr/local/share/ca-certificates/reality-engine-ca.crt && sudo update-ca-certificates"
echo "  Windows: certutil -addstore -f 'ROOT' certs\\ca.crt"
