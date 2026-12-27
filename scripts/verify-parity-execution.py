#!/usr/bin/env python3
"""Require actual successful parity executions, not a green skip-only report."""
import argparse
import json
from pathlib import Path
import sys


def verify(report, required_titles=()):
    stats = report.get('stats')
    if not isinstance(stats, dict):
        raise ValueError('Missing Playwright execution statistics')
    for key in ('expected', 'unexpected', 'skipped', 'flaky'):
        if type(stats.get(key)) is not int or stats[key] < 0:
            raise ValueError('Invalid Playwright execution statistics: '+key)
    if stats['expected'] == 0 or any(stats[k] for k in ('unexpected', 'skipped', 'flaky')):
        raise ValueError('Parity requires passed executions and zero failures, skips or flakes: '+str(stats))

    def executions(suite):
        for spec in suite.get('specs', []):
            for test in spec.get('tests', []):
                yield spec, test
        for child in suite.get('suites', []):
            yield from executions(child)

    records = [record for suite in report.get('suites', []) for record in executions(suite)]
    tests = [test for _, test in records]
    for title in required_titles:
        if not any(spec.get('title') == title for spec, _ in records):
            raise ValueError('Required execution title is missing: '+title)
    if len(tests) != stats['expected']:
        raise ValueError('Parity statistics lack matching execution records')
    for test in tests:
        results = test.get('results', [])
        if (test.get('status') != 'expected' or test.get('expectedStatus') != 'passed'
                or not results or any(r.get('status') != 'passed' for r in results)):
            raise ValueError('Parity execution did not pass normally')
    return {'executed': len(tests), 'passed': stats['expected'], 'skipped': 0,
            'unexpected': 0, 'flaky': 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--required-title', action='append', default=[])
    args = parser.parse_args()
    try:
        result = verify(json.loads(args.report.read_text()), args.required_title)
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        print('::error::Parity execution qualification refused: '+str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
