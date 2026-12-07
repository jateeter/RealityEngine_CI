#!/usr/bin/env python3
"""Actual isolated BACnet/SC → native C++ PE Sources → MCP dispatch/readback.

TEST_ONLY reduced-order simulation and scripted MCP agent client, not a model,
full FSGIM coverage, three-engine parity, operating approval or domain admission.
"""
import argparse
from contextlib import suppress
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI/'scripts/lib'))
from bacnet_source_client import PEClient, rpm_reader
from tls_front import server_context, upstream_context
import re_pki

EXPECTED_CASES = (
    'ISOLATED_NATIVE_PE_TLS13_MTLS',
    'EXPLICIT_SOURCES_PROVISIONED_INACTIVE',
    'MCP_INITIALIZATION_DISCOVERY_OVER_MTLS',
    'UNPINNED_PEER_AND_INVALID_ORIGIN_REFUSED',
    'BACNET_SC_VALUES_IN_ACTUAL_NATIVE_PE_ASSEMBLY',
    'EXPIRED_COMMAND_REFUSED_AFTER_RESERVATION',
    'ASSET_ENVELOPE_REFUSED_AFTER_RESERVATION',
    'PROTECTION_HOLD_REFUSED_AFTER_RESERVATION',
    'UNTRUSTED_AUTHORITY_AND_WRONG_OBSERVATION_REFUSED',
    'MCP_DISPATCH_RESERVED_APPLIED_AWAITING_READBACK',
    'REPLAY_AND_PRE_ACTUATION_READBACK_REFUSED',
    'WRONG_INTENT_READBACK_REFUSED',
    'UNREACHABLE_SC_DEVICE_READBACK_PENDING_AND_SOURCES_INACTIVE',
    'DISPATCH_REPLAY_AFTER_READ_FAILURE_REFUSED',
    'MISMATCHED_BACNET_READBACK_REMAINS_PENDING',
    'MCP_DISPATCH_BACNET_READBACK_NATIVE_PE_ACKNOWLEDGED',
    'REPEATED_ACK_OR_DISPATCH_REFUSED',
    'EXISTING_DOMAIN_INTENT_STORE_ACK_DURABLE',
    'ACTUAL_NATIVE_SOURCE_TTL_EXPIRY',
    'STALE_BACNET_QUALITY_FAILS_CLOSED',
    'OWNED_SOURCE_RETIREMENT_VERIFIED',
)


def all_cases_passed(results):
    return (tuple(row.get('case') for row in results) == EXPECTED_CASES
            and all(row.get('result') == 'PASS' for row in results))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def exercise(*, repo, build, output, environment, plant, lock, publish, stop, cpp, machines, additional_flow=None):
    sys.path.insert(0, str(repo/'integration/realityengine'))
    sys.path.insert(0, str(machines/'machine_factory/domains/energyInfrastructure/tools'))
    from btm_simulator import signature
    from source_control import SourceBridge, ReadbackControl
    from mcp_control import server, VERSION
    from command_intent_store import CommandIntentStore
    results = []
    def passed(name, **details):
        results.append({'case': name, 'result': 'PASS', **details})
    os.environ['RE_PKI_DIR'] = str(output/'service-pki')
    # Select the existing OpenSSL explicitly. macOS LibreSSL's default explicit
    # EC parameters are rejected by current strict certificate verification.
    os.environ['PATH'] = '/opt/homebrew/opt/openssl@3.5/bin:' + os.environ['PATH']
    re_pki.init()
    instance = str(uuid.uuid4())
    for name in ('native-pe', 'source-adapter', 'agent-control', 'scripted-agent', 'foreign-peer'):
        re_pki.issue(name, 'both', ['localhost'], ['127.0.0.1'], instance if name == 'native-pe' else None)
    def material(name):
        p = re_pki.paths(name)
        return {'RE_TLS_CA': p['ca'], 'RE_TLS_CERT': p['cert'],
                'RE_TLS_KEY': p['key'], 'RE_TLS_CRL': p['crl']}
    def tls_material(name):
        p = re_pki.paths(name)
        return {k: p[k] for k in ('ca', 'cert', 'key', 'crl')}
    native = material('native-pe')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); port = sock.getsockname()[1]
    corpus = output/'empty-corpus'; corpus.mkdir()
    env = {**os.environ, **native, 'MACHINES_DIR': str(corpus),
           'PE_SOURCE_BOOTSTRAP': 'none', 'LOCAL_AI_BOOTSTRAP': 'false',
           'MQTT_BROKER_HOST': '',
           'RE_ISRE_CAPTURE': '0', 'HTTP_WORKERS': '2', 'RE_FREE_PORTS': 'true'}
    # Existing native PE binary, hashed below. No shared engine is reset/stopped.
    binary = cpp/'bin/perception_engine_server'
    native_pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(native['RE_TLS_CERT']).read_text())).hexdigest()
    pe = PEClient('https://127.0.0.1:'+str(port), upstream_context(tls_material('source-adapter')), native_pin)
    log = (output/'native-pe.log').open('w')
    child = subprocess.Popen([str(binary), str(port), 'https://127.0.0.1:1',
                              'https://127.0.0.1:1', str(corpus), '16'],
                             env=env, cwd=cpp, stdout=log, stderr=subprocess.STDOUT)
    bridge = httpd = thread = None
    try:
        deadline = time.monotonic()+15
        while True:
            try:
                state = pe('GET', '/api/state'); break
            except (OSError, ValueError):
                if child.poll() is not None or time.monotonic() >= deadline:
                    raise ValueError('Isolated native PE unavailable; inspect native-pe.log')
                time.sleep(.1)
        if state['sources'] or len(state['assembledVector']) != 16:
            raise ValueError('Native fixture did not start empty')
        passed('ISOLATED_NATIVE_PE_TLS13_MTLS', tls=pe.tls)
        mapping = {'kind': 'TEST_ONLY_EXPLICIT_BACNET_SOURCE_ALLOCATION',
                   'syntheticOnly': True, 'domainAdmission': False,
                   'deviceInstance': 3900002, 'vectorDimension': 16,
                   'ttlMs': 1000, 'maxReadMs': 15000, 'points': []}
        for offset, name in enumerate(('pcc.net_import_kw', 'pv.active_power_kw', 'battery.active_power_kw')):
            mapping['points'].append({'sourceId': 'synthetic.bacnet.'+name,
                                      'objectType': 0, 'instance': offset+1, 'property': 85,
                                      'unit': 'kW', 'bacnetUnits': 'kilowatts', 'offset': offset,
                                      'scale': '.05', 'bias': '.5'})
        (output/'test-only-source-allocation.json').write_text(json.dumps(mapping, indent=2)+'\n')
        bridge = SourceBridge(mapping, rpm_reader(build/'bacrpm', environment('observer'), output), pe)
        bridge.provision()
        if any(s['active'] for s in pe('GET', '/api/sources')['sources']):
            raise ValueError('Provisioning activated an unobserved Source')
        passed('EXPLICIT_SOURCES_PROVISIONED_INACTIVE')
        if additional_flow is not None:
            additional_flow(repo=repo, build=build, output=output, environment=environment,
                            pe=pe, tls_material=tls_material, machines=machines)
        agent = material('scripted-agent')
        peer = hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(agent['RE_TLS_CERT']).read_text())).hexdigest()
        scope = hashlib.sha256(json.dumps(mapping, sort_keys=True).encode()).hexdigest()
        ledger = CommandIntentStore.create(output/'intent', scope)
        authority, actuator = os.urandom(32), os.urandom(32)
        control = ReadbackControl(bridge, plant, lock, publish, ledger, authority, actuator,
                                 plant.profile['runId'], peer, mapping['points'][2]['sourceId'],
                                 mapping['points'][0]['sourceId'])
        httpd = server(control, server_context(tls_material('agent-control')), peer)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True); thread.start()
        counter = 0
        ctx = upstream_context(tls_material('scripted-agent'))
        def rpc(method, params=None, *, context=ctx, origin=None, notification=False, endpoint_port=None):
            nonlocal counter
            counter += 1
            request = {'jsonrpc': '2.0', 'method': method}
            if not notification: request['id'] = counter
            if params is not None: request['params'] = params
            conn = http.client.HTTPSConnection('127.0.0.1', endpoint_port or httpd.server_port, context=context, timeout=35)
            try:
                headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
                           'MCP-Protocol-Version': VERSION}
                if origin is not None: headers['Origin'] = origin
                conn.request('POST', '/mcp', json.dumps(request), headers)
                response = conn.getresponse(); raw = response.read(1024*1024)
                if response.status != 200:
                    return {'httpStatus': response.status}
                obj = json.loads(raw)
                if obj.get('id') != counter or obj.get('jsonrpc') != '2.0':
                    raise ValueError('MCP correlation differs')
                return obj['result']
            finally:
                conn.close()
        def call(name, args, *, endpoint_port=None):
            return rpc('tools/call', {'name': name, 'arguments': args}, endpoint_port=endpoint_port)
        if rpc('initialize', {'protocolVersion': VERSION, 'capabilities': {},
                              'clientInfo': {'name': 'scripted-synthetic-agent', 'version': '1'}})['protocolVersion'] != VERSION:
            raise ValueError('MCP initialization failed')
        if rpc('notifications/initialized', notification=True)['httpStatus'] != 202:
            raise ValueError('MCP initialized notification failed')
        if len(rpc('tools/list')['tools']) != 3:
            raise ValueError('Unexpected MCP capabilities')
        passed('MCP_INITIALIZATION_DISCOVERY_OVER_MTLS')
        for options in ({'context': upstream_context(tls_material('foreign-peer'))},
                        {'origin': 'https://unauthorized.invalid'}):
            if rpc('tools/list', **options).get('httpStatus') != 403:
                raise ValueError('Unpinned peer or invalid Origin accepted')
        passed('UNPINNED_PEER_AND_INVALID_ORIGIN_REFUSED')
        observed = call('bacnet.observe', {})
        if observed['isError']: raise ValueError('Initial Source collection failed')
        state = pe('GET', '/api/state')
        (output/'native-state-before.json').write_text(json.dumps(state, indent=2)+'\n')
        if state['assembledVector'][:3] != [.65, .4, .5]:
            raise ValueError('Native assembled Source values differ')
        if any(s['origin'] != 'bacnet' or not s['active'] for s in state['sources']):
            raise ValueError('Native BACnet Sources not active')
        passed('BACNET_SC_VALUES_IN_ACTUAL_NATIVE_PE_ASSEMBLY', actual=state['assembledVector'][:3])
        # Each refusal gets an independent, existing single-use intent store.
        # No scope is reset and no durable behavior is added for these fixtures.
        for scenario, case in (
                ('expired', 'EXPIRED_COMMAND_REFUSED_AFTER_RESERVATION'),
                ('envelope', 'ASSET_ENVELOPE_REFUSED_AFTER_RESERVATION'),
                ('protection', 'PROTECTION_HOLD_REFUSED_AFTER_RESERVATION')):
            denied_scope = hashlib.sha256((scope + scenario).encode()).hexdigest()
            denied_ledger = CommandIntentStore.create(output/('intent-denied-'+scenario), denied_scope)
            denied_control = ReadbackControl(
                bridge, plant, lock, publish, denied_ledger, authority, actuator,
                plant.profile['runId'], peer, mapping['points'][2]['sourceId'],
                mapping['points'][0]['sourceId'])
            denied_server = server(denied_control, server_context(tls_material('agent-control')), peer)
            denied_thread = threading.Thread(target=denied_server.serve_forever, daemon=True)
            denied_thread.start()
            with lock:
                previous_trip = plant.assets['protection']['state'].get('tripped', False)
                receipts_before = json.dumps(plant.receipts, sort_keys=True)
                setpoint_before = plant.assets['battery']['state'].get('dispatch_kw', '0')
            try:
                if rpc('initialize', {'protocolVersion': VERSION, 'capabilities': {},
                                      'clientInfo': {'name': 'scripted-refusal-caller', 'version': '1'}},
                       endpoint_port=denied_server.server_port)['protocolVersion'] != VERSION:
                    raise ValueError('Refusal endpoint MCP initialization failed')
                if rpc('notifications/initialized', notification=True,
                       endpoint_port=denied_server.server_port).get('httpStatus') != 202:
                    raise ValueError('Refusal endpoint MCP notification failed')
                current = call('bacnet.observe', {})
                if current['isError']:
                    raise ValueError('Actuator-refusal fixture lacks fresh observations')
                now = int(time.time()*1000)
                denied_command = {
                    'intentId': 'denied-'+scenario, 'runId': plant.profile['runId'],
                    'assetId': 'battery', 'operation': 'dispatch_kw',
                    'value': '99' if scenario == 'envelope' else '3',
                    'issuedAtMs': now-1000 if scenario == 'expired' else now,
                    'expiresAtMs': now-100 if scenario == 'expired' else now+900}
                denied_grant = {
                    'command': denied_command, 'peerSHA256': peer,
                    'collectorEpoch': current['structuredContent']['collectorEpoch'],
                    'observationSequence': current['structuredContent']['sequence']}
                if scenario == 'protection':
                    with lock: plant.assets['protection']['state']['tripped'] = True
                rejected = call('bacnet.dispatch',
                                {'grant': denied_grant, 'signature': signature(denied_grant, authority)},
                                endpoint_port=denied_server.server_port)
                if (not rejected['isError'] or denied_ledger.inspect()['state'] != 'PENDING'
                        or denied_ledger.command() != denied_grant or denied_control.pending is not None):
                    raise ValueError('Actuator refusal did not retain the consumed pending intent')
                with lock:
                    plant.assets['protection']['state']['tripped'] = previous_trip
                publish()
                if (not call('bacnet.readback', {'intentId': denied_command['intentId']},
                             endpoint_port=denied_server.server_port)['isError']
                        or denied_ledger.inspect()['state'] != 'PENDING'):
                    raise ValueError('Refused actuator command acquired a completion receipt')
                # A new owner signature, current observation and now-safe value
                # must still not reuse the already consumed intent slot.
                current = call('bacnet.observe', {})
                if current['isError']:
                    raise ValueError('Consumed-slot check lacks fresh observations')
                now = int(time.time()*1000)
                retry_grant = {
                    'command': {**denied_command, 'value': '3', 'issuedAtMs': now, 'expiresAtMs': now+900},
                    'peerSHA256': peer, 'collectorEpoch': current['structuredContent']['collectorEpoch'],
                    'observationSequence': current['structuredContent']['sequence']}
                if (not call('bacnet.dispatch',
                             {'grant': retry_grant, 'signature': signature(retry_grant, authority)},
                             endpoint_port=denied_server.server_port)['isError']
                        or denied_ledger.command() != denied_grant
                        or denied_ledger.inspect()['state'] != 'PENDING'):
                    raise ValueError('New authorization reused a consumed actuator-refusal slot')
                with lock:
                    if (json.dumps(plant.receipts, sort_keys=True) != receipts_before
                            or plant.assets['battery']['state'].get('dispatch_kw', '0') != setpoint_before):
                        raise ValueError('Actuator refusal or retry changed plant command state')
                passed(case, intentState='PENDING', actuationReceiptsUnchanged=True,
                       readbackRefused=True, newlySignedRetryRefused=True)
            finally:
                with lock:
                    plant.assets['protection']['state']['tripped'] = previous_trip
                publish()
                denied_server.shutdown(); denied_server.server_close()
                denied_thread.join(timeout=2)
        observed = call('bacnet.observe', {})
        if observed['isError']:
            raise ValueError('Main dispatch lacks qualified observations after refusal fixtures')
        command = {'intentId': 'mcp-storage-one', 'runId': plant.profile['runId'],
                   'assetId': 'battery', 'operation': 'dispatch_kw', 'value': '3',
                   'issuedAtMs': int(time.time()*1000), 'expiresAtMs': int(time.time()*1000)+900}
        grant = {'command': command, 'peerSHA256': peer,
                 'collectorEpoch': observed['structuredContent']['collectorEpoch'],
                 'observationSequence': observed['structuredContent']['sequence']}
        if not call('bacnet.dispatch', {'grant': grant, 'signature': '0'*64})['isError'] or ledger.inspect() is not None:
            raise ValueError('Unsigned intent reached durable reservation')
        changed = {**grant, 'observationSequence': grant['observationSequence']+1}
        if not call('bacnet.dispatch', {'grant': changed, 'signature': signature(changed, authority)})['isError']:
            raise ValueError('Wrong observation revision accepted')
        passed('UNTRUSTED_AUTHORITY_AND_WRONG_OBSERVATION_REFUSED')
        args = {'grant': grant, 'signature': signature(grant, authority)}
        dispatch = call('bacnet.dispatch', args)
        if dispatch['isError'] or dispatch['structuredContent']['status'] != 'PENDING_BACNET_READBACK' or ledger.inspect()['state'] != 'PENDING':
            raise ValueError('Dispatch did not remain durably pending')
        passed('MCP_DISPATCH_RESERVED_APPLIED_AWAITING_READBACK')
        if not call('bacnet.dispatch', args)['isError']:
            raise ValueError('Repeated dispatch was accepted')
        try: control.confirm(command['intentId'])
        except ValueError: pass
        else: raise ValueError('Pre-actuation observation acknowledged dispatch')
        passed('REPLAY_AND_PRE_ACTUATION_READBACK_REFUSED')
        if (not call('bacnet.readback', {'intentId': 'different-intent'})['isError']
                or ledger.inspect()['state'] != 'PENDING'):
            raise ValueError('Readback acknowledged the wrong intent')
        passed('WRONG_INTENT_READBACK_REFUSED')
        # Actual native SC request to an absent device in this task-owned hub.
        # This is a named routing fault, not a mocked timeout or PKI bypass.
        healthy_reader = bridge.reader
        read_failures = []
        def unreachable_device(device, points):
            try:
                return healthy_reader(device + 1000, points)
            except Exception as error:
                read_failures.append(type(error).__name__)
                raise
        with lock:
            applied_before_fault = json.dumps(plant.receipts, sort_keys=True)
        bridge.reader = unreachable_device
        try:
            interrupted = call('bacnet.readback', {'intentId': command['intentId']})
            sources = pe('GET', '/api/sources')['sources']
            if (not interrupted['isError'] or len(read_failures) != 1
                    or ledger.inspect()['state'] != 'PENDING'
                    or bridge.latest is not None or any(s['active'] for s in sources)):
                raise ValueError('Failed SC readback did not invalidate Sources and preserve PENDING')
            passed('UNREACHABLE_SC_DEVICE_READBACK_PENDING_AND_SOURCES_INACTIVE',
                   nativeReadFailure=read_failures[0], attempts=1)
            if not call('bacnet.dispatch', args)['isError']:
                raise ValueError('Readback failure permitted command replay')
            with lock:
                if json.dumps(plant.receipts, sort_keys=True) != applied_before_fault:
                    raise ValueError('Readback fault or replay altered actuator receipts')
            passed('DISPATCH_REPLAY_AFTER_READ_FAILURE_REFUSED')
        finally:
            bridge.reader = healthy_reader
        # Deliberately disturb the plant to prove a fresh but mismatched actual
        # BACnet readback cannot acknowledge; preserve PENDING for reconciliation.
        with lock: plant.assets['pv']['parameters']['rated_kw'] = '3'
        publish()
        mismatch = call('bacnet.readback', {'intentId': command['intentId']})
        if not mismatch['isError'] or ledger.inspect()['state'] != 'PENDING':
            raise ValueError('Mismatched readback acknowledged intent')
        passed('MISMATCHED_BACNET_READBACK_REMAINS_PENDING')
        with lock: plant.assets['pv']['parameters']['rated_kw'] = '2'
        publish()
        completed = call('bacnet.readback', {'intentId': command['intentId']})
        if completed['isError'] or ledger.inspect()['state'] != 'ACKNOWLEDGED':
            raise ValueError('Matching BACnet readback failed acknowledgement')
        state = pe('GET', '/api/state')
        if state['assembledVector'][:3] != [.5, .4, .35]:
            raise ValueError('Post-dispatch native Source assembly differs')
        receipt = completed['structuredContent']
        (output/'mcp-readback-receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
        passed('MCP_DISPATCH_BACNET_READBACK_NATIVE_PE_ACKNOWLEDGED', actual=state['assembledVector'][:3])
        acknowledged_before = ledger.inspect()
        if (not call('bacnet.readback', {'intentId': command['intentId']})['isError']
                or not call('bacnet.dispatch', args)['isError']
                or ledger.inspect() != acknowledged_before):
            raise ValueError('Terminal ACK was changed or reused')
        with lock:
            if json.dumps(plant.receipts, sort_keys=True) != applied_before_fault:
                raise ValueError('Reconciliation or terminal replay reapplied the actuator')
        passed('REPEATED_ACK_OR_DISPATCH_REFUSED')
        if CommandIntentStore(output/'intent', scope).inspect()['state'] != 'ACKNOWLEDGED':
            raise ValueError('Acknowledgement not durable after reopening')
        passed('EXISTING_DOMAIN_INTENT_STORE_ACK_DURABLE')
        time.sleep(1.2)
        if any(s['active'] for s in pe('GET', '/api/sources')['sources']):
            raise ValueError('Native Source TTL did not expire')
        passed('ACTUAL_NATIVE_SOURCE_TTL_EXPIRY')
        stop.set(); time.sleep(3)
        if not call('bacnet.observe', {})['isError']:
            raise ValueError('Stale publisher accepted')
        if any(s['active'] for s in pe('GET', '/api/sources')['sources']):
            raise ValueError('Bad BACnet quality retained active Sources')
        passed('STALE_BACNET_QUALITY_FAILS_CLOSED')
        bridge.retire()
        if pe('GET', '/api/sources')['sources']:
            raise ValueError('Owned Source retirement incomplete')
        passed('OWNED_SOURCE_RETIREMENT_VERIFIED')
    finally:
        if httpd:
            httpd.shutdown(); httpd.server_close()
        if thread: thread.join(timeout=2)
        if bridge:
            with suppress(Exception): bridge.retire()
        child.terminate()
        try: child.wait(timeout=5)
        except subprocess.TimeoutExpired: child.kill(); child.wait(timeout=5)
        log.close()
        report = {'kind': 'TEST_ONLY_ACTUAL_SC_NATIVE_PE_MCP_READBACK_COMPONENT',
                  'passed': all_cases_passed(results), 'results': results,
                  'expectedCases': list(EXPECTED_CASES),
                  'nativePEBinarySHA256': hashlib.sha256(binary.read_bytes()).hexdigest(),
                  'nativePEBuildProvenance': 'EXISTING_LOCAL_BINARY_NOT_FRESH_SOURCE_BUILD',
                  'nativePEListener': 'EXISTING_NATIVE_SERVER_WILDCARD_BIND_WITH_PRIVATE_CA_MTLS',
                  'nativePEIngressVerified': all_cases_passed(results),
                  'mcpDispatchReadbackVerified': all_cases_passed(results),
                  'agentType': 'SCRIPTED_MCP_CLIENT_NOT_LLM', 'syntheticOnly': True,
                  'threeEngineParityVerified': False, 'productionAllocationActivated': False,
                  'existingOperatingServiceIntegrated': False,
                  'fullBehindMeterSimulationVerified': False, 'domainAdmission': False}
        (output/'source-readback-report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'build', 'output', 'cpp', 'machines'):
        p.add_argument('--'+name, type=Path, required=True)
    a = p.parse_args()
    component = load(CI/'scripts/test-bacnet-btm.py', 'bacnet_component')
    def flow(**kw): return exercise(**kw, cpp=a.cpp.resolve(), machines=a.machines.resolve())
    component.run(a.repo, a.build, a.output, flow)
    report = json.loads((a.output/'source-readback-report.json').read_text())
    print(json.dumps(report, indent=2))
    if not report['passed']: raise SystemExit(1)
