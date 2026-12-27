#!/usr/bin/env python3
"""Reproduce candidate-scoped historical finding dispositions; never retire images."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / 'docs/handoffs/energy-infrastructure'
IMAGE = 'sha256:cae1fd5469edb7eba955f571d6237000a83d169f70d2f8f32a567b989b213001'
REPORT = '9cf093f6b09d313dbd958cb8856c31014dcbf292adc74a623619da8c31961826'
HISTORIES = ('mosquitto-hosted-scan-findings.json', 'mosquitto-patched-review.json')

def read(path):
    return json.loads(path.read_bytes())

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def version(value):
    # Deliberately bounded to the plain numeric versions in these reports.
    # Other Alpine syntax, epochs, prereleases and alternatives remain OPEN.
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)-r(\d+)', value or '')
    return tuple(map(int, match.groups())) if match else None

def assess(finding, inventory, detected):
    package, cve = finding['package'], finding['id']
    current = inventory.get(package)
    installed, fixed = version(current), version(finding.get('fixed'))
    remediated = (installed is not None and fixed is not None and installed >= fixed
                  and (package, cve) not in detected)
    return {**finding, 'replacementVersion': current,
        'disposition': 'CLOSED_REMEDIATED_IN_TESTED_REPLACEMENT' if remediated else 'OPEN_EVIDENCE_INSUFFICIENT',
        'oldImageRetirementVerified': False}

def reconcile(home=HOME):
    folder = home / 'mosquitto-reconciliation-evidence'
    manifest = read(folder / 'manifest.json')
    if manifest['imageID'] != IMAGE:
        raise ValueError('Replacement identity differs')
    for base, key in ((folder, 'evidenceFilesSHA256'), (home, 'historicalFilesSHA256')):
        for name, expected in manifest[key].items():
            if Path(name).name != name or sha(base / name) != expected:
                raise ValueError('Frozen evidence changed: ' + name)
    report, summary = read(folder / 'scan.json'), read(folder / 'scan-summary.json')
    prior = read(home / 'mosquitto-ds0002-resolution.json')
    info = read(folder / 'image-inspect.json')[0]
    if sha(folder / 'scan.json') != REPORT or prior['currentCandidatePackageScan']['reportSHA256'] != REPORT:
        raise ValueError('Original recorded report pin differs')
    if not (summary['result'] == 'COMPLETE' and summary['exitCode'] == 0 and summary['error'] is None
            and summary['ignoreUnfixed'] is False and summary['target'] == IMAGE
            and summary['reportSHA256'] == REPORT and summary['logSHA256'] == sha(folder / 'scanner.log')
            and report['ArtifactID'] == report['Metadata']['ImageID'] == info['Id'] == prior['imageID'] == IMAGE
            and report['Metadata']['DiffIDs'] == info['RootFS']['Layers']
            and info['Architecture'] == 'arm64' and info['Os'] == 'linux'
            and info['Config']['User'] == 'mosquitto:mosquitto'):
        raise ValueError('Exact scan/image/rootfs/completion joins required')
    results = report.get('Results', [])
    if not results or not any(r.get('Class') == 'os-pkgs' and r.get('Type') == 'alpine' for r in results):
        raise ValueError('Alpine OS package coverage required')
    detected = {(v['PkgName'], v['VulnerabilityID']) for r in results for v in r.get('Vulnerabilities', [])}
    inventory = {}
    for line in (folder / 'apk-inventory.txt').read_text().splitlines():
        match = re.fullmatch(r'(.+)-(\d[^\s]*-r\d+)', line)
        if not match or match[1] in inventory:
            raise ValueError('Unambiguous complete package inventory required')
        inventory[match[1]] = match[2]
    scanned_packages = {}
    for result in results:
        if result.get('Class') == 'os-pkgs' and result.get('Type') == 'alpine':
            for package in result.get('Packages', []):
                if package['Name'] in scanned_packages:
                    raise ValueError('Duplicate scanner package identity')
                scanned_packages[package['Name']] = package['Version']
    if not scanned_packages or scanned_packages != inventory:
        raise ValueError('Raw scanner package inventory and actual image inventory differ')
    counts = {}
    for name, expected in (('mqtt-summary.json', 28), ('chirpstack-summary.json', 17)):
        runtime = read(folder / name)
        if runtime['image'] != IMAGE or len(runtime['results']) != expected or any(x['result'] != 'PASS' for x in runtime['results']):
            raise ValueError('Same-image complete runtime qualification required')
        counts[name] = expected
    rows = []
    for history in HISTORIES:
        data = read(home / history)
        scan = data.get('scan', data)
        if scan['result'] != 'COMPLETE' or not scan['findings']:
            raise ValueError('Complete historical findings required')
        for index, finding in enumerate(scan['findings']):
            rows.append({'historicalRecord': history, 'historicalRow': index,
                'historicalImage': scan['target'], **assess(finding, inventory, detected)})
    closed = [row for row in rows if row['disposition'].startswith('CLOSED_')]
    return {'kind': 'V004_MOSQUITTO_HISTORICAL_FINDING_RECONCILIATION',
        'replacementImageID': IMAGE, 'replacementScanCreatedAt': report['CreatedAt'],
        'reportSHA256': REPORT, 'evidenceManifestSHA256': sha(folder / 'manifest.json'),
        'matchedPackageInventoryCount': len(inventory),
        'scope': 'REMEDIATION_IN_EXACT_TESTED_REPLACEMENT_ONLY',
        'observations': len(rows), 'distinctCVEs': len({r['id'] for r in rows}),
        'distinctPackageCvePairs': len({(r['package'], r['id']) for r in rows}),
        'closedObservations': len(closed), 'openObservations': len(rows) - len(closed),
        'dispositions': dict(Counter(r['disposition'] for r in rows)),
        'runtimeQualificationCounts': counts, 'findings': rows,
        'remainingOpen': ['Old-image deployment inventory and retirement are unverified',
            'Live APK upgrade recipe is not an immutable replacement delivery pin',
            'Fresh scans of any rebuild/new image are required',
            'Manually compiled Mosquitto binary and production security are outside this package scan'],
        'v003': 'CLOSED_UNCHANGED', 'milestone': 'release-v0.0.4',
        'productionDeploymentRemediated': False, 'domainAdmission': False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write', action='store_true')
    a = p.parse_args()
    record = reconcile()
    target = HOME / 'mosquitto-finding-dispositions.json'
    if a.write:
        target.write_text(json.dumps(record, indent=2) + '\n')
    elif read(target) != record:
        raise ValueError('Tracked disposition record differs from reproduced evidence')
    print(json.dumps({k: record[k] for k in ('observations', 'distinctCVEs', 'distinctPackageCvePairs', 'closedObservations', 'openObservations')}))

if __name__ == '__main__':
    main()
