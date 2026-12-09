#!/usr/bin/env python3
"""All nominal asset templates -> actual native SC -> isolated native PE Sources.

Signed scripted model controls are not live MCP specialists or field authority.
No existing universe or accepted allocation is adopted. Existing C++ binary is
hashed, not freshly built; runtime state/PKI remain private and out of source.
"""
import argparse
from copy import deepcopy
from decimal import Decimal as D
import hashlib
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

CI=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CI/'scripts/lib'))
from bacnet_topology import NativeTopology,atomic
from bacnet_source_client import PEClient,rpm_reader
from tls_front import upstream_context
import re_pki


def run(repo,build,output,cpp,*,model_factory=None,additional_flow=None):
    output.mkdir(mode=0o700,parents=False,exist_ok=False)
    sys.path.insert(0,str(repo/'integration/realityengine'))
    from btm_simulator import Plant,signature,KINDS
    from provisioning import validate_manifest,SourceFleet,device_rows
    from surrogate_policy import verify
    verify(repo)
    manifest=validate_manifest(json.loads((repo/'integration/realityengine/all-assets-manifest.json').read_text()))
    source_files=['btm_simulator.py','asset_models.py','durable_plant.py','provisioning.py','all-assets-manifest.json']
    if additional_flow is not None:source_files+=['capability_policy.py','specialist_adapter.py','source_control.py','readback_recovery.py','mcp_control.py']
    source_pins={name:hashlib.sha256((repo/'integration/realityengine'/name).read_bytes()).hexdigest() for name in source_files}
    plant=Plant(manifest['plant']) if model_factory is None else model_factory(manifest,output)
    plant.step(1000);lock=threading.RLock();halt=threading.Event()
    topology=None;fleet=None;child=None;ticker=None;log=None;results=[]
    def passed(name,**extra):results.append({'case':name,'result':'PASS',**extra})
    openssl='/opt/homebrew/opt/openssl@3.5/bin/openssl'
    os.environ['PATH']=str(Path(openssl).parent)+':'+os.environ['PATH']
    os.environ['RE_PKI_DIR']=str(output/'pe-authority');re_pki.init()
    for name in ('asset-native-pe','asset-source-client'):re_pki.issue(name,'both',['localhost'],['127.0.0.1'],None)
    server=re_pki.paths('asset-native-pe');client=re_pki.paths('asset-source-client')
    native_pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(server['cert']).read_text())).hexdigest()
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    corpus=output/'empty-corpus';corpus.mkdir()
    env={**os.environ,**{'RE_TLS_'+k.upper():server[k] for k in ('ca','cert','key','crl')},
         'MACHINES_DIR':str(corpus),'PE_SOURCE_BOOTSTRAP':'none','LOCAL_AI_BOOTSTRAP':'false','MQTT_BROKER_HOST':'',
         'RE_ISRE_CAPTURE':'0','HTTP_WORKERS':'8','RE_FREE_PORTS':'true'}
    binary=cpp/'bin/perception_engine_server'
    pe=PEClient('https://127.0.0.1:'+str(port),upstream_context({k:client[k] for k in ('ca','cert','key','crl')}),native_pin)
    baseline=None
    try:
        log=(output/'native-pe.log').open('w')
        child=subprocess.Popen([str(binary),str(port),'https://127.0.0.1:1','https://127.0.0.1:1',str(corpus),'128'],cwd=cpp,env=env,stdout=log,stderr=subprocess.STDOUT)
        deadline=time.monotonic()+20
        while True:
            try:state=pe('GET','/api/state');break
            except (OSError,ValueError):
                if child.poll() is not None or time.monotonic()>deadline:raise ValueError('Owned native PE unavailable')
                time.sleep(.1)
        if len(state['assembledVector'])!=128 or state['sources']:raise ValueError('Nonempty native fixture; no adoption')
        foreign={'id':'outside-asset-fixture','sensorId':'outside-asset-fixture','name':'outside-asset-fixture','type':'sensor','origin':'fixture','active':False,'ttlMs':5000,'region':{'offset':127,'length':1}}
        pe('POST','/api/sources',foreign);baseline=pe('GET','/api/sources')['sources']
        passed('ISOLATED_TLS13_MTLS_NATIVE_PE_128_CELLS')
        topology=NativeTopology(manifest,build,output/'native',openssl,create=True)
        files={d['id']:topology.root/(d['id']+'.csv') for d in manifest['devices']}
        def publish():
            with lock:
                snap=plant.snapshot()
                for device in manifest['devices']:atomic(files[device['id']],device_rows(manifest,device,snap).encode())
        def tick():
            while not halt.is_set():publish();halt.wait(.1)
        publish();ticker=threading.Thread(target=tick,daemon=True);ticker.start();topology.start(files)
        native_reader=rpm_reader(build/'bacrpm',topology.environment('source-observer'),topology.root)
        # Explicit bounded RPM batches, avoiding dependence on large-APDU segmentation.
        def read(device,points):
            values={}
            for offset in range(0,len(points),4):values.update(native_reader(device,points[offset:offset+4]))
            return values
        fleet=SourceFleet(manifest,{d['id']:read for d in manifest['devices']},pe);fleet.provision()
        def observe():
            # Poll native observations only while the owned snapshot reaches
            # the device. Never retry PE writes or an actuation on failure.
            with lock:expected={p['sourceId']:D(p['value']) for p in plant.snapshot()['points']}
            publish();deadline=time.monotonic()+40;last=None
            while True:
                try:
                    for device in manifest['devices']:
                        mapping=fleet.bridges[device['id']].mapping['points']
                        data=read(device['deviceInstance'],mapping)
                        for point in device['points']:
                            value=D(data[point['instance']]['value']);want=expected[point['sourceId']]
                            if abs(value-want)>max(D('.00001'),abs(want)*D('.000002')):raise ValueError('Native snapshot not yet observed')
                    break
                except (OSError,ValueError) as error:
                    last=error
                    if time.monotonic()>deadline:raise ValueError('Native observation deadline exceeded: '+str(last))
                    time.sleep(.2)
            observed=fleet.collect()  # single attempt; failures stay failures
            for ident,value in observed['values'].items():
                if abs(D(value)-expected[ident])>max(D('.00001'),abs(expected[ident])*D('.000002')):raise ValueError('Native property read differs: '+ident)
            state=pe('GET','/api/state');vector=state['assembledVector']
            for device in manifest['devices']:
                for point in device['points']:
                    normalized=D(observed['values'][point['sourceId']])*D(point['scale'])+D(point['bias'])
                    if abs(D(str(vector[point['offset']]))-normalized)>D('.000001'):raise ValueError('Native PE Source value differs')
            return observed
        first=observe()
        if len(first['values'])!=sum(len(d['points']) for d in manifest['devices']):raise ValueError('Incomplete native asset inventory')
        passed('ALL_SIXTEEN_KINDS_ACTUAL_SC_RPM_AND_NATIVE_PE_SOURCES',modelKinds=len(KINDS),points=len(first['values']),devices=len(manifest['devices']))
        if abs(D(first['values'][manifest['runId']+'.pcc.net_import_kw'])-D('8.276896'))>D('.00002'):raise ValueError('Independent coupled PCC oracle differs')
        passed('INDEPENDENT_COUPLED_INITIAL_PCC_ORACLE',expectedKw='8.276896')
        key=os.urandom(32);counter=0
        def dispatch(asset,operation,value):
            nonlocal counter
            counter+=1;c={'intentId':'asset-model-'+str(counter),'runId':plant.profile['runId'],'assetId':asset,'operation':operation,'value':value,'issuedAtMs':0,'expiresAtMs':1000}
            with lock:plant.dispatch(c,signature(c,key),key,0)
        for a,op,v in [('evse','set_charge_kw','1'),('hvac','set_load_kw','0'),('pv','set_limit_fraction','.5'),('battery','dispatch_kw','3'),('thermal','dispatch_kw','-2')]:dispatch(a,op,v)
        with lock:plant.step(1000)
        changed=observe()
        if abs(D(changed['values'][manifest['runId']+'.pcc.net_import_kw'])-D('4.156724'))>D('.00002'):raise ValueError('Independent post-dispatch PCC oracle differs')
        passed('SIGNED_MULTI_ASSET_EFFECTS_READ_BACK_OVER_NATIVE_SC',expectedPccKw='4.156724')
        if additional_flow is not None:additional_flow(manifest=manifest,plant=plant,fleet=fleet,lock=lock,publish=publish,observe=observe,output=output)
        dispatch('ev','set_connected','0');dispatch('inverter','set_enabled','0')
        with lock:plant.step(1000)
        observe();passed('EV_SESSION_AND_INVERTER_DISABLE_READBACK')
        dispatch('breaker','set_closed','0')
        with lock:plant.step(1000);stored=next(p['value'] for p in plant.snapshot()['points'] if p['assetId']=='battery' and p['property']=='stored_kwh')
        publish();time.sleep(.3)
        try:fleet.collect()
        except ValueError:pass
        else:raise ValueError('Unqualified island quality did not fail closed')
        if any(s['active'] for s in pe('GET','/api/sources')['sources'] if s['id']!=foreign['id']):raise ValueError('Invalid quality did not deactivate every asset Source')
        with lock:plant.step(1000)
        if next(p['value'] for p in plant.snapshot()['points'] if p['assetId']=='battery' and p['property']=='stored_kwh')!=stored:raise ValueError('Disconnected battery drained')
        passed('BREAKER_DISCONNECT_INVALIDATES_ALL_SOURCES_WITHOUT_STORAGE_DRAIN')
        fleet.retire()
        if pe('GET','/api/sources')['sources']!=baseline:raise ValueError('Asset retirement changed foreign Source')
        passed('EXACT_OWNED_SOURCE_RETIREMENT_PRESERVES_FOREIGN_FIXTURE')
    finally:
        halt.set()
        if ticker:ticker.join(timeout=3)
        if fleet:
            try:fleet.retire()
            except Exception:results.append({'case':'CLEANUP_SOURCE_RETIREMENT','result':'FAIL'})
        if topology:topology.close()
        if child and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=10)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        if log:log.close()
        if any(hashlib.sha256((repo/'integration/realityengine'/name).read_bytes()).hexdigest()!=pin for name,pin in source_pins.items()):results.append({'case':'SOURCE_CHANGED_DURING_EXECUTION','result':'FAIL'})
        report={'kind':'ACTUAL_NATIVE_ALL_ASSET_NOMINAL_MODEL_COMPONENT','passed':len(results)==7 and all(r['result']=='PASS' for r in results),'results':results,
                'ciCommit':subprocess.check_output(['git','-C',str(CI),'rev-parse','HEAD'],text=True).strip(),
                'providerCommit':subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip(),
                'nativePEBinarySHA256':hashlib.sha256(binary.read_bytes()).hexdigest(),'nativePEFreshSourceBuild':False,
                'modelSourceSHA256':source_pins,
                'agentType':'SIGNED_SCRIPTED_MODEL_HARNESS_NOT_LIVE_MCP_SPECIALIST','wireObjects':'READ_ONLY_ANALOG_INPUTS_WITH_EXPLICIT_SEMANTIC_MAPPING',
                'allEngineQualification':False,'fullStandardsClassQualification':False,'domainAdmission':False}
        (output/'asset-model-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('Native asset-model qualification incomplete')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output','cpp'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(run(args.repo.resolve(),args.build.resolve(),args.output.absolute(),args.cpp.resolve()),indent=2))
