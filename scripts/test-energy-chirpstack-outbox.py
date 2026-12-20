#!/usr/bin/env python3
"""Actual audit outbox/receipt crash and outage qualification. Never replay operations."""
import argparse,concurrent.futures,hashlib,importlib.util,json,shutil,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('audit_fixture',Path(__file__).with_name('test-energy-chirpstack-audit.py'))
audit=importlib.util.module_from_spec(spec);spec.loader.exec_module(audit)
base=audit.base
class Fixture(audit.Fixture):
    def command(self,name,args,**kwargs):
        if name=='redis-start':
            p=self.redis_config/'users.acl';p.write_text(p.read_text().replace('+@connection','+eval +@connection'))
        return super().command(name,args,**kwargs)
    def setup(self):
        super().setup();self.serial=0;self.faultdir=self.directory/'outbox-faults';self.faultdir.mkdir(mode=0o700)
    def outbox_args(self,name,api=False,fault=None,manual=True):
        cname,args=self.candidate(name,role='api' if api else 'probe',api=api)
        args+=['--env','EI_CHIRPSTACK_AUDIT_OUTBOX=required','--env','EI_CHIRPSTACK_QUALIFICATION=isolated','--mount',f'type=bind,src={self.faultdir},dst=/audit-faults','--env','EI_CHIRPSTACK_AUDIT_FAULT_DIR=/audit-faults','--ulimit','core=0']
        if manual:args+=['--env','EI_CHIRPSTACK_AUDIT_DISPATCH=manual']
        if fault:args+=['--env','EI_CHIRPSTACK_AUDIT_FAULT='+fault]
        return cname,args
    def start_api(self,fault=None,manual=True):
        if hasattr(self,'api'):self.command('outbox-old-api-stop',['docker','stop','--time','1',self.api],check=False)
        self.serial+=1;self.api,args=self.outbox_args('outbox-api-'+str(self.serial),api=True,fault=fault,manual=manual)
        self.command('outbox-api-start-'+str(self.serial),args+['-d',self.image,'-c','/config','energy-transport-check','--application'])
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            r=base.run(['docker','logs',self.api],check=False)
            if 'EI_SECURE_API_READY' in r.stdout:return
            if not json.loads(base.run(['docker','inspect',self.api]).stdout)[0]['State']['Running']:raise RuntimeError('Outbox startup: '+r.stdout+r.stderr)
            time.sleep(.1)
        raise TimeoutError('Outbox API readiness')
    def drain(self,name='drain'):
        self.serial+=1;name=name+'-'+str(self.serial);cname,args=self.outbox_args(name)
        return self.command(name,args+['--rm',self.image,'-c','/config','energy-audit-drain'],check=False,timeout=20)
    def count(self,table):
        if table not in ('ei_audit_receipts','ei_audit_outbox'):raise ValueError('Unknown table')
        return int(self.query('count-'+table,'SELECT count(*) FROM '+table+';').stdout.strip())
    def latest(self):return self.query('latest-receipt','SELECT id::text,state FROM ei_audit_receipts ORDER BY created_at DESC,id DESC LIMIT 1;').stdout.strip().split('|')
    def receipt(self,id):
        name=self.ident+'-receipt-'+str(self.serial);self.serial+=1;self.resources.append(name)
        code="import ssl,http.client,json\nc=ssl.create_default_context(cafile='/identity/ca.crt')\nc.minimum_version=c.maximum_version=ssl.TLSVersion.TLSv1_3\nc.load_cert_chain('/identity/cert.pem','/identity/key.pem')\nh=http.client.HTTPSConnection('api-fixture',8080,context=c,timeout=5)\nh.request('GET',"+repr('/energy/audit/receipts/'+id)+")\nr=h.getresponse()\nb=r.read()\nprint(json.dumps({'status':r.status,'body':json.loads(b) if r.status==200 else b.decode()}))\n"
        r=self.command('lookup-'+name,self.base_container(name,'probe')+['--rm','--entrypoint','python',self.image,'-c',code],check=False,timeout=12)
        return json.loads(r.stdout)
    def barrier(self,point,delta,state):
        before=self.count('ei_audit_receipts');self.start_api(fault=point)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.api_call,'outbox-barrier-'+point)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline and not (self.faultdir/point).exists():time.sleep(.05)
            self.check('OUTBOX_BARRIER_'+point.upper().replace('-','_'),(self.faultdir/point).exists())
            self.command('crash-'+point,['docker','kill','--signal','KILL',self.api])
            r,out=future.result(timeout=15)
            self.check('OUTBOX_NO_RESPONSE_RECEIPT_'+point.upper().replace('-','_'),r.returncode!=0 and 'x-ei-audit-receipt' not in r.stdout)
        self.check('OUTBOX_STATE_SURVIVES_'+point.upper().replace('-','_'),self.count('ei_audit_receipts')==before+delta)
        if delta:
            id,observed=self.latest();self.check('OUTBOX_PHASE_'+point.upper().replace('-','_'),observed==state,{'receipt':id,'state':observed});return id
    def tests(self):
        self.start_api();self.check('OUTBOX_SCHEMA_READY',self.count('ei_audit_receipts')==0)
        self.barrier('before-intent-commit',0,None)
        self.check('OUTBOX_PRECOMMIT_NO_ORPHAN_EVENT',self.count('ei_audit_outbox')==0)
        unresolved=self.barrier('after-intent-commit',1,'INTENT')
        self.barrier('after-handler-before-headers',1,'INTENT')
        self.barrier('after-headers-commit',1,'RESPONSE_HEADERS')
        self.start_api();self.check('OUTBOX_RESTART_NO_API_REPLAY',self.count('ei_audit_receipts')==3)
        value=self.receipt(unresolved)
        self.check('OUTBOX_UNRESOLVED_INTENT_DISCLOSED',value['status']==200 and value['body']['requiresReconciliation'] and not value['body']['operationReplayAuthorized'],{'receipt':value})
        self.command('outbox-redis-outage',['docker','kill','--signal','KILL',self.redis])
        r,out=self.api_call('outbox-during-outage');id=json.loads(r.stdout)['headers'].get('x-ei-audit-receipt')
        self.check('OUTBOX_OUTAGE_DURABLE_PENDING_RECEIPT',bool(id) and 'grpc-status:0' in out,{'receipt':id})
        value=self.receipt(id)
        self.check('OUTBOX_LOOKUP_WITH_REDIS_DOWN',value['status']==200 and value['body']['delivery']=='PENDING' and value['body']['state']=='RESPONSE_HEADERS',{'receipt':value})
        self.start_api();self.check('OUTBOX_RESTART_DURING_OUTAGE',self.receipt(id)['body']['delivery']=='PENDING')
        r=self.drain('outage-drain')
        self.check('OUTBOX_OUTAGE_NOT_FALSE_DELIVERY_ACK',r.returncode==1 and self.query('no-delivery-acks','SELECT count(*) FROM ei_audit_outbox WHERE delivered_id IS NOT NULL;').stdout.strip()=='0')
        self.command('outbox-redis-return',['docker','start',self.redis]);time.sleep(.5)
        self.serial+=1;worker,args=self.outbox_args('interrupted-worker-'+str(self.serial),fault='after-redis-publish')
        self.command('outbox-worker-start',args+['-d',self.image,'-c','/config','energy-audit-drain'])
        deadline=time.monotonic()+8
        while time.monotonic()<deadline and not (self.faultdir/'after-redis-publish').exists():time.sleep(.05)
        self.check('OUTBOX_WRITE_BEFORE_DELIVERY_MARK_BARRIER',(self.faultdir/'after-redis-publish').exists())
        self.command('outbox-worker-crash',['docker','kill','--signal','KILL',worker])
        rows=self.stream_records();first=rows[0] if rows else None
        self.check('OUTBOX_WRITE_WITHOUT_PG_DELIVERY_MARK',len(rows)==1 and self.query('delivery-mark-absent','SELECT count(*) FROM ei_audit_outbox WHERE delivered_id IS NOT NULL;').stdout.strip()=='0')
        r=self.drain('recovery-drain');self.check('OUTBOX_RECOVERY_DRAIN',r.returncode==0,{'output':r.stdout,'diagnostic':r.stderr[-1200:]})
        recovered=self.stream_records();events=self.count('ei_audit_outbox')
        self.check('OUTBOX_REPLAY_IDEMPOTENT',len(recovered)==events and recovered[0]==first,{'streamIDs':[v[0] for v in recovered],'eventCount':events})
        self.check('OUTBOX_NO_FABRICATED_OPERATION_OUTCOME',self.receipt(unresolved)['body']['state']=='INTENT' and self.receipt(unresolved)['body']['requiresReconciliation'])
        value=self.receipt(id);self.check('OUTBOX_ACTUAL_DELIVERY_RECEIPT',value['status']==200 and value['body']['delivery']=='DELIVERED' and len(value['body']['events'])==2,{'receipt':value})
        self.api_call('outbox-concurrent-enqueue')
        before=self.count('ei_audit_receipts')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(self.drain,['parallel-a','parallel-b']))
        concurrent_rows=self.stream_records()
        self.check('OUTBOX_CONCURRENT_REPLAY_NO_DUPLICATES',all(r.returncode==0 for r in results) and concurrent_rows[:len(recovered)]==recovered and len(concurrent_rows)==self.count('ei_audit_outbox') and len({v[0] for v in concurrent_rows})==len(concurrent_rows) and self.count('ei_audit_receipts')==before)
        self.check('OUTBOX_UNKNOWN_RECEIPT_REFUSED',self.receipt('00000000-0000-0000-0000-000000000000')['status']!=200)
        self.start_api(manual=False)
        r,out=self.api_call('outbox-automatic');newid=json.loads(r.stdout)['headers'].get('x-ei-audit-receipt');deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            value=self.receipt(newid)
            if value['body']['delivery']=='DELIVERED':break
            time.sleep(.1)
        self.check('OUTBOX_AUTOMATIC_DELIVERY',value['body']['delivery']=='DELIVERED')
        self.check('OUTBOX_RECOVERY_NEVER_REPLAYS_API',self.count('ei_audit_receipts')==before+1)
        # Normal automatic dispatch must recover an actual outage without a drain command.
        self.command('automatic-redis-outage',['docker','kill','--signal','KILL',self.redis])
        r,out=self.api_call('outbox-automatic-outage');pending_id=json.loads(r.stdout)['headers'].get('x-ei-audit-receipt')
        pending=self.receipt(pending_id)
        self.check('OUTBOX_AUTOMATIC_OUTAGE_DURABLE_PENDING',pending['body']['delivery']=='PENDING' and 'grpc-status:0' in out)
        before_auto=self.count('ei_audit_receipts')
        self.start_api(manual=False)
        self.command('automatic-redis-restored',['docker','start',self.redis])
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            automatic=self.receipt(pending_id)
            if automatic['body']['delivery']=='DELIVERED':break
            time.sleep(.2)
        self.check('OUTBOX_AUTOMATIC_OUTAGE_RECOVERY_WITHOUT_MANUAL_DRAIN',automatic['body']['delivery']=='DELIVERED',{'receipt':automatic})
        self.check('OUTBOX_AUTOMATIC_OUTAGE_NO_API_REPLAY',self.count('ei_audit_receipts')==before_auto)
        self.final_records=self.stream_records()
        sql=self.query('outbox-final-ledger',"SELECT seq::text||'-0',receipt::text||':'||phase,payload_sha,encode(payload,'hex'),delivered_id FROM ei_audit_outbox ORDER BY seq;").stdout.strip().splitlines()
        expected={row.split('|')[0]:row.split('|')[1:] for row in sql}
        verified=True
        for stream_id,fields in self.final_records:
            values=dict(zip(fields[::2],fields[1::2]));payload=values['request'].encode('latin-1');event,sha,hexdata,marked=expected[stream_id]
            verified=verified and len(fields)==6 and values['event']==event and values['sha256']==sha==hashlib.sha256(payload).hexdigest() and payload.hex()==hexdata and marked==stream_id
        self.check('OUTBOX_INDEPENDENT_SQL_REDIS_BYTE_RECEIPT_JOIN',verified and len(expected)==len(self.final_records),{'events':len(expected)})
    def save(self,error=None):
        super().save(error)
        p=self.directory/'summary.json';s=json.loads(p.read_text());s.update(kind='NATIVE_DURABLE_AUDIT_OUTBOX_RECEIPT_FAULT_QUALIFICATION',outboxHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),apiOnlyCandidateStarted=any(c['name'].startswith('outbox-api-start-') and c['exitCode']==0 for c in self.commands),heldReasons=['Business-operation/audit transaction coupling, streaming completion, host-loss and production qualification remain separate.'],outboxChecks=[x for x in self.results if x['name'].startswith('OUTBOX_')],finalRecords=getattr(self,'final_records',None),auditDeliveryLimit='PostgreSQL intent precedes handler invocation; response-header receipt precedes response release. Idempotent Redis audit replay only. Unresolved intents need reconciliation. No business-transaction/audit atomicity, streaming completion or host-loss guarantee.',V003Reopened=False,mosquittoFindingsDisposition='OPEN_UNCHANGED');p.write_text(json.dumps(s,indent=2)+'\n')
def main():
    p=argparse.ArgumentParser();p.add_argument('--run-dir',type=Path,required=True);p.add_argument('--machines',type=Path,required=True);a=p.parse_args()
    if a.run_dir.exists() or a.run_dir.is_symlink():p.error('Fresh nonexistent directory required')
    parent=a.run_dir.resolve()
    while not parent.exists():parent=parent.parent
    if shutil.disk_usage(parent).free<4*2**30:p.error('Approved disk floor not met')
    f=Fixture(a.run_dir,a.machines);error=None
    try:f.setup();f.tests()
    except Exception as e:error=f'{type(e).__name__}: {e}'
    finally:
        try:f.cleanup()
        except Exception as e:error=(error+'; ' if error else '')+'cleanup: '+str(e)
        f.save(error)
    print(json.dumps({'result':'FAIL' if error else 'PASS_OUTBOX_RECEIPT_SCOPE','error':error,'checks':len(f.results)}));return bool(error)
if __name__=='__main__':raise SystemExit(main())
