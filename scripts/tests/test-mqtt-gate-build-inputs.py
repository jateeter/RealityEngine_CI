#!/usr/bin/env python3
"""Locked compiler/header staging regressions; no installation or Docker."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location('gate_inputs', Path(__file__).resolve().parents[1] / 'prepare-mqtt-gate-build-inputs.py')
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


class Inputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        self.data = b'public fixture package'
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.name = 'fixture-1-r0.apk'
        (self.cache / self.name).write_bytes(self.data)
        self.lock = {'files': {self.name: {'sha256': self.digest, 'bytes': len(self.data)}},
                     'sha256SumsFileSHA256': hashlib.sha256((self.digest + '  ' + self.name + '\n').encode()).hexdigest()}

    def test_exact_cache_is_staged_with_pinned_manifest(self):
        m.stage_apks(self.lock, self.root / 'out', self.cache)
        self.assertEqual((self.root / 'out' / self.name).read_bytes(), self.data)

    def test_tampered_cached_package_refused(self):
        (self.cache / self.name).write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            m.stage_apks(self.lock, self.root / 'out', self.cache)

    def test_manifest_mismatch_refused(self):
        self.lock['sha256SumsFileSHA256'] = '0' * 64
        with self.assertRaises(ValueError):
            m.stage_apks(self.lock, self.root / 'out', self.cache)

    def test_symlink_cache_refused(self):
        alias = self.cache / 'alias'
        alias.symlink_to(self.cache / self.name)
        with self.assertRaises(ValueError):
            m.checked_bytes(alias, self.digest)

    def test_unsafe_package_name_refused_before_read(self):
        self.lock['files'] = {'../fixture.apk': {'sha256': self.digest, 'bytes': 0}}
        with self.assertRaises(ValueError):
            m.stage_apks(self.lock, self.root / 'out', self.cache)

    def test_only_locked_headers_are_staged(self):
        (self.cache / 'source/include').mkdir(parents=True)
        (self.cache / 'source/include/api.h').write_bytes(self.data)
        (self.cache / 'source/include/unlisted.h').write_bytes(b'untrusted extra')
        (self.cache / 'cjson').mkdir()
        (self.cache / 'cjson/cJSON.h').write_bytes(self.data)
        lock = {'headerSHA256': {'api.h': self.digest}, 'cjsonHeaderSHA256': self.digest}
        m.stage_headers(lock, self.root / 'out', self.cache)
        self.assertFalse((self.root / 'out/source/include/unlisted.h').exists())
        self.assertEqual(len((self.root / 'out/SHA256SUMS').read_text().splitlines()), 2)

    def test_unsafe_header_path_refused(self):
        lock = {'headerSHA256': {'../../evil.h': self.digest}, 'cjsonHeaderSHA256': self.digest}
        with self.assertRaises(ValueError):
            m.stage_headers(lock, self.root / 'out', self.cache)


if __name__ == '__main__':
    unittest.main()
