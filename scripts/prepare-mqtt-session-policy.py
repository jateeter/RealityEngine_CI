#!/usr/bin/env python3
"""Prepare a new owner-review session proposal; never deploy or edit state/PKI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts/lib'))
from energy_mqtt_sessions import make_policy,policy_text

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--profile',required=True,type=Path);p.add_argument('--output',required=True,type=Path);p.add_argument('--expires-at-unix',required=True,type=int);p.add_argument('--operation-id',required=True);p.add_argument('--generation',type=int,default=1);p.add_argument('--previous-generation',type=int,default=0);a=p.parse_args()
    if not a.output.is_absolute() or any((q/'.git').exists() for q in [a.output.resolve(),*a.output.resolve().parents]):raise ValueError('New private output outside source repositories required')
    profile=json.loads(a.profile.read_text());policy=make_policy(profile,expires_at=a.expires_at_unix,operation_id=a.operation_id,generation=a.generation,previous_generation=a.previous_generation)
    raw=json.dumps(policy,indent=2)+'\n';os.umask(0o077);a.output.mkdir(mode=0o700,parents=False,exist_ok=False)
    (a.output/'session-policy.json').write_text(raw);(a.output/'session-policy.tsv').write_text(policy_text(profile,policy))
    result={'kind':'SESSION_POLICY_PROPOSAL_ONLY','policySHA256':hashlib.sha256(raw.encode()).hexdigest(),'runPermission':False,'authorityIssued':False,'journalModified':False,'required':['current-head review','approved LinuxARM64musl plugin build/provenance','owner approval of new exact packet/window','live CONNECT/continuity/recovery/denial/teardown evidence']}
    (a.output/'readiness.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':main()
