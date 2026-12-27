"""Registry promotion refuses overwrite and treats only HTTP 404 as absence."""
import io
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

SCRIPT = Path(__file__).resolve().parents[2] / 'docker/ei-energy/promote.py'
DIGEST = 'sha256:' + 'a' * 64

class Response(io.BytesIO):
    def __init__(self, value=b'', digest=None):
        super().__init__(value)
        self.headers = {'Docker-Content-Digest': digest} if digest else {}

class PromotionTests(unittest.TestCase):
    def exercise(self, manifest, image=None):
        with tempfile.TemporaryDirectory() as temp:
            Path(temp, 'config.json').write_text(json.dumps({'auths': {'ghcr.io': {'auth': 'TEST_ONLY'}}}))
            argv = [str(SCRIPT), '--digest', DIGEST] + (['--image', image] if image else [])
            with patch.dict(os.environ, DOCKER_CONFIG=temp), patch.object(sys, 'argv', argv), \
                 patch('urllib.request.urlopen', side_effect=[Response(b'{"token":"TEST_ONLY"}'), manifest]), \
                 patch('subprocess.run') as mutate, patch('subprocess.check_output', return_value=DIGEST + '\n'):
                try:
                    with redirect_stdout(io.StringIO()):
                        runpy.run_path(str(SCRIPT), run_name='__main__')
                except Exception as error:
                    return error, mutate.call_args_list
                return None, mutate.call_args_list

    def test_existing_same_digest_is_idempotent(self):
        error, calls = self.exercise(Response(digest=DIGEST))
        self.assertIsNone(error)
        self.assertEqual(calls, [])

    def test_broker_publication_uses_separate_package(self):
        error, calls = self.exercise(urllib.error.HTTPError('https://fixture.invalid', 404, 'absent', {}, None), 'ghcr.io/jateeter/ei-mosquitto')
        self.assertIsNone(error)
        self.assertIn('ghcr.io/jateeter/ei-mosquitto:v0.0.4', calls[0].args[0])
        self.assertIn('ghcr.io/jateeter/ei-mosquitto@' + DIGEST, calls[0].args[0])

    def test_existing_different_digest_never_overwrites(self):
        error, calls = self.exercise(Response(digest='sha256:' + 'b' * 64))
        self.assertIsInstance(error, ValueError)
        self.assertEqual(calls, [])

    def test_only_manifest_404_allows_creation(self):
        error, calls = self.exercise(urllib.error.HTTPError('https://fixture.invalid', 404, 'absent', {}, None))
        self.assertIsNone(error)
        self.assertEqual(len(calls), 1)
        self.assertIn('create', calls[0].args[0])

    def test_missing_or_invalid_manifest_digest_never_mutates(self):
        for digest in (None, '', 'invalid'):
            with self.subTest(digest=digest):
                error, calls = self.exercise(Response(digest=digest))
                self.assertIsInstance(error, ValueError)
                self.assertEqual(calls, [])

    def test_auth_and_registry_outages_never_mutate(self):
        for code in (401, 403, 429, 500, 503):
            with self.subTest(code=code):
                error, calls = self.exercise(urllib.error.HTTPError('https://fixture.invalid', code, 'unavailable', {}, None))
                self.assertIsInstance(error, urllib.error.HTTPError)
                self.assertEqual(calls, [])

if __name__ == '__main__':
    unittest.main()
