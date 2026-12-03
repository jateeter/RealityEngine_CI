from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location('lane',Path(__file__).resolve().parents[1]/'energy-acceptance.py');lane=importlib.util.module_from_spec(spec);spec.loader.exec_module(lane)

class AcceptanceBoundaryTests(unittest.TestCase):
    def fixture(self):
        rows=[{'caseId':f'AC{i:02d}','executionStatus':'EXECUTED_PASS_PENDING_REVIEW' if i==26 else 'BLOCKED_NOT_EXECUTED'} for i in range(1,44)]
        return {'cases':rows,'counts':{'EXECUTED_PASS_PENDING_REVIEW':1,'EXECUTED_FAIL':0,'BLOCKED_NOT_EXECUTED':42},'admissionVerified':False,'physicalCertification':False,'operatingControl':'DENY'}
    def test_candidate_pass_does_not_become_admission(self):
        out=lane.summarize(self.fixture());self.assertFalse(out['authenticAdmissionVerified']);self.assertEqual(out['passedPendingReviewCaseIds'],['AC26'])
    def test_coverage_counts_and_authority_cannot_be_forged(self):
        for mutate in [lambda d:d['cases'].pop(),lambda d:d['cases'].__setitem__(1,deepcopy(d['cases'][0])),lambda d:d['counts'].update(EXECUTED_PASS_PENDING_REVIEW=43),lambda d:d.update(admissionVerified=True),lambda d:d.update(operatingControl='ALLOW'),lambda d:d['cases'][0].update(executionStatus='PASS')]:
            data=self.fixture();mutate(data)
            with self.assertRaises(ValueError):lane.summarize(data)

if __name__=='__main__':unittest.main()
