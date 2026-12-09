#!/usr/bin/env python3
"""Owned TEST_ONLY BACnet provider operator lifecycle; never adopts a universe.

Foreground run uses explicit private config and canonical TLS material. Status
and stop require an owner-bound private local socket; no PID-file signalling.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import stat
import sys
import tempfile
import threading
import time

CI=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CI/'scripts/lib'))
from bacnet_topology import atomic,private_json

LIMIT=16384


def safe_status(service):
    raw=service.status()
    return {'ownerId':raw['ownerId'],'ready':raw['ready'],'errors':raw['errors'],
            'modelStateRevision':raw['modelStateRevision'],
            'controlIntents':[{'intentId':r['intentId'],'phase':r['phase']} for r in raw['controlIntents']],
            'syntheticOnly':True,'domainAdmission':False}


def receive(connection):
    data=b''
    while not data.endswith(b'\n'):
        block=connection.recv(min(4096,LIMIT+1-len(data)))
        if not block or len(data)+len(block)>LIMIT:raise ValueError('Bounded complete operator frame required')
        data+=block
    return json.loads(data)


def request(state,owner,operation):
    metadata=private_json(Path(state)/'operator.json')
    if metadata['ownerId']!=owner or metadata['kind']!='OWNED_BACNET_OPERATOR':raise ValueError('Operator owner differs')
    path=Path(metadata['socket']);info=path.lstat();parent=path.parent.stat()
    if (not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077
            or parent.st_uid!=os.getuid() or parent.st_mode&0o077):raise ValueError('Private owned operator socket required')
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(5);connection.connect(str(path))
        connection.sendall(json.dumps({'ownerId':owner,'nonce':metadata['nonce'],'operation':operation}).encode()+b'\n')
        response=receive(connection)
    if response.get('ownerId')!=owner or response.get('ok') is not True:raise ValueError('Operator request refused')
    return response


def serve_control(listener,service,nonce,halt):
    listener.settimeout(.2)
    while not halt.is_set():
        try:connection,_=listener.accept()
        except socket.timeout:continue
        with connection:
            connection.settimeout(3)
            try:
                body=receive(connection)
                if (set(body)!={'ownerId','nonce','operation'} or body['ownerId']!=service.owner
                        or not secrets.compare_digest(body['nonce'],nonce)
                        or body['operation'] not in ['status','stop']):raise ValueError('Unknown owner or operator command')
                response={'ok':True,'ownerId':service.owner,'status':safe_status(service)}
                if body['operation']=='stop':response['stopRequested']=True;halt.set()
            except (ValueError,KeyError,TypeError,OSError,TimeoutError,json.JSONDecodeError):
                response={'ok':False,'ownerId':service.owner,'error':'OWNER_OR_COMMAND_REFUSED'}
            try:connection.sendall(json.dumps(response).encode()+b'\n')
            except OSError:pass


def load_config(config_path):
    cfg=private_json(config_path)
    required={'kind','syntheticOnly','nativePeScope','repo','build','machines','manifest',
              'state','openssl','peUrl','pePin','peer','adapter','control','create'}
    if (set(cfg)-{'owner','controlProfile'}!=required or cfg['kind']!='TEST_ONLY_MANAGED_BACNET_PROVIDER_CONFIG'
            or cfg['syntheticOnly'] is not True or cfg['nativePeScope']!='OWNED_ISOLATED_NATIVE_PE_ONLY'
            or type(cfg['create']) is not bool or (not cfg['create'] and not cfg.get('owner'))):
        raise ValueError('Explicit isolated operator config required; no implicit universe or state adoption')
    if cfg.get('controlProfile') not in (None,'PER_ASSET_NOMINAL_V1'):raise ValueError('Unknown explicit per-asset control profile')
    state=Path(cfg['state']).absolute()
    if state.is_symlink() or any((parent/'.git').exists() for parent in [state,*state.parents]):
        raise ValueError('Private provider state must remain outside source repositories')
    return cfg


def run(config_path):
    cfg=load_config(config_path)
    sys.path.insert(0,str(Path(cfg['repo'])/'integration/realityengine'))
    sys.path.insert(0,str(Path(cfg['machines'])/'machine_factory/domains/energyInfrastructure/tools'))
    from bacnet_provider_service import ProviderService
    from bacnet_source_client import PEClient
    from command_intent_store import CommandIntentStore
    from tls_front import upstream_context,server_context
    from mcp_control import server
    pe=PEClient(cfg['peUrl'],upstream_context(cfg['adapter']),cfg['pePin'])
    halt=threading.Event();service=None;worker=None;nonce=None
    for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:halt.set())
    directory=Path(tempfile.mkdtemp(prefix='re-bacnet-control-'));path=directory/'operator.sock'
    try:
        service=ProviderService(cfg['manifest'],Path(cfg['build']),Path(cfg['state']),cfg['openssl'],pe,cfg['peer'],
                                CommandIntentStore,create=cfg['create'],expected_owner=cfg.get('owner'),control_profile=cfg.get('controlProfile'))
        ready=service.start(server,server_context(cfg['control']),cfg['peer']);nonce=secrets.token_hex(32)
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(path));path.chmod(0o600);listener.listen(4)
            worker=threading.Thread(target=serve_control,args=(listener,service,nonce,halt),daemon=True);worker.start()
            atomic(Path(cfg['state'])/'operator.json',json.dumps({'kind':'OWNED_BACNET_OPERATOR',
                   'ownerId':service.owner,'nonce':nonce,'socket':str(path),
                   'configSHA256':hashlib.sha256(Path(config_path).read_bytes()).hexdigest(),'mcpUrl':ready['mcpUrl']}).encode())
            print(json.dumps({'ready':True,**ready,'syntheticOnly':True,'domainAdmission':False}),flush=True)
            while not halt.wait(.1):
                if not worker.is_alive():raise ValueError('Operator control stopped unexpectedly')
                if service.stop_event.is_set():raise ValueError('Managed provider stopped; owner investigation required')
            worker.join(timeout=5)
        return 0
    finally:
        halt.set()
        if service:service.close()
        if worker and worker.is_alive():worker.join(timeout=5)
        if service and nonce:
            atomic(Path(cfg['state'])/'operator-stop.json',json.dumps({'kind':'OWNED_BACNET_OPERATOR_STOP',
                   'ownerId':service.owner,'sessionSHA256':hashlib.sha256(nonce.encode()).hexdigest(),
                   'sourceRetirementConfirmed':'OWNED_SOURCE_RETIREMENT_UNCONFIRMED' not in service.errors,
                   'errors':service.errors,'domainAdmission':False}).encode())
        # This socket was created exclusively in this process's private directory.
        if path.exists():path.unlink()


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='operation',required=True)
    start=sub.add_parser('run');start.add_argument('--config',type=Path,required=True)
    validation=sub.add_parser('validate');validation.add_argument('--config',type=Path,required=True)
    for name in ('status','stop'):
        command=sub.add_parser(name);command.add_argument('--state',type=Path,required=True);command.add_argument('--owner',required=True)
    args=parser.parse_args()
    if args.operation=='run':return run(args.config)
    if args.operation=='validate':
        load_config(args.config);print(json.dumps({'valid':True,'scope':'OWNED_ISOLATED_NATIVE_PE_ONLY'}));return 0
    print(json.dumps(request(args.state,args.owner,args.operation),indent=2));return 0


if __name__=='__main__':raise SystemExit(main())
