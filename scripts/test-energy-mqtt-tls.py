#!/usr/bin/env python3
"""Owned, offline-network Mosquitto TLS fixture. No pulls or shared lifecycle calls.

Requires the explicitly approved image to be cached and a Machines checkout
containing scripts/energy_v004. All CA/key material stays in --run-dir.
"""
import argparse
import copy
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
IMAGE = os.environ.get('ENERGY_MQTT_IMAGE')
if IMAGE is not None and not re.fullmatch(r'(?:[^\s]+@)?sha256:[0-9a-f]{64}', IMAGE):
    raise ValueError('Content-addressed MQTT image required')
PROBE_IMAGE = 'alpine/openssl@sha256:5a8034c63380257ea9aa9b7e3f34a0c3a454103cadc1ac5f401a11ead041736c'
LABEL = 'org.realityengine.energy-mqtt-test'


def fixed_busybox_packages(inventory):
    """Bounded floor for the recorded numeric BusyBox versions, not a CVE scan."""
    versions = {}
    for package in ('busybox', 'busybox-binsh', 'ssl_client'):
        matches = [line[len(package)+1:] for line in inventory.splitlines()
                   if re.fullmatch(re.escape(package) + r'-\d+\.\d+\.\d+-r\d+', line)]
        if len(matches) != 1:
            raise ValueError('Exact installed BusyBox family package required: ' + package)
        numeric = tuple(map(int, re.fullmatch(r'(\d+)\.(\d+)\.(\d+)-r(\d+)', matches[0]).groups()))
        if numeric < (1, 37, 0, 35):
            raise ValueError('Unpatched BusyBox family package refused: ' + package)
        versions[package] = matches[0]
    return versions


def fixed_sqlite_package(inventory):
    """Require the recorded SQLite security revision before fixture startup."""
    matches = [m[1] for line in inventory.splitlines()
               if (m := re.fullmatch(r'sqlite-libs-(\S+)', line))]
    if len(matches) != 1:
        raise ValueError('Exact installed sqlite-libs package required')
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)-r(\d+)', matches[0])
    if match is None or tuple(map(int, match.groups())) < (3, 54, 1, 1):
        raise ValueError('Unpatched or unsupported sqlite-libs package refused')
    return {'sqlite-libs': matches[0]}


def run(args, *, timeout=30, check=True, env=None, input=None, encoding="utf-8"):
    result = subprocess.run(args, capture_output=True, text=True, encoding=encoding, timeout=timeout, env=env, input=input)
    if check and result.returncode:
        raise RuntimeError(f'{args[0]} {args[1:3]} failed: {result.stderr[-1600:]}')
    return result


class Fixture:
    def __init__(self, directory, machines, *, require_probe_image=True):
        self.require_probe_image = require_probe_image
        self.directory = directory.resolve()
        self.machines = machines.resolve()
        self.ident = 'ei-mqtt-' + uuid.uuid4().hex[:12]
        self.broker = self.ident + '-broker'
        self.network = self.ident + '-net'
        self.uid = f'{os.getuid()}:{os.getgid()}'
        self.env = dict(os.environ, RE_PKI_DIR=str(self.directory/'pki'), RE_PKI_LANE='energy-mqtt-fixture')
        self.results = []
        self.resources = []
        self.commands = []
        self.snapshot = None
        self.spec = None

    def command(self, name, args, **kwargs):
        result = run(args, **kwargs)
        (self.directory/(name+'.stdout')).write_text(result.stdout)
        (self.directory/(name+'.stderr')).write_text(result.stderr)
        self.commands.append({'name': name, 'exitCode': result.returncode})
        return result

    def pki(self, *args, wrong=False):
        env = dict(self.env)
        if wrong: env['RE_PKI_DIR'] = str(self.directory/'wrong-pki')
        return self.command(('wrong-' if wrong else '')+'pki-'+args[0]+'-'+(args[1] if len(args)>1 else 'init'),
                            [sys.executable, str(ROOT/'scripts/lib/re_pki.py'), *args], env=env)

    def identity(self, name, *, wrong=False):
        destination = self.directory/'identities'/name
        destination.mkdir(parents=True, mode=0o700)
        source = self.directory/('wrong-pki' if wrong else 'pki')
        for src, target in [(source/'issued'/name/'key.pem', 'key.pem'),
                            (source/'issued'/name/'cert.pem', 'cert.pem'),
                            (self.directory/'pki/ca/ca.crt', 'ca.crt'),
                            (self.directory/'pki/ca/ca.crl', 'ca.crl')]:
            shutil.copyfile(src, destination/target)
            (destination/target).chmod(0o600)
        return destination

    def base_container(self, name, identity=None):
        args = ['docker', 'run', '--pull=never', '--name', name, '--label', LABEL+'='+self.ident,
                '--network', self.network, '--read-only', '--cap-drop', 'ALL',
                '--security-opt', 'no-new-privileges', '--pids-limit', '64', '--memory', '128m',
                '--cpus', '1', '--user', self.uid, '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m']
        if identity:
            args += ['--mount', f'type=bind,src={self.directory}/identities/{identity},dst=/identity,readonly']
        return args

    def client(self, role, tool, extra, name):
        cname = self.ident+'-'+name
        self.resources.append(cname)
        return self.base_container(cname, role) + ['--rm', IMAGE, tool, '-h', 'mqtt-fixture', '-p', '8883',
                '--cafile', '/identity/ca.crt', '--cert', '/identity/cert.pem', '--key', '/identity/key.pem',
                '--tls-version', 'tlsv1.3', '-V', 'mqttv5', '-i', name, *extra]

    def check(self, name, predicate, details=None):
        self.results.append({'name': name, 'result': 'PASS' if predicate else 'FAIL', 'details': details})
        self.save()
        if not predicate: raise AssertionError(name)

    def save(self, error=None):
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.directory.iterdir()
                  if p.is_file() and p.name not in {'summary.json'} and p.suffix in {'.stdout','.stderr','.log','.json','.sarif'}}
        value = {'kind': 'OWNED_SYNTHETIC_MQTT_TLS_COMPONENT_EVIDENCE_NOT_DOMAIN_ACCEPTANCE',
                 'image': IMAGE, 'tlsProbeImage': PROBE_IMAGE if self.require_probe_image else None, 'fixtureId': self.ident, 'results': self.results, 'error': error,
                 'commands': self.commands, 'rawLogSHA256': hashes,
                 'sourceSHA256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 'machinesCommit': subprocess.check_output(['git','-C',str(self.machines),'rev-parse','HEAD'],text=True).strip(),
                 'machinesModuleSHA256': {name:hashlib.sha256((self.machines/'scripts/energy_v004'/name).read_bytes()).hexdigest()
                                         for name in ('coverage.py','mqtt_telemetry.py')},
                 'vulnerabilityScan': 'SEPARATE_REPORT_REQUIRED_FOR_EXACT_IMAGE',
                 'physicalRadioQualified': False, 'sourceIngressQualified': False,
                 'independentBacnetReadbackQualified': False, 'domainAdmission': False,
                 'productionSecurityQualified': False}
        (self.directory/'summary.json').write_text(json.dumps(value, indent=2)+'\n')

    def setup(self):
        # Reproduction must not reuse credentials, epochs or prior result files.
        if IMAGE is None:
            raise ValueError('Explicit ENERGY_MQTT_IMAGE content-addressed replacement required; no upstream fallback')
        self.directory.mkdir(parents=True, exist_ok=True)
        self.directory.chmod(0o700)
        if (self.directory/'pki').exists() or (self.directory/'summary.json').exists():
            raise ValueError('Fresh run directory required')
        shutil.copyfile(Path(__file__), self.directory/'executed-runner.py')
        if self.require_probe_image:self.command('probe-image-inspect', ['docker','image','inspect',PROBE_IMAGE])
        self.command('image-inspect', ['docker','image','inspect',IMAGE])
        inventory = self.command('installed-package-inventory', ['docker','run','--rm','--pull=never',
            '--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--user',self.uid,'--entrypoint','/bin/sh',IMAGE,'-c','apk info -v | sort'])
        versions = fixed_busybox_packages(inventory.stdout)
        self.check('BUSYBOX_FIXED_PACKAGE_FLOOR', True, versions)
        sqlite = fixed_sqlite_package(inventory.stdout)
        self.check('SQLITE_FIXED_PACKAGE_FLOOR', True, sqlite)
        self.command('version', ['docker','run','--rm','--pull=never','--network','none','--read-only',
                                '--cap-drop','ALL','--user',self.uid,IMAGE,'mosquitto','-h'])
        self.pki('init')
        self.pki('issue','mqtt-broker','--kind','server','--dns','mqtt-fixture','--dns','localhost','--ip','127.0.0.1')
        for name in ('producer','consumer','intruder','revoked'):
            self.pki('issue',name,'--kind','client')
        self.pki('revoke','revoked')
        self.pki('init', wrong=True)
        self.pki('issue','wrong-ca','--kind','client', wrong=True)
        for name in ('mqtt-broker','producer','consumer','intruder','revoked'):
            self.identity(name)
        self.identity('wrong-ca', wrong=True)
        config = self.directory/'config'
        config.mkdir(mode=0o700)
        # Exact source ACLs: no wildcard grants and no operational command path.
        sys.path.insert(0,str(self.machines/'scripts/energy_v004'))
        from coverage import inputs
        from mqtt_telemetry import TelemetryProjector
        manifest, _ = inputs()
        self.projector = TelemetryProjector(manifest,owner=self.ident,session='session-1',collector_epoch='epoch-1')
        points = [p for d in manifest['devices'] for p in d['points']]
        stamp = int(time.time()*1000)
        self.snapshot = {'sequence':1,'receivedAtMs':stamp,'collectorEpoch':'epoch-1',
                         'clockBasis':'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME',
                         'quality':'GOOD_SYNTHETIC','synthetic':True,
                         'values':{p['sourceId']:'0' for p in points},
                         'normalizedValues':{p['sourceId']:p['bias'] for p in points}}
        self.messages = self.projector.project(self.snapshot,now_ms=stamp)
        self.topic = self.messages[0]['topic']
        self.payload = json.dumps(self.messages[0]['payload'],sort_keys=True,separators=(',',':'))
        self.spec = {'topic':self.topic,'messages':self.messages}
        (self.directory/'telemetry-fixture.json').write_text(json.dumps(self.spec,indent=2)+'\n')
        acl = '\n'.join(['user producer',*[f'topic write {m["topic"]}' for m in self.messages],
                          'user consumer',*[f'topic read {m["topic"]}' for m in self.messages]])+'\n'
        (config/'acl').write_text(acl)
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
        (config/'acl').chmod(0o600)
        (config/'mosquitto.conf').chmod(0o600)
        self.command('network-create',['docker','network','create','--internal','--label',LABEL+'='+self.ident,self.network])
        self.resources.append(self.broker)
        args = self.base_container(self.broker,'mqtt-broker')
        args += ['--network-alias','mqtt-fixture','--mount',f'type=bind,src={config},dst=/config,readonly',
                 '-d',IMAGE,'mosquitto','-c','/config/mosquitto.conf']
        self.command('broker-start',args)
        deadline = time.monotonic()+15
        while time.monotonic()<deadline:
            logs=run(['docker','logs',self.broker],check=False).stdout
            if 'running' in logs: break
            if not json.loads(run(['docker','inspect',self.broker]).stdout)[0]['State']['Running']:
                raise RuntimeError('Broker exited: '+logs)
            time.sleep(.1)
        else: raise TimeoutError('Broker readiness')
        observed=self.command('broker-effective-uid',['docker','exec',self.broker,'/bin/sh','-c',"awk '/^Uid:/ {print $2}' /proc/1/status"]).stdout.strip()
        self.check('BROKER_EFFECTIVE_NONROOT_UID',observed.isdigit() and int(observed)>0 and observed==self.uid.split(':')[0],{'brokerEffectiveUID':observed,'assignedRuntimeUser':self.uid})

    def exchange(self, name, payload, *, repeat=1, retain=False, prepublish=False):
        pubargs=self.client('producer','mosquitto_pub',['-t',self.topic,'-m',json.dumps(payload,separators=(',',':')),
                         '-q','1',*(['--repeat',str(repeat)] if repeat>1 else []),*(['-r'] if retain else [])],name+'-pub')
        if prepublish: self.command(name+'-pub',pubargs)
        subargs=self.client('consumer','mosquitto_sub',['-t',self.topic,'-q','1','-C',str(repeat),'-W','12','-F','%r %p'],name+'-sub')
        with (self.directory/(name+'-sub.stdout')).open('w') as out, (self.directory/(name+'-sub.stderr')).open('w') as err:
            child=subprocess.Popen(subargs,stdout=out,stderr=err,text=True)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline:
                logs=run(['docker','logs',self.broker],check=False).stdout
                if f'Sending SUBACK to {name}-sub' in logs: break
                if child.poll() is not None: break
                time.sleep(.1)
            if not prepublish: self.command(name+'-pub',pubargs)
            if child.wait(timeout=15)!=0: raise RuntimeError('Wire subscriber failed: '+name)
        rows=[]
        for line in (self.directory/(name+'-sub.stdout')).read_text().splitlines():
            flag, body=line.split(' ',1)
            if flag not in ('0','1'): raise ValueError('Unexpected retained metadata')
            rows.append((json.loads(body),flag=='1'))
        if len(rows)!=repeat: raise ValueError('Missing/extra wire deliveries')
        return rows

    def tests(self):
        if not self.require_probe_image:raise ValueError('Full transport suite requires its pinned probe image; cannot silently skip it')
        # Measured handshake stays inside the internal-only fixture network.
        name=self.ident+'-tls13'
        self.resources.append(name)
        args=self.base_container(name,'producer')+['--rm',PROBE_IMAGE,'s_client','-connect','mqtt-fixture:8883',
              '-servername','mqtt-fixture','-verify_return_error','-verify_hostname','mqtt-fixture',
              '-CAfile','/identity/ca.crt','-cert','/identity/cert.pem','-key','/identity/key.pem','-tls1_3','-brief']
        result=self.command('tls13-handshake',args,input='',check=False)
        transcript=result.stdout+result.stderr
        self.check('TLS13_TRUSTED_MUTUAL_HANDSHAKE',result.returncode==0 and 'TLSv1.3' in transcript and 'Verification: OK' in transcript,
                   {'cipher':'TLS_AES_256_GCM_SHA384' if 'TLS_AES_256_GCM_SHA384' in transcript else 'OTHER'})
        # Wait for actual SUBACK in broker logs before publishing. No timing guess.
        subargs=self.client('consumer','mosquitto_sub',['-t',self.topic,'-q','1','-C','1','-W','15'],'positive-sub')
        with (self.directory/'positive-sub.stdout').open('w') as stdout, (self.directory/'positive-sub.stderr').open('w') as stderr:
            child=subprocess.Popen(subargs,stdout=stdout,stderr=stderr,text=True)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                logs=run(['docker','logs',self.broker],check=False).stdout
                if 'Sending SUBACK to positive-sub' in logs: break
                if child.poll() is not None: raise RuntimeError('Subscriber failed before SUBACK')
                time.sleep(.1)
            else: raise TimeoutError('Subscriber SUBACK')
            self.command('positive-pub',self.client('producer','mosquitto_pub',['-t',self.topic,'-m',self.payload,'-q','1'],'positive-pub'))
            self.check('AUTHORIZED_QOS1_TELEMETRY',child.wait(timeout=18)==0)
        actual=json.loads((self.directory/'positive-sub.stdout').read_text())
        self.check('EXACT_PAYLOAD_READBACK',actual==json.loads(self.payload))
        # ACL rejections must be protocol authorization refusals, not generic errors.
        for name,role,topic in [('consumer-cannot-publish','consumer',self.topic),
                              ('intruder-denied','intruder',self.topic),
                              ('foreign-session-denied','producer',self.topic.replace('session-1','session-2')),
                              ('commands-denied','producer',self.topic.replace('/telemetry/','/commands/'))]:
            result=self.command(name,self.client(role,'mosquitto_pub',['-t',topic,'-m','{}','-q','1'],name),check=False)
            broker_logs=run(['docker','logs',self.broker],check=False).stdout
            self.check(name,'authoriz' in (result.stdout+result.stderr).lower() and
                       f'Denied PUBLISH from {name} ' in broker_logs and
                       f'Sending PUBACK to {name} (m1, rc135)' in broker_logs,
                       {'exitCode':result.returncode,'mqttReason':135})
        for name,role in [('wrong-ca-refused','wrong-ca'),('revoked-cert-refused','revoked')]:
            previous=run(['docker','logs',self.broker],check=False).stdout
            result=self.command(name,self.client(role,'mosquitto_pub',['-t',self.topic,'-m','{}','-q','1'],name),check=False)
            appended=run(['docker','logs',self.broker],check=False).stdout[len(previous):]
            expected='certificate verify failed'
            self.check(name,result.returncode!=0 and expected in appended.lower() and
                       f'as {name} ' not in appended,{'exitCode':result.returncode,'serverDiagnostic':expected})
        crl=self.command('revocation-oracle',['openssl','verify','-crl_check','-CAfile',str(self.directory/'pki/ca/ca.crt'),
                         '-CRLfile',str(self.directory/'pki/ca/ca.crl'),str(self.directory/'pki/issued/revoked/cert.pem')],check=False)
        self.check('REVOKED_IDENTITY_CONFIRMED_BY_CRL',crl.returncode!=0 and 'certificate revoked' in crl.stderr.lower())
        # Plain and TLS1.2 cannot use the TLS-only listener.
        args=self.base_container(self.ident+'-plaintext')+['--rm',IMAGE,'mosquitto_pub','-h','mqtt-fixture','-p','8883','-t',self.topic,'-m','{}']
        self.resources.append(self.ident+'-plaintext')
        result=self.command('plaintext-refused',args,check=False)
        self.check('PLAINTEXT_REFUSED',result.returncode!=0)
        name=self.ident+'-tls12'
        self.resources.append(name)
        args=self.base_container(name,'producer')+['--rm',PROBE_IMAGE,'s_client','-connect','mqtt-fixture:8883',
              '-CAfile','/identity/ca.crt','-cert','/identity/cert.pem','-key','/identity/key.pem','-tls1_2']
        result=self.command('tls12-refused',args,input='',check=False)
        self.check('TLS12_REFUSED',result.returncode!=0 and 'protocol version' in result.stderr.lower())
        # Current synthetic observation, now exercised through the real broker.
        from mqtt_telemetry import TelemetryReceiver
        receiver=TelemetryReceiver(self.projector_manifest(),owner=self.ident,session='session-1',collector_epoch='epoch-1')
        payload=copy.deepcopy(json.loads(self.payload))
        def fresh(seq):
            row=copy.deepcopy(payload);stamp=int(time.time()*1000)
            row.update(sequence=seq,receivedAtMs=stamp,expiresAtMs=stamp+5000)
            return row
        rows=self.exchange('duplicate',fresh(2),repeat=2)
        receiver.accept(self.topic,rows[0][0],now_ms=int(time.time()*1000),retained=rows[0][1])
        try:
            receiver.accept(self.topic,rows[1][0],now_ms=int(time.time()*1000),retained=rows[1][1])
        except ValueError: duplicate_refused=True
        else: duplicate_refused=False
        self.check('ACTUAL_WIRE_DUPLICATE_REFUSED',duplicate_refused)
        retained=self.exchange('retained',fresh(3),retain=True,prepublish=True)[0]
        try: receiver.accept(self.topic,retained[0],now_ms=int(time.time()*1000),retained=retained[1])
        except ValueError: refused=True
        else: refused=False
        self.check('ACTUAL_RETAINED_REFUSED',retained[1] is True and refused)
        # Delete only this fixture's own retained topic; then prove absence.
        self.command('clear-owned-retained',self.client('producer','mosquitto_pub',['-t',self.topic,'-n','-r','-q','1'],'clear-retained'))
        absent=self.command('owned-retained-absence',self.client('consumer','mosquitto_sub',['-t',self.topic,'-C','1','-W','2'],'retained-absence'),check=False)
        self.check('OWNED_RETAINED_ABSENCE_READBACK',absent.returncode==27 and not absent.stdout.strip() and 'Timed out' in absent.stderr)
        for name,change in [('expired',{'receivedAtMs':int(time.time()*1000)-6000,'expiresAtMs':int(time.time()*1000)-1000}),
                            ('bad-quality',{'quality':'FAULT'}),('unit-drift',{'unit':'MW'}),
                            ('wrong-owner',{'owner':'foreign-owner'}),('wrong-epoch',{'collectorEpoch':'epoch-2'})]:
            changed=fresh(4);changed.update(change)
            incoming,retained_flag=self.exchange(name,changed)[0]
            try: receiver.accept(self.topic,incoming,now_ms=int(time.time()*1000),retained=retained_flag)
            except ValueError: refused=True
            else: refused=False
            self.check('ACTUAL_WIRE_'+name.upper()+'_REFUSED',refused)
        self.check('REJECTIONS_DO_NOT_ADVANCE_RECEIVER',list(receiver.sequences.values())==[2])
        # Broker restart must not turn previously accepted observations into new ones.
        self.command('owned-broker-restart',['docker','restart','--time','2',self.broker])
        incoming,flag=self.exchange('restart-replay',rows[0][0])[0]
        try: receiver.accept(self.topic,incoming,now_ms=int(time.time()*1000),retained=flag)
        except ValueError: refused=True
        else: refused=False
        self.check('BROKER_RESTART_DOES_NOT_REGRANT_OBSERVATION',refused and list(receiver.sequences.values())==[2])
        incoming,flag=self.exchange('fresh-after-refusals',fresh(5))[0]
        accepted=receiver.accept(self.topic,incoming,now_ms=int(time.time()*1000),retained=flag)
        self.check('FRESH_NEW_OBSERVATION_ACCEPTED',accepted['sequence']==5)
        self.check('SYNTHETIC_SOURCE_LABEL_PRESERVED',accepted['synthetic'] is True and accepted['clockBasis']=='COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME')
        self.check('NO_COMMAND_OR_SOURCE_AUTHORITY',accepted['kind']=='SYNTHETIC_BACNET_OBSERVATION_NOT_ACTUATION')

    def projector_manifest(self):
        sys.path.insert(0,str(self.machines/'scripts/energy_v004'))
        from coverage import inputs
        return inputs()[0]

    def cleanup(self):
        # Stop/remove only exact resources with the random ownership label.
        if self.directory.exists():
            result=run(['docker','logs',self.broker],check=False)
            (self.directory/'broker.log').write_text(result.stdout+result.stderr)
        for name in reversed(self.resources):
            info=run(['docker','inspect',name],check=False)
            if info.returncode: continue
            label=json.loads(info.stdout)[0].get('Config',{}).get('Labels',{}).get(LABEL)
            if label!=self.ident: raise RuntimeError('Refusing foreign container cleanup')
            run(['docker','rm','-f',name])
        info=run(['docker','network','inspect',self.network],check=False)
        if info.returncode==0:
            if json.loads(info.stdout)[0]['Labels'].get(LABEL)!=self.ident:
                raise RuntimeError('Refusing foreign network cleanup')
            run(['docker','network','rm',self.network])
        remaining=run(['docker','ps','-aq','--filter','label='+LABEL+'='+self.ident]).stdout.strip()
        self.check('OWNED_CONTAINERS_ABSENT',not remaining)
        networks=run(['docker','network','ls','-q','--filter','label='+LABEL+'='+self.ident]).stdout.strip()
        self.check('OWNED_NETWORK_ABSENT',not networks)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',required=True,type=Path)
    parser.add_argument('--machines',required=True,type=Path)
    args=parser.parse_args()
    if args.run_dir.is_symlink() or (args.run_dir.exists() and (not args.run_dir.is_dir() or any(args.run_dir.iterdir()))):
        parser.error('Fresh run directory required; existing evidence is never overwritten')
    fixture=Fixture(args.run_dir,args.machines)
    error=None
    try:
        fixture.setup();fixture.tests()
    except Exception as exc:
        error=f'{type(exc).__name__}: {exc}'
    finally:
        try: fixture.cleanup()
        except Exception as exc: error=(error+'; ' if error else '')+'cleanup: '+str(exc)
        fixture.save(error)
    print(json.dumps({'result':'FAIL' if error else 'PASS','checks':len(fixture.results),'error':error,'runDirectory':str(args.run_dir)}))
    return 1 if error else 0


if __name__=='__main__':
    raise SystemExit(main())
