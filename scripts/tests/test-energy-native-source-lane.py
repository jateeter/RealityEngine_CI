"""A partial, skipped or duplicated native matrix must never qualify."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('native_lane', Path(__file__).resolve().parents[1]/'test-energy-native-source.py')
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)


class Qualification(unittest.TestCase):
    def setUp(self):
        self.rows = [{'runtime': r, 'case': c, 'result': 'PASS'}
                     for r in lane.VOTERS for c in lane.EXPECTED_CASES]

    def test_complete_only(self):
        self.assertTrue(lane.qualification_complete(self.rows))
        self.assertFalse(lane.qualification_complete([]))
        self.assertFalse(lane.qualification_complete(self.rows[:-1]))
        self.assertFalse(lane.qualification_complete(self.rows+[self.rows[0]]))

    def test_skipped_failed_and_unknown_voter_refused(self):
        for replacement in ({'result': 'SKIP'}, {'result': 'FAIL'}, {'runtime': 'ts'}, {'case': 'invented'}):
            rows = copy.deepcopy(self.rows)
            rows[0].update(replacement)
            self.assertFalse(lane.qualification_complete(rows))


if __name__ == '__main__':
    unittest.main()
