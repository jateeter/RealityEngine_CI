#!/usr/bin/env bash
# Unit tests for certs/generate-dev-certs.sh (RealityEngine_CI#1037).
#
# Verifies that the TLS-off dev certificate generator wraps re_pki to issue an
# ECDSA P-384 / SHA-384 CA + server certificate and PKCS12 keystore, removes
# stale RSA artifacts, verifies under OpenSSL 3, and stays idempotent on re-run.
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PASS=0
FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }

PKI_DIR="$TMP/pki-dev"
OUT_DIR="$TMP/certs"
mkdir -p "$OUT_DIR"
# Seed retired RSA artifacts to confirm they are cleaned up.
touch "$OUT_DIR/ca.key" "$OUT_DIR/ca.srl" "$OUT_DIR/server.csr"

echo "generate-dev-certs (re_pki wrapper, #1037)"
RE_PKI_DIR="$PKI_DIR" CERTS_OUT_DIR="$OUT_DIR" bash "$CI_DIR/certs/generate-dev-certs.sh" >/dev/null

for f in ca.crt server.crt server.key keystore.p12; do
  if [ -s "$OUT_DIR/$f" ]; then ok "created $f"; else bad "missing $f"; fi
done

if [ ! -e "$OUT_DIR/ca.key" ] && [ ! -e "$OUT_DIR/ca.srl" ] && [ ! -e "$OUT_DIR/server.csr" ]; then
  ok "retired RSA artifacts (ca.key, ca.srl, server.csr) removed"
else
  bad "stale RSA artifacts left behind"
fi

if [ -s "$PKI_DIR/ca/ca.key" ]; then ok "CA private key kept in RE_PKI_DIR"; else bad "CA private key missing in RE_PKI_DIR"; fi

ca_text=$(openssl x509 -in "$OUT_DIR/ca.crt" -noout -text)
srv_text=$(openssl x509 -in "$OUT_DIR/server.crt" -noout -text)
[[ "$ca_text" == *"P-384"* && "$ca_text" == *"ecdsa-with-SHA384"* ]] && ok "CA is ECDSA P-384 / SHA-384" || bad "CA key type"
[[ "$ca_text" == *"Certificate Sign"* ]] && ok "CA includes keyUsage Certificate Sign" || bad "CA keyUsage"
[[ "$srv_text" == *"P-384"* && "$srv_text" == *"ecdsa-with-SHA384"* ]] && ok "server cert is ECDSA P-384 / SHA-384" || bad "server key type"

if openssl verify -CAfile "$OUT_DIR/ca.crt" "$OUT_DIR/server.crt" >/dev/null 2>&1; then
  ok "server.crt verifies against ca.crt"
else
  bad "openssl verify failed"
fi

for san in "DNS:localhost" "DNS:reality-engine" "DNS:visualizer-backend" "DNS:loki" "IP Address:127.0.0.1"; do
  [[ "$srv_text" == *"$san"* ]] && ok "SAN includes $san" || bad "missing SAN $san"
done

if openssl pkcs12 -in "$OUT_DIR/keystore.p12" -passin pass:realityengine -noout >/dev/null 2>&1; then
  ok "keystore.p12 readable by openssl pkcs12"
else
  bad "keystore.p12 unreadable"
fi

if command -v keytool >/dev/null 2>&1; then
  if keytool -list -keystore "$OUT_DIR/keystore.p12" -storetype PKCS12 -storepass realityengine >/dev/null 2>&1; then
    ok "keystore.p12 accepted by JVM keytool (ECDSA P-384)"
  else
    bad "keytool rejected keystore.p12"
  fi
fi

# Idempotency: re-running keeps the same CA and server serial.
ca_fp1=$(openssl x509 -in "$OUT_DIR/ca.crt" -noout -fingerprint -sha256)
srv_ser1=$(openssl x509 -in "$OUT_DIR/server.crt" -noout -serial)
RE_PKI_DIR="$PKI_DIR" CERTS_OUT_DIR="$OUT_DIR" bash "$CI_DIR/certs/generate-dev-certs.sh" >/dev/null
ca_fp2=$(openssl x509 -in "$OUT_DIR/ca.crt" -noout -fingerprint -sha256)
srv_ser2=$(openssl x509 -in "$OUT_DIR/server.crt" -noout -serial)
[[ "$ca_fp1" == "$ca_fp2" && "$srv_ser1" == "$srv_ser2" ]] && ok "idempotent re-run preserves CA and server serial" || bad "re-run rotated cert unexpectedly"

echo "generate-dev-certs: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
