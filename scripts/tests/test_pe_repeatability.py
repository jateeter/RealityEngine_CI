"""Ensure the repeatability comparison cannot hide dispatch payload drift."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('repeatability', Path(__file__).resolve().parents[1] / 'regression-pe-repeatability.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class DispatchComparison(unittest.TestCase):
    def record(self):
        return {'id': 'generated-a', 'clock': {'instance': 'a', 'lamport': 3},
                'createdAt': 1, 'updatedAt': 2, 'machineId': 'machine-a',
                'sequenceIds': ['ces-a'], 'ragStatusCode': 'RED',
                'envelope': {'envelopeId': 'envelope-a', 'correlationId': 'correlation-a',
                             'emittedAtMs': 1, 'source': {'endpoint': 'https://a:1'},
                             'ces': {'sequenceIds': ['ces-a'], 'provenance': ['event-a']},
                             'outputVector': {'values': [1, 0]},
                             'dispatch': {'agent': 'agent-a', 'action': 'act', 'processId': 'PROCESS-A'}}}

    def test_only_documented_participant_facts_are_abstracted(self):
        first = self.record()
        second = copy.deepcopy(first)
        second.update(id='generated-b', createdAt=10, updatedAt=11, machineId='machine-b', clock={'instance': 'b', 'lamport': 90})
        second['envelope'].update(envelopeId='envelope-b', correlationId='correlation-b', emittedAtMs=10)
        second['envelope']['source']['endpoint'] = 'https://b:2'
        self.assertEqual(gate.normalize_record(first, {'machine-a': 'Machine'}), gate.normalize_record(second, {'machine-b': 'Machine'}))

    def test_action_values_governance_and_event_identity_still_differ(self):
        first = gate.normalize_record(self.record(), {})
        for path, value in [(('ragStatusCode',), 'GREEN'),
                            (('envelope', 'outputVector', 'values'), [0, 1]),
                            (('envelope', 'dispatch', 'action'), 'different'),
                            (('envelope', 'ces', 'provenance'), ['event-b'])]:
            with self.subTest(path=path):
                second = copy.deepcopy(first)
                target = second
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = value
                self.assertNotEqual(gate.semantic_dispatch(first), gate.semantic_dispatch(second))

    def test_schema_variants_remain_distinct_in_full_wire_comparison(self):
        plural = self.record()
        singular = copy.deepcopy(plural)
        singular['envelope']['ces'] = {'sequenceId': 'ces-a', 'sequenceName': 'ces-a', 'outputIndex': 0, 'provenance': ['event-a']}
        singular['envelope']['dispatch'].pop('processId')
        self.assertNotEqual(gate.fingerprint(plural), gate.fingerprint(singular))
        self.assertEqual(gate.semantic_dispatch(plural), gate.semantic_dispatch(singular))

    def test_projection_cannot_hide_lost_sequence_attribution(self):
        record = self.record()
        record['sequenceIds'].append('ces-b')
        with self.assertRaisesRegex(AssertionError, 'sequence attribution'):
            gate.semantic_dispatch(record)


if __name__ == '__main__':
    unittest.main()
