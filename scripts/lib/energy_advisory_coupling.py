"""Independent TEST_ONLY storage proposal policy; no model, signer or transport."""
from decimal import Decimal, InvalidOperation
import hashlib
import json
import time

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def authorize(accepted,evidence,*,now_ms=None):
    """Refuse authority escalation; return only a bounded storage operation.

    The caller must separately refresh native observations, enforce capability
    expectations and independently sign its exact native grant. This function
    never accepts model-supplied signatures, clocks, peer identities or grants.
    """
    task=accepted.get('task',{});result=accepted.get('result',{})
    now=int(time.time()*1000) if now_ms is None else now_ms
    if (accepted.get('status')!='ADVISORY_REQUIRES_INDEPENDENT_VALIDATION'
            or accepted.get('actuationAuthorized') is not False or accepted.get('completionVerified') is not False
            or task.get('role')!='dispatch-planner' or task.get('principal')!='energy-dispatch-planner'
            or task.get('operation')!='propose-storage-dispatch' or task.get('evidenceSHA256')!=digest(evidence)
            or type(task.get('expiresAtMs')) is not int or not now<task['expiresAtMs']):
        raise ValueError('Unchanged unexpired scoped advisory proposal required')
    if set(result)!={'assetId','operation','value','unit'} or result['assetId']!='battery' or result['operation']!='dispatch_kw' or result['unit']!='kW':
        raise ValueError('Only the independently selected storage operation is allowed')
    raw=result['value']
    if not isinstance(raw,str) or len(raw)>32:raise ValueError('Bounded exact decimal required')
    try:value=Decimal(raw)
    except InvalidOperation:raise ValueError('Exact decimal required')
    if not value.is_finite() or not Decimal('1')<=value<=Decimal('2'):raise ValueError('Independent TEST_ONLY 1–2 kW envelope exceeded')
    return {'assetId':'battery','operation':'dispatch_kw','value':raw,'unit':'kW'}
