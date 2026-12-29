#!/usr/bin/env python3
"""Five-voter supervised collector crash/ownership/reconciliation qualification."""
import argparse
from collections import Counter
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
import traceback
import uuid

CI=Path(__file__).resolve().parents[1];sys.path.insert(0,str(CI/'scripts/lib'))
from voting_set import VOTING_RUNTIMES as VOTERS
from energy_mqtt_supervisor import load_config
from energy_mqtt_receiver import digest
from bacnet_source_client import PEClient
from re_tls_server import ensure_profile
from numeric_agreement import MachineRegistry,judge
from tls_front import upstream_context
import re_pki


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


wire=load('supervised_wire',CI/'scripts/test-energy-mqtt-native-shared.py')
native=wire.shared.native_lane
operator=load('supervised_operator',CI/'scripts/energy-mqtt-collector.py')
write,sha,free_port=native.write,native.sha,native.free_port
EXPECTED_CASES=(
 'NATIVE_TLS13_MTLS_HEALTH','INITIAL_HOLD_NO_SUBSCRIPTION','WRONG_OWNER_CONTROL_REFUSED',
 'MISSING_QUIESCENCE_REFUSED','EXPLICIT_SUBACK_COLLECTION_READY','FRESH_COMMITTED_RE',
 'LIVE_CLIENT_SUBSCRIPTION_TAKEOVER_REFUSED','NATIVE_REGION_TAKEOVER_REFUSED','ORIGINAL_OWNER_CONTINUES',
 'FRESH_BEFORE_CRASH','COLLECTOR_ACTUAL_SIGKILL','STALE_SOCKET_CANNOT_GRANT_READY',
 'SAME_SCOPE_RESTART_HOLD','LIVE_NATIVE_LEASE_REFUSES_RESUME','DRAINED_EXPLICIT_RECONCILIATION',
 'RESTART_FRESH_COMMITTED_RE','REPLAY_PUBLISH_HOLD_WITHOUT_SOURCE_WRITE',
 'BROKER_TRANSPORT_LOSS_HOLD','NO_AUTOMATIC_RECONNECT_OR_REGRANT','BROKER_EXPLICIT_RECOVERY_RE',
 'POLICY_DRIFT_HOLD','OLD_CONTROL_GENERATION_REFUSED','POLICY_RESTORE_NO_AUTO_REGRANT',
 'POLICY_EXPLICIT_RECOVERY_RE','NATIVE_PE_ACTUAL_SIGKILL_RESTART','MISSING_NATIVE_SOURCE_HOLD',
 'NO_SOURCE_RECREATION_OR_REPLAY','NATIVE_RESTART_ZERO_RE','OWNED_SUPERVISOR_STOP',
 'TELEMETRY_CODE_DRIFT_HOLD','TELEMETRY_RESTORE_NO_AUTO_REGRANT',
 'ACTIVE_SUBSCRIPTION_RETIREMENT_REFUSED','STOPPED_SUBSCRIPTION_RETIREMENT_RECEIPT',
)


def complete(rows):
    return Counter((r['runtime'],r['case']) for r in rows)==Counter((v,c) for v in VOTERS for c in EXPECTED_CASES) and all(r['result']=='PASS' for r in rows)


class HostBroker(wire.Broker):
    """Only this owned broker publishes a loopback mTLS port for the host collector."""
    def command(self,name,args,**kwargs):
        if name=='network-create':args=[a for a in args if a!='--internal']
        return super().command(name,args,**kwargs)

    def base_container(self,name,identity=None):
        args=super().base_container(name,identity)
        if name==self.broker:
            self.port=free_port()
            args+=['--publish',f'127.0.0.1:{self.port}:8883']
        return args

    def setup(self):
        super().setup()
        info=json.loads(wire.base.run(['docker','inspect',self.broker]).stdout)[0]
        ports=info['NetworkSettings']['Ports']['8883/tcp']
        if len(ports)!=1 or ports[0]['HostIp']!='127.0.0.1':raise ValueError('Only an owned loopback broker port is allowed')
        if self.port!=int(ports[0]['HostPort']):raise ValueError('Selected loopback port differs')


class Lane(native.Lane):
    def __init__(self,args):
        super().__init__(args)
        self.broker=HostBroker(self.root/'broker',args.machines,self.manifest)
        (self.root/'subscriptions').mkdir(mode=0o700)

    def command_control(self,state,op,owner='shared-energy',quiesced=False):
        return operator.request(state,owner,op,quiesced)

    def wait_status(self,state,phase=None,sequence=None,timeout=15):
        deadline=time.monotonic()+timeout;last=None
        while time.monotonic()<deadline:
            try:
                last=self.command_control(state,'status')['status']
                if (phase is None or last['phase']==phase) and (phase!='HOLD' or not last['workerAlive']) and (sequence is None or (last['lastReceipt'] or {}).get('sequence')==sequence):return last
            except (OSError,ValueError):pass
            time.sleep(.05)
        raise TimeoutError('Collector status deadline: '+str(last))

    def service(self,path,env,create=False):
        args=[sys.executable,CI/'scripts/energy-mqtt-collector.py','run','--config',path]
        if create:args+=['--create']
        return self.start(args,env,path.parent,'collector-'+uuid.uuid4().hex[:6])

    def prepare_config(self,directory,pe_url,pin,material,*,suffix='',client=None,topic_index=0):
        topic=f're/energy/v004/shared-energy/{self.runtime}/telemetry/'+self.projector(self.manifest,owner='shared-energy',session=self.runtime,collector_epoch='epoch-1').points[topic_index]['sourceId']
        cfg={'kind':'ENERGY_MQTT_COLLECTOR_V1','state':str(directory/('collector'+suffix)),
            'registry':str(self.root/'subscriptions'),'machines':str(self.args.machines),'manifest':self.manifest,
            'owner':'shared-energy','session':self.runtime,'collectorEpoch':'epoch-1','principal':'urn:fixture:energy-observation-collector',
            'policy':str(directory/('policy'+suffix+'.json')),'maxMessages':1000,
            'mqtt':{'brokerId':self.broker.ident,'url':f'mqtts://127.0.0.1:{self.broker.port}',
                'peerSHA256':hashlib.sha256(ssl.PEM_cert_to_DER_cert((self.broker.directory/'identities/mqtt-broker/cert.pem').read_text())).hexdigest(),
                **{k:str(self.broker.directory/'identities/consumer'/v) for k,v in [('ca','ca.crt'),('crl','ca.crl'),('cert','cert.pem'),('key','key.pem')]},
                'clientId':client or 'managed-'+self.runtime,'topics':[topic],'keepAlive':2},
            'native':dict(url=pe_url,peerSHA256=pin,**material)}
        path=directory/('collector'+suffix+'.json');write(path,cfg);path.chmod(0o600)
        _,binding=load_config(path)
        write(Path(cfg['policy']),{'kind':'MQTT_COLLECTOR_LOCAL_POLICY_V1','authorizedBy':'FIXTURE_ONLY_LOCAL_POLICY_NOT_ORG_CERTIFICATION',
            'expiresAtMs':time.time_ns()//1000000+900000,'bindings':[digest(binding)]});Path(cfg['policy']).chmod(0o600)
        return path,cfg

    def publish(self,sequence):
        projector=self.projector(self.manifest,owner='shared-energy',session=self.runtime,collector_epoch='epoch-1')
        stamp=time.time_ns()//1000000
        item=projector.project({'sequence':sequence,'receivedAtMs':stamp,'collectorEpoch':'epoch-1',
            'clockBasis':'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME','quality':'GOOD_SYNTHETIC','synthetic':True,
            'values':{p['sourceId']:'0' for p in projector.points},'normalizedValues':{p['sourceId']:p['bias'] for p in projector.points}},now_ms=stamp)[0]
        name=self.runtime+'-publish-'+uuid.uuid4().hex[:6]
        self.broker.command(name,self.broker.client('producer','mosquitto_pub',['-t',item['topic'],'-m',json.dumps(item['payload'],sort_keys=True,separators=(',',':')),'-q','1'],name))
        return item

    def pair(self,runtime):
        self.runtime=runtime;repo=getattr(self.args,runtime);directory=self.root/runtime;directory.mkdir()
        ident=str(uuid.uuid4());re_pki.issue(runtime,'both',['localhost'],['127.0.0.1'],ident)
        material=self.material(runtime);pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(material['cert']).read_text())).hexdigest()
        env={k:v for k,v in os.environ.items() if k in ('PATH','HOME','TMPDIR','LANG','OPENSSL_CONF','RE_TLS_SERVER_CONF')}
        env.update({'RE_TLS_'+k.upper():str(v) for k,v in material.items()})
        env.update(RE_FREE_PORTS='true',HOST='127.0.0.1',RE_BIND_HOST='127.0.0.1',VECTOR_DIMENSION='64',MACHINES_DIR=str(self.corpus),
            LOCAL_AI_MACHINES_DIR=str(self.empty),LOCAL_AI_API_URL='https://127.0.0.1:1',LOCAL_AI_BOOTSTRAP='false',PE_SOURCE_BOOTSTRAP='none',
            MQTT_BROKER_HOST='',RE_LOAD_MACHINES='1',HTTP_WORKERS='2',RE_ISRE_CAPTURE='0',
            INSTANCE_CLOCK_DIR=str(directory/'clocks'),INSTANCE_KLINE_DIR=str(directory/'klines'),INSTANCE_ISRE_DIR=str(directory/'isre'),
            INSTANCE_ID='supervised-'+runtime,DATA_PATH=str(directory/'pe-data'),FRESH_START='false',RE_PKI_DIR=str(self.root/'pki'))
        re_port,pe_port=free_port(),free_port();native_re,native_pe=(free_port(),free_port()) if runtime=='go' else (re_port,pe_port)
        re_url,pe_url=f'https://127.0.0.1:{re_port}',f'https://127.0.0.1:{pe_port}'
        if runtime=='go':
            egress=free_port();self.start([sys.executable,CI/'scripts/lib/tls_front.py','--egress','--listen',f'127.0.0.1:{egress}'],env,directory,'egress');env['RE_TLS_EGRESS']=f'127.0.0.1:{egress}'
            for role,public,native_port in [('re',re_port,native_re),('pe',pe_port,native_pe)]:
                self.start([sys.executable,CI/'scripts/lib/tls_front.py','--listen',f'127.0.0.1:{public}','--upstream',f'127.0.0.1:{native_port}'],env,directory,role+'-front')
        re_env=dict(env,INSTANCE_UUID=ident,REALITY_ENGINE_PORT=str(native_re),PORT=str(native_re))
        pe_env=dict(env,PE_INSTANCE_UUID=str(uuid.uuid4()),PERCEPTION_ENGINE_PORT=str(native_pe),PORT=str(native_pe),REALITY_ENGINE_URL=re_url,RE_URL=re_url)
        re_child=self.start(self.command(runtime,'re',repo,native_re,re_url),re_env,directory,'re')
        pe_command=self.command(runtime,'pe',repo,native_pe,re_url)
        pe_child=self.start(pe_command,pe_env,directory,'pe')
        re=PEClient(re_url,self.context,pin);pe=PEClient(pe_url,self.context,pin)
        self.healthy(re,re_child);self.healthy(pe,pe_child)
        write(directory/'instance-registry.json',{'runtime':runtime,'reURL':re_url,'peURL':pe_url,'rePID':re_child.pid,'pePID':pe_child.pid,'peerSHA256':pin})
        self.record('NATIVE_TLS13_MTLS_HEALTH',pe.tls['version']=='TLSv1.3' and re.tls['version']=='TLSv1.3',peTLS=pe.tls,reTLS=re.tls)
        foreign_role='foreign-'+runtime;re_pki.issue(foreign_role,'both',['localhost'],['127.0.0.1'],None)
        foreign=PEClient(pe_url,upstream_context(self.material(foreign_role)),pin)
        for sid,offset,kind in [('foreign.live',50,'sensor'),('foreign.cached',55,'sensor'),('foreign.cursor',51,'test')]:
            row={'id':sid,'name':sid,'type':kind,'origin':'mqtt','region':{'offset':offset,'length':1},'active':kind=='test'}
            if kind=='sensor':row.update(sensorId=sid,ttlMs=600000)
            else:row.update(inputs=[[.125],[.25],[.375]],loop=True)
            foreign('POST','/api/sources',row)
        foreign('POST','/api/sensors/foreign.live',{'values':[.75]});foreign('POST','/api/sensors/foreign.cached',{'values':[.375]})
        path,cfg=self.prepare_config(directory,pe_url,pin,self.material('harness'));state=Path(cfg['state'])
        service=self.service(path,env,True);initial=self.wait_status(state,'HOLD')
        self.record('INITIAL_HOLD_NO_SUBSCRIPTION',not initial['workerAlive'] and initial['mqttTLS'] is None)
        def refused(call,reason=None):
            try:call()
            except (ValueError,OSError) as exc:return reason is None or reason.lower() in str(exc).lower()
            return False
        self.record('WRONG_OWNER_CONTROL_REFUSED',refused(lambda:self.command_control(state,'status','other')))
        self.record('MISSING_QUIESCENCE_REFUSED',refused(lambda:self.command_control(state,'resume')))
        resumed=self.command_control(state,'resume',quiesced=True);status=self.wait_status(state,'COLLECTING')
        self.record('EXPLICIT_SUBACK_COLLECTION_READY',status['workerAlive'] and status['mqttTLS']['version']=='TLSv1.3')
        receipts=[]
        def receipt(sequence):
            item=self.publish(sequence);status=self.wait_status(state,'COLLECTING',sequence)
            assert status['lastReceipt']['payloadSHA256']==digest(item['payload'])
            receipts.append({'item':item,'status':status});write(directory/'delivery-receipts.json',receipts);return item,status
        def push(case,owned,foreign_value=.75,cache=.375):
            result=pe('POST','/api/push',{'compact':True});step=result['step']['stepNumber'];pair=re('GET',f'/api/engine/steps/{step}/pair?timeoutMs=5000')
            inputs=native.cells(pair['isre']);outputs=native.cells(pair['osre'])
            write(directory/(case+'.json'),{'push':result,'pair':pair})
            self.record(case,inputs.get(0,0)==owned and inputs.get(50,0)==foreign_value and inputs.get(55,0)==cache and outputs.get(63,0)==(1 if owned==.5 else 0),
                ownedInput=inputs.get(0,0),foreignInput=inputs.get(50,0),foreignCache=inputs.get(55,0),cursorInput=inputs.get(51,0),outputCell=outputs.get(63,0))
        def drain():
            source=cfg['manifest']['devices'][0]['points'][0]['sourceId'];row=next(r for r in pe('GET','/api/sources')['sources'] if r['id']==source)
            until=(row.get('lastUpdated') or 0)+row['ttlMs']+300
            while time.time_ns()//1000000<until:time.sleep(.05)
        receipt(1);push('FRESH_COMMITTED_RE',.5)
        foreign('PATCH','/api/sources/foreign.cached',{'active':False})
        for suffix,client,point,case in [('-duplicate-client',None,0,'LIVE_CLIENT_SUBSCRIPTION_TAKEOVER_REFUSED'),
            ('-duplicate-region','other-'+runtime,1,'NATIVE_REGION_TAKEOVER_REFUSED')]:
            candidate,_=self.prepare_config(directory,pe_url,pin,self.material('harness'),suffix=suffix,client=client,topic_index=point)
            child=self.service(candidate,env,True);code=child.wait(timeout=15)
            self.record(case,code==2 and self.command_control(state,'status')['status']['workerAlive'])
        self.record('ORIGINAL_OWNER_CONTINUES',self.command_control(state,'status')['status']['phase']=='COLLECTING')
        receipt(2);push('FRESH_BEFORE_CRASH',.5)
        old=__import__('bacnet_topology').private_json(state/'operator.json');service.kill();service.wait(timeout=10)
        self.record('COLLECTOR_ACTUAL_SIGKILL',service.returncode==-9)
        self.record('STALE_SOCKET_CANNOT_GRANT_READY',refused(lambda:self.command_control(state,'status')))
        service=self.service(path,env);status=self.wait_status(state,'HOLD')
        self.record('SAME_SCOPE_RESTART_HOLD',not status['workerAlive'] and status['generation']!=old['generation'])
        self.record('LIVE_NATIVE_LEASE_REFUSES_RESUME',refused(lambda:self.command_control(state,'resume',quiesced=True),'lease'))
        drain();answer=self.command_control(state,'resume',quiesced=True)
        self.record('DRAINED_EXPLICIT_RECONCILIATION',answer['reconciliation']['sensorWritesReplayed']==0 and not answer['reconciliation']['globalResetIssued'])
        receipt(3);push('RESTART_FRESH_COMMITTED_RE',.5)
        before=pe('GET','/api/sources');self.publish(3);status=self.wait_status(state,'HOLD')
        self.record('REPLAY_PUBLISH_HOLD_WITHOUT_SOURCE_WRITE','Replay' in status['error'] and pe('GET','/api/sources')==before)
        drain();self.command_control(state,'resume',quiesced=True)
        label=json.loads(wire.base.run(['docker','inspect',self.broker.broker]).stdout)[0]['Config']['Labels'][wire.base.LABEL]
        assert label==self.broker.ident
        self.broker.command('stop-broker-'+runtime,['docker','stop','--time','1',self.broker.broker]);status=self.wait_status(state,'HOLD')
        self.record('BROKER_TRANSPORT_LOSS_HOLD',not status['workerAlive'])
        self.broker.command('restart-broker-'+runtime,['docker','start',self.broker.broker]);time.sleep(.5)
        status=self.command_control(state,'status')['status']
        ports=json.loads(wire.base.run(['docker','inspect',self.broker.broker]).stdout)[0]['NetworkSettings']['Ports']['8883/tcp']
        self.record('NO_AUTOMATIC_RECONNECT_OR_REGRANT',status['phase']=='HOLD' and not status['workerAlive'] and int(ports[0]['HostPort'])==self.broker.port)
        drain();self.command_control(state,'resume',quiesced=True);receipt(4);push('BROKER_EXPLICIT_RECOVERY_RE',.5)
        policy=Path(cfg['policy']);original=policy.read_bytes();policy.write_bytes(original+b' ');status=self.wait_status(state,'HOLD')
        self.record('POLICY_DRIFT_HOLD',not status['workerAlive'] or not status['ready'])
        with socket.socket(socket.AF_UNIX) as conn:
            current=__import__('bacnet_topology').private_json(state/'operator.json');conn.settimeout(5);conn.connect(current['socket'])
            conn.sendall(json.dumps({'owner':cfg['owner'],'generation':old['generation'],'nonce':old['nonce'],'operation':'resume','producerQuiesced':True}).encode()+b'\n')
            self.record('OLD_CONTROL_GENERATION_REFUSED',operator.receive(conn)['ok'] is False)
        policy.write_bytes(original);time.sleep(.3);status=self.command_control(state,'status')['status']
        self.record('POLICY_RESTORE_NO_AUTO_REGRANT',status['phase']=='HOLD')
        drain();self.command_control(state,'resume',quiesced=True);receipt(5);push('POLICY_EXPLICIT_RECOVERY_RE',.5)
        telemetry=self.args.machines/'scripts/energy_v004/mqtt_telemetry.py';original_code=telemetry.read_bytes()
        try:
            telemetry.write_bytes(original_code+b'\n# qualification drift negative control\n')
            status=self.wait_status(state,'HOLD')
            self.record('TELEMETRY_CODE_DRIFT_HOLD','implementation drift' in status['error'] and not status['ready'])
        finally:telemetry.write_bytes(original_code)
        time.sleep(.3);status=self.command_control(state,'status')['status']
        self.record('TELEMETRY_RESTORE_NO_AUTO_REGRANT',status['phase']=='HOLD' and not status['workerAlive'])
        drain();self.command_control(state,'resume',quiesced=True)
        _,binding=load_config(path);retirement=directory/'retirement-policy.json'
        write(retirement,{'kind':'MQTT_SUBSCRIPTION_RETIREMENT_V1','owner':cfg['owner'],'bindingSHA256':digest(binding),
            'authorizedBy':'FIXTURE_OWNER_RETIREMENT_NOT_CERTIFICATION','expiresAtMs':time.time_ns()//1000000+60000,
            'producerQuiesced':True,'sourcesRetired':True});retirement.chmod(0o600)
        from energy_mqtt_subscription import retire_subscription
        self.record('ACTIVE_SUBSCRIPTION_RETIREMENT_REFUSED',refused(lambda:retire_subscription(cfg['registry'],digest(binding),cfg['owner'],retirement)))
        pe_child.kill();pe_child.wait(timeout=10);pe_child=self.start(pe_command,pe_env,directory,'pe-restarted');self.healthy(pe,pe_child)
        self.record('NATIVE_PE_ACTUAL_SIGKILL_RESTART',pe('GET','/api/sources')['sources']==[])
        self.publish(6);status=self.wait_status(state,'HOLD')
        self.record('MISSING_NATIVE_SOURCE_HOLD','Source' in status['error'] and refused(lambda:self.command_control(state,'resume',quiesced=True)))
        self.record('NO_SOURCE_RECREATION_OR_REPLAY',pe('GET','/api/sources')['sources']==[])
        push('NATIVE_RESTART_ZERO_RE',0,0,0)
        response=self.command_control(state,'stop');service.wait(timeout=15)
        self.record('OWNED_SUPERVISOR_STOP',service.returncode==0 and response['status']['ready'] is False)
        write(directory/'final-status.json',json.loads((state/'status.json').read_text()))
        receipt=retire_subscription(cfg['registry'],digest(binding),cfg['owner'],retirement)
        write(directory/'subscription-retirement-receipt.json',receipt)
        self.record('STOPPED_SUBSCRIPTION_RETIREMENT_RECEIPT',len(receipt['resources'])==2+2*len(binding['nativeSources'])
            and receipt['sourceWritesIssued']==0 and not receipt['nativeSourceRetirementVerified'])

    def run(self):
        error=None;qualified=False
        try:
            self.provenance();self.broker.setup()
            topic='re/energy/v004/shared-energy/cpp/telemetry/'+self.projector(self.manifest,owner='shared-energy',session='cpp',collector_epoch='epoch-1').points[0]['sourceId']
            self.broker.security(topic)
            for voter in VOTERS:
                start=len(self.children)
                try:self.pair(voter)
                except Exception as exc:
                    self.results.append({'runtime':voter,'case':'EXECUTION','result':'FAIL','error':str(exc)});write(self.root/'results.json',self.results)
                    (self.root/(voter+'-failure.txt')).write_text(traceback.format_exc())
                finally:
                    for child in reversed(self.children[start:]):self.stop(child)
            measures=sorted({(r['case'],key) for r in self.results for key in ('ownedInput','foreignInput','foreignCache','cursorInput','outputCell') if key in r})
            registry=MachineRegistry.from_corpus(self.args.machines,[self.corpus])
            agreement=[judge(case+'.'+key,{r['runtime']:r[key] for r in self.results if r['case']==case and key in r},instances=VOTERS,registry=registry) for case,key in measures]
            write(self.root/'numeric-agreement.json',agreement);qualified=complete(self.results) and bool(agreement) and all(r['ok'] for r in agreement)
        except Exception as exc:error=type(exc).__name__+': '+str(exc);(self.root/'failure.txt').write_text(traceback.format_exc())
        finally:
            for child in reversed(self.children):self.stop(child)
            try:self.broker.cleanup()
            except Exception as exc:error=(error+'; ' if error else '')+'cleanup: '+str(exc)
            self.broker.save(error)
            qualified=qualified and error is None and all(c.poll() is not None for c in self.children)
            write(self.root/'summary.json',{'qualified':qualified,'error':error,'results':self.results,'sourceProvenance':self.source_provenance,
                'taskChildrenStopped':all(c.poll() is not None for c in self.children),'milestone':'V0.0.4','v003Closed':True,
                'remainingMosquittoWorkOpen':True,'productionAuthorization':False,'domainAdmission':False,'sourceSHA256':sha(Path(__file__))})
        return qualified


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);p.add_argument('--machines',required=True,type=Path)
    for v in VOTERS:p.add_argument('--'+v,required=True,type=Path)
    args=p.parse_args()
    for key in ('output','machines',*VOTERS):setattr(args,key,getattr(args,key).resolve())
    if os.environ.get('RE_FREE_PORTS')!='true' or args.output.exists() or shutil.disk_usage(args.output.parent).free<1024**3:p.error('Free ports, new private run and 1 GiB free required')
    profile=args.output.parent/'supervised-profile';profile.mkdir(mode=0o700,exist_ok=True);os.environ['RE_TLS_SERVER_CONF_DIR']=str(profile);ensure_profile(__file__,str(profile/'cert.pem'))
    wire.base.IMAGE=json.loads((CI/'config/energy-mosquitto-image.json').read_text())['image']
    result=Lane(args).run();print(json.dumps({'qualified':result}));return 0 if result else 2


if __name__=='__main__':raise SystemExit(main())
