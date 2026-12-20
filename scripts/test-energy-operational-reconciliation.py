#!/usr/bin/env python3
"""Bounded operational bridge qualification; no live approval or deployment."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parent


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem.replace('-', '_'), path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run-dir', type=Path, required=True); p.add_argument('--machines', type=Path, required=True)
    args = p.parse_args()
    if args.run_dir.exists() or args.run_dir.is_symlink(): p.error('Fresh nonexistent directory required')
    parent = args.run_dir.resolve()
    while not parent.exists(): parent = parent.parent
    if shutil.disk_usage(parent).free < 4 * 2**30: p.error('Approved disk floor not met')
    args.run_dir.mkdir(mode=0o700)
    os.environ['EI_OPERATIONAL_MACHINES'] = str(args.machines.resolve(strict=True))
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'; sys.dont_write_bytecode = True
    cli = load(ROOT / 'energy-operational-reconciliation.py')
    backend = cli.backend_lock(args.machines)
    suite = unittest.TestSuite()
    for name in ('test-energy-operational-identity.py', 'test-energy-operational-reconciliation.py'):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(load(ROOT / 'tests' / name)))
    records = []
    class Result(unittest.TextTestResult):
        def addSuccess(self, test): super().addSuccess(test); records.append({'name': test.id(), 'result': 'PASS'})
        def addFailure(self, test, err): super().addFailure(test, err); records.append({'name': test.id(), 'result': 'FAIL'})
        def addError(self, test, err): super().addError(test, err); records.append({'name': test.id(), 'result': 'ERROR'})
        def addSkip(self, test, reason): super().addSkip(test, reason); records.append({'name': test.id(), 'result': 'SKIP', 'reason': reason})
    stream = io.StringIO(); at = time.monotonic()
    result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=Result).run(suite)
    unchanged = cli.backend_lock(args.machines) == backend
    def version(command): return subprocess.check_output(command, text=True, timeout=10).strip()
    summary = {'kind': 'V004_OPERATIONAL_RECONCILIATION_BRIDGE_QUALIFICATION',
        'result': 'PASS' if result.wasSuccessful() and not result.skipped and unchanged else 'FAIL',
        'testsRun': result.testsRun, 'results': records, 'durationSeconds': round(time.monotonic() - at, 3),
        'machinesCommit': version(['git', '-C', str(args.machines), 'rev-parse', 'HEAD']),
        'backendSourceLockSHA256': hashlib.sha256(cli.op.canonical(backend)).hexdigest(),
        'machinesSourceUnchanged': unchanged,
        'dependencyLockSHA256': hashlib.sha256((args.machines / 'package-lock.json').read_bytes()).hexdigest(),
        'nodeVersion': version(['node', '--version']), 'opensslVersion': version(['openssl', 'version']),
        'pythonVersion': sys.version.split()[0], 'pythonTLSVersion': ssl.OPENSSL_VERSION,
        'sourceSHA256': {str(path.relative_to(ROOT.parent)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [Path(__file__), ROOT / 'lib/energy_operational_reconciliation.py', ROOT / 'lib/energy_operational_publication.py', ROOT / 'energy-operational-reconciliation.py',
                ROOT / 'tests/test-energy-operational-identity.py', ROOT / 'tests/test-energy-operational-reconciliation.py']},
        'evidenceBoundary': 'Real TLS1.3/mTLS loopback transport, original SQLite/process/revocation/plant reconstruction; synthetic GitHub REST reviews and native Source event history. No live approval, native ChirpStack API lookup or deployed production retirement claimed.',
        'liveGitHubApproval': False, 'productionDeploymentBound': False, 'domainAdmission': False,
        'V003Reopened': False, 'mosquittoFindingsDisposition': 'OPEN_UNCHANGED'}
    (args.run_dir / 'tests.log').write_text(stream.getvalue())
    (args.run_dir / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    (args.run_dir / 'backend-source-lock.json').write_text(json.dumps(backend, indent=2) + '\n')
    print(json.dumps({'result': summary['result'], 'testsRun': result.testsRun, 'seconds': summary['durationSeconds']}))
    return summary['result'] != 'PASS'


if __name__ == '__main__': raise SystemExit(main())
