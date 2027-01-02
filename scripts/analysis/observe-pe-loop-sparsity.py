#!/usr/bin/env python3
"""Observe an already loaded RE/PE pair using its native test Sources.

Explicit --execute advances the chosen pair. Coordinate the live slot first.
Does not load machines, bootstrap Sources, reset state, or enable capture.
Requires automatic stepping off, dry-run dispatch and frame starter off.
"""
import argparse
import collections
import datetime
import gzip
import json
from pathlib import Path
import time
import urllib.error
import urllib.request


def request(base, route, body=None, method=None):
    raw = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + route, data=raw, method=method,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=90) as response:
        return json.load(response)


def metric_changes(previous, current):
    return {i for i in previous.keys() | current.keys()
            if previous.get(i, 0) != current.get(i, 0)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--instance-registry-url', required=True)
    parser.add_argument('--runtime', choices=['go-1', 'rust-1'], required=True)
    parser.add_argument('--samples', type=int, default=79)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if not args.execute or args.samples < 2:
        parser.error('--execute and at least two samples are required')
    args.out.mkdir(parents=True, exist_ok=True)
    raw_path = args.out / 'pe-loop-observations.jsonl.gz'
    if raw_path.exists():
        parser.error('Refusing to replace existing observations')
    with urllib.request.urlopen(args.instance_registry_url, timeout=15) as response:
        discovery = json.load(response)
    selected = next(i for i in discovery['instances'] if i['id'] == args.runtime)
    re_url, pe_url = selected['re_url'], selected['pe_url']
    state = request(pe_url, '/api/state')
    triggers = request(pe_url, '/api/triggers/status')
    config = request(pe_url, '/api/config', {}, 'PATCH')
    assert state['auto']['running'] is False
    assert triggers['mode'] == 'dry-run'
    assert config['frameStarter'] == 'off'
    resident = request(re_url, '/api/machines')['machines']
    actual = {m['name']: m for m in resident}
    stats = request(re_url, '/api/engine/stats')
    stats = stats.get('stats', stats)
    dimension = stats['dimension']
    assert state['perceptionDimension'] == dimension
    assert len(state['assembledVector']) == dimension
    before_clock = request(re_url, '/api/engine/clock')
    before_klines = request(re_url, '/api/klines/stats')
    controls = request(re_url, '/api/engine/config')
    (args.out / 'loop-before.json').write_text(json.dumps({
        'state': state, 'triggers': triggers, 'config': config,
        'REcontrols': controls, 'clock': before_clock, 'klines': before_klines}) + '\n')
    observed = {s: set() for s in ('isre', 'osre')}
    changed = {s: set() for s in observed}
    meaningful = {s: set() for s in observed}
    peak = {s: 0 for s in observed}
    peak_meaningful = {s: 0 for s in observed}
    previous = {}
    negative = set()
    explicit_writes = set()
    machines = {name: {'observedSteps': 0, 'matchedEvents': 0,
                       'activatedEvents': 0, 'assertedOutputs': 0,
                       'mergeSteps': 0, 'holdSteps': 0,
                       'sequences': {}} for name in actual}
    samples = []
    started = time.monotonic()
    journal_path = args.out / 'pe-loop-push-journal.jsonl.gz'
    with gzip.open(raw_path, 'wt', compresslevel=6) as log, gzip.open(journal_path, 'xt', compresslevel=6) as journal:
        for index in range(args.samples):
            # Detect a competing loader/reset before issuing another mutation.
            current_stats = request(re_url, '/api/engine/stats')
            current_stats = current_stats.get('stats', current_stats)
            current_clock = request(re_url, '/api/engine/clock')
            expected_step = samples[-1]['REstep'] if samples else before_clock['step']
            if (current_stats['machineCount'] != len(actual) or
                    current_stats['dimension'] != dimension or
                    current_clock['instance'] != before_clock['instance'] or
                    current_clock['step'] < expected_step):
                refusal = {'sample': index, 'error': 'Runtime changed: refuse another push',
                           'stats': current_stats, 'clock': current_clock}
                journal.write(json.dumps(refusal) + '\n')
                journal.flush()
                raise RuntimeError(refusal['error'])
            result = request(pe_url, '/api/push', {'includeMachineResults': True})
            # Preserve the successful mutation's receipt before any subsequent read.
            journal.write(json.dumps({'sample': index, 'pushResult': result}, separators=(',', ':')) + '\n')
            journal.flush()
            assert result['success'] is True, result.get('error')
            step = result['step']
            step_number = step['stepNumber']
            try:
                pair = request(re_url, '/api/engine/steps/' + str(step_number) + '/pair?timeoutMs=5000')
            except Exception as error:
                failure = {'sample': index, 'REstep': step_number,
                           'error': str(error), 'pushNotReplayed': True}
                journal.write(json.dumps(failure) + '\n')
                journal.flush()
                (args.out / 'interrupted-run.json').write_text(json.dumps(failure, indent=2) + '\n')
                if isinstance(error, urllib.error.HTTPError):
                    error.close()
                raise
            assert len(step['perceptualSpace']) == dimension
            results = step['machineResults']
            names = {r['machineName'] for r in results.values()}
            assert names == set(actual), 'Full resident set not evaluated'
            for side in observed:
                assert pair[side]['length'] == dimension
                values = {c['index']: c['value'] for c in pair[side]['nonZero']}
                observed[side].update(values)
                peak[side] = max(peak[side], len(values))
                meaningful_cells = {i for i, v in values.items() if v not in (0, -1)}
                meaningful[side].update(meaningful_cells)
                peak_meaningful[side] = max(peak_meaningful[side], len(meaningful_cells))
                if side in previous:
                    changed[side].update(metric_changes(previous[side], values))
                previous[side] = values
                if side == 'osre':
                    negative.update(i for i, v in values.items() if v == -1)
            for mr in results.values():
                entry = machines[mr['machineName']]
                entry['observedSteps'] += 1
                transition = mr['transitionResult']
                for sequence_id, seq in transition.get('sequenceResults', {}).items():
                    aggregate = entry['sequences'].setdefault(sequence_id, {
                        'matched': {}, 'activated': {}, 'assertedOutputCount': 0})
                    for field, target in [('matchedEvents', 'matched'), ('activatedEvents', 'activated')]:
                        events = seq.get(field, [])
                        entry[field] += len(events)
                        for event in events:
                            aggregate[target][event] = aggregate[target].get(event, 0) + 1
                    count = len(seq.get('assertedOutputs', []))
                    entry['assertedOutputs'] += count
                    aggregate['assertedOutputCount'] += count
            for merge in step.get('mergeBatch', []):
                entry = machines[merge['machineName']]
                if merge.get('hold') is True:
                    entry['holdSteps'] += 1
                else:
                    entry['mergeSteps'] += 1
                    region = merge['region']
                    assert len(merge['values']) == region['length']
                    explicit_writes.update(range(region['offset'], region['offset'] + region['length']))
            log.write(json.dumps({'sample': index, 'pair': pair, 'pushResult': result},
                                 separators=(',', ':')) + '\n')
            log.flush()
            samples.append({'sample': index, 'REstep': step_number,
                            'PEglobalStep': result['globalStep'],
                            'ISREnonzero': len(pair['isre']['nonZero']),
                            'OSREnonzero': len(pair['osre']['nonZero']),
                            'machineResults': len(results),
                            'KlineFacts': step.get('klines'),
                            'dispatch': result.get('dispatch')})
            if index % 10 == 0:
                print(args.runtime, index + 1, '/', args.samples, 'REstep', step_number,
                      'elapsed', round(time.monotonic() - started, 2), flush=True)
    after = request(pe_url, '/api/state')
    after_names = {m['name'] for m in request(re_url, '/api/machines')['machines']}
    assert after_names == set(actual)
    assert after['perceptionDimension'] == dimension
    assert len(after['assembledVector']) == dimension
    assert after['auto']['running'] is False
    summary = {
        'measurement': 'FULL_CORPUS_NATIVE_PE_LOOP_ZERO_SEED_BASELINE',
        'runtime': args.runtime, 'loadedMachines': len(actual), 'dimension': dimension,
        'samples': len(samples), 'elapsedSeconds': time.monotonic() - started,
        'stepRange': [samples[0]['REstep'], samples[-1]['REstep']],
        'stepsContiguous': all(b['REstep'] == a['REstep'] + 1 for a, b in zip(samples, samples[1:])),
        'allMachinesObservedEveryStep': True,
        'observedValueChangedCells': {s: len(v) for s, v in changed.items()},
        'nonzeroUnionCells': {s: len(v) for s, v in observed.items()},
        'nonzeroPeakCells': peak,
        'nonzeroUnionExcludingMinusOne': {s: len(v) for s, v in meaningful.items()},
        'nonzeroPeakExcludingMinusOne': peak_meaningful,
        'OSREminusOneCells': len(negative), 'explicitMergedWriteCellsIncludingZero': len(explicit_writes),
        'machinesWithMatch': sum(v['matchedEvents'] > 0 for v in machines.values()),
        'matchedEventOccurrences': sum(v['matchedEvents'] for v in machines.values()),
        'machinesWithMerge': sum(v['mergeSteps'] > 0 for v in machines.values()),
        'sourcesBefore': len(state['sources']), 'sourcesAfter': len(after['sources']),
        'sourceMembershipUnchanged': {s['id'] for s in state['sources']} == {s['id'] for s in after['sources']},
        'sourceTypes': dict(collections.Counter(s['type'] for s in after['sources'])),
        'PEdimensionAfter': after['perceptionDimension'],
        'PEassembledLengthAfter': len(after['assembledVector']),
        'PEautoOffAfter': not after['auto']['running'],
        'klinesBefore': before_klines, 'klinesAfter': request(re_url, '/api/klines/stats'),
        'REcontrols': controls, 'samplesSummary': samples,
        'finishedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'limitations': [
            'Native Source clocks, incumbent precedence, provider inputs and retained state differ from the earlier direct-RE synthetic schedule.',
            'No reset, reload, source rewind, seed change or new K-line capture configuration was performed.',
            'Dispatch remained dry-run; frame starter off. Existing Sources and dry-run ledgers advance normally.',
            'No lifetime-unused-cell, model equivalence, five-voter parity or safe-removal claim.']}
    (args.out / 'pe-loop-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    (args.out / 'per-machine-matches.json').write_text(json.dumps(machines, indent=2) + '\n')
    (args.out / 'loop-after.json').write_text(json.dumps(after) + '\n')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('samplesSummary', 'REcontrols')}, indent=2))


if __name__ == '__main__':
    main()
