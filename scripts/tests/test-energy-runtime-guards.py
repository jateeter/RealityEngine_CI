#!/usr/bin/env python3
"""Offline guards: no Docker calls or file mutation below approved disk floor."""
import importlib.util
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]


def load(name):
    path=ROOT/name;spec=importlib.util.spec_from_file_location(name.replace('-','_'),path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


class Guards(unittest.TestCase):
    def test_disk_floor_refuses_before_docker_or_writes(self):
        for name in ('test-energy-image-scan.py','test-energy-chirpstack-services.py','test-energy-chirpstack-native.py','test-energy-chirpstack-audit.py','test-energy-chirpstack-outbox.py','test-energy-chirpstack-governance.py','test-energy-operational-reconciliation.py','test-energy-chirpstack-publication.py','test-energy-mosquitto-recovery.py','test-energy-mqtt-receiver.py'):
            with self.subTest(script=name),tempfile.TemporaryDirectory() as temp:
                module=load(name);directory=Path(temp)/'new-run'
                argv=[name,'--run-dir',str(directory)]
                if name!='test-energy-image-scan.py':argv+=['--machines',temp]
                else:argv+=['--image','sha256:'+'a'*64]
                usage=type('Disk',(),{'free':3*2**30})()
                with patch.object(sys,'argv',argv),patch.object(module.shutil,'disk_usage',return_value=usage),patch.object(subprocess,'Popen') as process,patch.object(subprocess,'run') as run,patch.object(subprocess,'check_output') as output:
                    with self.assertRaises(SystemExit):module.main()
                    self.assertFalse(directory.exists());process.assert_not_called();run.assert_not_called();output.assert_not_called()

    def test_ram_retry_is_explicit_bounded_and_has_no_host_db_cache_mount(self):
        m=load('test-energy-image-scan.py');root=Path('/private/task-owned')
        default=m.scanner_command(root,'fixture')
        self.assertEqual(default[default.index('--memory')+1],'512m')
        selected=m.scanner_command(root,'fixture',True)
        self.assertEqual(selected[selected.index('--memory')+1],'3072m')
        self.assertTrue(any(x.startswith('/cache:') and 'size=2304m' in x for x in selected))
        self.assertFalse(any('dst=/cache' in x for x in selected))
        self.assertFalse(any('docker.sock' in x for x in selected))
        self.assertIn('--db-repository',selected)

    def test_nonempty_directory_refuses_without_overwrite(self):
        for name in ('test-energy-image-scan.py','test-energy-chirpstack-services.py','test-energy-chirpstack-native.py','test-energy-chirpstack-audit.py','test-energy-chirpstack-outbox.py','test-energy-chirpstack-governance.py','test-energy-operational-reconciliation.py','test-energy-chirpstack-publication.py','test-energy-mosquitto-recovery.py','test-energy-mqtt-receiver.py'):
            with self.subTest(script=name),tempfile.TemporaryDirectory() as temp:
                module=load(name);directory=Path(temp);marker=directory/'keep';marker.write_text('original')
                argv=[name,'--run-dir',temp]
                if name!='test-energy-image-scan.py':argv+=['--machines',temp]
                else:argv+=['--image','sha256:'+'a'*64]
                with patch.object(sys,'argv',argv),patch.object(subprocess,'run') as run:
                    with self.assertRaises(SystemExit):module.main()
                    self.assertEqual(marker.read_text(),'original');run.assert_not_called()


if __name__=='__main__':unittest.main()
