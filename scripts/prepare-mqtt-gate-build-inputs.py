#!/usr/bin/env python3
"""Stage locked public build inputs only; never install packages or start Docker."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def checked_bytes(path, digest, size=None):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Regular non-symlink input required')
    data = path.read_bytes()
    if (size is not None and len(data) != size) or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Pinned build input differs: ' + path.name)
    return data


def stage_apks(lock, destination, cache=None):
    destination.mkdir(mode=0o700)
    lines = []
    for name, entry in lock['files'].items():
        if not re.fullmatch(r'[A-Za-z0-9_.+\-]+\.apk', name):
            raise ValueError('Unsafe package filename')
        if cache is not None:
            raw = checked_bytes(cache / name, entry['sha256'], entry['bytes'])
        else:
            with urlopen(lock['repository'] + '/aarch64/' + name, timeout=60) as response:
                raw = response.read(entry['bytes'] + 1)
            if len(raw) != entry['bytes'] or hashlib.sha256(raw).hexdigest() != entry['sha256']:
                raise ValueError('Downloaded package differs: ' + name)
        (destination / name).write_bytes(raw)
        lines.append(entry['sha256'] + '  ' + name + '\n')
    sums = ''.join(lines).encode()
    if hashlib.sha256(sums).hexdigest() != lock['sha256SumsFileSHA256']:
        raise ValueError('Package manifest differs')
    (destination / 'SHA256SUMS').write_bytes(sums)


def stage_headers(lock, destination, cache):
    destination.mkdir(mode=0o700)
    entries = {'source/include/' + name: digest for name, digest in lock['headerSHA256'].items()}
    entries['cjson/cJSON.h'] = lock['cjsonHeaderSHA256']
    lines = []
    for name, digest in entries.items():
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Unsafe header path')
        raw = checked_bytes(cache / relative, digest)
        target = destination / relative
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.write_bytes(raw)
        lines.append(digest + '  ' + name + '\n')
    (destination / 'SHA256SUMS').write_text(''.join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--apk-cache', type=Path)
    parser.add_argument('--headers-cache', type=Path)
    args = parser.parse_args()
    out = args.output
    if not out.is_absolute() or out.exists() or out.is_symlink() or any((p / '.git').exists() for p in [out, *out.parents]):
        raise ValueError('New absolute task directory outside source repositories required')
    out.mkdir(mode=0o700)
    apk_lock = json.loads((ROOT / 'plugins/mqtt-session-gate/builder-apks.lock.json').read_text())
    header_lock = json.loads((ROOT / 'plugins/mqtt-session-gate/build-inputs.json').read_text())
    stage_apks(apk_lock, out / 'apks', args.apk_cache)
    cache = args.headers_cache
    if cache is None:
        cache = out / 'downloaded-headers'
        subprocess.run([sys.executable, str(ROOT / 'scripts/fetch-mqtt-gate-headers.py'), '--output', str(cache)], check=True)
    stage_headers(header_lock, out / 'headers', cache)
    record = {'kind': 'MQTT_GATE_BUILD_CONTEXT', 'architecture': 'linux/arm64-musl',
              'packageLockSHA256': hashlib.sha256((ROOT / 'plugins/mqtt-session-gate/builder-apks.lock.json').read_bytes()).hexdigest(),
              'headerLockSHA256': hashlib.sha256((ROOT / 'plugins/mqtt-session-gate/build-inputs.json').read_bytes()).hexdigest(),
              'packageCount': len(apk_lock['files']), 'installationPerformed': False}
    (out / 'inputs.json').write_text(json.dumps(record, indent=2) + '\n')
    print('LOCKED_MQTT_BUILD_INPUTS_STAGED_NOT_INSTALLED')


if __name__ == '__main__':
    main()
