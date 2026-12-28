#!/usr/bin/env python3
"""Fail shared-core qualification unless process and application readiness agree.

A Loki TCP healthcheck is not HTTPS readiness. Read the launched endpoints from
its universe manifest and verify Loki using the configured CA, without -k.
This is a hosted dev-lane gate; the mTLS lane keeps its existing lane probes.
"""
import argparse
import json
from pathlib import Path
import ssl
import subprocess
import sys
import urllib.parse
import urllib.request


def response(url, context):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPSHandler(context=context))
    with opener.open(url, timeout=10) as result:
        if result.status != 200:
            raise ValueError('Application endpoint did not return 200: '+url)
        return result.read(1024 * 1024).decode('utf-8')


def container_state(name):
    value = json.loads(subprocess.check_output(
        ['docker', 'inspect', '--format', '{{json .State}}', name], text=True, timeout=15))
    return value.get('Status'), (value.get('Health') or {}).get('Status')


def verify(manifest, ca_cert, *, fetch=response, inspect=container_state):
    context = ssl.create_default_context(cafile=str(ca_cert))
    receipts = []
    for service, path, container in [
        ('loki', '/ready', 'reality-engine-loki'),
        ('prometheus', '/-/ready', 'reality-engine-prometheus'),
        ('grafana', '/api/health', 'reality-engine-grafana'),
    ]:
        base = manifest.get(service+'_url')
        parsed = urllib.parse.urlsplit(base or '')
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ('', '/')):
            raise ValueError('Invalid launched endpoint for '+service)
        if service == 'loki' and parsed.scheme != 'https':
            raise ValueError('Loki readiness requires certificate-verified HTTPS')
        if service != 'loki' and manifest.get(service+'_started') is not True:
            raise ValueError('Startup did not qualify '+service)
        process, health = inspect(container)
        if process != 'running' or health != 'healthy':
            raise ValueError(service+' container is not running and healthy')
        body = fetch(base.rstrip('/')+path, context)
        if service == 'loki' and body.strip() != 'ready':
            raise ValueError('Loki /ready body is not ready')
        if service == 'prometheus' and 'Ready' not in body:
            raise ValueError('Prometheus /-/ready body is not ready')
        if service == 'grafana' and json.loads(body).get('database') != 'ok':
            raise ValueError('Grafana database is not ready')
        receipts.append({'service': service, 'url': base.rstrip('/')+path,
                         'process': process, 'dockerHealth': health,
                         'applicationReady': True,
                         'certificateVerified': parsed.scheme == 'https'})
    process, health = inspect('reality-engine-promtail')
    if process != 'running' or health not in (None, 'healthy'):
        raise ValueError('Promtail is not running normally')
    receipts.append({'service': 'promtail', 'process': process, 'dockerHealth': health})
    return {'status': 'READY', 'scope': 'container-and-application-readiness-only',
            'services': receipts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--ca-cert', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify(json.loads(args.manifest.read_text()), args.ca_cert)
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        result = {'status': 'REFUSED', 'error': str(exc)}
        args.output.write_text(json.dumps(result, indent=2)+'\n')
        print('::error::Shared-core readiness refused: '+str(exc), file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
