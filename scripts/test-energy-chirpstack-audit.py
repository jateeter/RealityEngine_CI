#!/usr/bin/env python3
"""Real migrations, TLS Redis audit and confirmed-record crash recovery. No radio/MQTT."""
import argparse,hashlib,importlib.util,json,os,secrets,shutil,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('native_fixture',Path(__file__).with_name('test-energy-chirpstack-native.py'))
native=importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
base=native.base
REDIS=native.pg.REDIS
def decode_request_log(value):
    """Independent decoder for the pinned ApiRequestLog length-delimited fields."""
    data=value.encode('latin-1');offset=0;fields={}
    def integer():
        nonlocal offset
        result=0
        for shift in range(0,64,7):
            if offset>=len(data):raise ValueError('Truncated audit varint')
            byte=data[offset];offset+=1;result|=(byte&127)<<shift
            if byte<128:return result
        raise ValueError('Oversized audit varint')
    while offset<len(data):
        key=integer();field=key>>3
        if key&7!=2 or field not in (1,2,3):raise ValueError('Unexpected audit field')
        length=integer()
        if length>len(data)-offset:raise ValueError('Truncated audit field')
        body=data[offset:offset+length];offset+=length
        if field in (1,2):
            if field in fields:raise ValueError('Duplicate audit identity field')
            fields[field]=body.decode('utf-8')
    if not fields.get(1) or not fields.get(2):raise ValueError('Missing audit service/method')
    return {'service':fields[1],'method':fields[2],'payloadSHA256':hashlib.sha256(data).hexdigest()}

class Fixture(native.Fixture):
    def command(self,name,args,**kwargs):
        if name=='postgres-container':
            for mount in ('data','runtime'):
                folder=self.directory/('persistent-pg-'+mount);folder.mkdir(mode=0o700)
                owner=self.ident+'-prepare-'+mount;self.resources.append(owner)
                prep=self.base_container(owner);prep[prep.index('--user')+1]='0:0'
                self.command('prepare-pg-'+mount,prep+['--rm','--cap-add','CHOWN','--mount',f'type=bind,src={folder},dst=/owned','--entrypoint','chown',native.pg.PG,'70:70','/owned'])
                index=next(i for i,v in enumerate(args) if v.startswith('/'+mount+':rw,uid=70'))
                args[index-1:index+1]=['--mount',f'type=bind,src={folder},dst=/{mount}']
        if name=='native-api-start':args=args+['--application']
        return super().command(name,args,**kwargs)
    def setup(self):
        super().setup()
        self.password=secrets.token_hex(32);self.audit_prefix=self.ident+':audit:'
        self.audit_key=self.audit_prefix+'api:stream:request'
        for role in ('probe','api','intruder','revoked','wrong-ca'):
            p=self.directory/'identities'/role/'redis-password';p.write_text(self.password);p.chmod(0o600)
        self.pki('issue','redis','--kind','server','--dns','redis-fixture');self.identity('redis')
        self.redis=self.ident+'-redis';self.resources.append(self.redis)
        self.redis_config=self.directory/'redis-config';self.redis_config.mkdir(mode=0o700)
        self.redis_data=self.directory/'redis-data';self.redis_data.mkdir(mode=0o700)
        (self.redis_config/'users.acl').write_text('user default off\nuser app on #'+hashlib.sha256(self.password.encode()).hexdigest()+' ~'+self.audit_prefix+'* +@connection +xadd +xrange +xlen +info\n')
        (self.redis_config/'redis.conf').write_text('port 0\ntls-port 6380\ntls-cert-file /identity/cert.pem\ntls-key-file /identity/key.pem\ntls-ca-cert-file /identity/ca.crt\ntls-auth-clients yes\ntls-protocols "TLSv1.3"\ntls-ciphersuites TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256\naclfile /config/users.acl\ndir /data\nappendonly yes\nappendfsync always\nauto-aof-rewrite-percentage 0\nsave ""\n')
        for p in self.redis_config.iterdir():p.chmod(0o600)
        args=self.base_container(self.redis,'redis')+['--network-alias','redis-fixture','--network-alias','wrong-redis','--mount',f'type=bind,src={self.redis_config},dst=/config,readonly','--mount',f'type=bind,src={self.redis_data},dst=/data','-d','--entrypoint','redis-server',REDIS,'/config/redis.conf']
        self.command('redis-start',args)
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if self.redis_probe('redis-ready',['PING'],check=False).stdout.strip()=='PONG':break
            time.sleep(.2)
        else:raise TimeoutError('Redis readiness')
        for folder in self.config.iterdir():
            p=folder/'chirpstack.toml';p.write_text(p.read_text()+f'\n[redis]\nservers=["rediss://redis-fixture:6380/0"]\nkey_prefix="{self.audit_prefix}"\nmax_open_connections=4\n[monitoring]\napi_request_log_max_history=1000\n')
        # Real migration failure must propagate from the blocking migration worker.
        self.pg_exec('create-denied-schema',['psql','-h','/runtime','-U','postgres','-v','ON_ERROR_STOP=1','-c','CREATE DATABASE migration_denied OWNER postgres;'])
        p=self.config/'denied';p.mkdir(mode=0o700);(p/'chirpstack.toml').write_text((self.config/'good/chirpstack.toml').read_text().replace('/chirpstack?','/migration_denied?'))
        self.install_pg_file('pg_hba.conf','local all all trust\nhostssl chirpstack,migration_denied probe 0.0.0.0/0 cert clientcert=verify-full\nhostnossl all all 0.0.0.0/0 reject\nhost all all 0.0.0.0/0 reject\n')
        self.pg_exec('reload-hba',['psql','-h','/runtime','-U','postgres','-c','SELECT pg_reload_conf();'])
        r=self.app_run('migration-denied',config='denied')
        self.check('APP_MIGRATION_PERMISSION_FAILURE_PROPAGATED',r.returncode==1 and 'permission denied' in r.stderr.lower() and 'EI_MIGRATIONS_REDIS_READY' not in r.stdout,{'diagnostic':r.stderr[-1500:]})
        self.pg_exec('provision-required-trigram-extension',['psql','-h','/runtime','-U','postgres','-d','chirpstack','-v','ON_ERROR_STOP=1','-c','CREATE EXTENSION pg_trgm;'])
        self.extension=self.query('required-extension-version',"SELECT extname||'|'||extversion FROM pg_extension WHERE extname='pg_trgm';").stdout.strip()
        self.check('APP_REQUIRED_EXTENSION_PROVISIONED',self.extension.startswith('pg_trgm|'),{'observed':self.extension})
        r=self.app_run('migrate-application')
        self.check('APP_REAL_MIGRATIONS_SUCCEEDED',r.returncode==0 and 'EI_MIGRATIONS_REDIS_READY' in r.stdout,{'observed':r.stdout[-1200:]})
        # Upstream seed account is not an authorized operational identity.
        self.query('disable-default-seed-admin',"UPDATE \"user\" SET is_active=false WHERE email='admin';")
        disabled=self.query('seed-admin-disabled',"SELECT is_active::text FROM \"user\" WHERE email='admin';").stdout.strip()
        self.check('APP_SEED_ADMIN_DISABLED',disabled=='false')
        self.versions=self.query('migration-ledger','SELECT version FROM __diesel_schema_migrations ORDER BY version;').stdout.strip().splitlines()
        expected=json.loads(Path(os.environ['EI_EXPECTED_MIGRATIONS']).read_text())
        self.check('APP_COMPLETE_MIGRATION_LEDGER_MATCHES_SOURCE',self.versions==expected,{'actual':self.versions,'expected':expected})
        self.query('durability-marker-commit','CREATE TABLE ei_durability(id integer PRIMARY KEY); INSERT INTO ei_durability VALUES(1);')
    def candidate(self,name,role='probe',**kwargs):
        cname,args=super().candidate(name,role=role,**kwargs)
        args+=['--mount',f'type=bind,src={self.directory}/identities/probe,dst=/pg-identity,readonly']
        for k in ('CERT','KEY','CRL'):
            variable='EI_CHIRPSTACK_PG_'+k+'='
            value='/pg-identity/'+{'CERT':'cert.pem','KEY':'key.pem','CRL':'ca.crl'}[k]
            if not kwargs.get('api'):
                # Existing connector-negative tests retain their requested credentials.
                continue
            args+=['--env',variable+value]
        for k,v in [('CERT','cert.pem'),('KEY','key.pem'),('CRL','ca.crl'),('CA','ca.crt'),('PASSWORD_FILE','redis-password')]:args+=['--env','EI_CHIRPSTACK_REDIS_'+k+'=/identity/'+v]
        if kwargs.get('api'):
            args+=['--mount',f'type=bind,src={self.directory}/identities/probe,dst=/redis-identity,readonly']
            for k,v in [('CERT','cert.pem'),('KEY','key.pem'),('CRL','ca.crl'),('CA','ca.crt'),('PASSWORD_FILE','redis-password')]:args+=['--env','EI_CHIRPSTACK_REDIS_'+k+'=/redis-identity/'+v]
        return cname,args
    def app_run(self,name,config='good'):
        cname,args=self.candidate(name,config=config)
        return self.command(name,args+['--rm',self.image,'-c','/config','energy-transport-check','--application','--database'],check=False,timeout=60)
    def redis_probe(self,name,arguments,check=True,role='probe',no_cert=False,plaintext=False,host='redis-fixture'):
        cname=self.ident+'-'+name;self.resources.append(cname)
        commands=[x for x in arguments if x!='--json']
        code="import ssl,socket,json,sys\n"
        code+="s=socket.create_connection(("+repr(host)+",6380),timeout=4)\n"
        if not plaintext:
            code+="c=ssl.create_default_context(cafile='/identity/ca.crt')\nc.minimum_version=c.maximum_version=ssl.TLSVersion.TLSv1_3\n"
            if not no_cert:code+="c.load_cert_chain('/identity/cert.pem','/identity/key.pem')\n"
            code+="s=c.wrap_socket(s,server_hostname="+repr(host)+")\nprint('Verified Redis TLS '+s.version()+' '+s.cipher()[0],file=sys.stderr)\n"
        code+="f=s.makefile('rb')\ndef read():\n t=f.read(1); line=f.readline()\n if not t or not line.endswith(b'\\r\\n'):raise RuntimeError('Incomplete Redis response')\n value=line[:-2]\n if t==b'+':return value.decode('latin-1')\n if t==b'-':raise RuntimeError(value.decode('latin-1'))\n if t==b':':return int(value)\n if t==b'*':return [read() for _ in range(int(value))]\n if t==b'$':\n  n=int(value)\n  if n<0:return None\n  data=f.read(n); tail=f.read(2)\n  if len(data)!=n or tail!=b'\\r\\n':raise RuntimeError('Incomplete Redis bulk response')\n  return data.decode('latin-1')\n raise RuntimeError('Unknown Redis response type')\ndef send(args):\n values=[x.encode() for x in args]\n s.sendall(b'*'+str(len(values)).encode()+b'\\r\\n'+b''.join(b'$'+str(len(v)).encode()+b'\\r\\n'+v+b'\\r\\n' for v in values))\n return read()\n"
        if not plaintext:code+="with open('/identity/redis-password') as p:password=p.read().strip()\nsend(['AUTH','app',password])\n"
        code+="value=send("+repr(commands)+")\nprint(json.dumps(value) if isinstance(value,(list,dict)) else value)\n"
        return self.command(name,self.base_container(cname,role)+['--rm','--entrypoint','python',self.image,'-c',code],check=check,timeout=12)
    def stream_records(self):
        r=self.redis_probe('read-audit-stream',['--json','XRANGE',self.audit_key,'-','+'])
        return json.loads(r.stdout)
    def tests(self):
        # Native transport suite now runs the API with real migrations and Redis auditing.
        super().tests()
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            rows=self.stream_records()
            if len(rows)>=4:break
            time.sleep(.1)
        decoded=[dict(id=identity,**decode_request_log(fields[fields.index('request')+1])) for identity,fields in rows]
        methods=[entry['method'] for entry in decoded]
        self.check('APP_REAL_API_REDIS_AUDIT_READBACK',methods.count('Settings')>=2 and 'Profile' in methods and all(entry['service']=='api.InternalService' for entry in decoded),{'streamIDs':[v[0] for v in rows],'decodedRecords':decoded})
        self.confirmed_audit=rows
        info=self.redis_probe('redis-persistence',['INFO','persistence']).stdout
        self.check('APP_REDIS_AOF_ENABLED','aof_enabled:1' in info)
        for name,kwargs in [('missing-cert',{'no_cert':True}),('wrong-ca',{'role':'wrong-ca'}),('wrong-host',{'host':'wrong-redis'}),('plaintext',{'plaintext':True})]:
            r=self.redis_probe('redis-refuse-'+name,['PING'],check=False,**kwargs)
            self.check('APP_REDIS_'+name.upper().replace('-','_')+'_REFUSED',r.returncode!=0 and 'PONG' not in r.stdout,{'diagnostic':r.stderr[-1000:]})
        # Kill rather than clean shutdown, and preserve the acknowledged stream entries.
        self.command('redis-crash',['docker','kill','--signal','KILL',self.redis])
        self.command('redis-restart',['docker','start',self.redis])
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if self.redis_probe('redis-recovery-ready',['PING'],check=False).stdout.strip()=='PONG':break
            time.sleep(.2)
        recovered=self.stream_records()
        self.check('APP_CONFIRMED_AUDIT_SURVIVES_REDIS_CRASH',recovered==self.confirmed_audit,{'streamIDs':[v[0] for v in recovered]})
        # Open an uncommitted native DB transaction and prove it active before the crash.
        self.command('postgres-stage-uncommitted',['docker','exec','--user','70:70','-d',self.database,'psql','-h','/runtime','-U','probe','-d','chirpstack','-c','BEGIN; INSERT INTO ei_durability VALUES(2); SELECT pg_sleep(60); COMMIT;'])
        deadline=time.monotonic()+5;active=False
        while time.monotonic()<deadline:
            active=self.query('postgres-open-transaction',"SELECT count(*) FROM pg_stat_activity WHERE state='active' AND wait_event='PgSleep' AND query LIKE 'BEGIN; INSERT INTO ei_durability%';").stdout.strip()=='1'
            if active:break
            time.sleep(.1)
        self.check('APP_UNCOMMITTED_WINDOW_OBSERVED',active)
        self.command('postgres-crash',['docker','kill','--signal','KILL',self.database])
        self.command('postgres-container-restart',['docker','start',self.database])
        self.command('postgres-recovery-start',['docker','exec','--user','70:70','-d','--env','OPENSSL_CONF=/runtime/openssl.cnf',self.database,'bash','-c','exec postgres -D /data -c config_file=/runtime/postgresql.conf >> /runtime/postgres.log 2>&1'])
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if base.run(['docker','exec','--user','70:70',self.database,'pg_isready','-h','/runtime','-U','postgres'],check=False).returncode==0:break
            time.sleep(.2)
        ids=self.query('durability-after-crash','SELECT id FROM ei_durability ORDER BY id;').stdout.strip()
        self.check('APP_POSTGRES_COMMIT_SURVIVES_UNCOMMITTED_ROLLS_BACK',ids=='1')
        versions=self.query('migrations-after-crash','SELECT version FROM __diesel_schema_migrations ORDER BY version;').stdout.strip().splitlines()
        self.check('APP_MIGRATIONS_SURVIVE_POSTGRES_CRASH',versions==self.versions)
        extension=self.query('extension-after-crash',"SELECT extname||'|'||extversion FROM pg_extension WHERE extname='pg_trgm';").stdout.strip()
        self.check('APP_EXTENSION_SURVIVES_POSTGRES_CRASH',extension==self.extension)
        self.command('native-api-stop',['docker','stop','--time','2',self.api])
        self.command('native-api-restart',['docker','start',self.api])
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            r,out=self.api_call('app-api-after-recovery')
            if 'grpc-status:0' in out:break
            time.sleep(.2)
        self.check('APP_API_MIGRATIONS_REENTER_AND_AUDIT_AFTER_RECOVERY','grpc-status:0' in out)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            final=self.stream_records()
            if len(final)>len(recovered):break
            time.sleep(.1)
        self.check('APP_POST_RECOVERY_AUDIT_APPENDED',len(final)>len(recovered) and final[:len(recovered)]==recovered)
        logs=base.run(['docker','logs',self.api],check=False).stdout
        self.check('APP_NO_AUDIT_SINK_ERROR','Log request error' not in logs)
    def cleanup(self):
        if hasattr(self,'redis'):
            r=base.run(['docker','logs',self.redis],check=False);(self.directory/'redis.log').write_text(r.stdout+r.stderr)
        super().cleanup()
    def save(self,error=None):
        super().save(error)
        p=self.directory/'summary.json';s=json.loads(p.read_text());s.update(kind='NATIVE_CHIRPSTACK_AUDIT_MIGRATION_CONFIRMED_RECORD_CRASH_QUALIFICATION',auditHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            redisRuntimeTested=True,heldReasons=['Full radio/MQTT network-server orchestration and production deployment remain unqualified.','Asynchronous audit before-enqueue/outage and host-loss durability remain unqualified.'],applicationChecks=[x for x in self.results if x['name'].startswith('APP_')],durabilityBoundary='Acknowledged Redis stream entries and committed PostgreSQL data across SIGKILL/container restart on one hosted filesystem. No power-loss, host-loss, replication or cross-database atomicity claim.',auditResponseAtomicityQualified=False,
            auditDeliveryLimit='Upstream audit writer remains asynchronous/best-effort. API response is not an audit commit receipt; crash-before-enqueue/outage loss is not covered by confirmed-record recovery.',fullChirpstackServerQualified=False)
        p.write_text(json.dumps(s,indent=2)+'\n')
def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--machines',type=Path,required=True);a=p.parse_args()
    if a.run_dir.exists() or a.run_dir.is_symlink():p.error('Fresh nonexistent directory required')
    parent=a.run_dir.resolve()
    while not parent.exists():parent=parent.parent
    if shutil.disk_usage(parent).free<4*2**30:p.error('Approved disk floor not met')
    f=Fixture(a.run_dir,a.machines);error=None
    try:f.setup();f.tests()
    except Exception as e:error=f'{type(e).__name__}: {e}'
    finally:
        try:f.cleanup()
        except Exception as e:error=(error+'; ' if error else '')+'cleanup: '+str(e)
        f.save(error)
    print(json.dumps({'result':'FAIL' if error else 'PASS_CONFIRMED_RECORD_SCOPE','error':error,'checks':len(f.results)}));return bool(error)
if __name__=='__main__':raise SystemExit(main())
