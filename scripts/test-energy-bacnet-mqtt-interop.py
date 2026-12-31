#!/usr/bin/env python3
"""Actual native BACnet/SC observation tee over MQTT; simulated gateway correlation.

No production deployment, radio/MIC/OTAA, LoRaWAN network-server or new Source writer.
Only a cached exact broker, existing native binaries and private fixture state.
"""
import argparse
import base64
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import selectors
import ssl
import struct
import sys
import time
import uuid

CI=Path(__file__).resolve().parents[1];sys.path.insert(0,str(CI/'scripts/lib'))
from energy_mqtt_interop import BacnetTelemetryWrapper,ChirpStackGatewaySession
from energy_mqtt_subscription import MQTTSubscriber,MQTTPublisher
from re_tls_server import ensure_profile

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
base=load('interop_mqtt_wire',CI/'scripts/test-energy-mqtt-tls.py')
assets=load('interop_native_assets',CI/'scripts/test-bacnet-asset-models.py')

class WireWorker:
    def __init__(self,fixture,role,topics,*,wrong_pin=False):
        name=fixture.ident+'-wire-'+uuid.uuid4().hex[:8];fixture.resources.append(name)
        args=fixture.base_container(name)
        for source,target in [(CI/'scripts/lib','/work/lib'),(fixture.directory/'identities'/role,'/identity/sender'),(fixture.directory/'identities/consumer','/identity/receiver'),(fixture.directory.parent/'interop-tls-profile/openssl-transport.cnf','/work/openssl.cnf')]:
            args+=['--mount',f'type=bind,src={source},dst={target},readonly']
        args+=['-i','--rm','--no-healthcheck','--env','OPENSSL_CONF=/work/openssl.cnf','--entrypoint','python3',fixture.args.client_image,'-u','/work/lib/energy_mqtt_wire_worker.py']
        self.log=(fixture.directory/(name+'.log')).open('w');self.process=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,text=True)
        fixture.transports.append(self)
        def spec(label):
            root='/identity/'+label
            return {'url':'mqtts://mqtt-fixture:8883','peerSHA256':('0'*64 if wrong_pin and label=='sender' else fixture.peer),'clientId':'interop-'+uuid.uuid4().hex,'topics':topics,'keepAlive':10,
                    'ca':root+'/ca.crt','crl':root+'/ca.crl','cert':root+'/cert.pem','key':root+'/key.pem'}
        ready=self.request({'sender':spec('sender'),'receiver':spec('receiver')})
        if ready.get('ready') is not True:raise ValueError('Internal MQTT worker did not become ready')
        self.tls=ready;fixture.tls_proofs.append({'role':role,**ready})
    def request(self,value):
        self.process.stdin.write(json.dumps(value)+'\n');self.process.stdin.flush()
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout,selectors.EVENT_READ)
            if not selector.select(15):raise TimeoutError('Internal MQTT fixture worker deadline')
        line=self.process.stdout.readline()
        if not line:raise ValueError('Internal MQTT worker exited')
        result=json.loads(line)
        if result.get('error'):raise ValueError(result['error'])
        return result
    def exchange(self,topic,payload):return self.request({'op':'exchange','topic':topic,'payload':payload})
    def acknowledge(self,ident):
        if not self.request({'op':'ack','packetId':ident}).get('acknowledged'):raise ValueError('Fixture application ACK missing')
    def close(self):
        if self.process.stdin and not self.process.stdin.closed:self.process.stdin.close()
        try:self.process.wait(timeout=8)
        except subprocess.TimeoutExpired:self.process.terminate();self.process.wait(timeout=5)
        if self.process.stdout:self.process.stdout.close()
        self.log.close()


class Fixture(base.Fixture):
    def __init__(self,args):
        super().__init__(args.run_dir,args.machines,require_probe_image=False);self.args=args;self.native_report=None;self.transports=[];self.tls_proofs=[]
    def setup(self):
        super().setup()
        self.command('cached-internal-python-client',['docker','image','inspect',self.args.client_image])
        self.peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert((self.directory/'identities/mqtt-broker/cert.pem').read_text())).hexdigest()
        self.gateway='0807060504030201';self.device='0102030405060708';self.application=str(uuid.uuid4())
        self.gateway_topic=f'eu868/gateway/{self.gateway}/event/up';self.app_topic=f'application/{self.application}/device/{self.device}/event/up'
        for role in ('gateway-sim','network-sim'):
            self.pki('issue',role,'--kind','client');self.identity(role)
        acl=self.directory/'config/acl';acl.write_text(acl.read_text()+f'user gateway-sim\ntopic write {self.gateway_topic}\nuser network-sim\ntopic write {self.app_topic}\nuser consumer\ntopic read {self.gateway_topic}\ntopic read {self.app_topic}\n')
        self.command('reload-owned-interop-acl',['docker','restart','--time','2',self.broker])
    def native_flow(self,*,manifest,fleet,observe,**_):
        from mqtt_telemetry import TelemetryProjector,TelemetryReceiver
        if manifest!=self.projector_manifest():raise ValueError('Native manifest and pinned MQTT mapping differ')
        snapshot=observe();topics=[m['topic'] for m in self.messages]
        worker=WireWorker(self,'producer',topics)
        projected=TelemetryProjector(manifest,owner=self.ident,session='session-1',collector_epoch=fleet.epoch)
        validator=TelemetryReceiver(manifest,owner=self.ident,session='session-1',collector_epoch=fleet.epoch)
        wrapper=BacnetTelemetryWrapper(manifest,projected,device_epochs={k:v.epoch for k,v in fleet.bridges.items()});accepted=[]
        def publish(topic,payload):
            response=worker.exchange(topic,payload);receipt=response['receipt']
            actual,wire,retained,ident=(response[k] for k in ('topic','payload','retained','packetId'))
            if actual!=topic or wire!=payload:raise ValueError('MQTT changed native observation/topic')
            validator.accept(actual,wire,now_ms=time.time_ns()//1000000,retained=retained);worker.acknowledge(ident);accepted.append(wire)
            return receipt
        result=wrapper.publish(snapshot,publish,now_ms=time.time_ns()//1000000,now_monotonic=time.monotonic())
        self.check('ACTUAL_SC_TO_MQTT_ALL_49_POINTS',len(accepted)==49 and len(result['messages'])==49,{'modelKinds':16,'devices':len(manifest['devices'])})
        expected={p['sourceId']:p for d in manifest['devices'] for p in d['points']}
        self.check('WIRE_UNITS_VALUES_SCALE_AND_SOURCE_MAPPING',all(p['value']==snapshot['values'][p['sourceId']] and p['unit']==expected[p['sourceId']]['unit'] and p['normalizedValue']==snapshot['normalizedValues'][p['sourceId']] for p in accepted))
        earliest=min(d['receivedAtMs'] for d in snapshot['deviceObservations'].values())
        self.check('EARLIEST_MEMBER_TTL_NOT_RENEWED',all(p['receivedAtMs']==earliest and p['expiresAtMs']==earliest+manifest['ttlMs'] for p in accepted))
        self.check('ONE_SOURCE_WRITER_OBSERVATION_ONLY_TEE',result['nativeDeliveryVerified'] is False and result['actuationAuthorized'] is False and result['durabilityVerified'] is False)
        self.check('ACTUAL_MQTT_DUPLICATE_REFUSED',self.refused(lambda:validator.accept(topics[0],accepted[0],now_ms=time.time_ns()//1000000,retained=False)))
        (self.directory/'bacnet-mqtt-receipts.json').write_text(json.dumps(result,indent=2)+'\n')
        worker.close()
    @staticmethod
    def refused(fn):
        try:fn()
        except (ValueError,ConnectionError,OSError):return True
        return False
    def gateway_flow(self):
        from chirpstack_uplink import SyntheticChirpStackUplink
        reader=SyntheticChirpStackUplink(application_id=self.application,dev_eui=self.device,dev_addr='00112233',gateway_ids=[self.gateway],session_epoch='fixture-session',meter_epoch='fixture-meter')
        session=ChirpStackGatewaySession(reader,gateway_id=self.gateway,region_prefix='eu868',frequency_hz=868100000)
        gateway=WireWorker(self,'gateway-sim',[self.gateway_topic])
        wrong=WireWorker(self,'gateway-sim',[self.app_topic]);network=WireWorker(self,'network-sim',[self.app_topic])
        frame=session.uplink(b'opaque-phy-fixture-no-MIC-claim',captured_at_ms=time.time_ns()//1000000)
        received=gateway.exchange(frame['topic'],frame['payload']);topic,body,retained,ident=(received[k] for k in ('topic','payload','retained','packetId'))
        self.check('GATEWAY_JSON_BACKHAUL_EXACT_WIRE',topic==self.gateway_topic and body==frame['payload'] and not retained);gateway.acknowledge(ident)
        event={'deduplicationId':str(uuid.uuid4()),'time':datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),
            'deviceInfo':{'applicationId':self.application,'devEui':self.device},'devAddr':'00112233','fPort':10,'fCnt':1,
            'data':base64.b64encode(struct.pack('>BiI',1,8277,12345)).decode(),'rxInfo':[{'gatewayId':self.gateway,'uplinkId':1,'rssi':-40,'snr':8.5}], 'regionConfigId':'synthetic-only'}
        self.expect_refusal('GATEWAY_CANNOT_PUBLISH_APPLICATION_EVENTS',lambda:wrong.exchange(self.app_topic,event),('broker denied publication (reason 135)',))
        received=network.exchange(self.app_topic,event)
        topic,actual,retained,ident=(received[k] for k in ('topic','payload','retained','packetId'));metrics=session.application(topic,actual,received_at_ms=time.time_ns()//1000000,retained=retained);network.acknowledge(ident)
        self.check('CORRELATED_APPLICATION_ENERGY_VALUES',[(m['value'],m['unit']) for m in metrics]==[('8.277','kW'),('12.345','kWh')])
        self.check('SIMULATED_CAPTURE_TTL_AND_SESSION_PROVENANCE',all(m['gatewayUplinkId']==1 and m['sessionEpoch']=='fixture-session' and m['expiresAtMs']==m['gatewayCaptureAtMs']+5000 for m in metrics))
        received=network.exchange(self.app_topic,event);topic,actual,retained,ident=(received[k] for k in ('topic','payload','retained','packetId'))
        self.check('WIRE_APPLICATION_REPLAY_REFUSED',self.refused(lambda:session.application(topic,actual,received_at_ms=time.time_ns()//1000000,retained=retained)));network.acknowledge(ident)
        (self.directory/'gateway-application-metrics.json').write_text(json.dumps(metrics,indent=2)+'\n')
        self.check('NO_NETWORK_SERVER_MIC_RADIO_OR_ACTUATION_CLAIM',all(m['lorawanMICVerified'] is False and m['physicalRadioQualified'] is False and m['controlAction']=='DENY' for m in metrics))
    def expect_refusal(self,name,operation,markers):
        try:operation()
        except (ValueError,ConnectionError,OSError) as exc:
            reason=str(exc)
            if not any(marker in reason.lower() for marker in markers):raise AssertionError(name+' failed for an unrelated reason: '+reason) from exc
            self.check(name,True,{'observedRefusal':reason[:240]});return
        raise AssertionError(name+' was not refused')
    def tests(self):
        self.native_report=assets.run(self.args.bacnet,self.args.build,self.directory/'native-assets',self.args.cpp,additional_flow=self.native_flow)
        self.gateway_flow()
        for role,markers in [('intruder',('broker denied publication (reason 135)',)),('revoked',('certificate revoked','certificate_revoked')),('wrong-ca',('unknown ca','unknown_ca'))]:
            self.expect_refusal('MQTT_'+role.upper().replace('-','_')+'_DENIED',lambda role=role:WireWorker(self,role,[self.topic]).exchange(self.topic,{}),markers)
        self.expect_refusal('MQTT_WRONG_SERVER_PIN_REFUSED',lambda:WireWorker(self,'producer',[self.topic],wrong_pin=True),('mqtt peer leaf differs',))
    def cleanup(self):
        for client in self.transports:client.close()
        super().cleanup()
    def save(self,error=None):
        super().save(error)
        value=json.loads((self.directory/'summary.json').read_text());value.update(kind='ACTUAL_BACNET_SC_MQTT_TEE_AND_SIMULATED_CHIRPSTACK_CORRELATION',
            nativeAssetReport=self.native_report,allEngineQualification=False,mqttToNativeSourceWriterQualified=False,
            chirpstackNetworkServerExecuted=False,lorawanJoinOrMICQualified=False,physicalRadioQualified=False,productionAuthorization=False,
            mqttTLSProofs=self.tls_proofs,tlsProbeImageExecuted=False,internalClientImage=self.args.client_image,nativeBuildReceiptSHA256=hashlib.sha256((self.args.build/'build-receipt.json').read_bytes()).hexdigest(),
            executedInteropSHA256=hashlib.sha256((CI/'scripts/lib/energy_mqtt_interop.py').read_bytes()).hexdigest(),
            executedMQTTClientSHA256=hashlib.sha256((CI/'scripts/lib/energy_mqtt_subscription.py').read_bytes()).hexdigest(),
            executedHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        (self.directory/'summary.json').write_text(json.dumps(value,indent=2)+'\n')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('run-dir','machines','bacnet','build','cpp'):p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--client-image',required=True,help='Explicit approved cached Python image by digest; never pulled')
    a=p.parse_args()
    if not re.fullmatch(r'(?:[A-Za-z0-9_.:/-]+@)?sha256:[0-9a-f]{64}',a.client_image):p.error('Exact cached client image digest required')
    for field in ('run_dir','machines','bacnet','build','cpp'):setattr(a,field,getattr(a,field).resolve())
    if a.run_dir.exists() or os.environ.get('RE_FREE_PORTS')!='true':p.error('New task directory and RE_FREE_PORTS=true required')
    profile=a.run_dir.parent/'interop-tls-profile';profile.mkdir(mode=0o700,exist_ok=True)
    os.environ['RE_TLS_SERVER_CONF_DIR']=str(profile);ensure_profile(__file__,str(profile/'cert.pem'))
    fixture=Fixture(a);error=None
    try:fixture.setup();fixture.tests()
    except Exception as exc:error=type(exc).__name__+': '+str(exc);raise
    finally:
        try:fixture.cleanup()
        finally:fixture.save(error)

if __name__=='__main__':main()
