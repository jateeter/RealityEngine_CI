"""Owner-reviewed session grant proposals and corroboration; no issuance or deployment."""
import hashlib
import json
import re
import time
from energy_mqtt_operations import validate,checklist
IDENT=re.compile(r'[A-Za-z0-9_.-]{1,127}\Z')
def identifier(value):
    if not isinstance(value,str) or not IDENT.fullmatch(value):raise ValueError('Bound session identifier required')
    return value

def make_policy(profile,*,expires_at,operation_id,generation=1,previous_generation=0):
    validate(profile);identifier(operation_id)
    if type(generation) is not int or type(previous_generation) is not int or not 1<=generation<=1000000 or generation!=previous_generation+1:raise ValueError('Exact successor generation required')
    records=[]
    for p in profile['principals']:
        for purpose in ('primary','negative'):
            records.append({'cn':p['cn'],'leafSHA256':p['certificateSHA256'],'clientId':identifier(p['cn']+'.'+p['session']+'.'+purpose),'generation':generation,'previousGeneration':previous_generation,'operationId':identifier(operation_id+'.'+p['id']+'.'+purpose),'purpose':purpose})
    result={'kind':'BOUND_MQTT_SESSION_POLICY_V1','namespace':profile['deploymentId'],'profileCanonicalSHA256':checklist(profile)['profileSHA256'],'expiresAtUnixSeconds':expires_at,'records':records}
    validate_policy(profile,result);return result

def validate_policy(profile,policy,*,now=None):
    validate(profile);now=int(time.time()) if now is None else now
    if not isinstance(policy,dict) or set(policy)!={'kind','namespace','profileCanonicalSHA256','expiresAtUnixSeconds','records'}:raise ValueError('Exact session policy fields required')
    expiry=policy['expiresAtUnixSeconds']
    if policy['kind']!='BOUND_MQTT_SESSION_POLICY_V1' or policy['namespace']!=profile['deploymentId'] or policy['profileCanonicalSHA256']!=checklist(profile)['profileSHA256']:raise ValueError('Session policy/profile binding differs')
    identifier(policy['namespace'])
    if type(expiry) is not int or not now<expiry<=now+86400:raise ValueError('Explicit future session expiry within one day required')
    principals={p['cn']:p for p in profile['principals']};seen=set();ids=set();ops=set()
    rows=policy['records']
    if not isinstance(rows,list) or len(rows)!=2*len(principals) or len(rows)>32:raise ValueError('Exact bounded primary/negative grants required')
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'cn','leafSHA256','clientId','generation','previousGeneration','operationId','purpose'}:raise ValueError('Exact session grant fields required')
        identifier(row['cn']);p=principals.get(row['cn']);purpose=row['purpose']
        if p is None or purpose not in ('primary','negative') or row['leafSHA256']!=p['certificateSHA256']:raise ValueError('Session CN/leaf/purpose differs')
        if row['clientId']!=identifier(p['cn']+'.'+p['session']+'.'+purpose):raise ValueError('Client ID must bind exact CN/session/purpose')
        if type(row['generation']) is not int or type(row['previousGeneration']) is not int or not 1<=row['generation']<=1000000 or row['generation']!=row['previousGeneration']+1:raise ValueError('Exact successor generation required')
        identifier(row['operationId'])
        if (row['cn'],purpose) in seen or row['clientId'] in ids or row['operationId'] in ops:raise ValueError('Duplicate session grant')
        seen.add((row['cn'],purpose));ids.add(row['clientId']);ops.add(row['operationId'])
    return policy

def policy_text(profile,policy):
    validate_policy(profile,policy)
    lines=[f"EI_MQTT_SESSION_POLICY_V1\t{policy['namespace']}\t{policy['expiresAtUnixSeconds']}"]
    for r in sorted(policy['records'],key=lambda r:r['clientId']):
        lines.append('\t'.join(str(r[k]) for k in ('cn','clientId','leafSHA256','generation','previousGeneration','operationId','purpose')))
    return '\n'.join(lines)+'\n'

def binding(policy,principal,purpose):
    rows=[r for r in policy['records'] if r['cn']==principal['cn'] and r['purpose']==purpose]
    if len(rows)!=1:raise ValueError('Exact session purpose required')
    return {'username':principal['cn'],'clientId':rows[0]['clientId']}

def corroborate_denial(receipt,logs):
    if receipt.get('reasonCode')!=135 or type(receipt.get('packetId')) is not int:raise ValueError('Specific client denial receipt required')
    client=identifier(receipt['clientId']);topic=receipt['topic'];mid=receipt['packetId']
    body=bytes.fromhex(receipt.get('rawPUBACKBodyHex',''))
    if not 1<=mid<=65535 or len(body) not in (3,4) or body[:3]!=mid.to_bytes(2,'big')+b'\x87' or (len(body)==4 and body[3]!=0):raise ValueError('Raw PUBACK body does not match denial')
    pattern=rf"^(?:[0-9]+: )?Denied PUBLISH from {re.escape(client)} \(d[01], q1, r0, m{mid}, '{re.escape(topic)}', \.\.\. \([0-9]+ bytes\)\)$"
    matches=[line for line in logs.splitlines() if re.fullmatch(pattern,line)]
    if len(matches)!=1:raise ValueError('One exact broker denial corroboration required')
    return {'clientReceipt':receipt,'brokerLogLine':matches[0],'brokerLogLineSHA256':hashlib.sha256(matches[0].encode()).hexdigest()}
