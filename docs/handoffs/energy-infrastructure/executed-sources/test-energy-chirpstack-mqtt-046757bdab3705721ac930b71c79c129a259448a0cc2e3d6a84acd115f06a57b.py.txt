#!/usr/bin/env python3
"""Synthetic ChirpStack application events over the approved MQTT TLS fixture.

Does not start ChirpStack, process LoRaWAN keys/MIC, use a radio or write Sources.
"""
import argparse
import base64
import copy
from datetime import datetime, timezone, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import time
import uuid

BASE_PATH=Path(__file__).with_name('test-energy-mqtt-tls.py')
spec=importlib.util.spec_from_file_location('owned_mqtt_fixture',BASE_PATH)
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)


class Fixture(base.Fixture):
    def save(self,error=None):
        super().save(error)
        p=self.directory/'summary.json';value=json.loads(p.read_text())
        value.update(kind='SYNTHETIC_CHIRPSTACK_APPLICATION_EVENTS_OVER_MQTT_TLS_NOT_RADIO_QUALIFICATION',
                     baseHarnessSHA256=value['sourceSHA256'],sourceSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                     chirpstackParserSHA256=hashlib.sha256((self.machines/'scripts/energy_v004/chirpstack_uplink.py').read_bytes()).hexdigest(),
                     liveChirpStackServerQualified=False,lorawanJoinOrMicQualified=False)
        p.write_text(json.dumps(value,indent=2)+'\n')

    def setup(self):
        super().setup()
        # Only this fixture's existing ACL is extended; no wildcard/downlink grant.
        self.application=str(uuid.uuid4());self.device='0102030405060708';self.gateway='0807060504030201'
        self.topic=f'application/{self.application}/device/{self.device}/event/up'
        p=self.directory/'config/acl'
        p.write_text(p.read_text()+f'user producer\ntopic write {self.topic}\nuser consumer\ntopic read {self.topic}\n')
        self.command('load-owned-uplink-acl',['docker','restart','--time','2',self.broker])
        sys.path.insert(0,str(self.machines/'scripts/energy_v004'))
        from chirpstack_uplink import SyntheticChirpStackUplink
        self.reader=SyntheticChirpStackUplink(application_id=self.application,dev_eui=self.device,dev_addr='00112233',
                                            gateway_ids=[self.gateway],session_epoch='sim-session',meter_epoch='sim-meter')

    def event(self,counter=2):
        return {'deduplicationId':str(uuid.uuid4()),'time':datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),
                'deviceInfo':{'applicationId':self.application,'devEui':self.device},'devAddr':'00112233','fPort':10,'fCnt':counter,
                'data':base64.b64encode(struct.pack('>BiI',1,8277,12345)).decode(),
                'rxInfo':[{'gatewayId':self.gateway,'rssi':-40,'snr':8.5}],'regionConfigId':'synthetic-only'}

    def accept(self,row,retained):
        return self.reader.accept(self.topic,row,received_at_ms=int(time.time()*1000),retained=retained,synthetic=True)

    def tests(self):
        initial=self.event(1)
        rows=self.exchange('chirp-positive',initial,repeat=2)
        metrics=self.accept(*rows[0])
        self.check('EXACT_CHIRPSTACK_ENVELOPE_DELIVERED',rows[0][0]==initial)
        self.check('INDEPENDENT_ENERGY_DECODE',[(m['value'],m['unit']) for m in metrics]==[('8.277','kW'),('12.345','kWh')])
        self.check('DEVICE_GATEWAY_CLOCK_PROVENANCE_PRESERVED',metrics[0]['rxInfo']==initial['rxInfo'] and metrics[0]['originalEventTime']==initial['time'])
        try:self.accept(*rows[1])
        except ValueError: refused=True
        else:refused=False
        self.check('ACTUAL_CHIRPSTACK_DUPLICATE_REFUSED',refused)
        for name in ('counter-reset','wrong-device','wrong-gateway','encrypted-context','expired'):
            event=self.event()
            if name=='counter-reset':event['fCnt']=0
            elif name=='wrong-device':event['deviceInfo']['devEui']='ffffffffffffffff'
            elif name=='wrong-gateway':event['rxInfo'][0]['gatewayId']='ffffffffffffffff'
            elif name=='encrypted-context':event['joinServerContext']={'sessionKeyId':'opaque-unselected'}
            else:event['time']=(datetime.now(timezone.utc)-timedelta(seconds=6)).isoformat().replace('+00:00','Z')
            row,flag=self.exchange('chirp-'+name,event)[0]
            try:self.accept(row,flag)
            except ValueError:refused=True
            else:refused=False
            self.check('CHIRPSTACK_'+name.upper()+'_REFUSED',refused)
        row,flag=self.exchange('chirp-retained',self.event(),retain=True,prepublish=True)[0]
        try:self.accept(row,flag)
        except ValueError:refused=True
        else:refused=False
        self.check('RETAINED_UPLINK_REFUSED',flag is True and refused)
        self.command('clear-owned-uplink-retained',self.client('producer','mosquitto_pub',['-t',self.topic,'-n','-r','-q','1'],'clear-uplink-retained'))
        result=self.command('uplink-retained-absence',self.client('consumer','mosquitto_sub',['-t',self.topic,'-C','1','-W','2'],'uplink-retained-absence'),check=False)
        self.check('OWNED_UPLINK_RETAINED_ABSENCE',result.returncode==27 and not result.stdout.strip() and 'Timed out' in result.stderr)
        topic=self.topic.replace('/event/up','/command/down')
        result=self.command('downlink-denied',self.client('producer','mosquitto_pub',['-t',topic,'-m','{}','-q','1'],'downlink-denied'),check=False)
        logs=base.run(['docker','logs',self.broker],check=False).stdout
        self.check('DOWNLINK_BROKER_AUTHORITY_REFUSED','authoriz' in result.stderr.lower() and
                   'Denied PUBLISH from downlink-denied ' in logs and 'Sending PUBACK to downlink-denied (m1, rc135)' in logs)
        self.check('REFUSALS_KEEP_SESSION_COUNTER',self.reader.last_counter==1)
        row,flag=self.exchange('chirp-fresh',self.event())[0]
        metrics=self.accept(row,flag)
        self.check('FRESH_UPLINK_AFTER_REFUSALS',self.reader.last_counter==2 and all(m['controlAction']=='DENY' and 'sourceId' not in m for m in metrics))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',required=True,type=Path);parser.add_argument('--machines',required=True,type=Path)
    args=parser.parse_args()
    if args.run_dir.is_symlink() or (args.run_dir.exists() and (not args.run_dir.is_dir() or any(args.run_dir.iterdir()))):
        parser.error('Fresh empty run directory required')
    fixture=Fixture(args.run_dir,args.machines);error=None
    try:fixture.setup();fixture.tests()
    except Exception as exc:error=f'{type(exc).__name__}: {exc}'
    finally:
        try:fixture.cleanup()
        except Exception as exc:error=(error+'; ' if error else '')+'cleanup: '+str(exc)
        fixture.save(error)
    print(json.dumps({'result':'FAIL' if error else 'PASS','checks':len(fixture.results),'error':error,'runDirectory':str(args.run_dir)}))
    return 1 if error else 0


if __name__=='__main__':raise SystemExit(main())
