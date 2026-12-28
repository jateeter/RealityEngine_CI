"""A skipped or failed parity invocation must not qualify downstream CI."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/'verify-parity-execution.py'
spec = importlib.util.spec_from_file_location('parity_execution', SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class Execution(unittest.TestCase):
    def setUp(self):
        self.report = {'stats': {'expected': 1, 'unexpected': 0, 'skipped': 0, 'flaky': 0},
                       'suites': [{'suites': [{'specs': [{'tests': [
                           {'status': 'expected', 'expectedStatus': 'passed',
                            'results': [{'status': 'passed'}]}]}]}]}]}

    def test_required_energy_title_cannot_disappear(self):
        title = 'nested energy machine resolves to the same identity on every engine'
        with self.assertRaises(ValueError): guard.verify(self.report, [title])
        report = copy.deepcopy(self.report)
        report['suites'][0]['suites'][0]['specs'][0]['title'] = title
        self.assertEqual(guard.verify(report, [title])['executed'], 1)
        report['stats']['skipped'] = 1
        with self.assertRaises(ValueError): guard.verify(report, [title])

    def test_actual_pass(self):
        self.assertEqual(guard.verify(self.report)['executed'], 1)

    def test_zero_skip_failure_and_flake_refused(self):
        for patch in ({'expected': 0}, {'skipped': 1}, {'unexpected': 1}, {'flaky': 1}):
            with self.subTest(patch=patch):
                report = copy.deepcopy(self.report); report['stats'].update(patch)
                with self.assertRaises(ValueError): guard.verify(report)

    def test_stats_without_matching_records_refused(self):
        for suites in ([], [{'specs': []}]):
            report = copy.deepcopy(self.report); report['suites'] = suites
            with self.assertRaises(ValueError): guard.verify(report)

    def test_skipped_failed_interrupted_and_expected_failure_records_refused(self):
        for status in ('skipped', 'failed', 'interrupted', 'timedOut'):
            report = copy.deepcopy(self.report)
            report['suites'][0]['suites'][0]['specs'][0]['tests'][0]['results'][0]['status'] = status
            with self.subTest(status=status), self.assertRaises(ValueError): guard.verify(report)
        report = copy.deepcopy(self.report)
        report['suites'][0]['suites'][0]['specs'][0]['tests'][0]['expectedStatus'] = 'failed'
        with self.assertRaises(ValueError): guard.verify(report)

    def test_malformed_stats_refused(self):
        for value in (-1, True, '1', None):
            report = copy.deepcopy(self.report); report['stats']['expected'] = value
            with self.subTest(value=value), self.assertRaises(ValueError): guard.verify(report)

    def test_cli_missing_and_invalid_reports_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'report.json'
            for content in (None, '{', '{}', 'null'):
                if content is not None: path.write_text(content)
                result = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True)
                self.assertNotEqual(result.returncode, 0)

    def test_historical_zero_execution_regression(self):
        fixture = Path(__file__).with_name('fixtures')/'shared-core-skipped-parity.json'
        report = json.loads(fixture.read_text())
        self.assertEqual(report['stats']['skipped'], 1)
        with self.assertRaises(ValueError): guard.verify(report)
        result = subprocess.run([sys.executable, str(SCRIPT), str(fixture)], capture_output=True)
        self.assertEqual(result.returncode, 1)


class Workflow(unittest.TestCase):
    def test_missing_voter_or_ignored_gate_cannot_pass_topology_guard(self):
        root=SCRIPT.parents[1]
        text=(root/'.github/workflows/e2e-tests.yml').read_text()
        script=root/'scripts/tests/test-workflow-topology.sh'
        bash='/opt/homebrew/bin/bash' if Path('/opt/homebrew/bin/bash').is_file() else 'bash'
        changes=[
            ('--engines="$engine_spec"','--engines=cpp:2,scala:1,lsp:1'),
            ('      - name: Byte-equivalence parity across all voters\n',
             '      - name: Byte-equivalence parity across all voters\n        continue-on-error: true\n'),
            ('  multi-engine-and-parity-tests:\n', '  multi-engine-and-parity-tests:\n    continue-on-error: true\n'),
            ('repository: ${{ github.repository_owner }}/RealityEngine_Rust',
             'repository: ${{ github.repository_owner }}/Missing_Rust'),
            ('go-version-file: RealityEngine_GO/.go-version','go-version: latest'),
            ('python3 scripts/verify-parity-execution.py tri-runtime-results.json', 'true'),
        ]
        # Restrict mutations to the shared-core block; other jobs also checkout Rust.
        before,core=text.split('  multi-engine-and-parity-tests:',1)
        core='  multi-engine-and-parity-tests:'+core
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'workflow.yml'
            for old,new in changes:
                self.assertIn(old,core)
                path.write_text(before+core.replace(old,new,1))
                env=dict(os.environ,CI_WORKFLOW_TEST_PATH=str(path))
                with self.subTest(change=old):
                    result=subprocess.run([bash,str(script)],env=env,capture_output=True)
                    self.assertNotEqual(result.returncode,0)


if __name__ == '__main__':
    unittest.main()
