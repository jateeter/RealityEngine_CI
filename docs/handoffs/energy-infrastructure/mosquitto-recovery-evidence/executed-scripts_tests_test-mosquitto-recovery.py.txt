"""Persistence qualification must not signal foreign workloads or invent checkpoints."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1]/'test-energy-mosquitto-recovery.py'
spec = importlib.util.spec_from_file_location('recovery', path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class RecoveryGuards(unittest.TestCase):
    def test_foreign_broker_cannot_be_signalled(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = m.Fixture(Path(directory), Path(directory))
            response = subprocess.CompletedProcess([], 0, json.dumps([{'Config': {'Labels': {m.base.LABEL: 'foreign'}}}]), '')
            with patch.object(m.base, 'run', return_value=response), patch.object(fixture, 'command') as command:
                with self.assertRaisesRegex(ValueError, 'foreign'):
                    fixture.restart('forbidden')
                command.assert_not_called()

    def test_absent_checkpoint_cannot_be_counted_as_durable(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = m.Fixture(Path(directory), Path(directory))
            fixture.state = Path(directory)
            with patch.object(fixture, 'owned'), patch.object(fixture, 'command'), patch.object(fixture, 'check') as check, patch.object(m.time, 'monotonic', side_effect=[0, 11]):
                with self.assertRaises(TimeoutError):
                    fixture.checkpoint('unobserved')
                check.assert_not_called()

    def test_missing_identity_and_same_name_are_not_ownership(self):
        for info in ({}, {'Name': 'task-broker'}, {'Config': {'Labels': {}}}):
            with self.assertRaises(ValueError):
                m.require_owned(info, 'task')

    def test_existing_evidence_and_low_disk_refuse_before_docker(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            for candidate in (parent, parent/'new'):
                argv = [str(path), '--run-dir', str(candidate), '--machines', str(parent)]
                with patch.object(m.sys, 'argv', argv), patch.object(m.shutil, 'disk_usage', return_value=type('Disk', (), {'free': 3*2**30})()), patch.object(m.base.subprocess, 'run') as run, patch.object(m.base.subprocess, 'check_output') as output:
                    with self.assertRaises(SystemExit):
                        m.main()
                    run.assert_not_called()
                    output.assert_not_called()
            self.assertFalse((parent/'new').exists())


if __name__ == '__main__':
    unittest.main()
