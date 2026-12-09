#!/usr/bin/env python3
"""Actual mTLS MCP per-asset dispatch -> native SC -> native PE -> exact ACK.

Gateway task mapping is exercised through real MCP; no live A2A agent/model or
field-equipment qualification is claimed. Uses only explicitly owned fixtures.
"""
import argparse
from copy import deepcopy
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import ssl
import sys
import threading
import time
import uuid

CI=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CI/'scripts/lib'))
from tls_front import server_context,upstream_context
import re_pki

class ModelView:
    def __init__(self,manifest,output):
        from durable_plant import DurablePlant
        self.owner=str(uuid.uuid4());self.path=output/'control-model';self.manifest=manifest
        self.store=DurablePlant(self.path,manifest,self.owner,create=True)
    @property
    def profile(self):return self.store.profile
    def step(self,*args):return self.store.step(*args)
    def snapshot(self):return self.store.observe()
    def dispatch(self,*args):return self.store.dispatch(*args)


def exercise(*,manifest,plant,fleet,lock,publish,observe,output,live_flow=None):
    from btm_simulator import signature
    from capability_policy import CapabilityPolicy
    from specialist_adapter import SpecialistTaskAdapter
    from readback_recovery import RecoveryJournal,RecoverableControl
    from durable_plant import DurablePlant
    from command_intent_store import CommandIntentStore
    from mcp_control import server,VERSION
    policy=CapabilityPolicy(manifest);authority=os.urandom(32);actuator=os.urandom(32);results=[]
    def passed(name,**values):results.append({'case':name,'result':'PASS',**values})
    for name in ('per-asset-control','per-asset-agent','per-asset-foreign'):re_pki.issue(name,'both',['localhost'],['127.0.0.1'],None)
    materials={n:{k:re_pki.paths(n)[k] for k in ('ca','cert','key','crl')} for n in ('per-asset-control','per-asset-agent','per-asset-foreign')}
    certsha=lambda name:hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(materials[name]['cert']).read_text())).hexdigest()
    peer=certsha('per-asset-agent');server_pin=certsha('per-asset-control')
    journal=RecoveryJournal(plant.store,CommandIntentStore,create=True)
    def publish_effect():
        with lock:plant.step(manifest['stepMs']);publish()
    def make_control():
        return RecoverableControl(fleet,plant.store,lock,publish_effect,journal,authority,actuator,peer,'unused','unused',policy=policy)
    control=make_control();httpd=None;thread=None;counter=0
    def start():
        nonlocal httpd,thread
        httpd=server(control,server_context(materials['per-asset-control']),peer)
        thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start()
    def stop():
        if httpd:httpd.shutdown();httpd.server_close()
        if thread:thread.join(timeout=5)
    def rpc(method,params,*,foreign=False):
        nonlocal counter
        counter+=1;ident=counter
        context=upstream_context(materials['per-asset-foreign' if foreign else 'per-asset-agent'])
        connection=http.client.HTTPSConnection('127.0.0.1',httpd.server_port,context=context,timeout=35)
        try:
            connection.connect()
            if hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()!=server_pin:raise ValueError('MCP server identity differs')
            connection.request('POST','/mcp',json.dumps({'jsonrpc':'2.0','id':ident,'method':method,'params':params}),
                {'Content-Type':'application/json','Accept':'application/json, text/event-stream','MCP-Protocol-Version':VERSION})
            response=connection.getresponse();raw=response.read(1048577)
            if response.status!=200:return {'httpStatus':response.status}
            if len(raw)>1048576:raise ValueError('MCP response exceeds bound')
            result=json.loads(raw)
            if result.get('id')!=ident or result.get('jsonrpc')!='2.0' or 'error' in result:raise ValueError('MCP correlation differs')
            return result['result']
        finally:connection.close()
    def call(name,arguments):return rpc('tools/call',{'name':name,'arguments':arguments})
    def arguments(asset,op,value,intent,*,check_policy=False):
        observation=fleet.fresh();now=int(time.time()*1000)
        grant={'command':{'intentId':intent,'runId':manifest['runId'],'assetId':asset,'operation':op,'value':value,'issuedAtMs':now,'expiresAtMs':now+1000},
               'peerSHA256':peer,'collectorEpoch':observation['collectorEpoch'],'observationSequence':observation['sequence']}
        if check_policy:policy.expectations(grant['command'],observation)
        return {'grant':grant,'signature':signature(grant,authority)}
    try:
        start()
        if rpc('initialize',{'protocolVersion':VERSION,'capabilities':{},'clientInfo':{'name':'scripted-per-asset-specialist','version':'1'}})['protocolVersion']!=VERSION:raise ValueError('MCP negotiation failed')
        names={t['name'] for t in rpc('tools/list',{})['tools']}
        if 'bacnet.capabilities' not in names:raise ValueError('Per-asset discovery missing')
        catalog=call('bacnet.capabilities',{})['structuredContent']
        if len(catalog['capabilities'])!=8 or catalog['policySHA256']!=policy.sha256:raise ValueError('Configured policy differs from discovery')
        passed('PINNED_MTLS_MCP_DISCOVERS_EIGHT_CONFIGURED_CAPABILITIES')
        if rpc('tools/list',{},foreign=True).get('httpStatus')!=403:raise ValueError('Unpinned peer accepted')
        passed('FOREIGN_MTLS_PEER_CANNOT_ACCESS_ASSET_CONTROLS')
        observe();before=plant.snapshot()
        bad=arguments('ev','set_connected','0','unsigned');bad['signature']='bad'
        if not call('bacnet.dispatch',bad)['isError']:raise ValueError('Bad authority accepted')
        denied=arguments('breaker','set_closed','0','denied-breaker')
        if not call('bacnet.dispatch',denied)['isError']:raise ValueError('Breaker scope silently broadened')
        if plant.snapshot()!=before or journal.rows():raise ValueError('Denied request mutated model or consumed intent')
        passed('UNSIGNED_AND_UNQUALIFIED_BREAKER_REQUESTS_HAVE_NO_EFFECT_OR_RESERVATION')
        call.endpoint_identity_sha256=server_pin
        adapter=SpecialistTaskAdapter(policy,call,lambda task,cap:task['grant']['peerSHA256']==peer and cap==policy.capability(task['grant']['command']))
        operations=[('battery','dispatch_kw','2'),('flexible','set_load_kw','1'),('evse','set_charge_kw','.5'),('hvac','set_load_kw','.5'),('thermal','dispatch_kw','-.5'),('pv','set_limit_fraction','.25'),('ev','set_connected','0'),('inverter','set_enabled','0')]
        for index,(asset,operation,value) in enumerate(operations):
            observe()
            if live_flow is not None and asset=='battery':
                value=live_flow.propose(fleet,policy,observe)
                observe()  # Fresh native evidence after inference; never reuse a pre-model grant.
            args=arguments(asset,operation,value,'per-asset-'+str(index),check_policy=live_flow is not None and asset=='battery');cap=policy.capability(args['grant']['command'])
            task={'taskId':args['grant']['command']['intentId'],'capabilityId':cap['capabilityId'],**args}
            pending=adapter.dispatch(task)
            if pending['state']!='working':raise ValueError('Dispatch alone completed a task')
            observe()
            if asset=='ev':
                applied=plant.store.applied_receipt(task['taskId']);stop()
                plant.store=DurablePlant(plant.path,manifest,plant.owner);journal=RecoveryJournal(plant.store,CommandIntentStore);control=make_control();start()
                control.prepare_readback(task['taskId'])
                try:control.confirm(task['taskId'])
                except ValueError:pass
                else:raise ValueError('Pre-reopen observation falsely confirmed task')
            complete=adapter.complete(task['taskId'])
            if complete['state']!='completed' or journal.lookup(task['taskId'])['phase']!='ACKNOWLEDGED':raise ValueError('No actual matching native ACK')
            if live_flow is not None and asset=='battery':live_flow.confirm(args['grant'],complete['nativeReceipt'],fleet)
            if asset=='ev':
                if plant.store.applied_receipt(task['taskId'])!=applied:raise ValueError('Control reopen repeated the effect')
                passed('NON_STORAGE_CONTROL_REOPEN_REQUIRES_FRESH_NATIVE_READBACK_NO_REDISPATCH')
            if not call('bacnet.dispatch',args)['isError']:raise ValueError('Consumed native grant replayed')
            try:adapter.dispatch(task)
            except ValueError:pass
            else:raise ValueError('Gateway retried a consumed task')
            passed('MCP_NATIVE_SC_ACK_'+asset.upper(),assetId=asset,operation=operation,confirmationScope='ASSET_POSTCONDITION_ONLY')
        passed('ALL_EIGHT_NATIVE_AND_GATEWAY_TASK_REPLAYS_REFUSED')
    finally:
        stop()
        report={'kind':'ACTUAL_NATIVE_PER_ASSET_MCP_AND_SPECIALIST_TASK_MAPPING','passed':len(results)==13,'results':results,
                'policySHA256':policy.sha256,'scriptedCaller':True,'a2aWireQualification':False,'liveSpecialistQualification':False,
                'breakerActuationGranted':False,'allEngineQualification':False,'domainAdmission':False}
        (output/'per-asset-control-report.json').write_text(json.dumps(report,indent=2)+'\n')
    if not report['passed']:raise ValueError('Per-asset native qualification incomplete')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output','cpp','machines'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    sys.path.insert(0,str(args.repo/'integration/realityengine'))
    sys.path.insert(0,str(args.machines/'machine_factory/domains/energyInfrastructure/tools'))
    spec=importlib.util.spec_from_file_location('asset_fixture',CI/'scripts/test-bacnet-asset-models.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.run(args.repo.resolve(),args.build.resolve(),args.output.absolute(),args.cpp.resolve(),model_factory=ModelView,additional_flow=exercise)
    print((args.output/'per-asset-control-report.json').read_text())
