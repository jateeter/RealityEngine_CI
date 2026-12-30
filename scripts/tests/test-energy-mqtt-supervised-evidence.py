"""A rehashed but incomplete or overclaimed corrected run must remain refused."""
import copy
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('supervised_proof',ROOT/'docs/handoffs/energy-infrastructure/mqtt-supervised-qualification-20261229/verify.py')
proof=importlib.util.module_from_spec(spec);spec.loader.exec_module(proof)

class CorrectedProof(unittest.TestCase):
    def test_full_indexed_packet_after_module_import(self):proof.main()

    def test_complete_observed_run(self):self.assertTrue(proof.corrected_run(proof.read('evidence.json')))

    def reject(self,target,mutate):
        read=proof.read
        def changed(name):
            value=copy.deepcopy(read(name))
            if name==target:mutate(value)
            return value
        with patch.object(proof,'read',side_effect=changed):
            with self.assertRaises(AssertionError):proof.corrected_run(read('evidence.json'))

    def test_missing_voter_is_not_qualified(self):
        self.reject('corrected-live-run/summary.json',lambda x:x.update(results=[r for r in x['results'] if r['runtime']!='go']))

    def test_duplicate_case_with_same_total_is_not_qualified(self):
        self.reject('corrected-live-run/summary.json',lambda x:x['results'].__setitem__(-1,x['results'][0]))

    def test_failed_run_cannot_be_relabelled(self):
        self.reject('corrected-live-run/summary.json',lambda x:x.update(qualified=False))

    def test_owner_attestation_cannot_become_verified_native_retirement(self):
        self.reject('corrected-live-run/cpp/subscription-retirement-receipt.json',lambda x:x.update(nativeSourceRetirementVerified=True))

    def test_unreleased_reservations_are_not_qualified(self):
        self.reject('corrected-live-run/retirement-db-readback.json',lambda x:x['cpp'].update(remainingBindingReservations=1))

    def test_execution_source_identity_is_required(self):
        self.reject('corrected-live-run/execution.json',lambda x:x['sourceSHA256'].update({'scripts/test-energy-mqtt-supervised.py':'f'*64}))

if __name__=='__main__':unittest.main()
