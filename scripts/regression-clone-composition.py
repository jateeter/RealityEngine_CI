#!/usr/bin/env python3
"""Isolated five-voter and TypeScript clone composition acceptance gate.

The instance registry must name a disposable clone-composition-isolated lane.
This gate creates and recycles clones and never targets a deployment universe.
TLS 1.3 and a client certificate are required; no unverified fallback exists.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import ssl
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / 'scripts' / 'lib'))
from voting_set import VOTING_RUNTIMES as VOTERS

EXPECTED_ACTIVE = [.25, 1, 1, 0, 1, 0, 1]
EXPECTED_IDLE = [0, 0, 0, 1, 1, 0, 0]

class Gate:
    def __init__(self, context):
        self.context = context
        self.checks = 0
    def http(self, method, url, body=None):
        if not url.startswith('https://'):
            raise RuntimeError('clone gate requires a verified HTTPS endpoint')
        req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body,allow_nan=False).encode(), headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,context=self.context,timeout=60) as resp:
                return resp.status,json.load(resp)
        except urllib.error.HTTPError as e:
            return e.code,json.load(e)
    def check(self, condition, label, actual=None):
        self.checks += 1
        if not condition:
            raise AssertionError(f'{label}: {actual!r}')
    def run_rejection(self, instance):
        re,pe=instance['re_url'].rstrip('/'),instance['pe_url'].rstrip('/')
        label=instance['id']
        status,body=self.http('GET',re+'/api/machines')
        machines=body.get('machines',[]) if isinstance(body,dict) else body
        self.check(status==200 and len(machines)==1 and machines[0].get('name')=='Clone composition probe',f'{label} isolated rejection corpus',body)
        query=urllib.parse.urlencode({'asset':'synthetic-clone-gate','envelope':'clone-rule-refusal'})
        status,c=self.http('POST',re+'/api/engine/clone/machine/'+urllib.parse.quote(machines[0]['id'],safe='')+'?'+query,{})
        self.check(status==201,f'{label} clone',c)
        try:
            status,b=self.http('POST',pe+'/api/integrations/completions',{'cloneId':c['cloneId'],'generation':c['generation'],'values':[1,0]})
            self.check(status==200,f'{label} completion before invalid-rule push',b)
            status,before=self.http('GET',re+'/api/engine/clock')
            self.check(status==200 and 'commit' in before and 'step' in before,f'{label} pre-push clock',before)
            status,b=self.http('POST',pe+'/api/push',{})
            self.check(status==200 and b.get('success') is False and isinstance(b.get('error'),str),f'{label} invalid rule refuses push',(status,b))
            status,after=self.http('GET',re+'/api/engine/clock')
            self.check(status==200 and (before['commit'],before['step'])==(after.get('commit'),after.get('step')),f'{label} refused rules commit no step',after)
            print(f'{label}: rule refusal PASS',flush=True)
            return {'refused':True,'committedSteps':after['commit']-before['commit']}
        finally:
            self.http('POST',re+'/api/engine/recycle/machine/'+urllib.parse.quote(c['cloneId'],safe='')+'?generation='+str(c['generation']),{})
    def run(self, instance):
        re,pe = instance['re_url'].rstrip('/'),instance['pe_url'].rstrip('/')
        label = instance['id']
        for endpoint in (re,pe):
            status,health=self.http('GET',endpoint+'/api/health')
            self.check(status==200,f'{label} health',health)
        status,body=self.http('GET',re+'/api/machines')
        machines=body.get('machines',[]) if isinstance(body,dict) else body
        self.check(status==200 and len(machines)==1 and machines[0].get('name')=='Clone composition probe',f'{label} isolated corpus',body)
        template=machines[0]['id']
        live=[]
        def make(envelope):
            query=urllib.parse.urlencode({'asset':'synthetic-clone-gate','envelope':envelope})
            status,c=self.http('POST',re+'/api/engine/clone/machine/'+urllib.parse.quote(template,safe='')+'?'+query,{})
            self.check(status==201,f'{label} clone',c);live.append(c)
            return c
        def complete(c,input_values,**changes):
            body={'cloneId':c['cloneId'],'generation':c['generation'],'envelopeId':c['envelopeId'],'values':input_values,
                  'sourceMapping':{'region':{'offset':0,'length':2}}}
            body.update(changes)
            return self.http('POST',pe+'/api/integrations/completions',body)
        def recycle(c):
            status,b=self.http('POST',re+'/api/engine/recycle/machine/'+urllib.parse.quote(c['cloneId'],safe='')+'?generation='+str(c['generation']),{})
            self.check(status==200,f'{label} recycle',b);live.remove(c)
        def vector():
            status,b=self.http('GET',pe+'/api/state');s=b.get('state',b)
            self.check(status==200 and isinstance(s.get('assembledVector'),list),f'{label} assembled vector',b)
            return s['assembledVector']
        def push():
            status,b=self.http('POST',pe+'/api/push',{})
            self.check(status==200 and b.get('success') is True,f'{label} push',b)
        def fanout(v,c):return v[c['fanout']['offset']:c['fanout']['offset']+c['fanout']['length']]
        results={}
        try:
            a,b=make('clone-gate-a'),make('clone-gate-b')
            for c,values in ((a,[1,0]),(b,[0,1])):
                status,answer=complete(c,values)
                self.check(status==200,f'{label} routed completion',answer)
                source=answer.get('signal',{}).get('source',{})
                self.check(source.get('region')==c['input'],f'{label} clone region overrides template',source)
            invalid=[({'generation':a['generation']+1},409),({'generation':True},400),({'generation':.5},400),({'generation':None},400),({'envelopeId':'another-envelope'},409),({'region':{'offset':0,'length':2}},409),({'values':[1]},400),({'cloneId':'unknown-clone'},404)]
            for changes,want in invalid:
                status,answer=complete(a,[1,0],**changes)
                self.check(status==want,f'{label} rejected completion {changes}',(status,answer))
            status,clock_before=self.http('GET',re+'/api/engine/clock')
            self.check(status==200 and 'commit' in clock_before and 'step' in clock_before,f'{label} generation guard pre-clock',clock_before)
            snapshot={c['cloneId']:c['generation'] for c in live}
            snapshot[a['cloneId']]+=1
            status,answer=self.http('POST',re+'/api/perceive',{'vector':[],'cloneGenerations':snapshot})
            self.check(status==409,f'{label} atomic stale snapshot refusal',(status,answer))
            status,answer=self.http('POST',re+'/api/perceive',{'vector':[],'cloneGenerations':[]})
            self.check(status==400,f'{label} malformed snapshot refusal',(status,answer))
            status,clock_after=self.http('GET',re+'/api/engine/clock')
            self.check(status==200 and (clock_before['commit'],clock_before['step'])==(clock_after.get('commit'),clock_after.get('step')),f'{label} generation refusals commit no step',clock_after)
            push();v=vector()
            results['active']=fanout(v,a);results['idle']=fanout(v,b);results['vectorLength']=len(v)
            self.check(results['active']==EXPECTED_ACTIVE,f'{label} authored normalization',results['active'])
            self.check(results['idle']==EXPECTED_IDLE,f'{label} independent clone normalization',results['idle'])
            self.check(v[0:2]==[0,0] and all(x==0 for x in v[100:132]),f'{label} template and shared bus unchanged',v[:132])
            self.check(v[a['fanout']['offset']+a['fanout']['length']:a['block']['offset']+64]==[0]*(32-a['fanout']['length']),f'{label} unused fanout and bus unchanged')
            old=dict(a);recycle(a);a=make('clone-gate-a')
            self.check(a['cloneId']==old['cloneId'] and a['generation']==old['generation']+1 and a['block']==old['block'],f'{label} reused block generation',a)
            status,answer=complete(old,[1,0]);self.check(status==409,f'{label} late completion cannot reach reused block',(status,answer))
            push();v=vector();results['reused']=v[a['input']['offset']:a['input']['offset']+2]
            self.check(results['reused']==[0,0],f'{label} old completion source retired',results['reused'])
            status,answer=complete(a,[1,0]);self.check(status==200,f'{label} new tenancy completion',answer)
            push();v=vector();results['new']=fanout(v,a)
            self.check(results['new']==EXPECTED_ACTIVE,f'{label} new tenancy fanout',results['new'])
            print(f'{label}: PASS ({self.checks} cumulative checks)',flush=True)
            return results
        finally:
            for c in list(live):
                try:recycle(c)
                except Exception as e:print(f'{label} cleanup failed: {e}',file=sys.stderr)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--instance-registry-file',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--fanout-case',choices=['normal','zero','full'],default='normal')
    ap.add_argument('--invalid-rule-case',choices=['missing','unknown-op','out-of-range','count-mismatch'])
    args=ap.parse_args()
    global EXPECTED_ACTIVE,EXPECTED_IDLE
    if args.fanout_case=='zero':EXPECTED_ACTIVE=[];EXPECTED_IDLE=[]
    elif args.fanout_case=='full':EXPECTED_ACTIVE=(EXPECTED_ACTIVE*3)[:16];EXPECTED_IDLE=(EXPECTED_IDLE*3)[:16]
    inventory=json.loads(args.instance_registry_file.read_text())
    if inventory.get('purpose')!='clone-composition-isolated':
        ap.error('instance registry must declare purpose clone-composition-isolated')
    instances=inventory['instances']
    voters={i['runtime']:i for i in instances if i.get('role')!='follower'}
    if set(voters)!=set(VOTERS):ap.error(f'all five voters required: {VOTERS}')
    followers=[i for i in instances if i.get('runtime')=='typescript' and i.get('role')=='follower']
    if len(followers)!=1:ap.error('exactly one TypeScript PE follower is required')
    context=ssl.create_default_context(cafile=os.environ['RE_HARNESS_TLS_CA'])
    context.minimum_version=ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(os.environ['RE_HARNESS_TLS_CERT'],os.environ['RE_HARNESS_TLS_KEY'])
    gate=Gate(context);report={'scope':'synthetic-clone-composition','voters':{},'follower':{},'checks':0,'passed':False,'case':args.invalid_rule_case or args.fanout_case}
    try:
        for runtime in VOTERS:report['voters'][runtime]=(gate.run_rejection if args.invalid_rule_case else gate.run)(voters[runtime])
        values=list(report['voters'].values())
        gate.check(all(v==values[0] for v in values),'five voter parity',report['voters'])
        for follower in followers:report['follower'][follower['id']]=(gate.run_rejection if args.invalid_rule_case else gate.run)(follower)
        gate.check(all(v==values[0] for v in report['follower'].values()),'TypeScript follower conformance',report['follower'])
        report['passed']=True
    except Exception as e:
        report['error']=str(e);raise
    finally:
        report['checks']=gate.checks
        args.out.parent.mkdir(parents=True,exist_ok=True)
        args.out.write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: five voters and TypeScript follower; {gate.checks} checks')
if __name__=='__main__':main()
