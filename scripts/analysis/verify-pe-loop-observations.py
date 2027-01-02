#!/usr/bin/env python3
"""Independently recalculate saved full or interrupted PE-loop observations."""
import argparse
import collections
import gzip
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    root = args.directory
    complete = (root / 'pe-loop-summary.json').exists()
    source = root / ('pe-loop-summary.json' if complete else 'interrupted-summary.json')
    summary = json.loads(source.read_text())
    previous = {}
    changed = {side: set() for side in ('isre', 'osre')}
    nonzero = {side: set() for side in changed}
    steps = []
    matches = collections.Counter()
    dimensions = set()
    expected_names = None
    count = summary.get('loadedMachines', summary.get('loadedMachinesDuringSavedSamples'))
    with gzip.open(root / 'pe-loop-observations.jsonl.gz', 'rt') as records:
        for line in records:
            record = json.loads(line)
            step = record['pushResult']['step']
            steps.append(step['stepNumber'])
            for side in changed:
                event = record['pair'][side]
                dimensions.add(event['length'])
                values = {cell['index']: cell['value'] for cell in event['nonZero']}
                nonzero[side].update(values)
                if side in previous:
                    for cell in values.keys() | previous[side].keys():
                        if values.get(cell, 0) != previous[side].get(cell, 0):
                            changed[side].add(cell)
                previous[side] = values
            results = step['machineResults']
            names = {machine['machineName'] for machine in results.values()}
            assert len(names) == count
            if expected_names is None:
                expected_names = names
            assert names == expected_names
            for machine in results.values():
                for seq in machine['transitionResult'].get('sequenceResults', {}).values():
                    matches[machine['machineName']] += len(seq.get('matchedEvents', []))
    assert len(steps) == summary.get('samples', summary.get('completeSamples'))
    assert dimensions == {summary['dimension']}
    assert {k: len(v) for k, v in changed.items()} == summary['observedValueChangedCells']
    assert {k: len(v) for k, v in nonzero.items()} == summary['nonzeroUnionCells']
    assert sum(matches.values()) == summary['matchedEventOccurrences']
    result = {'status': 'COMPLETE_RECORDS_VERIFIED' if complete else 'PARTIAL_RECORDS_VERIFIED',
              'samples': len(steps), 'pairedDimensions': sorted(dimensions),
              'allResidentMachinesObservedPerSavedStep': True,
              'valueChangeTotalsRecalculated': True, 'nonzeroUnionsRecalculated': True,
              'matchTotalsRecalculated': True, 'stepRange': [min(steps), max(steps)],
              'cleanRunCompleted': complete, 'KlineCaptureQualified': False}
    (root / 'independent-check.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
