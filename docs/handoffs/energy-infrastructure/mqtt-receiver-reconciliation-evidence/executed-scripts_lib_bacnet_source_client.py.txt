"""Actual SC RPM decoding and bounded HTTPS native PE Source API transport."""
import http.client
import hashlib
import json
import re
import subprocess
import ssl
from urllib.parse import urlsplit


def rpm_reader(binary, environment, directory):
    if environment.get('BACNET_DATALINK') != 'bsc' or environment.get('BACNET_SC_SELFSIGNED_ENABLED') != '0':
        raise ValueError('Explicit verified SC datalink required')
    def read(device, points):
        args = [str(binary), str(device)]
        for row in points:
            args += [str(row['objectType']), str(row['instance']), '85,103,81,117']
        result = subprocess.run(args, env=environment, cwd=directory, text=True,
                                capture_output=True, timeout=25)
        if result.returncode or len(result.stdout) > 65536:
            raise ValueError('Native BACnet RPM read failed')
        blocks = re.findall(r'analog-input #(\d+)\s*\{([^{}]*)\}', result.stdout)
        values = {}
        for instance, text in blocks:
            ident = int(instance)
            entries = re.findall(r'^\s*([a-z-]+):\s*(.*?)\s*$', text, re.MULTILINE)
            row = dict(entries)
            if (ident in values or len(entries) != 4 or len(row) != 4
                    or set(row) != {'present-value', 'units', 'reliability', 'out-of-service'}
                    or row['out-of-service'] not in ('TRUE', 'FALSE')):
                raise ValueError('Ambiguous BACnet RPM response')
            values[ident] = {'value': row['present-value'], 'units': row['units'],
                             'reliability': row['reliability'],
                             'outOfService': row['out-of-service'] == 'TRUE'}
        if not blocks or re.sub(r'analog-input #\d+\s*\{[^{}]*\}', '', result.stdout).strip():
            raise ValueError('Unexpected BACnet RPM response')
        return values
    return read


class PEClient:
    def __init__(self, url, context, expected_peer_sha256):
        self.url, self.context = urlsplit(url), context
        p = self.url
        if (p.scheme != 'https' or not p.hostname or p.username or p.password
                or p.query or p.fragment or p.path not in ('', '/')):
            raise ValueError('Explicit HTTPS native PE base required')
        if (context.minimum_version != ssl.TLSVersion.TLSv1_3
                or context.maximum_version != ssl.TLSVersion.TLSv1_3
                or context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname
                or not re.fullmatch('[0-9a-f]{64}', expected_peer_sha256)):
            raise ValueError('Verified TLS1.3 context and pinned native PE identity required')
        self.expected_peer_sha256 = expected_peer_sha256
        self.tls = None

    def __call__(self, method, path, body=None):
        conn = http.client.HTTPSConnection(self.url.hostname, self.url.port or 443,
                                           context=self.context, timeout=8)
        try:
            conn.connect()
            if hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest() != self.expected_peer_sha256:
                raise ValueError('Native PE certificate identity differs')
            self.tls = {'version': conn.sock.version(), 'cipher': conn.sock.cipher()[0]}
            raw = None if body is None else json.dumps(body, allow_nan=False)
            conn.request(method, path, raw, {'Content-Type': 'application/json'})
            response = conn.getresponse()
            data = response.read(1024*1024+1)
            if response.status != 200 or len(data) > 1024*1024:
                raise ValueError('Native PE request failed; no automatic retry')
            return json.loads(data)
        finally:
            conn.close()
