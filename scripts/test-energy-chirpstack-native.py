#!/usr/bin/env python3
"""Real native ChirpStack API and PostgreSQL connector, with unrelated services held."""
import argparse,hashlib,importlib.util,json,os,re,secrets,shutil,ssl,sys,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('postgres_fixture',Path(__file__).with_name('test-energy-chirpstack-services.py'))
pg=importlib.util.module_from_spec(spec);spec.loader.exec_module(pg)
base=pg.base

def decode_rpc_response(value):
    """Parse uncompressed gRPC-web data/trailers or trailers-only HTTP headers."""
    statuses=[];payload=[]
    headers={k.lower():v for k,v in value['headers'].items()}
    if 'grpc-status' in headers:statuses.append(headers['grpc-status'])
    body=bytes.fromhex(value['bodyHex']);offset=0
    while offset<len(body):
        if len(body)-offset<5:raise ValueError('Truncated RPC frame header')
        flags=body[offset];length=int.from_bytes(body[offset+1:offset+5],'big');offset+=5
        if length>len(body)-offset:raise ValueError('Truncated RPC frame body')
        frame=body[offset:offset+length];offset+=length
        if flags==0:payload.append(frame)
        elif flags==128:
            for line in frame.decode('ascii').splitlines():
                key,separator,v=line.partition(':')
                if separator and key.lower()=='grpc-status':statuses.append(v.strip())
        else:raise ValueError('Unsupported RPC frame flags')
    if len(statuses)!=1 or not statuses[0].isdigit():raise ValueError('Missing or ambiguous RPC status')
    return 'http/1.1'+str(value['status'])+'grpc-status:'+statuses[0]+b''.join(payload).decode('latin-1')

class Fixture(pg.Fixture):
    def save(self,error=None):
        super().save(error)
        p=self.directory/'summary.json';s=json.loads(p.read_text());s.update(kind='NATIVE_CHIRPSTACK_API_AND_POSTGRES_CONNECTOR_COMPONENT_QUALIFICATION',
            nativeCandidate=os.environ.get('EI_CHIRPSTACK_IMAGE'),nativeHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            stockChirpstackServerStarted=False,fullChirpstackServerQualified=False,apiOnlyCandidateStarted=any(c['name']=='native-api-start' and c['exitCode']==0 for c in self.commands),
            nativeTransportChecks=[x for x in self.results if x['name'].startswith('NATIVE_')],
            heldReasons=['Full application services, migrations, Redis, MQTT and LoRaWAN radio remain unqualified.'],
            mosquittoFindingsDisposition='OPEN_UNCHANGED',V003Reopened=False)
        p.write_text(json.dumps(s,indent=2)+'\n')
    def setup(self):
        super().setup()
        self.image=os.environ['EI_CHIRPSTACK_IMAGE']
        if not re.fullmatch(r'sha256:[0-9a-f]{64}',self.image):raise ValueError('Exact local candidate image ID required')
        inspected=self.command('native-image-inspect',['docker','image','inspect',self.image])
        image_user=json.loads(inspected.stdout)[0]['Config']['User']
        self.check('NATIVE_IMAGE_DEFAULT_NONROOT',image_user=='65532:65532',{'configuredUser':image_user})
        probe=self.ident+'-default-uid';self.resources.append(probe)
        args=self.base_container(probe)
        position=args.index('--user');del args[position:position+2]
        args[args.index('--network')+1]='none'
        uid=self.command('native-default-effective-uid',args+['--rm','--entrypoint','python',self.image,'-c','import os; print(os.getuid())'])
        self.check('NATIVE_IMAGE_DEFAULT_EFFECTIVE_UID',uid.stdout.strip()=='65532',{'effectiveUID':uid.stdout.strip()})
        self.check('NATIVE_FIXTURE_RUNTIME_NONROOT',int(self.uid.split(':')[0])>0,{'runtimeUser':self.uid})
        self.pki('issue','api','--kind','server','--dns','api-fixture');self.identity('api')
        cert=ssl.PEM_cert_to_DER_cert((self.directory/'identities/probe/cert.pem').read_text())
        self.client_pin=hashlib.sha256(cert).hexdigest()
        self.config=self.directory/'native-config';self.config.mkdir(mode=0o700)
        self.secret=secrets.token_hex(32)
        self.write_config('good','pg-fixture','require')
        self.write_config('bad-host','wrong-db','require')
        self.write_config('disabled','pg-fixture','disable')
        self.write_config('prefer','pg-fixture','prefer')
    def write_config(self,name,host,mode):
        p=self.config/name;p.mkdir(mode=0o700)
        (p/'chirpstack.toml').write_text(f'[postgresql]\ndsn="postgresql://probe@{host}/chirpstack?sslmode={mode}"\nca_cert="/identity/ca.crt"\nmax_open_connections=1\n[api]\nbind="0.0.0.0:8080"\nsecret="{self.secret}"\n')
        (p/'chirpstack.toml').chmod(0o600)
    def candidate(self,name,role='probe',config='good',api=False,missing=False):
        cname=self.ident+'-'+name;self.resources.append(cname)
        args=self.base_container(cname,role)
        args[args.index('--memory')+1]='512m'
        args+=['--mount',f'type=bind,src={self.config/config},dst=/config,readonly']
        prefix='EI_CHIRPSTACK_API_' if api else 'EI_CHIRPSTACK_PG_'
        for key,val in [('CERT','/identity/cert.pem'),('KEY','/missing.pem' if missing else '/identity/key.pem'),('CRL','/identity/ca.crl')]:args+=['--env',prefix+key+'='+val]
        if api:args+=['--env','EI_CHIRPSTACK_API_CA=/identity/ca.crt','--env','EI_CHIRPSTACK_API_CLIENT_SHA256='+self.client_pin,'--network-alias','api-fixture']
        return cname,args
    def db_check(self,name,**kwargs):
        cname,args=self.candidate(name,**kwargs)
        return self.command(name,args+['--rm',self.image,'-c','/config','energy-transport-check','--database'],check=False,timeout=45)
    def api_call(self,name,method='Settings',role='probe',no_cert=False,tls12=False,hostname='api-fixture',authorization=None,extra_headers=None,parse_rpc=True):
        cname=self.ident+'-'+name;self.resources.append(cname)
        headers=f'POST /api.InternalService/{method} HTTP/1.1\r\nHost: api-fixture\r\nContent-Type: application/grpc-web+proto\r\nx-grpc-web: 1\r\nConnection: close\r\nContent-Length: 5\r\n'
        if authorization:headers+='Authorization: '+authorization+'\r\n'
        for key,value in (extra_headers or {}).items():
            if any(c in key+value for c in ('\r','\n')):raise ValueError('Invalid fixture header')
            headers+=key+': '+value+'\r\n'
        request=headers+'\r\n'+'\x00'*5
        script="import ssl,socket,http.client,json\nc=ssl.create_default_context(cafile='/identity/ca.crt')\nc.minimum_version=c.maximum_version=ssl.TLSVersion."+('TLSv1_2' if tls12 else 'TLSv1_3')+"\nc.set_alpn_protocols(['http/1.1'])\n"
        if not no_cert:script+="c.load_cert_chain('/identity/cert.pem','/identity/key.pem')\n"
        script+="with c.wrap_socket(socket.create_connection(('api-fixture',8080),timeout=5),server_hostname="+repr(hostname)+") as sock:\n sock.sendall("+repr(request.encode('latin-1'))+")\n response=http.client.HTTPResponse(sock)\n response.begin()\n body=response.read()\n print(json.dumps({'status':response.status,'headers':dict(response.getheaders()),'bodyHex':body.hex(),'tls':sock.version(),'cipher':sock.cipher()[0]}))\n"
        args=self.base_container(cname,role)+['--rm','--entrypoint','python',self.image,'-c',script]
        r=self.command(name,args,check=False,timeout=12)
        out=''
        if r.returncode==0:
            value=json.loads(r.stdout)
            out=decode_rpc_response(value) if parse_rpc else json.dumps(value)
        return r,out.lower().replace(' ','')
    def tests(self):
        # First rerun strict dependency checks; these do not establish native compatibility.
        super().tests()
        r=self.db_check('native-db-positive')
        self.check('NATIVE_POSTGRES_CONNECTOR_TLS13_COMMIT_ROLLBACK',r.returncode==0 and 'EI_POSTGRES_CONNECTOR_PASS 1|TLSv1.3|' in r.stdout,{'observed':r.stdout.strip()})
        for name,kwargs in [('wrong-client',{'role':'intruder'}),('revoked',{'role':'revoked'}),('wrong-ca',{'role':'wrong-ca'}),('wrong-host',{'config':'bad-host'}),('missing-key',{'missing':True}),('disable',{'config':'disabled'}),('prefer',{'config':'prefer'})]:
            r=self.db_check('native-db-'+name,**kwargs)
            self.check('NATIVE_POSTGRES_'+name.upper().replace('-','_')+'_REFUSED',r.returncode==1 and 'EI_POSTGRES_CONNECTOR_PASS' not in r.stdout,{'exitCode':r.returncode,'diagnostic':r.stderr[-1400:]})
        self.api,args=self.candidate('native-api',role='api',api=True)
        self.command('native-api-start',args+['-d',self.image,'-c','/config','energy-transport-check'])
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            logs=base.run(['docker','logs',self.api],check=False)
            if 'EI_SECURE_API_READY' in logs.stdout:break
            info=json.loads(base.run(['docker','inspect',self.api]).stdout)[0]
            if not info['State']['Running']:raise RuntimeError('Native API exited: '+logs.stderr)
            time.sleep(.1)
        else:raise TimeoutError('Native API readiness')
        r,out=self.api_call('native-api-settings')
        self.check('NATIVE_API_REAL_SETTINGS_RPC', 'http/1.1200' in out and 'grpc-status:0' in out and '/auth/oidc/login' in out,{'response':repr(r.stdout)})
        negotiated=base.run(['docker','logs',self.api],check=False).stdout
        self.check('NATIVE_API_NEGOTIATED_PROFILE','TLSv1_3' in negotiated and ('TLS13_AES_256_GCM_SHA384' in negotiated or 'TLS13_CHACHA20_POLY1305_SHA256' in negotiated),{'observed':negotiated[-1800:]})
        r,out=self.api_call('native-api-profile',method='Profile')
        self.check('NATIVE_API_UNAUTHENTICATED_PROFILE_REFUSED','grpc-status:16' in out or 'grpc-status:7' in out,{'response':repr(r.stdout)})
        r,out=self.api_call('native-api-bad-token',authorization='Bearer not-a-valid-token')
        self.check('NATIVE_API_INVALID_BEARER_REFUSED','grpc-status:16' in out,{'response':repr(r.stdout)})
        for name,kwargs in [('missing-cert',{'no_cert':True}),('wrong-ca',{'role':'wrong-ca'}),('revoked',{'role':'revoked'}),('unassigned-identity',{'role':'intruder'}),('wrong-host',{'hostname':'wrong-api'}),('tls12',{'tls12':True})]:
            r,out=self.api_call('native-api-'+name,**kwargs)
            self.check('NATIVE_API_'+name.upper().replace('-','_')+'_REFUSED','grpc-status:0' not in out and 'http/1.1200' not in out,{'exitCode':r.returncode,'diagnostic':r.stderr[-1000:]})
        name=self.ident+'-native-plaintext';self.resources.append(name)
        plain_code="import socket\ns=socket.create_connection(('api-fixture',8080),timeout=2)\ns.sendall(b'GET / HTTP/1.1\\r\\nHost: api-fixture\\r\\n\\r\\n')\ntry: data=s.recv(4096)\nexcept (OSError,TimeoutError): data=b''\nprint(repr(data))\n"
        r=self.command('native-api-plaintext',self.base_container(name)+['--rm','--entrypoint','python',self.image,'-c',plain_code],check=False)
        self.check('NATIVE_API_PLAINTEXT_REFUSED',r.returncode==0 and 'HTTP/' not in r.stdout,{'observed':r.stdout.strip()})
        r,out=self.api_call('native-api-after-refusals')
        self.check('NATIVE_API_AVAILABLE_AFTER_REFUSALS','http/1.1200' in out and 'grpc-status:0' in out)
        cname,args=self.candidate('native-api-missing-key',role='api',api=True,missing=True)
        r=self.command('native-api-missing-key',args+['--rm',self.image,'-c','/config','energy-transport-check'],check=False,timeout=12)
        self.check('NATIVE_API_MISSING_KEY_STARTUP_REFUSED',r.returncode!=0 and 'EI_SECURE_API_READY' not in r.stdout)
    def cleanup(self):
        if hasattr(self,'api'):
            r=base.run(['docker','logs',self.api],check=False);(self.directory/'native-api.log').write_text(r.stdout+r.stderr)
        super().cleanup()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-dir',required=True,type=Path);p.add_argument('--machines',required=True,type=Path);a=p.parse_args()
    if a.run_dir.exists() or a.run_dir.is_symlink():p.error('Fresh nonexistent directory required')
    ancestor=a.run_dir.resolve()
    while not ancestor.exists():ancestor=ancestor.parent
    if shutil.disk_usage(ancestor).free<4*2**30:p.error('Approved 4 GiB disk floor not met; no runtime started')
    f=Fixture(a.run_dir,a.machines);error=None
    try:f.setup();f.tests()
    except Exception as e:error=f'{type(e).__name__}: {e}'
    finally:
        try:f.cleanup()
        except Exception as e:error=(error+'; ' if error else '')+'cleanup: '+str(e)
        f.save(error)
    print(json.dumps({'result':'FAIL' if error else 'PASS_NATIVE_COMPONENTS','error':error,'checks':len(f.results)}));return 1 if error else 0
if __name__=='__main__':raise SystemExit(main())
