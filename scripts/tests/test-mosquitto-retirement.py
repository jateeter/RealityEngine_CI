"""Retirement evidence never equates historical/base references with deployments."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import sys
import subprocess
from unittest.mock import patch

p=Path(__file__).resolve().parents[1]/'inventory-mosquitto-retirement.py'
spec=importlib.util.spec_from_file_location('retirement',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class RetirementTests(unittest.TestCase):
    def test_only_immutable_qualified_binding_is_accepted(self):
        good={'status':'QUALIFIED_PUBLISHED','version':'v0.0.4','image':'ghcr.io/jateeter/ei-mosquitto@sha256:'+'a'*64,'imageID':'sha256:'+'b'*64}
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'binding.json';path.write_text(json.dumps(good))
            self.assertEqual(m.binding(path),good)
            for bad in ({**good,'image':'ghcr.io/jateeter/ei-mosquitto:v0.0.4'},
                        {**good,'status':'PROPOSED'},{**good,'imageID':'unknown'}):
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):m.binding(path)

    def test_historical_and_build_inputs_are_preserved(self):
        self.assertEqual(m.reference_kind('docs/handoffs/report.json','image: old'), 'HISTORICAL_OR_DOCUMENTARY_PRESERVED')
        self.assertEqual(m.reference_kind('docker/energy-mosquitto/Dockerfile','FROM old'), 'BUILD_INPUT_PATCHED_BY_REVIEWED_RECIPE')
        self.assertEqual(m.reference_kind('compose.yml','image: old'), 'ACTIVE_REFERENCE_REQUIRES_REVIEW')

    def test_old_renamed_broker_is_detected_by_process(self):
        old={'imageReference':'renamed-service:old','imageID':'sha256:'+'a'*64,'status':'running','processNames':['/usr/sbin/mosquitto']}
        self.assertEqual(m.container_kind(old,{'imageID':'sha256:'+'b'*64}), 'UNQUALIFIED_RUNNING_BROKER')

    def test_approved_and_stopped_images_have_distinct_dispositions(self):
        old={'imageReference':'eclipse-mosquitto:old','imageID':'sha256:'+'a'*64,'status':'exited','processNames':[]}
        self.assertEqual(m.container_kind(old,{'imageID':'sha256:'+'b'*64}), 'OLD_OR_UNQUALIFIED_STOPPED_IMAGE_PRESERVED')
        self.assertEqual(m.container_kind({**old,'status':'running'},{'imageID':old['imageID']}), 'QUALIFIED_IMAGE')

    def test_unrelated_workloads_are_not_retirement_targets(self):
        foreign={'imageReference':'redis:7','imageID':'sha256:'+'a'*64,'status':'running','processNames':['redis-server']}
        self.assertEqual(m.container_kind(foreign,{'imageID':'sha256:'+'b'*64}), 'NOT_IDENTIFIED_AS_MOSQUITTO')

    def test_containerd_index_identity_is_qualified_only_when_exactly_pinned(self):
        approved={'imageID':'sha256:'+'b'*64,'image':'ghcr.io/jateeter/ei-mosquitto@sha256:'+'c'*64}
        container={'imageReference':approved['image'],'imageID':'sha256:'+'c'*64,
            'status':'running','processNames':['mosquitto']}
        self.assertEqual(m.container_kind(container,approved),'QUALIFIED_IMAGE')
        container['imageID']='sha256:'+'d'*64
        self.assertEqual(m.container_kind(container,approved),'UNQUALIFIED_RUNNING_BROKER')

    def test_docker_pid_column_preserves_renamed_broker_detection(self):
        def read(args,**kwargs):
            if args[1:3]==['context','ls']: out='desktop-linux\n'
            elif 'ps' in args: out='container-id\n'
            elif 'inspect' in args:
                out=json.dumps({'id':'container-id','name':'renamed','imageReference':'private:old',
                    'imageID':'sha256:'+'a'*64,'status':'running'})
            else:
                self.assertEqual(args[-2:],['-eo','pid,comm'])
                out='PID COMMAND\n123 /usr/sbin/mosquitto\n'
            return subprocess.CompletedProcess(args,0,out,'')
        with patch.object(m,'call',side_effect=read):
            result=m.deployments({'imageID':'sha256:'+'b'*64})
        self.assertEqual(result[0]['status'],'READ_COMPLETE')
        self.assertEqual(result[0]['containers'][0]['processNames'],['/usr/sbin/mosquitto'])
        self.assertEqual(result[0]['containers'][0]['classification'],'UNQUALIFIED_RUNNING_BROKER')

    def test_deferred_docker_inventory_never_reports_runtime_retirement_clear(self):
        good={'status':'QUALIFIED_PUBLISHED','version':'v0.0.4','image':'ghcr.io/jateeter/ei-mosquitto@sha256:'+'a'*64,'imageID':'sha256:'+'b'*64}
        with tempfile.TemporaryDirectory() as temp:
            pin=Path(temp)/'pin.json';pin.write_text(json.dumps(good));out=Path(temp)/'result.json'
            argv=[str(p),'--binding',str(pin),'--sources-only','--out',str(out)]
            def read(args,**kwargs):return subprocess.CompletedProcess(args,0 if args[0]=='ps' else 1,'','')
            with patch.object(sys,'argv',argv),patch.object(m,'call',side_effect=read),patch.object(m,'sources',return_value=[]),patch.object(m,'deployments') as docker:
                self.assertEqual(m.main(),0);docker.assert_not_called()
            result=json.loads(out.read_text())
            self.assertTrue(result['dockerInspectionDeferred'])
            self.assertFalse(result['observedScopesClear'])
            self.assertEqual(result['remoteOrUnregisteredFleetRetirement'],'OPEN_UNVERIFIED')

if __name__=='__main__':unittest.main()
