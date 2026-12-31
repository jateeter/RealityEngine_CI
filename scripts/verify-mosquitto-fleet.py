#!/usr/bin/env python3
"""Offline signed-fleet inventory verifier; never SSHes, stops or replaces a service."""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'lib'))
from mosquitto_fleet import load_policy,aggregate
from importlib.util import spec_from_file_location,module_from_spec
spec=spec_from_file_location('retirement_inventory',Path(__file__).with_name('inventory-mosquitto-retirement.py'));inventory=module_from_spec(spec);spec.loader.exec_module(inventory)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--policy',required=True,type=Path);p.add_argument('--receipts',required=True,type=Path)
    p.add_argument('--binding',type=Path,default=inventory.ROOT/'config/energy-mosquitto-image.json')
    p.add_argument('--openssl',default='openssl');p.add_argument('--out',required=True,type=Path)
    a=p.parse_args();result=aggregate(load_policy(a.policy),a.receipts,inventory.binding(a.binding),openssl=a.openssl)
    fd=os.open(a.out,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:json.dump(result,f,indent=2);f.write('\n')
    print(json.dumps({'declaredRosterObservedClear':result['declaredRosterObservedClear'],'hosts':result['hosts']}))
    return 0 if result['declaredRosterObservedClear'] else 2

if __name__=='__main__':raise SystemExit(main())
