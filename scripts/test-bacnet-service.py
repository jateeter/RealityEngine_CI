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
   elif op in ('dispatch','dispatch-unapplied'):
    observation=service.bridge.fresh();now=int(time.time()*1000)
    grant={'command':{'intentId':'service-unapplied-intent' if op=='dispatch-unapplied' else 'service-crash-intent','runId':cfg['manifest']['runId'],'assetId':'battery','operation':'dispatch_kw',
                     'value':'99' if op=='dispatch-unapplied' else '3','issuedAtMs':now,'expiresAtMs':now+900},'peerSHA256':cfg['peer'],
           'collectorEpoch':observation['collectorEpoch'],'observationSequence':observation['sequence']}
    value=service.control.dispatch({'grant':grant,'signature':signature(grant,(Path(cfg['state'])/'authority.key').read_bytes())},cfg['peer'])
   elif op=='readback':
    service.control.prepare_readback('service-crash-intent');service.bridge.collect();value=service.control.confirm('service-crash-intent')
   elif op=='unapplied-readback':
    service.control.prepare_readback('service-unapplied-intent');value={'unexpected':True}
   elif op=='owner-abandon':
    with service.bridge.lock,service.lock:
     now=int(time.time()*1000)
     decision={**service.journal.reconciliation_snapshot('service-unapplied-intent'),
               'peerSHA256':cfg['peer'],'issuedAtMs':now,'expiresAtMs':now+30000,
               'reason':'Explicit scripted TEST_ONLY owner abandons verified unapplied reservation'}
     key=(Path(cfg['state'])/'authority.key').read_bytes()
     value=service.control.abandon_unapplied({'decision':decision,'signature':signature(decision,key)},cfg['peer'])
   elif op=='abandoned-row':
    with service.lock:
     row=service.journal.lookup('service-unapplied-intent')
     value={'phase':row['phase'],'ledger':service.journal.ledger_for(row).inspect(),
            'applied':service.model.applied_receipt('service-unapplied-intent')}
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
    def call(op,expect_refusal=False):
        child.stdin.write(json.dumps({'op':op})+'\n');child.stdin.flush()
        raw=read_line(child)
        if not raw:raise ValueError('Provider exited during '+op)
        response=json.loads(raw)
        if expect_refusal:
            if response['ok']:raise ValueError('Expected explicit provider refusal: '+op)
            return response['error']
        if not response['ok']:raise ValueError(response['error'])
        return response['value']
    def passed(case):results.append({'case':case,'result':'PASS'})
    try:
        child,ready=start();cfg['owner']=ready['owner'];cfg['create']=False
        passed('MANAGED_SERVICE_NATIVE_SC_SOURCE_READINESS')
        call('observe')
        call('dispatch-unapplied',expect_refusal=True)
        call('unapplied-readback',expect_refusal=True)
        passed('UNAPPLIED_RESERVATION_HAS_NO_FALSE_READBACK_ACK')
        result=call('owner-abandon')
        if result['status']!='ABANDONED_UNAPPLIED' or result['acknowledged'] or result['effectReapplied']:
            raise ValueError('Owner abandonment falsely acknowledged or applied effect')
        row=call('abandoned-row')
        if row['phase']!='ABANDONED_UNAPPLIED' or row['ledger']['state']!='PENDING' or row['applied'] is not None:
            raise ValueError('Original consumed ledger or unapplied state changed')
        passed('SIGNED_OWNER_ABANDONMENT_PRESERVES_CONSUMED_PENDING_LEDGER')
        call('observe');call('dispatch-unapplied',expect_refusal=True)
        passed('ABANDONED_INTENT_REPLAY_REFUSED')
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
        abandoned=call('abandoned-row')
        if abandoned['phase']!='ABANDONED_UNAPPLIED' or abandoned['ledger']['state']!='PENDING' or abandoned['applied'] is not None:
            raise ValueError('Restart lost owner resolution or falsely acknowledged old intent')
        passed('OWNER_UNAPPLIED_RESOLUTION_PERSISTS_ACROSS_SUPERVISOR_RESTART')
        if call('applied')!=original:raise ValueError('Recovery repeated or changed actuation')
        passed('SIGKILL_RECOVERY_REUSES_COMMITTED_EFFECT_AND_ENROLLED_SOURCES')
        receipt=call('readback')
        if receipt['status']!='ACKNOWLEDGED_BY_BACNET_READBACK':raise ValueError('Fresh readback did not ACK')
        if call('applied')!=original:raise ValueError('Readback repeated actuation')
        passed('FRESH_NATIVE_READBACK_ACK_AFTER_PROCESS_RECOVERY')
        status=call('status')
        committed=next(row for row in status['controlIntents'] if row['intentId']=='service-crash-intent')
        if committed['phase']!='ACKNOWLEDGED':raise ValueError('ACK was not persisted')
        errors=call('close');child.wait(timeout=10)
        if errors:raise ValueError('Provider reported lifecycle errors: '+str(errors))
        child=None
        cleanup=json.loads((output/'managed-provider/source-cleanup-receipt.json').read_text())
        if (cleanup['ownerId']!=cfg['owner'] or cleanup['ownedSourcesAbsent'] is not True
                or cleanup['producerQuiesced'] is not True
                or cleanup['serviceRetirementAuthorized'] is not False
                or cleanup['covSubscriptionsUsed'] is not False):
            raise ValueError('Guarded scoped cleanup receipt missing or inconsistent')
        if pe('GET','/api/sources')['sources']!=baseline:raise ValueError('Shutdown changed foreign Sources')
        passed('SERVICE_SHUTDOWN_RETIRES_ONLY_OWNED_SOURCES')
    finally:
        if child and child.poll() is None:
            child.terminate();child.wait(timeout=5)
        for log in logs:log.close()
        report={'kind':'ACTUAL_MANAGED_BACNET_SERVICE_RECOVERY','passed':len(results)==9,'results':results,
                'syntheticOnly':True,'domainAdmission':False,'allEngineQualification':False,'liveSpecialists':False}
        (output/'service-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('Managed recovery coverage incomplete')



def exercise_operator(*,repo,build,output,environment,pe,tls_material,machines):
    """Actual foreground operator process with owner-bound status/stop, no PID kill."""
    manifest=json.loads((repo/'integration/realityengine/two-device-manifest.json').read_text())
    for device in manifest['devices']:
        for point in device['points']:point['offset']+=6
    baseline=pe('GET','/api/sources')['sources']
    peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(tls_material('scripted-agent')['cert']).read_text())).hexdigest()
    cfg={'kind':'TEST_ONLY_MANAGED_BACNET_PROVIDER_CONFIG','syntheticOnly':True,
         'nativePeScope':'OWNED_ISOLATED_NATIVE_PE_ONLY','repo':str(repo),'build':str(build),
         'machines':str(machines),'manifest':manifest,'state':str(output/'operator-provider'),
         'openssl':'/opt/homebrew/opt/openssl@3.5/bin/openssl','peUrl':pe.url.geturl(),
         'pePin':pe.expected_peer_sha256,'peer':peer,'adapter':tls_material('source-adapter'),
         'control':tls_material('agent-control'),'create':True}
    path=output/'operator-fixture-config.json';path.write_text(json.dumps(cfg));path.chmod(0o600)
    results=[];child=None
    with (output/'operator-process.log').open('w') as log:
        try:
            child=subprocess.Popen([sys.executable,str(CI/'scripts/bacnet-service.py'),'run','--config',str(path)],
                                   stdout=subprocess.PIPE,stderr=log,text=True)
            if not select.select([child.stdout],[],[],90)[0]:raise TimeoutError('Operator readiness timeout')
            ready=json.loads(child.stdout.readline());owner=ready['ownerId']
            if ready['ready'] is not True:raise ValueError('Operator not ready')
            results.append({'case':'OPERATOR_RUN_NATIVE_SOURCE_READINESS','result':'PASS'})
            base=[sys.executable,str(CI/'scripts/bacnet-service.py')]
            status=subprocess.run([*base,'status','--state',cfg['state'],'--owner',owner],capture_output=True,text=True,timeout=10)
            if status.returncode or not json.loads(status.stdout)['status']['ready']:raise ValueError('Live operator status failed')
            wrong=subprocess.run([*base,'stop','--state',cfg['state'],'--owner','wrong-owner'],capture_output=True,text=True,timeout=10)
            if wrong.returncode==0 or child.poll() is not None:raise ValueError('Foreign owner stopped provider')
            results.append({'case':'OPERATOR_STATUS_AND_FOREIGN_STOP_REFUSAL','result':'PASS'})
            stop=subprocess.run([*base,'stop','--state',cfg['state'],'--owner',owner],capture_output=True,text=True,timeout=10)
            if stop.returncode or not json.loads(stop.stdout)['stopRequested']:raise ValueError('Owned stop request refused')
            child.wait(timeout=45)
            if child.returncode or pe('GET','/api/sources')['sources']!=baseline:raise ValueError('Owned stop did not retire exact Sources')
            stale=subprocess.run([*base,'status','--state',cfg['state'],'--owner',owner],capture_output=True,text=True,timeout=10)
            if stale.returncode==0:raise ValueError('Stopped operator returned stale healthy status')
            results.append({'case':'OPERATOR_OWNED_STOP_RETIREMENT_AND_STALE_STATUS_REFUSAL','result':'PASS'})
            # Exercise the same helpers called by startUniverse/stopUniverse,
            # against this explicitly owned isolated PE, not an accepted domain.
            cfg['state']=str(output/'universe-managed-provider')
            cfg['controlProfile']='PER_ASSET_NOMINAL_V1'
            path=output/'universe-managed-config.json';path.write_text(json.dumps(cfg));path.chmod(0o600)
            receipt=output/'universe-ownership'/'provider.json'
            client=tls_material('scripted-agent')
            env={**os.environ,'CI_DIR':str(CI),'BACNET_ENABLED':'true','BACNET_REPO_DIR':str(repo),
                 'BACNET_MANAGED_CONFIG':str(path),'BACNET_OWNERSHIP_FILE':str(receipt),
                 'BACNET_PYTHON':sys.executable,'BACNET_MCP_URL':'','DRY_RUN':'false',
                 'BACNET_CA_FILE':client['ca'],'BACNET_CLIENT_CERT_FILE':client['cert'],
                 'BACNET_CLIENT_KEY_FILE':client['key']}
            bash='/opt/homebrew/bin/bash' if Path('/opt/homebrew/bin/bash').is_file() else '/bin/bash'
            start=subprocess.run([bash,'-c','source "$CI_DIR/scripts/lib/bacnet-provider.sh"; bacnet_prepare && bacnet_start_managed'],
                                 env=env,capture_output=True,text=True,timeout=120)
            if start.returncode:raise ValueError('Universe managed start failed: '+start.stderr[-1500:])
            ownership=json.loads(receipt.read_text())
            if ownership['phase']!='READY':raise ValueError('Universe did not record provider readiness')
            results.append({'case':'UNIVERSE_MANAGED_HELPER_STARTS_AND_PROBES_OWNED_PROVIDER','result':'PASS'})
            from capability_policy import CapabilityPolicy
            binding=json.loads((Path(cfg['state'])/'provider-identity.json').read_text())
            if binding.get('controlPolicySHA256')!=CapabilityPolicy(manifest).sha256:raise ValueError('Explicit managed profile not durably bound')
            results.append({'case':'MANAGED_PER_ASSET_PROFILE_POLICY_DURABLY_BOUND','result':'PASS'})
            foreign={**ownership,'ownerId':'foreign-owner'};fake=receipt.parent/'foreign.json'
            fake.write_text(json.dumps(foreign));fake.chmod(0o600)
            rejected=subprocess.run([sys.executable,str(CI/'scripts/lib/bacnet_universe.py'),'stop','--receipt',str(fake)],
                                    capture_output=True,text=True,timeout=10)
            healthy=subprocess.run([*base,'status','--state',cfg['state'],'--owner',ownership['ownerId']],
                                   capture_output=True,text=True,timeout=10)
            if rejected.returncode==0 or healthy.returncode or not json.loads(healthy.stdout)['status']['ready']:
                raise ValueError('Foreign receipt stopped or invalidated managed provider')
            results.append({'case':'UNIVERSE_STOP_REFUSES_FOREIGN_OWNER_RECEIPT','result':'PASS'})
            stop=subprocess.run([bash,'-c','source "$CI_DIR/scripts/lib/bacnet-provider.sh"; bacnet_stop_managed'],
                                env=env,capture_output=True,text=True,timeout=60)
            if (stop.returncode or json.loads(receipt.read_text())['phase']!='STOPPED'
                    or pe('GET','/api/sources')['sources']!=baseline):raise ValueError('Universe stop retirement not confirmed')
            cleanup=json.loads((Path(cfg['state'])/'source-cleanup-receipt.json').read_text())
            if (cleanup['ownerId']!=ownership['ownerId'] or cleanup['ownedSourcesAbsent'] is not True
                    or cleanup['producerQuiesced'] is not True
                    or cleanup['serviceRetirementAuthorized'] is not False):
                raise ValueError('Managed stop lacks verified scoped cleanup receipt')
            results.append({'case':'UNIVERSE_STOP_CONFIRMS_EXACT_OWNED_SOURCE_RETIREMENT','result':'PASS'})
            downgrade={k:v for k,v in cfg.items() if k!='controlProfile'}
            downgrade.update(create=False,owner=ownership['ownerId'])
            downgrade_path=output/'operator-downgrade-config.json';downgrade_path.write_text(json.dumps(downgrade));downgrade_path.chmod(0o600)
            denied=subprocess.run([*base,'run','--config',str(downgrade_path)],capture_output=True,text=True,timeout=30)
            if denied.returncode==0 or 'Existing control profile differs' not in denied.stderr or pe('GET','/api/sources')['sources']!=baseline:raise ValueError('Existing control policy silently downgraded or touched Sources')
            results.append({'case':'MANAGED_CONTROL_PROFILE_DOWNGRADE_REFUSED_WITHOUT_SOURCE_EFFECT','result':'PASS'})

        finally:
            receipt=output/'universe-ownership'/'provider.json'
            if receipt.exists() and json.loads(receipt.read_text()).get('phase')=='READY':
                subprocess.run([sys.executable,str(CI/'scripts/lib/bacnet_universe.py'),'stop','--receipt',str(receipt)],capture_output=True,text=True,timeout=60)
            if child and child.poll() is None:child.terminate();child.wait(timeout=45)
            report={'kind':'ACTUAL_NATIVE_BACNET_OPERATOR_LIFECYCLE','passed':len(results)==8,
                    'results':results,'domainAdmission':False,'allEngineQualification':False,'liveSpecialists':False}
            (output/'operator-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('Operator lifecycle incomplete')


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output','cpp','machines'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();loop=load(CI/'scripts/test-bacnet-source-readback.py','source_loop');component=load(CI/'scripts/test-bacnet-btm.py','component')
    def managed_flows(**kw):
        exercise_service(**kw);exercise_operator(**kw)
    def flow(**kw):return loop.exercise(**kw,cpp=a.cpp.resolve(),machines=a.machines.resolve(),additional_flow=managed_flows)
    component.run(a.repo,a.build,a.output,flow)
    print((a.output/'service-report.json').read_text())
