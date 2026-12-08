"""Explicit universe-owned launcher for the isolated BACnet operator.

No ambient provider or PID adoption: stop uses the private owner-bound socket
and requires a matching retirement receipt, never a broad process kill.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
from bacnet_topology import atomic,private_json

CI=Path(__file__).resolve().parents[2]
SPEC=importlib.util.spec_from_file_location('bacnet_operator',CI/'scripts/bacnet-service.py')
OPERATOR=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(OPERATOR)


def receipt_path(path):
    path=Path(path).absolute()
    if path.parent.is_symlink():raise ValueError('Owned receipt parent cannot be a symlink')
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True);info=path.parent.stat()
    if info.st_uid!=os.getuid() or info.st_mode&0o077:raise ValueError('Private owner receipt parent required')
    if any((p/'.git').exists() for p in [path.parent,*path.parent.parents]):raise ValueError('Owner receipt must remain outside source repositories')
    return path


def start(config,receipt,timeout=90):
    cfg=OPERATOR.load_config(config);path=receipt_path(receipt)
    if path.exists():
        previous=private_json(path)
        if previous['phase']!='STOPPED' or previous['ownerId']!=cfg.get('owner') or cfg['create']:
            raise ValueError('Existing universe provider owner requires explicit stopped-owner reopen; no adoption')
    metadata_path=Path(cfg['state'])/'operator.json'
    if metadata_path.exists():
        metadata=private_json(metadata_path)
        try:live=OPERATOR.request(cfg['state'],metadata['ownerId'],'status')
        except (ConnectionError,OSError):live=None
        if live is not None:raise ValueError('Live provider already owns this state; no adoption or replacement')
    logroot=Path(tempfile.mkdtemp(prefix='re-bacnet-launch-'));logpath=logroot/'operator.log'
    record={'kind':'UNIVERSE_OWNED_TEST_ONLY_BACNET_PROVIDER','phase':'STARTING','ownerId':None,
            'stateDirectory':cfg['state'],'configSHA256':hashlib.sha256(Path(config).read_bytes()).hexdigest(),
            'logPath':str(logpath),'domainAdmission':False}
    atomic(path,json.dumps(record).encode());child=None
    try:
        with logpath.open('w') as log:
            logpath.chmod(0o600)
            child=subprocess.Popen([sys.executable,str(CI/'scripts/bacnet-service.py'),'run','--config',str(config)],
                                   stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            if child.poll() is not None:raise ValueError('Owned provider exited before readiness; inspect private operator log')
            try:
                metadata=private_json(Path(cfg['state'])/'operator.json')
                if metadata['configSHA256']!=record['configSHA256']:raise ValueError('Operator config differs')
                status=OPERATOR.request(cfg['state'],metadata['ownerId'],'status')
                if status['status']['ready']:
                    record.update(phase='READY',ownerId=metadata['ownerId'],mcpUrl=metadata['mcpUrl'],
                                  operatorSessionSHA256=hashlib.sha256(metadata['nonce'].encode()).hexdigest())
                    atomic(path,json.dumps(record).encode());return record
            except (FileNotFoundError,ConnectionError,OSError,ValueError):pass
            time.sleep(.1)
        raise TimeoutError('Owned BACnet provider readiness timed out')
    except BaseException:
        if child and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=45)
            except subprocess.TimeoutExpired:raise ValueError('Owned provider did not stop after failed start; owner investigation required')
        record['phase']='FAILED_REQUIRES_OWNER';atomic(path,json.dumps(record).encode());raise


def stop(receipt,timeout=45):
    path=receipt_path(receipt)
    if not path.exists():return {'stopped':False,'reason':'NO_OWNED_PROVIDER_RECEIPT'}
    record=private_json(path)
    if record['kind']!='UNIVERSE_OWNED_TEST_ONLY_BACNET_PROVIDER':raise ValueError('Provider ownership receipt differs')
    if record['phase']=='STOPPED':return {'stopped':True,'alreadyStopped':True,'ownerId':record['ownerId']}
    if record['phase']!='READY':raise ValueError('Uncertain provider start requires owner investigation')
    metadata=private_json(Path(record['stateDirectory'])/'operator.json')
    if (metadata['ownerId']!=record['ownerId'] or hashlib.sha256(metadata['nonce'].encode()).hexdigest()!=record['operatorSessionSHA256']):
        raise ValueError('Current operator session differs; never stop a foreign replacement')
    OPERATOR.request(record['stateDirectory'],record['ownerId'],'stop')
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            result=private_json(Path(record['stateDirectory'])/'operator-stop.json')
            if (result['ownerId']==record['ownerId'] and result['sessionSHA256']==record['operatorSessionSHA256']
                    and result['sourceRetirementConfirmed'] is True):
                record['phase']='STOPPED';atomic(path,json.dumps(record).encode())
                return {'stopped':True,'ownerId':record['ownerId'],'ownedSourceRetirementConfirmed':True}
        except FileNotFoundError:pass
        time.sleep(.1)
    raise TimeoutError('Owned Source retirement not confirmed; no false stop success')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('operation',choices=['start','stop'])
    parser.add_argument('--config',type=Path);parser.add_argument('--receipt',type=Path,required=True)
    args=parser.parse_args()
    if args.operation=='start' and args.config is None:parser.error('--config required for explicit start')
    print(json.dumps(start(args.config,args.receipt) if args.operation=='start' else stop(args.receipt),indent=2))
