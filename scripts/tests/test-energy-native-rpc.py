#!/usr/bin/env python3
"""Reject malformed gRPC-web evidence and recognize header/trailer status forms."""
import importlib.util
from pathlib import Path
import unittest
p=Path(__file__).resolve().parents[1]/'test-energy-chirpstack-native.py'
spec=importlib.util.spec_from_file_location('native_fixture',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def frame(flag,data):return bytes([flag])+len(data).to_bytes(4,'big')+data
class RPC(unittest.TestCase):
    def test_data_and_trailer(self):
        body=frame(0,b'/auth/oidc/login')+frame(128,b'grpc-status:0\r\n')
        self.assertEqual(m.decode_rpc_response({'status':200,'headers':{},'bodyHex':body.hex()}),'http/1.1200grpc-status:0/auth/oidc/login')
    def test_header_denial(self):
        self.assertEqual(m.decode_rpc_response({'status':200,'headers':{'grpc-status':'16'},'bodyHex':''}),'http/1.1200grpc-status:16')
    def test_truncation_and_invalid_flags(self):
        for body in (b'\x00',b'\x00\x00\x00\x00\x05a',frame(1,b'a')):
            with self.subTest(body=body),self.assertRaises(ValueError):m.decode_rpc_response({'status':200,'headers':{'grpc-status':'0'},'bodyHex':body.hex()})
    def test_missing_or_ambiguous_status(self):
        for headers,body in (({},b''),({'grpc-status':'0'},frame(128,b'grpc-status:16\r\n'))):
            with self.assertRaises(ValueError):m.decode_rpc_response({'status':200,'headers':headers,'bodyHex':body.hex()})
if __name__=='__main__':unittest.main()
