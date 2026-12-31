#!/usr/bin/env python3
"""Offline admission and cleanup guards; no Docker, PKI issuance or wire claims."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('bound_runner',ROOT/'scripts/run-energy-mqtt-bound.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class Guards(unittest.TestCase):
    def test_plan_is_default_and_cannot_start_docker(self):
        args=['runner','--profile','/profile','--material','/material','--run-dir','/new-run','--expected-profile-sha256','a'*64]
        with patch.object(sys,'argv',args),patch.object(m,'load_plan',return_value=({}, {}, None, {'planned':True})),patch.object(m,'execute') as execute,patch.object(m,'call') as docker:
            self.assertEqual(m.main(),0);execute.assert_not_called();docker.assert_not_called()
    def test_hash_drift_refused_before_material_or_docker(self):
        profile=ROOT/'docs/handoffs/energy-infrastructure/production-mqtt-bindings-20261231/profile.BOUND.json'
        with patch.object(m,'call') as docker:
            with self.assertRaisesRegex(ValueError,'hash differs'):m.load_plan(profile,Path('/does-not-exist'),'0'*64)
            docker.assert_not_called()
    def test_foreign_resource_not_removed_and_daemon_error_not_absence(self):
        foreign=subprocess.CompletedProcess([],0,json.dumps([{'Config':{'Labels':{m.LABEL:'foreign'}}}]),'')
        with patch.object(m,'call',return_value=foreign) as command:
            with self.assertRaisesRegex(ValueError,'foreign'):m.remove_owned('container','name','ours')
            self.assertEqual(command.call_count,1)
        for stderr,absent in [('Cannot connect to daemon',False),('Error: No such container: owned',True)]:
            with patch.object(m,'call',return_value=subprocess.CompletedProcess([],1,'',stderr)):
                if absent:m.remove_owned('container','owned','ours')
                else:
                    with self.assertRaisesRegex(ValueError,'absence'):m.remove_owned('container','owned','ours')
    def test_failure_before_start_still_records_cleanup_without_pulling(self):
        with tempfile.TemporaryDirectory() as d:
            run=Path(d)/'new-run';calls=[]
            def fail(args,check=True):
                calls.append(args)
                if args[1:3]==['image','inspect']:raise ValueError('Approved image absent')
                return subprocess.CompletedProcess([],1,'','Error: No such container: ours')
            with patch.object(m,'call',side_effect=fail):
                with self.assertRaisesRegex(ValueError,'image absent'):m.execute({}, {}, None, {},run)
            result=json.loads((run/'summary.json').read_text())
            self.assertFalse(result['completed']);self.assertFalse(result['runtimeStarted']);self.assertTrue(result['cleanupVerified'])
            self.assertFalse(any('pull' in c or 'run' in c for c in calls))
    def test_bound_wire_sequence_commits_49_before_ack_and_cleans_owned_resources(self):
        import struct
        from energy_mqtt_subscription import text
        profile=json.loads((ROOT/'docs/handoffs/energy-infrastructure/production-mqtt-bindings-20261231/profile.BOUND.json').read_text())
        topics=sorted(m.topic(profile['principals'][0],s) for s in profile['principals'][0]['sourceIds']);queue=[];acknowledged=[]
        class Reader:
            def __init__(self,spec):self.spec=spec;self.tls={'version':'TLSv1.3','cipher':'TLS_AES_256_GCM_SHA384'}
            def connect(self):pass
            def close(self):pass
            def next_packet(self,timeout):return queue.pop(0)
            def acknowledge(self,ident):
                self_test.assertEqual(len((run/'observations.jsonl').read_text().splitlines()),len(acknowledged)+1)
                acknowledged.append(ident)
        class Writer(Reader):
            def publish_json(self,t,payload):
                if self.spec['clientId'].endswith('collector') or t not in topics:raise ValueError('Broker denied publication (reason 135)')
                ident=len(acknowledged)+1;queue.append((0x32,text(t)+struct.pack('!H',ident)+b'\x00'+json.dumps(payload).encode()))
                return {'topic':t,'packetId':ident,'reasonCode':0}
        def docker(args,check=True):
            if args[1:3]==['container','inspect'] or (args[1]=='inspect'):
                body=[{'Config':{'Labels':{m.LABEL:'mqtt-bound-fixture'}},'NetworkSettings':{'Ports':{'8883/tcp':[{'HostIp':'127.0.0.1','HostPort':'38883'}]}}}]
                return subprocess.CompletedProcess([],0,json.dumps(body),'')
            if args[1:3]==['network','inspect']:return subprocess.CompletedProcess([],0,json.dumps([{'Labels':{m.LABEL:'mqtt-bound-fixture'}}]),'')
            return subprocess.CompletedProcess([],0,'mosquitto running','')
        with tempfile.TemporaryDirectory() as d:
            run=Path(d)/'wire';self_test=self
            material={'ca':'/ca','crl':'/crl','server':'/server','clients':{'producer':'/producer/cert.pem','collector':'/collector/cert.pem'}}
            with patch.object(m,'call',side_effect=docker),patch.object(m.secrets,'token_hex',return_value='fixture'),patch.object(m,'MQTTSubscriber',Reader),patch.object(m,'MQTTPublisher',Writer):
                result=m.execute(profile,material,Path('/server/key.pem'),{'topics':topics},run)
            self.assertTrue(result['completed']);self.assertTrue(result['cleanupVerified']);self.assertEqual(len(acknowledged),49)
            self.assertEqual(len(result['observations']),49)
if __name__=='__main__':unittest.main()
