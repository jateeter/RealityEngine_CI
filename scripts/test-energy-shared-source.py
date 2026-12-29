#!/usr/bin/env python3
"""V0.0.4 shared-PE native retirement qualification; no global reset or fake ingress.

Foreign owners are separate authenticated fixture clients. This is a synthetic,
same-host Source API integration, not a production ownership/actuation certificate.
"""
import argparse
from collections import Counter
import copy
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import shutil
import ssl
import sys
import time
import threading
import traceback
import uuid

CI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CI/'scripts/lib'))
spec = importlib.util.spec_from_file_location('exclusive_native_lane', CI/'scripts/test-energy-native-source.py')
native_lane = importlib.util.module_from_spec(spec); spec.loader.exec_module(native_lane)
from bacnet_source_client import PEClient
from energy_mqtt_receiver import DurableReceiver, STATIC
from numeric_agreement import MachineRegistry, judge
from tls_front import upstream_context
from voting_set import VOTING_RUNTIMES as VOTERS
import re_pki
write, sha, free_port = native_lane.write, native_lane.sha, native_lane.free_port

EXPECTED_CASES = (
 'WHOLE_VALUE_HTTP_SNAPSHOT', 'INVALID_NUMERIC_SNAPSHOT_REFUSED', 'EMPTY_FOREIGN_REGION_ALLOWED',
 'EMPTY_ORIGIN_REFUSED', 'RESTART_BETWEEN_READBACKS_HOLD',
 'NATIVE_TLS13_MTLS_HEALTH', 'PINNED_PARTICIPANT_IDENTITIES', 'EXACT_FIXTURE_MACHINE_MEMBERSHIP',
 'SHARED_POLICY_NO_GLOBAL_RESET', 'FRESH_OWNED_AND_FOREIGN_COMMITTED',
 'CURRENT_OSRE_OWNER_REFUSED', 'LIVE_NATIVE_LEASE_REFUSED', 'RECEIVER_REOPEN_HOLD',
 'LIVE_RECONCILIATION_NO_FOREIGN_MUTATION', 'SCOPED_RETIREMENT_PRESERVES_FOREIGN_AND_HISTORY',
 'RETIRED_CELLS_ZERO_IN_COMMITTED_RE', 'CACHED_FOREIGN_CELL_AND_CURSOR_CONTINUE',
 'OLD_SEQUENCE_REFUSED', 'FRESH_OWNED_OBSERVATION_AFTER_RETIREMENT',
 'AMBIGUOUS_NATIVE_WRITE_PENDING', 'PARTIAL_RETIREMENT_LOST_REPLY_HOLD',
 'OVERLAPPING_FOREIGN_SOURCE_REFUSED', 'SENSOR_ALIAS_REFUSED', 'STALE_COMPARE_REFUSED',
 'QUARANTINE_WITHOUT_SENSOR_REPLAY', 'FOREIGN_PRODUCER_ADVANCES_DURING_RECONCILIATION',
 'POST_RECOVERY_RE_COMMITTED', 'PE_RESTART_IDENTITY_PRESERVED',
 'MISSING_ORIGINAL_SOURCE_HOLD_NO_ADOPTION', 'FOREIGN_OWNER_RECOVERS_INDEPENDENTLY',
 'OLD_SCOPE_CANNOT_RESET_FOREIGN_RECOVERY', 'EXPLICIT_SUCCESSOR_REJECTS_OLD_SCOPE',
 'SUCCESSOR_AND_FOREIGN_RE_COMMITTED',
)

def qualification_complete(results):
    return (Counter((r.get('runtime'),r.get('case')) for r in results) ==
            Counter((runtime,case) for runtime in VOTERS for case in EXPECTED_CASES)
            and all(r.get('result') == 'PASS' for r in results))

def push_matches_oracle(vector, out, owned, foreign_value):
    return (vector.get(0,0)==owned and vector.get(50,0)==foreign_value
            and out.get(63,0)==(1 if owned==.5 else 0))

class SharedLane(native_lane.Lane):
    def accept_observation(self, receiver, item, checkpoint=lambda _: None):
        """Direct fixture boundary; wire qualifiers override before native delivery."""
        return receiver.accept(item['topic'], item['payload'], now_ms=time.time_ns()//1000000,
                               retained=False, checkpoint=checkpoint)

    def provenance(self):
        super().provenance()
        self.source_provenance['sharedHarness'] = {'scriptSHA256':sha(Path(__file__)),
            'receiverSHA256':sha(CI/'scripts/lib/energy_mqtt_receiver.py')}
        write(self.root/'source-provenance.json',self.source_provenance)

    def pair(self, runtime):
        self.runtime = runtime
        repo = getattr(self.args, runtime)
        directory = self.root/runtime; directory.mkdir()
        ident = str(uuid.uuid4())
        re_pki.issue(runtime, 'both', ['localhost'], ['127.0.0.1'], ident)
        material = self.material(runtime)
        pem = Path(material['cert']).read_text()
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
        tls_env = {'RE_TLS_'+k.upper(): str(v) for k, v in material.items()}
        # Inherit no shared runtime endpoints, credentials or persistence paths.
        env = {k: v for k, v in os.environ.items() if k in
               ('PATH', 'HOME', 'TMPDIR', 'LANG', 'OPENSSL_CONF', 'RE_TLS_SERVER_CONF')}
        env.update(tls_env)
        env.update(RE_FREE_PORTS='true', HOST='127.0.0.1', RE_BIND_HOST='127.0.0.1',
            VECTOR_DIMENSION='64', MACHINES_DIR=str(self.corpus),
            LOCAL_AI_MACHINES_DIR=str(self.empty), LOCAL_AI_API_URL='https://127.0.0.1:1',
            LOCAL_AI_BOOTSTRAP='false', PE_SOURCE_BOOTSTRAP='none', MQTT_BROKER_HOST='',
            RE_LOAD_MACHINES='1', HTTP_WORKERS='2', RE_ISRE_CAPTURE='0',
            INSTANCE_CLOCK_DIR=str(directory/'clocks'), INSTANCE_KLINE_DIR=str(directory/'klines'),
            INSTANCE_ISRE_DIR=str(directory/'isre'), INSTANCE_ID=f'energy-{runtime}',
            DATA_PATH=str(directory/'pe-data'), FRESH_START='false',
            RE_PKI_DIR=str(self.root/'pki'))
        re_port, pe_port = free_port(), free_port()
        native_re, native_pe = (free_port(), free_port()) if runtime == 'go' else (re_port, pe_port)
        re_url, pe_url = f'https://127.0.0.1:{re_port}', f'https://127.0.0.1:{pe_port}'
        if runtime == 'go':
            egress = free_port()
            self.start([sys.executable, CI/'scripts/lib/tls_front.py', '--egress', '--listen', f'127.0.0.1:{egress}'], env, directory, 'egress')
            env['RE_TLS_EGRESS'] = f'127.0.0.1:{egress}'
            for role, public, native in [('re', re_port, native_re), ('pe', pe_port, native_pe)]:
                self.start([sys.executable, CI/'scripts/lib/tls_front.py', '--listen', f'127.0.0.1:{public}',
                            '--upstream', f'127.0.0.1:{native}'], env, directory, role+'-front')
        re_env = dict(env, INSTANCE_UUID=ident, REALITY_ENGINE_PORT=str(native_re), PORT=str(native_re))
        pe_ident = str(uuid.uuid4())
        pe_env = dict(env, PE_INSTANCE_UUID=pe_ident, PERCEPTION_ENGINE_PORT=str(native_pe), PORT=str(native_pe),
                      REALITY_ENGINE_URL=re_url, RE_URL=re_url)
        commands = {role: self.command(runtime, role, repo, port, re_url)
                    for role, port in [('re', native_re), ('pe', native_pe)]}
        re_process = self.start(commands['re'], re_env, directory, 're')
        re = PEClient(re_url, self.context, pin)
        self.healthy(re, re_process)
        pe_process = self.start(commands['pe'], pe_env, directory, 'pe')
        pe = PEClient(pe_url, self.context, pin)
        self.healthy(pe, pe_process)
        instance = {'id': f'energy-{runtime}', 'runtime': runtime, 're_url': re_url, 'pe_url': pe_url,
                    'rePID': re_process.pid, 'pePID': pe_process.pid,
                    'reUUID': ident, 'peUUID': pe_ident, 'peerSHA256': pin}
        write(directory/'instance-registry.json', {'instances': [instance], 'scope': 'V0.0.4_TEST_ONLY'})
        # Resolve endpoints back through the task-owned instance registry.
        instance = json.loads((directory/'instance-registry.json').read_text())['instances'][0]
        pe = PEClient(instance['pe_url'], self.context, instance['peerSHA256'])
        re = PEClient(instance['re_url'], self.context, instance['peerSHA256'])
        pe('GET', '/api/health')
        re('GET', '/api/health')
        self.record('NATIVE_TLS13_MTLS_HEALTH', pe.tls['version'] == 'TLSv1.3' and re.tls['version'] == 'TLSv1.3', peTLS=pe.tls, reTLS=re.tls)
        re_clock, pe_clock = re('GET', '/api/engine/clock'), pe('GET', '/api/clock')
        self.record('PINNED_PARTICIPANT_IDENTITIES', re_clock['instance'] == ident
                    and pe_clock['instance'] == pe_ident and ident != pe_ident)
        enrolled = re('GET', '/api/machines')['machines']
        self.record('EXACT_FIXTURE_MACHINE_MEMBERSHIP', len(enrolled) == 1 and enrolled[0]['name'] == 'EI Native TTL Fixture')
        foreign_role = 'foreign-producer-'+runtime
        re_pki.issue(foreign_role, 'both', ['localhost'], ['127.0.0.1'], None)
        foreign = PEClient(pe_url, upstream_context(self.material(foreign_role)), pin)
        def make_foreign(epoch='one', value=.75):
            for ident, offset, kind in [('foreign.live',50,'sensor'),('foreign.cached',55,'sensor'),('foreign.cursor',51,'test')]:
                cfg={'id':ident,'name':ident+':'+epoch,'type':kind,'origin':'mqtt',
                     'region':{'offset':offset,'length':1},'active':False}
                if kind == 'sensor':cfg.update(sensorId=ident,ttlMs=600000)
                else:cfg.update(inputs=[[.125],[.25],[.375]],loop=True,active=True)
                foreign('POST','/api/sources',cfg)
            foreign('POST','/api/sensors/foreign.live',{'values':[value]})
            foreign('POST','/api/sensors/foreign.cached',{'values':[.375]})

        receiver_path=directory/'receiver'
        def open_receiver(create=False, successor=False):
            return DurableReceiver(directory/'successor' if successor else receiver_path,
                self.manifest,self.validator,pe,owner='shared-energy',
                session=runtime+('-new' if successor else ''),collector_epoch='epoch-2' if successor else 'epoch-1',
                expected_peer_sha256=pin,create=create,reconciliation_policy='native-shared-source-retirement')
        def reconcile(receiver, checkpoint=lambda _:None):
            return receiver.reconcile_shared(producer_quiesced=True,
                now_ms=lambda:time.time_ns()//1000000,clock_uncertainty_ms=100,checkpoint=checkpoint)
        projectors={}
        def row(sequence,successor=False):
            if successor not in projectors:
                projectors[successor]=self.projector(self.manifest,owner='shared-energy',
                    session=runtime+('-new' if successor else ''),collector_epoch='epoch-2' if successor else 'epoch-1')
            projector=projectors[successor];stamp=time.time_ns()//1000000
            snapshot={'sequence':sequence,'receivedAtMs':stamp,'collectorEpoch':projector.epoch,
                'clockBasis':'COLLECTOR_RECEIPT_NOT_DEVICE_EVENT_TIME','quality':'GOOD_SYNTHETIC','synthetic':True,
                'values':{p['sourceId']:'0' for p in projector.points},
                'normalizedValues':{p['sourceId']:p['bias'] for p in projector.points}}
            return projector.project(snapshot,now_ms=stamp)[0]
        def accept(receiver,item,checkpoint=lambda _:None):
            return self.accept_observation(receiver,item,checkpoint)
        def state():return pe('GET','/api/state')
        def push(label,owned,foreign_value):
            before=state(); cursor=before['assembledVector'][51]
            result=pe('POST','/api/push',{'compact':True})
            step=result['step']['stepNumber']
            pair=re('GET',f'/api/engine/steps/{step}/pair?timeoutMs=5000')
            vector=native_lane.cells(pair['isre']);out=native_lane.cells(pair['osre'])
            write(directory/(label+'.json'),{'push':result,'pair':pair,'peStateAfter':state()})
            self.record(label,push_matches_oracle(vector,out,owned,foreign_value),
                        ownedInput=vector.get(0,0),foreignInput=vector.get(50,0),foreignCache=vector.get(55,0),
                        cursorInput=vector.get(51,0),outputCell=out.get(63,0))
            return before,state(),vector,cursor
        def expected(ident):
            src={s['id']:s for s in pe('GET','/api/sources')['sources']}[ident]
            return {key:src[key] for key in STATIC+('lastUpdated','lastValue')}
        def refused(operation):
            try:operation()
            except ValueError:return True
            return False
        native_rejections=[]
        def native_refused(client,path,body):
            connection=http.client.HTTPSConnection(client.url.hostname,client.url.port,
                context=client.context,timeout=8)
            try:
                connection.connect()
                if hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()!=client.expected_peer_sha256:
                    raise ValueError('Negative probe peer pin differs')
                connection.request('PATCH',path,json.dumps(body,allow_nan=False),{'Content-Type':'application/json'})
                response=connection.getresponse();raw=response.read(1024*1024+1)
                if len(raw)>1024*1024:raise ValueError('Oversized negative probe response')
                payload=json.loads(raw)
                native_rejections.append({'path':path,'status':response.status,'body':payload})
                write(directory/'native-rejections.json',native_rejections)
                return response.status==409 and payload=={'error':'Source reconciliation precondition failed'}
            finally:connection.close()

        def pause():
            wall,mono=time.time(),time.monotonic()
            time.sleep(self.manifest['ttlMs']/1000+.2)
            if abs((time.time()-wall)-(time.monotonic()-mono))>=.1:
                raise ValueError('Same-host clock bound violated')

        # Actual HTTP round trips catch integer/float wire normalization and
        # geometry/attribution edge cases before the workflow fixtures enroll.
        def probe_create(ident,offset,length,origin='mqtt'):
            return pe('POST','/api/sources',{'id':ident,'sensorId':ident,'name':ident,
                'type':'sensor','origin':origin,'ttlMs':5,
                'region':{'offset':offset,'length':length},'active':False})
        probe_create('probe.whole',4,1)
        pe('POST','/api/sensors/probe.whole',{'values':[1]});time.sleep(.04)
        whole=expected('probe.whole')
        invalid=[]
        for sample in (["1"],[True],[],[1,1],[.5]):
            bad=copy.deepcopy(whole);bad['lastValue']=sample
            invalid.append(native_refused(pe,'/api/sources/probe.whole',{'reconcileExpired':bad}))
        self.record('INVALID_NUMERIC_SNAPSHOT_REFUSED',all(invalid) and expected('probe.whole')==whole)
        reply=pe('PATCH','/api/sources/probe.whole',{'reconcileExpired':whole})
        self.record('WHOLE_VALUE_HTTP_SNAPSHOT',reply['source']['active'] is False and
                    reply['reconciliation']['cacheFence'] is True)
        pe('DELETE','/api/sources/probe.whole')
        probe_create('probe.region',4,4);probe_create('probe.empty',6,0)
        pe('POST','/api/sensors/probe.region',{'values':[.5]*4});time.sleep(.04)
        reply=pe('PATCH','/api/sources/probe.region',{'reconcileExpired':expected('probe.region')})
        self.record('EMPTY_FOREIGN_REGION_ALLOWED',reply['source']['active'] is False)
        pe('DELETE','/api/sources/probe.region');pe('DELETE','/api/sources/probe.empty')
        probe_create('probe.origin',4,1,'')
        src={x['id']:x for x in pe('GET','/api/sources')['sources']}['probe.origin']
        empty={k:src.get(k) for k in STATIC+('lastUpdated','lastValue')};empty['origin']=''
        self.record('EMPTY_ORIGIN_REFUSED',native_refused(pe,'/api/sources/probe.origin',{'reconcileExpired':empty}))
        pe('DELETE','/api/sources/probe.origin')

        make_foreign()
        receiver=open_receiver(True)
        try:
            receiver.provision();reconcile(receiver)
            first=row(1);accept(receiver,first);source=first['payload']['sourceId']
            self.record('SHARED_POLICY_NO_GLOBAL_RESET',refused(lambda:receiver.reconcile_native(
                producer_quiesced=True,exclusive_pe=True,now_ms=lambda:time.time_ns()//1000000,clock_uncertainty_ms=100)))
            # The prohibited reset call leaves HOLD; no reset actually executes.
            pause();reconcile(receiver)
            first=row(2);accept(receiver,first)
            push('FRESH_OWNED_AND_FOREIGN_COMMITTED',.5,.75)
            foreign('PATCH','/api/sources/foreign.cached',{'active':False})
            # Native rejection of an already-owned output cell, without reset.
            cfg={'id':'probe.osre','sensorId':'probe.osre','name':'probe.osre','type':'sensor',
                 'origin':'mqtt','ttlMs':5000,'region':{'offset':63,'length':1},'active':False}
            foreign('POST','/api/sources',cfg)
            self.record('CURRENT_OSRE_OWNER_REFUSED',native_refused(foreign,'/api/sources/probe.osre',
                        {'reconcileExpired':expected('probe.osre')}))
            foreign('DELETE','/api/sources/probe.osre')
            self.record('LIVE_NATIVE_LEASE_REFUSED',native_refused(pe,'/api/sources/'+source,
                        {'reconcileExpired':expected(source)}))
            receiver.close();receiver=open_receiver()
            self.record('RECEIVER_REOPEN_HOLD',not receiver.ready and receiver.inspect()['phase']=='HOLD')
            before=state()
            self.record('LIVE_RECONCILIATION_NO_FOREIGN_MUTATION',refused(lambda:reconcile(receiver)) and state()==before)
            pause();before=state();receipt=reconcile(receiver);after=state()
            foreign_before=[x for x in before['sources'] if x['id'].startswith('foreign.')]
            foreign_after=[x for x in after['sources'] if x['id'].startswith('foreign.')]
            self.record('SCOPED_RETIREMENT_PRESERVES_FOREIGN_AND_HISTORY',foreign_before==foreign_after
                and before['globalStep']==after['globalStep'] and before['lastPush']==after['lastPush']
                and before['assembledVector'][51]==after['assembledVector'][51]
                and after['assembledVector'][55]==.375 and receipt['globalResetIssued'] is False)
            write(directory/'first-reconciliation.json',{'receipt':receipt,'before':before,'after':after})
            _,after,vec,cursor=push('RETIRED_CELLS_ZERO_IN_COMMITTED_RE',0,.75)
            self.record('CACHED_FOREIGN_CELL_AND_CURSOR_CONTINUE',vec[55]==.375 and vec[51]==cursor and after['assembledVector'][51]!=cursor
                        and after['globalStep']==before['globalStep']+1)
            self.record('OLD_SEQUENCE_REFUSED',refused(lambda:accept(receiver,first)))
            accept(receiver,row(3));push('FRESH_OWNED_OBSERVATION_AFTER_RETIREMENT',.5,.75)
            ambiguous=row(4)
            def interrupt(point):
                if point=='after-source-write':raise RuntimeError('Controlled interruption after Source write')
            try:accept(receiver,ambiguous,interrupt)
            except RuntimeError:pass
            self.record('AMBIGUOUS_NATIVE_WRITE_PENDING',receiver.inspect()['intents'][-1]['status']=='PREPARED')
            receiver.close();receiver=open_receiver();pause()
            # Overlap and sensor aliases must be refused by the native primitive,
            # not just the connector's snapshot check. Fixture owner removes only its probes.
            for ident,offset,sensor_id,label in [('foreign.overlap',0,'foreign.overlap','OVERLAPPING_FOREIGN_SOURCE_REFUSED'),
                    ('foreign.alias',54,source,'SENSOR_ALIAS_REFUSED')]:
                probe={'id':ident,'sensorId':sensor_id,'name':ident,'type':'sensor',
                    'origin':'mqtt','ttlMs':5000,'region':{'offset':offset,'length':1},'active':False}
                created=foreign('POST','/api/sources',probe)['source']
                construction='EXPLICIT_CREATE'
                if created['id'] != ident:
                    # Existing Scala create semantics deduplicate sensorId. Do
                    # not pretend that the returned original is a new alias.
                    if label!='SENSOR_ALIAS_REFUSED' or created['id']!=source:
                        raise ValueError('Unexpected probe enrollment identity')
                    probe['sensorId']=ident
                    made=foreign('POST','/api/sources',probe)['source']
                    if made['id']!=ident:raise ValueError('Alias probe enrollment refused')
                    foreign('PATCH','/api/sources/'+ident,{'sensorId':sensor_id})
                    construction='DEDUPLICATED_CREATE_THEN_EXPLICIT_PATCH'
                installed={r['id']:r for r in state()['sources']}.get(ident)
                if installed is None or installed.get('sensorId')!=sensor_id:
                    raise ValueError('Conflict probe was not actually installed')
                current=expected(source);before=state()
                ok=native_refused(pe,'/api/sources/'+source,{'reconcileExpired':current})
                after=state()
                write(directory/(label+'.json'),{'construction':construction,'before':before,'after':after,'refused':ok})
                self.record(label,ok and after==before)
                foreign('DELETE','/api/sources/'+ident)
            changed=expected(source);changed['name']='foreign replacement';before=state()
            self.record('STALE_COMPARE_REFUSED',native_refused(pe,'/api/sources/'+source,
                        {'reconcileExpired':changed}) and state()==before)
            def lost_reply(point):
                if point=='after-scoped-retirement':raise RuntimeError('Lost scoped-retirement reply')
            try:reconcile(receiver,lost_reply)
            except RuntimeError:pass
            self.record('PARTIAL_RETIREMENT_LOST_REPLY_HOLD',not receiver.ready
                and receiver.inspect()['phase']=='HOLD' and receiver.inspect()['intents'][-1]['status']=='PREPARED')
            receiver.close();receiver=open_receiver();advanced=[];foreign_errors=[]
            stop_foreign=threading.Event();foreign_thread=None
            def foreign_producer():
                while not stop_foreign.is_set() and len(advanced)<100:
                    try:
                        foreign('POST','/api/sensors/foreign.live',{'values':[.625]})
                        advanced.append(time.monotonic())
                    except Exception as exc:
                        foreign_errors.append(str(exc));return
                    stop_foreign.wait(.01)
            def advance_foreign(point):
                nonlocal foreign_thread
                if point=='after-scoped-retirement' and foreign_thread is None:
                    foreign_thread=threading.Thread(target=foreign_producer,daemon=True);foreign_thread.start()
            original=expected(source)
            try:receipt=reconcile(receiver,advance_foreign)
            finally:
                stop_foreign.set()
                if foreign_thread is not None:foreign_thread.join(timeout=10)
            observed=expected(source)
            self.record('QUARANTINE_WITHOUT_SENSOR_REPLAY',receipt['quarantinedIntents']==1
                and original['lastUpdated']==observed['lastUpdated'] and original['lastValue']==observed['lastValue']
                and receiver.inspect()['intents'][-1]['status']=='QUARANTINED')
            self.record('FOREIGN_PRODUCER_ADVANCES_DURING_RECONCILIATION',bool(advanced) and not foreign_errors
                and not foreign_thread.is_alive()
                and {x['id']:x for x in state()['sources']}['foreign.live']['lastValue']==[.625])
            write(directory/'fault-reconciliation.json',{'receipt':receipt,'inspection':receiver.inspect(),'state':state()})
            push('POST_RECOVERY_RE_COMMITTED',0,.625)
            receiver.close()
            # Restart exactly between the old Source read and final state read.
            # The receiver must refuse the now-empty inventory, even with zero cells.
            receiver=open_receiver();pause()
            before_receipts=len(receiver.inspect()['reconciliations'])
            restarted=[]
            def restart_at_readback(method,path,body=None):
                nonlocal pe_process
                if method=='GET' and path=='/api/state' and not restarted:
                    pe_process.kill();pe_process.wait(timeout=5)
                    pe_process=self.start(commands['pe'],pe_env,directory,'pe-readback-restart')
                    self.healthy(pe,pe_process);restarted.append(True)
                return pe(method,path,body)
            restart_at_readback.expected_peer_sha256=pin
            receiver.pe=restart_at_readback
            blocked=refused(lambda:reconcile(receiver))
            inspection=receiver.inspect()
            self.record('RESTART_BETWEEN_READBACKS_HOLD',blocked and bool(restarted)
                and not receiver.ready and inspection['phase']=='HOLD'
                and len(inspection['reconciliations'])==before_receipts and state()['sources']==[])
            write(directory/'restart-between-readbacks.json',{'inspection':inspection,'state':state(),
                'blocked':blocked,'restartTriggered':bool(restarted)})
            receiver.close()
            # Only this test harness crashes its private shared PE; reconciliation
            # never stops a shared service or enrolls another owner's Sources.
            pe_process.kill();pe_process.wait(timeout=5)
            pe_process=self.start(commands['pe'],pe_env,directory,'pe-restart');self.healthy(pe,pe_process)
            self.record('PE_RESTART_IDENTITY_PRESERVED',pe('GET','/api/clock')['instance']==pe_ident)
            receiver=open_receiver();before=state()
            self.record('MISSING_ORIGINAL_SOURCE_HOLD_NO_ADOPTION',refused(lambda:reconcile(receiver))
                and state()==before and not receiver.ready)
            make_foreign('two',.625)
            self.record('FOREIGN_OWNER_RECOVERS_INDEPENDENTLY',
                {x['id']:x for x in state()['sources']}['foreign.live']['lastValue']==[.625])
            before=state()
            self.record('OLD_SCOPE_CANNOT_RESET_FOREIGN_RECOVERY',refused(lambda:reconcile(receiver)) and state()==before)
            successor=open_receiver(True,True)
            try:
                successor.provision();reconcile(successor)
                self.record('EXPLICIT_SUCCESSOR_REJECTS_OLD_SCOPE',refused(lambda:accept(successor,first)))
                accept(successor,row(1,True));push('SUCCESSOR_AND_FOREIGN_RE_COMMITTED',.5,.625)
                write(directory/'successor-inspection.json',successor.inspect())
            finally:successor.close()
            write(directory/'final-inspection.json',receiver.inspect())
        finally:receiver.close()

    def run(self):
        complete=False
        try:
            self.provenance()
            for runtime in VOTERS:
                start=len(self.children)
                try:self.pair(runtime)
                except Exception as exc:
                    self.results.append({'runtime':runtime,'case':'NATIVE_EXECUTION','result':'FAIL','error':str(exc)})
                    (self.root/(runtime+'-failure.txt')).write_text(traceback.format_exc())
                finally:
                    for child in reversed(self.children[start:]):self.stop(child)
            complete=qualification_complete(self.results)
            inventory=MachineRegistry.from_corpus(self.args.machines,[self.corpus])
            measures=sorted({(r['case'],key) for r in self.results for key in
                ('ownedInput','foreignInput','foreignCache','cursorInput','outputCell') if key in r})
            agreement=[judge(case+'.'+key,{r['runtime']:r[key] for r in self.results if r['case']==case and key in r},
                       instances=VOTERS,registry=inventory) for case,key in measures]
            write(self.root/'numeric-agreement.json',agreement)
            complete=complete and bool(agreement) and all(x['ok'] for x in agreement)
            self.record('ALL_FIVE_VOTERS_EXECUTED',complete)
        finally:
            for child in reversed(self.children):self.stop(child)
            write(self.root/'summary.json',{'milestone':'V0.0.4','v003Closed':True,'qualified':complete,
                'results':self.results,'sourceProvenance':self.source_provenance,'domainAdmission':False,
                'productionOwnershipQualification':False,'taskChildrenStopped':all(c.poll() is not None for c in self.children)})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True,type=Path);parser.add_argument('--machines',required=True,type=Path)
    for runtime in VOTERS:parser.add_argument('--'+runtime,required=True,type=Path)
    args=parser.parse_args()
    if os.environ.get('RE_FREE_PORTS')!='true':parser.error('RE_FREE_PORTS=true required')
    for key in ('output','machines',*VOTERS):setattr(args,key,getattr(args,key).resolve())
    if args.output.exists() or shutil.disk_usage(args.output.parent).free<1024**3:
        parser.error('New task directory and 1 GiB free required for bounded native-only fixture')
    SharedLane(args).run()

if __name__=='__main__':main()
