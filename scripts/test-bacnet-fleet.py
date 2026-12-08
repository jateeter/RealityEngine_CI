#!/usr/bin/env python3
"""Actual two independently identified SC devices, native Source fleet and readback."""
import argparse
from copy import deepcopy
from decimal import Decimal
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import threading
import time

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI/'scripts/lib'))
from bacnet_source_client import rpm_reader
from tls_front import server_context, upstream_context


def load(path, name):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


CASES = ('TWO_DEVICE_NATIVE_SC_PROVISIONED','TWO_DEVICE_MIXED_UNIT_NATIVE_SOURCE_DELIVERY',
         'CROSS_DEVICE_SCRIPTED_DISPATCH_PENDING','CROSS_DEVICE_BACNET_READBACK_ACKNOWLEDGED',
         'ONE_STALE_DEVICE_INVALIDATES_WHOLE_FLEET','OWNED_FLEET_RETIREMENT_PRESERVES_FOREIGN_SOURCES')


def exercise_fleet(*,repo,build,output,environment,pe,tls_material,machines):
    sys.path.insert(0,str(repo/'integration/realityengine'))
    sys.path.insert(0,str(machines/'machine_factory/domains/energyInfrastructure/tools'))
    from bacnet_profile_probes import run_probes
    run_probes(build=build,output=output,environment=environment)
    from provisioning import validate_manifest,manifest_sha256,device_rows,SourceFleet
    from btm_simulator import Plant,signature
    from source_control import ReadbackControl
    from mcp_control import server,VERSION
    from command_intent_store import CommandIntentStore
    manifest=json.loads((repo/'integration/realityengine/two-device-manifest.json').read_text())
    manifest['hub']['deviceInstance']=3900001  # explicit identity of the enclosing task hub
    # The enclosing fixture owns cells 0..2. This explicit isolated allocation
    # uses 6..10 and leaves every existing Source untouched.
    for device in manifest['devices']:
        for point in device['points']:point['offset']+=6
    manifest=validate_manifest(manifest);sha=manifest_sha256(manifest)
    (output/'two-device-allocation.json').write_text(json.dumps(manifest,indent=2)+'\n')
    baseline=pe('GET','/api/sources')['sources'];results=[];children=[];logs=[]
    stopped={d['id']:threading.Event() for d in manifest['devices']}
    plant=Plant(manifest['plant']);lock=threading.RLock();ticker_stop=threading.Event()
    snapshots={d['id']:output/(d['id']+'.csv') for d in manifest['devices']}
    fleet=None;httpd=None;service_thread=None
    openssl='/opt/homebrew/opt/openssl@3.5/bin/openssl'
    def issue(name):
        pki=output/'pki'
        if (pki/(name+'.pem')).is_file() and (pki/(name+'.key')).is_file():return
        subprocess.run([openssl,'req','-new','-newkey','ec','-pkeyopt','ec_paramgen_curve:secp384r1','-nodes','-keyout',str(pki/(name+'.key')),'-out',str(pki/(name+'.csr')),'-subj','/CN='+name],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        ext=pki/(name+'.ext');ext.write_text('basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyAgreement\nextendedKeyUsage=serverAuth,clientAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n')
        subprocess.run([openssl,'x509','-req','-in',str(pki/(name+'.csr')),'-CA',str(pki/'ca.pem'),'-CAkey',str(pki/'ca.key'),'-CAcreateserial','-out',str(pki/(name+'.pem')),'-days','2','-extfile',str(ext)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        (pki/(name+'.key')).chmod(0o600)
    def publish():
        with lock:
            snapshot=plant.step(manifest['stepMs'])
            for device in manifest['devices']:
                name=device['id']
                if stopped[name].is_set():continue
                target=snapshots[name];temp=target.with_suffix('.next')
                temp.write_text(device_rows(manifest,device,snapshot));temp.chmod(0o600);temp.replace(target)
    def tick():
        while not ticker_stop.is_set():publish();ticker_stop.wait(.1)
    publish();ticker=threading.Thread(target=tick,daemon=True);ticker.start()
    try:
        for device in manifest['devices']:
            issue(device['peerName']);log=(output/(device['id']+'-native.log')).open('w');logs.append(log)
            children.append(subprocess.Popen([str(build/'bacbtm'),str(device['deviceInstance']),str(snapshots[device['id']])],
                            cwd=output,env=environment(device['peerName']),stdout=log,stderr=subprocess.STDOUT))
        readers={d['id']:rpm_reader(build/'bacrpm',environment('observer'),output) for d in manifest['devices']}
        fleet=SourceFleet(manifest,readers,pe);fleet.provision()
        deadline=time.monotonic()+30
        while True:
            try:observation=fleet.collect();break
            except (ValueError,subprocess.TimeoutExpired):
                if time.monotonic()>=deadline:raise
                time.sleep(.1)
        if any(p.poll() is not None for p in children):raise ValueError('Asset device did not remain running')
        results.append({'case':CASES[0],'result':'PASS','deviceInstances':[d['deviceInstance'] for d in manifest['devices']]})
        state=pe('GET','/api/state')
        expected=[.65,.75,.4,.5,.5]
        if state['assembledVector'][6:11]!=expected:raise ValueError('Mixed-unit fleet Source oracle differs')
        results.append({'case':CASES[1],'result':'PASS','normalizedValues':expected})
        agent=tls_material('scripted-agent');peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(agent['cert']).read_text())).hexdigest()
        ledger=CommandIntentStore.create(output/'fleet-intent',sha);authority=os.urandom(32);actuator=os.urandom(32)
        prefix=manifest['runId']+'.'
        control=ReadbackControl(fleet,plant,lock,publish,ledger,authority,actuator,manifest['runId'],peer,prefix+'battery.active_power_kw',prefix+'pcc.net_import_kw')
        httpd=server(control,server_context(tls_material('agent-control')),peer)
        service_thread=threading.Thread(target=httpd.serve_forever,daemon=True);service_thread.start()
        counter=0;context=upstream_context(agent)
        def rpc(method,params=None,notification=False):
            nonlocal counter
            counter+=1;body={'jsonrpc':'2.0','method':method}
            if not notification:body['id']=counter
            if params is not None:body['params']=params
            conn=http.client.HTTPSConnection('127.0.0.1',httpd.server_port,context=context,timeout=35)
            try:
                conn.request('POST','/mcp',json.dumps(body),{'Content-Type':'application/json','Accept':'application/json, text/event-stream','MCP-Protocol-Version':VERSION})
                response=conn.getresponse();raw=response.read(1048576)
                if notification:
                    if response.status!=202:raise ValueError('MCP notification failed')
                    return None
                value=json.loads(raw)
                if response.status!=200 or value.get('id')!=counter:raise ValueError('Correlated fleet MCP response required')
                return value['result']
            finally:conn.close()
        rpc('initialize',{'protocolVersion':VERSION,'capabilities':{},'clientInfo':{'name':'scripted-fleet-caller','version':'1'}})
        rpc('notifications/initialized',notification=True)
        observation=rpc('tools/call',{'name':'bacnet.observe','arguments':{}})['structuredContent']
        now=int(time.time()*1000)
        command={'intentId':'cross-device-storage','runId':manifest['runId'],'assetId':'battery','operation':'dispatch_kw','value':'3','issuedAtMs':now,'expiresAtMs':now+900}
        grant={'command':command,'peerSHA256':peer,'collectorEpoch':observation['collectorEpoch'],'observationSequence':observation['sequence']}
        result=rpc('tools/call',{'name':'bacnet.dispatch','arguments':{'grant':grant,'signature':signature(grant,authority)}})
        if result['isError'] or ledger.inspect()['state']!='PENDING':raise ValueError('Fleet dispatch not pending')
        results.append({'case':CASES[2],'result':'PASS'})
        result=rpc('tools/call',{'name':'bacnet.readback','arguments':{'intentId':command['intentId']}})
        if result['isError'] or ledger.inspect()['state']!='ACKNOWLEDGED':raise ValueError('Cross-device readback not acknowledged')
        values=result['structuredContent']['observation']['values']
        if Decimal(values[prefix+'pcc.net_import_kw'])!=0 or Decimal(values[prefix+'battery.active_power_kw'])!=-3:raise ValueError('Cross-device power oracle differs')
        (output/'fleet-readback-receipt.json').write_text(json.dumps(result['structuredContent'],indent=2)+'\n')
        results.append({'case':CASES[3],'result':'PASS','pccKw':values[prefix+'pcc.net_import_kw'],'batteryKw':values[prefix+'battery.active_power_kw']})
        stopped['der'].set();time.sleep(3)
        try:fleet.collect()
        except ValueError:pass
        else:raise ValueError('Stale device did not invalidate fleet')
        owned={p['sourceId'] for d in manifest['devices'] for p in d['points']}
        sources=pe('GET','/api/sources')['sources']
        if fleet.latest is not None or any(s['active'] for s in sources if s['id'] in owned):raise ValueError('Partial stale fleet remained qualified')
        results.append({'case':CASES[4],'result':'PASS'})
        fleet.retire()
        if pe('GET','/api/sources')['sources']!=baseline:raise ValueError('Fleet retirement changed preexisting Source declarations')
        results.append({'case':CASES[5],'result':'PASS'})
    finally:
        if httpd:httpd.shutdown();httpd.server_close()
        if service_thread:service_thread.join(timeout=2)
        ticker_stop.set();ticker.join(timeout=2)
        if fleet:
            try:fleet.retire()
            except Exception:pass
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=5)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        for log in logs:log.close()
        report={'kind':'ACTUAL_TWO_DEVICE_SC_NATIVE_SOURCE_FLEET_COMPONENT','passed':tuple(r['case'] for r in results)==CASES,
                'results':results,'manifestSHA256':sha,'syntheticOnly':True,'domainAdmission':False,'fullFSGIMCoverageVerified':False,'requiredEngineParityVerified':False}
        (output/'fleet-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('Fleet case coverage incomplete')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output','cpp','machines'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    loop=load(CI/'scripts/test-bacnet-source-readback.py','source_loop')
    component=load(CI/'scripts/test-bacnet-btm.py','sc_component')
    def flow(**kw):return loop.exercise(**kw,cpp=args.cpp.resolve(),machines=args.machines.resolve(),additional_flow=exercise_fleet)
    component.run(args.repo,args.build,args.output,flow)
    print((args.output/'fleet-report.json').read_text())
