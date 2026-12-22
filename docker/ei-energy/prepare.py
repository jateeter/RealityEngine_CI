#!/usr/bin/env python3
"""Export tracked source only; no Git credentials, runtime state or private keys."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import io

MACHINES = '3225bea86f93de7b06b77cf52604f844c3bdec93'
UPSTREAM = 'fbdd5bf76b67807670a0240b11bffc7034ac09d5'
p = argparse.ArgumentParser()
p.add_argument('--machines', type=Path, required=True)
p.add_argument('--upstream', type=Path, required=True)
p.add_argument('--native', type=Path, required=True)
p.add_argument('--node', type=Path, required=True)
p.add_argument('--out', type=Path, required=True)
a = p.parse_args()
ci = Path(__file__).resolve().parents[2]
def revision(repo):
    return subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
if revision(a.machines) != MACHINES or revision(a.upstream) != UPSTREAM:
    raise ValueError('Pinned dependency revision required')
a.out.mkdir(parents=True, exist_ok=False)
payload = a.out / 'payload'
payload.mkdir()
def export(repo, destination, paths):
    destination.mkdir(parents=True)
    raw = subprocess.check_output(['git', '-C', str(repo), 'archive', 'HEAD', *paths])
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        archive.extractall(destination, filter='data')
export(ci, payload / 'ci', ['scripts/lib', 'scripts/tests/test-energy-operational-identity.py',
    'scripts/tests/test-energy-operational-reconciliation.py', 'scripts/energy-operational-reconciliation.py',
    'integrations/chirpstack-secure', 'LICENSE'])
export(a.machines, payload / 'machines', ['machine_factory/domains/energyInfrastructure', 'schemas', 'LICENSE',
    'package.json', 'package-lock.json'])
shutil.copytree(a.machines / 'node_modules', payload / 'machines/node_modules', symlinks=True)
licenses = payload / 'licenses'
licenses.mkdir()
shutil.copy(a.upstream / 'LICENSE', licenses / 'ChirpStack-LICENSE')
shutil.copy(a.upstream / 'Cargo.lock', licenses / 'ChirpStack-Cargo.lock')
shutil.copy(a.node.parent.parent / 'LICENSE', licenses / 'Node-LICENSE')
atomic = Path('/usr/lib/aarch64-linux-gnu/libatomic.so.1').resolve(strict=True)
shutil.copy(atomic, a.out / 'libatomic.so.1')
shutil.copy('/usr/share/doc/libatomic1/copyright', licenses / 'libatomic-copyright')
shutil.copy(a.native, a.out / 'chirpstack')
shutil.copy(a.node, a.out / 'node')
shutil.copy(ci / 'docker/ei-energy/ei-energy.py', a.out / 'ei-energy.py')
manifest = {'name': 'ei-energy', 'version': '0.0.4', 'platform': 'linux/arm64',
    'ciRevision': revision(ci), 'machinesRevision': MACHINES, 'chirpstackRevision': UPSTREAM,
    'nativeSHA256': hashlib.sha256(a.native.read_bytes()).hexdigest(),
    'nodeVersion': subprocess.check_output([str(a.node), '--version'], text=True).strip(),
    'libatomicSHA256': hashlib.sha256(atomic.read_bytes()).hexdigest(),
    'libatomicPackageVersion': subprocess.check_output(['dpkg-query', '-W', '-f', '${Version}', 'libatomic1'], text=True),
    'nodeSHA256': hashlib.sha256(a.node.read_bytes()).hexdigest(),
    'scope': 'PINNED_NOMINAL_WORKFLOW_PROOF_AND_SECURE_INTEGRATION_COMPONENTS',
    'externalServices': ['PostgreSQL', 'Redis', 'MQTT'], 'productionBindingsEnabled': False,
    'v003': 'CLOSED_UNCHANGED', 'otherMosquittoFindings': 'OPEN',
    'physicalEquipmentQualified': False, 'domainAdmissionGranted': False}
(payload / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
