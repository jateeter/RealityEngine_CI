"""Observation-only BACnet and ChirpStack joins. No transport/authentication claims.

The caller supplies authenticated transports and explicit owner/session bindings.
Broker PUBACK is never native Source durability, actuation or independent readback.
"""
import base64
from copy import deepcopy
from datetime import datetime,timezone
import hashlib
import json
import math
import re
import time
from threading import Lock


def integer(value):
    if type(value) is not int or value < 0:raise ValueError('Nonnegative integer required')
    return value


class BacnetTelemetryWrapper:
    """Join a complete native SourceFleet snapshot to the existing telemetry codec.

    A partial publication enters HOLD. There is no retry, durable outbox or automatic
    restart adoption; those require the separate collector/reconciliation authority.
    """
    def __init__(self,manifest,projector,*,device_epochs):
        self.manifest=deepcopy(manifest);self.projector=projector;self.epochs=dict(device_epochs)
        if set(self.epochs)!={d['id'] for d in manifest['devices']} or any(not isinstance(v,str) or not v for v in self.epochs.values()):
            raise ValueError('Explicit epoch for every BACnet device required')
        self.phase='READY';self.last_receipt=None;self.lock=Lock()
    def publish(self,snapshot,publish_qos1,*,now_ms,now_monotonic):
        with self.lock:
            if self.phase!='READY':raise ValueError('Publisher HOLD; accountable reconciliation required')
            required={'sequence','collectorEpoch','receivedAtMs','completedMonotonic','readStartedMonotonic','values','normalizedValues','deviceObservations','quality','clockBasis','synthetic'}
            if set(snapshot)!=required or set(snapshot['deviceObservations'])!=set(self.epochs):raise ValueError('Complete observation-only SourceFleet batch required')
            now=integer(now_ms);stamps=[]
            if isinstance(now_monotonic,bool) or not isinstance(now_monotonic,(int,float)) or not math.isfinite(now_monotonic):raise ValueError('Local monotonic receipt clock required')
            for device in self.manifest['devices']:
                observed=snapshot['deviceObservations'][device['id']];sources={p['sourceId'] for p in device['points']}
                if (observed['collectorEpoch']!=self.epochs[device['id']] or observed['quality']!='GOOD_SYNTHETIC' or observed['synthetic'] is not True
                    or observed['clockBasis']!='COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME'
                    or set(observed['values'])!=sources or set(observed['normalizedValues'])!=sources):raise ValueError('BACnet device identity/quality/member mismatch')
                stamp=integer(observed['receivedAtMs']);integer(observed['sequence'])
                if not 0<=now-stamp<self.manifest['ttlMs']:raise ValueError('Expired/future BACnet member')
                started,completed=observed['readStartedMonotonic'],observed['completedMonotonic']
                if any(isinstance(t,bool) or not isinstance(t,(int,float)) or not math.isfinite(t) for t in (started,completed)):
                    raise ValueError('Bounded local read clocks required')
                if not 0<=started<=completed<=now_monotonic or now_monotonic-completed>=self.manifest['ttlMs']/1000 or completed-started>self.manifest['maxReadMs']/1000:
                    raise ValueError('BACnet read/receipt age exceeded')
                for source in sources:
                    if any(observed[field][source]!=snapshot[field][source] for field in ('values','normalizedValues')):raise ValueError('Fleet/member values differ')
                stamps.append(stamp)
            selected=deepcopy(snapshot)
            # Do not renew early members at fleet completion or broker delivery.
            selected['receivedAtMs']=min(stamps)
            messages=self.projector.project(selected,now_ms=now,retained=False)
            self.phase='PUBLISHING';delivered=[];started=time.monotonic();budget=(min(stamps)+self.manifest['ttlMs']-now)/1000
            try:
                for message in messages:
                    if time.monotonic()-started>=budget:raise ValueError('BACnet batch expired while publishing; HOLD')
                    receipt=publish_qos1(message['topic'],message['payload'])
                    if (not isinstance(receipt,dict) or receipt.get('topic')!=message['topic']
                        or type(receipt.get('packetId')) is not int or not 1<=receipt['packetId']<=65535
                        or type(receipt.get('reasonCode')) is not int or receipt['reasonCode'] not in (0,16)):
                        raise ValueError('Exact successful QoS1 broker receipt required')
                    delivered.append({'topic':message['topic'],'packetId':receipt['packetId'],'payloadSHA256':hashlib.sha256(json.dumps(message['payload'],sort_keys=True,separators=(',',':')).encode()).hexdigest()})
                if time.monotonic()-started>=budget:raise ValueError('BACnet batch expired before publication completed; HOLD')
                self.last_receipt={'kind':'BACNET_MQTT_OBSERVATION_BROKER_RECEIPTS_V1','sequence':snapshot['sequence'],
                    'expiresAtMs':min(stamps)+self.manifest['ttlMs'],'messages':delivered,'nativeDeliveryVerified':False,
                    'durabilityVerified':False,'actuationAuthorized':False,'domainAdmission':False}
                self.phase='READY';return deepcopy(self.last_receipt)
            except BaseException:
                self.phase='HOLD';self.last_receipt={'kind':'BACNET_MQTT_PARTIAL_OR_UNCERTAIN','sequence':snapshot['sequence'],
                    'confirmedBrokerReceipts':len(delivered),'automaticReplayAllowed':False};raise


class ChirpStackGatewaySession:
    """Bounded JSON gateway-backhaul + application-event correlation simulator.

    PHYPayload is opaque input from a separate device/MAC implementation. This
    class does not generate/validate LoRaWAN MIC, keys, OTAA or radio behavior.
    Its explicit test session is not a network-server enrollment credential.
    """
    def __init__(self,reader,*,gateway_id,region_prefix,frequency_hz,ttl_ms=5000):
        if not re.fullmatch('[0-9a-f]{16}',gateway_id) or gateway_id not in reader.gateways:raise ValueError('Bound gateway identity required')
        if not re.fullmatch('[a-z0-9_-]{1,32}',region_prefix):raise ValueError('Explicit gateway region topic required')
        if type(frequency_hz) is not int or not 100000000<=frequency_hz<=3000000000:raise ValueError('Explicit profile frequency required')
        if type(ttl_ms) is not int or not 1<=ttl_ms<=reader.ttl:raise ValueError('Cannot extend event TTL')
        self.reader=reader;self.gateway=gateway_id;self.region=region_prefix;self.frequency=frequency_hz;self.ttl=ttl_ms
        self.pending={};self.sequence=0;self.lock=Lock()
    def uplink(self,phy_payload,*,captured_at_ms):
        with self.lock:
            stamp=integer(captured_at_ms)
            if not isinstance(phy_payload,bytes) or not 12<=len(phy_payload)<=255:raise ValueError('Opaque bounded LoRaWAN PHYPayload required')
            if len(self.pending)>=32 or self.sequence>=2**32-1:raise ValueError('Pending gateway budget exhausted; explicit reconciliation required')
            self.sequence+=1;ident=self.sequence
            frame={'phyPayload':base64.b64encode(phy_payload).decode(),'txInfo':{'frequency':self.frequency,'modulation':{'lora':{'bandwidth':125000,'spreadingFactor':7,'codeRate':'CR_4_5'}}},
                'rxInfo':{'gatewayId':self.gateway,'uplinkId':ident,'nsTime':datetime.fromtimestamp(stamp/1000,timezone.utc).isoformat().replace('+00:00','Z'),
                          'rssi':-40,'snr':8.5,'context':base64.b64encode(ident.to_bytes(4,'big')).decode(),'crcStatus':'CRC_OK'}}
            self.pending[ident]={'capturedAtMs':stamp,'phySHA256':hashlib.sha256(phy_payload).hexdigest()}
            return {'topic':f'{self.region}/gateway/{self.gateway}/event/up','payload':frame,
                'synthetic':True,'lorawanMICVerified':False,'physicalRadioQualified':False,'actuationAuthorized':False}
    def application(self,topic,event,*,received_at_ms,retained):
        with self.lock:
            now=integer(received_at_ms)
            if not isinstance(event,dict):raise ValueError('Application event object required')
            rx=event.get('rxInfo')
            if not isinstance(rx,list) or len(rx)!=1 or not isinstance(rx[0],dict) or rx[0].get('gatewayId')!=self.gateway or type(rx[0].get('uplinkId')) is not int:
                raise ValueError('Exact selected gateway uplink correlation required')
            ident=rx[0]['uplinkId'];pending=self.pending.get(ident)
            if not pending or not 0<=now-pending['capturedAtMs']<self.ttl:raise ValueError('Unknown/replayed/expired gateway transaction')
            metrics=self.reader.accept(topic,event,received_at_ms=now,retained=retained,synthetic=True)
            for metric in metrics:
                # Backhaul/application arrival cannot extend the simulated capture TTL.
                metric.update(gatewayUplinkId=ident,gatewayCaptureAtMs=pending['capturedAtMs'],opaquePHY_SHA256=pending['phySHA256'],
                              expiresAtMs=min(metric['expiresAtMs'],pending['capturedAtMs']+self.ttl),
                              lorawanMICVerified=False,physicalRadioQualified=False)
            del self.pending[ident];return metrics
