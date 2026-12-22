import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('mqtt', Path(__file__).parents[1] / 'verify-mqtt-parity.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class NumericConsensusTests(unittest.TestCase):
    def test_agreement_overrides_registry(self):
        r = m.numeric_comparison({'a': 4, 'b': 4}, {'a': 3, 'b': 3}, ['a', 'b'])
        self.assertEqual((r['source'], r['passed']), ('instance-consensus', True))

    def test_disagreement_uses_each_registry_value(self):
        r = m.numeric_comparison({'a': 3, 'b': 4}, {'a': 3, 'b': 4}, ['a', 'b'])
        self.assertEqual((r['source'], r['passed']), ('registry', True))
        self.assertFalse(m.numeric_comparison({'a': 3, 'b': 4}, {'a': 3, 'b': 3}, ['a', 'b'])['passed'])

    def test_missing_and_invalid_do_not_form_consensus(self):
        for values in ({'a': 3}, {'a': None, 'b': None}, {'a': True, 'b': True}):
            self.assertEqual(m.numeric_comparison(values, {}, ['a', 'b'])['source'], 'registry')

    def test_single_instance_uses_registry(self):
        self.assertEqual(m.numeric_comparison({'a': 3}, {'a': 3}, ['a'])['source'], 'registry')

if __name__ == '__main__':
    unittest.main()
