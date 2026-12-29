#!/usr/bin/env python3
"""Owned MQTT5/mTLS -> durable receiver -> native shared PE/RE qualification.

Synthetic same-host fixture, not a production collector or domain admission.
Uses only the exact cached qualified image; installs/pulls nothing itself.
"""
import argparse
from collections import Counter
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import traceback

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI/'scripts/lib'))
from re_tls_server import ensure_profile, openssl_conf_text
from voting_set import VOTING_RUNTIMES as VOTERS


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


shared = load('mqtt_native_shared', CI/'scripts/test-energy-shared-source.py')
base = load('mqtt_native_broker', CI/'scripts/test-energy-mqtt-tls.py')
write, sha = shared.write, shared.sha
WIRE_CASES = ('COMMITTED_WIRE_READBACK', 'DUPLICATE_WIRE_REFUSED',
              'RETAINED_WIRE_REFUSED', 'FOREIGN_OWNER_WIRE_REFUSED')


def decode_delivery(line, expected):
    flag, topic, body = line.split(' ', 2)
    if flag not in ('0', '1'):
        raise ValueError('Invalid retained metadata')
    payload = json.loads(body)
    canonical = lambda value: json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    if topic != expected['topic'] or canonical(payload) != canonical(expected['payload']):
        raise ValueError('Broker delivery differs from published topic/payload')
    return {'topic': topic, 'payload': payload, 'retained': flag == '1'}


def wire_complete(rows):
    return (Counter((r['runtime'], r['case']) for r in rows) ==
            Counter((v, c) for v in VOTERS for c in WIRE_CASES)
            and all(r['result'] == 'PASS' for r in rows))


def hostname_refused(result):
    text=(result.stdout+result.stderr).lower()
    return result.returncode!=0 and any(t in text for t in ('host name','hostname','certificate verify failed'))


def qualified_image(info, binding):
    """Docker classic reports config ID; containerd may report the pinned index ID."""
    return (binding['image'] in info.get('RepoDigests', [])
        and info.get('Id') in (binding['imageID'], binding['image'].split('@')[1])
        and info.get('Architecture') == 'arm64' and info.get('Os') == 'linux'
        and info.get('Config', {}).get('Labels', {}).get('org.opencontainers.image.revision') == binding['sourceRevision'])


class Broker(base.Fixture):
    def __init__(self, directory, machines, manifest):
        super().__init__(directory, machines)
        self.manifest = manifest
        self.deliveries = []
        self.port = None

    def save(self, error=None):
        if self.directory.exists():
            write(self.directory/'summary.json', {'image': base.IMAGE,
                'fixtureId': self.ident, 'results': self.results,
                'deliveries': self.deliveries, 'commands': self.commands,
                'error': error, 'domainAdmission': False, 'productionAuthorization': False})

    def setup(self):
        self.directory.mkdir(mode=0o700)
        binding = json.loads((CI/'config/energy-mosquitto-image.json').read_text())
        info = json.loads(self.command('image-inspect', ['docker','image','inspect',base.IMAGE]).stdout)[0]
        self.check('EXACT_QUALIFIED_IMAGE_ID', qualified_image(info, binding),
            {'id':info['Id'],'repoDigests':info.get('RepoDigests'),'architecture':info.get('Architecture')})
        inventory = self.command('packages', ['docker','run','--rm','--pull=never',
            '--network','none','--read-only','--cap-drop','ALL','--user',self.uid,
            '--entrypoint','/bin/sh',base.IMAGE,'-c','apk info -v | sort']).stdout
        self.check('BUSYBOX_FIXED_FLOOR', bool(base.fixed_busybox_packages(inventory)))
        self.check('SQLITE_FIXED_FLOOR', bool(base.fixed_sqlite_package(inventory)))
        self.pki('init')
        self.pki('issue','mqtt-broker','--kind','server','--dns','mqtt-fixture','--dns','localhost','--ip','127.0.0.1')
        for name in ('producer','consumer','intruder','revoked'):
            self.pki('issue',name,'--kind','client')
        self.pki('revoke','revoked')
        self.pki('init',wrong=True); self.pki('issue','wrong-ca','--kind','client',wrong=True)
        for name in ('mqtt-broker','producer','consumer','intruder','revoked'):
            self.identity(name)
        self.identity('wrong-ca',wrong=True)
        config = self.directory/'config'; config.mkdir(mode=0o700)
        points = [p for d in self.manifest['devices'] for p in d['points']]
        topics = [f're/energy/v004/shared-energy/{v}{suffix}/telemetry/{p["sourceId"]}'
                  for v in VOTERS for suffix in ('','-new') for p in points]
        (config/'acl').write_text('\n'.join(['user producer',*[f'topic write {t}' for t in topics],
            'user consumer',*[f'topic read {t}' for t in topics]])+'\n')
        crypto = re.search(r'^libcrypto3-(\d+)\.(\d+)\.',inventory,re.M)
        if crypto is None: raise ValueError('Linked OpenSSL package version unavailable')
        (config/'openssl.cnf').write_text(openssl_conf_text(tuple(map(int,crypto.groups())) >= (3,5)))
        (config/'mosquitto.conf').write_text('''listener 8883 0.0.0.0
allow_anonymous false
require_certificate true
use_identity_as_username true
cafile /identity/ca.crt
certfile /identity/cert.pem
keyfile /identity/key.pem
crlfile /identity/ca.crl
tls_version tlsv1.3
ciphers_tls1.3 TLS_AES_256_GCM_SHA384:TLS_CHACHA20_POLY1305_SHA256
acl_file /config/acl
persistence false
log_dest stdout
log_type all
connection_messages true
''')
        for f in config.iterdir(): f.chmod(0o600)
        self.command('network-create',['docker','network','create','--internal','--label',base.LABEL+'='+self.ident,self.network])
        self.resources.append(self.broker)
        args=self.base_container(self.broker,'mqtt-broker')+[
            '--network-alias','mqtt-fixture','--network-alias','wrong.invalid',
            '--mount',f'type=bind,src={config},dst=/config,readonly',
            '--env','OPENSSL_CONF=/config/openssl.cnf','-d',base.IMAGE,'mosquitto','-c','/config/mosquitto.conf']
        self.command('broker-start',args)
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            logs=base.run(['docker','logs',self.broker],check=False).stdout
            if 'running' in logs: break
            if not json.loads(base.run(['docker','inspect',self.broker]).stdout)[0]['State']['Running']:
                raise RuntimeError('Broker exited: '+logs)
            time.sleep(.1)
        else: raise TimeoutError('Broker readiness')
        uid=self.command('broker-uid',['docker','exec',self.broker,'/bin/sh','-c',"awk '/^Uid:/ {print $2}' /proc/1/status"]).stdout.strip()
        self.check('BROKER_EFFECTIVE_NONROOT',uid==self.uid.split(':')[0] and int(uid)>0)

    def security(self, topic):
        def probe(name, suite=None, group=None, tls12=False, hostname=None):
            conf=openssl_conf_text(True)
            if suite:conf=re.sub(r'^Ciphersuites = .*$', 'Ciphersuites = '+suite, conf, flags=re.M)
            if group:conf=re.sub(r'^Groups = .*$', 'Groups = '+group, conf, flags=re.M)
            if tls12:conf=conf.replace('TLSv1.3','TLSv1.2')
            config=self.directory/'identities/producer'/(name+'.cnf');config.write_text(conf);config.chmod(0o600)
            args=self.client('producer','mosquitto_pub',['-t',topic,'-m','{}','-q','1','-d'],name)
            image=args.index(base.IMAGE);args[image:image]=['--env','OPENSSL_CONF=/identity/'+config.name]
            if tls12:args[args.index('--tls-version')+1]='tlsv1.2'
            if hostname:args[args.index('-h')+1]=hostname
            return self.command(name,args,check=False)
        for name,suite,group in [
            ('TLS13_AES256','TLS_AES_256_GCM_SHA384',None),
            ('TLS13_CHACHA','TLS_CHACHA20_POLY1305_SHA256',None),
            ('GROUP_X25519',None,'X25519'),('GROUP_P384',None,'secp384r1')]:
            result=probe(name,suite,group)
            self.check(name,result.returncode==0 and 'PUBACK' in result.stdout,
                {'offeredProtocol':'TLSv1.3','onlyOfferedSuite':suite,'onlyOfferedGroup':group,'mqttPubackObserved':True})
        for name,kwargs in [('TLS12_REFUSED',{'tls12':True}),
                            ('AES128_REFUSED',{'suite':'TLS_AES_128_GCM_SHA256'}),
                            ('GROUP_P521_REFUSED',{'group':'P-521'})]:
            result=probe(name,**kwargs)
            self.check(name,result.returncode!=0 and 'PUBACK' not in result.stdout)
        result=probe('WRONG_HOSTNAME',hostname='wrong.invalid')
        self.check('WRONG_HOSTNAME_REFUSED',hostname_refused(result))
        for name,role,target in [('CONSUMER_CANNOT_WRITE','consumer',topic),('INTRUDER_DENIED','intruder',topic),
            ('FOREIGN_SESSION_DENIED','producer',topic.replace('/cpp/','/unbound/')),
            ('COMMANDS_DENIED','producer',topic.replace('/telemetry/','/commands/'))]:
            result=self.command(name,self.client(role,'mosquitto_pub',['-t',target,'-m','{}','-q','1'],name),check=False)
            logs=base.run(['docker','logs',self.broker]).stdout
            self.check(name,'authoriz' in (result.stdout+result.stderr).lower() and f'Denied PUBLISH from {name} ' in logs)
        for name,role in [('WRONG_CA_REFUSED','wrong-ca'),('REVOKED_CLIENT_REFUSED','revoked')]:
            previous=base.run(['docker','logs',self.broker]).stdout
            result=self.command(name,self.client(role,'mosquitto_pub',['-t',topic,'-m','{}','-q','1'],name),check=False)
            appended=base.run(['docker','logs',self.broker]).stdout[len(previous):]
            self.check(name,result.returncode!=0 and 'certificate verify failed' in appended.lower())
        args=self.client('producer','mosquitto_pub',['-t',topic,'-m','{}','-q','1'],'NO_CLIENT_CERT')
        for option in ('--cert','--key'):
            i=args.index(option);del args[i:i+2]
        result=self.command('NO_CLIENT_CERT',args,check=False)
        self.check('NO_CLIENT_CERT_REFUSED',result.returncode!=0)
        name='PLAINTEXT_REFUSED';cname=self.ident+'-'+name;self.resources.append(cname)
        args=self.base_container(cname)+['--rm',base.IMAGE,'mosquitto_pub','-h','mqtt-fixture','-p','8883','-t',topic,'-m','{}','-q','1']
        self.check(name,self.command(name,args,check=False).returncode!=0)

    def deliver(self, item, *, retained=False):
        name='wire-'+str(len(self.deliveries)+1)
        payload=json.dumps(item['payload'],sort_keys=True,separators=(',',':'))
        publish=self.client('producer','mosquitto_pub',['-t',item['topic'],'-m',payload,'-q','1',*(['-r'] if retained else [])],name+'-pub')
        if retained:self.command(name+'-pub',publish)
        subscribe=self.client('consumer','mosquitto_sub',['-t',item['topic'],'-q','1','-C','1','-W','12','-F','%r %t %p'],name+'-sub')
        with (self.directory/(name+'.stdout')).open('w') as out,(self.directory/(name+'.stderr')).open('w') as err:
            child=subprocess.Popen(subscribe,stdout=out,stderr=err,text=True)
            try:
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    logs=base.run(['docker','logs',self.broker]).stdout
                    if f'Sending SUBACK to {name}-sub' in logs:break
                    if child.poll() is not None:raise RuntimeError('Subscriber exited before SUBACK')
                    time.sleep(.1)
                else:raise TimeoutError('Subscriber readiness')
                if not retained:self.command(name+'-pub',publish)
                if child.wait(timeout=15)!=0:raise RuntimeError('Subscriber failed')
            finally:
                if child.poll() is None:child.terminate();child.wait(timeout=5)
        lines=(self.directory/(name+'.stdout')).read_text().splitlines()
        if len(lines)!=1:raise ValueError('Expected exactly one MQTT delivery')
        delivery=decode_delivery(lines[0],item)
        if delivery['retained'] != retained:raise ValueError('Unexpected retain flag')
        self.deliveries.append({'name':name,'topic':delivery['topic'],'retained':delivery['retained'],
            'owner':delivery['payload']['owner'],'session':delivery['payload']['session'],
            'sequence':delivery['payload']['sequence'],'payloadSHA256':hashlib.sha256(payload.encode()).hexdigest()})
        self.save()
        if retained:self.command(name+'-clear',self.client('producer','mosquitto_pub',['-t',item['topic'],'-n','-r','-q','1'],name+'-clear'))
        return delivery


class WireLane(shared.SharedLane):
    def __init__(self,args):
        super().__init__(args)
        self.wire_checks=[];self.wire_receipts=[];self.checked=set()
        self.broker=Broker(self.root/'broker',args.machines,self.manifest)

    def wire_check(self,name,ok,**details):
        self.wire_checks.append({'runtime':self.runtime,'case':name,'result':'PASS' if ok else 'FAIL',**details})
        write(self.root/'wire-checks.json',self.wire_checks)
        if not ok:raise AssertionError(name)

    def accept_observation(self,receiver,item,checkpoint=lambda _:None):
        delivery=self.broker.deliver(item)
        receipt=receiver.accept(delivery['topic'],delivery['payload'],now_ms=time.time_ns()//1000000,
            retained=delivery['retained'],checkpoint=checkpoint)
        self.wire_receipts.append({'runtime':self.runtime,'delivery':self.broker.deliveries[-1], 'receipt':receipt})
        write(self.root/'wire-receipts.json',self.wire_receipts)
        if self.runtime not in self.checked:
            self.checked.add(self.runtime)
            self.wire_check('COMMITTED_WIRE_READBACK',receipt['payloadSHA256']==self.broker.deliveries[-1]['payloadSHA256'])
            for name,mutate,retained,reason in [
                ('DUPLICATE_WIRE_REFUSED',False,False,'Replay/time rollback'),
                ('RETAINED_WIRE_REFUSED',False,True,'Retained telemetry'),
                ('FOREIGN_OWNER_WIRE_REFUSED',True,False,'Mapping/identity/quality mismatch')]:
                incoming=copy.deepcopy(item)
                if mutate:incoming['payload']['owner']='unbound-owner'
                before=receiver.inspect();native=receiver.snapshot()
                wire=self.broker.deliver(incoming,retained=retained)
                try:receiver.accept(wire['topic'],wire['payload'],now_ms=time.time_ns()//1000000,retained=wire['retained'])
                except ValueError as exc:refused=reason in str(exc)
                else:refused=False
                self.wire_check(name,refused and receiver.inspect()==before and receiver.snapshot()==native)
        return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path);parser.add_argument('--machines',required=True,type=Path)
    for voter in VOTERS:parser.add_argument('--'+voter,required=True,type=Path)
    args=parser.parse_args()
    for key in ('output','machines',*VOTERS):setattr(args,key,getattr(args,key).resolve())
    if os.environ.get('RE_FREE_PORTS')!='true':parser.error('RE_FREE_PORTS=true required')
    if args.output.exists() or shutil.disk_usage(args.output.parent).free<1024**3:parser.error('New task directory and 1 GiB free required')
    if os.environ.get('RE_TLS_SERVER_CONF')!='1':
        profile=args.output.parent/'mqtt-native-profile'
        profile.mkdir(mode=0o700,exist_ok=True)
        os.environ['RE_TLS_SERVER_CONF_DIR']=str(profile)
        ensure_profile(__file__,str(profile/'fixture-cert.pem'))
    base.IMAGE=json.loads((CI/'config/energy-mosquitto-image.json').read_text())['image']
    lane=WireLane(args);error=None;native=False
    try:
        lane.broker.setup()
        point=lane.broker.manifest['devices'][0]['points'][0]['sourceId']
        lane.broker.security('re/energy/v004/shared-energy/cpp/telemetry/'+point)
        lane.run();native=json.loads((lane.root/'summary.json').read_text())['qualified']
        if not native or not wire_complete(lane.wire_checks):raise AssertionError('Complete native/wire matrix required')
    except Exception as exc:
        error=type(exc).__name__+': '+str(exc)
        (lane.root/'wire-failure.txt').write_text(traceback.format_exc())
    finally:
        try:lane.broker.cleanup()
        except Exception as exc:error=(error+'; ' if error else '')+'cleanup: '+str(exc)
        lane.broker.save(error)
        complete=native and wire_complete(lane.wire_checks) and not error
        write(lane.root/'wire-summary.json',{'qualified':complete,'error':error,'milestone':'V0.0.4',
            'v003Closed':True,'remainingMosquittoWorkOpen':True,'image':base.IMAGE,
            'nativeQualified':native,'wireChecks':lane.wire_checks,'brokerChecks':lane.broker.results,
            'brokerDeliveries':len(lane.broker.deliveries),'committedReadbacks':len(lane.wire_receipts),
            'sourceSHA256':sha(Path(__file__)),'sharedHarnessSHA256':sha(CI/'scripts/test-energy-shared-source.py'),
            'transportProfileSHA256':sha(CI/'config/transport-profile.json'),
            'domainAdmission':False,'productionAuthorization':False,'fullCorpusQualified':False})
    print(json.dumps({'qualified':complete,'error':error,'wireChecks':len(lane.wire_checks)}))
    return 0 if complete else 2


if __name__=='__main__':raise SystemExit(main())
