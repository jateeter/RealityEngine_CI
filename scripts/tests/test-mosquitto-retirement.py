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
