#!/usr/bin/env python3
"""Repeat a corpus-owned explicit drive on five voting PEs and TypeScript.

Requires a disposable instance registry produced by the isolated launcher.
Uses real dry-run dispatch records and captured K-lines; no provider replies
are synthesized, cached or injected to manufacture agreement.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import ssl
import sys
import time
import urllib.parse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'lib'))
from voting_set import VOTING_RUNTIMES

spec = importlib.util.spec_from_file_location('clone_gate', HERE / 'regression-clone-composition.py')
clone_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clone_gate)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def normalize_record(record, machine_names):
    """Only participant facts permitted by the contract are abstracted.

    Preserve record/envelope key sets, ordering, statuses, payload values,
    machine names, sequence/event identities, governance and action selection.
    """
    def visit(value, key='', path=()):
        if key == 'clock':
            return '<participant-clock>'
        if key in ('createdAt', 'updatedAt', 'emittedAtMs'):
            return '<wall-clock>'
        if key in ('envelopeId', 'correlationId') or path == ('id',):
            return '<generated-id>' if value is not None else None
        if key == 'endpoint' and path[-2:-1] == ('source',):
            return '<paired-re-endpoint>'
        if isinstance(value, dict):
            return {k: visit(v, k, path + (k,)) for k, v in value.items()}
        if isinstance(value, list):
            return [visit(v, '', path + ('[]',)) for v in value]
        if key == 'machineId':
            return machine_names.get(value, value)
        return value
    return visit(record)


def semantic_dispatch(record):
    """Project only the explicitly documented envelope variants in Machines'
    ai-trigger-envelope.schema.json. Full normalized payloads remain in the
    report and full-wire equality is a separate verdict, never inferred here.
    """
    projected = json.loads(json.dumps(record))
    ces = projected['envelope']['ces']
    ids = ces.get('sequenceIds', [ces['sequenceId']] if ces.get('sequenceId') else [])
    if ids != projected['sequenceIds']:
        raise AssertionError('envelope sequence attribution differs from its dispatch record')
    ces['sequenceIds'] = ids
    for key in ('sequenceId', 'sequenceName', 'sequenceNames', 'outputIndex'):
        ces.pop(key, None)
    for key in ('processId', 'processName'):
        projected['envelope']['dispatch'].pop(key, None)
    return projected


class Repeatability(clone_gate.Gate):
    def get(self, url):
        status, body = self.http('GET', url)
        self.check(status == 200, 'GET ' + url, (status, body))
        return body

    def sources(self, pe):
        return self.get(pe + '/api/sources')['sources']

    def ledger(self, pe):
        return self.get(pe + '/api/dispatch/ledger?limit=10000')['records']

    def klines(self, re):
        stats = self.get(re + '/api/klines/stats')
        opened = self.get(re + '/api/klines/open').get('open', [])
        counts = {}
        for kline in opened:
            name = kline.get('focal', {}).get('machine')
            counts[name] = counts.get(name, 0) + 1
        return {'byOutcome': stats.get('byOutcome', {}), 'byMachine': stats.get('byMachine', {}), 'openByMachine': counts}

    def observe(self, instance):
        re, pe = instance['re_url'], instance['pe_url']
        clock = self.get(re + '/api/engine/clock')
        return {'clock': {k: clock[k] for k in ('commit', 'step')}, 'ledger': self.ledger(pe), 'klines': self.klines(re)}

    def prepare(self, instance):
        re, pe = instance['re_url'], instance['pe_url']
        machines = self.get(re + '/api/machines')['machines']
        expected = sum(any(s.get('events') for s in m.get('metadata', {}).get('inputSequences', [])) for m in machines)
        until = time.monotonic() + 30
        while True:
            sources = self.sources(pe)
            if len([s for s in sources if s.get('type') == 'test']) == expected:
                break
            if time.monotonic() >= until:
                raise AssertionError(f"{instance['runtime']}: bootstrap did not intern {expected} test sources")
            time.sleep(.1)
        self.check(expected > 0, 'nonempty boot source corpus')
        return machines, sources

    def run(self, instance, machines, steps, repeats):
        re, pe, runtime = instance['re_url'], instance['pe_url'], instance['runtime']
        machine_names = {m['id']: m['name'] for m in machines}
        sources = self.sources(pe)
        self.check(all(s.get('type') == 'test' for s in sources), f'{runtime}: only corpus test sources')
        inputs = sorted([{'machine': machine_names[s['machineId']], 'region': s['region'], 'inputs': s['inputs']} for s in sources], key=lambda s: s['machine'])
        runs = []
        for n in range(repeats):
            for source in sources:
                status, body = self.http('PATCH', pe + '/api/sources/' + urllib.parse.quote(source['id'], safe=''), {'active': True})
                self.check(status == 200, f'{runtime}: arm test source', body)
            for url in (re + '/api/engine/reset', pe + '/api/reset'):
                status, body = self.http('POST', url + '?clearAudit=true', {'clearAudit': True})
                self.check(status == 200 and body.get('auditCleared') is True, f'{runtime}: clear-audit reset', body)
            before = self.observe(instance)
            self.check(not before['ledger'], f'{runtime}: empty ledger after reset')
            for step in range(steps):
                status, body = self.http('POST', pe + '/api/push', {'compact': True})
                self.check(status == 200 and body.get('success') is True, f'{runtime}: explicit push {step}', body)
            after = self.observe(instance)
            self.check(after['clock']['commit'] - before['clock']['commit'] == steps, f'{runtime}: exactly {steps} RE commits', (before['clock'], after['clock']))
            time.sleep(1.3)
            idle = self.observe(instance)
            self.check(idle == after, f'{runtime}: no post-drive pushes, dispatches or K-lines')
            def subtract(a, b):
                return {k: subtract(a.get(k, {}), b.get(k, {})) if isinstance(a.get(k, b.get(k)), dict) else a.get(k, 0) - b.get(k, 0) for k in sorted(set(a) | set(b))}
            closed = subtract(after['klines']['byOutcome'], before['klines']['byOutcome'])
            by_machine = subtract(after['klines']['byMachine'], before['klines']['byMachine'])
            by_machine = {k: {outcome: count for outcome, count in v.items() if count} for k, v in by_machine.items()}
            by_machine = {k: v for k, v in by_machine.items() if v}
            normalized = [normalize_record(r, machine_names) for r in after['ledger']]
            self.check(len(normalized) > 0, f'{runtime}: nonempty dispatch ledger')
            run = {'ledger': normalized, 'closedByOutcome': {k: v for k, v in closed.items() if v}, 'closedByMachine': by_machine, 'openByMachine': after['klines']['openByMachine']}
            self.check(sum(closed.values()) > 0, f'{runtime}: captured closed K-lines')
            runs.append(run)
            print(f'{runtime} run {n+1}: dispatches={len(normalized)}, closed={sum(closed.values())}, open={sum(run["openByMachine"].values())}', flush=True)
        self.check(all(r == runs[0] for r in runs), f'{runtime}: repeated full ledger and K-line counts')
        return {'inputSources': inputs, 'runs': runs, 'fingerprint': fingerprint(runs[0])}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--instance-registry-file', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--steps', type=int, default=30)
    ap.add_argument('--repeats', type=int, default=3)
    args = ap.parse_args()
    inventory = json.loads(args.instance_registry_file.read_text())
    if inventory.get('purpose') != 'pe-repeatability-isolated':
        ap.error('requires a disposable pe-repeatability instance registry')
    instances = inventory['instances']
    voters = {i['runtime']: i for i in instances if i.get('role') != 'follower'}
    followers = [i for i in instances if i.get('runtime') == 'typescript' and i.get('role') == 'follower']
    if set(voters) != set(VOTING_RUNTIMES) or len(followers) != 1:
        ap.error('requires all five voters and exactly one TypeScript follower')
    context = ssl.create_default_context(cafile=os.environ['RE_HARNESS_TLS_CA'])
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(os.environ['RE_HARNESS_TLS_CERT'], os.environ['RE_HARNESS_TLS_KEY'])
    gate = Repeatability(context)
    report = {'scope': 'regression-corpus-explicit-drive', 'steps': args.steps, 'repeats': args.repeats, 'passed': False, 'participants': {}, 'boot': {}, 'checks': 0}
    try:
        prepared = {i['runtime']: gate.prepare(i) for i in instances}
        before = {i['runtime']: gate.observe(i) for i in instances}
        time.sleep(1.3)
        for i in instances:
            runtime = i['runtime']
            state = gate.get(i['pe_url'] + '/api/state')
            after = gate.observe(i)
            report['boot'][runtime] = {'auto': state.get('auto', state.get('state', {}).get('auto')), 'sources': len(prepared[runtime][1]), 'activeSources': sum(bool(s.get('active')) for s in prepared[runtime][1]), 'before': before[runtime]['clock'], 'after': after['clock']}
        violations = {runtime: result for runtime, result in report['boot'].items() if result['auto']['running'] or result['before'] != result['after']}
        gate.check(not violations, 'bootstrap never starts a push driver', violations)
        for i in instances:
            report['participants'][i['runtime']] = gate.run(i, prepared[i['runtime']][0], args.steps, args.repeats)
        results = report['participants']
        full = {r: result['runs'][0] for r, result in results.items()}
        report['fullLedgerWireAgreement'] = len({fingerprint(value['ledger']) for value in full.values()}) == 1
        report['documentedEnvelopeVariants'] = {
            r: {'cesKeys': sorted(value['ledger'][0]['envelope']['ces']), 'dispatchKeys': sorted(value['ledger'][0]['envelope']['dispatch'])}
            for r, value in full.items()
        }
        canonical = {r: {**value, 'ledger': [semantic_dispatch(record) for record in value['ledger']]} for r, value in full.items()}
        values = [canonical[r] for r in VOTING_RUNTIMES]
        gate.check(all(v == values[0] for v in values), 'five-voter semantic ledger and K-line agreement', {r: fingerprint(canonical[r]) for r in VOTING_RUNTIMES})
        gate.check(all(results[r]['inputSources'] == results[VOTING_RUNTIMES[0]]['inputSources'] for r in results), 'identical corpus input sources')
        gate.check(canonical['typescript'] == values[0], 'TypeScript follower semantic ledger and K-line parity', {r: v['fingerprint'] for r, v in results.items()})
        report['passed'] = True
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        report['checks'] = gate.checks
        args.out.write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS: repeatability and semantic dispatch/K-line comparison, five voters and TypeScript; {gate.checks} checks; full ledger wire agreement={report["fullLedgerWireAgreement"]}', flush=True)


if __name__ == '__main__':
    main()
