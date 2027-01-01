#!/usr/bin/env python3
"""Plan by default; explicitly approved execution tests only the bound MQTT wire.

No PKI issuance, native PE, physical actuation, image pull or global trust change.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import signal
import stat
import subprocess
import sys
import time
from urllib.parse import urlsplit
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts/lib'))
from energy_mqtt_operations import validate,acl,checklist,inspect_certificates,topic
from energy_mqtt_subscription import MQTTSubscriber,MQTTPublisher,MQTTPublicationDenied,MQTTConnectDenied,decode_publish
from energy_mqtt_sessions import validate_policy,policy_text,binding,corroborate_denial

IMAGE='ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f'
LABEL='org.realityengine.mqtt-bound-run'

def call(args,check=True):
    r=subprocess.run(args,capture_output=True,text=True,timeout=20)
    if check and r.returncode:raise ValueError('Command failed: '+r.stderr[-1000:])
    return r

def regular(path,key=False):
    p=Path(path)
    if not p.is_absolute() or p.is_symlink():raise ValueError('Absolute regular material required')
    s=p.stat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_uid!=os.getuid():raise ValueError('Owned single-link material required')
    if key and s.st_mode&0o077:raise ValueError('Owner-private key required')
    return p

ARTIFACTS=('scripts/run-energy-mqtt-bound.py','scripts/lib/energy_mqtt_operations.py','scripts/lib/energy_mqtt_subscription.py','scripts/lib/energy_mqtt_receiver.py','config/transport-profile.json','scripts/lib/energy_mqtt_sessions.py','plugins/mqtt-session-gate/plugin.c','plugins/mqtt-session-gate/session_gate.c','plugins/mqtt-session-gate/session_gate.h','plugins/mqtt-session-gate/build-inputs.json')

def verify_artifacts(approval_path,expected):
    approved=json.loads(regular(approval_path).read_text())
    if approved.get('profileCanonicalSHA256')!=expected or set(approved.get('artifactsSHA256',{}))!=set(ARTIFACTS):raise ValueError('Exact approval artifact set/profile required')
    for name in ARTIFACTS:
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=approved['artifactsSHA256'][name]:raise ValueError('Approved runner/dependency hash differs')
    return approved

def verify_bound_inputs(approved,policy_path,plugin_path,material_path,broker_image):
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',broker_image) or approved.get('image')!=broker_image:
        raise ValueError('Exact approved cached image ID required')
    for key,path in [('sessionPolicySHA256',policy_path),('sessionPluginSHA256',plugin_path),('materialFileSHA256',material_path)]:
        if hashlib.sha256(regular(path).read_bytes()).hexdigest()!=approved.get(key):raise ValueError('Approved session policy/plugin/material hash differs')

def execution_gate(approved,packet_path,expected_packet_hash,run_dir,now=None):
    if not expected_packet_hash or hashlib.sha256(regular(packet_path).read_bytes()).hexdigest()!=expected_packet_hash:
        raise ValueError('Owner-authorized exact packet hash required for execution')
    if approved.get('kind')!='MQTT_SESSION_WIRE_EXECUTION_PACKET_V2' or approved.get('runDirectory')!=str(run_dir):
        raise ValueError('Exact packet scope/run directory required')
    start=datetime.fromisoformat(approved['window']['start'].replace('Z','+00:00'))
    end=datetime.fromisoformat(approved['window']['end'].replace('Z','+00:00'))
    if start.utcoffset() is None or end.utcoffset() is None:raise ValueError('Explicit UTC-offset window required')
    duration=approved.get('maxDurationSeconds')
    if type(duration) is not int or not 1<=duration<=300:raise ValueError('Bounded runtime of at most 300 seconds required')
    stamp=datetime.now(timezone.utc).timestamp() if now is None else now
    if not start.timestamp()<=stamp or stamp+duration+60>end.timestamp():
        raise ValueError('Outside approved window or insufficient runtime/cleanup margin')
    return duration

def verify_image_plugin(image,expected_hash,ident):
    call(['docker','image','inspect',image])
    receipt=call(['docker','run','--rm','--pull=never','--name',ident+'-imageprobe','--label',LABEL+'='+ident,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','64m','--pids-limit','16','--entrypoint','/bin/sh',image,'-c','sha256sum /usr/lib/mosquitto/session-gate.so'])
    if receipt.stdout.split()!=[expected_hash,'/usr/lib/mosquitto/session-gate.so']:
        raise ValueError('Packaged plugin differs from approved artifact')

def linux_plugin(path):
    raw=regular(path).read_bytes()
    if len(raw)<64 or raw[:6]!=b'\x7fELF\x02\x01' or int.from_bytes(raw[16:18],'little')!=3 or int.from_bytes(raw[18:20],'little')!=183 or b'libc.so.6' in raw or b'libc.musl-aarch64.so.1' not in raw:raise ValueError('Reviewed Linux ARM64 musl plugin required; host/API builds are not runnable')
    return hashlib.sha256(raw).hexdigest()

def broker_ready(info,logs):
    return info.get('State',{}).get('Running') is True and bool(re.search(r'(?m)^(?:[0-9]+: )?mosquitto version [^\s]+ running$',logs))

def load_plan(profile_path,material_path,expected,session_policy_path=None,session_plugin_path=None,broker_image=IMAGE):
    profile=json.loads(regular(profile_path).read_text());validate(profile)
    if checklist(profile)['profileSHA256']!=expected:raise ValueError('Approved canonical profile hash differs')
    material=json.loads(regular(material_path).read_text())
    regular(material['ca']);regular(material['crl'])
    preflight=inspect_certificates(profile,material,openssl='/opt/homebrew/opt/openssl@3.5/bin/openssl',now_ms=int(time.time()*1000))
    if session_policy_path is None or session_plugin_path is None:raise ValueError('New session policy and compatible plugin required')
    session_policy=json.loads(regular(session_policy_path).read_text());validate_policy(profile,session_policy)
    plugin_hash=linux_plugin(session_plugin_path)
    url=urlsplit(profile['broker']['url'])
    if url.hostname!='localhost' or url.port!=38883:raise ValueError('Only exact localhost:38883 approved target supported')
    if len(profile['principals'])!=2 or {p['role'] for p in profile['principals']}!={'producer','collector'}:raise ValueError('One producer/collector pair required')
    server=regular(material['server']);server_key=regular(server.parent/'key.pem',True)
    if server.parent.name!='mqtt-broker-20261231':raise ValueError('Bound broker identity differs')
    for p in profile['principals']:
        cert=regular(material['clients'][p['id']]);regular(cert.parent/'key.pem',True)
    plan={'kind':'BOUND_MQTT_WIRE_PLAN','profileCanonicalSHA256':expected,'image':broker_image,'endpoint':profile['broker']['url'],
        'topics':sorted(topic(profile['principals'][0],s) for s in profile['principals'][0]['sourceIds']),
        'certificatePreflight':preflight,'sessionPolicy':session_policy,'sessionPolicySHA256':hashlib.sha256(Path(session_policy_path).read_bytes()).hexdigest(),'sessionPluginSHA256':plugin_hash,'nativeSourceMutation':False,'physicalActuation':False,'certificateChanges':False,
        'brokerPersistenceQualified':False,'fiveVoterQualification':False,'productionQualified':False,
        'scope':'49 exact nominal Source-labelled synthetic MQTT observations only; no native PE delivery or BACnet readback',
        'network':'owned bridge, loopback-only published port; no external service calls; bridge egress is not firewall-qualified',
        'limits':['lifecycle signature-algorithm list is not explicitly enforced by broker OpenSSL configuration; isolated loopback exception requires packet approval','negative subscription authorization tests are deferred; publish denials do not qualify subscription fencing']}
    if len(plan['topics'])!=49:raise ValueError('Pinned 49-Source scope required')
    return profile,material,server_key,plan

def remove_owned(kind,name,ident):
    r=call(['docker',kind,'inspect',name],False)
    if r.returncode:
        if any(t in r.stderr.lower() for t in ('no such object','no such container','no such network')):return
        raise ValueError('Cannot establish owned-resource absence')
    value=json.loads(r.stdout)[0];labels=value.get('Config',{}).get('Labels',{}) if kind=='container' else value.get('Labels',{})
    if labels.get(LABEL)!=ident:raise ValueError('Refusing cleanup of foreign resource')
    call(['docker',kind,'rm',*(['--force'] if kind=='container' else []),name])

def execute(profile,material,server_key,plan,run_dir,session_plugin_path=None):
    run_dir=Path(run_dir)
    if not run_dir.is_absolute() or any((p/'.git').exists() for p in [run_dir,*run_dir.parents]):raise ValueError('Fresh absolute run directory outside source repos required')
    run_dir.mkdir(mode=0o700,parents=False,exist_ok=False)
    if session_plugin_path is None:raise ValueError('Explicit reviewed session plugin required')
    ident='mqtt-bound-'+secrets.token_hex(6);network=ident+'-net';broker=ident+'-broker';sub=pub=None
    result={'plan':plan,'runId':ident,'observations':[],'checks':[],'completed':False,'runtimeStarted':False,'cleanupVerified':False,'negativeReceipts':[],'connectDenials':[],'continuity':[],'teardowns':[]}
    def save():
        (run_dir/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    try:
        verify_image_plugin(plan['image'],plan['sessionPluginSHA256'],ident)  # Never pull, build or install.
        (run_dir/'acl').write_text(acl(profile))
        (run_dir/'session-policy.tsv').write_text(policy_text(profile,plan['sessionPolicy']))
        (run_dir/'state').mkdir(mode=0o700)
        (run_dir/'session-policy.tsv').chmod(0o600)
        (run_dir/'mosquitto.conf').write_text('listener 8883\nallow_anonymous false\nrequire_certificate true\nuse_identity_as_username false\nplugin /usr/lib/mosquitto/session-gate.so\nplugin_opt_policy /bound/session-policy.tsv\nplugin_opt_journal /bound/state/session.journal\nlog_type debug\nlog_type notice\nlog_type information\nlog_type warning\nlog_type error\nconnection_messages true\ntls_version tlsv1.3\ncafile /bound/ca.crt\ncrlfile /bound/ca.crl\ncertfile /bound/server.crt\nkeyfile /bound/server.key\nacl_file /bound/acl\npersistence false\nlog_dest stdout\n')
        call(['docker','network','create','--label',LABEL+'='+ident,network])
        command=['docker','run','--detach','--pull=never','--name',broker,'--label',LABEL+'='+ident,'--network',network,'--network-alias','broker','--memory','128m','--cpus','1','--pids-limit','64','--restart','no','--log-opt','max-size=5m','--log-opt','max-file=2','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user',f'{os.getuid()}:{os.getgid()}','--publish','127.0.0.1:38883:8883','--tmpfs','/tmp:rw,noexec,nosuid,size=16m']
        mounts={'ca.crt':material['ca'],'ca.crl':material['crl'],'server.crt':material['server'],'server.key':str(server_key),'acl':str(run_dir/'acl'),'mosquitto.conf':str(run_dir/'mosquitto.conf'),'session-policy.tsv':str(run_dir/'session-policy.tsv')}
        for name,path in mounts.items():command+=['--mount',f'type=bind,source={path},target=/bound/{name},readonly']
        command+=['--mount',f'type=bind,source={run_dir/"state"},target=/bound/state']
        call(command+[plan['image'],'mosquitto','-c','/bound/mosquitto.conf']);result['runtimeStarted']=True
        deadline=time.monotonic()+15
        while True:
            logs=call(['docker','logs',broker],False)
            info=json.loads(call(['docker','container','inspect',broker]).stdout)[0]
            if broker_ready(info,logs.stdout+logs.stderr):break
            if time.monotonic()>deadline:raise ValueError('Broker readiness deadline')
            time.sleep(.2)
        info=json.loads(call(['docker','container','inspect',broker]).stdout)[0]
        if info['NetworkSettings']['Ports'].get('8883/tcp')!=[{'HostIp':'127.0.0.1','HostPort':'38883'}]:raise ValueError('Loopback publication differs')
        def spec(p,topics,purpose='primary'):
            cert=Path(material['clients'][p['id']])
            return dict(url=profile['broker']['url'],ca=material['ca'],crl=material['crl'],cert=str(cert),key=str(cert.parent/'key.pem'),peerSHA256=profile['broker']['serverCertificateSHA256'],keepAlive=60,topics=topics,**binding(plan['sessionPolicy'],p,purpose))
        producer=next(p for p in profile['principals'] if p['role']=='producer');collector=next(p for p in profile['principals'] if p['role']=='collector')
        sub=MQTTSubscriber(spec(collector,plan['topics']));sub.connect();pub=MQTTPublisher(spec(producer,plan['topics']));pub.connect()
        allowed=json.loads((ROOT/'config/transport-profile.json').read_text())['tls']['cipherSuites']
        for client in (sub,pub):
            if client.tls['version']!='TLSv1.3' or client.tls['cipher'] not in allowed:raise ValueError('TLS profile differs')
        result['tls']={'collector':sub.tls,'producer':pub.tls};save()
        with (run_dir/'observations.jsonl').open('x') as ledger:
            for sequence,t in enumerate(plan['topics'],1):
                payload={'kind':'BOUND_SIMULATION_MQTT_OBSERVATION','sequence':sequence,'sourceId':t.rsplit('/',1)[1],'synthetic':True,'nativeDeliveryVerified':False,'actuationAuthorized':False}
                ack=pub.publish_json(t,payload);received=sub.next_packet(5)
                from energy_mqtt_subscription import decode_publish
                observed,value,retained,packet_id=decode_publish(*received,plan['topics'])
                if (observed,value,retained)!=(t,payload,False):raise ValueError('Observation bytes/topic/retain differ')
                row={'topic':t,'payloadSHA256':hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'brokerReceipt':ack}
                ledger.write(json.dumps(row)+'\n');ledger.flush();os.fsync(ledger.fileno());sub.acknowledge(packet_id)
                result['observations'].append(row)
        def continuity(label):
            t=plan['topics'][0];payload={'kind':'BOUND_SESSION_CONTINUITY_PROBE','step':label,'synthetic':True,'nativeDeliveryVerified':False,'actuationAuthorized':False}
            receipt=pub.publish_json(t,payload);observed,value,retained,mid=decode_publish(*sub.next_packet(5),plan['topics'])
            if (observed,value,retained)!=(t,payload,False):raise ValueError('Primary session continuity failed')
            row={'step':label,'topic':t,'receipt':receipt,'producerClientId':pub.spec['clientId'],'collectorClientId':sub.spec['clientId']}
            with (run_dir/'continuity.jsonl').open('a') as out:out.write(json.dumps(row)+'\n');out.flush();os.fsync(out.fileno())
            sub.acknowledge(mid);result['continuity'].append(row)
        for principal,t in [(collector,plan['topics'][0]),(producer,'re/energy/v004/unapproved/topic')]:
            denied=MQTTPublisher(spec(principal,[t],'negative'))
            try:
                denied.connect()
                try:denied.publish_json(t,{'synthetic':True})
                except MQTTPublicationDenied as error:
                    if error.receipt['reasonCode']!=135:raise
                    logs=call(['docker','logs',broker],False)
                    result['negativeReceipts'].append(corroborate_denial(error.receipt,logs.stdout+logs.stderr))
                else:raise ValueError('Unauthorized publication accepted')
            finally:
                report=denied.close();result['teardowns'].append(report)
            if not report or not report['mqttDisconnectSent'] or not report['tlsCloseNotifyComplete'] or report['errors']:raise ValueError('Negative client teardown unqualified')
            continuity(principal['role']+'-publication-denied')
        def connect_denial(candidate,label):
            client=MQTTPublisher(candidate)
            try:
                try:client.connect()
                except MQTTConnectDenied as error:
                    if error.receipt['reasonCode']!=135:raise
                    logs=call(['docker','logs',broker],False)
                    expected=f"EI_SESSION_AUTH_DENIED cn={candidate['username']} client={candidate['clientId']}"
                    if not any(line.endswith(expected) for line in (logs.stdout+logs.stderr).splitlines()):raise ValueError('Broker auth denial corroboration missing')
                    result['connectDenials'].append(dict(error.receipt,step=label))
                else:raise ValueError('Duplicate/cross-principal session accepted')
            finally:result['teardowns'].append(client.close())
        cross=spec(producer,[plan['topics'][0]]);cross['clientId']=sub.spec['clientId']
        connect_denial(cross,'cross-principal');continuity('cross-principal-connect-denied')
        connect_denial(spec(producer,[plan['topics'][0]]),'same-principal-live-duplicate');continuity('duplicate-connect-denied')
        report=pub.close();result['teardowns'].append(report)
        if not report or not report['tlsCloseNotifyComplete'] or report['errors']:raise ValueError('Primary producer teardown unqualified')
        connect_denial(spec(producer,[plan['topics'][0]]),'retired-grant-reuse')
        result['checks']=['49_EXACT_OBSERVATIONS','2_CLIENT_BROKER_PUBACK135_JOINS','4_PRIMARY_SESSION_CONTINUITY_PROBES','CROSS_PRINCIPAL_CONNECT_DENIED','LIVE_DUPLICATE_CONNECT_DENIED','RETIRED_GRANT_REUSE_DENIED','PRIMARY_AND_PUBLISH_DENIAL_DISCONNECT_TLS_NOTIFY','ACTUAL_TLS13_CA_CRL_HOSTNAME_LEAF_PIN','NO_NATIVE_OR_ACTUATION'];result['completed']=True

    except BaseException as e:
        result['error']=str(e);raise
    finally:
        for client in (sub,pub):
            if client:
                report=client.close();result['teardowns'].append(report)
                if result['completed'] and (not report or not report.get('tlsCloseNotifyComplete') or report.get('errors')):result['completed']=False;result['error']='Primary teardown unqualified'
        errors=[]
        try:
            logs=call(['docker','logs',broker],False)
            (run_dir/'broker.log').write_text(logs.stdout+logs.stderr)
        except Exception as e:result['logCollectionError']=str(e)
        for kind,name in [('container',ident+'-imageprobe'),('container',broker),('network',network)]:
            try:remove_owned(kind,name,ident)
            except Exception as e:errors.append(str(e))
        result['cleanupVerified']=not errors
        if errors:result['cleanupErrors']=errors
        save()
        if errors:raise ValueError('Owned cleanup incomplete; see retained summary')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('profile','material','run-dir','session-policy','session-plugin'):p.add_argument('--'+n,required=True,type=Path)
    p.add_argument('--broker-image',required=True)
    p.add_argument('--approval-packet',required=True,type=Path)
    p.add_argument('--expected-profile-sha256',required=True);p.add_argument('--execute',action='store_true')
    p.add_argument('--expected-packet-sha256')
    a=p.parse_args();os.umask(0o077);approved=verify_artifacts(a.approval_packet,a.expected_profile_sha256)
    if a.execute:execution_gate(approved,a.approval_packet,a.expected_packet_sha256,a.run_dir)
    verify_bound_inputs(approved,a.session_policy,a.session_plugin,a.material,a.broker_image);profile,material,key,plan=load_plan(a.profile,a.material,a.expected_profile_sha256,a.session_policy,a.session_plugin,a.broker_image)
    plan['artifactsSHA256']=approved['artifactsSHA256']
    if not a.execute:print(json.dumps(plan,indent=2));return 0
    duration=execution_gate(approved,a.approval_packet,a.expected_packet_sha256,a.run_dir)
    def deadline(signum,frame):
        raise TimeoutError('Approved runtime budget expired; accountable cleanup required')
    previous=signal.signal(signal.SIGALRM,deadline);signal.setitimer(signal.ITIMER_REAL,duration)
    try:result=execute(profile,material,key,plan,a.run_dir,a.session_plugin)
    finally:
        signal.setitimer(signal.ITIMER_REAL,0);signal.signal(signal.SIGALRM,previous)
    if not result['completed']:raise ValueError('Bound session qualification failed; see summary')
    print('BOUND_WIRE_COMPLETED_NOT_DOMAIN_ACCEPTANCE');return 0
if __name__=='__main__':raise SystemExit(main())
