#!/usr/bin/env python3
"""Guard tests independent of Docker availability or installed MQTT clients."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

PATH=Path(__file__).resolve().parents[1]/'test-energy-mqtt-tls.py'
spec=importlib.util.spec_from_file_location('energy_mqtt_fixture',PATH)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class GuardTests(unittest.TestCase):
    def test_reused_evidence_is_refused_before_any_docker_or_write(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp);summary=directory/'summary.json';summary.write_text('preserved')
            with patch.object(sys,'argv',[str(PATH),'--run-dir',temp,'--machines',temp]), patch.object(module,'run') as run:
                with self.assertRaises(SystemExit) as error: module.main()
                self.assertEqual(error.exception.code,2)
                self.assertEqual(summary.read_text(),'preserved')
                run.assert_not_called()

    def test_arbitrary_nonempty_directory_is_refused_before_writes(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp);marker=directory/'unrelated.txt';marker.write_text('preserved')
            with patch.object(sys,'argv',[str(PATH),'--run-dir',temp,'--machines',temp]), patch.object(module,'run') as run:
                with self.assertRaises(SystemExit): module.main()
                self.assertEqual(sorted(p.name for p in directory.iterdir()),['unrelated.txt'])
                self.assertEqual(marker.read_text(),'preserved')
                run.assert_not_called()

    def test_foreign_container_label_refuses_removal(self):
        import subprocess,json
        with tempfile.TemporaryDirectory() as temp:
            f=module.Fixture(Path(temp),Path(temp));f.resources=['foreign']
            def fake(args,**kwargs):
                if args[:2]==['docker','logs']: return subprocess.CompletedProcess(args,0,'','')
                if args[:2]==['docker','inspect']:
                    return subprocess.CompletedProcess(args,0,json.dumps([{'Config':{'Labels':{module.LABEL:'different-owner'}}}]),'')
                self.fail('Mutating Docker command attempted: '+str(args))
            with patch.object(module,'run',side_effect=fake):
                with self.assertRaisesRegex(RuntimeError,'foreign container'): f.cleanup()

    def test_foreign_network_label_refuses_removal(self):
        import subprocess,json
        with tempfile.TemporaryDirectory() as temp:
            f=module.Fixture(Path(temp),Path(temp))
            def fake(args,**kwargs):
                if args[:2]==['docker','logs']: return subprocess.CompletedProcess(args,1,'','')
                if args[:3]==['docker','network','inspect']:
                    return subprocess.CompletedProcess(args,0,json.dumps([{'Labels':{module.LABEL:'different-owner'}}]),'')
                self.fail('Mutating Docker command attempted: '+str(args))
            with patch.object(module,'run',side_effect=fake):
                with self.assertRaisesRegex(RuntimeError,'foreign network'): f.cleanup()


if __name__=='__main__': unittest.main()
