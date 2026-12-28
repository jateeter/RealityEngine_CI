"""A partial, duplicate or skipped shared-PE voter matrix cannot qualify."""
import copy
import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location('shared_lane',Path(__file__).resolve().parents[1]/'test-energy-shared-source.py')
lane=importlib.util.module_from_spec(spec);spec.loader.exec_module(lane)
class Matrix(unittest.TestCase):
    def setUp(self):self.rows=[{'runtime':r,'case':c,'result':'PASS'} for r in lane.VOTERS for c in lane.EXPECTED_CASES]
    def test_complete_matrix_only(self):
        self.assertTrue(lane.qualification_complete(self.rows))
        for rows in ([],self.rows[:-1],self.rows+[self.rows[0]]):self.assertFalse(lane.qualification_complete(rows))
    def test_missing_voter_or_failed_skipped_case_refused(self):
        for patch in ({'runtime':'ts'},{'case':'unknown'},{'result':'FAIL'},{'result':'SKIP'}):
            rows=copy.deepcopy(self.rows);rows[0].update(patch);self.assertFalse(lane.qualification_complete(rows))
    def test_unanimous_wrong_output_cannot_pass_declared_oracle(self):
        for runtime in lane.VOTERS:
            self.assertFalse(lane.push_matches_oracle({0:.5,50:.75},{63:0},.5,.75))
            self.assertFalse(lane.push_matches_oracle({0:0,50:.75},{63:1},0,.75))
            self.assertTrue(lane.push_matches_oracle({0:.5,50:.75},{63:1},.5,.75))
            self.assertTrue(lane.push_matches_oracle({0:0,50:.75},{},0,.75))
if __name__=='__main__':unittest.main()
