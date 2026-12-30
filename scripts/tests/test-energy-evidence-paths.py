"""Publication normalization keeps raw evidence immutable and records both hashes."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from energy_evidence_paths import pack,portable_bytes

class EvidencePaths(unittest.TestCase):
    def test_relative_publication_preserves_raw_and_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir();workspace=root/'private-workspace'
            raw=json.dumps({'sourceRepo':str(workspace/'RealityEngine_CPP'),'external':'/home/example/keys'}).encode()
            (source/'summary.json').write_bytes(raw)
            (source/'evidence.json').write_text(json.dumps({'filesSHA256':{'summary.json':hashlib.sha256(raw).hexdigest()}}))
            receipt=pack(source,root/'public',workspace)
            self.assertEqual((source/'summary.json').read_bytes(),raw)
            public=(root/'public/summary.json').read_bytes();self.assertNotIn(str(workspace).encode(),public)
            self.assertEqual(json.loads(public)['sourceRepo'],'RealityEngine_CPP')
            self.assertEqual(receipt['files']['summary.json']['originalSHA256'],hashlib.sha256(raw).hexdigest())
            index=json.loads((root/'public/evidence.json').read_text())
            for name,want in index['filesSHA256'].items():self.assertEqual(hashlib.sha256((root/'public'/name).read_bytes()).hexdigest(),want)
            with self.assertRaises(ValueError):pack(source,root/'public',workspace)

    def test_snapshot_and_embedded_home_paths_are_normalized(self):
        self.assertEqual(portable_bytes(b"path='/home/example/project/file'",'/home/example/project'),b"path='file'")
        self.assertEqual(portable_bytes(b'"/home/other/private/file"','/tmp/workspace'),b'"host-home/private/file"')

    def test_source_nesting_and_symlink_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';source.mkdir();(source/'link').symlink_to('/etc/hosts')
            with self.assertRaises(ValueError):pack(source,source/'output',tmp)
            with self.assertRaises(ValueError):pack(source,Path(tmp)/'public',tmp)

if __name__=='__main__':unittest.main()
