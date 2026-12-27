"""Finding closure refuses altered, incomplete, unmatched or insufficient evidence."""
import importlib.util
from pathlib import Path
import shutil
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'reconcile-mosquitto-findings.py'
spec = importlib.util.spec_from_file_location('reconcile', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class ReconciliationTests(unittest.TestCase):
    def test_complete_frozen_evidence_closes_only_candidate_rows(self):
        record = module.reconcile()
        self.assertEqual((record['observations'], record['distinctCVEs'], record['distinctPackageCvePairs']), (72, 32, 56))
        self.assertEqual((record['closedObservations'], record['openObservations']), (72, 0))
        self.assertFalse(record['productionDeploymentRemediated'])
        self.assertTrue(record['remainingOpen'])
        self.assertTrue(all(not row['oldImageRetirementVerified'] for row in record['findings']))

    def test_tracked_ledger_is_reproducible(self):
        self.assertEqual(module.reconcile(), module.read(module.HOME / 'mosquitto-finding-dispositions.json'))

    def test_versions_below_missing_or_unsupported_never_close(self):
        finding = {'id': 'fixture', 'package': 'busybox', 'fixed': '1.37.0-r35'}
        for value in (None, '1.37.0-r34', '1.36.9-r100', '1.37.0_rc1-r35', '1:1.37.0-r35'):
            with self.subTest(version=value):
                row = module.assess(finding, {'busybox': value}, set())
                self.assertTrue(row['disposition'].startswith('OPEN_'))
        for fixed in (None, '', '1.37.0-r35, 1.36.0-r5'):
            self.assertTrue(module.assess({**finding, 'fixed': fixed}, {'busybox': '1.37.0-r35'}, set())['disposition'].startswith('OPEN_'))

    def test_exact_fixed_version_and_higher_numeric_versions(self):
        finding = {'id': 'fixture', 'package': 'libssl3', 'fixed': '3.5.9-r2'}
        for value in ('3.5.9-r2', '3.5.10-r0'):
            self.assertTrue(module.assess(finding, {'libssl3': value}, set())['disposition'].startswith('CLOSED_'))

    def test_current_scanner_detection_always_keeps_finding_open(self):
        finding = {'id': 'fixture', 'package': 'busybox', 'fixed': '1.37.0-r35'}
        row = module.assess(finding, {'busybox': '1.37.0-r35'}, {('busybox', 'fixture')})
        self.assertTrue(row['disposition'].startswith('OPEN_'))

    def test_historical_or_replacement_tampering_and_missing_evidence_refused(self):
        files = ['mosquitto-hosted-scan-findings.json', 'mosquitto-patched-review.json',
            'mosquitto-reconciliation-evidence/scan.json', 'mosquitto-reconciliation-evidence/apk-inventory.txt',
            'mosquitto-reconciliation-evidence/image-inspect.json', 'mosquitto-reconciliation-evidence/mqtt-summary.json']
        for name in files:
            with self.subTest(file=name), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / 'evidence'
                shutil.copytree(module.HOME, target)
                path = target / name
                path.write_bytes(path.read_bytes() + b'\n')
                with self.assertRaises(ValueError): module.reconcile(target)
                path.unlink()
                with self.assertRaises(FileNotFoundError): module.reconcile(target)

if __name__ == '__main__':
    unittest.main()
