#!/usr/bin/env python3
"""Protocol parser rejection cases; actual SC/native/MCP loop is a separate run."""
from pathlib import Path
import importlib.util
import ssl
import subprocess
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
from bacnet_source_client import rpm_reader, PEClient

spec = importlib.util.spec_from_file_location(
    'bacnet_workflow', Path(__file__).resolve().parents[1]/'test-bacnet-source-readback.py')
workflow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(workflow)

TEXT = '''analog-input #1
{
    present-value: -2.000000
    reliability: no-fault-detected
    out-of-service: FALSE
    units: kilowatts
}
'''


class ParserTests(unittest.TestCase):
    def parse(self, text, code=0):
        with patch('bacnet_source_client.subprocess.run', return_value=subprocess.CompletedProcess([], code, text, '')):
            return rpm_reader('/private/bacrpm', {'BACNET_DATALINK': 'bsc', 'BACNET_SC_SELFSIGNED_ENABLED': '0'}, '/private')(
                1, [{'objectType': 0, 'instance': 1}])

    def test_signed_value_and_quality(self):
        self.assertEqual(self.parse(TEXT)[1], {'value': '-2.000000', 'reliability': 'no-fault-detected',
                                              'outOfService': False, 'units': 'kilowatts'})

    def test_duplicate_point_and_property_refused(self):
        for raw in (TEXT+TEXT, TEXT.replace('units:', 'reliability:')):
            with self.subTest(raw=raw), self.assertRaises(ValueError): self.parse(raw)

    def test_unknown_extra_or_missing_fields_refused(self):
        for raw in (TEXT+'unexpected', TEXT.replace('    units: kilowatts\n', ''),
                    TEXT.replace('FALSE', 'maybe')):
            with self.subTest(raw=raw), self.assertRaises(ValueError): self.parse(raw)

    def test_command_failure_not_decoded_as_data(self):
        with self.assertRaises(ValueError): self.parse(TEXT, 1)

    def test_plain_datalink_or_certificate_bypass_refused(self):
        with self.assertRaises(ValueError): rpm_reader('/private/bacrpm', {'BACNET_DATALINK': 'bip'}, '/private')

    def test_pe_refuses_unpinned_or_non_tls13_context(self):
        ctx = ssl.create_default_context()
        with self.assertRaises(ValueError): PEClient('https://localhost:123', ctx, '0'*64)

    def test_workflow_requires_each_named_case_not_just_a_pass_count(self):
        cases = [{'case': name, 'result': 'PASS'} for name in workflow.EXPECTED_CASES]
        self.assertTrue(workflow.all_cases_passed(cases))
        duplicate = [*cases[:-1], cases[0]]
        self.assertFalse(workflow.all_cases_passed(duplicate))

    def test_missing_failed_or_reordered_workflow_cases_fail(self):
        cases = [{'case': name, 'result': 'PASS'} for name in workflow.EXPECTED_CASES]
        self.assertFalse(workflow.all_cases_passed(cases[:-1]))
        self.assertFalse(workflow.all_cases_passed(list(reversed(cases))))
        cases[-1] = {**cases[-1], 'result': 'FAIL'}
        self.assertFalse(workflow.all_cases_passed(cases))


if __name__ == '__main__': unittest.main()
