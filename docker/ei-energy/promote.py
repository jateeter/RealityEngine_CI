#!/usr/bin/env python3
"""Write-once component version; fail closed on registry errors."""
import argparse
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--digest', required=True)
a = p.parse_args()
if not re.fullmatch('sha256:[0-9a-f]{64}', a.digest):
    raise ValueError('Exact registry digest required')
# Docker credentials have already been installed by login-action. Obtain the
# scoped registry token without printing it; only a genuine manifest 404 means absent.
cfg = json.loads((Path(os.environ.get('DOCKER_CONFIG', os.path.expanduser('~/.docker'))) / 'config.json').read_text())
auth = cfg['auths']['ghcr.io']['auth']
request = urllib.request.Request('https://ghcr.io/token?service=ghcr.io&scope=repository:jateeter/ei-energy:pull', headers={'Authorization': 'Basic ' + auth})
with urllib.request.urlopen(request, timeout=30) as response:
    token = json.load(response)['token']
request = urllib.request.Request('https://ghcr.io/v2/jateeter/ei-energy/manifests/v0.0.4', method='HEAD', headers={
    'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json'})
try:
    with urllib.request.urlopen(request, timeout=30) as response:
        existing = response.headers.get('Docker-Content-Digest')
        if not isinstance(existing, str) or not re.fullmatch('sha256:[0-9a-f]{64}', existing):
            raise ValueError('Existing registry manifest has no valid digest; refusing mutation')
except urllib.error.HTTPError as error:
    if error.code != 404:
        raise
    existing = None
if existing and existing != a.digest:
    raise ValueError('Version already exists at a different digest; refusing overwrite')
if not existing:
    subprocess.run(['docker', 'buildx', 'imagetools', 'create', '-t', 'ghcr.io/jateeter/ei-energy:v0.0.4', 'ghcr.io/jateeter/ei-energy@' + a.digest], check=True)
actual = subprocess.check_output(['docker', 'buildx', 'imagetools', 'inspect', '--format', '{{.Manifest.Digest}}', 'ghcr.io/jateeter/ei-energy:v0.0.4'], text=True).strip()
if actual != a.digest:
    raise ValueError('Promoted registry digest differs')
print(json.dumps({'tag': 'v0.0.4', 'digest': actual, 'v003': 'CLOSED', 'otherMosquittoFindings': 'OPEN'}))
