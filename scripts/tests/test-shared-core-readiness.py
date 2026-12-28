#!/usr/bin/env python3
"""Readiness must not be inferred from TCP health or a green skipped report."""
import importlib.util
from pathlib import Path
import ssl
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('readiness', ROOT/'scripts/verify-shared-core-readiness.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class Readiness(unittest.TestCase):
    def setUp(self):
        self.manifest = {'loki_url': 'https://loki.invalid',
                         'prometheus_url': 'https://prometheus.invalid',
                         'grafana_url': 'https://grafana.invalid',
                         'prometheus_started': True, 'grafana_started': True}
        self.bodies = {'loki.invalid': 'ready\n', 'prometheus.invalid': 'Prometheus Server is Ready.\n',
                       'grafana.invalid': '{"database":"ok"}'}
        self.states = {name: ('running', 'healthy') for name in
                       ['reality-engine-loki', 'reality-engine-prometheus', 'reality-engine-grafana']}
        self.states['reality-engine-promtail'] = ('running', None)

    def check(self):
        context = ssl.create_default_context()
        def fetch(url, supplied):
            self.assertIs(context, supplied)
            self.assertTrue(supplied.check_hostname)
            self.assertEqual(supplied.verify_mode, ssl.CERT_REQUIRED)
            return self.bodies[guard.urllib.parse.urlsplit(url).hostname]
        with patch.object(guard.ssl, 'create_default_context', return_value=context) as make:
            result = guard.verify(self.manifest, Path('fixture-ca.pem'), fetch=fetch,
                                  inspect=lambda name: self.states[name])
            make.assert_called_once_with(cafile='fixture-ca.pem')
            return result

    def test_real_application_and_process_evidence_required(self):
        self.assertEqual(self.check()['status'], 'READY')

    def test_loki_tcp_health_does_not_qualify_http_readiness(self):
        for body in ['Ingester not ready: waiting for 15s', '', '{"ready":true}']:
            self.bodies['loki.invalid'] = body
            with self.subTest(body=body), self.assertRaises(ValueError): self.check()

    def test_http_error_or_certificate_error_cannot_be_ignored(self):
        for exc in [OSError('503 unavailable'), ssl.SSLCertVerificationError('untrusted certificate')]:
            with patch.object(guard, 'response', side_effect=exc):
                # Supply the raising fetch explicitly; verify's default is bound at definition.
                with self.assertRaises(OSError):
                    with patch.object(guard.ssl, 'create_default_context', return_value=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)):
                        guard.verify(self.manifest, 'ca', fetch=guard.response,
                                     inspect=lambda _: ('running', 'healthy'))

    def test_container_and_startup_failures_refused(self):
        for service in self.states:
            old = self.states[service]
            for state in [('running', 'unhealthy'), ('exited', None)]:
                self.states[service] = state
                with self.subTest(service=service, state=state), self.assertRaises(ValueError): self.check()
            self.states[service] = old
        self.manifest['grafana_started'] = False
        with self.assertRaises(ValueError): self.check()

    def test_tls_and_endpoint_downgrades_refused(self):
        for value in ['http://loki.invalid', '', 'https://user:secret@loki.invalid', 'https://loki.invalid?x=1']:  # insecure-transport: negative-test
            self.manifest['loki_url'] = value
            with self.subTest(url=value), self.assertRaises(ValueError): self.check()

    def test_grafana_database_and_prometheus_body_refused(self):
        for service, body in [('grafana.invalid', '{"database":"failed"}'), ('prometheus.invalid', 'not ready')]:
            old = self.bodies[service]; self.bodies[service] = body
            with self.subTest(service=service), self.assertRaises(ValueError): self.check()
            self.bodies[service] = old

    def test_fixture_transport_adds_no_insecure_occurrences(self):
        check_spec = importlib.util.spec_from_file_location('transport', ROOT/'scripts/check-insecure-transport.py')
        checker = importlib.util.module_from_spec(check_spec)
        check_spec.loader.exec_module(checker)
        self.assertEqual(dict(checker.count_file(Path(__file__).read_text(),
                         'scripts/tests/test-shared-core-readiness.py')), {})

    def test_energy_fixture_is_in_regression_and_extension(self):
        name = 'domains/energy/ENX001_rooftop-solar-fleet-availability-monitor.json'
        for manifest in ['regression-corpus.txt', 'extension-corpus.txt']:
            entries = [l.strip() for l in (ROOT/'config'/manifest).read_text().splitlines()]
            self.assertEqual(entries.count(name), 1)

    def test_process_check_is_paired_with_mandatory_application_gate(self):
        for name in ['docker-compose.yml', 'release/compose.yml']:
            text = (ROOT/name).read_text()
            block = text.split('\n  loki:', 1)[1].split('\n  prometheus:', 1)[0]
            self.assertIn('test: ["CMD-SHELL", "nc -z 127.0.0.1 3100"]', block)
            self.assertNotIn('"wget"', block)
        text = (ROOT/'.github/workflows/e2e-tests.yml').read_text()
        core = text.split('  multi-engine-and-parity-tests:', 1)[1]
        block = core.split('- name: Require shared-core observability application readiness', 1)[1].split('- name:', 1)[0]
        self.assertIn('python3 scripts/verify-shared-core-readiness.py', block)
        self.assertNotIn('continue-on-error', block)
        self.assertEqual(core.count("--required-title 'nested energy machine resolves to the same identity on every engine'"), 2)


if __name__ == '__main__':
    unittest.main()
