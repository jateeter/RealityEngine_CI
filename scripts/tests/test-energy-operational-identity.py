#!/usr/bin/env python3
"""Actual isolated mTLS lookup and exact receipt binding, without native API claims."""
import copy
import hashlib
import http.server
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import energy_operational_reconciliation as op


class TLSIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); cls.root = Path(cls.temp.name)
        def run(*args): subprocess.run(['openssl', *args], check=True, capture_output=True, timeout=10)
        run('req', '-new', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-384', '-nodes', '-days', '1', '-subj', '/CN=EI_TEST_ONLY_CA', '-addext', 'keyUsage=critical,keyCertSign,cRLSign', '-keyout', str(cls.root / 'ca.key'), '-out', str(cls.root / 'ca.pem'))
        for role in ('server', 'client'):
            key = cls.root / (role + '.key'); csr = cls.root / (role + '.csr'); cert = cls.root / (role + '.pem')
            run('req', '-new', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-384', '-nodes', '-subj', '/CN=localhost' if role == 'server' else '/CN=EI_TEST_ONLY_CLIENT', '-keyout', str(key), '-out', str(csr))
            key.chmod(0o600)
            ext = cls.root / (role + '.ext'); ext.write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid,issuer\nextendedKeyUsage=' + ('serverAuth\nsubjectAltName=DNS:localhost\n' if role == 'server' else 'clientAuth\n'))
            run('x509', '-req', '-in', str(csr), '-CA', str(cls.root / 'ca.pem'), '-CAkey', str(cls.root / 'ca.key'), '-set_serial', '2' if role == 'server' else '3', '-days', '1', '-extfile', str(ext), '-out', str(cert))
        cls.pins = {role: hashlib.sha256(ssl.PEM_cert_to_DER_cert((cls.root / (role + '.pem')).read_text())).hexdigest() for role in ('server', 'client')}

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def setUp(self):
        import time
        command = {'plantBindingSHA256': 'a' * 64, 'command': {'id': 'test-operation', 'expectedStateSHA256': 'b' * 64, 'storagePowerKw': 1.0}}
        encoded = json.dumps(command, sort_keys=True, separators=(',', ':'))
        self.binding = {'kind': 'EI_GOVERNED_AUDIT_BINDING', 'bindingPurpose': 'AUDIT_CORRELATION_ONLY', 'scope': 'TEST_ONLY_TLS',
            'operationId': 'test-operation', 'actionId': 'test-action', 'sourceId': 'test-source',
            'authorityId': str(uuid.uuid4()), 'enrollmentId': str(uuid.uuid4()), 'writerScopeSHA256': 'c' * 64,
            'plantBindingSHA256': 'a' * 64, 'expectedStateSHA256': 'b' * 64,
            'commandEnvelopeCanonical': encoded, 'commandSHA256': hashlib.sha256(encoded.encode()).hexdigest(),
            'clientCertificateSHA256': self.pins['client'], 'service': 'test-service', 'method': 'test-method', 'operationalAuthorizationIssued': False}
        self.policy = {'kind': op.KIND, 'enabled': True, 'adapter': op.PROFILE, 'simulationOnly': True,
            'deploymentId': 'TEST_ONLY_TLS', 'auditScope': 'TEST_ONLY_TLS', 'repository': 'fixture/repo',
            'reviewer': {'provider': 'github', 'login': 'fixture-nonauthor', 'accountId': 1},
            'requiredChecks': ['fixture'], 'expiresAtMs': int(time.time() * 1000) + 60000,
            'permittedBindings': [{k: self.binding[k] for k in op.BINDING_FIELDS}]}
        self.record = {'operationId': 'test-operation', 'binding': self.binding, 'receiptId': str(uuid.uuid4()), 'operationalAuthorizationIssued': False, 'controlAction': 'DENY'}
        test = self
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                test.seen.append((self.command, self.path, self.connection.version()))
                self.send_response(test.status); self.end_headers(); self.wfile.write(op.canonical(test.response))
            def log_message(self, *args): pass
        self.seen = []; self.status = 200; self.response = self.record
        class Server(http.server.ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                if not isinstance(sys.exc_info()[1], (ConnectionResetError, ssl.SSLEOFError)):
                    super().handle_error(request, client_address)
        self.server = Server(('127.0.0.1', 0), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(self.root / 'server.pem', self.root / 'server.key'); ctx.load_verify_locations(self.root / 'ca.pem'); ctx.verify_mode = ssl.CERT_REQUIRED
        self.server.socket = ctx.wrap_socket(self.server.socket, server_side=True)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.addCleanup(self.stop)
        self.policy['auditEndpoint'] = {'origin': 'https://localhost:' + str(self.server.server_port),
            'serverCertificateSHA256': self.pins['server'], 'caFile': str(self.root / 'ca.pem'),
            'clientCertificateFile': str(self.root / 'client.pem'), 'clientKeyFile': str(self.root / 'client.key')}

    def stop(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(5)

    def test_actual_tls13_mutual_identity_and_exact_receipt(self):
        self.assertEqual(op.audit_snapshot(self.policy, self.binding), self.record)
        self.assertEqual(self.seen, [('GET', '/energy/audit/operations/test-operation', 'TLSv1.3')])

    def test_server_pin_substitution_prevents_http_request(self):
        self.policy['auditEndpoint']['serverCertificateSHA256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'server certificate'): op.audit_snapshot(self.policy, self.binding)
        self.assertEqual(self.seen, [])

    def test_client_identity_substitution_refuses_before_network(self):
        self.binding['clientCertificateSHA256'] = 'f' * 64
        self.policy['permittedBindings'][0]['clientCertificateSHA256'] = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'client certificate'): op.audit_snapshot(self.policy, self.binding)
        self.assertEqual(self.seen, [])

    def test_redirect_or_receipt_substitution_is_not_followed(self):
        self.status = 302
        with self.assertRaises(ValueError): op.audit_snapshot(self.policy, self.binding)
        self.status = 200; self.response = {**self.record, 'operationId': 'substitute'}
        with self.assertRaises(ValueError): op.audit_snapshot(self.policy, self.binding)
        self.assertEqual(len(self.seen), 2)

    def test_missing_client_certificate_is_refused(self):
        import http.client
        context = ssl.create_default_context(cafile=self.root / 'ca.pem')
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        conn = http.client.HTTPSConnection('localhost', self.server.server_port, context=context, timeout=5)
        try:
            with self.assertRaises((ssl.SSLError, ConnectionResetError)):
                conn.request('GET', '/energy/audit/operations/test-operation'); conn.getresponse()
        finally:
            conn.close()
        self.assertEqual(self.seen, [])

    def test_wrong_hostname_refused_by_chain_verifier(self):
        self.policy['auditEndpoint']['origin'] = 'https://127.0.0.1:' + str(self.server.server_port)
        with self.assertRaises(ssl.SSLCertVerificationError): op.audit_snapshot(self.policy, self.binding)
        self.assertEqual(self.seen, [])

    def test_publicly_readable_client_key_refused(self):
        key = self.root / 'client.key'; key.chmod(0o644)
        try:
            with self.assertRaisesRegex(ValueError, 'Owner-private'): op.audit_snapshot(self.policy, self.binding)
        finally:
            key.chmod(0o600)
        self.assertEqual(self.seen, [])

    def test_tls12_peer_is_refused(self):
        self.server.socket.context.minimum_version = self.server.socket.context.maximum_version = ssl.TLSVersion.TLSv1_2
        with self.assertRaises(ssl.SSLError): op.audit_snapshot(self.policy, self.binding)
        self.assertEqual(self.seen, [])


if __name__ == '__main__': unittest.main()
