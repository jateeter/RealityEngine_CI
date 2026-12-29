"""Wire boundaries cannot bypass topic/payload identity or complete voter proof."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('native_wire',ROOT/'test-energy-mqtt-native-shared.py')
lane=importlib.util.module_from_spec(spec);spec.loader.exec_module(lane)


class WireBoundaries(unittest.TestCase):
    def setUp(self):
        self.item={'topic':'re/energy/v004/owner/session/telemetry/source',
                   'payload':{'sequence':1,'normalizedValue':'0.5'}}

    def encoded(self,flag='0',topic=None,payload=None):
        return flag+' '+(topic or self.item['topic'])+' '+json.dumps(payload or self.item['payload'])

    def test_real_retain_metadata_preserved(self):
        for flag in ('0','1'):
            actual=lane.decode_delivery(self.encoded(flag),self.item)
            self.assertEqual(actual['payload'],self.item['payload'])
            self.assertIs(actual['retained'],flag=='1')

    def test_subscriber_topic_and_payload_must_match(self):
        for line in (self.encoded(topic='other/topic'),self.encoded(payload={'sequence':2}),
                     self.encoded('2'),self.encoded(payload={'sequence':True,'normalizedValue':'0.5'}),
                     '0 '+self.item['topic']+' {"sequence":NaN}'):
            with self.assertRaises(ValueError):lane.decode_delivery(line,self.item)

    def test_complete_wire_matrix_requires_all_voters_and_cases(self):
        good=[dict(runtime=v,case=c,result='PASS') for v in lane.VOTERS for c in lane.WIRE_CASES]
        self.assertTrue(lane.wire_complete(good))
        for rows in ([],good[:-1],good+[good[0]]):self.assertFalse(lane.wire_complete(rows))
        for change in ({'result':'SKIP'},{'result':'FAIL'},{'runtime':'foreign'},{'case':'unknown'}):
            rows=copy.deepcopy(good);rows[0].update(change);self.assertFalse(lane.wire_complete(rows))

    def test_direct_lane_preserves_checkpoint_and_nonretained_contract(self):
        captured={}
        class Receiver:
            def accept(self,*args,**kw):captured.update(args=args,kwargs=kw);return 'receipt'
        checkpoint=lambda _:None
        result=lane.shared.SharedLane.accept_observation(None,Receiver(),self.item,checkpoint)
        self.assertEqual(result,'receipt')
        self.assertEqual(captured['args'],(self.item['topic'],self.item['payload']))
        self.assertIs(captured['kwargs']['retained'],False)
        self.assertIs(captured['kwargs']['checkpoint'],checkpoint)

    def test_wire_failure_cannot_fall_back_to_direct_delivery(self):
        class Broker:
            def deliver(self,_):raise ConnectionError('broker unavailable')
        class Receiver:
            def accept(self,*_,**__):raise AssertionError('direct fallback')
        instance=lane.WireLane.__new__(lane.WireLane);instance.broker=Broker()
        with self.assertRaises(ConnectionError):instance.accept_observation(Receiver(),self.item)


if __name__=='__main__':unittest.main()
