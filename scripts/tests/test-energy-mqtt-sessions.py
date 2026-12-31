#!/usr/bin/env python3
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'scripts/lib'))
from energy_mqtt_sessions import make_policy,validate_policy,policy_text,binding,corroborate_denial
from energy_mqtt_subscription import connect_body,text
import struct
class Policies(unittest.TestCase):
    def setUp(self):
        self.clock=patch('energy_mqtt_sessions.time.time',return_value=1700000000);self.clock.start();self.addCleanup(self.clock.stop)
        self.profile=json.loads((ROOT/'docs/handoffs/energy-infrastructure/production-mqtt-bindings-20261231/profile.BOUND.json').read_text());self.policy=make_policy(self.profile,expires_at=1700000600,operation_id='fixture-approval')
    def test_exact_cn_leaf_primary_and_distinct_negative_scope(self):
        self.assertEqual(len(self.policy['records']),4)
        for p in self.profile['principals']:
            main=binding(self.policy,p,'primary');negative=binding(self.policy,p,'negative');self.assertEqual(main['username'],p['cn']);self.assertNotEqual(main['clientId'],negative['clientId'])
        self.assertEqual(len(policy_text(self.profile,self.policy).splitlines()),5)
    def test_foreign_client_leaf_and_operation_injection_refused(self):
        for change in [{'clientId':'other.primary'},{'leafSHA256':'b'*64},{'cn':'other'},{'operationId':'bad\nline'},{'purpose':'admin'}]:
            value=copy.deepcopy(self.policy);value['records'][0].update(change)
            with self.assertRaises(ValueError):validate_policy(self.profile,value)
    def test_duplicate_or_missing_grants_refused(self):
        for rows in [self.policy['records'][:-1],self.policy['records'][:3]+[self.policy['records'][0]]]:
            value=dict(self.policy,records=rows)
            with self.assertRaises(ValueError):validate_policy(self.profile,value)
    def test_recovery_is_explicit_exact_successor_proposal(self):
        next_policy=make_policy(self.profile,expires_at=1700000600,operation_id='fixture-recovery',generation=2,previous_generation=1)
        self.assertTrue(all(r['generation']==2 and r['previousGeneration']==1 for r in next_policy['records']))
        with self.assertRaises(ValueError):make_policy(self.profile,expires_at=1700000600,operation_id='bad',generation=3,previous_generation=1)
    def test_expiry_and_profile_binding_refused(self):
        for change in [{'expiresAtUnixSeconds':1700000000},{'expiresAtUnixSeconds':1700086401},{'namespace':'other'},{'profileCanonicalSHA256':'0'*64}]:
            with self.assertRaises(ValueError):validate_policy(self.profile,dict(self.policy,**change))
    def test_connect_username_is_explicit_but_legacy_bytes_unchanged(self):
        spec={'keepAlive':60,'clientId':'bound.primary'}
        self.assertEqual(connect_body(spec),text('MQTT')+bytes([5,2])+struct.pack('!H',60)+b'\x00'+text('bound.primary'))
        self.assertEqual(connect_body(dict(spec,username='bound-cn'))[7],0x82)
        self.assertTrue(connect_body(dict(spec,username='bound-cn')).endswith(text('bound-cn')))
        with self.assertRaises(ValueError):connect_body(dict(spec,username='x\nforged'))
    def test_exact_client_and_broker_denial_join(self):
        receipt={'clientId':'collector.negative','topic':'exact/topic','packetId':1,'reasonCode':135,'rawPUBACKBodyHex':'00018700'}
        line="1700000000: Denied PUBLISH from collector.negative (d0, q1, r0, m1, 'exact/topic', ... (18 bytes))"
        result=corroborate_denial(receipt,line);self.assertEqual(result['brokerLogLine'],line)
        for log in ['',line.replace('collector.negative','other'),line.replace('m1,','m2,'),line.replace('exact/topic','foreign'),line+'\n'+line]:
            with self.assertRaises(ValueError):corroborate_denial(receipt,log)
    def test_generic_failure_never_counts_as_denial(self):
        with self.assertRaises(ValueError):corroborate_denial({'reasonCode':0},'Denied')
if __name__=='__main__':unittest.main()
