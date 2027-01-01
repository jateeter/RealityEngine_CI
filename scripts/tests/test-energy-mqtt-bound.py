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
        args=['runner','--profile','/profile','--material','/material','--run-dir','/new-run','--expected-profile-sha256','a'*64,'--approval-packet','/packet','--session-policy','/sessions','--session-plugin','/plugin','--broker-image','sha256:'+'e'*64]
        with patch.object(sys,'argv',args),patch.object(m,'verify_artifacts',return_value={'artifactsSHA256':{}}),patch.object(m,'verify_bound_inputs'),patch.object(m,'load_plan',return_value=({}, {}, None, {'planned':True})),patch.object(m,'execute') as execute,patch.object(m,'call') as docker:
            self.assertEqual(m.main(),0);execute.assert_not_called();docker.assert_not_called()
    def test_not_running_log_and_exited_container_never_ready(self):
        self.assertFalse(m.broker_ready({'State':{'Running':True}},'mosquitto version 2.0.22 not running'))
        self.assertFalse(m.broker_ready({'State':{'Running':False}},'mosquitto version 2.0.22 running'))
        self.assertTrue(m.broker_ready({'State':{'Running':True}},'1767139200: mosquitto version 2.0.22 running'))
    def test_artifact_drift_refused_without_docker_access(self):
        import hashlib
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'approval.json'
            hashes={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in m.ARTIFACTS}
            approved={'profileCanonicalSHA256':'a'*64,'artifactsSHA256':hashes};path.write_text(json.dumps(approved))
            with patch.object(m,'call') as docker:
                m.verify_artifacts(path,'a'*64)
                approved['artifactsSHA256'][m.ARTIFACTS[0]]='0'*64;path.write_text(json.dumps(approved))
                with self.assertRaisesRegex(ValueError,'hash differs'):m.verify_artifacts(path,'a'*64)
                docker.assert_not_called()
    def test_ca_and_crl_symlinks_refused_before_certificate_parser(self):
        profile_path=ROOT/'docs/handoffs/energy-infrastructure/production-mqtt-bindings-20261231/profile.BOUND.json'
        profile=json.loads(profile_path.read_text());expected=m.checklist(profile)['profileSHA256']
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);regular=root/'public';regular.write_text('not-a-certificate');alias=root/'alias';alias.symlink_to(regular)
            for field in ('ca','crl'):
                material={'ca':str(regular),'crl':str(regular)};material[field]=str(alias)
                path=root/'material.json';path.write_text(json.dumps(material))
                with patch.object(m,'inspect_certificates') as parser:
                    with self.assertRaisesRegex(ValueError,'regular'):m.load_plan(profile_path,path,expected)
                    parser.assert_not_called()
    def test_host_and_glibc_plugin_formats_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'plugin'
            for raw in [b'\xcf\xfa\xed\xfe'+b'\x00'*80,b'\x7fELF\x02\x01'+b'\x00'*10+b'\x03\x00\xb7\x00'+b'libc.so.6'+b'\x00'*80]:
                path.write_bytes(raw)
                with self.assertRaisesRegex(ValueError,'musl'):m.linux_plugin(path)
    def test_historical_packet_cannot_authorize_new_session_runner(self):
        path=ROOT/'docs/handoffs/energy-infrastructure/production-mqtt-bindings-20261231/run-approval.json'
        with patch.object(m,'call') as docker:
            with self.assertRaisesRegex(ValueError,'artifact set'):m.verify_artifacts(path,'807a26e5aedfc193d9d32175db955f934b5f61a6c46c34ab3118c547dc644089')
            docker.assert_not_called()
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
                with self.assertRaisesRegex(ValueError,'image absent'):m.execute({}, {}, None, {'image':'sha256:'+'e'*64,'sessionPluginSHA256':'a'*64},run,Path('/plugin.so'))
            result=json.loads((run/'summary.json').read_text())
            self.assertFalse(result['completed']);self.assertFalse(result['runtimeStarted']);self.assertTrue(result['cleanupVerified'])
            self.assertFalse(any('pull' in c or 'run' in c for c in calls))
    def test_bound_wire_sequence_keeps_primaries_live_and_cleans_owned_resources(self):
        import struct,time
        from energy_mqtt_subscription import text
        from energy_mqtt_sessions import make_policy
        profile=json.loads((ROOT/'docs/handoffs/energy-infrastructure/production-mqtt-bindings-20261231/profile.BOUND.json').read_text())
        topics=sorted(m.topic(profile['principals'][0],s) for s in profile['principals'][0]['sourceIds']);queue=[];acknowledged=[];active={};used=set();logs=[];connect_counts={}
        class Reader:
            def __init__(self,spec):self.spec=spec;self.tls={'version':'TLSv1.3','cipher':'TLS_AES_256_GCM_SHA384'};self.connected=False;self.report=None;self.sent=0
            def connect(self):
                ident=self.spec['clientId'];username=self.spec['username']
                if not ident.startswith(username+'.') or ident in active or ident in used:
                    logs.append(f'EI_SESSION_AUTH_DENIED cn={username} client={ident}')
                    raise m.MQTTConnectDenied({'clientId':ident,'reasonCode':135,'rawCONNACKBodyHex':'008700'})
                active[ident]=self;self.connected=True;connect_counts[ident]=connect_counts.get(ident,0)+1
            def close(self):
                if self.report:return self.report
                self.report={'mqttDisconnectSent':self.connected,'tlsCloseNotifyComplete':True,'errors':[]}
                if self.connected:active.pop(self.spec['clientId']);used.add(self.spec['clientId']);self.connected=False
                return self.report
            def next_packet(self,timeout):return queue.pop(0)
            def acknowledge(self,ident):
                if len(acknowledged)<49:self_test.assertEqual(len((run/'observations.jsonl').read_text().splitlines()),len(acknowledged)+1)
                else:self_test.assertEqual(len((run/'continuity.jsonl').read_text().splitlines()),len(acknowledged)-48)
                acknowledged.append(ident)
        class Writer(Reader):
            def publish_json(self,t,payload):
                self.sent+=1
                if 'collector' in self.spec['username'] or t not in topics:
                    logs.append(f"1700000000: Denied PUBLISH from {self.spec['clientId']} (d0, q1, r0, m{self.sent}, '{t}', ... (18 bytes))")
                    receipt={'topic':t,'packetId':self.sent,'reasonCode':135,'clientId':self.spec['clientId'],'rawPUBACKBodyHex':'00018700'}
                    self.close();raise m.MQTTPublicationDenied(receipt)
                queue.append((0x32,text(t)+struct.pack('!H',self.sent)+b'\x00'+json.dumps(payload).encode()))
                return {'topic':t,'packetId':self.sent,'reasonCode':0}
        def docker(args,check=True):
            if args[1]=='run' and args[-1]=='sha256sum /usr/lib/mosquitto/session-gate.so':
                return subprocess.CompletedProcess([],0,'a'*64+'  /usr/lib/mosquitto/session-gate.so\n','')
            if args[1:3]==['container','inspect'] or args[1]=='inspect':
                body=[{'Config':{'Labels':{m.LABEL:'mqtt-bound-fixture'}},'State':{'Running':True},'NetworkSettings':{'Ports':{'8883/tcp':[{'HostIp':'127.0.0.1','HostPort':'38883'}]}}}]
                return subprocess.CompletedProcess([],0,json.dumps(body),'')
            if args[1:3]==['network','inspect']:return subprocess.CompletedProcess([],0,json.dumps([{'Labels':{m.LABEL:'mqtt-bound-fixture'}}]),'')
            if args[1]=='logs':return subprocess.CompletedProcess([],0,'1700000000: mosquitto version 2.0.22 running\n'+'\n'.join(logs),'')
            return subprocess.CompletedProcess([],0,'','')
        with tempfile.TemporaryDirectory() as d:
            run=Path(d)/'wire';self_test=self;policy=make_policy(profile,expires_at=int(time.time())+600,operation_id='fixture-approval')
            material={'ca':'/ca','crl':'/crl','server':'/server','clients':{'producer':'/producer/cert.pem','collector':'/collector/cert.pem'}}
            with patch.object(m,'call',side_effect=docker),patch.object(m.secrets,'token_hex',return_value='fixture'),patch.object(m,'MQTTSubscriber',Reader),patch.object(m,'MQTTPublisher',Writer):
                result=m.execute(profile,material,Path('/server/key.pem'),{'topics':topics,'sessionPolicy':policy,'image':'sha256:'+'e'*64,'sessionPluginSHA256':'a'*64},run,Path('/gate.so'))
            self.assertTrue(result['completed']);self.assertTrue(result['cleanupVerified']);self.assertEqual(len(acknowledged),53)
            self.assertEqual(len(result['observations']),49);self.assertEqual(len(result['continuity']),4);self.assertEqual(len(result['negativeReceipts']),2);self.assertEqual(len(result['connectDenials']),3)
            self.assertTrue(all(n==1 for n in connect_counts.values()));self.assertEqual(active,{})
            self.assertIn('use_identity_as_username false',(run/'mosquitto.conf').read_text());self.assertIn('log_type debug',(run/'mosquitto.conf').read_text())
            self.assertIn('plugin /usr/lib/mosquitto/session-gate.so',(run/'mosquitto.conf').read_text())
            self.assertIn('log_type information',(run/'mosquitto.conf').read_text())

    def test_execution_requires_packet_hash_exact_directory_and_live_window(self):
        import hashlib
        from datetime import datetime
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'packet';run=Path(d)/'run'
            packet={'kind':'MQTT_SESSION_WIRE_EXECUTION_PACKET_V2','runDirectory':str(run),'maxDurationSeconds':300,'window':{'start':'2027-01-01T06:00:00Z','end':'2027-01-01T07:00:00Z'}}
            path.write_text(json.dumps(packet));digest=hashlib.sha256(path.read_bytes()).hexdigest()
            stamp=lambda s:datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
            self.assertEqual(m.execution_gate(packet,path,digest,run,now=stamp('2027-01-01T06:00:00Z')),300)
            for now in ('2027-01-01T05:59:59Z','2027-01-01T06:55:00Z','2027-01-01T07:00:00Z'):
                with self.assertRaisesRegex(ValueError,'window'):m.execution_gate(packet,path,digest,run,now=stamp(now))
            for bad in (None,'f'*64):
                with self.assertRaisesRegex(ValueError,'packet hash'):m.execution_gate(packet,path,bad,run,now=stamp('2027-01-01T06:00:00Z'))
            with self.assertRaisesRegex(ValueError,'directory'):m.execution_gate(packet,path,digest,Path(d)/'other',now=stamp('2027-01-01T06:00:00Z'))

    def test_image_binding_refuses_unapproved_or_mutable_image_before_material(self):
        for image in ('image:latest','sha256:'+'b'*64):
            with self.assertRaisesRegex(ValueError,'image ID'):
                m.verify_bound_inputs({'image':'sha256:'+'a'*64},'/missing','/missing','/missing',image)

    def test_packaged_plugin_hash_mismatch_never_loads_or_pulls(self):
        replies=[subprocess.CompletedProcess([],0,'',''),subprocess.CompletedProcess([],0,'b'*64+' /usr/lib/mosquitto/session-gate.so','')]
        with patch.object(m,'call',side_effect=replies) as call:
            with self.assertRaisesRegex(ValueError,'Packaged plugin'):m.verify_image_plugin('sha256:'+'e'*64,'a'*64,'owned')
            args=call.call_args_list[1].args[0]
            self.assertIn('--pull=never',args);self.assertIn('none',args);self.assertNotIn('--publish',args)
if __name__=='__main__':unittest.main()
