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
from pathlib import Path
import socket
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

class Fixture(base.Fixture):
    def __init__(self,args):
        super().__init__(args.run_dir,args.machines,require_probe_image=False);self.args=args;self.native_report=None;self.transports=[]
    def base_container(self,name,identity=None):
        args=super().base_container(name,identity)
        if name==self.broker:
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1',0));self.requested_port=reservation.getsockname()[1]
            args+=['-p',f'127.0.0.1:{self.requested_port}:8883']
        return args
    def setup(self):
        super().setup()
        data=json.loads(self.command('bound-loopback-port',['docker','inspect',self.broker]).stdout)[0]['NetworkSettings']['Ports']['8883/tcp']
        if len(data)!=1 or data[0]['HostIp']!='127.0.0.1':raise ValueError('Only fixture loopback publication allowed')
        self.port=int(data[0]['HostPort']);self.peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert((self.directory/'identities/mqtt-broker/cert.pem').read_text())).hexdigest()
        self.gateway='0807060504030201';self.device='0102030405060708';self.application=str(uuid.uuid4())
        self.gateway_topic=f'eu868/gateway/{self.gateway}/event/up';self.app_topic=f'application/{self.application}/device/{self.device}/event/up'
        for role in ('gateway-sim','network-sim'):
            self.pki('issue',role,'--kind','client');self.identity(role)
        acl=self.directory/'config/acl';acl.write_text(acl.read_text()+f'user gateway-sim\ntopic write {self.gateway_topic}\nuser network-sim\ntopic write {self.app_topic}\nuser consumer\ntopic read {self.gateway_topic}\ntopic read {self.app_topic}\n')
        self.command('reload-owned-interop-acl',['docker','restart','--time','2',self.broker])
    def config(self,role,topics):
        root=self.directory/'identities'/role
        return {'url':f'mqtts://localhost:{self.port}','peerSHA256':self.peer,'clientId':'interop-'+uuid.uuid4().hex,
            'topics':topics,'keepAlive':10,'ca':str(root/'ca.crt'),'crl':str(root/'ca.crl'),'cert':str(root/'cert.pem'),'key':str(root/'key.pem')}
    def client(self,role,topics,producer=False):
        client=(MQTTPublisher if producer else MQTTSubscriber)(self.config(role,topics));self.transports.append(client);client.connect();return client
    def receive(self,client):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            message=client.poll()
            if message is not None:return message
        raise TimeoutError('Actual MQTT delivery absent')
    def native_flow(self,*,manifest,fleet,observe,**_):
        from mqtt_telemetry import TelemetryProjector,TelemetryReceiver
        if manifest!=self.projector_manifest():raise ValueError('Native manifest and pinned MQTT mapping differ')
        snapshot=observe();topics=[m['topic'] for m in self.messages]
        sender=self.client('producer',topics,True);receiver=self.client('consumer',topics)
        projected=TelemetryProjector(manifest,owner=self.ident,session='session-1',collector_epoch=fleet.epoch)
        validator=TelemetryReceiver(manifest,owner=self.ident,session='session-1',collector_epoch=fleet.epoch)
        wrapper=BacnetTelemetryWrapper(manifest,projected,device_epochs={k:v.epoch for k,v in fleet.bridges.items()});accepted=[]
        def publish(topic,payload):
            receipt=sender.publish_json(topic,payload)
            actual,wire,retained,ident=self.receive(receiver)
            if actual!=topic or wire!=payload:raise ValueError('MQTT changed native observation/topic')
            validator.accept(actual,wire,now_ms=time.time_ns()//1000000,retained=retained);receiver.acknowledge(ident);accepted.append(wire)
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
        sender.close();receiver.close()
    @staticmethod
    def refused(fn):
        try:fn()
        except (ValueError,ConnectionError,OSError):return True
        return False
    def gateway_flow(self):
        from chirpstack_uplink import SyntheticChirpStackUplink
        reader=SyntheticChirpStackUplink(application_id=self.application,dev_eui=self.device,dev_addr='00112233',gateway_ids=[self.gateway],session_epoch='fixture-session',meter_epoch='fixture-meter')
        session=ChirpStackGatewaySession(reader,gateway_id=self.gateway,region_prefix='eu868',frequency_hz=868100000)
        frame=session.uplink(b'opaque-phy-fixture-no-MIC-claim',captured_at_ms=time.time_ns()//1000000)
        sub=self.client('consumer',[self.gateway_topic,self.app_topic]);gateway=self.client('gateway-sim',[self.gateway_topic],True)
        gateway.publish_json(frame['topic'],frame['payload']);topic,body,retained,ident=self.receive(sub)
        self.check('GATEWAY_JSON_BACKHAUL_EXACT_WIRE',topic==self.gateway_topic and body==frame['payload'] and not retained);sub.acknowledge(ident)
        event={'deduplicationId':str(uuid.uuid4()),'time':datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),
            'deviceInfo':{'applicationId':self.application,'devEui':self.device},'devAddr':'00112233','fPort':10,'fCnt':1,
            'data':base64.b64encode(struct.pack('>BiI',1,8277,12345)).decode(),'rxInfo':[{'gatewayId':self.gateway,'uplinkId':1,'rssi':-40,'snr':8.5}], 'regionConfigId':'synthetic-only'}
        wrong=self.client('gateway-sim',[self.app_topic],True)
        self.check('GATEWAY_CANNOT_PUBLISH_APPLICATION_EVENTS',self.refused(lambda:wrong.publish_json(self.app_topic,event)))
        network=self.client('network-sim',[self.app_topic],True);network.publish_json(self.app_topic,event)
        topic,actual,retained,ident=self.receive(sub);metrics=session.application(topic,actual,received_at_ms=time.time_ns()//1000000,retained=retained);sub.acknowledge(ident)
        self.check('CORRELATED_APPLICATION_ENERGY_VALUES',[(m['value'],m['unit']) for m in metrics]==[('8.277','kW'),('12.345','kWh')])
        self.check('SIMULATED_CAPTURE_TTL_AND_SESSION_PROVENANCE',all(m['gatewayUplinkId']==1 and m['sessionEpoch']=='fixture-session' and m['expiresAtMs']==m['gatewayCaptureAtMs']+5000 for m in metrics))
        network.publish_json(self.app_topic,event);topic,actual,retained,ident=self.receive(sub)
        self.check('WIRE_APPLICATION_REPLAY_REFUSED',self.refused(lambda:session.application(topic,actual,received_at_ms=time.time_ns()//1000000,retained=retained)));sub.acknowledge(ident)
        (self.directory/'gateway-application-metrics.json').write_text(json.dumps(metrics,indent=2)+'\n')
        self.check('NO_NETWORK_SERVER_MIC_RADIO_OR_ACTUATION_CLAIM',all(m['lorawanMICVerified'] is False and m['physicalRadioQualified'] is False and m['controlAction']=='DENY' for m in metrics))
    def tests(self):
        self.native_report=assets.run(self.args.bacnet,self.args.build,self.directory/'native-assets',self.args.cpp,additional_flow=self.native_flow)
        self.gateway_flow()
        for role in ('intruder','revoked','wrong-ca'):
            self.check('MQTT_'+role.upper().replace('-','_')+'_DENIED',self.refused(lambda:self.client(role,[self.topic],True).publish_json(self.topic,{})))
        wrong=self.config('producer',[self.topic]);wrong['peerSHA256']='0'*64
        client=MQTTPublisher(wrong);self.transports.append(client)
        self.check('MQTT_WRONG_SERVER_PIN_REFUSED',self.refused(client.connect))
    def cleanup(self):
        for client in self.transports:client.close()
        super().cleanup()
    def save(self,error=None):
        super().save(error)
        value=json.loads((self.directory/'summary.json').read_text());value.update(kind='ACTUAL_BACNET_SC_MQTT_TEE_AND_SIMULATED_CHIRPSTACK_CORRELATION',
            nativeAssetReport=self.native_report,allEngineQualification=False,mqttToNativeSourceWriterQualified=False,
            chirpstackNetworkServerExecuted=False,lorawanJoinOrMICQualified=False,physicalRadioQualified=False,productionAuthorization=False,
            tlsProbeImageExecuted=False,nativeBuildReceiptSHA256=hashlib.sha256((self.args.build/'build-receipt.json').read_bytes()).hexdigest(),
            executedInteropSHA256=hashlib.sha256((CI/'scripts/lib/energy_mqtt_interop.py').read_bytes()).hexdigest(),
            executedMQTTClientSHA256=hashlib.sha256((CI/'scripts/lib/energy_mqtt_subscription.py').read_bytes()).hexdigest(),
            executedHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        (self.directory/'summary.json').write_text(json.dumps(value,indent=2)+'\n')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('run-dir','machines','bacnet','build','cpp'):p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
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
