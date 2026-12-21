"""Read-only bridge from existing energy intent identity to an audit binding.

The authority must sign the exported object. Export is never an execution grant.
"""
import hashlib,json,time

def canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()
def export_binding(store,*,action_id,source_id,authority_id,enrollment_id,scope,client_sha,signer,service='api.InternalService',method='Settings',now_ms=None):
    state=store.inspect();command=store.command()
    if state['state']!='PENDING' or command is None:raise ValueError('Existing PENDING command intent required')
    if set(command)!={'plantBindingSHA256','command'} or set(command['command'])!={'id','storagePowerKw','expectedStateSHA256'}:raise ValueError('Exact original command/plant/state envelope required')
    # Preserve the original store's byte representation/hash, including numeric formatting.
    original=json.dumps(command,sort_keys=True,separators=(',',':'),allow_nan=False)
    sha=hashlib.sha256(original.encode()).hexdigest()
    if state['commandSHA256']!=sha:raise ValueError('Original intent digest differs')
    at=int(time.time()*1000) if now_ms is None else now_ms
    return {'kind':'EI_GOVERNED_AUDIT_BINDING','bindingPurpose':'AUDIT_CORRELATION_ONLY','operationId':command['command']['id'],'actionId':action_id,'writerScopeSHA256':store.scope,'commandSHA256':sha,'commandEnvelopeCanonical':original,'plantBindingSHA256':command['plantBindingSHA256'],'expectedStateSHA256':command['command']['expectedStateSHA256'],'sourceId':source_id,'authorityId':authority_id,'enrollmentId':enrollment_id,'scope':scope,'clientCertificateSHA256':client_sha,'service':service,'method':method,'signerPrincipal':signer,'issuedAtMs':at,'expiresAtMs':at+600000,'operationalAuthorizationIssued':False}
