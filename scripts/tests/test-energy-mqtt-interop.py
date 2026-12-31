#!/usr/bin/env python3
"""Pure semantic/state joins; actual network qualification is a separate lane."""
import base64
from copy import deepcopy
from datetime import datetime,timezone
from decimal import Decimal
from pathlib import Path
import struct
import sys
import unittest
ROOT=Path(__file__).resolve().parents[2];WORKSPACE=ROOT.parent
sys.path.insert(0,str(ROOT/'scripts/lib'));sys.path.insert(0,str(WORKSPACE/'RealityEngine_Machines/scripts/energy_v004'))
from energy_mqtt_interop import BacnetTelemetryWrapper,ChirpStackGatewaySession
from mqtt_telemetry import TelemetryProjector,TelemetryReceiver
from chirpstack_uplink import SyntheticChirpStackUplink
from coverage import inputs

class WrapperTests(unittest.TestCase):
    def setUp(self):
        self.manifest=inputs()[0];self.epochs={d['id']:'epoch-'+d['id'] for d in self.manifest['devices']}
        self.projector=TelemetryProjector(self.manifest,owner='fixture-owner',session='fixture-session',collector_epoch='fleet-epoch')
        self.wrapper=BacnetTelemetryWrapper(self.manifest,self.projector,device_epochs=self.epochs);self.sent=[]
        values={p['sourceId']:str((Decimal('0.5')-Decimal(p['bias']))/Decimal(p['scale'])) for d in self.manifest['devices'] for p in d['points']}
        normalized={k:'0.5' for k in values}
        self.snapshot={'sequence':1,'collectorEpoch':'fleet-epoch','receivedAtMs':1000,'readStartedMonotonic':9.8,'completedMonotonic':10.,'values':values,'normalizedValues':normalized,
            'deviceObservations':{},'quality':'GOOD_SYNTHETIC','clockBasis':'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME','synthetic':True}
        for d in self.manifest['devices']:
            self.snapshot['deviceObservations'][d['id']]={**deepcopy(self.snapshot),'collectorEpoch':self.epochs[d['id']],
                'values':{p['sourceId']:values[p['sourceId']] for p in d['points']},'normalizedValues':{p['sourceId']:'0.5' for p in d['points']}}
            self.snapshot['deviceObservations'][d['id']].pop('deviceObservations')
    def publish(self,topic,payload):
        self.sent.append((topic,deepcopy(payload)));return {'topic':topic,'packetId':len(self.sent),'reasonCode':0}
    def run_wrapper(self):return self.wrapper.publish(self.snapshot,self.publish,now_ms=1100,now_monotonic=10.1)
    def test_all_assets_roundtrip_and_no_authority(self):
        result=self.run_wrapper();receiver=TelemetryReceiver(self.manifest,owner='fixture-owner',session='fixture-session',collector_epoch='fleet-epoch')
        for topic,payload in self.sent:self.assertEqual(receiver.accept(topic,payload,now_ms=1100,retained=False),payload)
        self.assertEqual(len(self.sent),49);self.assertFalse(result['actuationAuthorized']);self.assertFalse(result['nativeDeliveryVerified']);self.assertFalse(result['durabilityVerified'])
    def test_earliest_member_receipt_limits_every_expiry(self):
        self.snapshot['deviceObservations'][self.manifest['devices'][0]['id']]['receivedAtMs']=900
        result=self.run_wrapper();self.assertEqual(result['expiresAtMs'],900+self.manifest['ttlMs']);self.assertTrue(all(p['receivedAtMs']==900 for _,p in self.sent))
    def test_member_identity_quality_and_value_faults_issue_no_publish(self):
        for field,value in [('collectorEpoch','foreign'),('quality','FAULT'),('synthetic',False),('receivedAtMs',6000),('completedMonotonic',11),('readStartedMonotonic',float('nan'))]:
            with self.subTest(field=field):
                self.setUp();self.snapshot['deviceObservations'][self.manifest['devices'][0]['id']][field]=value
                with self.assertRaises(ValueError):self.run_wrapper()
                self.assertEqual(self.sent,[])
        self.setUp();member=self.snapshot['deviceObservations'][self.manifest['devices'][0]['id']];member['values'][next(iter(member['values']))]='12345'
        with self.assertRaises(ValueError):self.run_wrapper()
        self.assertEqual(self.sent,[])
    def test_missing_member_or_command_field_refused(self):
        for field in ('member','command'):
            self.setUp()
            if field=='member':self.snapshot['deviceObservations'].pop(self.manifest['devices'][0]['id'])
            else:self.snapshot['command']='energize'
            with self.assertRaises(ValueError):self.run_wrapper()
            self.assertEqual(self.sent,[])
    def test_replay_no_extra_publish(self):
        self.run_wrapper();before=len(self.sent)
        with self.assertRaises(ValueError):self.run_wrapper()
        self.assertEqual(len(self.sent),before)
    def test_expiration_during_publication_enters_hold_before_new_write(self):
        from unittest.mock import patch
        with patch('energy_mqtt_interop.time.monotonic',side_effect=[0,6]):
            with self.assertRaisesRegex(ValueError,'expired'):self.run_wrapper()
        self.assertEqual(self.sent,[]);self.assertEqual(self.wrapper.phase,'HOLD')
    def test_partial_publish_enters_hold_and_never_replays(self):
        def partial(topic,payload):
            if len(self.sent)==2:raise ConnectionError('test broker unavailable')
            return self.publish(topic,payload)
        with self.assertRaises(ConnectionError):self.wrapper.publish(self.snapshot,partial,now_ms=1100,now_monotonic=10.1)
        self.assertEqual(self.wrapper.phase,'HOLD');self.assertEqual(self.wrapper.last_receipt['confirmedBrokerReceipts'],2)
        self.snapshot['sequence']=2
        with self.assertRaisesRegex(ValueError,'HOLD'):self.run_wrapper()
        self.assertEqual(len(self.sent),2)
    def test_failed_or_wrong_topic_puback_not_success(self):
        for receipt in [{'topic':'foreign','packetId':1,'reasonCode':0},{'packetId':1,'reasonCode':135}]:
            self.setUp()
            with self.assertRaises(ValueError):self.wrapper.publish(self.snapshot,lambda *_:receipt,now_ms=1100,now_monotonic=10.1)
            self.assertEqual(self.wrapper.phase,'HOLD')

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.gateway='0807060504030201';self.app='11111111-1111-4111-8111-111111111111';self.device='0102030405060708'
        self.reader=SyntheticChirpStackUplink(application_id=self.app,dev_eui=self.device,dev_addr='00112233',gateway_ids=[self.gateway],session_epoch='fixture-session',meter_epoch='fixture-meter')
        self.session=ChirpStackGatewaySession(self.reader,gateway_id=self.gateway,region_prefix='eu868',frequency_hz=868100000)
        self.frame=self.session.uplink(b'opaque-phy-not-a-MIC-proof',captured_at_ms=100000)
    def event(self,counter=1):
        return {'deduplicationId':'22222222-2222-4222-8222-222222222222','time':datetime.fromtimestamp(100.1,timezone.utc).isoformat().replace('+00:00','Z'),
            'deviceInfo':{'applicationId':self.app,'devEui':self.device},'devAddr':'00112233','fPort':10,'fCnt':counter,
            'data':base64.b64encode(struct.pack('>BiI',1,8277,12345)).decode(),
            'rxInfo':[{'gatewayId':self.gateway,'uplinkId':1,'rssi':-40,'snr':8.5}],'regionConfigId':'synthetic-only'}
    def accept(self,event=None,**kwargs):return self.session.application(self.reader.topic,event or self.event(),received_at_ms=100200,retained=False,**kwargs)
    def test_gateway_frame_and_correlated_application_values(self):
        self.assertEqual(self.frame['topic'],'eu868/gateway/'+self.gateway+'/event/up');self.assertEqual(self.frame['payload']['rxInfo']['uplinkId'],1)
        metrics=self.accept();self.assertEqual([(m['value'],m['unit']) for m in metrics],[('8.277','kW'),('12.345','kWh')]);self.assertEqual(metrics[0]['expiresAtMs'],105000)
        self.assertFalse(metrics[0]['lorawanMICVerified']);self.assertFalse(metrics[0]['physicalRadioQualified']);self.assertEqual(metrics[0]['controlAction'],'DENY')
    def test_unknown_gateway_or_uplink_refused_without_consuming_counter(self):
        for changes in [{'gatewayId':'ffffffffffffffff'},{'uplinkId':2}]:
            event=self.event();event['rxInfo'][0].update(changes)
            with self.assertRaises(ValueError):self.accept(event)
            self.assertEqual(self.reader.last_counter,-1)
        self.accept()
    def test_replay_retained_future_and_expiry_refused(self):
        self.accept()
        with self.assertRaises(ValueError):self.accept()
        self.setUp()
        for now,retained in [(105000,False),(99999,False),(100200,True)]:
            with self.assertRaises(ValueError):self.session.application(self.reader.topic,self.event(),received_at_ms=now,retained=retained)
        self.assertEqual(self.reader.last_counter,-1)
    def test_application_metric_cannot_hide_payload_or_session_errors(self):
        for change in [{'fPort':11},{'data':'bogus'},{'devAddr':'ffffffff'},{'joinServerContext':{'key':'not-accepted'}}]:
            event=self.event();event.update(change)
            with self.assertRaises(ValueError):self.accept(event)
        self.assertEqual(self.reader.last_counter,-1)
    def test_malformed_application_objects_preserve_pending_and_counter(self):
        for event in [None, [], 'invalid', {'rxInfo':[None]}, {'rxInfo':['invalid']}]:
            with self.assertRaises(ValueError):
                self.session.application(self.reader.topic,event,received_at_ms=100200,retained=False)
            self.assertEqual(self.reader.last_counter,-1)
            self.assertIn(1,self.session.pending)
        self.accept()
    def test_new_gateway_transaction_cannot_reuse_application_counter(self):
        self.accept()
        self.session.uplink(b'opaque-phy-not-a-MIC-proof',captured_at_ms=100100)
        event=self.event();event['rxInfo'][0]['uplinkId']=2
        with self.assertRaises(ValueError):self.accept(event)
        self.assertIn(2,self.session.pending)
        self.assertEqual(self.reader.last_counter,1)
    def test_pending_budget_is_bounded_not_auto_recovered(self):
        for _ in range(31):self.session.uplink(b'opaque-phy-not-a-MIC-proof',captured_at_ms=100000)
        with self.assertRaises(ValueError):self.session.uplink(b'opaque-phy-not-a-MIC-proof',captured_at_ms=100000)
    def test_no_device_crypto_or_downlink_claim(self):
        self.assertFalse(self.frame['lorawanMICVerified']);self.assertFalse(self.frame['actuationAuthorized'])
        with self.assertRaises(ValueError):self.session.uplink(b'tiny',captured_at_ms=100000)
        with self.assertRaises(ValueError):ChirpStackGatewaySession(self.reader,gateway_id='0000000000000000',region_prefix='eu868',frequency_hz=868100000)

if __name__=='__main__':unittest.main()
