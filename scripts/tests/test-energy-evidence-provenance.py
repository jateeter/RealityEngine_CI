#!/usr/bin/env python3
"""Historical evidence must survive current-code evolution and reject altered history."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import energy_evidence_provenance as provenance
ROOT=Path(__file__).resolve().parents[2]
PACKET='docs/handoffs/energy-infrastructure/mqtt-v004-chirpstack-evidence.json'

class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.manifest=json.loads((ROOT/provenance.MANIFEST).read_text())
        files={provenance.MANIFEST}
        for path,entry in self.manifest['packets'].items():
            files.add(path)
            for source in entry['sources']:files.update([source['archivePath'],source['sourcePath']])
        for name in files:
            target=self.root/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,target)
    def save_manifest(self):
        (self.root/provenance.MANIFEST).write_text(json.dumps(self.manifest))
    def test_actual_archives_verify_without_runtime_promotion(self):
        for packet in self.manifest['packets']:
            result=provenance.verify_packet_sources(self.root,packet)
            self.assertFalse(result['runtimeReexecuted']);self.assertFalse(result['currentCompatibilityInferred'])
    def test_current_runner_change_is_not_historical_failure_or_new_pass(self):
        path=self.root/'scripts/test-energy-mqtt-tls.py';path.write_text('raise RuntimeError("must never execute this historical check")')
        result=provenance.verify_packet_sources(self.root,PACKET)
        self.assertFalse(next(s for s in result['sources'] if s['role']=='baseHarness')['currentRunnerMatchesHistorical'])
        self.assertFalse(result['runtimeReexecuted'])
    def test_removed_current_runner_does_not_erase_history(self):
        (self.root/'scripts/test-energy-mqtt-tls.py').unlink()
        result=provenance.verify_packet_sources(self.root,PACKET)
        self.assertFalse(next(s for s in result['sources'] if s['role']=='baseHarness')['currentRunnerPresent'])
    def test_archive_tampering_refused(self):
        source=self.manifest['packets'][PACKET]['sources'][0];(self.root/source['archivePath']).write_text('changed')
        with self.assertRaisesRegex(ValueError,'source bytes'):provenance.verify_packet_sources(self.root,PACKET)
    def test_packet_tampering_refused(self):
        path=self.root/PACKET;value=json.loads(path.read_text());value['sourceSHA256']='0'*64;path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'packet bytes'):provenance.verify_packet_sources(self.root,PACKET)
    def test_missing_base_binding_refused(self):
        self.manifest['packets'][PACKET]['sources'].pop();self.save_manifest()
        with self.assertRaisesRegex(ValueError,'exactly one'):provenance.verify_packet_sources(self.root,PACKET)
    def test_wrong_git_blob_refused(self):
        self.manifest['packets'][PACKET]['sources'][0]['gitBlobOID']='0'*40;self.save_manifest()
        with self.assertRaisesRegex(ValueError,'Git blob'):provenance.verify_packet_sources(self.root,PACKET)
    def test_archive_path_escape_refused(self):
        self.manifest['packets'][PACKET]['sources'][0]['archivePath']='../outside';self.save_manifest()
        with self.assertRaises(ValueError):provenance.verify_packet_sources(self.root,PACKET)
    def test_relabelled_current_source_is_not_old_execution(self):
        source=self.manifest['packets'][PACKET]['sources'][1];source['sourceSHA256']=hashlib.sha256((self.root/source['sourcePath']).read_bytes()).hexdigest();self.save_manifest()
        with self.assertRaisesRegex(ValueError,'disagrees'):provenance.verify_packet_sources(self.root,PACKET)

if __name__=='__main__':unittest.main()
