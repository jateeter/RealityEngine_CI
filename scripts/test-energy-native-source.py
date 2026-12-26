#!/usr/bin/env python3
"""Isolated V0.0.4 five-voter Source/TTL/restart and PE-to-RE qualification.

Uses validated synthetic telemetry at the receiver boundary; does not claim a
new MQTT wire qualification, physical equipment performance or domain admission.
Starts/stops only its own processes. All endpoints use task-owned TLS identities.
"""
import argparse
import copy
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
import time
import traceback
import uuid

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI/'scripts/lib'))
from bacnet_source_client import PEClient
from energy_mqtt_receiver import DurableReceiver
from tls_front import upstream_context
import re_pki
from voting_set import VOTING_RUNTIMES as VOTERS
from numeric_agreement import MachineRegistry, judge

EXPECTED_CASES = (
    'NATIVE_TLS13_MTLS_HEALTH',
    'PINNED_PARTICIPANT_IDENTITIES',
    'EXACT_FIXTURE_MACHINE_MEMBERSHIP',
    'FRESH_SOURCE_RE_COMMITTED_EFFECT',
    'NATIVE_RESET_REARMS_UNEXPIRED_SAMPLE',
    'RECEIVER_REOPEN_HOLD',
    'LIVE_NATIVE_LEASE_REFUSES_RECONCILIATION',
    'SAME_HOST_CLOCK_BOUND',
    'EXPIRED_SOURCE_ZERO_IN_RE',
    'RESET_CANNOT_REACTIVATE_EXPIRED_SOURCE',
    'RECONCILED_SOURCE_ZERO_IN_RE',
    'DURABLE_REPLAY_REFUSED',
    'NEW_OBSERVATION_RE_COMMITTED_EFFECT',
    'NATIVE_INTERRUPTED_WRITE_PENDING',
    'NATIVE_AMBIGUOUS_INTENT_QUARANTINED_WITHOUT_REPLAY',
    'NATIVE_QUARANTINED_SEQUENCE_REPLAY_REFUSED',
    'NATIVE_RECOVERY_ZERO_IN_RE',
    'POST_RECOVERY_NEW_OBSERVATION_RE_EFFECT',
    'PE_RESTART_RECEIVER_HOLD',
    'PE_RESTART_PARTICIPANT_IDENTITY_PRESERVED',
    'PE_RESTART_UNRESOLVED_ENROLLMENT_HOLD',
    'PE_RESTART_NO_RECREATION_OR_SENSOR_REPLAY',
    'PE_RESTART_EMPTY_MEMBERSHIP',
    'OLD_SCOPE_REFUSED_BY_EXPLICIT_NEW_ENROLLMENT',
    'EXPLICIT_NEW_ENROLLMENT_RE_COMMITTED_EFFECT',
)

def qualification_complete(results):
    expected = Counter((runtime, case) for runtime in VOTERS for case in EXPECTED_CASES)
    return (Counter((row.get("runtime"), row.get("case")) for row in results) == expected
            and all(row.get("result") == "PASS" for row in results))


ARTIFACTS = {
    'cpp': ('bin/reality_engine_server', 'bin/perception_engine_server'),
    'lsp': ('bin/reality-engine-lsp', 'bin/reality-engine-lsp'),
    'scala': ('target/scala-2.13/reality-engine.jar', 'perception-engine/target/scala-2.13/perception-engine.jar'),
    'rust': ('target/release/reality-engine', 'target/release/perception-engine'),
    'go': ('bin/reality-engine', 'bin/perception-engine'),
}


def sha(path):
    return hashlib.file_digest(Path(path).open('rb'), 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')


def git(repo, *args):
    return subprocess.check_output(['git', '-c', 'core.fsmonitor=false', '-C', str(repo), *args], text=True).strip()


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def cells(event):
    return {x['index']: x['value'] for x in event['nonZero']}


def fixture():
    # Independently authored exact oracle: input .5 -> output 1; zero -> output 0.
    return {'version': '1.0.0', 'machine': {
        'id': 'EI_NATIVE_TTL_FIXTURE', 'name': 'EI Native TTL Fixture',
        'description': 'TEST_ONLY synthetic observation classifier; no dispatch.',
        'arbiterRule': 'PASSTHROUGH',
        'perceptualMapping': {'input': {'offset': 0, 'length': 1},
                              'output': {'offset': 63, 'length': 1}, 'bitsPerElement': 1},
        'sequences': [{'id': f'case-{name}', 'name': name, 'events': [{
            'id': f'event-{name}', 'isInitial': True,
            'elements': [{'value': value, 'threshold': 0.001}],
            'outputEvents': [{'id': f'output-{name}', 'vector': [output]}]}]}
            for name, value, output in [('live', .5, 1), ('stale', 0, 0)]],
        'inputSequences': []}}


class Lane:
    def __init__(self, args):
        self.args, self.root = args, args.output
        self.children, self.results = [], []
        self.runtime = None
        self.root.mkdir(mode=0o700)
        os.environ['RE_PKI_DIR'] = str(self.root/'pki')
        os.environ['PATH'] = '/opt/homebrew/opt/openssl@3.5/bin:'+os.environ['PATH']
        re_pki.init()
        re_pki.issue('harness', 'both', ['localhost'], ['127.0.0.1'], None)
        self.context = upstream_context(self.material('harness'))
        self.corpus = self.root/'corpus'
        self.corpus.mkdir()
        write(self.corpus/'EI_NATIVE_TTL_FIXTURE.json', fixture())
        self.empty = self.root/'empty'; self.empty.mkdir()
        sys.path.insert(0, str(args.machines/'scripts/energy_v004'))
        from coverage import inputs
        from mqtt_telemetry import TelemetryProjector, TelemetryReceiver
        self.manifest = inputs()[0]
        self.projector, self.validator = TelemetryProjector, TelemetryReceiver
        self.source_provenance = {}

    def material(self, name):
        p = re_pki.paths(name)
        return {k: p[k] for k in ('cert', 'key', 'ca', 'crl')}

    def record(self, name, passed, **details):
        row = {'runtime': self.runtime, 'case': name, 'result': 'PASS' if passed else 'FAIL', **details}
        self.results.append(row)
        write(self.root/'results.json', self.results)
        if not passed:
            raise AssertionError(f'{self.runtime}: {name}: {details}')

    def start(self, command, env, cwd, name):
        log = (self.root/f'{self.runtime}-{name}.log').open('ab')
        try:
            process = subprocess.Popen([str(x) for x in command], cwd=cwd, env=env,
                                       stdout=log, stderr=subprocess.STDOUT)
        finally:
            log.close()
        self.children.append(process)
        return process

    def stop(self, process):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)

    def healthy(self, client, process):
        deadline = time.monotonic()+90
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f'Child exited {process.returncode}; see task-owned logs')
            try:
                client('GET', '/api/health')
                return
            except (OSError, ValueError, ssl.SSLError):
                time.sleep(.2)
        raise TimeoutError('Native health deadline exceeded')

    def provenance(self):
        spec = importlib.util.spec_from_file_location('native_provenance', CI/'scripts/verify-build-provenance.py')
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        for runtime in VOTERS:
            repo = getattr(self.args, runtime)
            target = copy.deepcopy(mod.TARGETS[runtime]); target['dir'] = str(repo)
            errors = mod.check_repo(runtime, target, 'main', False, 'native')
            if errors:
                raise ValueError('; '.join(errors))
            self.source_provenance[runtime] = {'sourceCommit': git(repo, 'rev-parse', 'HEAD'),
                'sourceRepo': str(repo), 'artifacts': {p: sha(repo/p) for p in set(ARTIFACTS[runtime])}}
        self.source_provenance['machines'] = {'sourceCommit': git(self.args.machines, 'rev-parse', 'HEAD'),
            'mappingSHA256': hashlib.sha256(json.dumps(self.manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
            'files': {str(p.relative_to(self.args.machines)): sha(p) for p in
                      [self.args.machines/'scripts/energy_v004/mqtt_telemetry.py', self.args.machines/'scripts/energy_v004/coverage.py']}}
        self.source_provenance['harness'] = {'scriptSHA256': sha(Path(__file__)),
            'receiverSHA256': sha(CI/'scripts/lib/energy_mqtt_receiver.py')}
        write(self.root/'source-provenance.json', self.source_provenance)

    def command(self, runtime, role, repo, port, re_url):
        artifact = repo/ARTIFACTS[runtime][role == 'pe']
        if runtime == 'cpp':
            return ([artifact, port, self.corpus, 64] if role == 're' else
                    [artifact, port, re_url, 'https://127.0.0.1:1', self.empty, 64])
        if runtime == 'lsp':
            return [artifact, '--dynamic-space-size', '1024', 'reality' if role == 're' else 'perception']
        if runtime == 'scala':
            return ['java', '-Xmx768m', '-jar', artifact]
        return [artifact]

    def pair(self, runtime):
        self.runtime = runtime
        repo = getattr(self.args, runtime)
        directory = self.root/runtime; directory.mkdir()
        ident = str(uuid.uuid4())
        re_pki.issue(runtime, 'both', ['localhost'], ['127.0.0.1'], ident)
        material = self.material(runtime)
        pem = Path(material['cert']).read_text()
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
        tls_env = {'RE_TLS_'+k.upper(): str(v) for k, v in material.items()}
        # Inherit no shared runtime endpoints, credentials or persistence paths.
        env = {k: v for k, v in os.environ.items() if k in
               ('PATH', 'HOME', 'TMPDIR', 'LANG', 'OPENSSL_CONF', 'RE_TLS_SERVER_CONF')}
        env.update(tls_env)
        env.update(RE_FREE_PORTS='true', HOST='127.0.0.1', RE_BIND_HOST='127.0.0.1',
            VECTOR_DIMENSION='64', MACHINES_DIR=str(self.corpus),
            LOCAL_AI_MACHINES_DIR=str(self.empty), LOCAL_AI_API_URL='https://127.0.0.1:1',
            LOCAL_AI_BOOTSTRAP='false', PE_SOURCE_BOOTSTRAP='none', MQTT_BROKER_HOST='',
            RE_LOAD_MACHINES='1', HTTP_WORKERS='2', RE_ISRE_CAPTURE='0',
            INSTANCE_CLOCK_DIR=str(directory/'clocks'), INSTANCE_KLINE_DIR=str(directory/'klines'),
            INSTANCE_ISRE_DIR=str(directory/'isre'), INSTANCE_ID=f'energy-{runtime}',
            DATA_PATH=str(directory/'pe-data'), FRESH_START='false',
            RE_PKI_DIR=str(self.root/'pki'))
        re_port, pe_port = free_port(), free_port()
        native_re, native_pe = (free_port(), free_port()) if runtime == 'go' else (re_port, pe_port)
        re_url, pe_url = f'https://127.0.0.1:{re_port}', f'https://127.0.0.1:{pe_port}'
        if runtime == 'go':
            egress = free_port()
            self.start([sys.executable, CI/'scripts/lib/tls_front.py', '--egress', '--listen', f'127.0.0.1:{egress}'], env, directory, 'egress')
            env['RE_TLS_EGRESS'] = f'127.0.0.1:{egress}'
            for role, public, native in [('re', re_port, native_re), ('pe', pe_port, native_pe)]:
                self.start([sys.executable, CI/'scripts/lib/tls_front.py', '--listen', f'127.0.0.1:{public}',
                            '--upstream', f'127.0.0.1:{native}'], env, directory, role+'-front')
        re_env = dict(env, INSTANCE_UUID=ident, REALITY_ENGINE_PORT=str(native_re), PORT=str(native_re))
        pe_ident = str(uuid.uuid4())
        pe_env = dict(env, PE_INSTANCE_UUID=pe_ident, PERCEPTION_ENGINE_PORT=str(native_pe), PORT=str(native_pe),
                      REALITY_ENGINE_URL=re_url, RE_URL=re_url)
        commands = {role: self.command(runtime, role, repo, port, re_url)
                    for role, port in [('re', native_re), ('pe', native_pe)]}
        re_process = self.start(commands['re'], re_env, directory, 're')
        re = PEClient(re_url, self.context, pin)
        self.healthy(re, re_process)
        pe_process = self.start(commands['pe'], pe_env, directory, 'pe')
        pe = PEClient(pe_url, self.context, pin)
        self.healthy(pe, pe_process)
        instance = {'id': f'energy-{runtime}', 'runtime': runtime, 're_url': re_url, 'pe_url': pe_url,
                    'rePID': re_process.pid, 'pePID': pe_process.pid,
                    'reUUID': ident, 'peUUID': pe_ident, 'peerSHA256': pin}
        write(directory/'instance-registry.json', {'instances': [instance], 'scope': 'V0.0.4_TEST_ONLY'})
        # Resolve endpoints back through the task-owned instance registry.
        instance = json.loads((directory/'instance-registry.json').read_text())['instances'][0]
        pe = PEClient(instance['pe_url'], self.context, instance['peerSHA256'])
        re = PEClient(instance['re_url'], self.context, instance['peerSHA256'])
        pe('GET', '/api/health')
        re('GET', '/api/health')
        self.record('NATIVE_TLS13_MTLS_HEALTH', pe.tls['version'] == 'TLSv1.3' and re.tls['version'] == 'TLSv1.3', peTLS=pe.tls, reTLS=re.tls)
        re_clock, pe_clock = re('GET', '/api/engine/clock'), pe('GET', '/api/clock')
        self.record('PINNED_PARTICIPANT_IDENTITIES', re_clock['instance'] == ident
                    and pe_clock['instance'] == pe_ident and ident != pe_ident)
        enrolled = re('GET', '/api/machines')['machines']
        self.record('EXACT_FIXTURE_MACHINE_MEMBERSHIP', len(enrolled) == 1 and enrolled[0]['name'] == 'EI Native TTL Fixture')
        receiver_path = directory/'receiver'
        def open_receiver(create=False):
            return DurableReceiver(receiver_path, self.manifest, self.validator, pe, owner='energy-native',
                session=runtime, collector_epoch='collector-1', expected_peer_sha256=pin, create=create, reconciliation_policy='native-ttl-drain')
        def reconcile(receiver):
            return receiver.reconcile_native(producer_quiesced=True,
                now_ms=lambda: time.time_ns()//1000000, clock_uncertainty_ms=100, exclusive_pe=True)
        receiver = open_receiver(True)
        try:
            receiver.provision(); reconcile(receiver)
            projector = self.projector(self.manifest, owner='energy-native', session=runtime, collector_epoch='collector-1')
            def row(sequence):
                stamp = time.time_ns()//1000000
                snap = {'sequence': sequence, 'receivedAtMs': stamp, 'collectorEpoch': 'collector-1',
                    'clockBasis': 'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME', 'quality': 'GOOD_SYNTHETIC', 'synthetic': True,
                    'values': {x['sourceId']: '0' for x in projector.points},
                    'normalizedValues': {x['sourceId']: x['bias'] for x in projector.points}}
                return projector.project(snap, now_ms=stamp)[0]
            def accept(item):
                return receiver.accept(item['topic'], item['payload'], now_ms=time.time_ns()//1000000, retained=False)
            def push(label, expected_input, expected_output):
                re('POST', '/api/engine/reset', {})
                result = pe('POST', '/api/push', {'compact': True})
                step = result['step']['stepNumber']
                pair = re('GET', f'/api/engine/steps/{step}/pair?timeoutMs=5000')
                write(directory/f'{label}.json', {'push': result, 'pair': pair, 'sources': pe('GET', '/api/sources')})
                i, o = cells(pair['isre']), cells(pair['osre'])
                self.record(label, i.get(0, 0) == expected_input and o.get(63, 0) == expected_output,
                            input=i.get(0, 0), output=o.get(63, 0), step=step)
            first = row(1); accept(first)
            push('FRESH_SOURCE_RE_COMMITTED_EFFECT', .5, 1)
            source_id = first['payload']['sourceId']
            pe('PATCH', '/api/sources/'+source_id, {'active': False})
            pe('POST', '/api/reset', {})
            self.record('NATIVE_RESET_REARMS_UNEXPIRED_SAMPLE', receiver.snapshot()[source_id]['active'] is True)
            receiver.close(); receiver = open_receiver()
            self.record('RECEIVER_REOPEN_HOLD', receiver.inspect()['phase'] == 'HOLD' and not receiver.ready)
            try:
                reconcile(receiver)
            except ValueError as exc:
                self.record('LIVE_NATIVE_LEASE_REFUSES_RECONCILIATION', 'not provably expired' in str(exc))
            else:
                self.record('LIVE_NATIVE_LEASE_REFUSES_RECONCILIATION', False)
            start_wall, start_mono = time.time(), time.monotonic()
            time.sleep(self.manifest['ttlMs']/1000+.15)
            self.record('SAME_HOST_CLOCK_BOUND', abs((time.time()-start_wall)-(time.monotonic()-start_mono)) < .1)
            push('EXPIRED_SOURCE_ZERO_IN_RE', 0, 0)
            receipt = reconcile(receiver); write(directory/'reconciliation.json', receipt)
            pe('POST', '/api/reset', {})
            sources = receiver.snapshot()
            self.record('RESET_CANNOT_REACTIVATE_EXPIRED_SOURCE', all(not x['active'] for x in sources.values()))
            push('RECONCILED_SOURCE_ZERO_IN_RE', 0, 0)
            try:
                accept(first)
            except ValueError:
                self.record('DURABLE_REPLAY_REFUSED', True)
            else:
                self.record('DURABLE_REPLAY_REFUSED', False)
            accept(row(2)); push('NEW_OBSERVATION_RE_COMMITTED_EFFECT', .5, 1)
            ambiguous = row(3)
            def interrupt(point):
                if point == 'after-source-write':
                    raise RuntimeError('Controlled interruption after native write, before receipt')
            try:
                receiver.accept(ambiguous['topic'], ambiguous['payload'],
                    now_ms=time.time_ns()//1000000, retained=False, checkpoint=interrupt)
            except RuntimeError:
                pass
            else:
                self.record('NATIVE_INTERRUPTED_WRITE_PENDING', False)
            self.record('NATIVE_INTERRUPTED_WRITE_PENDING', receiver.inspect()['intents'][-1]['status'] == 'PREPARED')
            receiver.close(); receiver = open_receiver()
            time.sleep(self.manifest['ttlMs']/1000+.15)
            before_reconcile = receiver.snapshot()[source_id]
            recovered = reconcile(receiver)
            after_reconcile = receiver.snapshot()[source_id]
            write(directory/'ambiguous-reconciliation.json', recovered)
            self.record('NATIVE_AMBIGUOUS_INTENT_QUARANTINED_WITHOUT_REPLAY',
                recovered['quarantinedIntents'] == 1 and recovered['sensorWritesReplayed'] == 0
                and before_reconcile['lastUpdated'] == after_reconcile['lastUpdated']
                and before_reconcile['lastValue'] == after_reconcile['lastValue'])
            try:
                accept(ambiguous)
            except ValueError:
                self.record('NATIVE_QUARANTINED_SEQUENCE_REPLAY_REFUSED', True)
            else:
                self.record('NATIVE_QUARANTINED_SEQUENCE_REPLAY_REFUSED', False)
            push('NATIVE_RECOVERY_ZERO_IN_RE', 0, 0)
            accept(row(4)); push('POST_RECOVERY_NEW_OBSERVATION_RE_EFFECT', .5, 1)
            receiver.close()
            # A true process death, preserving its data directory and identity.
            pe_process.kill(); pe_process.wait(timeout=5)
            pe_process = self.start(commands['pe'], pe_env, directory, 'pe-restart')
            self.healthy(pe, pe_process)
            receiver = open_receiver()
            self.record('PE_RESTART_RECEIVER_HOLD', not receiver.ready and receiver.inspect()['phase'] == 'HOLD')
            restarted_clock = pe('GET', '/api/clock')
            self.record('PE_RESTART_PARTICIPANT_IDENTITY_PRESERVED', restarted_clock['instance'] == pe_ident)
            before = receiver.snapshot()
            try:
                reconcile(receiver)
            except ValueError:
                self.record('PE_RESTART_UNRESOLVED_ENROLLMENT_HOLD', not receiver.ready)
            else:
                self.record('PE_RESTART_UNRESOLVED_ENROLLMENT_HOLD', False)
            self.record('PE_RESTART_NO_RECREATION_OR_SENSOR_REPLAY', before == receiver.snapshot())
            write(directory/'final-inbox.json', receiver.inspect())
            write(directory/'post-restart-sources.json', before)
            self.record('PE_RESTART_EMPTY_MEMBERSHIP', before == {})
            # Explicit fixture-owner enrollment into a new session/epoch. The
            # original receiver and its replay cursor stay HOLD, never adopted.
            successor = DurableReceiver(directory/'successor-receiver', self.manifest, self.validator, pe,
                owner='energy-native', session=runtime+'-successor', collector_epoch='collector-2',
                expected_peer_sha256=pin, create=True, reconciliation_policy='native-ttl-drain')
            try:
                successor.provision(); reconcile(successor)
                try:
                    successor.accept(first['topic'], first['payload'], now_ms=time.time_ns()//1000000, retained=False)
                except ValueError:
                    self.record('OLD_SCOPE_REFUSED_BY_EXPLICIT_NEW_ENROLLMENT', True)
                else:
                    self.record('OLD_SCOPE_REFUSED_BY_EXPLICIT_NEW_ENROLLMENT', False)
                successor_projector = self.projector(self.manifest, owner='energy-native',
                    session=runtime+'-successor', collector_epoch='collector-2')
                stamp = time.time_ns()//1000000
                snapshot = {'sequence': 1, 'receivedAtMs': stamp, 'collectorEpoch': 'collector-2',
                    'clockBasis': 'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME', 'quality': 'GOOD_SYNTHETIC', 'synthetic': True,
                    'values': {x['sourceId']: '0' for x in successor_projector.points},
                    'normalizedValues': {x['sourceId']: x['bias'] for x in successor_projector.points}}
                item = successor_projector.project(snapshot, now_ms=stamp)[0]
                successor.accept(item['topic'], item['payload'], now_ms=time.time_ns()//1000000, retained=False)
                push('EXPLICIT_NEW_ENROLLMENT_RE_COMMITTED_EFFECT', .5, 1)
                write(directory/'successor-inbox.json', successor.inspect())
            finally:
                successor.close()
        finally:
            receiver.close()

    def run(self):
        complete = False
        try:
            self.provenance()
            for runtime in VOTERS:
                start = len(self.children)
                try:
                    self.pair(runtime)
                except Exception as exc:
                    self.results.append({'runtime': runtime, 'case': 'NATIVE_EXECUTION', 'result': 'FAIL', 'error': str(exc)})
                    (self.root/f'{runtime}-failure.txt').write_text(traceback.format_exc())
                finally:
                    for process in reversed(self.children[start:]):
                        self.stop(process)
            complete = qualification_complete(self.results)
            machine_inventory = MachineRegistry.from_corpus(self.args.machines, [self.corpus])
            measures = sorted({(r['case'], k) for r in self.results for k in ('input', 'output') if k in r})
            agreement = [judge(case+'.'+field,
                {r['runtime']: r[field] for r in self.results if r['case'] == case and field in r},
                instances=VOTERS, registry=machine_inventory) for case, field in measures]
            write(self.root/'numeric-agreement.json', agreement)
            complete = complete and bool(agreement) and all(x['ok'] for x in agreement)
            self.record('ALL_FIVE_VOTERS_EXECUTED', complete)
        finally:
            for process in reversed(self.children):
                self.stop(process)
            write(self.root/'summary.json', {'milestone': 'V0.0.4', 'v003Closed': True, 'qualified': complete,
                'results': self.results, 'sourceProvenance': self.source_provenance,
                'domainAdmission': False, 'mqttWireQualification': False,
                'taskChildrenStopped': all(p.poll() is not None for p in self.children)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--machines', required=True, type=Path)
    for runtime in VOTERS:
        parser.add_argument('--'+runtime, required=True, type=Path)
    args = parser.parse_args()
    if os.environ.get('RE_FREE_PORTS') != 'true':
        parser.error('RE_FREE_PORTS=true required')
    for name in ('output', 'machines', *VOTERS):
        setattr(args, name, getattr(args, name).resolve())
    if args.output.exists() or shutil.disk_usage(args.output.parent).free < 1024**3:
        parser.error('New task directory and 1 GiB free required for the bounded native-only fixture')
    Lane(args).run()


if __name__ == '__main__':
    main()
