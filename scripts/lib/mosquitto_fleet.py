"""Verify owner-declared off-host inventories; no network, deployment or authority changes."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}')
HEX = re.compile(r'[0-9a-f]{64}')
MAX_FILE = 8 * 1024 * 1024


def strict_json(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result: raise ValueError('Duplicate JSON field')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))


def read_regular(path, *, private=False):
    path = Path(path)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE:
            raise ValueError('Bounded single-link regular file required')
        if private and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise ValueError('Owner-private fleet policy required')
        raw = stream.read(MAX_FILE+1)
        if len(raw)>MAX_FILE: raise ValueError('File grew beyond the inventory limit')
        return raw


def load_policy(path):
    return validate_policy(strict_json(read_regular(path, private=True)))


def validate_policy(value):
    if (set(value) != {'kind','enabled','authorizedBy','challenge','maxAgeSeconds','hosts'}
        or value['kind'] != 'MOSQUITTO_FLEET_SCOPE_V1' or value['enabled'] is not True
        or not isinstance(value['authorizedBy'], str) or not value['authorizedBy'].strip()
        or not isinstance(value['challenge'], str) or not HEX.fullmatch(value['challenge'])
        or type(value['maxAgeSeconds']) is not int or not 1 <= value['maxAgeSeconds'] <= 3600
        or not isinstance(value['hosts'], list) or not 1 <= len(value['hosts']) <= 128):
        raise ValueError('Explicit enabled bounded fleet policy required')
    ids = set()
    for host in value['hosts']:
        if (set(host) != {'id','owner','publicKey','publicKeySHA256','requiredDockerContexts','requiredRepositories'}
            or not isinstance(host['id'], str) or not ID.fullmatch(host['id']) or host['id'] in ids
            or not isinstance(host['owner'], str) or not host['owner'].strip()
            or not isinstance(host['publicKey'], str) or not Path(host['publicKey']).is_absolute()
            or not isinstance(host['publicKeySHA256'], str) or not HEX.fullmatch(host['publicKeySHA256'])):
            raise ValueError('Unique accountable host and pinned public key required')
        ids.add(host['id'])
        for field in ('requiredDockerContexts','requiredRepositories'):
            rows = host[field]
            if (not isinstance(rows, list) or not rows or len(rows) > 128
                or any(not isinstance(x, str) or not ID.fullmatch(x) for x in rows)
                or len(rows) != len(set(rows))): raise ValueError('Explicit unique inspection scopes required')
    return value


def verify_signature(host, raw, signature, openssl):
    key = read_regular(host['publicKey'])
    # Fingerprint is DER SubjectPublicKeyInfo, not PEM formatting or certificate bytes.
    parsed = subprocess.run([openssl,'pkey','-pubin','-outform','DER'], input=key, capture_output=True, check=True, timeout=10).stdout
    if hashlib.sha256(parsed).hexdigest() != host['publicKeySHA256']: raise ValueError('Reviewer-pinned host key differs')
    description = subprocess.run([openssl,'pkey','-pubin','-text','-noout'], input=key, capture_output=True, check=True, timeout=10).stdout
    if b'ASN1 OID: secp384r1' not in description: raise ValueError('Selected ECDSA P-384/SHA-384 receipt profile required')
    signature_raw = read_regular(signature)
    if len(signature_raw) > 160: raise ValueError('Bounded ECDSA signature required')
    # Verify the same snapshots that were parsed/fingerprinted, never reopen caller paths.
    with tempfile.TemporaryDirectory(prefix='mqtt-fleet-verify-') as directory:
        public, sig = Path(directory)/'public.pem', Path(directory)/'signature.der'
        public.write_bytes(key); sig.write_bytes(signature_raw)
        public.chmod(0o600); sig.chmod(0o600)
        result = subprocess.run([openssl,'dgst','-sha384','-verify',str(public),'-signature',str(sig)],input=raw,capture_output=True,timeout=10)
        if result.returncode: raise ValueError('Host inventory signature invalid')


def disposition(report, policy, host, approved, now):
    if not isinstance(report,dict) or not isinstance(report.get('binding'),dict):raise ValueError('Inventory and binding objects required')
    if (report.get('kind') != 'V004_SCOPED_MOSQUITTO_RETIREMENT_INVENTORY'
        or report.get('hostId') != host['id'] or report.get('collectionChallenge') != policy['challenge']
        or report.get('binding', {}).get('image') != approved['image']
        or report.get('binding', {}).get('imageID') != approved['imageID']
        or report.get('servicesModified') is not False or report.get('imagesDeleted') is not False
        or report.get('v003') != 'CLOSED_UNCHANGED' or report.get('milestone') != 'release-v0.0.4'):
        raise ValueError('Inventory identity/challenge/image/release boundary differs')
    stamp = report['capturedAt']
    if not isinstance(stamp, str): raise ValueError('Explicit UTC timestamp required')
    captured = datetime.fromisoformat(stamp.replace('Z','+00:00'))
    if captured.tzinfo is None or not 0 <= (now-captured).total_seconds() <= policy['maxAgeSeconds']:
        raise ValueError('Stale/future inventory or unqualified host clock')
    contexts = report.get('dockerContexts'); repos = report.get('sourceRepositories')
    if not isinstance(contexts, list) or not isinstance(repos, list): raise ValueError('Complete scope lists required')
    def indexed(rows, key):
        result = {}
        for row in rows:
            if not isinstance(row, dict) or row.get(key) in result or not isinstance(row.get(key), str): raise ValueError('Duplicate/malformed inspected scope')
            result[row[key]] = row
        return result
    by_context, by_repo = indexed(contexts,'context'), indexed(repos,'repo')
    if not isinstance(report.get('commonBrokerListeners'),dict):raise ValueError('Listener inspection object required')
    incomplete = (report.get('dockerInspectionDeferred') is not False
        or report.get('hostProcessInspectionComplete') is not True
        or report.get('commonBrokerListeners',{}).get('status') != 'READ_COMPLETE'
        or not set(host['requiredDockerContexts']) <= set(by_context)
        or not set(host['requiredRepositories']) <= set(by_repo)
        or any(c.get('status') != 'READ_COMPLETE' for c in contexts)
        or any(by_repo.get(r,{}).get('status') != 'READ_COMPLETE' for r in host['requiredRepositories']))
    if incomplete: return 'OPEN_INCOMPLETE_INSPECTION'
    for field in ('hostNativeMosquittoProcesses','unqualifiedRunningBrokerIds','activeOldBaseReferences','unreviewedOtherImageReferences'):
        if not isinstance(report.get(field),list): raise ValueError('Explicit finding lists required')
    if not isinstance(report.get('commonBrokerListeners',{}).get('listeners'),list): raise ValueError('Explicit listener inventory required')
    blockers = bool(report.get('hostNativeMosquittoProcesses') or report.get('commonBrokerListeners',{}).get('listeners')
        or report.get('unqualifiedRunningBrokerIds') or report.get('activeOldBaseReferences') or report.get('unreviewedOtherImageReferences'))
    # Independently inspect detail, rather than trusting only a summary clear flag.
    for context in contexts:
        if not isinstance(context.get('containers'),list): raise ValueError('Container details required')
        for container in context['containers']:
            if not isinstance(container,dict):raise ValueError('Container object required')
            named = 'mosquitto' in str(container.get('imageReference','')).lower() or any(Path(p).name=='mosquitto' for p in container.get('processNames',[]))
            if container.get('classification') == 'UNQUALIFIED_RUNNING_BROKER' or (named and container.get('status')=='running' and container.get('imageID') not in {approved['imageID'],approved['image'].partition('@')[2]}): blockers = True
            if container.get('classification') == 'QUALIFIED_IMAGE' and container.get('imageID') not in {approved['imageID'],approved['image'].partition('@')[2]}: raise ValueError('Container qualified-image claim differs')
    for repo in repos:
        for field in ('oldBaseReferences','otherMosquittoImageReferences'):
            if any(row.get('kind') == 'ACTIVE_REFERENCE_REQUIRES_REVIEW' for row in repo.get(field,[])): blockers = True
    if blockers: return 'OPEN_REPLACEMENT_OR_REVIEW_REQUIRED'
    return 'OBSERVED_DECLARED_HOST_SCOPE_CLEAR' if report.get('observedScopesClear') is True else 'OPEN_NOT_DECLARED_CLEAR'


def aggregate(policy, receipts, approved, *, openssl='openssl', now=None):
    policy = validate_policy(policy)
    receipts = Path(receipts).resolve(); now = now or datetime.now(timezone.utc); results = []
    for host in policy['hosts']:
        row = {'hostId':host['id'],'owner':host['owner'],'status':'OPEN_MISSING_SIGNED_INVENTORY'}
        inventory, signature = receipts/(host['id']+'.json'), receipts/(host['id']+'.sig')
        if inventory.exists() and signature.exists():
            try:
                raw = read_regular(inventory); report = strict_json(raw)
                verify_signature(host, raw, signature, openssl)
                row.update(status=disposition(report,policy,host,approved,now),inventorySHA256=hashlib.sha256(raw).hexdigest(),publicKeySHA256=host['publicKeySHA256'])
            except (ValueError,KeyError,TypeError,AttributeError,OSError,subprocess.SubprocessError):
                row['status'] = 'OPEN_INVALID_OR_UNTRUSTED_INVENTORY'
        results.append(row)
    return {'kind':'V004_MOSQUITTO_DECLARED_FLEET_REVIEW','capturedAt':now.isoformat(),'authorizedBy':policy['authorizedBy'],
        'challenge':policy['challenge'],'hosts':results,'declaredRosterObservedClear':all(r['status']=='OBSERVED_DECLARED_HOST_SCOPE_CLEAR' for r in results),
        'unregisteredOrUndeclaredFleetRetirement':'OPEN_UNVERIFIED','productionReplacementAuthorized':False,'servicesModified':False,
        'scope':'Signed declared-host observed scopes only; not proof of absence on unknown hosts or hidden/embedded brokers',
        'v003':'CLOSED_UNCHANGED','milestone':'release-v0.0.4'}
