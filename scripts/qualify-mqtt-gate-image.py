#!/usr/bin/env python3
"""Qualify an exact plugin image without network access, certificates or grants."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
BASE = 'ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f'
PLUGIN = '/usr/lib/mosquitto/session-gate.so'


def validate_shape(raw):
    if len(raw) < 64 or raw[:6] != b'\x7fELF\x02\x01' or int.from_bytes(raw[16:18], 'little') != 3 or int.from_bytes(raw[18:20], 'little') != 183:
        raise ValueError('Linux ARM64 shared object required')
    if b'libc.so.6' in raw or b'libc.musl-aarch64.so.1' not in raw:
        raise ValueError('Pinned Alpine musl ABI required')


def validate_image(info, base):
    if info['Architecture'] != 'arm64' or info['Os'] != 'linux' or info['Config']['User'] != 'mosquitto:mosquitto':
        raise ValueError('Linux ARM64/non-root image required')
    layers = base['RootFS']['Layers']
    if info['RootFS']['Layers'][:len(layers)] != layers:
        raise ValueError('Qualified broker runtime layers changed')


def validate_loader(returncode, text):
    if returncode != 11 or 'Loading plugin:' not in text:
        raise ValueError('Broker plugin must load and refuse missing private policy')
    if not re.search(r'plugin.*(?:initiali[sz]ation|init).*error|plugin.*returned', text, re.I):
        raise ValueError('Explicit plugin initialization refusal required')
    if 'Opening ipv' in text or re.search(r'mosquitto version \S+ running', text):
        raise ValueError('No listener or operational broker authorized by image qualification')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', args.image):
        raise ValueError('Exact local image ID required, never mutable tag')
    if not args.out.is_absolute() or args.out.exists() or args.out.is_symlink() or any((p / '.git').exists() for p in [args.out, *args.out.parents]):
        raise ValueError('New absolute evidence directory outside source repositories required')
    args.out.mkdir(mode=0o700)
    def call(command):
        return subprocess.run(command, capture_output=True, timeout=30, check=True).stdout
    inspect = lambda image: json.loads(call(['docker', 'image', 'inspect', image]))[0]
    info, base = inspect(args.image), inspect(BASE)
    validate_image(info, base)
    receipts = []
    def run(image, command, *, mounts=None, check=True):
        name = 'ei-gate-image-' + uuid.uuid4().hex[:12]
        cmd = ['docker', 'run', '--rm', '--pull=never', '--name', name,
               '--label', 'org.realityengine.mqtt-gate-image=' + name,
               '--network', 'none', '--read-only', '--cap-drop', 'ALL',
               '--security-opt', 'no-new-privileges', '--pids-limit', '32',
               '--memory', '128m', '--cpus', '1', '--entrypoint', '/bin/sh']
        for mount in mounts or []:
            cmd += ['--mount', mount]
        try:
            result = subprocess.run(cmd + [image, '-c', command], capture_output=True, timeout=15)
        except subprocess.TimeoutExpired:
            state = subprocess.run(['docker', 'container', 'inspect', name], capture_output=True, timeout=10)
            if state.returncode == 0:
                labels = json.loads(state.stdout)[0]['Config']['Labels']
                if labels.get('org.realityengine.mqtt-gate-image') != name:
                    raise ValueError('Refusing cleanup of an unowned container')
                subprocess.run(['docker', 'stop', '--time', '1', name], capture_output=True, timeout=10, check=True)
            raise
        receipts.append({'container': name, 'exitCode': result.returncode})
        if check and result.returncode:
            raise ValueError(result.stderr.decode(errors='replace'))
        return result
    identity = run(args.image, 'id -u; id -g').stdout.decode().splitlines()
    if identity != ['1883', '1883']:
        raise ValueError('Actual default broker identity differs')
    inventory = run(args.image, 'apk info -v | sort').stdout
    if inventory != run(BASE, 'apk info -v | sort').stdout:
        raise ValueError('Compiler/runtime package separation failed')
    run(args.image, 'for tool in cc gcc g++ make readelf; do if command -v "$tool"; then exit 1; fi; done; exit 0')
    raw = run(args.image, 'cat ' + PLUGIN).stdout
    validate_shape(raw)
    artifact = args.out / 'session-gate.so'
    artifact.write_bytes(raw)
    artifact.chmod(0o600)
    digest = hashlib.sha256(raw).hexdigest()
    prefix = '/usr/share/realityengine/session-gate/'
    for name in ('plugin.sha256', 'source-sha256.txt', 'compiler.txt', 'builder-apk-inventory.txt', 'build-inputs.json', 'elf.txt'):
        (args.out / name).write_bytes(run(args.image, 'cat ' + prefix + name).stdout)
    if (args.out / 'plugin.sha256').read_text().split() != [digest, 'session-gate.so']:
        raise ValueError('Embedded artifact digest differs')
    expected = {hashlib.sha256((ROOT / 'plugins/mqtt-session-gate' / name).read_bytes()).hexdigest(): '/src/' + name for name in ('plugin.c', 'session_gate.c', 'session_gate.h')}
    actual = dict(line.split() for line in (args.out / 'source-sha256.txt').read_text().splitlines())
    if expected != actual:
        raise ValueError('Built plugin source differs from current checkout')
    config = args.out / 'loader.conf'
    config.write_text('log_dest stdout\nlog_type all\nplugin ' + PLUGIN + '\nplugin_opt_policy /missing/owner-policy\nplugin_opt_journal /missing/journal\n')
    config.chmod(0o644)
    loader = run(args.image, 'timeout 4 mosquitto -c /loader.conf',
                 mounts=['type=bind,source=' + str(config) + ',target=/loader.conf,readonly'], check=False)
    logs = (loader.stdout + loader.stderr).decode(errors='replace')
    (args.out / 'loader.log').write_text(logs)
    validate_loader(loader.returncode, logs)
    default = run(args.image, 'mosquitto -c /etc/realityengine/mosquitto.conf', check=False)
    if not default.returncode or 'Unable to open config file' not in (default.stdout + default.stderr).decode(errors='replace'):
        raise ValueError('Explicit configuration must remain required')
    (args.out / 'runtime-apk-inventory.txt').write_bytes(inventory)
    for receipt in receipts:
        result = subprocess.run(['docker', 'container', 'inspect', receipt['container']], capture_output=True, timeout=10)
        if result.returncode == 0:
            raise ValueError('Owned qualification container remains')
    summary = {'kind': 'MQTT_GATE_IMAGE_BUILD_QUALIFICATION', 'result': 'PASS',
               'image': args.image, 'imageConfigID': info['Id'], 'baseImage': BASE,
               'sourceRevision': info['Config']['Labels'].get('org.opencontainers.image.revision'),
               'pluginSHA256': digest, 'architecture': 'linux/arm64-musl',
               'actualUID': 1883, 'actualGID': 1883, 'runtimePackagesEqualBase': True,
               'runtimeCompilerToolsAbsent': True, 'actualBrokerPluginLoad': 'PASS_REFUSES_MISSING_POLICY',
               'defaultWithoutConfig': 'REFUSED', 'network': 'none', 'hostPortsPublished': 0,
               'ownedContainers': receipts, 'ownedContainersRemaining': 0,
               'sessionWireQualified': False, 'productionQualified': False,
               'vulnerabilityRescanPerformed': False, 'historicalEvidenceChanged': False,
               'v003': 'CLOSED_UNCHANGED', 'releaseScope': 'V0.0.4'}
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
