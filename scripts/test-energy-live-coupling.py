#!/usr/bin/env python3
"""Live advisory A2A -> independent TEST_ONLY policy/signature -> MCP -> SC/PE ACK.

Uses installed runtimes and task-owned synthetic assets, not field authority,
independent certification, framed continuation or all-engine admission.
"""
import argparse
from copy import deepcopy
import functools
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

CI=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CI/'scripts/lib'))
from energy_advisory_coupling import authorize,digest
from tls_front import upstream_context

class LiveFlow:
    def __init__(self,args):
        from bind_advisory_a2a import private_json,load_roles
        self.args=args;self.config=private_json(args.bindings);self.roles=load_roles(args.roles)
        if self.config['rolesSHA256']!=hashlib.sha256(args.roles.read_bytes()).hexdigest():raise ValueError('Reviewed role templates changed')
        self.context=upstream_context(private_json(args.material));self.results=[];self.join={}
    def invoke(self,role,evidence):
        from bind_advisory_a2a import RegistryClient,verify_identity,write_private
        from specialist_adapters import SpecialistAdapter,PinnedHTTPS
        from specialist_behaviors import SpecialistSession
        row=next(r for r in self.roles if r['role']==role);entry=next(e for e in self.config['bindings'] if e['binding']['role']==role);binding=entry['binding']
        client=RegistryClient(self.config['base'],self.context,binding['endpointIdentitySHA256'])
        record=client.request('GET','/assistants/'+row['principal']);card=client.request('GET','/assistants/'+row['principal']+'/.well-known/agent-card.json')
        if verify_identity(client,row,record,card,self.config['ownerId'])!=binding or digest(card)!=entry['cardSHA256'] or digest(record)!=entry['configurationSHA256']:raise ValueError('Pinned live assistant changed')
        session=SpecialistSession(role,row['principal'],evidence);exchange=PinnedHTTPS(entry['endpoint'],self.context,binding['endpointIdentitySHA256'])
        adapter=SpecialistAdapter(binding,exchange,lambda task,b:task==session.task and b==binding,row['capability'],a2a_profile='SDK_V1_TEXT')
        write_private(self.args.output/(role+'-intent.json'),session.request())
        accepted=adapter.run(session)
        write_private(self.args.output/(role+'-accepted.json'),accepted)
        self.results.append({'role':role,'taskId':session.task['taskId'],'replySHA256':accepted['replySHA256'],'transport':accepted['transport'],'result':'PASS'})
        return accepted
    def propose(self,fleet,policy,observe):
        observation=fleet.fresh();reference=digest(observation)
        evidence={'syntheticOnly':True,'evidenceRefs':[reference],'nativeObservation':deepcopy(observation),'capabilityPolicySHA256':policy.sha256,
                  'allowedAssets':{'battery':{'minimumKw':'1','maximumKw':'2'}},'carbonIntensityStatus':'UNCOMPUTED'}
        accepted=self.invoke('dispatch-planner',evidence)
        operation=authorize(accepted,evidence)
        self.proposal=deepcopy(accepted);self.evidence=deepcopy(evidence);self.policy=policy
        self.join={'proposalTaskId':accepted['task']['taskId'],'proposalReplySHA256':accepted['replySHA256'],
                   'proposalEvidenceSHA256':digest(evidence),'inputNativeObservationSHA256':reference,'operation':operation}
        # Native observations and capability bounds are checked again before signing.
        return operation['value']
    def confirm(self,grant,receipt,fleet):
        from bind_advisory_a2a import write_private
        operation=authorize(self.proposal,self.evidence)
        command=grant['command']
        if any(command[k]!=operation[k] for k in ('assetId','operation','value')):raise ValueError('Signed command differs from reviewed proposal')
        if (receipt['intentId']!=command['intentId'] or receipt['commandSHA256']!=digest(command)
                or receipt['status']!='ACKNOWLEDGED_BY_BACNET_READBACK'):raise ValueError('Native ACK does not join signed proposal command')
        self.join.update({'nativeIntentId':command['intentId'],'signedCommandSHA256':digest(command),'grantSHA256':digest(grant),
                         'nativeReceiptSHA256':digest(receipt),'nativeReceipt':deepcopy(receipt),'postNativeObservationSHA256':digest(fleet.fresh())})
        write_private(self.args.output/'authorization-readback-join.json',self.join)
        ref=digest(receipt)
        evidence={'syntheticOnly':True,'evidenceRefs':[ref],'readback':deepcopy(receipt),
                  'proposalReplySHA256':self.proposal['replySHA256'],'signedCommandSHA256':digest(command),'carbonIntensityStatus':'UNCOMPUTED'}
        self.invoke('assurance-analyst',evidence)
    def report(self,passed):
        from bind_advisory_a2a import write_private
        value={'kind':'LIVE_A2A_TO_INDEPENDENT_TEST_POLICY_MCP_BACNET_SC_PE_READBACK','passed':passed,'roles':self.results,'join':self.join,
               'authorization':'SEPARATE_DETERMINISTIC_TEST_POLICY_AND_FIXTURE_OWNER_SIGNATURE_NOT_MODEL_AUTHORITY',
               'scope':'SYNTHETIC_STORAGE_ASSET_POSTCONDITION_ONLY','model':'nemotron-3-nano:4b-mlx','framedWorkflowQualified':False,
               'physicalEquipmentQualified':False,'organizationalCertification':False,'domainAdmission':False}
        write_private(self.args.output/'live-coupling-report.json',value)
        return value

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output','cpp','machines','bindings','material'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();a.output=a.output.absolute();tools=a.machines/'machine_factory/domains/energyInfrastructure/tools';sys.path.insert(0,str(tools));sys.path.insert(0,str(a.repo/'integration/realityengine'))
    a.roles=tools.parent/'agent-candidates/energy-advisory/roles.json';flow=LiveFlow(a)
    fixture=load('asset_fixture',CI/'scripts/test-bacnet-asset-models.py');control=load('control_fixture',CI/'scripts/test-bacnet-per-asset-control.py')
    passed=False
    try:
        fixture.run(a.repo.resolve(),a.build.resolve(),a.output,a.cpp.resolve(),model_factory=control.ModelView,additional_flow=functools.partial(control.exercise,live_flow=flow))
        passed=len(flow.results)==2 and bool(flow.join.get('nativeReceiptSHA256'))
    finally:
        if a.output.exists():print(json.dumps(flow.report(passed),indent=2))
    return 0 if passed else 1
if __name__=='__main__':raise SystemExit(main())
