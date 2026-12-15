"""Managed synthetic BACnet provider: owned processes, durable model, Sources.

Business control is separate from transport. The injected control endpoint may
serve the existing scripted MCP fixture; it does not bind live specialists.
"""
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid
from bacnet_topology import NativeTopology,atomic,private_json


class _ObservedFleet:
    """Reserve a bounded proposal window without freezing the physical model."""
    def __init__(self,fleet):self.fleet=fleet;self.lock=fleet.lock;self.pause_until=0
    @property
    def epoch(self):return self.fleet.epoch
    @property
    def latest(self):return self.fleet.latest
    def collect(self):
        with self.lock:
            result=self.fleet.collect();self.pause_until=time.monotonic()+1.0;return result
    def fresh(self):return self.fleet.fresh()
    def background(self):
        with self.lock:
            if time.monotonic()<self.pause_until:return None
            return self.fleet.collect()
    def invalidate(self):return self.fleet.invalidate()


class ProviderService:
    def __init__(self,manifest,build,directory,openssl,pe,peer_sha256,intent_factory,
                 *,create=False,expected_owner=None,control_profile=None):
        from durable_plant import DurablePlant,private_file
        from provisioning import validate_manifest,manifest_sha256,SourceFleet,device_rows
        from source_enrollment import SourceEnrollment
        from readback_recovery import RecoveryJournal,RecoverableControl
        from bacnet_source_client import rpm_reader
        if control_profile not in (None,'PER_ASSET_NOMINAL_V1'):raise ValueError('Unknown explicit BACnet control profile')
        self.policy=None
        if control_profile is not None:
            from capability_policy import CapabilityPolicy
            self.policy=CapabilityPolicy(manifest)
        self.manifest=validate_manifest(manifest);self.root=Path(directory).absolute()
        if create:self.root.mkdir(mode=0o700,parents=False,exist_ok=False)
        self.native=None;self.fleet=None;self.threads=[];self.server=None;self.errors=[]
        self.cleanup_result=None;self.cleanup_attempted=False
        self.lock=threading.RLock();self.stop_event=threading.Event();self.device_rows=device_rows
        self.rpm_reader=rpm_reader;self.pe=pe;self.model=None
        try:
            self.native=NativeTopology(self.manifest,build,self.root/'native',openssl,create=create,expected_owner=expected_owner)
            self.owner=self.native.identity['ownerId']
            config={'ownerId':self.owner,'manifestSHA256':manifest_sha256(self.manifest),
                    'pePeerSHA256':pe.expected_peer_sha256,'controlPeerSHA256':peer_sha256}
            if self.policy is not None:config['controlPolicySHA256']=self.policy.sha256
            if create:
                for name in ('authority','actuator'):atomic(self.root/(name+'.key'),os.urandom(32))
                for name in ('authority','actuator'):config[name+'KeySHA256']=hashlib.sha256((self.root/(name+'.key')).read_bytes()).hexdigest()
                atomic(self.root/'provider-identity.json',json.dumps(config,sort_keys=True).encode())
            stored=private_json(self.root/'provider-identity.json')
            if stored.get('controlPolicySHA256')!=config.get('controlPolicySHA256'):raise ValueError('Existing control profile differs; no automatic authority migration')
            for key,value in config.items():
                if stored.get(key)!=value:raise ValueError('Provider owner/PE/control binding differs')
            keys=[]
            for name in ('authority','actuator'):
                path=self.root/(name+'.key');private_file(path);value=path.read_bytes()
                if len(value)!=32 or hashlib.sha256(value).hexdigest()!=stored[name+'KeySHA256']:
                    raise ValueError('Provider authority/actuator key missing or changed')
                keys.append(value)
            self.model=DurablePlant(self.root/'model',self.manifest,self.owner,create=create)
            self.journal=RecoveryJournal(self.model,intent_factory,create=create)
            self.enrollment=SourceEnrollment(self.model,pe.expected_peer_sha256,create=create)
            self.files={d['id']:self.native.root/(d['id']+'.csv') for d in self.manifest['devices']}
            self.publish()
            self.native.start(self.files)
            readers={d['id']:self._reader() for d in self.manifest['devices']}
            self.fleet=SourceFleet(self.manifest,readers,pe,self.enrollment);self.fleet.provision()
            self.bridge=_ObservedFleet(self.fleet)
            prefix=self.manifest['runId']+'.'
            self.control=RecoverableControl(self.bridge,self.model,self.lock,self.publish,self.journal,
                                            keys[0],keys[1],peer_sha256,
                                            prefix+'battery.active_power_kw',prefix+'pcc.net_import_kw',
                                            **({'policy':self.policy} if self.policy is not None else {}))
            self.ready=False
            ticker=threading.Thread(target=self._tick,daemon=True)
            self.threads.append(ticker);ticker.start()
            deadline=time.monotonic()+30
            while True:
                try:self.fleet.collect();self.ready=True;break
                except (ValueError,TimeoutError):
                    self.native.check()
                    if time.monotonic()>=deadline:raise
                    time.sleep(.1)
        except BaseException:
            self.close();raise

    def _reader(self):
        native=self.rpm_reader(self.native.build/'bacrpm',self.native.environment('source-observer'),self.native.root)
        def read(device,points):
            values={}
            for offset in range(0,len(points),4):values.update(native(device,points[offset:offset+4]))
            return values
        return read

    def publish(self):
        with self.lock:
            snapshot=self.model.step(self.manifest['stepMs'])
            for device in self.manifest['devices']:
                atomic(self.files[device['id']],self.device_rows(self.manifest,device,snapshot).encode())
            return snapshot

    def _tick(self):
        while not self.stop_event.wait(self.manifest['stepMs']/1000):
            try:self.publish()
            except Exception:
                self.errors.append('MODEL_PUBLISH_FAILED');self.stop_event.set();return

    def _collect(self):
        while not self.stop_event.is_set():
            try:
                self.native.check()
                result=self.bridge.background()
                if result is not None:self.ready=True
            except Exception:
                self.ready=False
                with suppress(Exception):self.bridge.invalidate()
                # Only a native lifecycle fault permits replacement of owned
                # contexts. PE/data failures require owner investigation.
                try:self.native.check()
                except ValueError:
                    try:
                        with self.bridge.lock,self.lock:
                            self.native.restart_for_crl(self.files)
                            for bridge in self.fleet.bridges.values():bridge.reader=self._reader()
                            self.fleet.epoch=str(uuid.uuid4());self.fleet.sequence=0
                            self.control.boot=time.monotonic();self.control.sessions.clear()
                        self.errors.append('NATIVE_CONTEXTS_REPLACED_REQUIRE_FRESH_READ')
                    except Exception:
                        self.errors.append('NATIVE_RECOVERY_REQUIRES_OWNER');self.stop_event.set();return
                else:
                    self.errors.append('SOURCE_COLLECTION_REQUIRES_OWNER');self.stop_event.set();return
            self.stop_event.wait(.1)

    def start(self,server_factory,context,peer_sha256):
        self.server=server_factory(self.control,context,peer_sha256)
        workers=[threading.Thread(target=self._collect,daemon=True),
                 threading.Thread(target=self.server.serve_forever,daemon=True)]
        self.threads.extend(workers)
        for thread in workers:thread.start()
        return {'ownerId':self.owner,'mcpUrl':'https://127.0.0.1:'+str(self.server.server_port)+'/mcp'}

    def status(self):
        with self.lock:
            return self._status()

    def _status(self):
        return {'ownerId':self.owner,'ready':bool(getattr(self,'ready',False)) and not self.stop_event.is_set(),
                'errors':list(self.errors),'modelStateRevision':self.model.observe()['stateRevision'] if self.model else None,
                'controlIntents':self.journal.rows() if hasattr(self,'journal') else [],
                'sourceCleanup':self.cleanup_result,
                'domainAdmission':False,'syntheticOnly':True}

    def close(self):
        self.stop_event.set()
        if self.server:
            self.server.shutdown();self.server.server_close();self.server=None
        for thread in self.threads:
            if thread is not threading.current_thread():thread.join(timeout=30)
        if self.fleet and not self.cleanup_attempted:
            self.cleanup_attempted=True
            try:
                from scoped_source_cleanup import cleanup_bacnet_fleet
                result=cleanup_bacnet_fleet(self.fleet,self.enrollment,self.pe,
                    self.pe.expected_peer_sha256,self.stop_event,self.threads)
                atomic(self.root/'source-cleanup-receipt.json',
                       json.dumps(result,sort_keys=True).encode())
                self.cleanup_result=result
            except Exception:self.errors.append('OWNED_SOURCE_RETIREMENT_UNCONFIRMED')
        if self.native:self.native.close();self.native=None
