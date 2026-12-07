#!/usr/bin/env python3
"""Native lifecycle and supervisor-death checks; no plant-state durability claim."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.parse import urlsplit

CI=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CI/'scripts/lib'))
from bacnet_topology import NativeTopology,pki_scope,digest,atomic
import re_pki
from bacnet_source_client import rpm_reader

OWNER = r'''
import sys,json,time
from pathlib import Path
sys.path.insert(0,sys.argv[1]);sys.path.insert(0,sys.argv[2])
from bacnet_topology import NativeTopology,atomic
from provisioning import device_rows
from btm_simulator import Plant
manifest=json.loads(Path(sys.argv[3]).read_text())
topology=NativeTopology(manifest,sys.argv[4],sys.argv[5],sys.argv[6],create=True)
plant=Plant(manifest['plant']);snapshot=plant.step(manifest['stepMs']);files={}
for device in manifest['devices']:
 p=topology.root/(device['id']+'.csv');atomic(p,device_rows(manifest,device,snapshot).encode());files[device['id']]=p
info=topology.start(files)
print(json.dumps({**info,'pids':[p.pid for p in topology.children]}),flush=True)
while True:time.sleep(1)
'''


def run(repo,build,output):
    sys.path.insert(0,str(repo/'integration/realityengine'))
    from provisioning import validate_manifest,device_rows,source_mapping
    from btm_simulator import Plant
    if output.exists():raise ValueError('New private topology run directory required')
    output.mkdir(mode=0o700)
    manifest=validate_manifest(json.loads((repo/'integration/realityengine/two-device-manifest.json').read_text()))
    manifest_path=output/'manifest.json';atomic(manifest_path,json.dumps(manifest).encode())
    openssl=Path('/opt/homebrew/opt/openssl@3.5/bin/openssl')
    results=[];topology=None;owner=None
    def passed(name,**details):results.append({'case':name,'result':'PASS',**details})
    def wait_read(topology):
        plant=Plant(manifest['plant']);snapshot=plant.step(manifest['stepMs'])
        for d in manifest['devices']:
            atomic(topology.root/(d['id']+'.csv'),device_rows(manifest,d,snapshot).encode())
        reader=rpm_reader(build/'bacrpm',topology.environment('source-observer'),topology.root)
        deadline=time.monotonic()+30;values={}
        while True:
            try:
                for d in manifest['devices']:
                    atomic(topology.root/(d['id']+'.csv'),device_rows(manifest,d,snapshot).encode())
                    values[d['id']]=reader(d['deviceInstance'],source_mapping(manifest,d)['points'])
                break
            except (ValueError,subprocess.TimeoutExpired):
                if time.monotonic()>deadline:raise
                time.sleep(.1)
        if values['facility'][1]['value']!='3.000000' or values['der'][1]['value']!='-2.000000':
            raise ValueError('Native lifecycle readback oracle differs')
        return values
    try:
        topology=NativeTopology(manifest,build,output/'native',openssl,create=True)
        identity=topology.identity['ownerId'];ca=digest(topology.root/'pki/ca.pem')
        plant=Plant(manifest['plant']);snapshot=plant.step(100);files={}
        for d in manifest['devices']:
            p=topology.root/(d['id']+'.csv');atomic(p,device_rows(manifest,d,snapshot).encode());files[d['id']]=p
        topology.start(files);wait_read(topology);topology.check()
        names=[]
        for d in manifest['devices']:
            r=subprocess.run([str(build/'bacrp'),str(d['deviceInstance']),'8',str(d['deviceInstance']),'77'],
                             cwd=topology.root,env=topology.environment('source-observer'),capture_output=True,text=True,timeout=25)
            (output/(d['id']+'-device-name.log')).write_text(r.stdout+'\n'+r.stderr)
            if r.returncode or str(d['deviceInstance']) not in r.stdout:raise ValueError('Unique native device name absent')
            names.append(r.stdout.strip())
        if len(set(names))!=2:raise ValueError('Native device names overlap')
        passed('MANAGED_NATIVE_TWO_DEVICE_START_AND_UNIQUE_NAMES',names=names)
        try:NativeTopology(manifest,build,topology.root,openssl,expected_owner=identity)
        except BlockingIOError:pass
        else:raise ValueError('Concurrent owner acquired an active native topology')
        passed('NATIVE_OWNER_EXCLUSIVE_LOCK')
        with pki_scope(topology.root/'authority',openssl):
            re_pki.issue('unused-revocation-probe','both',['localhost'],['127.0.0.1'],None)
            re_pki.revoke('unused-revocation-probe')
        try:topology.check()
        except ValueError:pass
        else:raise ValueError('CRL change did not invalidate native readiness')
        old=list(topology.children)
        for d in manifest['devices']:atomic(files[d['id']],device_rows(manifest,d,snapshot).encode())
        topology.restart_for_crl(files);wait_read(topology);topology.check()
        if any(p.poll() is None for p in old):raise ValueError('Old SC contexts survived CRL restart')
        passed('CRL_CHANGE_REQUIRES_FRESH_OWNED_NATIVE_CONTEXTS')
        topology.close();topology=None
        try:NativeTopology(manifest,build,output/'native',openssl,expected_owner='wrong-owner')
        except ValueError:pass
        else:raise ValueError('Wrong native owner was adopted')
        topology=NativeTopology(manifest,build,output/'native',openssl,expected_owner=identity)
        if digest(topology.root/'pki/ca.pem')!=ca:raise ValueError('Normal reopen changed native CA')
        topology.start(files);wait_read(topology)
        passed('EXPLICIT_NATIVE_REOPEN_PRESERVES_OWNER_AND_CA')
        topology.close();topology=None
        # SIGKILL an actual owning Python supervisor. Its native children have
        # no Python cleanup path; each must enforce the native parent watchdog.
        owner=subprocess.Popen([sys.executable,'-c',OWNER,str(CI/'scripts/lib'),str(repo/'integration/realityengine'),
                                str(manifest_path),str(build),str(output/'crash-native'),str(openssl)],
                               stdout=subprocess.PIPE,stderr=(output/'supervisor-stderr.log').open('w'),text=True)
        ready=json.loads(owner.stdout.readline())
        target=urlsplit(ready['hubUrl'])
        deadline=time.monotonic()+10
        while True:
            try:
                with socket.create_connection(('127.0.0.1',target.port),timeout=.2):break
            except OSError:
                if time.monotonic()>deadline:raise ValueError('Crash-test hub did not bind')
                time.sleep(.05)
        owner.kill();owner.wait(timeout=5)
        deadline=time.monotonic()+5
        while True:
            status=subprocess.run(['ps','-p',','.join(str(v) for v in ready['pids']),'-o','stat='],capture_output=True,text=True)
            living=[row for row in status.stdout.splitlines() if row.strip() and not row.strip().startswith('Z')]
            if not living:break
            if time.monotonic()>deadline:raise ValueError('Native child survived supervisor SIGKILL')
            time.sleep(.05)
        guard_logs=[path for path in (output/'crash-native').glob('*.log')
                    if 'BACnet supervisor owner is no longer present' in path.read_text()]
        if len(guard_logs)!=len(ready['pids']):
            raise ValueError('Native parent watchdog exit is not independently logged for every child')
        passed('SIGKILLED_SUPERVISOR_LEAVES_NO_RUNNING_NATIVE_CHILDREN',childCount=len(ready['pids']))
        topology=NativeTopology(manifest,build,output/'crash-native',openssl,expected_owner=ready['ownerId'])
        recovered_files={d['id']:topology.root/(d['id']+'.csv') for d in manifest['devices']}
        for d in manifest['devices']:atomic(recovered_files[d['id']],device_rows(manifest,d,snapshot).encode())
        topology.start(recovered_files);wait_read(topology)
        passed('NATIVE_OWNER_RECOVERY_AFTER_SUPERVISOR_SIGKILL')
    finally:
        if topology:topology.close()
        if owner and owner.poll() is None:owner.terminate();owner.wait(timeout=5)
        report={'kind':'ACTUAL_MANAGED_BACNET_SC_LIFECYCLE','passed':len(results)==6,'results':results,
                'simulatedPlantStateRecoveryVerified':False,'domainAdmission':False}
        atomic(output/'report.json',json.dumps(report,indent=2).encode())
    if not report['passed']:raise ValueError('Native lifecycle coverage incomplete')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('repo','build','output'):p.add_argument('--'+name,type=Path,required=True)
    a=p.parse_args();print(json.dumps(run(a.repo.resolve(),a.build.resolve(),a.output.absolute()),indent=2))
