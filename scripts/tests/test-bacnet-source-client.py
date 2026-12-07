#!/usr/bin/env python3
"""Protocol parser rejection cases; actual SC/native/MCP loop is a separate run."""
from pathlib import Path
import ssl
import subprocess
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
from bacnet_source_client import rpm_reader, PEClient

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


if __name__ == '__main__': unittest.main()
