#!/usr/bin/env python3
"""Strict-TLS PostgreSQL candidate fixture; Redis and stock ChirpStack API stay held.

Uses approved images, private task PKI and only labeled ephemeral resources.
PostgreSQL data is bounded tmpfs: this does not qualify persistence/recovery.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

BASE=Path(__file__).with_name('test-energy-mqtt-tls.py')
spec=importlib.util.spec_from_file_location('owned_mqtt_fixture',BASE)
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
PG='docker.io/library/postgres@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325'
REDIS='redis@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe'


class Fixture(base.Fixture):
    def save(self,error=None):
        super().save(error)
        p=self.directory/'summary.json';v=json.loads(p.read_text())
        v.update(kind='CHIRPSTACK_DEPENDENCY_TLS_COMPONENTS_NOT_FULL_SERVER_QUALIFICATION',
                 baseHarnessSHA256=v['sourceSHA256'],sourceSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 image=None,mqttRuntimeStarted=False,postgresImage=PG,redisImage=REDIS,redisRuntimeTested=False,vulnerabilityScan='NOT_PERFORMED_BY_SERVICE_FIXTURE',chirpstackServerStarted=False,
                 chirpstackPostgresCompatibilityQualified=False,postgresPersistenceQualified=False,
                 heldReasons=['Stock API has no native TLS configuration.','Stock PostgreSQL connector uses no client certificate.','No new plaintext or non-mTLS deficiency has been approved.'])
        p.write_text(json.dumps(v,indent=2)+'\n')

    def pg_exec(self,name,args,*,input=None,check=True):
        return self.command(name,['docker','exec','--user','70:70',*(['-i'] if input is not None else []),self.database,*args],input=input,check=check)

    def install_pg_file(self,name,text):
        if name not in ('server.key','server.crt','ca.crt','ca.crl','openssl.cnf','postgresql.conf','pg_hba.conf'):
            raise ValueError('Unknown task DB file')
        self.pg_exec('pg-file-'+name,['bash','-c','umask 077; cat > /runtime/'+name],input=text)

    def setup(self):
        self.directory.mkdir(parents=True,mode=0o700)
        self.directory.chmod(0o700)
        self.command('postgres-image-inspect',['docker','image','inspect',PG])
        self.command('probe-image-inspect',['docker','image','inspect',base.PROBE_IMAGE])
        self.pki('init')
        for role in ('intruder','revoked'):
            self.pki('issue',role,'--kind','client')
        self.pki('revoke','revoked')
        self.pki('init',wrong=True)
        self.pki('issue','wrong-ca','--kind','client',wrong=True)
        for role in ('intruder','revoked'):self.identity(role)
        self.identity('wrong-ca',wrong=True)
        self.command('network-create',['docker','network','create','--internal','--label',base.LABEL+'='+self.ident,self.network])
        sys.path.insert(0,str(base.ROOT/'scripts/lib'))
        import re_tls_server
        self.crypto_conf=re_tls_server.openssl_conf_text(False)
        for role in ('intruder','revoked','wrong-ca'):
            (self.directory/'identities'/role/'openssl.cnf').write_text(self.crypto_conf)
        for role,kind,dns in [('database','server','pg-fixture'),('cache','server','redis-fixture'),('probe','client',None)]:
            args=['issue',role,'--kind',kind]
            if dns: args+=['--dns',dns]
            self.pki(*args);path=self.identity(role)
            (path/'openssl.cnf').write_text(self.crypto_conf);(path/'openssl.cnf').chmod(0o600)
        self.database=self.ident+'-postgres';self.resources.append(self.database)
        args=self.base_container(self.database)
        args[args.index('--user')+1]='70:70'
        args+=['--network-alias','pg-fixture','--network-alias','wrong-db',
               '--tmpfs','/data:rw,uid=70,gid=70,mode=0700,size=256m',
               '--tmpfs','/runtime:rw,uid=70,gid=70,mode=0700,size=8m','-d',PG,'bash','-c','exec sleep 1800']
        self.command('postgres-container',args)
        for src,dst in [('key.pem','server.key'),('cert.pem','server.crt'),('ca.crt','ca.crt'),('ca.crl','ca.crl')]:
            self.install_pg_file(dst,(self.directory/'identities/database'/src).read_text())
        self.install_pg_file('openssl.cnf',self.crypto_conf)
        self.pg_exec('postgres-initdb',['initdb','-D','/data','--auth-local=trust','--auth-host=reject','--no-instructions'])
        self.install_pg_file('pg_hba.conf','local all all trust\nhostssl chirpstack probe 0.0.0.0/0 cert clientcert=verify-full\nhostnossl all all 0.0.0.0/0 reject\nhost all all 0.0.0.0/0 reject\n')
        self.install_pg_file('postgresql.conf',"""data_directory='/data'
hba_file='/runtime/pg_hba.conf'
listen_addresses='*'
port=5432
ssl=on
ssl_cert_file='/runtime/server.crt'
ssl_key_file='/runtime/server.key'
ssl_ca_file='/runtime/ca.crt'
ssl_crl_file='/runtime/ca.crl'
ssl_min_protocol_version='TLSv1.3'
ssl_max_protocol_version='TLSv1.3'
ssl_ecdh_curve='secp384r1'
unix_socket_directories='/runtime'
max_connections=10
shared_buffers='16MB'
work_mem='1MB'
min_wal_size='32MB'
max_wal_size='64MB'
logging_collector=off
""")
        self.command('postgres-start',['docker','exec','--user','70:70','-d','--env','OPENSSL_CONF=/runtime/openssl.cnf',
                     self.database,'bash','-c','exec postgres -D /data -c config_file=/runtime/postgresql.conf > /runtime/postgres.log 2>&1'])
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            r=base.run(['docker','exec','--user','70:70',self.database,'pg_isready','-h','/runtime','-U','postgres'],check=False)
            if r.returncode==0:break
            time.sleep(.2)
        else:raise TimeoutError('PostgreSQL readiness')
        self.pg_exec('postgres-role',['psql','-h','/runtime','-U','postgres','-v','ON_ERROR_STOP=1','-c','CREATE ROLE probe LOGIN;'])
        self.pg_exec('postgres-database',['psql','-h','/runtime','-U','postgres','-v','ON_ERROR_STOP=1','-c','CREATE DATABASE chirpstack OWNER probe;'])

    def query(self,name,sql,*,role='probe',host='pg-fixture',check=True,no_cert=False,plaintext=False):
        cname=self.ident+'-'+name;self.resources.append(cname)
        args=self.base_container(cname,role)+['--rm','--env','OPENSSL_CONF=/identity/openssl.cnf',
             '--env','PGSSLMODE=verify-full','--env','PGSSLROOTCERT=/identity/ca.crt','--env','PGSSLCRL=/identity/ca.crl',
             '--env','PGSSLCERT=/identity/cert.pem','--env','PGSSLKEY=/identity/key.pem','--env','PGCONNECT_TIMEOUT=5',
             PG,'psql','-X','-A','-t','-h',host,'-U','probe','-d','chirpstack','-v','ON_ERROR_STOP=1','-c',sql]
        if no_cert:
            for variable in ('PGSSLCERT=/identity/cert.pem','PGSSLKEY=/identity/key.pem'):
                index=args.index(variable);del args[index-1:index+1]
        if plaintext:args[args.index('PGSSLMODE=verify-full')]='PGSSLMODE=disable'
        return self.command(name,args,check=check)

    def tests(self):
        version=self.query('postgres-version','select version();').stdout.strip()
        self.check('GENUINE_POSTGRES17_RUNTIME','PostgreSQL 17.12' in version)
        result=self.query('postgres-tls',"select ssl,version,cipher,client_dn from pg_stat_ssl where pid=pg_backend_pid();").stdout.strip()
        columns=result.split('|')
        self.check('POSTGRES_TLS13_CERT_IDENTITY',len(columns)==4 and columns[0]=='t' and columns[1]=='TLSv1.3' and columns[2] in ('TLS_AES_256_GCM_SHA384','TLS_CHACHA20_POLY1305_SHA256') and 'CN=probe' in columns[3],{'observed':result})
        self.query('postgres-commit',"create table fixture (id integer primary key, value numeric(9,3)); insert into fixture values (1,1.234);")
        self.query('postgres-rollback',"begin; insert into fixture values (2,9.999); rollback;")
        rows=self.query('postgres-readback','select id,value from fixture order by id;').stdout.strip()
        self.check('POSTGRES_COMMIT_ROLLBACK_READBACK',rows=='1|1.234')
        # Same trusted CA but wrong client CN cannot impersonate SQL role probe.
        r=self.query('postgres-wrong-client','select 1;',role='intruder',check=False)
        self.check('POSTGRES_CLIENT_CN_MISMATCH_REFUSED',r.returncode!=0 and 'certificate authentication failed' in r.stderr.lower())
        r=self.query('postgres-wrong-host','select 1;',host='wrong-db',check=False)
        self.check('POSTGRES_HOSTNAME_MISMATCH_REFUSED',r.returncode!=0 and 'does not match host name' in r.stderr.lower())
        for role in ('revoked','wrong-ca'):
            r=self.query('postgres-'+role,'select 1;',role=role,check=False)
            expected='unknown ca' if role=='wrong-ca' else 'certificate revoked'
            server=self.pg_exec('postgres-'+role+'-server-log',['cat','/runtime/postgres.log']).stdout.lower()
            self.check('POSTGRES_'+role.upper().replace('-','_')+'_REFUSED',r.returncode!=0 and (expected in r.stderr.lower() or expected in server),{'clientError':r.stderr.strip(),'serverVerificationObserved':('unable to get local issuer certificate' if role=='wrong-ca' else 'certificate revoked') in server})
        r=self.query('postgres-no-cert','select 1;',no_cert=True,check=False)
        self.check('POSTGRES_MISSING_CLIENT_CERT_REFUSED',r.returncode!=0 and 'certificate' in r.stderr.lower())
        r=self.query('postgres-plaintext','select 1;',plaintext=True,check=False)
        self.check('POSTGRES_PLAINTEXT_REFUSED',r.returncode!=0 and 'no encryption' in r.stderr.lower())
        name=self.ident+'-pg-tls12';self.resources.append(name)
        args=self.base_container(name,'probe')+['--rm',base.PROBE_IMAGE,'s_client','-connect','pg-fixture:5432','-starttls','postgres','-tls1_2',
             '-CAfile','/identity/ca.crt','-cert','/identity/cert.pem','-key','/identity/key.pem']
        r=self.command('postgres-tls12-refused',args,input='',check=False)
        self.check('POSTGRES_TLS12_REFUSED',r.returncode!=0 and 'protocol version' in r.stderr.lower())
        held=base.run(['docker','ps','-aq','--filter','label='+base.LABEL+'='+self.ident,'--filter','ancestor=docker.io/chirpstack/chirpstack@sha256:8dc272e14f323c1cbc437a3fda2eff6a130bea060db9eb906d3a5bbdba772f74']).stdout.strip()
        self.check('STOCK_CHIRPSTACK_TRANSPORT_HELD',not held,{'apiNativeTls':False,'postgresClientCertificate':False,'serverStarted':False})

    def cleanup(self):
        if hasattr(self,'database'):
            for name,args in [('postgres-server.log',['cat','/runtime/postgres.log']),
                              ('postgres-fixture-dump.sql',['pg_dump','-h','/runtime','-U','postgres','--inserts','chirpstack'])]:
                r=base.run(['docker','exec','--user','70:70',self.database,*args],check=False)
                (self.directory/name).write_text(r.stdout+r.stderr)
        super().cleanup()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run-dir',required=True,type=Path);parser.add_argument('--machines',required=True,type=Path);args=parser.parse_args()
    if args.run_dir.is_symlink() or (args.run_dir.exists() and (not args.run_dir.is_dir() or any(args.run_dir.iterdir()))):parser.error('Fresh empty run directory required')
    ancestor=args.run_dir.resolve()
    while not ancestor.exists(): ancestor=ancestor.parent
    if shutil.disk_usage(ancestor).free<4*2**30:parser.error('Approved 4 GiB disk floor not met; no runtime started')
    f=Fixture(args.run_dir,args.machines);error=None
    try:f.setup();f.tests()
    except Exception as exc:error=f'{type(exc).__name__}: {exc}'
    finally:
        try:f.cleanup()
        except Exception as exc:error=(error+'; ' if error else '')+'cleanup: '+str(exc)
        f.save(error)
    print(json.dumps({'result':'FAIL' if error else 'PASS_COMPONENTS_SERVER_HELD','checks':len(f.results),'error':error,'runDirectory':str(args.run_dir)}))
    return 1 if error else 0


if __name__=='__main__':raise SystemExit(main())
