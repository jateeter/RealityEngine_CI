"""Original-service outbox -> signed native publication -> mTLS readback -> local confirm.

Signing is external. This module only verifies public keys. The original receipt,
intent, plant and authority state are immutable. No distributed transaction is claimed.
"""
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid
import energy_operational_reconciliation as op

TABLE='ei_operational_publication_attempts'


def _row(backend,target,db):
    _,saved=target.inputs()
    receipt=op._record(backend,target,db,saved['writerRevision'])
    if receipt is None: raise ValueError('Original durable operational retirement required')
    encoded=op.canonical(receipt).decode(); sha=hashlib.sha256(encoded.encode()).hexdigest()
    return receipt,encoded,sha


def prepare(backend,target,policy,binding,signer_principal):
    op.check_binding(policy,binding)
    if not isinstance(signer_principal,str) or not signer_principal:raise ValueError('Explicit native publication authority required')
    with closing(backend._open_service(target)) as db:
        receipt,encoded,sha=_row(backend,target,db)
        if receipt['operationId']!=binding['operationId'] or receipt['proposal']['bindingSHA256']!=op.digest(binding) or receipt['proposal']['policySHA256']!=op.digest(policy):
            raise ValueError('Original operational policy/binding differs')
        db.execute(f'CREATE TABLE IF NOT EXISTS {TABLE}(receipt_sha TEXT PRIMARY KEY,body TEXT NOT NULL,body_sha TEXT NOT NULL,envelope TEXT,envelope_sha TEXT,native_result TEXT,native_result_sha TEXT)')
        old=db.execute(f'SELECT body,body_sha FROM {TABLE} WHERE receipt_sha=?',(sha,)).fetchone()
        if old:
            body=json.loads(old[0])
            if hashlib.sha256(old[0].encode()).hexdigest()!=old[1] or body['signerPrincipal']!=signer_principal:raise ValueError('Stored publication preparation differs')
            return body
        at=int(time.time()*1000)
        body={'kind':'EI_OPERATIONAL_RETIREMENT_PUBLICATION','publicationId':str(uuid.uuid5(uuid.NAMESPACE_URL,'energy-retirement:'+sha)),
            'receiptId':receipt['auditReceiptId'],'operationId':binding['operationId'],'bindingSHA256':op.digest(binding),
            'operationalReceiptSHA256':sha,'operationalReceiptCanonical':encoded,'signerPrincipal':signer_principal,
            'scope':binding['scope'],'issuedAtMs':at,'expiresAtMs':at+3600000,'operationalAuthorizationIssued':False}
        text=op.canonical(body).decode()
        if len(text.encode())>65536 or len(encoded.encode())>56000:raise ValueError('Native publication size bound exceeded')
        db.execute(f'INSERT INTO {TABLE}(receipt_sha,body,body_sha) VALUES(?,?,?)',(sha,text,op.digest(body)));db.commit()
        return body


def verify_envelope(envelope,public_key,public_key_sha,openssl='openssl'):
    if set(envelope)!={'body','signatureBase64'}:raise ValueError('Exact signed publication envelope required')
    key=Path(public_key).read_bytes()
    if hashlib.sha256(key).hexdigest()!=op._sha(public_key_sha) or key.count(b'-----BEGIN PUBLIC KEY-----')!=1:
        raise ValueError('Pinned publication authority public key required')
    signature=base64.b64decode(envelope['signatureBase64'],validate=True)
    if len(signature)>4096:raise ValueError('Signature bound exceeded')
    # Task-private copied public verifier material only; no signing/private-key access.
    with tempfile.TemporaryDirectory(prefix='ei-publication-verify-') as temp:
        root=Path(temp);(root/'public.pem').write_bytes(key);(root/'signature.der').write_bytes(signature)
        result=subprocess.run([openssl,'dgst','-sha384','-verify',str(root/'public.pem'),'-signature',str(root/'signature.der')],input=op.canonical(envelope['body']),capture_output=True,timeout=5)
        if result.returncode:raise ValueError('Publication signature invalid')


def _verify_result(body,result):
    expected={'kind':'EI_NATIVE_OPERATIONAL_RETIREMENT_PUBLICATION','publicationId':body['publicationId'],
        'receiptId':body['receiptId'],'operationId':body['operationId'],'bindingSHA256':body['bindingSHA256'],
        'bodySHA256':op.digest(body),'operationalReceiptSHA256':body['operationalReceiptSHA256'],
        'disposition':'NOMINAL_OPERATIONAL_RETIREMENT_PUBLISHED','serviceRetired':True,'simulationOnly':True,
        'originalHttpState':'INTENT','originalHttpCompletionInferred':False,'controlAction':'DENY',
        'commandRetried':False,'ackWritten':False,'permissionRestored':False,'operationalAuthorizationIssued':False,'domainAdmission':False}
    if any(result.get(k)!=v for k,v in expected.items()):raise ValueError('Native publication readback differs')
    original=json.loads(body['operationalReceiptCanonical'])
    if result.get('outcome')!=original['outcome'] or result.get('proposalSHA256')!=original['proposalSHA256'] or result.get('authorityPrincipal')!=body['signerPrincipal']:
        raise ValueError('Native retirement outcome/reviewer join differs')


def publish(backend,target,policy,binding,envelope,public_key,public_key_sha,*,request=op.audit_request,checkpoint=lambda _:None):
    op.check_binding(policy,binding)
    envelope=json.loads(op.canonical(envelope));body=envelope['body']
    verify_envelope(envelope,public_key,public_key_sha)
    with closing(backend._open_service(target)) as db:
        _,_,sha=_row(backend,target,db)
        row=db.execute(f'SELECT body,body_sha,envelope,envelope_sha FROM {TABLE} WHERE receipt_sha=?',(sha,)).fetchone()
        if row is None or row[0]!=op.canonical(body).decode() or row[1]!=op.digest(body):raise ValueError('Signed publication differs from durable original preparation')
        encoded=op.canonical(envelope).decode()
        if row[2] is not None and (row[2]!=encoded or row[3]!=op.digest(envelope)):raise ValueError('Publication envelope already frozen')
        db.execute(f'UPDATE {TABLE} SET envelope=?,envelope_sha=? WHERE receipt_sha=?',(encoded,op.digest(envelope),sha));db.commit()
    checkpoint('after_local_envelope_commit')
    path='/energy/audit/receipts/'+body['receiptId']
    # Read first: recover a native commit lost before local confirmation, including after signature expiry.
    native=request(policy,binding,path)
    if native.get('receipt')!=body['receiptId'] or native.get('governedBinding')!={'operationId':binding['operationId'],'bindingSHA256':op.digest(binding)}:
        raise ValueError('Native original audit receipt differs')
    result=native.get('operationalRetirement')
    if result is None:
        if native.get('state')!='INTENT':raise ValueError('Native original unresolved intent required')
        if not body['issuedAtMs']<=int(time.time()*1000)<body['expiresAtMs']:raise ValueError('Publication expired; no automatic replacement or fresh action')
        request(policy,binding,path+'/operational-publication','POST',envelope)
        checkpoint('after_native_response')
        native=request(policy,binding,path);result=native.get('operationalRetirement')
    if not isinstance(result,dict):raise ValueError('Committed native publication readback required')
    _verify_result(body,result)
    if result.get('authorityKeySHA256')!=public_key_sha or native.get('state')!='INTENT' or native.get('originalHttpCompletionUnknown') is not True or native.get('requiresOperationalReconciliation') is not False:
        raise ValueError('Native authority, original state or operational flag differs')
    checkpoint('after_native_readback')
    with closing(backend._open_service(target)) as db:
        _,_,sha=_row(backend,target,db)
        encoded=op.canonical(result).decode()
        old=db.execute(f'SELECT native_result,native_result_sha FROM {TABLE} WHERE receipt_sha=?',(sha,)).fetchone()
        if old[0] is not None and old!=(encoded,op.digest(result)):raise ValueError('Conflicting local native confirmation')
        db.execute(f'UPDATE {TABLE} SET native_result=?,native_result_sha=? WHERE receipt_sha=?',(encoded,op.digest(result),sha))
        checkpoint('before_local_confirmation_commit');db.commit();checkpoint('after_local_confirmation_commit')
    return {'status':'NATIVE_COMMIT_CONFIRMED','publicationId':body['publicationId'],'nativeResult':result,
        'nativeAuditDelivery':native.get('delivery'),'commandRetried':False,'ackWritten':False,'permissionRestored':False}


def inspect(backend,target):
    with closing(backend._open_service(target)) as db:
        _,_,sha=_row(backend,target,db)
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone():return None
        row=db.execute(f'SELECT body,body_sha,envelope,envelope_sha,native_result,native_result_sha FROM {TABLE} WHERE receipt_sha=?',(sha,)).fetchone()
        if row is None:return None
        for index in (0,2,4):
            if row[index] is not None and hashlib.sha256(row[index].encode()).hexdigest()!=row[index+1]:raise ValueError('Durable publication integrity differs')
        return {'status':'NATIVE_COMMIT_CONFIRMED' if row[4] else 'PENDING_NATIVE_CONFIRMATION','body':json.loads(row[0]),'nativeResult':None if row[4] is None else json.loads(row[4])}
