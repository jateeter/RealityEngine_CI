#!/usr/bin/env python3
"""Owned native RE/PE + Manager + MCP fixture for Manager#494. No shared takeover."""
import argparse
import copy
import hashlib
import http.server
import importlib.util
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

CI=Path(__file__).resolve().parents[1];sys.path.insert(0,str(CI/'scripts/lib'))
import re_pki
from re_tls_server import ensure_profile,server_context
from tls_front import upstream_context
from bacnet_source_client import PEClient

spec=importlib.util.spec_from_file_location('native_ui_lane',CI/'scripts/test-energy-native-source.py');native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):Path(path).write_text(json.dumps(value,indent=2)+'\n')
def cert_pin(path):return hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(path).read_text())).hexdigest()


class Fixture:
    def __init__(self,args):
        self.args=args;self.root=args.output;self.root.mkdir(mode=0o700);self.children=[];self.instances=[];self.guard=threading.RLock();self.empty_snapshot=False;self.empty_registry_reads=0
        os.environ['RE_PKI_DIR']=str(self.root/'pki');re_pki.init()
        for name in ('harness','manager','gateway','observer','intruder','fixture'):
            re_pki.issue(name,'both',['localhost'],['127.0.0.1'],None)
        re_pki.issue('reviewer','client',[],[],None,approver=True)
        self.corpus=self.root/'corpus';self.corpus.mkdir();write(self.corpus/'EI_NATIVE_TTL_FIXTURE.json',native.fixture())
        self.empty=self.root/'empty';self.empty.mkdir();self.runtime='manager';self.services={}
        self.context=upstream_context(self.material('harness'))
    def material(self,name):return {k:re_pki.paths(name)[k] for k in ('cert','key','ca','crl')}
    def start(self,command,env,cwd,name):
        with (self.root/(name+'.log')).open('ab') as log:
            child=subprocess.Popen([str(a) for a in command],cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT)
        self.children.append(child);return child
    def base_env(self):
        return {k:v for k,v in os.environ.items() if k in ('PATH','HOME','TMPDIR','LANG','JAVA_HOME','OPENSSL_CONF','RE_TLS_SERVER_CONF')}
    def env(self,name):return {**self.base_env(),**{'RE_TLS_'+k.upper():v for k,v in self.material(name).items()},'RE_PKI_DIR':str(self.root/'pki')}
    def healthy(self,url,name,child=None,path='/api/health'):
        deadline=time.monotonic()+60;context=self.context
        while time.monotonic()<deadline:
            if child and child.poll() is not None:raise RuntimeError(name+' exited; inspect owned logs')
            try:
                with urllib.request.urlopen(url+path,context=context,timeout=2) as response:
                    if response.status==200:return
            except Exception:time.sleep(.2)
        raise TimeoutError(name+' health deadline')
    def registry_ready(self,manager):
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            with urllib.request.urlopen(manager+'/api/engines',context=self.context,timeout=3) as response:
                ids={i['id'] for i in json.load(response)['instances']}
            if ids=={'cpp-1','lsp-1','scala-1'}:return
            time.sleep(.2)
        raise TimeoutError('Manager inventory has not synchronized; liveness is not routing readiness')
    def provenance(self):
        p=CI/'scripts/verify-build-provenance.py';s=importlib.util.spec_from_file_location('ui_provenance',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
        records={}
        for runtime in ('cpp','lsp','scala'):
            repo=getattr(self.args,runtime);target=copy.deepcopy(m.TARGETS[runtime]);target['dir']=str(repo)
            errors=m.check_repo(runtime,target,'main',False,'native');assert not errors,errors
            records[runtime]={'sourceCommit':native.git(repo,'rev-parse','HEAD'),'artifacts':{name:digest(repo/name) for name in set(native.ARTIFACTS[runtime])}}
        records['manager']={'sourceCommit':native.git(self.args.manager,'rev-parse','HEAD')}
        records['ci']={'sourceCommit':native.git(CI,'rev-parse','HEAD')}
        write(self.root/'source-provenance.json',records)
    def pair(self,runtime):
        repo=getattr(self.args,runtime);folder=self.root/runtime;folder.mkdir();ident=str(uuid.uuid4());name=runtime+'-1'
        re_pki.issue(runtime,'both',['localhost'],['127.0.0.1'],ident)
        env=self.env(runtime);env.update(RE_FREE_PORTS='true',HOST='127.0.0.1',RE_BIND_HOST='127.0.0.1',VECTOR_DIMENSION='64',
            MACHINES_DIR=str(self.corpus),LOCAL_AI_MACHINES_DIR=str(self.empty),LOCAL_AI_API_URL='https://127.0.0.1:1',LOCAL_AI_BOOTSTRAP='false',
            PE_SOURCE_BOOTSTRAP='none',MQTT_BROKER_HOST='',RE_LOAD_MACHINES='1',HTTP_WORKERS='2',RE_ISRE_CAPTURE='0',
            INSTANCE_CLOCK_DIR=str(folder/'clocks'),INSTANCE_KLINE_DIR=str(folder/'klines'),INSTANCE_ISRE_DIR=str(folder/'isre'),
            INSTANCE_ID=name,DATA_PATH=str(folder/'pe-data'),FRESH_START='false')
        re_port,pe_port=native.free_port(),native.free_port();re_url,pe_url=f'https://127.0.0.1:{re_port}',f'https://127.0.0.1:{pe_port}'
        re_env=dict(env,INSTANCE_UUID=ident,REALITY_ENGINE_PORT=str(re_port),PORT=str(re_port))
        pe_ident=str(uuid.uuid4());pe_env=dict(env,PE_INSTANCE_UUID=pe_ident,PERCEPTION_ENGINE_PORT=str(pe_port),PORT=str(pe_port),REALITY_ENGINE_URL=re_url,RE_URL=re_url)
        re=self.start(native.Lane.command(self,runtime,'re',repo,re_port,re_url),re_env,folder,name+'-re');self.healthy(re_url,name+' re',re)
        pe=self.start(native.Lane.command(self,runtime,'pe',repo,pe_port,re_url),pe_env,folder,name+'-pe');self.healthy(pe_url,name+' pe',pe)
        self.instances.append({'id':name,'runtime':runtime,'status':'running','role':'voter','re_url':re_url,'pe_url':pe_url,
            're_port':re_port,'pe_port':pe_port,'pid_re':re.pid,'pid_pe':pe.pid,'started_at':'TEST_ONLY','instance_uuid':ident})
        self.processes[name]=[re,pe]
    def stop(self,child):
        if child.poll() is None:
            child.terminate()
            try:child.wait(timeout=10)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
    def fixture_server(self):
        owner=self;pin=cert_pin(self.material('harness')['cert'])
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def answer(self,code,body):
                data=json.dumps(body).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(data)
            def do_GET(self):
                if self.path!='/instance-registry':return self.answer(404,{})
                with owner.guard:
                    if owner.empty_snapshot:owner.empty_registry_reads+=1
                    return self.answer(200,{'instances':[] if owner.empty_snapshot else owner.instances,'services':owner.services})
            def do_POST(self):
                if hashlib.sha256(self.connection.getpeercert(binary_form=True)).hexdigest()!=pin:return self.answer(403,{})
                if self.path in ('/test/registry/empty','/test/registry/restore'):
                    with owner.guard:owner.empty_snapshot=self.path.endswith('/empty')
                    return self.answer(200,{'ok':True,'emptyPolls':owner.empty_registry_reads})
                parts=self.path.split('/')
                if len(parts)!=5 or parts[1:3]!=['test','instances'] or parts[3] not in owner.processes or parts[4] not in ('stop','remove'):return self.answer(400,{})
                for process in owner.processes[parts[3]]:owner.stop(process)
                with owner.guard:
                    if parts[4]=='remove':owner.instances=[i for i in owner.instances if i['id']!=parts[3]]
                    else:
                        for instance in owner.instances:
                            if instance['id']==parts[3]:instance['status']='stopped'
                return self.answer(200,{'ok':True})
        self.http=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.http.socket=server_context(**self.material('fixture')).wrap_socket(self.http.socket,server_side=True)
        thread=threading.Thread(target=self.http.serve_forever,daemon=True);thread.start();self.http_thread=thread
        return f'https://127.0.0.1:{self.http.server_port}'
    def run(self):
        self.processes={};self.http=None;error=None;passed=False
        try:
            self.provenance()
            for runtime in ('cpp','lsp','scala'):self.pair(runtime)
            fixture=self.fixture_server();manager_port,frontend_port,mcp_port=(native.free_port() for _ in range(3))
            manager=f'https://127.0.0.1:{manager_port}';frontend=f'https://127.0.0.1:{frontend_port}';mcp=f'https://127.0.0.1:{mcp_port}'
            self.services={'manager_backend':{'url':manager},'manager_frontend':{'url':frontend},'manager_mcp':{'url':mcp}}
            registry={'instances':self.instances,'services':self.services};write(self.root/'instance-registry.json',registry)
            master=self.root/'acs-master.key';master.write_text(os.urandom(32).hex());master.chmod(0o600)
            audit=self.root/'mcp-audit';audit.mkdir(mode=0o700)
            policy={'kind':'MANAGER_MCP_POLICY_V1','enabled':True,'managerUrl':manager,'principals':[
                {'id':'fixture-operator','certificateSHA256':cert_pin(self.material('harness')['cert']),'instances':['cpp-1','lsp-1','scala-1'],
                 'observations':['re_state','pe_state','machines','machine_graph','re_health','pe_health','streams','audit'],'controls':['push','step','stop_auto']},
                {'id':'fixture-observer','certificateSHA256':cert_pin(self.material('observer')['cert']),'instances':['lsp-1'],'observations':['pe_state','machines','streams','audit'],'controls':[]}]}
            policy_file=self.root/'manager-policy.json';write(policy_file,policy);policy_file.chmod(0o600)
            env=self.env('manager');env.update(VIZ_RATE_LIMIT_MAX='100000',VIZ_MACHINES_RATE_LIMIT_MAX='100000',VIZ_PORT=str(manager_port),VIZ_BIND_HOST='127.0.0.1',RE_REGISTRY_URL=fixture+'/instance-registry',
                RE_RUNTIME_URL=self.instances[0]['re_url'],PE_RUNTIME_URL=self.instances[0]['pe_url'],ALLOWED_ORIGINS=','.join([manager,frontend]),
                RE_ACS_MASTER_KEY_FILE=str(master),RE_ACS_POLICY_PATH=str(CI/'config/acs-mcp-policy.json'),RE_INSTANCE_STATE_DIR=str(self.root/'state'),
                KLINE_PANEL_STATE=str(self.root/'kline-panel'),RE_ACS_VOTE_ORCHESTRATOR='off',INSTANTIATION_ENABLED='false',NODE_EXTRA_CA_CERTS=self.material('harness')['ca'])
            mgr=self.start(['node','dist/server.js'],env,self.args.manager/'visualizer/backend','manager');self.healthy(manager,'Manager',mgr,path='/health');self.registry_ready(manager)
            front_env=dict(env,VIZ_BACKEND_URL=manager,VIZ_FRONTEND_PORT=str(frontend_port))
            front=self.start(['node','node_modules/vite/bin/vite.js'],front_env,self.args.manager/'visualizer/frontend','frontend');self.healthy(frontend,'Frontend',front,path='/')
            gateway_env=self.env('gateway');gateway_env.update(NODE_EXTRA_CA_CERTS=self.material('harness')['ca'],RE_MCP_HTTP_HOST='127.0.0.1',RE_MCP_HTTP_PORT=str(mcp_port),
                RE_MCP_ACS_URL=manager+'/api/acs',RE_MCP_ACS_MASTER_KEY_FILE=str(master),RE_MCP_ADMISSION_MODE='enforce',RE_MCP_REQUIRE_CALLER='true',
                RE_MCP_MANAGER_POLICY=str(policy_file),RE_MCP_MANAGER_AUDIT_DIR=str(audit),RE_MCP_ALLOWED_TOOLS='manager.instances,manager.observe,manager.control',
                RE_MCP_UNIVERSE_FILE='off')
            gateway=self.start(['node',CI/'mcp/src/http-server.js'],gateway_env,CI/'mcp','gateway');self.healthy(mcp,'MCP',gateway,path='/healthz')
            wire={'manager':manager,'mcp':mcp,'fixture':fixture,'identities':{name:self.material(name) for name in ('harness','observer','intruder','reviewer')},'auditDirectory':str(audit)}
            write(self.root/'wire-private.json',wire);(self.root/'wire-private.json').chmod(0o600)
            subprocess.run(['node',CI/'mcp/test/manager-live.mjs',self.root/'wire-private.json',self.root/'mcp-wire-results.json'],check=True,timeout=120,env=self.base_env(),stdout=(self.root/'mcp-wire.log').open('wb'),stderr=subprocess.STDOUT)
            public_key=subprocess.run(['openssl','x509','-in',self.material('manager')['cert'],'-pubkey','-noout'],capture_output=True,check=True).stdout
            key_der=subprocess.run(['openssl','pkey','-pubin','-outform','DER'],input=public_key,capture_output=True,check=True).stdout
            import base64
            browser_env=dict(env,RE_TLS='on',RE_REGISTRY_FILE=str(self.root/'instance-registry.json'),RE_REGISTRY_URL=fixture+'/instance-registry',
                RE_HARNESS_TLS_CA=self.material('harness')['ca'],RE_HARNESS_TLS_CERT=self.material('harness')['cert'],RE_HARNESS_TLS_KEY=self.material('harness')['key'],
                VIZ_FRONTEND_URL=frontend,MANAGER_BINDING_FIXTURE_URL=fixture,MANAGER_TEST_BROWSER_SPKI=base64.b64encode(hashlib.sha256(key_der).digest()).decode())
            result=subprocess.run(['node','node_modules/@playwright/test/cli.js','test','--config','playwright.binding.config.ts'],cwd=self.args.manager/'visualizer/frontend',env=browser_env,timeout=240,
                stdout=(self.root/'browser.log').open('wb'),stderr=subprocess.STDOUT)
            browser_proof=self.args.manager/'visualizer/frontend/output/playwright/window-binding'
            if browser_proof.exists():shutil.copytree(browser_proof,self.root/'browser-proof')
            write(self.root/'playwright-result.json',{'exitCode':result.returncode});passed=result.returncode==0
        except Exception as exc:
            error=type(exc).__name__+': '+str(exc)
            import traceback
            (self.root/'failure.txt').write_text(traceback.format_exc())
        finally:
            if self.http:self.http.shutdown();self.http.server_close();self.http_thread.join(3)
            for child in reversed(self.children):self.stop(child)
            write(self.root/'summary.json',{'qualified':passed and error is None,'error':error,'taskChildrenStopped':all(c.poll() is not None for c in self.children),
                'scope':'Manager#494 synthetic native-instance UI and MCP qualification; no production MQTT or physical actuation','productionAuthorization':False,'v003Closed':True})
        return passed and error is None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('output','manager','cpp','lsp','scala'):parser.add_argument('--'+name,required=True,type=Path)
    args=parser.parse_args()
    for name in ('output','manager','cpp','lsp','scala'):setattr(args,name,getattr(args,name).resolve())
    if args.output.exists() or os.environ.get('RE_FREE_PORTS')!='true' or shutil.disk_usage(args.output.parent).free<1024**3:parser.error('New output, free ports and 1 GiB free required')
    conf=args.output.parent/'manager-tls-profile';conf.mkdir(mode=0o700,exist_ok=True);os.environ['RE_TLS_SERVER_CONF_DIR']=str(conf);ensure_profile(__file__,str(conf/'cert.pem'))
    return 0 if Fixture(args).run() else 2

if __name__=='__main__':raise SystemExit(main())
