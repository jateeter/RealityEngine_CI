#!/usr/bin/env python3
import importlib.util
from pathlib import Path
import unittest
p=Path(__file__).resolve().parents[1]/'test-energy-chirpstack-audit.py'
spec=importlib.util.spec_from_file_location('audit_fixture',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def field(i,value):return bytes([i*8+2,len(value)])+value
class Audit(unittest.TestCase):
    def test_service_method_fields(self):
        value=field(1,b'api.InternalService')+field(2,b'Settings')
        decoded=m.decode_request_log(value.decode('latin-1'))
        self.assertEqual((decoded['service'],decoded['method']),('api.InternalService','Settings'))
    def test_metadata_substring_is_not_a_method(self):
        with self.assertRaises(ValueError):m.decode_request_log((field(1,b'api.InternalService')+field(3,b'Settings')).decode('latin-1'))
    def test_duplicate_method_refused(self):
        with self.assertRaises(ValueError):m.decode_request_log((field(1,b'api.InternalService')+field(2,b'Settings')+field(2,b'Profile')).decode('latin-1'))
    def test_truncation_and_wire_type_refused(self):
        for value in (b'\x80',b'\x0a\x05a',b'\x08\x01'):
            with self.subTest(value=value),self.assertRaises(ValueError):m.decode_request_log(value.decode('latin-1'))
if __name__=='__main__':unittest.main()
