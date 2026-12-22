#!/usr/bin/env python3
"""Explicit commands only; no default listener, enrollment or actuation."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path('/opt/ei-energy')

def main():
    command, *args = sys.argv[1:] or ['info']
    if command == 'info' and not args:
        print((ROOT / 'manifest.json').read_text())
        return 0
    if command == 'native':
        os.execvp('chirpstack', ['chirpstack', *args])
    if command == 'operational':
        os.execv(sys.executable, [sys.executable, str(ROOT / 'ci/scripts/energy-operational-reconciliation.py'),
            '--machines', os.environ['EI_OPERATIONAL_MACHINES'], *args])
    if command == 'self-test' and not args:
        # Fresh TEST_ONLY local state and ephemeral test keys; never production credentials.
        if (os.getuid(), os.getgid()) != (65532, 65532):
            raise ValueError('Qualified non-root runtime identity required')
        subprocess.run(['node', '--version'], check=True)
        subprocess.run(['chirpstack', '--help'], check=True, stdout=sys.stderr)
        suite = unittest.TestSuite()
        for name in ('identity', 'reconciliation'):
            path = ROOT / f'ci/scripts/tests/test-energy-operational-{name}.py'
            spec = importlib.util.spec_from_file_location('ei_test_' + name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            suite.addTests(unittest.defaultTestLoader.loadTestsFromModule(module))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        ok = result.wasSuccessful() and result.testsRun > 0 and not result.skipped
        print(json.dumps({'kind': 'EI_ENERGY_IMAGE_SELF_TEST', 'scope': 'NOMINAL_SIMULATION_ONLY',
            'testsRun': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
            'skipped': len(result.skipped), 'passed': ok, 'productionQualified': False}))
        return 0 if ok else 1
    print('Usage: ei-energy {info|self-test|native [args...]|operational [args...]}', file=sys.stderr)
    return 2

if __name__ == '__main__':
    raise SystemExit(main())
