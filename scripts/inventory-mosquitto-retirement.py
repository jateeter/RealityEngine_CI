#!/usr/bin/env python3
"""Read-only, bounded broker deployment/reference inventory; never stops services."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
# Inspect the historical localBACnetSstack alias for obsolete references only;
# localBACnetStack is the canonical repository name.
REPOS = ('RealityEngine_CI','RealityEngine_Manager','RealityEngine_Machines','RealityEngine_CPP',
    'RealityEngine_LSP','RealityEngine_Scala','RealityEngine_Rust','RealityEngine_GO','localAIStack','localOpenClawStack',
    'localHealthkitBridge','localAssetStorageStack','localBACnetStack','localBACnetSstack')
OLD_BASE = 'fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4'

def call(args, timeout=25):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)

def binding(path):
    value = json.loads(path.read_text())
    if value.get('status') != 'QUALIFIED_PUBLISHED' or value.get('version') != 'v0.0.4':
        raise ValueError('Explicit qualified V0.0.4 binding required')
    if not re.fullmatch(r'ghcr.io/jateeter/ei-mosquitto@sha256:[0-9a-f]{64}',value.get('image','')):
        raise ValueError('Exact qualified registry image required')
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',value.get('imageID','')):
        raise ValueError('Exact qualified config identity required')
    return value

def reference_kind(path, line):
    lower = path.lower()
    if lower.startswith(('docs/','doc/')) or '/executed-sources/' in lower or 'historical' in lower:
        return 'HISTORICAL_OR_DOCUMENTARY_PRESERVED'
    if lower.startswith(('scripts/tests/','tests/')):
        return 'TEST_REFERENCE_PRESERVED'
    if path == 'scripts/inventory-mosquitto-retirement.py':
        return 'READ_ONLY_AUDIT_RULE'
    if path in ('docker/ei-energy/promote.py','.github/workflows/energy-mosquitto-publish.yml'):
        return 'QUALIFIED_PUBLICATION_CONTROL'
    if path == 'docker/energy-mosquitto/Dockerfile' and line.startswith('FROM '):
        return 'BUILD_INPUT_PATCHED_BY_REVIEWED_RECIPE'
    if path == '.github/workflows/energy-image-scan.yml' and 'docker pull' in line and OLD_BASE in line:
        return 'BUILD_INPUT_PATCHED_BY_REVIEWED_RECIPE'
    return 'ACTIVE_REFERENCE_REQUIRES_REVIEW'

def sources(workspace, source_ref, approved):
    result = []
    for name in REPOS:
        repo = ROOT if name == 'RealityEngine_CI' else workspace/name
        if not (repo/'.git').exists():
            result.append({'repo':name,'status':'NOT_CHECKED_OUT'});continue
        revision = None
        for ref in ([source_ref] if name=='RealityEngine_CI' else ['origin/main','origin/master','HEAD']):
            candidate=call(['git','-C',str(repo),'-c','core.fsmonitor=false','rev-parse','--verify',ref])
            if candidate.returncode==0:
                revision=candidate;break
        if revision is None:
            result.append({'repo':name,'ref':ref,'status':'REF_UNAVAILABLE'});continue
        found = call(['git','-C',str(repo),'-c','core.fsmonitor=false','grep','-I','-n',OLD_BASE,ref,'--'])
        if found.returncode not in (0,1):
            result.append({'repo':name,'ref':ref,'status':'READ_FAILED'});continue
        refs = []
        for line in found.stdout.splitlines():
            _, path, number, text = line.split(':',3)
            refs.append({'path':path,'line':int(number),'kind':reference_kind(path,text)})
        # Capture all other tracked Mosquitto image references without dumping
        # environment values, broker credentials or unrelated source lines.
        images = call(['git','-C',str(repo),'-c','core.fsmonitor=false','grep','-I','-n','-E',
            '(image:.*mosquitto|ghcr.io/[^ /]+/ei-mosquitto|eclipse-mosquitto[:@])',ref,'--'])
        other = []
        if images.returncode not in (0,1):
            result.append({'repo':name,'ref':ref,'status':'IMAGE_REFERENCE_READ_FAILED'});continue
        for line in images.stdout.splitlines():
            _, path, number, text = line.split(':',3)
            if OLD_BASE not in text:
                kind = ('QUALIFIED_RUNTIME_BINDING' if approved['image'] in text else reference_kind(path,text))
                other.append({'path':path,'line':int(number),'kind':kind})
        result.append({'repo':name,'ref':ref,'commit':revision.stdout.strip(),'status':'READ_COMPLETE',
            'oldBaseReferences':refs,'otherMosquittoImageReferences':other})
    return result

def container_kind(container, approved):
    server = any(Path(line.strip()).name == 'mosquitto' for line in container.get('processNames',[]))
    named = 'mosquitto' in container['imageReference'].lower()
    if not (server or named): return 'NOT_IDENTIFIED_AS_MOSQUITTO'
    # Classic Docker reports the config digest; its containerd image store can
    # report the qualified OCI index digest instead. Both are pinned together.
    approved_ids = {approved['imageID'], approved.get('image','').partition('@')[2]}
    if container['imageID'] in approved_ids: return 'QUALIFIED_IMAGE'
    return 'UNQUALIFIED_RUNNING_BROKER' if container['status']=='running' else 'OLD_OR_UNQUALIFIED_STOPPED_IMAGE_PRESERVED'

def deployments(approved):
    names = call(['docker','context','ls','--format','{{.Name}}'])
    if names.returncode: raise RuntimeError('Docker context inventory unavailable')
    result = []
    fmt = ('{"id":{{json .Id}},"name":{{json .Name}},"imageID":{{json .Image}},'
        '"imageReference":{{json .Config.Image}},"status":{{json .State.Status}},'
        '"restartPolicy":{{json .HostConfig.RestartPolicy.Name}},'
        '"composeProject":{{json (index .Config.Labels "com.docker.compose.project")}},'
        '"composeService":{{json (index .Config.Labels "com.docker.compose.service")}},'
        '"composeWorkingDirectory":{{json (index .Config.Labels "com.docker.compose.project.working_dir")}},'
        '"composeConfigFiles":{{json (index .Config.Labels "com.docker.compose.project.config_files")}}}')
    for context in names.stdout.splitlines():
        record = {'context':context,'containers':[]}
        try:
            ids = call(['docker','--context',context,'ps','-aq','--no-trunc'])
            if ids.returncode:
                record['status']='UNREACHABLE';result.append(record);continue
            record['status']='READ_COMPLETE'
            for ident in ids.stdout.splitlines():
                inspected = call(['docker','--context',context,'inspect','--format',fmt,ident])
                if inspected.returncode:
                    record['status']='CHANGED_OR_INCOMPLETE';continue
                item = json.loads(inspected.stdout)
                item['processNames'] = []
                if item['status']=='running':
                    # Docker needs the PID column to associate ps rows with the
                    # container; requesting only comm fails on Docker Desktop.
                    top = call(['docker','--context',context,'top',ident,'-eo','pid,comm'])
                    if top.returncode:
                        record['status']='PROCESS_INSPECTION_INCOMPLETE'
                    else:item['processNames']=[line.split(None,1)[1].strip()
                        for line in top.stdout.splitlines()[1:] if len(line.split(None,1))==2]
                item['classification']=container_kind(item,approved)
                record['containers'].append(item)
        except (subprocess.TimeoutExpired,json.JSONDecodeError) as error:
            record['status']='INCOMPLETE'
            record['readFailure']=type(error).__name__
        result.append(record)
    return result

def capture(approved,workspace,source_ref='HEAD',sources_only=False):
    contexts=[] if sources_only else deployments(approved)
    refs=sources(workspace,source_ref,approved)
    ps=call(['ps','-axo','pid=,comm='])
    native=[line.strip() for line in ps.stdout.splitlines() if line.strip() and Path(line.split(maxsplit=1)[-1]).name=='mosquitto']
    try:
        ports=call(['lsof','-nP','-iTCP:1883','-iTCP:8883','-sTCP:LISTEN'])
        listeners={'status':'READ_COMPLETE' if ports.returncode in (0,1) and not ports.stderr else 'UNVERIFIED',
            'listeners':ports.stdout.splitlines()}
    except (FileNotFoundError,subprocess.TimeoutExpired):listeners={'status':'UNVERIFIED','listeners':[]}
    old=[x['id'] for c in contexts for x in c['containers'] if x['classification']=='UNQUALIFIED_RUNNING_BROKER']
    active_refs=[{'repo':r['repo'],**v} for r in refs for v in r.get('oldBaseReferences',[]) if v['kind']=='ACTIVE_REFERENCE_REQUIRES_REVIEW']
    active_other=[{'repo':r['repo'],**v} for r in refs for v in r.get('otherMosquittoImageReferences',[]) if v['kind']=='ACTIVE_REFERENCE_REQUIRES_REVIEW']
    result={'kind':'V004_SCOPED_MOSQUITTO_RETIREMENT_INVENTORY','capturedAt':datetime.now(timezone.utc).isoformat(),
        'binding':approved,'dockerContexts':contexts,'sourceRepositories':refs,'hostProcessInspectionComplete':ps.returncode==0,
        'hostNativeMosquittoProcesses':native,'commonBrokerListeners':listeners,
        'unqualifiedRunningBrokerIds':old,'activeOldBaseReferences':active_refs,
        'unreviewedOtherImageReferences':active_other,
        'observedScopesClear':not old and not native and not active_refs and not active_other and bool(contexts)
            and all(c['status']=='READ_COMPLETE' for c in contexts) and ps.returncode==0
            and all(r['status'] in ('READ_COMPLETE','NOT_CHECKED_OUT') for r in refs)
            and listeners['status']=='READ_COMPLETE' and not listeners['listeners'],
        'scope':'Enumerated Docker contexts, host process names/common ports and recorded repository refs only',
        'remoteOrUnregisteredFleetRetirement':'OPEN_UNVERIFIED','servicesModified':False,'imagesDeleted':False,
        'dockerInspectionDeferred':sources_only,
        'historicalEvidence':'PRESERVED','v003':'CLOSED_UNCHANGED','milestone':'release-v0.0.4'}
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binding',type=Path,default=ROOT/'config/energy-mosquitto-image.json')
    p.add_argument('--workspace',type=Path,default=Path('/Users/johnt/workspace/GitHub'))
    p.add_argument('--source-ref',default='HEAD')
    p.add_argument('--out',type=Path)
    p.add_argument('--print-image',action='store_true')
    p.add_argument('--sources-only',action='store_true',help='Do not query Docker; runtime retirement stays unverified')
    p.add_argument('--host-id',help='Exact owner-declared fleet host ID; does not authenticate this claim')
    p.add_argument('--challenge',help='Fresh 64-hex fleet collection challenge')
    args=p.parse_args();approved=binding(args.binding)
    if bool(args.host_id)!=bool(args.challenge) or (args.host_id and (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',args.host_id) or not re.fullmatch(r'[0-9a-f]{64}',args.challenge))):
        p.error('Supply both bounded --host-id and fresh 64-hex --challenge')
    if args.print_image:
        print(approved['image']);return 0
    if args.out is None or args.out.exists() or args.out.is_symlink():
        p.error('Fresh explicit --out file required')
    result=capture(approved,args.workspace,args.source_ref,args.sources_only)
    if args.host_id:result.update(hostId=args.host_id,collectionChallenge=args.challenge)
    fd=os.open(args.out,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as stream:json.dump(result,stream,indent=2);stream.write('\n')
    print(json.dumps({'contexts':len(result['dockerContexts']),'unqualifiedRunningBrokers':len(set(result['unqualifiedRunningBrokerIds'])),
        'activeOldReferences':len(result['activeOldBaseReferences']),'unreviewedImageReferences':len(result['unreviewedOtherImageReferences']),'observedScopesClear':result['observedScopesClear']}))
    return 0

if __name__=='__main__':raise SystemExit(main())
