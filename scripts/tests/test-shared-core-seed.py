#!/usr/bin/env python3
"""Execute the real universe hook block against a recording launch hook."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which('bash')


def launches(seed, *, remove_width=False):
    source = (ROOT / 'startUniverse.sh').read_text()
    start = source.index('    for _f_runtime in ${_HOOK_SPAWNS')
    end = source.index('\n    done', start) + len('\n    done')
    block = source[start:end]
    if remove_width:
        block = block.replace(' --width "$VECTOR_DIMENSION"', '')
    with tempfile.TemporaryDirectory(prefix='shared-core-seed-') as temporary:
        task = Path(temporary)
        (task / 'scripts').mkdir()
        hook = task / 'scripts/engine-instance.sh'
        hook.write_text('#!/usr/bin/env python3\nimport json, os, sys\n'
                        'with open(os.environ["SEED_CALLS"], "a") as out:\n'
                        '    out.write(json.dumps(sys.argv[1:]) + "\\n")\n')
        hook.chmod(0o700)
        # The real launch block's diagnostic paths are isolated too.
        block = block.replace('/tmp/engine-instance-', f'{task}/engine-instance-')
        env = dict(os.environ, CI_DIR=str(task), MACHINES_DIR=str(task / 'corpus'),
                   VECTOR_DIMENSION=str(seed), SEED_CALLS=str(task / 'calls'))
        subprocess.run([BASH, '-c', 'set -euo pipefail\n'
                        'info() { :; }; ok() { :; }; die() { exit 1; }\n'
                        '_HOOK_SPAWNS=(rust go)\nRE_FREE_PORTS=true\n' + block],
                       env=env, check=True, capture_output=True, text=True)
        return [json.loads(line) for line in (task / 'calls').read_text().splitlines()]


def assert_seed(calls, seed):
    assert len(calls) == 2
    assert [args[1] for args in calls] == ['rust', 'go']
    for args in calls:
        assert args[args.index('--width') + 1] == str(seed)
        assert '--corpus' in args


class SharedCoreSeedTests(unittest.TestCase):
    def test_common_boot_seed_is_passed_to_both_voters(self):
        assert_seed(launches(7680), 7680)

    def test_explicit_deployment_seed_is_preserved(self):
        assert_seed(launches(20000), 20000)

    def test_historical_grown_re_width_fallback_is_rejected(self):
        with self.assertRaises((AssertionError, ValueError)):
            assert_seed(launches(7680, remove_width=True), 7680)


if __name__ == '__main__':
    unittest.main()
