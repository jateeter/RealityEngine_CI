#!/usr/bin/env python3
"""Actual MQTT/mTLS and independent synthetic Source-service restart qualification.

No native engine PE, full-corpus ingress, production deployment or authority claim.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
import time
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts/lib'))
from bacnet_source_client import PEClient
from re_tls_server import ensure_profile
BASE_PATH = ROOT/'scripts/test-energy-mqtt-tls.py'
spec = importlib.util.spec_from_file_location('mqtt_inbox_base', BASE_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


class Fixture(base.Fixture):
    def __init__(self, *args):
        super().__init__(*args)
        self.source_child = None
        self.source_log = None

    def save(self, error=None):
        super().save(error)
        path = self.directory/'summary.json'
        value = json.loads(path.read_text())
        value.update(kind='SYNTHETIC_MQTT_RECEIVER_AND_SEPARATE_SOURCE_SERVICE_RESTART_QUALIFICATION',
            baseHarnessSHA256=value['sourceSHA256'], sourceSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            nativePEIngressQualified=False, fullCorpusIngressQualified=False, productionRestartQualified=False,
            sourceApi='Independent SQLite-backed synthetic service with native-compatible Source endpoint shapes',
            selectedSourceCount=2,
            implementationSHA256={name: hashlib.sha256((ROOT/'scripts/lib'/name).read_bytes()).hexdigest()
                for name in ['energy_mqtt_receiver.py', 'energy_mqtt_receiver_worker.py', 'energy_mqtt_source_fixture.py', 'bacnet_source_client.py']})
        path.write_text(json.dumps(value, indent=2)+'\n')

    def start_source(self, name):
        port_file = self.directory/(name+'-port')
        self.source_log = (self.directory/(name+'.log')).open('w')
        args = [sys.executable, str(ROOT/'scripts/lib/energy_mqtt_source_fixture.py'),
            '--database', str(self.directory/'source.sqlite'),
            '--cert', str(self.directory/'identities/mqtt-broker/cert.pem'),
            '--key', str(self.directory/'identities/mqtt-broker/key.pem'),
            '--ca', str(self.directory/'pki/ca/ca.crt'),
            '--crl', str(self.directory/'pki/ca/ca.crl'), '--port-file', str(port_file)]
        self.source_child = subprocess.Popen(args, stdout=self.source_log, stderr=self.source_log)
        deadline = time.monotonic()+10
        while not port_file.exists():
            if self.source_child.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError('Owned Source fixture failed to start')
            time.sleep(.05)
        context = ssl.create_default_context(cafile=str(self.directory/'pki/ca/ca.crt'))
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.load_cert_chain(self.directory/'identities/consumer/cert.pem', self.directory/'identities/consumer/key.pem')
        context.load_verify_locations(cafile=str(self.directory/'pki/ca/ca.crl'))
        context.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
        der = ssl.PEM_cert_to_DER_cert((self.directory/'identities/mqtt-broker/cert.pem').read_text())
        self.peer_sha = hashlib.sha256(der).hexdigest()
        self.pe = PEClient('https://127.0.0.1:'+port_file.read_text(), context, self.peer_sha)
        self.pe('GET', '/api/sources')
        self.spec_file = self.directory/'receiver-spec.json'
        spec = {'url': self.pe.url.geturl(), 'peerSHA256': self.peer_sha,
            'machines': str(self.machines), 'manifest': self.manifest, 'owner': self.ident,
            'store': str(self.directory/'receiver'), 'ca': str(self.directory/'pki/ca/ca.crt'),
            'crl': str(self.directory/'pki/ca/ca.crl'),
            'cert': str(self.directory/'identities/consumer/cert.pem'), 'key': str(self.directory/'identities/consumer/key.pem')}
        self.spec_file.write_text(json.dumps(spec));self.spec_file.chmod(0o600)

    def stop_source(self, crash=False):
        if self.source_child is not None:
            if self.source_child.poll() is None:
                self.source_child.kill() if crash else self.source_child.terminate()
            self.source_child.wait(timeout=8)
            self.source_child = None
        if self.source_log is not None:
            self.source_log.close();self.source_log = None

    def setup(self):
        super().setup()
        # Narrow Source enrollment to two explicitly selected original points.
        self.manifest = copy.deepcopy(self.projector_manifest())
        self.manifest['devices'] = self.manifest['devices'][:1]
        self.manifest['devices'][0]['points'] = self.manifest['devices'][0]['points'][:2]
        from mqtt_telemetry import TelemetryProjector
        projector = TelemetryProjector(self.manifest, owner=self.ident, session='session-1', collector_epoch='epoch-1')
        points = projector.points
        stamp = int(time.time()*1000)
        snapshot = {'sequence': 1, 'receivedAtMs': stamp, 'collectorEpoch': 'epoch-1',
            'clockBasis': 'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME', 'quality': 'GOOD_SYNTHETIC', 'synthetic': True,
            'values': {p['sourceId']: '0' for p in points}, 'normalizedValues': {p['sourceId']: p['bias'] for p in points}}
        message = projector.project(snapshot, now_ms=stamp)[0]
        self.topic, self.payload = message['topic'], json.dumps(message['payload'])
        self.start_source('source-initial')

    def worker(self, name, mode, *, message=None, reconcile=False, fault=None, expected=0):
        request = {'mode': mode, 'explicitReconcile': reconcile}
        if message is not None: request['message'] = message
        if fault is not None: request['fault'] = fault
        path = self.directory/(name+'-request.json');path.write_text(json.dumps(request))
        result = self.command(name, [sys.executable, str(ROOT/'scripts/lib/energy_mqtt_receiver_worker.py'),
            '--spec', str(self.spec_file), '--request', str(path)], check=False, timeout=25)
        self.check(name+'_EXIT', result.returncode == expected, {'exitCode': result.returncode})
        return json.loads(result.stdout) if result.returncode != -9 else None

    def wire(self, name, sequence):
        payload = json.loads(self.payload);stamp = int(time.time()*1000)
        payload.update(sequence=sequence, receivedAtMs=stamp, expiresAtMs=stamp+5000)
        row, retained = self.exchange(name, payload)[0]
        self.check(name+'_WIRE_EXACT', row == payload and not retained)
        return {'topic': self.topic, 'payload': row}

    def source_transport_checks(self):
        # Probes deliberately use an unrestricted *offer*, while retaining CA
        # and hostname checks, so a forbidden offer tests the server's policy.
        environment = dict(os.environ, OPENSSL_CONF=os.devnull)
        def probe(name, extra=(), role='consumer', certificate=True, hostname='localhost'):
            args = ['openssl', 's_client', '-connect', f'127.0.0.1:{self.pe.url.port}',
                '-servername', 'localhost', '-verify_return_error', '-verify_hostname', hostname,
                '-CAfile', str(self.directory/'pki/ca/ca.crt'), '-brief', '-ign_eof', '-ignore_unexpected_eof']
            if certificate:
                args += ['-cert', str(self.directory/f'identities/{role}/cert.pem'),
                    '-key', str(self.directory/f'identities/{role}/key.pem')]
            # Wait through server-side client-auth verification, not merely the
            # client's TLS1.3 Finished. An authenticated API response is required.
            result = self.command(name, args+list(extra),
                input='GET /api/sources HTTP/1.0\r\nHost: localhost\r\n\r\n',
                check=False, env=environment, timeout=10)
            return result, result.stdout+result.stderr
        for name, extra, expected in [
                ('source-profile-aes256', ['-tls1_3','-ciphersuites','TLS_AES_256_GCM_SHA384'], 'TLS_AES_256_GCM_SHA384'),
                ('source-profile-chacha', ['-tls1_3','-ciphersuites','TLS_CHACHA20_POLY1305_SHA256'], 'TLS_CHACHA20_POLY1305_SHA256'),
                ('source-profile-x25519', ['-tls1_3','-groups','X25519'], 'X25519'),
                ('source-profile-p384', ['-tls1_3','-groups','P-384'], 'secp384r1')]:
            result, transcript = probe(name, extra)
            self.check(name+'_ACCEPTED', result.returncode==0 and '200 OK' in result.stdout and 'TLSv1.3' in transcript
                and 'Verification: OK' in transcript and expected.lower() in transcript.lower())
        for name, extra, role, certificate, diagnostic in [
                ('source-tls12', ['-tls1_2'], 'consumer', True, 'protocol version'),
                ('source-aes128', ['-tls1_3','-ciphersuites','TLS_AES_128_GCM_SHA256'], 'consumer', True, 'alert'),
                ('source-group-p521', ['-tls1_3','-groups','P-521'], 'consumer', True, 'alert'),
                ('source-no-client', ['-tls1_3'], 'consumer', False, 'certificate required'),
                ('source-wrong-ca', ['-tls1_3'], 'wrong-ca', True, 'alert'),
                ('source-revoked-client', ['-tls1_3'], 'revoked', True, 'certificate revoked')]:
            result, transcript = probe(name, extra, role=role, certificate=certificate)
            self.check(name+'_REFUSED', result.returncode!=0 and diagnostic in transcript.lower())
        result, transcript = probe('source-wrong-hostname', ['-tls1_3'], hostname='wrong.invalid')
        self.check('SOURCE_WRONG_HOSTNAME_REFUSED', result.returncode!=0 and 'hostname mismatch' in transcript.lower())
        try:
            PEClient(self.pe.url.geturl(), self.pe.context, 'b'*64)('GET', '/api/sources')
        except ValueError as exc:
            refused = 'certificate identity differs' in str(exc)
        else:
            refused = False
        self.check('SOURCE_WRONG_LEAF_PIN_REFUSED', refused)
        reply = b''
        with socket.create_connection(('127.0.0.1', self.pe.url.port), timeout=2) as client:
            try:
                client.sendall(b'GET /api/sources HTTP/1.0\r\n\r\n')
                reply = client.recv(256)
            except ConnectionResetError:
                pass
        self.check('SOURCE_PLAINTEXT_REFUSED', not reply.startswith(b'HTTP/'))

    def tests(self):
        self.source_transport_checks()
        self.worker('enroll', 'init')
        self.check('SOURCE_API_ACTUAL_TLS13', self.pe.tls['version']=='TLSv1.3')
        first = self.wire('initial', 1)
        self.worker('initial-delivery', 'accept', message=first, reconcile=True)
        before = self.pe('GET', '/fixture/status')['sensorWrites']
        held = self.worker('receiver-restart-hold', 'accept', message=first, expected=2)
        self.check('RESTART_REQUIRES_EXPLICIT_RECONCILIATION', 'HOLD' in held['error'])
        self.worker('restart-reconcile', 'reconcile')
        self.check('ORIGINAL_SOURCES_INACTIVE_AFTER_RESTART', all(not x['active'] for x in self.pe('GET', '/api/sources')['sources']))
        self.worker('old-message-replay', 'accept', message=first, reconcile=True, expected=2)
        self.check('COMMITTED_REPLAY_NOT_SENT_TO_SOURCE', self.pe('GET', '/fixture/status')['sensorWrites']==before)
        for seq, window in enumerate(['after-intent','after-source-write','after-source-readback','after-receipt-commit'], 2):
            message = self.wire(window, seq)
            writes = self.pe('GET', '/fixture/status')['sensorWrites']
            self.worker('kill-'+window, 'accept', message=message, reconcile=True, fault=window, expected=-9)
            actual = self.pe('GET', '/fixture/status')['sensorWrites']
            self.check(window+'_SOURCE_WRITE_COUNT', actual == writes+(window!='after-intent'))
            if window == 'after-intent':
                self.worker('kill-after-reconciliation-commit', 'reconcile',
                    fault='after-reconciliation-commit', expected=-9)
                saved = self.worker('inspect-lost-reconciliation', 'inspect')['result']
                self.check('RECONCILIATION_RECEIPT_SURVIVES_LOST_RESPONSE',
                    saved['reconciliations'][-1]['quarantinedIntents']==1
                    and saved['intents'][-1]['status']=='QUARANTINED')
            result = self.worker('reconcile-'+window, 'reconcile')['result']
            self.check(window+'_NO_REPLAY_OR_AUTHORITY', result['sensorWritesReplayed']==0 and result['actuationAuthorized'] is False
                and self.pe('GET', '/fixture/status')['sensorWrites']==actual)
            self.worker('replay-'+window, 'accept', message=message, reconcile=True, expected=2)
            state = self.worker('inspect-'+window, 'inspect')['result']['intents'][-1]
            self.check(window+'_DURABLE_DISPOSITION', state['status']==('COMMITTED' if window=='after-receipt-commit' else 'QUARANTINED'))
        writes = self.pe('GET', '/fixture/status')['sensorWrites']
        self.stop_source(crash=True)
        self.start_source('source-restarted')
        self.worker('source-restart-reconcile', 'reconcile')
        self.check('SOURCE_SERVICE_RESTART_NO_REGRANT', self.pe('GET', '/fixture/status')['sensorWrites']==writes
            and all(not x['active'] for x in self.pe('GET', '/api/sources')['sources']))
        fresh = self.wire('new-after-restarts', 6)
        receipt = self.worker('new-after-restarts-delivery', 'accept', message=fresh, reconcile=True)['result']
        self.check('FRESH_AFTER_BOTH_RESTARTS', receipt['sequence']==6 and receipt['actuationAuthorized'] is False
            and self.pe('GET', '/fixture/status')['sensorWrites']==writes+1)
        state = self.worker('final-inspect', 'inspect')['result']
        self.check('DURABLE_CURSOR_AND_RECEIPTS_PRESERVED', next(iter(state['cursors'].values()))['sequence']==6
            and len(state['intents'])==6 and sum(x['status']=='QUARANTINED' for x in state['intents'])==3)

    def cleanup(self):
        self.stop_source()
        super().cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', required=True, type=Path)
    parser.add_argument('--machines', required=True, type=Path)
    args = parser.parse_args()
    if args.run_dir.is_symlink() or args.run_dir.exists():
        parser.error('Fresh nonexistent run directory required')
    if not args.run_dir.parent.is_dir() or shutil.disk_usage(args.run_dir.parent).free < 4*2**30:
        parser.error('Existing parent and approved 4 GiB disk floor required')
    binding = json.loads((ROOT/'config/energy-mosquitto-image.json').read_text())
    if base.IMAGE != binding['image']:
        parser.error('Exact qualified ENERGY_MQTT_IMAGE required')
    # Configure OpenSSL before any TLS contexts are constructed. The inherited
    # task-process environment also constrains both child Source/receiver roles.
    if os.environ.get('RE_TLS_SERVER_CONF') != '1':
        profile_dir = tempfile.mkdtemp(prefix='mqtt-receiver-profile-', dir=args.run_dir.parent)
        os.environ['RE_TLS_SERVER_CONF_DIR'] = profile_dir
        ensure_profile(__file__, str(Path(profile_dir)/'fixture-cert.pem'))
    fixture = Fixture(args.run_dir, args.machines)
    error = None
    try:
        fixture.setup();fixture.tests()
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        try: fixture.cleanup()
        except Exception as exc: error = (error+'; ' if error else '')+'cleanup: '+str(exc)
        fixture.save(error)
    print(json.dumps({'result': 'FAIL' if error else 'PASS', 'checks': len(fixture.results), 'error': error}))
    return 1 if error else 0


if __name__ == '__main__':
    raise SystemExit(main())
