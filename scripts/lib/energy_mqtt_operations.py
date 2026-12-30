"""Offline MQTT operating profiles, exact CN ACLs and readiness observations.

No issuer appointment, run permission, deployment or control authority is created.
Broker CN ACLs require a governed CA with unique active names; declared leaf pins
are preflight evidence, not a broker client-fingerprint enforcement mechanism.
"""
import hashlib
import json
from pathlib import Path
import re
import ssl
import subprocess
from urllib.parse import urlsplit

IDENT=re.compile(r'[A-Za-z0-9_.-]{1,80}\Z')
SHA=re.compile(r'[0-9a-f]{64}\Z')


def exact(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys):raise ValueError('Exact operating-profile fields required')


def identifier(value):
    if not isinstance(value,str) or not IDENT.fullmatch(value) or value.upper().startswith(('UNASSIGNED','REPLACE','EXAMPLE')):
        raise ValueError('Appointed bounded identity required')
    return value


def fingerprint(value):
    if not isinstance(value,str) or not SHA.fullmatch(value) or len(set(value))==1:raise ValueError('Real SHA-256 pin required')
    return value


def positive(value,maximum):
    if type(value) is not int or not 0<value<=maximum:raise ValueError('Bounded positive operating limit required')
    return value


def validate(profile):
    exact(profile,['kind','deploymentId','issuer','appointments','broker','principals','certificatePolicy','monitoring'])
    if profile['kind']!='ENERGY_MQTT_OPERATING_PROFILE_V1':raise ValueError('Operating profile version differs')
    identifier(profile['deploymentId'])
    issuer=profile['issuer'];exact(issuer,['authorityId','caSHA256','namePolicy'])
    identifier(issuer['authorityId']);fingerprint(issuer['caSHA256'])
    if issuer['namePolicy']!='UNIQUE_ACTIVE_CN_PER_ROLE':raise ValueError('Governed unique certificate names required')
    roles=profile['appointments'];exact(roles,['identityAuthority','securityReviewer','operator','onCall'])
    for value in roles.values():identifier(value)
    if roles['securityReviewer'] in (roles['identityAuthority'],roles['operator']):raise ValueError('Separate non-author security reviewer required')
    broker=profile['broker'];exact(broker,['url','serverCertificateSHA256'])
    if not isinstance(broker['url'],str):raise ValueError('Explicit broker URL required')
    url=urlsplit(broker['url'])
    if url.scheme!='mqtts' or not url.hostname or url.username or url.password or url.path not in ('','/') or url.query or url.fragment:
        raise ValueError('Explicit mqtts broker endpoint required')
    if url.port is not None and not 1<=url.port<=65535:raise ValueError('Broker port differs')
    fingerprint(broker['serverCertificateSHA256'])
    principals=profile['principals']
    if not isinstance(principals,list) or not 2<=len(principals)<=64:raise ValueError('Bounded explicit principals required')
    names=set();pins={broker['serverCertificateSHA256']};ids=set();seen_roles=set()
    for principal in principals:
        exact(principal,['id','cn','certificateSHA256','role','owner','session','sourceIds'])
        for key in ('id','cn','owner','session'):identifier(principal[key])
        fingerprint(principal['certificateSHA256'])
        if principal['cn'] in names or principal['id'] in ids or principal['certificateSHA256'] in pins:raise ValueError('Unique principal, certificate and CN required')
        names.add(principal['cn']);ids.add(principal['id']);pins.add(principal['certificateSHA256'])
        if principal['role'] not in ('producer','collector','observer'):raise ValueError('Unknown MQTT role')
        seen_roles.add(principal['role'])
        sources=principal['sourceIds']
        if not isinstance(sources,list) or not 1<=len(sources)<=64 or any(not isinstance(s,str) for s in sources) or len(set(sources))!=len(sources):raise ValueError('Bounded unique Source scope required')
        for source in sources:
            identifier(source)
            if len(topic(principal,source).encode())>192:raise ValueError('Bounded exact topic required')
    if not {'producer','collector'}<=seen_roles:raise ValueError('Separate producer and collector roles required')
    scopes={role:{topic(p,s) for p in principals if p['role']==role for s in p['sourceIds']} for role in seen_roles}
    if scopes['producer']!=scopes['collector'] or not scopes.get('observer',set())<=scopes['producer']:
        raise ValueError('Producer/collector exact scopes must join; observers cannot widen scope')
    policy=profile['certificatePolicy'];exact(policy,['renewBeforeSeconds','maxLeafLifetimeSeconds','crlMaxAgeSeconds'])
    for key in policy:positive(policy[key],366*86400)
    if policy['renewBeforeSeconds']>=policy['maxLeafLifetimeSeconds']:raise ValueError('Renewal window must precede expiry')
    monitor=profile['monitoring'];exact(monitor,['statusMaxAgeMs','futureClockToleranceMs'])
    positive(monitor['statusMaxAgeMs'],60000)
    if type(monitor['futureClockToleranceMs']) is not int or not 0<=monitor['futureClockToleranceMs']<=5000:raise ValueError('Bounded clock tolerance required')
    return profile


def topic(principal,source):return f"re/energy/v004/{principal['owner']}/{principal['session']}/telemetry/{source}"


def acl(profile):
    validate(profile);lines=['# Generated exact CN scopes; unlisted names/topics are denied.']
    for principal in sorted(profile['principals'],key=lambda x:x['cn']):
        lines+=['','user '+principal['cn']]
        access='write' if principal['role']=='producer' else 'read'
        lines += ['topic '+access+' '+topic(principal,source) for source in sorted(principal['sourceIds'])]
    return '\n'.join(lines)+'\n'


def checklist(profile):
    validate(profile)
    return {'kind':'ENERGY_MQTT_PREPARATION_ONLY','deploymentId':profile['deploymentId'],
        'profileSHA256':hashlib.sha256(json.dumps(profile,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
        'runPermission':False,'productionQualified':False,'operationalAuthorityIssued':False,
        'requiredBeforeRun':['owner approval of exact scope/window/heads/endpoints','Claude acknowledgment of free runtime window',
            'appointed authority and non-author reviewer evidence','actual certificate/CA/CRL preflight',
            'issuer inventory confirms unique active role CNs','reviewed exact-topic ACL and native Source authority',
            'operator/on-call acknowledgment, monitoring and rollback plan'],
        'requiredWireChecks':['wrong principal/topic and anonymous refusal','expired/revoked certificate refusal',
            'disconnect old sessions on revocation; fresh-handshake proof','new-role rotation without auto regrant',
            'native Source/readback and independent observed result','health alarms, cleanup and evidence retention']}


def inspect_certificates(profile,material,*,openssl='openssl',now_ms):
    validate(profile);exact(material,['ca','crl','server','clients','issuerInventory'])
    if set(material['clients'])!={p['id'] for p in profile['principals']}:raise ValueError('Exact client certificate inventory required')
    def path(value):
        p=Path(value)
        if not p.is_absolute() or not p.is_file() or p.is_symlink():raise ValueError('Existing absolute certificate material required')
        return str(p)
    ca,crl,server=map(path,(material['ca'],material['crl'],material['server']))
    def run(*args):
        result=subprocess.run([openssl,*args],capture_output=True,text=True,timeout=10)
        if result.returncode:raise ValueError('Offline certificate verification failed')
        return result.stdout
    def cert_pin(name):return hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(name).read_text())).hexdigest()
    if cert_pin(ca)!=profile['issuer']['caSHA256'] or cert_pin(server)!=profile['broker']['serverCertificateSHA256']:
        raise ValueError('CA/server identity pin differs')
    records={}
    inventory=Path(path(material['issuerInventory'])).read_bytes()
    active={}
    for line in inventory.decode('utf-8').splitlines():
        if not line:continue
        columns=line.split('\t')
        if len(columns)!=6 or columns[0] not in ('V','R','E'):raise ValueError('Complete issuer inventory required')
        if columns[0]=='V':
            common=re.findall(r'(?:^|/)CN=([A-Za-z0-9_.-]+)(?:/|$)',columns[5])
            if len(common)!=1:raise ValueError('Bounded issuer inventory CN required')
            active.setdefault(common[0],[]).append(int(columns[3],16))
    def inspect(name,expected,purpose,cn=None):
        name=path(name)
        if cert_pin(name)!=expected:raise ValueError('Certificate identity pin differs')
        args=['verify','-CAfile',ca,'-CRLfile',crl,'-crl_check','-attime',str(now_ms//1000),'-purpose',purpose]
        if purpose=='sslserver':args+=['-verify_hostname',urlsplit(profile['broker']['url']).hostname]
        run(*args,name)
        subject=run('x509','-in',name,'-noout','-subject','-nameopt','sep_multiline,sname')
        names=re.findall(r'^\s*CN\s*=\s*([A-Za-z0-9_.-]+)\s*$',subject,re.M)
        if cn is not None and names!=[cn]:raise ValueError('Certificate role CN differs')
        serial=int(run('x509','-in',name,'-noout','-serial').strip().split('=',1)[1],16)
        if len(names)!=1 or active.get(names[0])!=[serial]:raise ValueError('Issuer inventory must show one exact active CN/serial')
        dates=dict(line.split('=',1) for line in run('x509','-in',name,'-noout','-dates').splitlines())
        before,after=(int(ssl.cert_time_to_seconds(dates[k])) for k in ('notBefore','notAfter'))
        if after-before>profile['certificatePolicy']['maxLeafLifetimeSeconds']:raise ValueError('Leaf lifetime exceeds policy')
        return {'certificateSHA256':expected,'secondsToExpiry':after-now_ms//1000,
            'renewalRequired':after-now_ms//1000<=profile['certificatePolicy']['renewBeforeSeconds']}
    records['server']=inspect(server,profile['broker']['serverCertificateSHA256'],'sslserver')
    for principal in profile['principals']:
        records[principal['id']]=inspect(material['clients'][principal['id']],principal['certificateSHA256'],'sslclient',principal['cn'])
    dates=dict(line.split('=',1) for line in run('crl','-in',crl,'-noout','-lastupdate','-nextupdate').splitlines())
    last,next_update=(int(ssl.cert_time_to_seconds(dates[k])) for k in ('lastUpdate','nextUpdate'))
    if not last<=now_ms//1000<next_update or now_ms//1000-last>profile['certificatePolicy']['crlMaxAgeSeconds']:
        raise ValueError('CRL expired, future-dated or too old')
    return {'kind':'OFFLINE_CERTIFICATE_PREFLIGHT','certificates':records,'crlAgeSeconds':now_ms//1000-last,
        'issuerInventorySHA256':hashlib.sha256(inventory).hexdigest(),
        'runPermission':False,'productionQualified':False,'wireRevocationVerified':False}


def health(profile,sample,*,now_ms):
    validate(profile);exact(sample,['observedAtMs','statusUpdatedAtMs','controlResponded','status'])
    for key in ('observedAtMs','statusUpdatedAtMs'):
        if type(sample[key]) is not int:raise ValueError('Observed integer timestamp required')
    status=sample['status'];limit=profile['monitoring'];alerts=[]
    if not isinstance(status,dict):raise ValueError('Explicit collector status required')
    for key in ('observedAtMs','statusUpdatedAtMs'):
        age=now_ms-sample[key]
        if age>limit['statusMaxAgeMs'] or age < -limit['futureClockToleranceMs']:alerts.append('STALE_OR_FUTURE_'+key)
    if sample['controlResponded'] is not True:alerts.append('CONTROL_UNAVAILABLE')
    if status.get('phase')!='COLLECTING' or status.get('ready') is not True or status.get('workerAlive') is not True:alerts.append('COLLECTION_NOT_READY')
    if status.get('error'):alerts.append('COLLECTOR_ERROR')
    return {'kind':'MQTT_LOCAL_HEALTH_ASSESSMENT','deploymentId':profile['deploymentId'],
        'healthy':not alerts,'alerts':alerts,'runPermission':False,'operationalAuthorityIssued':False}


def rotation(old,new):
    validate(old);validate(new)
    if old['deploymentId']!=new['deploymentId'] or old['issuer']!=new['issuer'] or old['broker']!=new['broker']:
        raise ValueError('Trust-anchor/server change requires separate reviewed migration')
    previous={p['id']:p for p in old['principals']};following={p['id']:p for p in new['principals']}
    if set(previous)!=set(following):raise ValueError('Principal reassignment requires separate approval')
    changed=[];old_names={p['cn'] for p in previous.values()};old_pins={p['certificateSHA256'] for p in previous.values()}
    for ident,p in previous.items():
        q=following[ident]
        if any(p[k]!=q[k] for k in ('role','owner','session','sourceIds')):raise ValueError('Rotation cannot change scope')
        if p['certificateSHA256']!=q['certificateSHA256']:
            if q['cn'] in old_names or q['certificateSHA256'] in old_pins:raise ValueError('New unique CN and leaf required to fence old identities')
            changed.append(ident)
        elif p['cn']!=q['cn']:raise ValueError('CN change requires new certificate')
    if not changed:raise ValueError('No certificate rotation proposed')
    return {'kind':'MQTT_ROTATION_PLAN_ONLY','changedPrincipals':changed,'runPermission':False,'commandsExecuted':0,
        'steps':['approve exact old/new profiles and window','quiesce producer; HOLD/stop and drain collector/native lease',
            'issue new unique-CN leaf through appointed issuer; validate offline','retire old collector binding with accountable receipt',
            'revoke old leaves; generate fresh CRL; deploy reviewed CRL/ACL atomically',
            'disconnect old sessions; recreate TLS contexts under approved service procedure',
            'prove old leaf/CN denied at fresh handshake and topic ACL','authorize new binding explicitly; reconcile and resume',
            'verify native readback/health and archive receipts; rollback remains HOLD, never restores revoked identity']}


def metrics(report):
    identifier(report['deploymentId'])
    label='deployment="'+report['deploymentId']+'"'
    return '# TYPE energy_mqtt_operating_health gauge\nenergy_mqtt_operating_health{'+label+'} '+('1' if report['healthy'] else '0')+'\n'
