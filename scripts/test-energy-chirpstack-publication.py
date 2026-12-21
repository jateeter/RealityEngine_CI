#!/usr/bin/env python3
"""Real native PG/Redis publication of an actual locally retired nominal receipt.

Original Source history/GitHub authorization are fixtures. Publication itself is
real authority signature verification, native API mTLS, PostgreSQL and Redis.
"""
import argparse,concurrent.futures,hashlib,importlib.util,json,multiprocessing,os,shutil,sys,time,uuid
from pathlib import Path
spec=importlib.util.spec_from_file_location('publication_governance',Path(__file__).with_name('test-energy-chirpstack-governance.py'))
gov=importlib.util.module_from_spec(spec);spec.loader.exec_module(gov)
sys.path.insert(0,str(Path(__file__).parent/'lib'))
import energy_operational_reconciliation as op
import energy_operational_publication as pub

class Fixture(gov.Fixture):
    def setup(self):
        super().setup()
        os.environ['EI_OPERATIONAL_MACHINES']=str(self.machines.resolve())
        path=Path(__file__).parent/'tests/test-energy-operational-reconciliation.py'
        spec=importlib.util.spec_from_file_location('operational_original_fixture',path)
        self.module=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.module)
        self.module.OperationalTests.setUpClass()
        self.original=self.module.OperationalTests('runTest');self.original.setup_operation();self.originals=[self.original]
        self.opid=self.original.binding['operationId']
        self.binding=self.original.binding
        self.binding.update(scope=self.audit_prefix,clientCertificateSHA256=self.client_pin,signerPrincipal=self.policy['authority']['principal'])
        self.original.identity.update(auditScope=self.audit_prefix,permittedBindings=[{k:self.binding[k] for k in op.BINDING_FIELDS}])
        self.policy['operationalReviewer']=self.original.identity['reviewer']
        (self.public/'policy.json').write_bytes(op.canonical(self.policy));self.policy_sha=hashlib.sha256((self.public/'policy.json').read_bytes()).hexdigest()
    def candidate(self,name,**kwargs):
        kwargs.setdefault('config',getattr(self,'active_config','good'))
        return super().candidate(name,**kwargs)
    def count(self,table):
        if table=='ei_operational_publications':
            return int(self.query('count-operational-publications','SELECT count(*) FROM ei_operational_publications;').stdout.strip())
        return super().count(table)
    def operation_body(self,name,**updates):
        if name!=self.opid:raise ValueError('Only exact original operation fixture supported')
        self.registry[name]=self.binding
        return self.binding
    def transport(self,policy,binding,path,method='GET',body=None):
        response=self.request(path,method,body,'publication-transport')
        if response['status']!=200:raise ValueError('Native publication HTTP '+str(response['status']))
        return response['body']
    def do_publish(self,**kwargs):
        return pub.publish(self.module.backend,self.original.target,self.original.identity,self.binding,self.envelope,
            self.public/'authority.pem',self.policy['authority']['keySHA256'],request=self.transport,**kwargs)
    def checkpoint_crash(self,phase):
        def execute():
            def checkpoint(current):
                if current==phase:os._exit(77)
            self.do_publish(checkpoint=checkpoint)
        child=multiprocessing.get_context('fork').Process(target=execute);child.start();child.join(45)
        if child.is_alive():child.kill();child.join();raise ValueError('Owned publication worker timed out')
        self.check('PUB_LOCAL_CRASH_'+phase,child.exitcode==77)
    def fault_publication(self,phase):
        self.faultdir=self.directory/('pub-fault-'+uuid.uuid4().hex);self.faultdir.mkdir(mode=0o700)
        self.start_api(fault=phase)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.do_publish)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline and not (self.faultdir/phase).exists():time.sleep(.05)
            self.check('PUB_BARRIER_'+phase,(self.faultdir/phase).exists())
            self.command('publication-kill-'+phase,['docker','kill','--signal','KILL',self.api])
            error=future.exception(timeout=20)
            self.check('PUB_LOST_RESPONSE_'+phase,error is not None)
    def tests(self):
        self.start_api()  # Initialize the actual native audit schema before registration.
        receipt=self.create_unresolved(self.opid);self.receipt=receipt
        native=self.request('/energy/audit/operations/'+self.opid)['body']
        local=self.original;local.audit=native;local.prepare_operation();before=local.bytes()
        retired=local.apply()['receipt']
        self.check('PUB_ORIGINAL_ACTUAL_SERVICE_RETIRED',retired['serviceRetired'] and local.bytes()==before)
        body=pub.prepare(self.module.backend,local.target,local.identity,self.binding,self.policy['authority']['principal'])
        self.check('PUB_PREPARATION_DURABLE_IDEMPOTENT',body==pub.prepare(self.module.backend,local.target,local.identity,self.binding,self.policy['authority']['principal']))
        self.envelope=self.sign(body)
        path='/energy/audit/receipts/'+receipt+'/operational-publication'
        def refuse(name,envelope):
            r=self.request(path,'POST',envelope)
            self.check('PUB_REFUSE_'+name,r['status']==409 and self.count('ei_operational_publications')==0)
        damaged=json.loads(json.dumps(self.envelope));damaged['body']['bindingSHA256']='f'*64;refuse('TAMPERED_SIGNATURE',damaged)
        for name,updates in [('WRONG_RECEIPT',{'receiptId':str(uuid.uuid4())}),('WRONG_BINDING',{'bindingSHA256':'0'*64}),('WRONG_OPERATION',{'operationId':'other-operation'}),('EXPIRED',{'issuedAtMs':int(time.time()*1000)-2000,'expiresAtMs':int(time.time()*1000)-1})]:
            refuse(name,self.sign({**body,**updates}))
        original=json.loads(body['operationalReceiptCanonical'])
        for field in ['ackWritten','commandRetried','permissionRestored','domainAdmission']:
            changed=json.loads(json.dumps(original));changed[field]=True;encoded=op.canonical(changed).decode()
            refuse(field,self.sign({**body,'operationalReceiptCanonical':encoded,'operationalReceiptSHA256':hashlib.sha256(encoded.encode()).hexdigest()}))
        changed=json.loads(json.dumps(original));changed['reviewWitness']['review']['user']['id']=999;changed['reviewWitnessSHA256']=op.digest(changed['reviewWitness']);encoded=op.canonical(changed).decode()
        refuse('UNAPPOINTED_REVIEWER',self.sign({**body,'operationalReceiptCanonical':encoded,'operationalReceiptSHA256':hashlib.sha256(encoded.encode()).hexdigest()}))
        self.fault_publication('before-operational-publication-commit')
        self.check('PUB_PRECOMMIT_BOTH_ABSENT',self.count('ei_operational_publications')==0 and self.query('pub-precommit-events',"SELECT count(*) FROM ei_audit_outbox WHERE phase='OPERATIONAL_RETIREMENT';").stdout.strip()=='0')
        self.check('PUB_LOCAL_STILL_PENDING',pub.inspect(self.module.backend,local.target)['status']=='PENDING_NATIVE_CONFIRMATION')
        self.start_api()
        self.command('publication-redis-outage',['docker','stop','--time','0',self.redis])
        self.fault_publication('after-operational-publication-commit')
        self.check('PUB_POSTCOMMIT_BOTH_PRESENT',self.count('ei_operational_publications')==1 and self.query('pub-postcommit-events',"SELECT count(*) FROM ei_audit_outbox WHERE phase='OPERATIONAL_RETIREMENT';").stdout.strip()=='1')
        self.start_api()
        self.native_view=self.request('/energy/audit/receipts/'+receipt)['body']
        self.check('PUB_REDIS_OUTAGE_NATIVE_PENDING',self.native_view['delivery']=='PENDING' and self.native_view['operationalRetirement']['serviceRetired'] is True)
        self.check('PUB_HTTP_INTENT_NOT_FABRICATED_ACK',self.native_view['state']=='INTENT' and self.native_view['originalHttpCompletionUnknown'] is True and self.native_view['requiresOperationalReconciliation'] is False)
        self.checkpoint_crash('before_local_confirmation_commit')
        self.check('PUB_LOCAL_ROLLBACK_PENDING',pub.inspect(self.module.backend,local.target)['status']=='PENDING_NATIVE_CONFIRMATION')
        self.checkpoint_crash('after_local_confirmation_commit')
        self.check('PUB_LOCAL_CONFIRMATION_DURABLE',pub.inspect(self.module.backend,local.target)['status']=='NATIVE_COMMIT_CONFIRMED')
        confirmed=self.do_publish();self.check('PUB_RECOVERY_CONFIRMED_WITHOUT_REPOST',confirmed['status']=='NATIVE_COMMIT_CONFIRMED')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            answers=list(pool.map(lambda _:self.request(path,'POST',self.envelope),range(2)))
        self.check('PUB_CONCURRENT_DUPLICATE_SAME_RESULT',answers[0]['status']==200 and answers[0]==answers[1])
        self.check('PUB_NATIVE_EVENT_EXACTLY_ONCE',self.query('pub-once',"SELECT count(*) FROM ei_audit_outbox WHERE phase='OPERATIONAL_RETIREMENT';").stdout.strip()=='1')
        conflict=self.sign({**body,'publicationId':str(uuid.uuid4())});r=self.request(path,'POST',conflict)
        self.check('PUB_CONFLICTING_PUBLICATION_REFUSED',r['status']==409)
        self.command('publication-redis-restart',['docker','start',self.redis])
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if self.redis_probe('publication-redis-ready',['PING'],check=False).stdout.strip()=='PONG':break
            time.sleep(.05)
        else:raise ValueError('Owned Redis did not become ready')
        self.check('PUB_NATIVE_REDIS_DRAIN',self.drain('publication-drain').returncode==0)
        final=self.request('/energy/audit/receipts/'+receipt)['body']
        self.check('PUB_REDIS_DELIVERY_READBACK',final['delivery']=='DELIVERED' and all(e['redisStreamID'] for e in final['events']))
        self.check('PUB_EXTERNAL_STORES_AND_AUTHORITY_UNCHANGED',local.bytes()==before)
        self.check('PUB_NO_ACK_REPLAY_REGRANT',all(final['operationalRetirement'][k] is False for k in ('ackWritten','commandRetried','permissionRestored','operationalAuthorizationIssued','domainAdmission')))
        self.archive=json.loads(self.query('publication-archive',"SELECT json_build_object('authorityArchive',authority_archive::json,'bodySHA256',body_sha,'result',result::json,'resultSHA256',result_sha)::text FROM ei_operational_publications;").stdout)
        signed=self.archive['authorityArchive'];pub.verify_envelope(signed['signedEnvelope'],self.public/'authority.pem',self.policy['authority']['keySHA256'])
        self.check('PUB_ARCHIVED_SIGNATURE_AND_RESULT_VERIFIED',op.digest(signed['signedEnvelope']['body'])==self.archive['bodySHA256'] and op.digest(self.archive['result'])==self.archive['resultSHA256'])
        self.final_view=final
        self.additional_outcomes()
    def additional_outcomes(self):
        base_prefix=self.audit_prefix;self.outcome_receipts=[]
        expected={'committed':'COMMITTED_ACK_MISSING_RETAINED','intent-ack':'COMMITTED_ACK_PRESERVED','service-ack':'COMMITTED_ACK_PRESERVED'}
        for origin,outcome in expected.items():
            local=self.module.OperationalTests('runTest');self.originals.append(local);local.setup_operation(origin)
            self.original=local;self.binding=local.binding;self.opid=self.binding['operationId']
            self.audit_prefix=base_prefix+origin+':'
            at=int(time.time()*1000)
            self.binding.update(scope=self.audit_prefix,clientCertificateSHA256=self.client_pin,signerPrincipal=self.policy['authority']['principal'],issuedAtMs=at,expiresAtMs=at+600000)
            local.identity.update(auditScope=self.audit_prefix,permittedBindings=[{k:self.binding[k] for k in op.BINDING_FIELDS}])
            self.policy['scope']=self.audit_prefix
            (self.public/'policy.json').write_bytes(op.canonical(self.policy));self.policy_sha=hashlib.sha256((self.public/'policy.json').read_bytes()).hexdigest()
            self.active_config='publication-'+origin;self.write_config(self.active_config,'pg-fixture','require')
            config_file=self.config/self.active_config/'chirpstack.toml'
            config_file.write_text(config_file.read_text()+f'\n[redis]\nservers=["rediss://redis-fixture:6380/0"]\nkey_prefix="{self.audit_prefix}"\nmax_open_connections=4\n[monitoring]\napi_request_log_max_history=1000\n')
            self.start_api();receipt=self.create_unresolved(self.opid)
            local.audit=self.request('/energy/audit/operations/'+self.opid)['body'];local.prepare_operation();before=local.bytes()
            retired=local.apply()['receipt']
            self.check('PUB_EXTRA_ORIGINAL_RETIRED_'+origin,retired['outcome']==outcome and retired['serviceRetired'] is True)
            body=pub.prepare(self.module.backend,local.target,local.identity,self.binding,self.policy['authority']['principal']);self.envelope=self.sign(body)
            confirmed=self.do_publish()
            self.check('PUB_EXTRA_NATIVE_OUTCOME_'+origin,confirmed['status']=='NATIVE_COMMIT_CONFIRMED' and confirmed['nativeResult']['outcome']==outcome)
            self.check('PUB_EXTRA_DRAIN_'+origin,self.drain('publication-extra-drain-'+origin).returncode==0)
            view=self.request('/energy/audit/receipts/'+receipt)['body']
            self.check('PUB_EXTRA_READBACK_UNCHANGED_'+origin,view['delivery']=='DELIVERED' and view['state']=='INTENT' and view['originalHttpCompletionUnknown'] is True and view['requiresOperationalReconciliation'] is False and local.bytes()==before)
            self.outcome_receipts.append({'origin':origin,'receipt':view})
        self.check('PUB_FOUR_DISTINCT_RETIREMENTS_EVENT_ONCE_EACH',self.count('ei_operational_publications')==4 and self.query('publication-all-events',"SELECT count(*) FROM ei_audit_outbox WHERE phase='OPERATIONAL_RETIREMENT';").stdout.strip()=='4')
    def cleanup(self):
        if hasattr(self,'original'):
            for local in self.originals:local.doCleanups()
            self.module.OperationalTests.tearDownClass()
        super().cleanup()
    def save(self,error=None):
        super().save(error);p=self.directory/'summary.json';s=json.loads(p.read_text());s.update(kind='NATIVE_OPERATIONAL_RETIREMENT_PUBLICATION_QUALIFICATION',publicationChecks=[r for r in self.results if r['name'].startswith('PUB_')],publicationHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),publicationClientSHA256=hashlib.sha256((Path(__file__).parent/'lib/energy_operational_publication.py').read_bytes()).hexdigest(),nativePublicationSourceSHA256=hashlib.sha256((Path(__file__).parents[1]/'integrations/chirpstack-secure/energy_publication.rs').read_bytes()).hexdigest(),publicationArchive=getattr(self,'archive',None),finalReceipt=getattr(self,'final_view',None),additionalOutcomeReceipts=getattr(self,'outcome_receipts',[]),evidenceBoundary='Actual original nominal service stores, signed publication, native mTLS API, PostgreSQL and Redis; synthetic prior GitHub review/Source history. Authority attests original retirement readback, not native Source reobservation.',liveGitHubApproval=False,productionDeploymentBound=False,V003Reopened=False,mosquittoFindingsDisposition='OPEN_UNCHANGED');p.write_text(json.dumps(s,indent=2)+'\n')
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
    print(json.dumps({'result':'FAIL' if error else 'PASS_NATIVE_PUBLICATION','error':error,'checks':len(f.results)}));return bool(error)
if __name__=='__main__':raise SystemExit(main())
