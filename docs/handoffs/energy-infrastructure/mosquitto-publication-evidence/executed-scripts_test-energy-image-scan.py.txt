#!/usr/bin/env python3
"""Scan approved cached public images without Docker socket/credentials mounts."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import time
import uuid

SCANNER='ghcr.io/aquasecurity/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36'
MOSQUITTO='docker.io/library/eclipse-mosquitto@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4'
LABEL='org.realityengine.energy-image-scan'


def scanner_command(root,name,ram_cache=False):
    command=['docker','run','--rm','--pull=never','--name',name,'--label',LABEL+'='+name,
             '--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','64',
             '--memory','3072m' if ram_cache else '512m','--cpus','1','--env','GOMEMLIMIT=128MiB' if ram_cache else 'GOMEMLIMIT=96MiB','--user',f'{os.getuid()}:{os.getgid()}',
             '--tmpfs','/tmp:rw,noexec,nosuid,size=384m,mode=1777',
             '--mount',f'type=bind,src={root.resolve()}/input,dst=/input,readonly',
             '--mount',f'type=bind,src={root.resolve()}/output,dst=/output',
             *(['--tmpfs',f'/cache:rw,noexec,nosuid,size=2304m,uid={os.getuid()},gid={os.getgid()},mode=0700'] if ram_cache else ['--mount',f'type=bind,src={root.resolve()}/cache,dst=/cache']),
             SCANNER,'image','--cache-dir','/cache','--input','/input/mosquitto.tar','--scanners','vuln',
             '--skip-java-db-update',*(['--db-repository','mirror.gcr.io/aquasec/trivy-db@sha256:2ca42a395be84b5e3da2a313f67d4a4ab997f9885889324eb239508e78fc665d'] if ram_cache else []),'--parallel','1','--timeout','5m','--format','json','--output','/output/scan.json']
    return command


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run-dir',required=True,type=Path)
    parser.add_argument('--ram-db-cache',action='store_true',help='Requires approval of the 3 GiB RAM retry proposal; never enabled automatically')
    parser.add_argument('--image',default=MOSQUITTO)
    args=parser.parse_args();root=args.run_dir
    if not re.fullmatch(r'(?:[^\s]+@)?sha256:[0-9a-f]{64}',args.image):parser.error('Content-addressed image required')
    target=args.image
    if root.is_symlink() or (root.exists() and (not root.is_dir() or any(root.iterdir()))):
        parser.error('Fresh empty scan directory required')
    ancestor=root.resolve()
    while not ancestor.exists(): ancestor=ancestor.parent
    if shutil.disk_usage(ancestor).free<4.25*2**30:parser.error('Disk safety margin insufficient; no scan started')
    root.mkdir(parents=True,mode=0o700);root.chmod(0o700)
    for n in ('input','output','cache'): (root/n).mkdir(mode=0o700)
    name='ei-scan-'+uuid.uuid4().hex[:12];error=None;process=None
    if shutil.disk_usage(root).free<4.25*2**30: raise SystemExit('Disk safety margin insufficient; no scan started')
    info=json.loads(subprocess.check_output(['docker','image','inspect',target],text=True))[0]
    if info['Size']>256*2**20:raise SystemExit('Input image exceeds this bounded export fixture')
    subprocess.run(['docker','image','save','--output',str(root/'input/mosquitto.tar'),target],check=True)
    (root/'execution-context.json').write_text(json.dumps({'container':name,'ownershipLabel':LABEL,'ownershipValue':name})+'\n')
    command=scanner_command(root,name,args.ram_db_cache)
    start=time.monotonic()
    with (root/'scanner.log').open('w') as logs:
        process=subprocess.Popen(command,stdout=logs,stderr=subprocess.STDOUT,text=True)
        while process.poll() is None:
            if shutil.disk_usage(root).free<4.125*2**30 or time.monotonic()-start>330:
                error='STOP_DISK_MARGIN' if shutil.disk_usage(root).free<4.125*2**30 else 'STOP_TIMEOUT'
                inspected=subprocess.run(['docker','inspect',name],capture_output=True,text=True)
                if inspected.returncode==0:
                    if json.loads(inspected.stdout)[0]['Config']['Labels'].get(LABEL)!=name:
                        raise RuntimeError('Refusing foreign scanner cleanup')
                    subprocess.run(['docker','stop','--time','2',name],check=True,capture_output=True)
                process.wait(timeout=15);break
            time.sleep(.1)
    report=root/'output/scan.json';findings=[]
    if process.returncode==0 and report.exists():
        data=json.loads(report.read_text());findings=[{'id':v['VulnerabilityID'],'package':v['PkgName'],
                    'installed':v['InstalledVersion'],'fixed':v.get('FixedVersion'),'severity':v['Severity']}
                    for r in data.get('Results',[]) for v in r.get('Vulnerabilities',[])]
    else:error=error or 'SCANNER_FAILED'
    summary={'kind':'TASK_OWNED_PUBLIC_IMAGE_VULNERABILITY_SCAN_NOT_CERTIFICATION','result':'COMPLETE' if not error else 'INCOMPLETE',
             'target':target,'scanner':SCANNER,'error':error,'exitCode':process.returncode,
             'durationSeconds':round(time.monotonic()-start,3),'findings':findings,
             'reportSHA256':hashlib.sha256(report.read_bytes()).hexdigest() if report.exists() else None,
             'logSHA256':hashlib.sha256((root/'scanner.log').read_bytes()).hexdigest(),
             'ramCacheMode':args.ram_db_cache,'memoryLimitMiB':3072 if args.ram_db_cache else 512,'dockerSocketMounted':False,'hostCredentialsMounted':False,'ignoreUnfixed':False,
             'freeDiskGiB':round(shutil.disk_usage(root).free/2**30,3),'sourceSHA256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
             'coverageLimit':'Package database matching only; not absence-of-vulnerabilities or full runtime security proof.',
             'domainAdmission':False}
    (root/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps({'result':summary['result'],'error':error,'findings':len(findings),'runDirectory':str(root)}))
    return 1 if error else 0


if __name__=='__main__':raise SystemExit(main())
