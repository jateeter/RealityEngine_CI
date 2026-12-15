#!/usr/bin/env python3
"""Portable byte-integrity/evidence joins, not independent approval or certification."""
import hashlib
import json
from pathlib import Path
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]


def verify(value):
    assert value['kind'] == 'TEST_ONLY_OWNED_BACNET_MQTT_CLEANUP_QUALIFICATION'
    commit = value['executionInputCommit']
    subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'HEAD'], cwd=ROOT, check=True)
    checks = 1
    for name, pin in value['implementationSHA256'].items():
        assert name.startswith('scripts/') and '..' not in name
        blob = subprocess.check_output(['git', 'show', commit + ':' + name], cwd=ROOT)
        assert hashlib.sha256(blob).hexdigest() == pin
        checks += 1
    assert value['localTestsPassed'] == 44 and value['localTestsSkipped'] == 0
    assert sum(value['localTestCounts'].values()) == 44
    expected = {'report.json': 8, 'source-readback-report.json': 21,
                'service-report.json': 9, 'operator-report.json': 8}
    assert set(value['reports']) == set(expected)
    for name, count in expected.items():
        report = value['reports'][name]
        assert report['passed'] is True and len(report['results']) == count
        assert len({r['case'] for r in report['results']}) == count
        assert all(r['result'] == 'PASS' for r in report['results'])
        checks += 1
    assert value['actualNativeCheckCount'] == sum(expected.values()) == 46
    assert len(value['scopedCleanupReceipts']) == 3
    owners = set()
    for item in value['scopedCleanupReceipts']:
        receipt = item['receipt']
        owner = str(uuid.UUID(receipt['ownerId']));assert owner not in owners;owners.add(owner)
        assert receipt['kind'] == 'TEST_ONLY_SCOPED_PRODUCER_CLEANUP'
        assert receipt['protocol'] == 'BACNET_SC_RPM_POLLING'
        assert len(receipt['ownedSourceIds']) == len(set(receipt['ownedSourceIds'])) == 5
        assert sorted(receipt['removedSourceIds']) == sorted(receipt['ownedSourceIds'])
        for flag in ('producerQuiesced', 'ownedSourcesAbsent', 'unrelatedConfigurationsPreserved'):
            assert receipt[flag] is True
        for flag in ('commandRetried', 'actuationAuthorized', 'serviceRetirementAuthorized', 'covSubscriptionsUsed', 'domainAdmission'):
            assert receipt[flag] is False
        encoded = json.dumps(receipt, sort_keys=True).encode()
        # Raw receipt was the private atomic writer's canonical JSON, no newline.
        assert hashlib.sha256(encoded).hexdigest() == item['rawSHA256']
        checks += 1
    assert value['nativePEBinaryUnchangedAcrossRun'] is True
    assert value['nativeBACnetCleanupQualified'] is True and value['mqttCleanupComponentQualified'] is True
    for flag in ('mqttLiveWireQualified', 'sharedBridgeCleanupQualified', 'restartedMqttOwnerQualified',
                 'allEngineQualification', 'domainAdmission', 'independentCertification'):
        assert value[flag] is False
    assert value['fullAcceptanceCasesRun'] == 0
    checks += 1
    return checks


if __name__ == '__main__':
    value = json.loads((ROOT / 'docs/handoffs/energy-infrastructure/scoped-producer-cleanup-evidence.json').read_text())
    print(json.dumps({'result': 'PASS', 'checks': verify(value),
                      'verification': 'BYTE_INTEGRITY_NOT_APPROVAL', 'usesPrivateRunPaths': False}))
