#!/usr/bin/env python3
"""Foreground owned MQTT supervisor with private owner/generation control socket."""
import argparse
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

CI=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CI/'scripts/lib'))
from bacnet_topology import atomic,private_json
from energy_mqtt_supervisor import Supervisor,load_config
from energy_mqtt_subscription import retire_subscription
from energy_mqtt_receiver import digest
from re_tls_server import ensure_profile


def receive(connection):
    data=b''
    while not data.endswith(b'\n'):
        block=connection.recv(min(4096,16385-len(data)))
        if not block or len(data)+len(block)>16384:raise ValueError('Bounded complete control request required')
        data+=block
    return json.loads(data)


def request(state,owner,operation,quiesced=False):
    metadata=private_json(Path(state)/'operator.json')
    if metadata['owner']!=owner:raise ValueError('Wrong collector owner')
    path=Path(metadata['socket']);info=path.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or path.parent.stat().st_uid!=os.getuid() or path.parent.stat().st_mode&0o077:
        raise ValueError('Private owned operator socket required')
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(20);conn.connect(str(path))
        conn.sendall(json.dumps({'owner':owner,'generation':metadata['generation'],'nonce':metadata['nonce'],
            'operation':operation,'producerQuiesced':quiesced}).encode()+b'\n')
        result=receive(conn)
    if result.get('ok') is not True:raise ValueError(result.get('error','Collector request refused'))
    return result


def control(listener,service,nonce):
    listener.settimeout(.2)
    while not service.halt.is_set():
        try:conn,_=listener.accept()
        except socket.timeout:continue
        except OSError:
            if service.halt.is_set():return
            raise
        with conn:
            conn.settimeout(20)
            try:
                body=receive(conn)
                if (set(body)!={'owner','generation','nonce','operation','producerQuiesced'} or body['owner']!=service.cfg['owner']
                    or body['generation']!=service.generation or not secrets.compare_digest(body['nonce'],nonce)):
                    raise ValueError('Owner/generation/nonce differs')
                op=body['operation']
                if op=='resume':
                    full=service.resume(body['producerQuiesced'])
                    receipt={k:full[k] for k in ('reconciliationId','bindingSHA256','sensorWritesReplayed','quarantinedIntents','cacheFenceVerified','globalResetIssued','rePushIssued')}
                    receipt['receiptSHA256']=digest(full)
                elif op=='stop':service.pause();service.halt.set();receipt=None
                elif op=='status':receipt=None
                else:raise ValueError('Unknown collector operation')
                response={'ok':True,'status':service.status(),'reconciliation':receipt}
            except Exception as exc:response={'ok':False,'error':type(exc).__name__+': '+str(exc)}
            try:conn.sendall(json.dumps(response).encode()+b'\n')
            except OSError:pass


def run(path,create):
    cfg,_=load_config(path)
    profile=Path(cfg['state']).parent/'mqtt-collector-profile';profile.mkdir(mode=0o700,exist_ok=True)
    os.environ['RE_TLS_SERVER_CONF_DIR']=str(profile)
    ensure_profile(__file__,str(profile/'cert.pem'))
    service=Supervisor(path,create);directory=Path(tempfile.mkdtemp(prefix='re-mqtt-ctl-'));sock=directory/'operator.sock'
    nonce=secrets.token_hex(32);worker=None
    for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:service.halt.set())
    try:
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(str(sock));sock.chmod(0o600);listener.listen(4)
            atomic(service.root/'operator.json',json.dumps({'owner':cfg['owner'],'generation':service.generation,
                'nonce':nonce,'socket':str(sock),'bindingSHA256':service.status()['bindingSHA256']}).encode())
            worker=threading.Thread(target=control,args=(listener,service,nonce),daemon=True);worker.start()
            print(json.dumps(service.status()),flush=True)
            while not service.halt.wait(.2):
                if not worker.is_alive():raise ValueError('Operator control failed')
                try:service.authorize()
                except Exception as exc:
                    if service.phase!='HOLD':service.pause();service.hold(str(exc))
        return 0
    finally:
        service.halt.set();service.close()
        if worker:worker.join(timeout=3)
        if sock.exists():sock.unlink()
        directory.rmdir()


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='operation',required=True)
    p=sub.add_parser('run');p.add_argument('--config',required=True,type=Path);p.add_argument('--create',action='store_true')
    p=sub.add_parser('retire-subscription');p.add_argument('--ownership-store',required=True,type=Path)
    p.add_argument('--binding',required=True);p.add_argument('--owner',required=True)
    p.add_argument('--retirement-policy',required=True,type=Path)
    for name in ('status','stop','resume'):
        p=sub.add_parser(name);p.add_argument('--state',required=True,type=Path);p.add_argument('--owner',required=True)
        if name=='resume':p.add_argument('--producer-quiesced',action='store_true')
    args=parser.parse_args()
    try:
        if args.operation=='run':return run(args.config,args.create)
        if args.operation=='retire-subscription':
            print(json.dumps(retire_subscription(args.ownership_store,args.binding,args.owner,args.retirement_policy)));return 0
        print(json.dumps(request(args.state,args.owner,args.operation,getattr(args,'producer_quiesced',False))));return 0
    except Exception as exc:print(json.dumps({'ok':False,'phase':'HOLD','error':type(exc).__name__+': '+str(exc)}));return 2


if __name__=='__main__':raise SystemExit(main())
