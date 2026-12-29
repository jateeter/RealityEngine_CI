"""Explicitly reconciled, observation-only MQTT collector supervision.

Authorization is an owner-protected local allowlist, not a production identity
authority or a domain admission certificate. Stale owners are never adopted.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import threading
import time
import types
from bacnet_topology import atomic, private_json
from bacnet_source_client import PEClient
from energy_mqtt_receiver import DurableReceiver, digest
from energy_mqtt_subscription import MQTTSubscriber, SubscriptionLease, private_directory
from tls_front import upstream_context


DRAIN_TIMEOUT=12

def fingerprint(path):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(path).read_text())).hexdigest()


def telemetry_source(cfg):
    # mqtt_telemetry imports only the Python standard library. No local helper closure.
    return Path(cfg['machines'])/'scripts/energy_v004/mqtt_telemetry.py'

def load_telemetry(cfg,binding):
    raw=telemetry_source(cfg).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=binding['telemetrySHA256']:raise ValueError('Telemetry implementation drift')
    module=types.ModuleType('bound_energy_telemetry')
    exec(compile(raw,str(telemetry_source(cfg)),'exec'),module.__dict__)
    return module.TelemetryReceiver

def load_config(path):
    cfg=private_json(path)
    required={'kind','state','registry','machines','manifest','owner','session','collectorEpoch','principal','policy','mqtt','native','maxMessages'}
    if set(cfg)!=required or cfg['kind']!='ENERGY_MQTT_COLLECTOR_V1':raise ValueError('Exact collector config required')
    if any(not isinstance(cfg[k],str) or not cfg[k] for k in ('owner','session','collectorEpoch','principal')):
        raise ValueError('Named owner/session/epoch/principal required')
    for k in ('state','registry','machines','policy'):
        if not Path(cfg[k]).is_absolute():raise ValueError('Absolute collector paths required')
        cfg[k]=str(Path(cfg[k]).resolve())
    mqtt=cfg['mqtt'];native=cfg['native']
    if set(mqtt)!={'brokerId','url','peerSHA256','ca','crl','cert','key','clientId','topics','keepAlive'}:
        raise ValueError('Exact MQTT identity/subscription required')
    if set(native)!={'url','peerSHA256','ca','crl','cert','key'}:raise ValueError('Exact native peer identity required')
    topics=mqtt['topics']
    if not isinstance(topics,list) or not 1<=len(topics)<=64 or any(not isinstance(t,str) for t in topics) or len(set(topics))!=len(topics):raise ValueError('Bounded unique exact topics required')
    if any(not t or len(t.encode())>192 or any(c in t for c in ('+','#','\x00','\n','\r',' ')) for t in topics):
        raise ValueError('No wildcard or malformed subscriptions')
    points=[p for d in cfg['manifest']['devices'] for p in d['points']]
    allowed={f're/energy/v004/{cfg["owner"]}/{cfg["session"]}/telemetry/{p["sourceId"]}' for p in points}
    if not set(topics)<=allowed:raise ValueError('Topic/manifest owner binding differs')
    if type(mqtt['keepAlive']) is not int or not 2<=mqtt['keepAlive']<=60:raise ValueError('Bounded keepalive required')
    if type(cfg['maxMessages']) is not int or not 1<=cfg['maxMessages']<=100000:raise ValueError('Finite observation budget required')
    for material in (mqtt,native):
        if not isinstance(material['peerSHA256'],str) or len(material['peerSHA256'])!=64 or any(c not in '0123456789abcdef' for c in material['peerSHA256']):
            raise ValueError('Exact peer fingerprint required')
        for k in ('ca','crl','cert','key'):
            if not Path(material[k]).is_absolute() or not Path(material[k]).is_file():raise ValueError('Existing absolute TLS material required')
        key=Path(material['key']).lstat()
        if key.st_uid!=os.getuid() or key.st_mode&0o077 or Path(material['key']).is_symlink():raise ValueError('Private owned TLS key required')
    if not isinstance(mqtt['brokerId'],str) or not mqtt['brokerId'] or not isinstance(mqtt['clientId'],str) or not mqtt['clientId']:
        raise ValueError('Stable broker and client IDs required')
    binding={'owner':cfg['owner'],'session':cfg['session'],'epoch':cfg['collectorEpoch'],'principal':cfg['principal'],
        'state':cfg['state'],'registry':cfg['registry'],'brokerId':mqtt['brokerId'],'broker':{'url':mqtt['url'],'peerSHA256':mqtt['peerSHA256']},
        'clientId':mqtt['clientId'],'topics':sorted(topics),'mqttClientSHA256':fingerprint(mqtt['cert']),
        'nativeUrl':native['url'],'nativePeerSHA256':native['peerSHA256'],'nativeClientSHA256':fingerprint(native['cert']),
        'manifestSHA256':digest(cfg['manifest']),
        'telemetrySHA256':hashlib.sha256(telemetry_source(cfg).read_bytes()).hexdigest(),
        'nativeSources':sorted([{'sourceId':p['sourceId'],'offset':p['offset']} for p in points],key=lambda p:p['sourceId'])}
    return cfg,binding


class Supervisor:
    def __init__(self,path,create=False):
        self.cfg,self.binding=load_config(path);self.config_path=Path(path);self.config_sha=hashlib.sha256(self.config_path.read_bytes()).hexdigest()
        self.policy_sha=hashlib.sha256(Path(self.cfg['policy']).read_bytes()).hexdigest()
        self.lock=threading.RLock();self.status_lock=threading.RLock();self.halt=threading.Event();self.worker_stop=threading.Event()
        self.worker=None;self.client=None;self.receiver=None;self.lease=None;self.phase='HOLD';self.error=None
        self.generation=secrets.token_hex(16);self.worker_generation=0;self.last_receipt=None;self.mqtt_tls=None
        self.root=private_directory(self.cfg['state'],create=create)
        try:
            self.authorize()
            bound=self.root/'collector-binding.json'
            if create:atomic(bound,json.dumps({'bindingSHA256':digest(self.binding)}).encode())
            elif private_json(bound)!= {'bindingSHA256':digest(self.binding)}:raise ValueError('Original collector binding differs; no registry/identity adoption')
            self.lease=SubscriptionLease(self.cfg['registry'],self.binding)
            TelemetryReceiver=load_telemetry(self.cfg,self.binding)
            self.pe=PEClient(self.cfg['native']['url'],upstream_context(self.cfg['native']),self.cfg['native']['peerSHA256'])
            self.receiver=DurableReceiver(self.root/'receiver',self.cfg['manifest'],TelemetryReceiver,self.pe,
                owner=self.cfg['owner'],session=self.cfg['session'],collector_epoch=self.cfg['collectorEpoch'],
                expected_peer_sha256=self.cfg['native']['peerSHA256'],create=create,reconciliation_policy='native-shared-source-retirement')
            if create:self.receiver.provision()
            self.publish()
        except BaseException:
            if self.receiver:self.receiver.close()
            if self.lease:self.lease.close()
            raise

    def authorize(self):
        if hashlib.sha256(telemetry_source(self.cfg).read_bytes()).hexdigest()!=self.binding['telemetrySHA256']:
            raise ValueError('Telemetry implementation drift; HOLD')
        if hashlib.sha256(self.config_path.read_bytes()).hexdigest()!=self.config_sha:raise ValueError('Collector config drift; HOLD')
        if hashlib.sha256(Path(self.cfg['policy']).read_bytes()).hexdigest()!=self.policy_sha:raise ValueError('Authorization policy drift; HOLD')
        policy=private_json(self.cfg['policy'])
        if (set(policy)!={'kind','authorizedBy','expiresAtMs','bindings'} or policy['kind']!='MQTT_COLLECTOR_LOCAL_POLICY_V1'
            or not isinstance(policy['authorizedBy'],str) or not policy['authorizedBy'].strip()
            or type(policy['expiresAtMs']) is not int or time.time_ns()//1000000>=policy['expiresAtMs']
            or not isinstance(policy['bindings'],list)
            or digest(self.binding) not in policy['bindings']):raise ValueError('Collector identity/scope not authorized')
        if fingerprint(self.cfg['mqtt']['cert'])!=self.binding['mqttClientSHA256'] or fingerprint(self.cfg['native']['cert'])!=self.binding['nativeClientSHA256']:
            raise ValueError('Client identity drift')

    def status(self):
        with self.status_lock:
            return {'kind':'SUPERVISED_MQTT_OBSERVATION_ONLY','owner':self.cfg['owner'],'generation':self.generation,
                'workerGeneration':self.worker_generation,'phase':self.phase,'ready':self.phase=='COLLECTING' and not self.worker_stop.is_set() and bool(self.worker and self.worker.is_alive()),
                'workerAlive':bool(self.worker and self.worker.is_alive()),'bindingSHA256':digest(self.binding),
                'clientId':self.cfg['mqtt']['clientId'],'topics':self.cfg['mqtt']['topics'],'mqttTLS':self.mqtt_tls,
                'lastReceipt':self.last_receipt,'error':self.error,'domainAdmission':False,'actuationAuthorized':False}

    def publish(self):
        with self.status_lock:atomic(self.root/'status.json',json.dumps(self.status()).encode())

    def mark_hold(self,reason):
        # Status never waits for native I/O or the receiver's delivery lock.
        with self.status_lock:
            self.phase='HOLD';self.error=reason
            self.publish()

    def hold(self,reason):
        self.mark_hold(reason)
        with self.lock:
            if self.receiver:self.receiver.hold()

    def pause(self):
        self.worker_stop.set()
        self.mark_hold('EXPLICIT_RECONCILIATION_REQUIRED')
        client=self.client
        if client:client.close()
        worker=self.worker
        if worker and worker is not threading.current_thread():
            worker.join(timeout=DRAIN_TIMEOUT)
            if worker.is_alive():
                self.mark_hold('WORKER_DID_NOT_DRAIN')
                raise ValueError('Collector worker did not drain; HOLD')
        self.hold('EXPLICIT_RECONCILIATION_REQUIRED')

    def resume(self,producer_quiesced):
        self.pause()
        with self.lock:
            self.authorize()
            if producer_quiesced is not True:raise ValueError('Accountable producer quiescence required')
            try:
                receipt=self.receiver.reconcile_shared(producer_quiesced=True,now_ms=lambda:time.time_ns()//1000000,clock_uncertainty_ms=100)
                self.client=MQTTSubscriber(self.cfg['mqtt']);self.client.connect();self.mqtt_tls=self.client.tls
                self.worker_stop=threading.Event();self.worker_generation+=1;self.phase='COLLECTING';self.error=None
                self.worker=threading.Thread(target=self.collect,name='owned-mqtt-collection',daemon=False)
                self.worker.start();self.publish();return receipt
            except BaseException as exc:
                if self.client:self.client.close()
                self.hold(type(exc).__name__+': '+str(exc));raise

    def collect(self):
        try:
            while not self.worker_stop.is_set():
                self.authorize()
                message=self.client.poll()
                if message is None:continue
                topic,payload,retained,ident=message
                with self.lock:
                    if self.worker_stop.is_set():break
                    self.authorize()
                    if len(self.receiver.inspect()['intents'])>=self.cfg['maxMessages']:raise ValueError('Observation budget reached')
                    def fence(_):
                        self.authorize()
                        if self.worker_stop.is_set():raise ValueError('Collector stopped during delivery')
                    receipt=self.receiver.accept(topic,payload,now_ms=time.time_ns()//1000000,retained=retained,checkpoint=fence)
                    self.last_receipt=receipt;self.publish()
                    # Durable native readback precedes the MQTT acknowledgement.
                    self.client.acknowledge(ident)
        except BaseException as exc:
            if not self.worker_stop.is_set():self.hold(type(exc).__name__+': '+str(exc))
        finally:
            if self.client:self.client.close()
            if not self.worker_stop.is_set():self.hold(self.error or 'COLLECTOR_WORKER_ENDED')

    def close(self):
        # A failed drain retains both receiver and subscription ownership locks.
        self.pause()
        if self.receiver:self.receiver.close()
        if self.lease:self.lease.close()
        self.phase='STOPPED';self.publish()
