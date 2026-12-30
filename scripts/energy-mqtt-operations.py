#!/usr/bin/env python3
"""Prepare MQTT operating controls offline. No service or certificate mutation."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent/'lib'))
from energy_mqtt_operations import validate,acl,checklist,inspect_certificates,health,rotation,metrics
from energy_operational_reconciliation import read


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='operation',required=True)
    p=sub.add_parser('prepare');p.add_argument('--profile',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    p=sub.add_parser('certificates');p.add_argument('--profile',required=True,type=Path);p.add_argument('--material',required=True,type=Path);p.add_argument('--openssl',default='openssl')
    p=sub.add_parser('health');p.add_argument('--profile',required=True,type=Path);p.add_argument('--sample',required=True,type=Path);p.add_argument('--prometheus',action='store_true')
    p=sub.add_parser('rotation');p.add_argument('--old',required=True,type=Path);p.add_argument('--new',required=True,type=Path)
    args=parser.parse_args()
    try:
        if args.operation=='rotation':result=rotation(read(args.old),read(args.new))
        else:
            profile=validate(read(args.profile))
            if args.operation=='prepare':
                if not args.output.is_absolute() or any((p/'.git').exists() for p in [args.output.resolve(),*args.output.resolve().parents]):
                    raise ValueError('New absolute output outside source repositories required')
                args.output.mkdir(mode=0o700,parents=False,exist_ok=False)
                (args.output/'acl').write_text(acl(profile));(args.output/'acl').chmod(0o600)
                result=checklist(profile)
                (args.output/'readiness.json').write_text(json.dumps(result,indent=2)+'\n');(args.output/'readiness.json').chmod(0o600)
            elif args.operation=='certificates':result=inspect_certificates(profile,read(args.material),openssl=args.openssl,now_ms=time.time_ns()//1000000)
            else:result=health(profile,read(args.sample),now_ms=time.time_ns()//1000000)
        print(metrics(result) if args.operation=='health' and args.prometheus else json.dumps(result,indent=2));return 1 if result.get('healthy') is False else 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps({'phase':'HOLD','runPermission':False,'error':str(exc)}));return 2


if __name__=='__main__':raise SystemExit(main())
