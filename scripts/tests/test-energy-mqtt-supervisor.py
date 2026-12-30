"""Cooperative ownership, bounded MQTT frames and fail-closed supervision."""
import copy
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
import sqlite3
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
from energy_mqtt_subscription import SubscriptionLease, varint, decode_varint, text, packet, decode_publish, MQTTSubscriber, retire_subscription
from energy_mqtt_supervisor import Supervisor, load_telemetry
from energy_mqtt_receiver import digest


class Ownership(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.root.chmod(0o700)
        self.binding={'brokerId':'broker','broker':{'url':'mqtts://localhost:8883','peerSHA256':'a'*64},
            'clientId':'client','topics':['exact/topic'],'owner':'owner','state':'original',
            'nativeUrl':'https://localhost:5000','nativePeerSHA256':'b'*64,
            'nativeSources':[{'sourceId':'source','offset':0}]}

    def test_concurrent_same_binding_cannot_take_over(self):
        lease=SubscriptionLease(self.root,self.binding);self.addCleanup(lease.close)
        with self.assertRaises(BlockingIOError):SubscriptionLease(self.root,self.binding)

    def test_same_owner_reopen_requires_identical_binding(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close()
        reopened=SubscriptionLease(self.root,self.binding);reopened.close()
        changed=copy.deepcopy(self.binding);changed['state']='other-state'
        with self.assertRaisesRegex(ValueError,'reserved'):SubscriptionLease(self.root,changed)

    def test_native_cells_fenced_even_across_brokers_and_source_names(self):
        lease=SubscriptionLease(self.root,self.binding);self.addCleanup(lease.close)
        changed=copy.deepcopy(self.binding);changed.update(brokerId='other-broker',clientId='other-client',topics=['other/topic'])
        changed['nativeSources']=[{'sourceId':'other-source','offset':0}]
        with self.assertRaises(BlockingIOError):SubscriptionLease(self.root,changed)

    def test_disjoint_broker_and_native_scopes_can_coexist(self):
        lease=SubscriptionLease(self.root,self.binding);self.addCleanup(lease.close)
        other=copy.deepcopy(self.binding);other.update(clientId='other-client',topics=['other/topic'],nativeSources=[{'sourceId':'other','offset':1}])
        second=SubscriptionLease(self.root,other);second.close()

    def test_stale_reservation_cannot_be_taken_by_new_owner(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close()
        other=copy.deepcopy(self.binding);other['owner']='intruder'
        with self.assertRaisesRegex(ValueError,'reserved'):SubscriptionLease(self.root,other)

    def test_broker_identity_cannot_drift(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close()
        other=copy.deepcopy(self.binding);other['broker']['peerSHA256']='c'*64
        with self.assertRaisesRegex(ValueError,'Broker identity drift'):SubscriptionLease(self.root,other)

    def test_registry_symlink_refused(self):
        real=self.root/'real';real.mkdir(mode=0o700);link=self.root/'link';link.symlink_to(real)
        with self.assertRaises(ValueError):SubscriptionLease(link,self.binding)

    def retirement_policy(self,**changes):
        p=self.root/'retirement.json'
        body={'kind':'MQTT_SUBSCRIPTION_RETIREMENT_V1','owner':'owner','bindingSHA256':digest(self.binding),
            'authorizedBy':'fixture-owner','expiresAtMs':time.time_ns()//1000000+60000,
            'producerQuiesced':True,'sourcesRetired':True}
        body.update(changes);p.write_text(json.dumps(body));p.chmod(0o600);return p

    def test_retirement_refuses_live_owner_and_keeps_reservations(self):
        lease=SubscriptionLease(self.root,self.binding);self.addCleanup(lease.close)
        with self.assertRaises(BlockingIOError):retire_subscription(self.root,digest(self.binding),'owner',self.retirement_policy())
        self.assertFalse((self.root/'receipt.json').exists())

    def test_retirement_receipt_and_all_resources_commit_before_reuse(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close()
        receipt=retire_subscription(self.root,digest(self.binding),'owner',self.retirement_policy())
        self.assertEqual(len(receipt['resources']),4);self.assertFalse(receipt['nativeSourceRetirementVerified'])
        with closing(sqlite3.connect(self.root/'subscriptions.sqlite')) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM reservations').fetchone()[0],0)
            self.assertEqual(json.loads(db.execute('SELECT receipt FROM retirement_receipts').fetchone()[0]),receipt)
        with self.assertRaisesRegex(ValueError,'Retired'):SubscriptionLease(self.root,self.binding)
        changed=copy.deepcopy(self.binding);changed['state']='new-authorized-scope'
        next_lease=SubscriptionLease(self.root,changed);next_lease.close()
        with self.assertRaisesRegex(ValueError,'unique'):retire_subscription(self.root,digest(self.binding),'owner',self.retirement_policy())

    def test_retirement_requires_exact_unexpired_owner_policy_and_attestations(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close()
        for changes in ({'owner':'intruder'},{'bindingSHA256':'f'*64},{'expiresAtMs':0},{'producerQuiesced':False},{'sourcesRetired':False},{'authorizedBy':''}):
            with self.assertRaises(ValueError):retire_subscription(self.root,digest(self.binding),'owner',self.retirement_policy(**changes))
        reopened=SubscriptionLease(self.root,self.binding);reopened.close()

    def test_retirement_rolls_back_if_policy_changes_before_delete(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close();p=self.retirement_policy()
        from bacnet_topology import private_json
        calls=[]
        def drifting(path):
            body=private_json(path);calls.append(1)
            if len(calls)>=4:body['sourcesRetired']=False
            return body
        with patch('bacnet_topology.private_json',side_effect=drifting):
            with self.assertRaises(ValueError):retire_subscription(self.root,digest(self.binding),'owner',p)
        with closing(sqlite3.connect(self.root/'subscriptions.sqlite')) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM reservations').fetchone()[0],4)
            self.assertEqual(db.execute("SELECT count(*) FROM sqlite_master WHERE name='retirement_receipts'").fetchone()[0],0)

    def test_retirement_cli_returns_only_receipted_success(self):
        lease=SubscriptionLease(self.root,self.binding);lease.close();policy=self.retirement_policy()
        script=Path(__file__).resolve().parents[1]/'energy-mqtt-collector.py'
        args=[sys.executable,str(script),'retire-subscription','--ownership-store',str(self.root),
            '--binding',digest(self.binding),'--owner','owner','--retirement-policy',str(policy)]
        result=subprocess.run(args,capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        self.assertEqual(json.loads(result.stdout)['kind'],'MQTT_SUBSCRIPTION_RETIREMENT_RECEIPT_V1')
        repeat=subprocess.run(args,capture_output=True,text=True,timeout=10)
        self.assertEqual(repeat.returncode,2);self.assertFalse(json.loads(repeat.stdout)['ok'])


class Protocol(unittest.TestCase):
    def test_variable_integers_roundtrip_and_bounds(self):
        for value in (0,127,128,16384,268435455):self.assertEqual(decode_varint(varint(value)),(value,len(varint(value))))
        for value in (-1,268435456,True):
            with self.assertRaises(ValueError):varint(value)

    def test_overlong_and_noncanonical_integers_refused(self):
        for raw in (b'\x80',b'\x80\x00',b'\x80\x80\x80\x80\x00'):
            with self.assertRaises(ValueError):decode_varint(raw)

    def test_qos1_topic_retained_metadata_and_id(self):
        body=text('topic')+b'\x00\x07\x00'+b'{"sequence":1}'
        self.assertEqual(decode_publish(0x33,body,['topic']),('topic',{'sequence':1},True,7))
        self.assertEqual(decode_publish(0x3a,body,['topic'])[2],False)

    def test_unbound_alias_invalid_id_and_qos_refused(self):
        good=text('topic')+b'\x00\x07\x00'+b'{}'
        for header,body,topics in [(0x30,good,['topic']),(0x34,good,['topic']),(0x32,good,['foreign']),
            (0x32,text('topic')+b'\x00\x00\x00{}',['topic']),
            (0x32,text('topic')+b'\x00\x07\x01\x00{}',['topic'])]:
            with self.assertRaises(ValueError):decode_publish(header,body,topics)

    def test_fragmented_and_multiple_frames_are_preserved(self):
        left,right=socket.socketpair();self.addCleanup(left.close);self.addCleanup(right.close)
        client=MQTTSubscriber({});client.sock=left
        right.sendall(b'\xd0');right.sendall(b'\x00'+packet(0x40,b'\x00\x01\x00\x00'))
        self.assertEqual(client.next_packet(1),(0xd0,b''))
        self.assertEqual(client.next_packet(1),(0x40,b'\x00\x01\x00\x00'))

    def test_oversized_frame_rejected_before_payload_read(self):
        left,right=socket.socketpair();self.addCleanup(left.close);self.addCleanup(right.close)
        client=MQTTSubscriber({});client.sock=left;right.sendall(b'\x32'+varint(65537))
        with self.assertRaisesRegex(ValueError,'Oversize'):client.next_packet(1)


class Supervision(unittest.TestCase):
    def instance(self,fail=False):
        service=Supervisor.__new__(Supervisor);service.worker_stop=threading.Event();service.lock=threading.RLock()
        service.cfg={'maxMessages':2};service.last_receipt=None;service.phase='COLLECTING';service.error=None
        events=[];service.authorize=lambda:None;service.publish=lambda:events.append('status')
        service.hold=lambda reason:events.append('HOLD')
        class Client:
            def poll(self):return ('topic',{},False,7)
            def acknowledge(self,ident):events.append('PUBACK');service.worker_stop.set()
            def close(self):events.append('CLOSE')
        class Receiver:
            def inspect(self):return {'intents':[]}
            def accept(self,*args,**kw):
                events.append('COMMIT')
                if fail:raise ValueError('uncertain native delivery')
                return {'receipt':'durable'}
        service.client=Client();service.receiver=Receiver();return service,events

    def test_acknowledgement_follows_commit(self):
        service,events=self.instance();service.collect()
        self.assertLess(events.index('COMMIT'),events.index('PUBACK'))
        self.assertEqual(events[-1],'CLOSE')

    def test_uncertain_native_delivery_is_not_acknowledged(self):
        service,events=self.instance(True);service.collect()
        self.assertNotIn('PUBACK',events);self.assertIn('HOLD',events);self.assertIn('CLOSE',events)

    def test_observation_budget_is_fail_closed(self):
        service,events=self.instance();service.cfg['maxMessages']=0;service.collect()
        self.assertNotIn('COMMIT',events);self.assertNotIn('PUBACK',events);self.assertIn('HOLD',events)

    def test_resume_requires_operator_quiescence(self):
        service=Supervisor.__new__(Supervisor);service.lock=threading.RLock();service.pause=lambda:None;service.authorize=lambda:None
        with self.assertRaisesRegex(ValueError,'quiescence'):service.resume(False)

    def test_blocked_delivery_stop_is_observable_and_keeps_ownership(self):
        service=Supervisor.__new__(Supervisor);service.lock=threading.RLock();service.status_lock=threading.RLock()
        service.worker_stop=threading.Event();service.phase='COLLECTING';service.error=None
        service.cfg={'owner':'owner','mqtt':{'clientId':'client','topics':['topic']}}
        service.binding={};service.generation='generation';service.worker_generation=1
        service.last_receipt=None;service.mqtt_tls=None
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup);service.root=Path(temporary.name)
        events=[];service.client=SimpleNamespace(close=lambda:events.append('mqtt-close'))
        service.receiver=SimpleNamespace(hold=lambda:events.append('receiver-hold'),close=lambda:events.append('receiver-close'))
        service.lease=SimpleNamespace(close=lambda:events.append('lease-close'))
        entered=threading.Event();release=threading.Event()
        def blocked():
            with service.lock:entered.set();release.wait(3)
        service.worker=threading.Thread(target=blocked);service.worker.start();entered.wait(1)
        try:
            with patch('energy_mqtt_supervisor.DRAIN_TIMEOUT',.02):
                for action in (service.pause,service.close):
                    start=time.monotonic()
                    with self.assertRaisesRegex(ValueError,'did not drain'):action()
                    self.assertLess(time.monotonic()-start,.5)
                    status=service.status();self.assertFalse(status['ready']);self.assertTrue(status['workerAlive'])
                    self.assertEqual(status['phase'],'HOLD');self.assertEqual(status['error'],'WORKER_DID_NOT_DRAIN')
                    self.assertNotIn('lease-close',events);self.assertNotIn('receiver-close',events)
                    persisted=json.loads((service.root/'status.json').read_text())
                    self.assertEqual(persisted['phase'],'HOLD');self.assertFalse(persisted['ready'])
        finally:release.set();service.worker.join(1)
        service.close();self.assertIn('lease-close',events);self.assertEqual(service.status()['phase'],'STOPPED')


class Authorization(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name)
        self.service=Supervisor.__new__(Supervisor);s=self.service;s.config_path=root/'config';s.config_path.write_text('{}')
        s.config_sha=hashlib.sha256(s.config_path.read_bytes()).hexdigest()
        self.telemetry=root/'scripts/energy_v004/mqtt_telemetry.py';self.telemetry.parent.mkdir(parents=True);self.telemetry.write_text('class TelemetryReceiver: pass\n')
        s.binding={'mqttClientSHA256':'a'*64,'nativeClientSHA256':'b'*64,'telemetrySHA256':hashlib.sha256(self.telemetry.read_bytes()).hexdigest()}
        self.policy=root/'policy';self.expiry=time.time_ns()//1000000+60000
        self.policy.write_text(json.dumps({'kind':'MQTT_COLLECTOR_LOCAL_POLICY_V1','authorizedBy':'fixture-reviewer','expiresAtMs':self.expiry,'bindings':[digest(s.binding)]}));self.policy.chmod(0o600)
        s.policy_sha=hashlib.sha256(self.policy.read_bytes()).hexdigest()
        s.cfg={'machines':str(root),'policy':str(self.policy),'mqtt':{'cert':'mqtt'},'native':{'cert':'native'}}
        p=patch('energy_mqtt_supervisor.fingerprint',side_effect=lambda x:'a'*64 if x=='mqtt' else 'b'*64);p.start();self.addCleanup(p.stop)

    def test_exact_unexpired_local_grant(self):self.service.authorize()

    def test_telemetry_drift_denied_before_delivery(self):
        self.telemetry.write_text('class TelemetryReceiver: changed=True\n')
        with self.assertRaisesRegex(ValueError,'implementation drift'):self.service.authorize()

    def test_loader_executes_exact_bound_bytes_not_import_cache(self):
        with patch.dict(sys.modules,{'mqtt_telemetry':SimpleNamespace(TelemetryReceiver=object)}):
            cls=load_telemetry(self.service.cfg,self.service.binding)
            self.assertEqual(cls.__name__,'TelemetryReceiver');self.assertIsNot(cls,object)
        self.telemetry.write_text('raise RuntimeError(\"unreviewed\")')
        with self.assertRaisesRegex(ValueError,'implementation drift'):load_telemetry(self.service.cfg,self.service.binding)

    def test_expired_grant_refused(self):
        with patch('energy_mqtt_supervisor.time.time_ns',return_value=self.expiry*1000000):
            with self.assertRaisesRegex(ValueError,'not authorized'):self.service.authorize()

    def test_policy_drift_is_not_automatic_renewal(self):
        self.policy.write_text(self.policy.read_text()+' ')
        with self.assertRaisesRegex(ValueError,'policy drift'):self.service.authorize()

    def test_config_drift_is_not_implicit_rebinding(self):
        self.service.config_path.write_text('{"other":true}')
        with self.assertRaisesRegex(ValueError,'config drift'):self.service.authorize()

    def test_client_identity_substitution_refused(self):
        with patch('energy_mqtt_supervisor.fingerprint',return_value='c'*64):
            with self.assertRaisesRegex(ValueError,'identity drift'):self.service.authorize()


if __name__=='__main__':unittest.main()
