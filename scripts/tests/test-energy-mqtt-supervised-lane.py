"""A partial or skipped supervised-collection matrix is never qualification."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('supervised_lane',Path(__file__).resolve().parents[1]/'test-energy-mqtt-supervised.py')
lane=importlib.util.module_from_spec(spec);spec.loader.exec_module(lane)


class Matrix(unittest.TestCase):
    def setUp(self):self.rows=[{'runtime':v,'case':c,'result':'PASS'} for v in lane.VOTERS for c in lane.EXPECTED_CASES]

    def test_complete_only(self):self.assertTrue(lane.complete(self.rows))

    def test_missing_duplicate_or_foreign_voter_refused(self):
        for rows in ([],self.rows[:-1],self.rows+[self.rows[0]],[r for r in self.rows if r['runtime']!='go']):self.assertFalse(lane.complete(rows))
        rows=copy.deepcopy(self.rows);rows[0]['runtime']='other';self.assertFalse(lane.complete(rows))

    def test_failed_or_skipped_case_refused(self):
        for result in ('SKIP','FAIL'):
            rows=copy.deepcopy(self.rows);rows[0]['result']=result;self.assertFalse(lane.complete(rows))


if __name__=='__main__':unittest.main()
