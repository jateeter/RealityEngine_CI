#!/usr/bin/env python3
"""Actual fork enrollment/SQLite/provider-close integration, simulated PE transport.

An explicit installed fork is required; no skipped tests or live wire claims.
"""
import argparse
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import uuid
from unittest.mock import patch

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--bacnet-repo', type=Path, required=True)
args = parser.parse_args()
fork = args.bacnet_repo.resolve() / 'integration/realityengine'
if not (fork / 'source_enrollment.py').is_file():
    parser.error('Original BACnet provider enrollment implementation required')
sys.path[:0] = [str(Path(__file__).resolve().parent / 'lib'), str(fork)]
from durable_plant import DurablePlant
from provisioning import SourceFleet
from source_enrollment import SourceEnrollment
from bacnet_provider_service import ProviderService
from scoped_source_cleanup import cleanup_bacnet_fleet

spec = importlib.util.spec_from_file_location('cleanup_fixture', Path(__file__).parent / 'tests/test-scoped-source-cleanup.py')
fixture = importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)


class EnrollmentIntegration(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        manifest = json.loads((fork / 'two-device-manifest.json').read_text())
        self.owner = str(uuid.uuid4())
        self.store = DurablePlant(self.root / 'model', manifest, self.owner, create=True)
        self.enrollment = SourceEnrollment(self.store, fixture.PIN, create=True)
        self.pe = fixture.PE();self.pe.rows['foreign']['region']['offset'] = 10000
        readers = {d['id']: None for d in manifest['devices']}
        self.fleet = SourceFleet(manifest, readers, self.pe, self.enrollment)
        self.fleet.provision()
        self.event = threading.Event();self.event.set()

    def storage(self):
        return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*.sqlite3')}

    def test_real_original_enrollment_and_source_fleet_retire_with_store_bytes_preserved(self):
        before = self.storage();entries = deepcopy(self.enrollment.entries())
        result = cleanup_bacnet_fleet(self.fleet, self.enrollment, self.pe, fixture.PIN, self.event, [])
        self.assertTrue(result['ownedSourcesAbsent']);self.assertGreater(len(result['ownedSourceIds']), 1)
        self.assertEqual(self.storage(), before);self.assertEqual(self.enrollment.entries(), entries)
        self.assertEqual(set(self.pe.rows), {'foreign'})

    def service(self):
        service = ProviderService.__new__(ProviderService)
        service.stop_event = threading.Event();service.threads = [];service.server = None
        service.fleet = self.fleet;service.enrollment = self.enrollment;service.pe = self.pe
        service.native = None;service.errors = [];service.cleanup_attempted = False
        service.cleanup_result = None;service.root = self.root
        return service

    def test_provider_close_persists_verified_receipt_and_does_not_retry(self):
        service = self.service();before = self.storage();service.close()
        receipt = json.loads((self.root / 'source-cleanup-receipt.json').read_text())
        self.assertEqual(receipt, service.cleanup_result);self.assertEqual(service.errors, [])
        self.assertTrue(receipt['ownedSourcesAbsent']);self.assertEqual(self.storage(), before)
        calls = len(self.pe.writes());service.close();self.assertEqual(len(self.pe.writes()), calls)

    def test_provider_failed_cleanup_records_unknown_without_success_receipt_or_retry(self):
        service = self.service();self.pe.retain_delete = True;service.close()
        self.assertIsNone(service.cleanup_result)
        self.assertIn('OWNED_SOURCE_RETIREMENT_UNCONFIRMED', service.errors)
        self.assertFalse((self.root / 'source-cleanup-receipt.json').exists())
        calls = len(self.pe.writes());service.close();self.assertEqual(len(self.pe.writes()), calls)

    def test_receipt_persistence_failure_does_not_advertise_success(self):
        service = self.service()
        with patch('bacnet_provider_service.atomic', side_effect=OSError('fixture write refused')):
            service.close()
        self.assertIsNone(service.cleanup_result)
        self.assertIn('OWNED_SOURCE_RETIREMENT_UNCONFIRMED', service.errors)
        self.assertFalse((self.root / 'source-cleanup-receipt.json').exists())


if __name__ == '__main__':unittest.main(argv=[sys.argv[0]])
