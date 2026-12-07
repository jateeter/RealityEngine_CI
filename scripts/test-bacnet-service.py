#!/usr/bin/env python3
"""Abrupt managed-provider restart against actual native SC and an isolated PE.

The caller is a scripted owner fixture, not a live specialist. Existing engine
binary provenance and admission limits remain those of the enclosing test.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import ssl
import select
import subprocess
import sys
import time

CI=Path(__file__).resolve().parents[1]
CHILD=r'''
import json,sys,time,hashlib
from pathlib import Path
cfg=json.loads(Path(sys.argv[1]).read_text())
sys.path.insert(0,cfg['ci']+'/scripts/lib');sys.path.insert(0,cfg['repo']+'/integration/realityengine')
sys.path.insert(0,cfg['machines']+'/machine_factory/domains/energyInfrastructure/tools')
from bacnet_provider_service import ProviderService
from bacnet_source_client import PEClient
from tls_front import upstream_context,server_context
from command_intent_store import CommandIntentStore
from mcp_control import server
from btm_simulator import signature
pe=PEClient(cfg['peUrl'],upstream_context(cfg['adapter']),cfg['pePin'])
service=ProviderService(cfg['manifest'],cfg['build'],cfg['state'],cfg['openssl'],pe,cfg['peer'],CommandIntentStore,
                        create=cfg['create'],expected_owner=cfg.get('owner'))
service.start(server,server_context(cfg['control']),cfg['peer'])
print(json.dumps({'owner':service.owner,'ready':service.status()['ready']}),flush=True)
try:
 for line in sys.stdin:
  try:
   request=json.loads(line);op=request['op']
   if op=='observe':value=service.bridge.collect()
   elif op=='dispatch':
    observation=service.bridge.fresh();now=int(time.time()*1000)
    grant={'command':{'intentId':'service-crash-intent','runId':cfg['manifest']['runId'],'assetId':'battery','operation':'dispatch_kw',
                     'value':'3','issuedAtMs':now,'expiresAtMs':now+900},'peerSHA256':cfg['peer'],
           'collectorEpoch':observation['collectorEpoch'],'observationSequence':observation['sequence']}
    value=service.control.dispatch({'grant':grant,'signature':signature(grant,(Path(cfg['state'])/'authority.key').read_bytes())},cfg['peer'])
   elif op=='readback':
    service.control.prepare_readback('service-crash-intent');service.bridge.collect();value=service.control.confirm('service-crash-intent')
   elif op=='applied':
    with service.lock:value=service.model.applied_receipt('service-crash-intent')
   elif op=='status':value=service.status()
   elif op=='close':service.close();print(json.dumps({'ok':True,'value':service.errors}),flush=True);break
   else:raise ValueError('Unknown fixture command')
   print(json.dumps({'ok':True,'value':value}),flush=True)
  except Exception as error:
   print(json.dumps({'ok':False,'error':type(error).__name__+': '+str(error)}),flush=True)
finally:service.close()
'''


def exercise_service(*,repo,build,output,environment,pe,tls_material,machines):
    manifest=json.loads((repo/'integration/realityengine/two-device-manifest.json').read_text())
    for d in manifest['devices']:
        for p in d['points']:p['offset']+=6
    baseline=pe('GET','/api/sources')['sources']
    peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(tls_material('scripted-agent')['cert']).read_text())).hexdigest()
    cfg={'ci':str(CI),'repo':str(repo),'machines':str(machines),'build':str(build),
         'manifest':manifest,'state':str(output/'managed-provider'),'openssl':'/opt/homebrew/opt/openssl@3.5/bin/openssl',
         'peUrl':pe.url.geturl(),'pePin':pe.expected_peer_sha256,'peer':peer,'adapter':tls_material('source-adapter'),
         'control':tls_material('agent-control'),'create':True}
    child=None;logs=[];results=[]
    def read_line(p,timeout=90):
        if not select.select([p.stdout],[],[],timeout)[0]:raise TimeoutError("Provider fixture response timed out")
        return p.stdout.readline()
    def start():
        path=output/'provider-fixture-config.json';path.write_text(json.dumps(cfg));path.chmod(0o600)
        log=(output/('provider-'+str(len(logs))+'.log')).open('w');logs.append(log)
        p=subprocess.Popen([sys.executable,'-u','-c',CHILD,str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                           stderr=log,text=True)
        ready=read_line(p)
        if not ready:raise ValueError('Provider failed before readiness; inspect provider log')
        value=json.loads(ready)
        if not value['ready']:raise ValueError('Provider readiness unqualified')
        return p,value
    def call(op):
        child.stdin.write(json.dumps({'op':op})+'\n');child.stdin.flush()
        raw=read_line(child)
        if not raw:raise ValueError('Provider exited during '+op)
        response=json.loads(raw)
        if not response['ok']:raise ValueError(response['error'])
        return response['value']
    def passed(case):results.append({'case':case,'result':'PASS'})
    try:
        child,ready=start();cfg['owner']=ready['owner'];cfg['create']=False
        passed('MANAGED_SERVICE_NATIVE_SC_SOURCE_READINESS')
        call('observe');pending=call('dispatch')
        if pending['status']!='PENDING_BACNET_READBACK':raise ValueError('Dispatch prematurely completed')
        original=call('applied')
        if not original:raise ValueError('No committed applied receipt')
        passed('COMMITTED_ACTUATION_REMAINS_PENDING_READBACK')
        child.kill();child.wait(timeout=5)
        deadline=time.monotonic()+6
        # Native watchdogs must release their owned sockets before recovery.
        while time.monotonic()<deadline:
            logs_text=''.join(p.read_text() for p in (output/'managed-provider/native').glob('*.log'))
            if logs_text.count('BACnet supervisor owner is no longer present')>=3:break
            time.sleep(.1)
        else:raise ValueError('Native children did not record supervisor death')
        child,ready=start()
        if ready['owner']!=cfg['owner']:raise ValueError('Recovery adopted different owner')
        if call('applied')!=original:raise ValueError('Recovery repeated or changed actuation')
        passed('SIGKILL_RECOVERY_REUSES_COMMITTED_EFFECT_AND_ENROLLED_SOURCES')
        receipt=call('readback')
        if receipt['status']!='ACKNOWLEDGED_BY_BACNET_READBACK':raise ValueError('Fresh readback did not ACK')
        if call('applied')!=original:raise ValueError('Readback repeated actuation')
        passed('FRESH_NATIVE_READBACK_ACK_AFTER_PROCESS_RECOVERY')
        status=call('status')
        if status['controlIntents'][0]['phase']!='ACKNOWLEDGED':raise ValueError('ACK was not persisted')
        errors=call('close');child.wait(timeout=10)
        if errors:raise ValueError('Provider reported lifecycle errors: '+str(errors))
        child=None
        if pe('GET','/api/sources')['sources']!=baseline:raise ValueError('Shutdown changed foreign Sources')
        passed('SERVICE_SHUTDOWN_RETIRES_ONLY_OWNED_SOURCES')
    finally:
        if child and child.poll() is None:
            child.terminate();child.wait(timeout=5)
        for log in logs:log.close()
        report={'kind':'ACTUAL_MANAGED_BACNET_SERVICE_RECOVERY','passed':len(results)==5,'results':results,
                'syntheticOnly':True,'domainAdmission':False,'allEngineQualification':False,'liveSpecialists':False}
        (output/'service-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('Managed recovery coverage incomplete')


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output','cpp','machines'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();loop=load(CI/'scripts/test-bacnet-source-readback.py','source_loop');component=load(CI/'scripts/test-bacnet-btm.py','component')
    def flow(**kw):return loop.exercise(**kw,cpp=a.cpp.resolve(),machines=a.machines.resolve(),additional_flow=exercise_service)
    component.run(a.repo,a.build,a.output,flow)
    print((a.output/'service-report.json').read_text())
