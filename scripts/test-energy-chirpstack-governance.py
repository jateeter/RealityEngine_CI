#!/usr/bin/env python3
"""Signed governed identity and accountable audit disposition; operations remain held."""
import argparse,base64,concurrent.futures,copy,hashlib,importlib.util,json,os,shutil,sys,time,uuid
from pathlib import Path
spec=importlib.util.spec_from_file_location('outbox_fixture',Path(__file__).with_name('test-energy-chirpstack-outbox.py'))
outbox=importlib.util.module_from_spec(spec);spec.loader.exec_module(outbox)
base=outbox.base
sys.path.insert(0,str(Path(__file__).parent/'lib'))
from energy_governed_audit import canonical,digest,export_binding
class Fixture(outbox.Fixture):
    def setup(self):
        super().setup();self.registry={};self.tokens={};self.testnum=0
        self.public=self.directory/'governance-public';self.public.mkdir(mode=0o700)
        self.inputs=self.directory/'governance-inputs';self.inputs.mkdir(mode=0o700)
        self.private=self.directory/'signing-private';self.private.mkdir(mode=0o700)
        self.policy={'version':1,'scope':self.audit_prefix}
        for role in ('authority','reviewer'):
            key=self.private/(role+'.pem');pub=self.public/(role+'.pem')
            self.command('create-'+role+'-test-key',['openssl','genpkey','-algorithm','EC','-pkeyopt','ec_paramgen_curve:P-384','-out',str(key)]);key.chmod(0o600)
            self.command('export-'+role+'-test-public',['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)])
            self.policy[role]={'principal':role+'@fixture.invalid','keySHA256':hashlib.sha256(pub.read_bytes()).hexdigest(),'publicKeyFile':'/governance/'+role+'.pem'}
        (self.public/'policy.json').write_bytes(canonical(self.policy));self.policy_sha=hashlib.sha256((self.public/'policy.json').read_bytes()).hexdigest()
        tools=self.machines/'machine_factory/domains/energyInfrastructure/tools';sys.path.insert(0,str(tools))
        from command_intent_store import CommandIntentStore
        self.IntentStore=CommandIntentStore
        contract=json.loads((tools.parent/'assets/ac01-operating-service.json').read_text());self.action_id=contract['actionId']
    def outbox_args(self,*args,**kwargs):
        cname,command=super().outbox_args(*args,**kwargs)
        if hasattr(self,'policy_sha'):command+=['--mount',f'type=bind,src={self.public},dst=/governance,readonly','--mount',f'type=bind,src={self.inputs},dst=/governance-inputs,readonly','--env','EI_CHIRPSTACK_API_CLIENT_SHA256='+self.client_pin,'--env','EI_CHIRPSTACK_GOVERNED_BINDING=required','--env','EI_CHIRPSTACK_GOVERNANCE_POLICY=/governance/policy.json','--env','EI_CHIRPSTACK_GOVERNANCE_POLICY_SHA256='+self.policy_sha]
        return cname,command
    def sign(self,body,role='authority'):
        import subprocess
        value=canonical(body)
        r=subprocess.run(['openssl','dgst','-sha384','-sign',str(self.private/(role+'.pem'))],input=value,capture_output=True,check=True,timeout=5)
        return {'body':body,'signatureBase64':base64.b64encode(r.stdout).decode()}
    def import_statement(self,envelope,name):
        self.testnum+=1;p=self.inputs/(name+'-'+str(self.testnum)+'.json');p.write_bytes(canonical(envelope))
        cname,args=self.outbox_args('governance-import-'+str(self.testnum))
        return self.command('governance-import-'+str(self.testnum),args+['--rm',self.image,'-c','/config','energy-governance-import','--file','/governance-inputs/'+p.name],check=False,timeout=15)
    def operation_body(self,name,**updates):
        folder=self.directory/('original-intent-'+name);writer=hashlib.sha256(('writer-'+name).encode()).hexdigest()
        store=self.IntentStore.create(folder,writer)
        envelope={'plantBindingSHA256':hashlib.sha256(('plant-'+name).encode()).hexdigest(),'command':{'id':name,'storagePowerKw':1.0,'expectedStateSHA256':hashlib.sha256(('state-'+name).encode()).hexdigest()}}
        store.reserve(envelope);before=hashlib.sha256(store.path.read_bytes()).hexdigest()
        body=export_binding(store,action_id=self.action_id,source_id='energy-infrastructure.REF01.observation.'+writer[:12],authority_id=str(uuid.uuid4()),enrollment_id=str(uuid.uuid4()),scope=self.audit_prefix,client_sha=self.client_pin,signer=self.policy['authority']['principal'])
        self.check('GOV_EXPORT_ORIGINAL_INTENT_UNCHANGED_'+name,hashlib.sha256(store.path.read_bytes()).hexdigest()==before)
        body.update(updates);self.registry[name]=body;self.tokens[name]=(store,before);return body
    def register(self,name,**updates):
        body=self.operation_body(name,**updates);r=self.import_statement(self.sign(body),'register')
        self.check('GOV_REGISTER_'+name,r.returncode==0,{'diagnostic':r.stderr[-1000:]});return body
    def api_call(self,name,**kwargs):
        headers=dict(kwargs.pop('extra_headers',{}) or {})
        if getattr(self,'operation_id',None):headers['x-ei-governed-operation-id']=self.operation_id
        return super().api_call(name,extra_headers=headers,**kwargs)
    def request(self,path,method='GET',body=None,name='governance-http'):
        self.serial+=1;nonce=uuid.uuid4().hex[:12];cname=self.ident+'-gov-http-'+nonce;self.resources.append(cname)
        data=canonical(body).decode() if body is not None else ''
        code="import ssl,http.client,json\nc=ssl.create_default_context(cafile='/identity/ca.crt')\nc.minimum_version=c.maximum_version=ssl.TLSVersion.TLSv1_3\nc.load_cert_chain('/identity/cert.pem','/identity/key.pem')\nh=http.client.HTTPSConnection('api-fixture',8080,context=c,timeout=5)\nh.request("+repr(method)+','+repr(path)+',body='+repr(data)+",headers={'Content-Type':'application/json'})\nr=h.getresponse()\nb=r.read()\nprint(json.dumps({'status':r.status,'body':json.loads(b) if r.status==200 else b.decode()}))\n"
        r=self.command(name+'-'+nonce,self.base_container(cname,'probe')+['--rm','--entrypoint','python',self.image,'-c',code],check=False,timeout=12)
        return json.loads(r.stdout)
    def create_unresolved(self,name):
        self.register(name);self.operation_id=name;self.start_api(fault='after-handler-before-headers')
        # Each original fault barrier file is unique to its own request: move observation path per process by a fresh directory.
        # The first request uses the original directory; later processes receive a new owned mount.
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(self.api_call,'gov-crash-'+name)
            deadline=time.monotonic()+8
            while time.monotonic()<deadline and not (self.faultdir/'after-handler-before-headers').exists():time.sleep(.05)
            self.check('GOV_ORIGINAL_HANDLER_CRASH_'+name,(self.faultdir/'after-handler-before-headers').exists())
            self.command('gov-crash-'+name,['docker','kill','--signal','KILL',self.api]);future.result(timeout=15)
        receipt,state=self.latest();self.check('GOV_UNRESOLVED_BINDING_'+name,state=='INTENT')
        self.faultdir=self.directory/('faults-'+name+'-'+uuid.uuid4().hex);self.faultdir.mkdir(mode=0o700)
        self.start_api();self.operation_id=None
        return receipt
    def evidence(self,name,receipt,**updates):
        at=int(time.time()*1000);body={'kind':'EI_GOVERNED_RECONCILIATION_EVIDENCE','operationId':name,'receiptId':receipt,'bindingSHA256':digest(self.registry[name]),'scope':self.audit_prefix,'signerPrincipal':self.policy['authority']['principal'],'ownerEnded':True,'authorityRevoked':True,'sourceRetired':True,'authorityEvidenceSHA256':hashlib.sha256(('authority-'+name).encode()).hexdigest(),'sourceEvidenceSHA256':hashlib.sha256(('source-'+name).encode()).hexdigest(),'readbackEvidenceSHA256':hashlib.sha256(('readback-'+name).encode()).hexdigest(),'issuedAtMs':at,'expiresAtMs':at+600000,'operationalAuthorizationIssued':False};body.update(updates);return body
    def proposal(self,receipt):return self.request('/energy/audit/receipts/'+receipt+'/assessment','POST',{})
    def decision(self,receipt,proposal,**updates):
        at=int(time.time()*1000);body={'kind':'EI_AUDIT_RECONCILIATION_DECISION','decisionId':str(uuid.uuid4()),'receiptId':receipt,'proposalSHA256':proposal['proposalSHA256'],'decision':'RECORD_HOLD_WITHOUT_REPLAY','competenceStatement':'Synthetic software-workflow test role; no human engineering qualification claimed.','conflictStatement':'Generated fixture roles, not organizational independence or owner acceptance.','rationale':'Fixture review of exactly pinned external authority/source/readback attestations; underlying operation remains blocked.','scope':self.audit_prefix,'signerPrincipal':self.policy['reviewer']['principal'],'issuedAtMs':at,'expiresAtMs':at+240000,'operationalAuthorizationIssued':False};body.update(updates);return self.sign(body,'reviewer')
    def reconcile(self,receipt,envelope):return self.request('/energy/audit/receipts/'+receipt+'/reconcile','POST',envelope)
    def tests(self):
        self.start_api()
        before=self.count('ei_audit_receipts');self.operation_id='unregistered'
        r,_=self.api_call('unknown-operation',parse_rpc=False)
        self.check('GOV_UNREGISTERED_ID_NO_RECEIPT',self.count('ei_audit_receipts')==before and 'x-ei-audit-receipt' not in r.stdout)
        self.operation_id=None;r,_=self.api_call('missing-operation',parse_rpc=False)
        self.check('GOV_MISSING_ID_NO_RECEIPT',self.count('ei_audit_receipts')==before and 'x-ei-audit-receipt' not in r.stdout)
        body=self.operation_body('invalid-command');body['commandSHA256']='0'*64
        r=self.import_statement(self.sign(body),'invalid');self.check('GOV_COMMAND_DIGEST_SUBSTITUTION_REFUSED',r.returncode==1 and 'Original command bytes differ' in r.stderr)
        body=self.operation_body('wrong-client',clientCertificateSHA256='0'*64)
        r=self.import_statement(self.sign(body),'invalid');self.check('GOV_OTHER_CLIENT_BINDING_REFUSED',r.returncode==1 and 'Audit identity/purpose differs' in r.stderr)
        body=self.operation_body('untrusted-signature');signed=self.sign(body);signed['body']['actionId']='tampered'
        r=self.import_statement(signed,'invalid');self.check('GOV_TAMPERED_AUTHORITY_SIGNATURE_REFUSED',r.returncode==1 and 'Signed governance verification failed' in r.stderr)
        expired=self.operation_body('expired-registration',issuedAtMs=int(time.time()*1000)-2000,expiresAtMs=int(time.time()*1000)-1)
        r=self.import_statement(self.sign(expired),'invalid');self.check('GOV_EXPIRED_REGISTRATION_REFUSED',r.returncode==1 and 'Expired or invalid signed decision' in r.stderr)
        unauthorized=self.operation_body('false-grant',operationalAuthorizationIssued=True)
        r=self.import_statement(self.sign(unauthorized),'invalid');self.check('GOV_REGISTRATION_CANNOT_GRANT_AUTHORITY',r.returncode==1 and 'Audit identity/purpose differs' in r.stderr)
        self.register('route-bound',method='Profile');self.operation_id='route-bound';r,_=self.api_call('route-substitution',parse_rpc=False)
        self.check('GOV_ROUTE_SUBSTITUTION_NO_RECEIPT',self.count('ei_audit_receipts')==before and 'x-ei-audit-receipt' not in r.stdout)
        receipt=self.create_unresolved('review-precommit')
        mapping=self.request('/energy/audit/operations/review-precommit')
        self.check('GOV_LOST_RESPONSE_OPERATION_LOOKUP',mapping['body']['receiptId']==receipt and mapping['body']['binding']['commandSHA256']==self.registry['review-precommit']['commandSHA256'],{'mapping':mapping})
        self.operation_id='review-precommit';count=self.count('ei_audit_receipts');self.api_call('consumed-id',parse_rpc=False);self.operation_id=None
        self.check('GOV_CONSUMED_ID_REFUSED_WITHOUT_REPLAY',self.count('ei_audit_receipts')==count)
        self.check('GOV_ASSESSMENT_REQUIRES_EXTERNAL_EVIDENCE',self.proposal(receipt)['status']!=200)
        evidence=self.evidence('review-precommit',receipt,authorityRevoked=False)
        self.check('GOV_MISSING_REVOCATION_ATTESTATION_REFUSED',self.import_statement(self.sign(evidence),'evidence').returncode==1)
        self.check('GOV_EXACT_EVIDENCE_IMPORTED',self.import_statement(self.sign(self.evidence('review-precommit',receipt)),'evidence').returncode==0)
        proposal=self.proposal(receipt);self.check('GOV_PROPOSAL_CAPTURED',proposal['status']==200,{'proposal':proposal})
        stale_decision=self.decision(receipt,proposal['body'])
        time.sleep(.02)
        refreshed=self.evidence('review-precommit',receipt,readbackEvidenceSHA256=hashlib.sha256(b'renewed-readback-fixture').hexdigest())
        self.check('GOV_REFRESHED_EVIDENCE_APPENDED',self.import_statement(self.sign(refreshed),'evidence').returncode==0)
        self.check('GOV_STALE_CAPTURED_PROPOSAL_REFUSED',self.reconcile(receipt,stale_decision)['status']!=200)
        proposal=self.proposal(receipt)
        decision=self.decision(receipt,proposal['body'])
        invalid=copy.deepcopy(decision);invalid['body']['rationale']='tampered'
        self.check('GOV_REVIEW_SIGNATURE_TAMPER_REFUSED',self.reconcile(receipt,invalid)['status']!=200)
        wrong=self.sign(dict(decision['body'],signerPrincipal=self.policy['authority']['principal']),'authority')
        self.check('GOV_AUTHORITY_CANNOT_REVIEW',self.reconcile(receipt,wrong)['status']!=200)
        stale=self.decision(receipt,proposal['body'],expiresAtMs=int(time.time()*1000)-1)
        self.check('GOV_EXPIRED_REVIEW_REFUSED',self.reconcile(receipt,stale)['status']!=200)
        swapped=self.decision(receipt,proposal['body'],proposalSHA256='0'*64)
        self.check('GOV_PROPOSAL_SUBSTITUTION_REFUSED',self.reconcile(receipt,swapped)['status']!=200)
        for point in ('before-reconciliation-commit','after-reconciliation-commit'):
            self.start_api(fault=point)
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(self.reconcile,receipt,decision)
                deadline=time.monotonic()+8
                while time.monotonic()<deadline and not (self.faultdir/point).exists():time.sleep(.05)
                self.check('GOV_BARRIER_'+point.upper().replace('-','_'),(self.faultdir/point).exists())
                self.command('crash-'+point,['docker','kill','--signal','KILL',self.api])
                try:future.result(timeout=15)
                except (json.JSONDecodeError,RuntimeError):pass
            rows=int(self.query('review-count','SELECT count(*) FROM ei_audit_reconciliations;').stdout.strip())
            self.check('GOV_ATOMIC_'+point.upper().replace('-','_'),rows==(0 if point.startswith('before') else 1))
            self.start_api()
        result=self.reconcile(receipt,decision);again=self.reconcile(receipt,decision)
        self.check('GOV_IDENTICAL_REVIEW_RECEIPT_AFTER_LOST_RESPONSE',result['status']==200 and result==again,{'result':result})
        conflict=self.decision(receipt,proposal['body'])
        self.check('GOV_CONFLICTING_REVIEW_REFUSED',self.reconcile(receipt,conflict)['status']!=200)
        lookup=self.receipt(receipt)
        self.check('GOV_AUDIT_REVIEW_COMPLETE_OPERATION_STILL_HELD',lookup['body']['requiresReconciliation'] is False and lookup['body']['requiresOperationalReconciliation'] is True and lookup['body']['state']=='INTENT' and result['body']['controlAction']=='DENY' and result['body']['permissionRestored'] is False,{'lookup':lookup})
        self.operation_id='review-precommit';count=self.count('ei_audit_receipts');self.api_call('post-review-reuse',parse_rpc=False);self.operation_id=None
        self.check('GOV_REVIEW_DOES_NOT_REUSE_OLD_OPERATION',self.count('ei_audit_receipts')==count)
        self.check('GOV_RECONCILIATION_EVENT_ONCE',self.query('review-events',"SELECT count(*) FROM ei_audit_outbox WHERE phase='RECONCILIATION';").stdout.strip()=='1')
        concurrent_receipt=self.create_unresolved('concurrent-review')
        self.check('GOV_CONCURRENT_EVIDENCE_IMPORTED',self.import_statement(self.sign(self.evidence('concurrent-review',concurrent_receipt)),'evidence').returncode==0)
        concurrent_proposal=self.proposal(concurrent_receipt)
        approval=self.decision(concurrent_receipt,concurrent_proposal['body'])
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:self.reconcile(concurrent_receipt,approval),range(2)))
        self.check('GOV_CONCURRENT_DUPLICATE_IDENTICAL_RECEIPTS',results[0]['status']==200 and results[0]==results[1],{'receipts':results})
        self.check('GOV_CONCURRENT_DECISION_EVENT_ONCE',self.query('concurrent-events',"SELECT count(*) FROM ei_audit_outbox WHERE phase='RECONCILIATION' AND receipt='"+concurrent_receipt+"'::uuid;").stdout.strip()=='1')
        self.check('GOV_RECONCILIATION_AUDIT_DELIVERED',self.drain('review-drain').returncode==0)
        self.check('GOV_EXTERNAL_INTENTS_ACKS_UNCHANGED',all(hashlib.sha256(store.path.read_bytes()).hexdigest()==sha and store.inspect()['state']=='PENDING' for store,sha in self.tokens.values()))
        archive_text=self.query('persisted-review-archives',"SELECT json_build_object('receiptId',receipt::text,'decisionCanonical',decision,'decisionSHA256',decision_sha,'resultCanonical',result,'resultSHA256',result_sha)::text FROM ei_audit_reconciliations ORDER BY receipt;").stdout
        self.review_archives=[json.loads(line) for line in archive_text.strip().splitlines()]
        self.binding_archives=[json.loads(line) for line in self.query('persisted-binding-archives',"SELECT json_build_object('operationId',operation_id,'bindingCanonical',binding,'bindingSHA256',binding_sha,'registrationArchive',binding_envelope::json)::text FROM ei_governed_operations ORDER BY operation_id;").stdout.strip().splitlines()]
        verified=True
        import subprocess
        for index,record in enumerate(self.review_archives):
            signed=json.loads(record['decisionCanonical']);envelope=signed['signedEnvelope'];encoded=canonical(envelope['body'])
            pub=self.directory/('review-verifier-'+str(index)+'.pem');sig=self.directory/('review-verifier-'+str(index)+'.der')
            pub.write_text(signed['publicKeyPEM']);sig.write_bytes(base64.b64decode(envelope['signatureBase64']))
            checked=subprocess.run(['openssl','dgst','-sha384','-verify',str(pub),'-signature',str(sig)],input=encoded,capture_output=True,timeout=5)
            final=json.loads(record['resultCanonical'])
            verified=verified and checked.returncode==0 and hashlib.sha256(pub.read_bytes()).hexdigest()==signed['publicKeySHA256'] and digest(envelope)==record['decisionSHA256'] and hashlib.sha256(record['resultCanonical'].encode()).hexdigest()==record['resultSHA256'] and final['receiptId']==record['receiptId'] and final['controlAction']=='DENY' and final['permissionRestored'] is False
        self.check('GOV_PERSISTED_SIGNED_DECISIONS_INDEPENDENTLY_VERIFIED',verified and len(self.review_archives)==2)
        self.final_result=result['body']
    def save(self,error=None):
        super().save(error);p=self.directory/'summary.json';s=json.loads(p.read_text());s.update(kind='GOVERNED_AUDIT_IDENTITY_AND_ACCOUNTABLE_REVIEW_QUALIFICATION',governanceHarnessSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),governanceChecks=[x for x in self.results if x['name'].startswith('GOV_')],reviewResult=getattr(self,'final_result',None),persistedReviewArchives=getattr(self,'review_archives',[]),persistedBindingArchives=getattr(self,'binding_archives',[]),evidenceBoundary='Authority-signed external attestation and separate reviewer signature; no independent native Source/plant reobservation or R06 business-store retirement.',operationalAuthorizationIssued=False,domainAdmission=False,V003Reopened=False);p.write_text(json.dumps(s,indent=2)+'\n')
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
    print(json.dumps({'result':'FAIL' if error else 'PASS_AUDIT_RECONCILIATION_OPERATION_HELD','error':error,'checks':len(f.results)}));return bool(error)
if __name__=='__main__':raise SystemExit(main())
