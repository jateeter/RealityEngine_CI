#!/usr/bin/env python3
"""Collect one owner-selected host over existing strict SSH trust, without remote writes.

Runs the reviewed read-only inventory from stdin; no install, pull, deployment,
credential enrollment, certificate operation, shell interpolation of input or SSH
trust-store change. Exported SSH evidence is not a standalone host signature.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts/lib'))
from mosquitto_fleet import strict_json,disposition
spec=importlib.util.spec_from_file_location('inventory_readonly',ROOT/'scripts/inventory-mosquitto-retirement.py');inventory=importlib.util.module_from_spec(spec);spec.loader.exec_module(inventory)
BOOTSTRAP='''import sys,json,pathlib,hashlib
value=json.load(sys.stdin)
source=value['source']; workspace=pathlib.Path(value['workspace'])
scope={'__name__':'remote_readonly_inventory','__file__':str(workspace/'RealityEngine_CI/scripts/inventory-mosquitto-retirement.py')}
exec(compile(source,scope['__file__'],'exec'),scope)
report=scope['capture'](value['binding'],workspace,'origin/main',False)
report.update(hostId=value['hostId'],collectionChallenge=value['challenge'],collectorSHA256=hashlib.sha256(source.encode()).hexdigest())
print(json.dumps(report,separators=(',',':')))
'''

def collect(target,workspace,host_id,challenge,approved,*,ssh='ssh',timeout=240,identity=None):
    if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.@-]{0,254}',target) or not workspace.startswith('/')
        or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',host_id) or not re.fullmatch('[0-9a-f]{64}',challenge)):
        raise ValueError('Explicit bounded SSH target, absolute workspace, host ID and challenge required')
    source=(ROOT/'scripts/inventory-mosquitto-retirement.py').read_text()
    payload={'source':source,'workspace':workspace,'hostId':host_id,'challenge':challenge,'binding':approved}
    # Remote shell sees only this fixed bootstrap; all owner-selected data travels as JSON stdin.
    command=[ssh,'-v','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
        '-o','ServerAliveInterval=10','-o','ServerAliveCountMax=2']
    if identity is not None:
        identity=Path(identity);info=identity.lstat()
        if not identity.is_absolute() or identity.is_symlink() or not identity.is_file() or info.st_uid!=os.getuid() or info.st_mode&0o077:raise ValueError('Existing absolute owner-private SSH identity required')
        command+=['-o','IdentitiesOnly=yes','-i',str(identity)]
    command+=[target,
        'env PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/Applications/Docker.app/Contents/Resources/bin python3 -c '+shlex.quote(BOOTSTRAP)]
    receipt={'kind':'V004_MOSQUITTO_SSH_COLLECTION_RECEIPT','hostId':host_id,'sshTarget':target,'sourceWorkspace':workspace,'capturedAt':datetime.now(timezone.utc).isoformat(),
        'challenge':challenge,'collectorSHA256':hashlib.sha256(source.encode()).hexdigest(),'remoteServicesModified':False,
        'remoteFilesWritten':False,'trustEnrollmentPerformed':False,'status':'OPEN_COLLECTION_FAILED','observedHostScopeClear':False,
        'existingNamedIdentitySelected':identity is not None,'standaloneHostSignature':False,'unregisteredFleet':'OPEN_UNVERIFIED','productionAuthorization':False,'v003':'CLOSED_UNCHANGED','milestone':'release-v0.0.4'}
    try:
        # OpenSSH's own diagnostic file is separate from remote-controlled stderr.
        with tempfile.TemporaryDirectory(prefix='mqtt-ssh-diagnostics-') as directory:
            log=Path(directory)/'client.log';log.touch(mode=0o600)
            command[1:1]=['-E',str(log)]
            result=subprocess.run(command,input=json.dumps(payload),capture_output=True,text=True,timeout=timeout,env={**os.environ,'LC_ALL':'C'})
            client_trace=log.read_text()
    except subprocess.TimeoutExpired:
        receipt['status']='OPEN_SSH_OR_INVENTORY_TIMEOUT';return receipt
    receipt.update(exitCode=result.returncode,sshTranscriptSHA256=hashlib.sha256(client_trace.encode()).hexdigest(),
        remoteStderrSHA256=hashlib.sha256(result.stderr.encode()).hexdigest(),sshDiagnosticsSource='LOCAL_OPENSSH_E_LOG')
    pins=re.findall(r'^debug1: Server host key: [^\s]+ (SHA256:[A-Za-z0-9+/=]+)\s*$',client_trace,re.M)
    if result.returncode:
        receipt['status']='OPEN_SSH_AUTHENTICATION_OR_HOST_FAILURE';return receipt
    if not pins or len(set(pins))!=1 or not re.search(r'^(?:debug1: )?Authenticated to ',client_trace,re.M):
        receipt['status']='OPEN_SSH_TRUST_EVIDENCE_INCOMPLETE';return receipt
    receipt['verifiedSSHHostKey']=pins[0]
    try:
        if len(result.stdout.encode())>8*1024*1024:raise ValueError('Oversize remote inventory')
        report=strict_json(result.stdout)
        if (report['hostId']!=host_id or report['collectionChallenge']!=challenge or report['collectorSHA256']!=receipt['collectorSHA256']
            or report['binding']!=approved or report['servicesModified'] is not False or report['imagesDeleted'] is not False):raise ValueError('Remote inventory binding differs')
        reviewed=disposition(report,{'challenge':challenge,'maxAgeSeconds':900},{'id':host_id,'requiredDockerContexts':['default'],'requiredRepositories':['RealityEngine_CI','RealityEngine_CPP','RealityEngine_LSP','RealityEngine_Scala','RealityEngine_Rust','RealityEngine_GO']},approved,datetime.now(timezone.utc))
        receipt.update(status='COLLECTED_OVER_EXISTING_SSH_TRUST',inventory=report,inventorySHA256=hashlib.sha256(result.stdout.encode()).hexdigest(),
            inspectionDisposition=reviewed,observedHostScopeClear=reviewed=='OBSERVED_DECLARED_HOST_SCOPE_CLEAR')
    except (ValueError,KeyError,TypeError,AttributeError):receipt['status']='OPEN_REMOTE_INVENTORY_INVALID'
    return receipt


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('target','workspace','host-id','challenge'):p.add_argument('--'+name,required=True)
    p.add_argument('--identity',type=Path,help='Existing owner-private SSH key; never created, changed or added to an agent')
    p.add_argument('--binding',type=Path,default=ROOT/'config/energy-mosquitto-image.json');p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();value=collect(a.target,a.workspace,a.host_id,a.challenge,inventory.binding(a.binding),identity=a.identity)
    fd=os.open(a.out,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:json.dump(value,f,indent=2);f.write('\n')
    print(json.dumps({k:value[k] for k in ('hostId','status','observedHostScopeClear')}))
    return 0 if value['status']=='COLLECTED_OVER_EXISTING_SSH_TRUST' else 2

if __name__=='__main__':raise SystemExit(main())
