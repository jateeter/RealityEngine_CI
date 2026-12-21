"""Verify immutable historical packets against their exact archived executed bytes.

Archives are read as data, never imported. A passing history check makes no claim
that the current runner is equivalent, rerun, deployed or security-qualified.
"""
import hashlib
import json
from pathlib import Path
import re

MANIFEST='docs/handoffs/energy-infrastructure/executed-source-provenance.json'
ARCHIVES='docs/handoffs/energy-infrastructure/executed-sources'


def _read(path):
    def unique(pairs):
        value={}
        for k,v in pairs:
            if k in value:raise ValueError('Duplicate provenance field')
            value[k]=v
        return value
    return json.loads(path.read_text(),object_pairs_hook=unique)


def _inside(root,relative,folder=None):
    path=Path(relative)
    if path.is_absolute() or '..' in path.parts:raise ValueError('Contained relative evidence path required')
    result=(root/path).resolve(strict=True)
    if not result.is_relative_to(root.resolve()) or folder is not None and not result.is_relative_to((root/folder).resolve()):
        raise ValueError('Evidence path escapes its archive')
    return result


def verify_packet_sources(root,packet_path):
    root=Path(root).resolve(strict=True)
    manifest=_read(root/MANIFEST)
    if manifest.get('kind')!='ENERGY_HISTORICAL_EXECUTED_SOURCE_BINDINGS' or manifest.get('version')!=1:
        raise ValueError('Explicit historical source bindings required')
    entry=manifest['packets'][packet_path];packet=_inside(root,packet_path)
    if hashlib.sha256(packet.read_bytes()).hexdigest()!=entry['packetSHA256']:
        raise ValueError('Historical packet bytes changed')
    value=_read(packet);roles={'sourceRunner':'sourceSHA256'}
    if 'baseHarness' in value:roles['baseHarness']='baseHarnessSHA256'
    sources=entry['sources']
    if len(sources)!=len(roles) or {s['sourcePathField'] for s in sources}!=set(roles):
        raise ValueError('Every executed runner/harness needs exactly one binding')
    reports=[]
    for source in sources:
        role=source['sourcePathField'];digest_field=roles[role]
        if source['sourceDigestField']!=digest_field or source['sourcePath']!=value[role] or source['sourceSHA256']!=value[digest_field]:
            raise ValueError('Archived source disagrees with historical packet')
        if not re.fullmatch('[0-9a-f]{40}',source['gitCommit']) or not re.fullmatch('[0-9a-f]{64}',source['sourceSHA256']):
            raise ValueError('Explicit Git revision and executed digest required')
        archive=_inside(root,source['archivePath'],ARCHIVES)
        if not archive.name.endswith('.py.txt'):raise ValueError('Historical source must remain data')
        raw=archive.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=source['sourceSHA256']:
            raise ValueError('Historical executed source bytes changed')
        blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        if blob!=source['gitBlobOID']:raise ValueError('Historical Git blob identity differs')
        relative=Path(source['sourcePath'])
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Contained current source path required')
        present=(root/relative).exists()
        current_sha=hashlib.sha256(_inside(root,source['sourcePath']).read_bytes()).hexdigest() if present else None
        reports.append({'role':role,'historicalSHA256':source['sourceSHA256'],'currentRunnerPresent':present,
            'currentRunnerMatchesHistorical':None if not present else current_sha==source['sourceSHA256']})
    return {'kind':'VERIFIED_HISTORICAL_EXECUTED_SOURCE_ONLY','sources':reports,'runtimeReexecuted':False,'currentCompatibilityInferred':False}
