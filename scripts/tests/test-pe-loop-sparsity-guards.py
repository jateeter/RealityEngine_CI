#!/usr/bin/env python3
"""Regression for a real reset collision: never replay a successful PE push."""
import contextlib
import gzip
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

SOURCE = Path(__file__).resolve().parents[1] / 'analysis' / 'observe-pe-loop-sparsity.py'
SPEC = importlib.util.spec_from_file_location('loop_sampler', SOURCE)
SAMPLER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SAMPLER)


class CollectorGuards(unittest.TestCase):
    def run_case(self, mode):
        calls = []
        stats_reads = 0
        def request(base, route, body=None, method=None):
            nonlocal stats_reads
            calls.append(route)
            if route == '/api/state':
                return {'auto': {'running': False}, 'perceptionDimension': 4,
                        'assembledVector': [0] * 4, 'sources': []}
            if route == '/api/triggers/status':
                return {'mode': 'dry-run'}
            if route == '/api/config':
                return {'frameStarter': 'off'}
            if route == '/api/machines':
                return {'machines': [{'name': 'fixture'}]}
            if route == '/api/engine/stats':
                stats_reads += 1
                return {'stats': {'dimension': 4,
                    'machineCount': 0 if mode == 'reset' and stats_reads > 1 else 1}}
            if route == '/api/engine/clock':
                return {'instance': 'fixture-instance', 'step': 0}
            if route in ('/api/klines/stats', '/api/engine/config'):
                return {}
            if route == '/api/push':
                return {'success': True, 'step': {'stepNumber': 1}}
            if route.startswith('/api/engine/steps/'):
                raise urllib.error.HTTPError(base + route, 408, 'pair unavailable', {}, None)
            self.fail('Unexpected request: ' + route)
        discovery = {'instances': [{'id': 'go-1', 're_url': 'https://re.invalid',
                                    'pe_url': 'https://pe.invalid'}]}
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'observations'
            args = ['collector', '--execute', '--instance-registry-url', 'https://discovery.invalid',
                    '--runtime', 'go-1', '--samples', '2', '--out', str(out)]
            with patch.object(SAMPLER, 'request', request), patch.object(SAMPLER.urllib.request, 'urlopen',
                    return_value=io.BytesIO(json.dumps(discovery).encode())), patch('sys.argv', args):
                with self.assertRaises((RuntimeError, urllib.error.HTTPError)):
                    SAMPLER.main()
            with gzip.open(out / 'pe-loop-push-journal.jsonl.gz', 'rt') as log:
                entries = [json.loads(line) for line in log]
            return calls, entries

    def test_reset_refuses_before_another_push(self):
        calls, entries = self.run_case('reset')
        self.assertNotIn('/api/push', calls)
        self.assertIn('Runtime changed', entries[0]['error'])

    def test_pair_failure_preserves_receipt_without_replay(self):
        calls, entries = self.run_case('missing-pair')
        self.assertEqual(calls.count('/api/push'), 1)
        self.assertTrue(entries[0]['pushResult']['success'])
        self.assertEqual(entries[0]['pushResult']['step']['stepNumber'], 1)
        self.assertTrue(entries[1]['pushNotReplayed'])


if __name__ == '__main__':
    unittest.main()
