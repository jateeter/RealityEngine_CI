"""Wire boundaries cannot bypass topic/payload identity or complete voter proof."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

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

    def test_profile_parent_exists_before_reexec_and_paths_are_absolute(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'new-run'
            argv=['qualifier','--output',os.path.relpath(output),'--machines',tmp]
            for voter in lane.VOTERS:argv+=['--'+voter,tmp]
            def stop_before_runtime(script,cert):
                self.assertTrue(Path(cert).is_absolute())
                self.assertTrue(Path(cert).parent.is_dir())
                raise SystemExit(73)
            with patch.object(sys,'argv',argv),patch.dict(os.environ,{'RE_FREE_PORTS':'true','RE_TLS_SERVER_CONF':''}),patch.object(lane,'ensure_profile',side_effect=stop_before_runtime):
                with self.assertRaises(SystemExit) as exc:lane.main()
                self.assertEqual(exc.exception.code,73)

    def test_exact_image_identity_supports_classic_and_containerd_not_other_images(self):
        binding=json.loads((ROOT.parent/'config/energy-mosquitto-image.json').read_text())
        info={'Id':binding['imageID'],'RepoDigests':[binding['image']], 'Architecture':'arm64','Os':'linux',
              'Config':{'Labels':{'org.opencontainers.image.revision':binding['sourceRevision']}}}
        self.assertTrue(lane.qualified_image(info,binding))
        info['Id']=binding['image'].split('@')[1]
        self.assertTrue(lane.qualified_image(info,binding))
        for change in ({'Id':'sha256:'+'0'*64},{'RepoDigests':[]},{'Architecture':'amd64'},{'Os':'other'},
                       {'Config':{'Labels':{'org.opencontainers.image.revision':'other'}}}):
            wrong=copy.deepcopy(info);wrong.update(change);self.assertFalse(lane.qualified_image(wrong,binding))

    def test_hostname_failure_may_be_reported_on_either_stream(self):
        for stdout,stderr in [('certificate verify failed','Error: Protocol error'),('', 'hostname mismatch')]:
            self.assertTrue(lane.hostname_refused(SimpleNamespace(returncode=14,stdout=stdout,stderr=stderr)))
        for code,text in [(0,'hostname mismatch'),(1,'connection refused')]:
            self.assertFalse(lane.hostname_refused(SimpleNamespace(returncode=code,stdout=text,stderr='')))


if __name__=='__main__':unittest.main()
