import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('mqtt', Path(__file__).parents[1] / 'verify-mqtt-parity.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class NumericConsensusTests(unittest.TestCase):
    """MQTT parity under the #1139 rule: agreement, or a failure annotated, never a pass."""

    def test_agreement_overrides_declarations(self):
        r = m.numeric_comparison({'a': 4, 'b': 4}, {'a': 3, 'b': 3}, ['a', 'b'])
        self.assertEqual((r['source'], r['passed']), ('instance-consensus', True))

    def test_disagreement_fails_even_when_each_matches_its_declaration(self):
        r = m.numeric_comparison({'a': 3, 'b': 4}, {'a': 3, 'b': 4}, ['a', 'b'])
        self.assertFalse(r['passed'])
        self.assertIn('declared mappings: a=3, b=4', r['failures'][0])
        self.assertIn('CI#1139', r['failures'][0])

    def test_missing_and_invalid_do_not_form_consensus(self):
        for values in ({'a': 3}, {'a': None, 'b': None}, {'a': True, 'b': True}):
            self.assertFalse(m.numeric_comparison(values, {}, ['a', 'b'])['passed'])

    def test_single_instance_has_nothing_to_agree(self):
        self.assertFalse(m.numeric_comparison({'a': 3}, {'a': 3}, ['a'])['passed'])


if __name__ == '__main__':
    unittest.main()
